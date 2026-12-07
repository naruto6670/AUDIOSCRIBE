"""Unit tests for LiveVadChunker speech segmentation and silence auto-stop."""

from __future__ import annotations

import numpy as np

from audio_scribe.vad_chunker import LiveVadChunker


def _tone(duration_sec: float, amp: float = 0.2, sr: int = 16000) -> np.ndarray:
    t = np.linspace(0.0, duration_sec, int(sr * duration_sec), endpoint=False, dtype=np.float32)
    return (amp * np.sin(2.0 * np.pi * 440.0 * t)).astype(np.float32)


def _silence(duration_sec: float, sr: int = 16000) -> np.ndarray:
    return np.zeros(int(sr * duration_sec), dtype=np.float32)


def test_no_premature_auto_stop_before_speech():
    chunker = LiveVadChunker(auto_stop_silence_sec=5.0)
    # 20 seconds of silence before any speech starts must NEVER trigger auto-stop
    for _ in range(40):
        upd = chunker.feed(_silence(0.5))
        assert not upd.should_auto_stop
        assert not upd.has_detected_speech
        assert upd.chunks == []

    # Even WASAPI idle watchdog ticks before speech must not trigger auto-stop
    for _ in range(100):
        upd = chunker.tick_idle(0.1)
        assert not upd.should_auto_stop


def test_speech_then_pause_emits_chunk_with_preroll():
    chunker = LiveVadChunker(
        min_speech_sec=1.0,
        pause_split_sec=0.8,
        pre_roll_sec=0.2,
        auto_stop_silence_sec=10.0,
    )
    # 1s initial silence (populates pre-roll)
    assert chunker.feed(_silence(1.0)).chunks == []
    # 2s of speech
    assert chunker.feed(_tone(2.0)).chunks == []
    assert chunker.has_detected_speech

    # 1.0s pause should emit the speech chunk
    upd = chunker.feed(_silence(1.0))
    assert len(upd.chunks) == 1
    chunk = upd.chunks[0]
    assert chunk.start_sec <= 0.85  # includes pre-roll before t=1.0s
    assert chunk.end_sec >= 3.0
    assert not upd.should_auto_stop


def test_max_chunk_sec_forces_split_during_continuous_speech():
    chunker = LiveVadChunker(max_chunk_sec=6.0, auto_stop_silence_sec=15.0)
    emitted = []
    for _ in range(14):  # 7 seconds of continuous speech in 0.5s blocks
        upd = chunker.feed(_tone(0.5))
        emitted.extend(upd.chunks)
    assert len(emitted) == 1
    assert emitted[0].audio.size >= int(16000 * 5.9)


def test_post_speech_idle_ticks_trigger_tail_flush_and_auto_stop():
    chunker = LiveVadChunker(
        min_speech_sec=1.0,
        pause_split_sec=0.8,
        auto_stop_silence_sec=3.0,
    )
    # 1.5s speech, then WASAPI stops firing callbacks (digital silence)
    chunker.feed(_tone(1.5))

    flushed_chunks = []
    stopped = False
    for _ in range(35):  # 3.5s of 0.1s idle ticks
        upd = chunker.tick_idle(0.1)
        flushed_chunks.extend(upd.chunks)
        if upd.should_auto_stop:
            stopped = True
            break

    assert len(flushed_chunks) == 1
    assert stopped is True
