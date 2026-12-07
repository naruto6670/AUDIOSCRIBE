"""Voice-activity chunking for live subtitles and post-speech silence auto-stop."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
import numpy as np


@dataclass(frozen=True)
class SpeechChunk:
    audio: np.ndarray
    start_sec: float
    end_sec: float


@dataclass
class ChunkerUpdate:
    chunks: list[SpeechChunk] = field(default_factory=list)
    should_auto_stop: bool = False
    silence_elapsed_sec: float = 0.0
    has_detected_speech: bool = False


class LiveVadChunker:
    """Splits streaming 16kHz mono float32 audio into live transcription chunks.

    Also tracks continuous silence *after* speech has been heard, including
    idle time when Windows WASAPI Loopback stops firing callbacks during silence.
    """

    def __init__(
        self,
        sample_rate: int = 16000,
        speech_rms_threshold: float = 0.008,
        min_speech_sec: float = 1.2,
        pause_split_sec: float = 0.85,
        max_chunk_sec: float = 12.0,
        pre_roll_sec: float = 0.25,
        auto_stop_silence_sec: float | None = 15.0,
    ) -> None:
        self.sample_rate = int(sample_rate)
        self.speech_rms_threshold = float(speech_rms_threshold)
        self.min_speech_sec = float(min_speech_sec)
        self.pause_split_sec = float(pause_split_sec)
        self.max_chunk_sec = float(max_chunk_sec)
        self.pre_roll_samples = int(round(pre_roll_sec * self.sample_rate))
        self.auto_stop_silence_sec = (
            float(auto_stop_silence_sec) if auto_stop_silence_sec is not None else None
        )

        self._pre_roll: deque[np.ndarray] = deque()
        self._pre_roll_len = 0

        self._speech_buf: list[np.ndarray] = []
        self._speech_buf_len = 0
        self._in_speech = False
        self._chunk_start_sec = 0.0

        self._audio_cursor_sec = 0.0
        self._pause_in_chunk_sec = 0.0
        self._post_speech_silence_sec = 0.0
        self._has_detected_speech = False
        self._auto_stop_fired = False

    def reset(self) -> None:
        self._pre_roll.clear()
        self._pre_roll_len = 0
        self._speech_buf.clear()
        self._speech_buf_len = 0
        self._in_speech = False
        self._chunk_start_sec = 0.0
        self._audio_cursor_sec = 0.0
        self._pause_in_chunk_sec = 0.0
        self._post_speech_silence_sec = 0.0
        self._has_detected_speech = False
        self._auto_stop_fired = False

    @property
    def has_detected_speech(self) -> bool:
        return self._has_detected_speech

    @property
    def post_speech_silence_sec(self) -> float:
        return self._post_speech_silence_sec

    def _push_pre_roll(self, samples: np.ndarray) -> None:
        if self.pre_roll_samples <= 0 or samples.size == 0:
            return
        self._pre_roll.append(samples)
        self._pre_roll_len += samples.size
        while self._pre_roll_len > self.pre_roll_samples and len(self._pre_roll) > 1:
            dropped = self._pre_roll.popleft()
            self._pre_roll_len -= dropped.size

    def _emit_buffer(self) -> SpeechChunk | None:
        if self._speech_buf_len == 0:
            self._in_speech = False
            self._pause_in_chunk_sec = 0.0
            return None
        audio = np.concatenate(self._speech_buf).astype(np.float32, copy=False)
        duration = audio.size / float(self.sample_rate)
        start_sec = self._chunk_start_sec
        end_sec = start_sec + duration

        self._speech_buf.clear()
        self._speech_buf_len = 0
        self._in_speech = False
        self._pause_in_chunk_sec = 0.0

        if duration < 0.35:
            return None
        return SpeechChunk(audio=audio, start_sec=start_sec, end_sec=end_sec)

    def _check_auto_stop(self) -> bool:
        if (
            self.auto_stop_silence_sec is None
            or not self._has_detected_speech
            or self._auto_stop_fired
        ):
            return False
        if self._post_speech_silence_sec >= self.auto_stop_silence_sec:
            self._auto_stop_fired = True
            return True
        return False

    def feed(self, samples_16k: np.ndarray, rms: float | None = None) -> ChunkerUpdate:
        """Process a block of 16kHz mono float32 samples."""
        chunks: list[SpeechChunk] = []
        if samples_16k.size == 0:
            return ChunkerUpdate(
                chunks=chunks,
                should_auto_stop=False,
                silence_elapsed_sec=self._post_speech_silence_sec,
                has_detected_speech=self._has_detected_speech,
            )

        block_sec = samples_16k.size / float(self.sample_rate)
        if rms is None:
            rms = float(np.sqrt(np.mean(np.square(samples_16k, dtype=np.float64))))
        is_speech = rms >= self.speech_rms_threshold

        block_start_sec = self._audio_cursor_sec
        self._audio_cursor_sec += block_sec

        if is_speech:
            self._has_detected_speech = True
            self._post_speech_silence_sec = 0.0
            self._pause_in_chunk_sec = 0.0

            if not self._in_speech:
                self._in_speech = True
                if self._pre_roll:
                    pre = np.concatenate(list(self._pre_roll))
                    if pre.size > self.pre_roll_samples:
                        pre = pre[-self.pre_roll_samples :]
                    pre_sec = pre.size / float(self.sample_rate)
                    self._chunk_start_sec = max(0.0, block_start_sec - pre_sec)
                    self._speech_buf = [pre]
                    self._speech_buf_len = pre.size
                    self._pre_roll.clear()
                    self._pre_roll_len = 0
                else:
                    self._chunk_start_sec = block_start_sec

            self._speech_buf.append(samples_16k)
            self._speech_buf_len += samples_16k.size

            buf_sec = self._speech_buf_len / float(self.sample_rate)
            if buf_sec >= self.max_chunk_sec:
                chunk = self._emit_buffer()
                if chunk is not None:
                    chunks.append(chunk)
        else:
            if self._has_detected_speech:
                self._post_speech_silence_sec += block_sec

            if self._in_speech:
                self._speech_buf.append(samples_16k)
                self._speech_buf_len += samples_16k.size
                self._pause_in_chunk_sec += block_sec
                buf_sec = self._speech_buf_len / float(self.sample_rate)

                if (
                    self._pause_in_chunk_sec >= self.pause_split_sec
                    and buf_sec >= self.min_speech_sec
                ) or buf_sec >= self.max_chunk_sec:
                    chunk = self._emit_buffer()
                    if chunk is not None:
                        chunks.append(chunk)
            else:
                self._push_pre_roll(samples_16k)

        should_stop = self._check_auto_stop()
        if should_stop:
            tail = self._emit_buffer()
            if tail is not None:
                chunks.append(tail)

        return ChunkerUpdate(
            chunks=chunks,
            should_auto_stop=should_stop,
            silence_elapsed_sec=self._post_speech_silence_sec,
            has_detected_speech=self._has_detected_speech,
        )

    def tick_idle(self, dt_sec: float) -> ChunkerUpdate:
        """Advance silence timers when WASAPI delivers no callbacks (digital silence)."""
        chunks: list[SpeechChunk] = []
        if dt_sec <= 0:
            return ChunkerUpdate(
                chunks=chunks,
                should_auto_stop=False,
                silence_elapsed_sec=self._post_speech_silence_sec,
                has_detected_speech=self._has_detected_speech,
            )

        if self._has_detected_speech:
            self._post_speech_silence_sec += dt_sec

        if self._in_speech:
            self._pause_in_chunk_sec += dt_sec
            if self._pause_in_chunk_sec >= self.pause_split_sec:
                chunk = self._emit_buffer()
                if chunk is not None:
                    chunks.append(chunk)

        should_stop = self._check_auto_stop()
        if should_stop:
            tail = self._emit_buffer()
            if tail is not None:
                chunks.append(tail)

        return ChunkerUpdate(
            chunks=chunks,
            should_auto_stop=should_stop,
            silence_elapsed_sec=self._post_speech_silence_sec,
            has_detected_speech=self._has_detected_speech,
        )

    def flush(self) -> list[SpeechChunk]:
        """Force-emit any buffered audio when recording stops manually."""
        chunk = self._emit_buffer()
        return [chunk] if chunk is not None else []
