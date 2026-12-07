"""Unit tests for Markdown/TXT/SRT formatting and FFmpeg MP3 export."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
import shutil
import subprocess
import wave

import numpy as np

from audio_scribe.exporter import (
    ExportMetadata,
    build_markdown,
    build_plain_text,
    build_srt,
    export_local_media_transcript,
    export_session,
    format_mmss,
    format_srt_timestamp,
    is_supported_media_file,
    sanitize_folder_stem,
)
from audio_scribe.transcriber import Segment, load_audio_16k


def _write_test_wav(path: Path, duration_sec: float = 1.0, sr: int = 48000) -> None:
    t = np.linspace(0.0, duration_sec, int(sr * duration_sec), endpoint=False)
    mono = (0.2 * np.sin(2.0 * np.pi * 440.0 * t) * 32767.0).astype(np.int16)
    stereo = np.column_stack([mono, mono]).reshape(-1)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(stereo.tobytes())


def test_timestamp_formatting_boundaries():
    assert format_mmss(0.0) == "00:00"
    assert format_mmss(65.4) == "01:05"
    assert format_mmss(3661.0) == "1:01:01"

    assert format_srt_timestamp(0.0) == "00:00:00,000"
    assert format_srt_timestamp(3723.456) == "01:02:03,456"
    # Rounding rollover: 0.9999s -> 00:00:01,000 (not ,1000)
    assert format_srt_timestamp(0.9999) == "00:00:01,000"


def test_markdown_txt_srt_builders():
    segs = [
        Segment(start=0.0, end=4.2, text="Hello world."),
        Segment(start=6.0, end=9.1, text="Clean air and climate science."),
    ]
    meta = ExportMetadata(
        recorded_at=datetime(2026, 12, 7, 17, 30, 0),
        duration_sec=10.0,
        language="en",
        model_size="large-v3-turbo",
        device_name="Speakers",
        is_refined=True,
    )

    md = build_markdown(segs, meta)
    assert "# 音频转写记录 - 2026-12-07 17:30:00" in md
    assert "**[00:00]** Hello world." in md
    assert "**[00:06]** Clean air and climate science." in md

    txt = build_plain_text(segs)
    assert txt == "Hello world.\n\nClean air and climate science.\n"

    srt = build_srt(segs)
    assert "1\n00:00:00,000 --> 00:00:04,200\nHello world." in srt
    assert "2\n00:00:06,000 --> 00:00:09,100\nClean air and climate science." in srt


def test_export_session_converts_wav_to_mp3_and_writes_docs(tmp_path: Path):
    temp_wav = tmp_path / "temp.wav"
    _write_test_wav(temp_wav, duration_sec=1.2)

    segs = [Segment(start=0.0, end=1.2, text="Sample transcription.")]
    meta = ExportMetadata(
        recorded_at=datetime(2026, 12, 7, 18, 0, 0),
        duration_sec=1.2,
        language="en",
        model_size="large-v3-turbo",
        device_name="Test Speaker",
        is_refined=True,
    )

    result = export_session(
        output_root=tmp_path / "outputs",
        wav_path=temp_wav,
        segments=segs,
        meta=meta,
        remove_source_wav=True,
    )

    assert result.mp3_warning == ""
    assert result.audio_path.name == "audio.mp3"
    assert result.audio_path.exists() and result.audio_path.stat().st_size > 1000
    assert not temp_wav.exists()
    assert result.markdown_path.exists()
    assert result.text_path.exists()
    assert result.srt_path.exists()

    # Verify load_audio_16k cleanly decodes exported MP3 (PyAV 19+ regression guard)
    decoded_mp3 = load_audio_16k(result.audio_path, sample_rate=16000)
    assert decoded_mp3.dtype == np.float32
    assert abs(decoded_mp3.size - int(16000 * 1.2)) <= 1600


def test_local_mp4_decode_and_export_preserves_original_file(tmp_path: Path):
    assert sanitize_folder_stem('My:Video/Test*01?') == "My_Video_Test_01"

    src_wav = tmp_path / "src.wav"
    _write_test_wav(src_wav, duration_sec=1.0)
    src_mp4 = tmp_path / "demo_clip.mp4"
    ffmpeg_bin = shutil.which("ffmpeg")
    assert ffmpeg_bin is not None
    subprocess.run(
        [
            ffmpeg_bin,
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=black:s=160x120:d=1",
            "-i",
            str(src_wav),
            "-c:v",
            "mpeg4",
            "-c:a",
            "aac",
            "-shortest",
            str(src_mp4),
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=True,
    )

    assert is_supported_media_file(src_mp4)
    assert not is_supported_media_file(tmp_path / "notes.txt")

    decoded = load_audio_16k(src_mp4, sample_rate=16000)
    assert decoded.dtype == np.float32
    assert abs(decoded.size - 16000) <= 2000

    meta = ExportMetadata(
        recorded_at=datetime(2026, 12, 7, 19, 30, 0),
        duration_sec=1.0,
        language="en",
        model_size="large-v3-turbo",
        device_name="本地文件：demo_clip.mp4",
        is_refined=True,
    )
    res = export_local_media_transcript(
        output_root=tmp_path / "outputs",
        source_path=src_mp4,
        segments=[Segment(0.0, 1.0, "Video transcript check.", speaker="Speaker 1")],
        meta=meta,
    )
    assert src_mp4.exists()  # original MP4 untouched
    assert res.audio_path == src_mp4
    assert res.session_dir.name == "2026-12-07_193000_demo_clip"
    assert "**[00:00] Speaker 1**：Video transcript check." in res.markdown_path.read_text(encoding="utf-8")
    assert "Speaker 1: Video transcript check." in res.text_path.read_text(encoding="utf-8")
    assert "[Speaker 1] Video transcript check." in res.srt_path.read_text(encoding="utf-8")
