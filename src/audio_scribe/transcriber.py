"""Local GPU/CPU speech-to-text engine built on faster-whisper."""

from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
import shutil
import subprocess
import threading
from typing import Callable

import numpy as np

from .cuda_env import ComputeDeviceInfo, configure_cuda_dll_paths, detect_compute_device


def load_audio_16k(audio_path: Path, sample_rate: int = 16000) -> np.ndarray:
    """Decode WAV/MP3/other audio into 16kHz mono float32 without deprecated PyAV args.

    Workaround for faster-whisper 1.2.1 + PyAV 19+ where faster_whisper.audio.decode_audio
    passes the removed `metadata_errors="ignore"` keyword to `av.open()`.
    """
    path = Path(audio_path)
    try:
        import av

        resampler = av.AudioResampler(format="fltp", layout="mono", rate=sample_rate)
        chunks: list[np.ndarray] = []
        with av.open(str(path), mode="r") as container:
            if not container.streams.audio:
                return np.empty(0, dtype=np.float32)
            stream = container.streams.audio[0]
            for frame in container.decode(stream):
                for out in resampler.resample(frame):
                    chunks.append(out.to_ndarray().reshape(-1).astype(np.float32, copy=False))
            for out in resampler.resample(None):
                chunks.append(out.to_ndarray().reshape(-1).astype(np.float32, copy=False))
        if not chunks:
            return np.empty(0, dtype=np.float32)
        return np.concatenate(chunks).astype(np.float32, copy=False)
    except Exception:
        # Fallback to FFmpeg raw PCM pipe
        ffmpeg_bin = shutil.which("ffmpeg")
        if not ffmpeg_bin:
            raise
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        proc = subprocess.run(
            [
                ffmpeg_bin,
                "-v",
                "error",
                "-i",
                str(path),
                "-vn",
                "-ac",
                "1",
                "-ar",
                str(sample_rate),
                "-f",
                "f32le",
                "pipe:1",
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=True,
            creationflags=creationflags,
        )
        return np.frombuffer(proc.stdout, dtype=np.float32).copy()


@dataclass(frozen=True)
class WordTiming:
    start: float
    end: float
    word: str


@dataclass(frozen=True)
class Segment:
    start: float
    end: float
    text: str
    speaker: str = ""
    words: tuple[WordTiming, ...] = ()


@dataclass(frozen=True)
class TranscriptionResult:
    segments: list[Segment]
    language: str
    language_probability: float
    duration_sec: float
    is_refined: bool


StatusCallback = Callable[[str], None]
ProgressCallback = Callable[[int, str], None]


def _initial_prompt_for_language(language: str | None) -> str:
    """Provide a properly punctuated prompt so Whisper keeps capitalization & punctuation."""
    if language == "zh":
        return "以下是清晰的中文语音转写内容，请保留准确的标点符号、自然断句和专有名词。"
    return (
        "Welcome to the podcast. Let's discuss today's topics clearly, "
        "with proper capitalization, commas, and punctuation."
    )


class WhisperEngine:
    """Thread-safe wrapper around a single cached faster-whisper model instance."""

    def __init__(self, model_cache_dir: Path) -> None:
        self.model_cache_dir = Path(model_cache_dir)
        self._lock = threading.Lock()
        self._model = None
        self._loaded_model_size: str = ""
        self._device_info: ComputeDeviceInfo | None = None

    @property
    def device_info(self) -> ComputeDeviceInfo:
        if self._device_info is None:
            self._device_info = detect_compute_device()
        return self._device_info

    @property
    def loaded_model_size(self) -> str:
        return self._loaded_model_size

    def _set_hf_endpoint(self, endpoint: str | None) -> None:
        if endpoint:
            os.environ["HF_ENDPOINT"] = endpoint
        else:
            os.environ.pop("HF_ENDPOINT", None)

    def _load_whisper_model(
        self,
        model_size: str,
        device: str,
        compute_type: str,
        use_hf_mirror: bool,
        hf_mirror_url: str,
        status_cb: StatusCallback | None = None,
    ):
        configure_cuda_dll_paths()
        self.model_cache_dir.mkdir(parents=True, exist_ok=True)
        cache_str = str(self.model_cache_dir.resolve())
        os.environ["HF_HOME"] = cache_str
        os.environ["HF_HUB_CACHE"] = cache_str
        os.environ["HF_XET_CACHE"] = str((self.model_cache_dir / "xet").resolve())
        os.environ["XDG_CACHE_HOME"] = cache_str

        # Ordered endpoints: preferred first, then fallback
        endpoints: list[tuple[str, str | None]] = (
            [("镜像源", hf_mirror_url), ("官方源", None)]
            if use_hf_mirror and hf_mirror_url
            else [("官方源", None), ("镜像源", "https://hf-mirror.com")]
        )

        last_exc: Exception | None = None
        from faster_whisper import WhisperModel

        for label, endpoint in endpoints:
            self._set_hf_endpoint(endpoint)
            if status_cb:
                status_cb(f"正在加载模型 {model_size}（{device.upper()} / {label}）…")
            try:
                return WhisperModel(
                    model_size,
                    device=device,
                    compute_type=compute_type,
                    download_root=str(self.model_cache_dir),
                )
            except Exception as exc:
                last_exc = exc
                # If the failure is clearly CUDA/device-related, don't retry mirrors
                msg = str(exc).lower()
                if any(k in msg for k in ("cuda", "cudnn", "cublas", "out of memory", "dll")):
                    raise
                if status_cb:
                    status_cb(f"{label}加载失败，尝试切换源重试…")
        assert last_exc is not None
        raise last_exc

    def ensure_loaded(
        self,
        model_size: str,
        use_hf_mirror: bool = True,
        hf_mirror_url: str = "https://hf-mirror.com",
        status_cb: StatusCallback | None = None,
    ) -> ComputeDeviceInfo:
        """Load or reuse the requested faster-whisper model with GPU->CPU fallback."""
        with self._lock:
            if self._model is not None and self._loaded_model_size == model_size:
                return self.device_info

            # Release previous model before loading a different size
            self._model = None
            self._loaded_model_size = ""

            info = self.device_info
            try:
                self._model = self._load_whisper_model(
                    model_size=model_size,
                    device=info.device,
                    compute_type=info.compute_type,
                    use_hf_mirror=use_hf_mirror,
                    hf_mirror_url=hf_mirror_url,
                    status_cb=status_cb,
                )
                self._loaded_model_size = model_size
                return info
            except Exception as exc:
                if info.device == "cuda":
                    if status_cb:
                        status_cb(f"CUDA 加载失败，自动回退至 CPU (int8)…")
                    fallback = ComputeDeviceInfo(
                        device="cpu",
                        compute_type="int8",
                        label="CPU (int8)",
                        warning=f"GPU 加载失败已回退 CPU: {exc}",
                    )
                    self._device_info = fallback
                    self._model = self._load_whisper_model(
                        model_size=model_size,
                        device="cpu",
                        compute_type="int8",
                        use_hf_mirror=use_hf_mirror,
                        hf_mirror_url=hf_mirror_url,
                        status_cb=status_cb,
                    )
                    self._loaded_model_size = model_size
                    return fallback
                raise

    def transcribe_live_chunk(
        self,
        audio_16k: np.ndarray,
        offset_sec: float,
        language: str | None = None,
    ) -> list[Segment]:
        """Fast low-latency transcription for a single live speech chunk."""
        if audio_16k.size == 0:
            return []
        lang_arg = None if (not language or language == "auto") else language

        with self._lock:
            if self._model is None:
                raise RuntimeError("Whisper 模型尚未加载")
            seg_iter, _ = self._model.transcribe(
                audio_16k,
                language=lang_arg,
                initial_prompt=_initial_prompt_for_language(lang_arg),
                beam_size=1,
                best_of=1,
                vad_filter=True,
                vad_parameters={"min_silence_duration_ms": 300},
                condition_on_previous_text=False,
                no_speech_threshold=0.6,
                log_prob_threshold=-1.0,
                compression_ratio_threshold=2.4,
            )
            results: list[Segment] = []
            for seg in seg_iter:
                text = seg.text.strip()
                if text:
                    results.append(
                        Segment(
                            start=max(0.0, offset_sec + float(seg.start)),
                            end=max(0.0, offset_sec + float(seg.end)),
                            text=text,
                        )
                    )
            return results

    def transcribe_full_file(
        self,
        audio_path: Path,
        language: str | None = None,
        progress_cb: ProgressCallback | None = None,
    ) -> TranscriptionResult:
        """Full-context high-precision transcription of a saved WAV/MP3 recording."""
        lang_arg = None if (not language or language == "auto") else language

        with self._lock:
            if self._model is None:
                raise RuntimeError("Whisper 模型尚未加载")
            audio_16k = load_audio_16k(audio_path, sample_rate=16000)
            if audio_16k.size == 0:
                return TranscriptionResult(
                    segments=[],
                    language=lang_arg or "unknown",
                    language_probability=0.0,
                    duration_sec=0.0,
                    is_refined=True,
                )
            seg_iter, info = self._model.transcribe(
                audio_16k,
                language=lang_arg,
                initial_prompt=_initial_prompt_for_language(lang_arg),
                beam_size=5,
                vad_filter=True,
                vad_parameters={"min_silence_duration_ms": 500, "speech_pad_ms": 250},
                word_timestamps=True,
                hallucination_silence_threshold=1.5,
                condition_on_previous_text=True,
                no_speech_threshold=0.6,
                log_prob_threshold=-1.0,
                compression_ratio_threshold=2.4,
            )
            total_dur = max(0.01, float(getattr(info, "duration", 0.0) or 0.01))
            segments: list[Segment] = []
            for seg in seg_iter:
                text = seg.text.strip()
                if text:
                    raw_words = getattr(seg, "words", None) or []
                    word_timings = tuple(
                        WordTiming(
                            start=max(0.0, float(w.start)),
                            end=max(0.0, float(w.end)),
                            word=str(w.word),
                        )
                        for w in raw_words
                        if getattr(w, "word", None)
                    )
                    segments.append(
                        Segment(
                            start=max(0.0, float(seg.start)),
                            end=max(0.0, float(seg.end)),
                            text=text,
                            words=word_timings,
                        )
                    )
                if progress_cb is not None:
                    pct = min(99, max(0, int((float(seg.end) / total_dur) * 100)))
                    progress_cb(pct, text)

            if progress_cb is not None:
                progress_cb(100, "")

            return TranscriptionResult(
                segments=segments,
                language=str(getattr(info, "language", "") or (lang_arg or "unknown")),
                language_probability=float(getattr(info, "language_probability", 0.0) or 0.0),
                duration_sec=float(getattr(info, "duration", 0.0) or 0.0),
                is_refined=True,
            )
