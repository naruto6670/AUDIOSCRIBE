"""Windows WASAPI Loopback system audio capture and 16kHz mono resampling."""

from __future__ import annotations

from dataclasses import dataclass
import math
from pathlib import Path
import threading
import time
from typing import Callable
import wave

import numpy as np


@dataclass(frozen=True)
class AudioDeviceInfo:
    index: int
    name: str
    sample_rate: int
    channels: int
    is_default: bool = False

    @property
    def display_name(self) -> str:
        prefix = "[默认] " if self.is_default else ""
        clean = self.name.replace(" [Loopback]", "").strip()
        return f"{prefix}{clean} ({self.sample_rate}Hz, {self.channels}ch)"


@dataclass(frozen=True)
class RecordingStats:
    wav_path: Path
    duration_sec: float
    sample_rate: int
    channels: int
    total_frames: int


def pcm16_to_mono_float32(pcm_bytes: bytes, channels: int) -> np.ndarray:
    """Convert interleaved signed 16-bit PCM bytes into mono float32 in [-1.0, 1.0]."""
    if not pcm_bytes:
        return np.empty(0, dtype=np.float32)
    ch = max(1, int(channels))
    raw = np.frombuffer(pcm_bytes, dtype=np.int16)
    usable = (raw.size // ch) * ch
    if usable == 0:
        return np.empty(0, dtype=np.float32)
    raw = raw[:usable]
    if ch == 1:
        return (raw.astype(np.float32) / 32768.0).copy()
    frames = raw.reshape(-1, ch).astype(np.float32)
    return (frames.mean(axis=1) / 32768.0).astype(np.float32)


def resample_mono_float32(
    samples: np.ndarray,
    src_rate: int,
    dst_rate: int = 16000,
) -> np.ndarray:
    """Stateless high-quality resampling for mono float32 arrays."""
    if samples.size == 0 or src_rate == dst_rate:
        return samples.astype(np.float32, copy=False)

    # Try PyAV (FFmpeg libswresample) first for anti-aliased resampling
    try:
        import av

        frame = av.AudioFrame.from_ndarray(
            samples.astype(np.float32, copy=False).reshape(1, -1),
            format="fltp",
            layout="mono",
        )
        frame.sample_rate = int(src_rate)
        resampler = av.AudioResampler(format="fltp", layout="mono", rate=int(dst_rate))
        out_chunks: list[np.ndarray] = []
        for out_frame in resampler.resample(frame):
            out_chunks.append(out_frame.to_ndarray().reshape(-1))
        for out_frame in resampler.resample(None):
            out_chunks.append(out_frame.to_ndarray().reshape(-1))
        if out_chunks:
            return np.concatenate(out_chunks).astype(np.float32, copy=False)
    except Exception:
        pass

    # Deterministic NumPy fallback
    out_len = max(1, int(round(samples.size * float(dst_rate) / float(src_rate))))
    src_idx = np.linspace(0.0, samples.size - 1, num=samples.size, dtype=np.float64)
    dst_idx = np.linspace(0.0, samples.size - 1, num=out_len, dtype=np.float64)
    return np.interp(dst_idx, src_idx, samples).astype(np.float32)


class StreamResampler:
    """Stateful streaming resampler from native sample rate mono float32 to 16kHz."""

    def __init__(self, src_rate: int, dst_rate: int = 16000) -> None:
        self.src_rate = int(src_rate)
        self.dst_rate = int(dst_rate)
        self._resampler = None
        if self.src_rate != self.dst_rate:
            try:
                import av

                self._resampler = av.AudioResampler(
                    format="fltp",
                    layout="mono",
                    rate=self.dst_rate,
                )
            except Exception:
                self._resampler = None

    def process(self, samples: np.ndarray) -> np.ndarray:
        if samples.size == 0 or self.src_rate == self.dst_rate:
            return samples.astype(np.float32, copy=False)
        if self._resampler is not None:
            import av

            frame = av.AudioFrame.from_ndarray(
                samples.astype(np.float32, copy=False).reshape(1, -1),
                format="fltp",
                layout="mono",
            )
            frame.sample_rate = self.src_rate
            parts = [f.to_ndarray().reshape(-1) for f in self._resampler.resample(frame)]
            if not parts:
                return np.empty(0, dtype=np.float32)
            return np.concatenate(parts).astype(np.float32, copy=False)
        return resample_mono_float32(samples, self.src_rate, self.dst_rate)

    def flush(self) -> np.ndarray:
        if self._resampler is None:
            return np.empty(0, dtype=np.float32)
        parts = [f.to_ndarray().reshape(-1) for f in self._resampler.resample(None)]
        if not parts:
            return np.empty(0, dtype=np.float32)
        return np.concatenate(parts).astype(np.float32, copy=False)


def compute_rms_and_db(samples: np.ndarray) -> tuple[float, float]:
    """Return (linear_rms [0..1], decibels [-60..0])."""
    if samples.size == 0:
        return 0.0, -60.0
    rms = float(np.sqrt(np.mean(np.square(samples, dtype=np.float64))))
    rms = min(1.0, max(0.0, rms))
    if rms <= 1e-6:
        return 0.0, -60.0
    db = max(-60.0, min(0.0, 20.0 * math.log10(rms)))
    return rms, db


def list_loopback_devices() -> list[AudioDeviceInfo]:
    """Enumerate Windows WASAPI Loopback devices via PyAudioWPatch."""
    import pyaudiowpatch as pyaudio

    devices: list[AudioDeviceInfo] = []
    pa = pyaudio.PyAudio()
    try:
        default_index: int | None = None
        try:
            default_dev = pa.get_default_wasapi_loopback()
            default_index = int(default_dev["index"])
        except Exception:
            default_index = None

        for dev in pa.get_loopback_device_info_generator():
            idx = int(dev["index"])
            channels = max(1, int(dev.get("maxInputChannels", 2)))
            sample_rate = max(8000, int(round(float(dev.get("defaultSampleRate", 48000)))))
            devices.append(
                AudioDeviceInfo(
                    index=idx,
                    name=str(dev.get("name", f"Device {idx}")),
                    sample_rate=sample_rate,
                    channels=channels,
                    is_default=(idx == default_index),
                )
            )
    finally:
        pa.terminate()

    devices.sort(key=lambda d: (not d.is_default, d.name.lower()))
    return devices


AudioFrameCallback = Callable[[np.ndarray, float, float], None]


class LoopbackRecorder:
    """Records a Windows WASAPI Loopback device to WAV while streaming 16kHz mono frames."""

    def __init__(
        self,
        device: AudioDeviceInfo,
        wav_path: Path,
        on_frame: AudioFrameCallback | None = None,
        on_error: Callable[[str], None] | None = None,
    ) -> None:
        self.device = device
        self.wav_path = Path(wav_path)
        self._on_frame = on_frame
        self._on_error = on_error

        self._lock = threading.Lock()
        self._running = False
        self._pa = None
        self._stream = None
        self._wav_file: wave.Wave_write | None = None
        self._resampler = StreamResampler(device.sample_rate, 16000)

        self._total_frames = 0
        self._bytes_since_flush = 0
        self.last_callback_monotonic: float = 0.0
        self.started_monotonic: float = 0.0

    @property
    def is_running(self) -> bool:
        return self._running

    @property
    def recorded_duration_sec(self) -> float:
        if self.device.sample_rate <= 0:
            return 0.0
        return self._total_frames / float(self.device.sample_rate)

    def start(self) -> None:
        import pyaudiowpatch as pyaudio

        if self._running:
            return

        self.wav_path.parent.mkdir(parents=True, exist_ok=True)
        self._wav_file = wave.open(str(self.wav_path), "wb")
        self._wav_file.setnchannels(self.device.channels)
        self._wav_file.setsampwidth(2)  # paInt16 -> 2 bytes
        self._wav_file.setframerate(self.device.sample_rate)

        self._pa = pyaudio.PyAudio()
        frames_per_buffer = max(512, int(self.device.sample_rate * 0.05))  # ~50ms chunks

        self._total_frames = 0
        self._bytes_since_flush = 0
        now = time.monotonic()
        self.started_monotonic = now
        self.last_callback_monotonic = now
        self._running = True

        def _callback(in_data, frame_count, time_info, status_flags):
            if not self._running or not in_data:
                return (None, pyaudio.paComplete)
            try:
                with self._lock:
                    if not self._running or self._wav_file is None:
                        return (None, pyaudio.paComplete)
                    self._wav_file.writeframes(in_data)
                    self._total_frames += frame_count
                    self._bytes_since_flush += len(in_data)
                    self.last_callback_monotonic = time.monotonic()

                mono = pcm16_to_mono_float32(in_data, self.device.channels)
                rms, db = compute_rms_and_db(mono)
                samples_16k = self._resampler.process(mono)
                if self._on_frame is not None:
                    self._on_frame(samples_16k, rms, db)
            except Exception as exc:
                if self._on_error is not None:
                    self._on_error(f"音频采集回调异常: {exc}")
            return (None, pyaudio.paContinue)

        try:
            self._stream = self._pa.open(
                format=pyaudio.paInt16,
                channels=self.device.channels,
                rate=self.device.sample_rate,
                input=True,
                input_device_index=self.device.index,
                frames_per_buffer=frames_per_buffer,
                stream_callback=_callback,
            )
            self._stream.start_stream()
        except Exception:
            self._running = False
            self._cleanup_resources()
            raise

    def stop(self) -> RecordingStats:
        with self._lock:
            self._running = False
        self._cleanup_resources()

        tail = self._resampler.flush()
        if tail.size > 0 and self._on_frame is not None:
            rms, db = compute_rms_and_db(tail)
            self._on_frame(tail, rms, db)

        duration = self.recorded_duration_sec
        return RecordingStats(
            wav_path=self.wav_path,
            duration_sec=duration,
            sample_rate=self.device.sample_rate,
            channels=self.device.channels,
            total_frames=self._total_frames,
        )

    def _cleanup_resources(self) -> None:
        if self._stream is not None:
            try:
                if self._stream.is_active():
                    self._stream.stop_stream()
            except Exception:
                pass
            try:
                self._stream.close()
            except Exception:
                pass
            self._stream = None

        if self._wav_file is not None:
            try:
                self._wav_file.close()
            except Exception:
                pass
            self._wav_file = None

        if self._pa is not None:
            try:
                self._pa.terminate()
            except Exception:
                pass
            self._pa = None
