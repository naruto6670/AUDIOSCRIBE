"""Unit tests for sentence merging, hallucination filtering, and paragraph formatting."""

from __future__ import annotations

from audio_scribe.text_formatter import clean_segments, format_paragraphs
from audio_scribe.transcriber import Segment


def test_clean_segments_removes_trailing_silence_hallucinations():
    segs = [
        Segment(0.0, 5.0, "Welcome to the podcast."),
        Segment(5.2, 8.0, "Today we cover climate science."),
        Segment(16.0, 17.0, "you"),
        Segment(18.0, 19.0, "you"),
    ]
    cleaned = clean_segments(segs)
    assert [s.text for s in cleaned] == [
        "Welcome to the podcast.",
        "Today we cover climate science.",
    ]


def test_format_paragraphs_merges_mid_sentence_splits():
    segs = [
        Segment(0.0, 4.0, "Saving half a million lives a year from toxic"),
        Segment(4.1, 8.0, "smog is actually accelerating global warming. It sounds backward."),
        Segment(8.2, 12.0, "Welcome to the Deep Dive."),
        Segment(14.5, 19.0, "Today we look at The Economist's briefings from July 18th, 2026."),
    ]
    paras = format_paragraphs(segs, pause_break_sec=1.4, max_sentences=3)
    assert len(paras) == 2
    assert paras[0].text == (
        "Saving half a million lives a year from toxic smog is actually accelerating global warming. "
        "It sounds backward. Welcome to the Deep Dive."
    )
    assert paras[1].start == 14.5
    assert "July 18th, 2026." in paras[1].text


def test_format_paragraphs_handles_chinese_without_extra_spaces():
    segs = [
        Segment(0.0, 3.0, "今天我们来聊一下"),
        Segment(3.1, 6.0, "气候变化与空气治理的悖论。"),
        Segment(8.0, 11.0, "接下来看看具体数据。"),
    ]
    paras = format_paragraphs(segs, pause_break_sec=1.4)
    assert len(paras) == 2
    assert paras[0].text == "今天我们来聊一下气候变化与空气治理的悖论。"
    assert paras[1].text == "接下来看看具体数据。"
