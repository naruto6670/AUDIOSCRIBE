"""Unit tests for Kaldi FBank, sentence splitting, and speaker embedding clustering."""

from __future__ import annotations

import numpy as np

from audio_scribe.diarizer import (
    cluster_embeddings,
    compute_kaldi_fbank,
    split_segments_by_sentences,
)
from audio_scribe.text_formatter import format_paragraphs
from audio_scribe.transcriber import Segment, WordTiming


def test_kaldi_fbank_shape_and_zero_mean():
    t = np.linspace(0.0, 1.0, 16000, endpoint=False, dtype=np.float32)
    wav = (0.3 * np.sin(2.0 * np.pi * 440.0 * t)).astype(np.float32)
    feats = compute_kaldi_fbank(wav)
    assert feats.shape[0] == 1
    assert feats.shape[2] == 80
    assert feats.shape[1] == 98  # 1 + (16000 - 400) // 160
    assert np.allclose(feats.mean(axis=1), 0.0, atol=1e-4)


def test_split_segments_by_sentences_using_word_timings():
    words = (
        WordTiming(0.0, 0.5, " Hello"),
        WordTiming(0.5, 1.0, " world."),
        WordTiming(1.1, 1.4, " Yes,"),
        WordTiming(1.4, 2.0, " indeed!"),
    )
    seg = Segment(start=0.0, end=2.0, text="Hello world. Yes, indeed!", words=words)
    parts = split_segments_by_sentences([seg])
    assert len(parts) == 2
    assert parts[0].text == "Hello world."
    assert parts[0].end == 1.0
    assert parts[1].text == "Yes, indeed!"
    assert parts[1].start == 1.1


def test_cluster_embeddings_separates_two_speakers_chronologically():
    # Two orthogonal speaker clusters alternating A, B, A, B
    a1 = np.array([1.0, 0.05, 0.0], dtype=np.float32)
    b1 = np.array([0.02, 1.0, 0.0], dtype=np.float32)
    a2 = np.array([0.98, -0.04, 0.0], dtype=np.float32)
    b2 = np.array([-0.03, 0.99, 0.0], dtype=np.float32)
    embs = np.stack([a1, b1, a2, b2], axis=0)

    labels_auto = cluster_embeddings(embs, num_speakers=0, similarity_threshold=0.5)
    assert labels_auto == [0, 1, 0, 1]

    labels_fixed = cluster_embeddings(embs, num_speakers=2)
    assert labels_fixed == [0, 1, 0, 1]


def test_format_paragraphs_breaks_on_speaker_change():
    segs = [
        Segment(0.0, 3.0, "First sentence.", speaker="Speaker 1"),
        Segment(3.1, 6.0, "Second sentence by same host.", speaker="Speaker 1"),
        Segment(6.2, 8.5, "Reply by second host.", speaker="Speaker 2"),
    ]
    paras = format_paragraphs(segs)
    assert len(paras) == 2
    assert paras[0].speaker == "Speaker 1"
    assert paras[0].text == "First sentence. Second sentence by same host."
    assert paras[1].speaker == "Speaker 2"
    assert paras[1].text == "Reply by second host."
