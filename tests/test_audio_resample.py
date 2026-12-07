"""Unit tests for PCM16 -> mono float32 conversion, resampling, and RMS/dB."""

from __future__ import annotations

import numpy as np

from audio_scribe.audio_capture import (
    StreamResampler,
    compute_rms_and_db,
    pcm16_to_mono_float32,
    resample_mono_float32,
)


def test_pcm16_stereo_to_mono_float32():
    # Left = +16384 (~+0.5), Right = -16384 (~-0.5) -> average should be 0.0
    stereo_cancel = np.array([16384, -16384, 16384, -16384], dtype=np.int16).tobytes()
    mono = pcm16_to_mono_float32(stereo_cancel, channels=2)
    assert mono.shape == (2,)
    assert np.allclose(mono, 0.0, atol=1e-4)

    # Both channels = +16384 -> +0.5
    stereo_pos = np.array([16384, 16384, 8192, 8192], dtype=np.int16).tobytes()
    mono2 = pcm16_to_mono_float32(stereo_pos, channels=2)
    assert np.allclose(mono2, [0.5, 0.25], atol=1e-4)


def test_resample_48k_to_16k_length_and_range():
    t = np.linspace(0.0, 1.0, 48000, endpoint=False, dtype=np.float32)
    sig = (0.5 * np.sin(2.0 * np.pi * 440.0 * t)).astype(np.float32)

    out = resample_mono_float32(sig, src_rate=48000, dst_rate=16000)
    assert abs(out.size - 16000) <= 64
    assert float(np.max(np.abs(out))) <= 0.65

    # StreamResampler chunked processing should match total length
    sr = StreamResampler(src_rate=48000, dst_rate=16000)
    parts = [sr.process(sig[i : i + 2400]) for i in range(0, 48000, 2400)]
    parts.append(sr.flush())
    streamed = np.concatenate(parts)
    assert abs(streamed.size - 16000) <= 128


def test_compute_rms_and_db():
    rms_zero, db_zero = compute_rms_and_db(np.zeros(1600, dtype=np.float32))
    assert rms_zero == 0.0
    assert db_zero == -60.0

    rms_half, db_half = compute_rms_and_db(np.full(1600, 0.5, dtype=np.float32))
    assert abs(rms_half - 0.5) < 1e-4
    assert abs(db_half - (-6.02)) < 0.1
