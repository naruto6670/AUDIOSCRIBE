"""Export transcripts (Markdown, TXT, SRT) and FFmpeg-compressed MP3 audio."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
import re
import shutil
import subprocess
from typing import Sequence

from .text_formatter import clean_segments, format_paragraphs
from .transcriber import Segment

SUPPORTED_MEDIA_EXTENSIONS = frozenset(
    {
        ".mp3",
        ".mp4",
        ".wav",
        ".m4a",
        ".flac",
        ".ogg",
        ".aac",
        ".wma",
        ".mkv",
        ".mov",
        ".webm",
        ".avi",
        ".opus",
    }
)


def is_supported_media_file(path: Path) -> bool:
    return path.is_file() and path.suffix.lower() in SUPPORTED_MEDIA_EXTENSIONS


def sanitize_folder_stem(stem: str, max_len: int = 40) -> str:
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "_", stem).strip(" ._")
    if not cleaned:
        return "media"
    return cleaned[:max_len].rstrip(" ._") or "media"


@dataclass(frozen=True)
class ExportMetadata:
    recorded_at: datetime
    duration_sec: float
    language: str
    model_size: str
    device_name: str
    is_refined: bool
    audio_filename: str = "audio.mp3"


@dataclass(frozen=True)
class ExportResult:
    session_dir: Path
    audio_path: Path
    markdown_path: Path
    text_path: Path
    srt_path: Path
    mp3_warning: str = ""


def format_mmss(seconds: float) -> str:
    """Format seconds as MM:SS, or H:MM:SS when >= 1 hour."""
    total = max(0, int(round(seconds)))
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)
    if hours > 0:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}"


def format_srt_timestamp(seconds: float) -> str:
    """Format seconds as SRT timestamp HH:MM:SS,mmm."""
    total_ms = max(0, int(round(seconds * 1000.0)))
    hours, rem = divmod(total_ms, 3_600_000)
    minutes, rem = divmod(rem, 60_000)
    secs, ms = divmod(rem, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{ms:03d}"


def build_markdown(segments: Sequence[Segment], meta: ExportMetadata) -> str:
    ts_str = meta.recorded_at.strftime("%Y-%m-%d %H:%M:%S")
    mode_label = "高精度全篇精校" if meta.is_refined else "实时转写"
    lines = [
        f"# 音频转写记录 - {ts_str}",
        "",
        f"- **录制时长**：{format_mmss(meta.duration_sec)}",
        f"- **转写模式**：{mode_label}",
        f"- **识别语言**：{meta.language or 'auto'}",
        f"- **模型**：`{meta.model_size}`",
        f"- **采集设备**：{meta.device_name or '默认播放设备'}",
        f"- **音频文件**：`{meta.audio_filename}`",
        "",
        "---",
        "",
    ]
    paragraphs = format_paragraphs(segments)
    if not paragraphs:
        lines.append("（未识别到有效语音内容）")
    else:
        for para in paragraphs:
            if para.speaker:
                lines.append(f"**[{format_mmss(para.start)}] {para.speaker}**：{para.text}")
            else:
                lines.append(f"**[{format_mmss(para.start)}]** {para.text}")
            lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def build_plain_text(segments: Sequence[Segment]) -> str:
    paragraphs = format_paragraphs(segments)
    if not paragraphs:
        return ""
    blocks = [
        f"{para.speaker}: {para.text}" if para.speaker else para.text
        for para in paragraphs
    ]
    return "\n\n".join(blocks) + "\n"


def build_srt(segments: Sequence[Segment]) -> str:
    blocks: list[str] = []
    idx = 1
    for seg in clean_segments(segments):
        text = seg.text.strip()
        if not text:
            continue
        start = max(0.0, seg.start)
        end = max(start + 0.1, seg.end)
        body = f"[{seg.speaker}] {text}" if seg.speaker else text
        blocks.append(
            f"{idx}\n{format_srt_timestamp(start)} --> {format_srt_timestamp(end)}\n{body}\n"
        )
        idx += 1
    return "\n".join(blocks)


def convert_wav_to_mp3(wav_path: Path, mp3_path: Path) -> tuple[bool, str]:
    """Encode WAV to high-quality VBR MP3 (~190 kbps) using system FFmpeg."""
    ffmpeg_bin = shutil.which("ffmpeg")
    if not ffmpeg_bin:
        return False, "未在 PATH 中找到 ffmpeg，已保留原始 WAV 文件。"

    mp3_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        ffmpeg_bin,
        "-y",
        "-i",
        str(wav_path),
        "-vn",
        "-codec:a",
        "libmp3lame",
        "-q:a",
        "2",
        str(mp3_path),
    ]
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        proc = subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=600,
            creationflags=creationflags,
        )
    except Exception as exc:
        return False, f"FFmpeg 调用失败（已保留原始 WAV）: {exc}"

    if proc.returncode != 0 or not mp3_path.exists() or mp3_path.stat().st_size == 0:
        err_tail = (proc.stderr or "").strip().splitlines()[-1:] or ["未知错误"]
        return False, f"FFmpeg 转码失败（已保留原始 WAV）: {err_tail[0]}"

    return True, ""


def write_transcript_files(
    session_dir: Path,
    segments: Sequence[Segment],
    meta: ExportMetadata,
) -> tuple[Path, Path, Path]:
    """Write or overwrite transcript.md, transcript.txt, and transcript.srt."""
    session_dir.mkdir(parents=True, exist_ok=True)
    md_path = session_dir / "transcript.md"
    txt_path = session_dir / "transcript.txt"
    srt_path = session_dir / "transcript.srt"

    md_path.write_text(build_markdown(segments, meta), encoding="utf-8")
    txt_path.write_text(build_plain_text(segments), encoding="utf-8")
    srt_path.write_text(build_srt(segments), encoding="utf-8")
    return md_path, txt_path, srt_path


def export_session(
    output_root: Path,
    wav_path: Path,
    segments: Sequence[Segment],
    meta: ExportMetadata,
    remove_source_wav: bool = True,
    existing_session_dir: Path | None = None,
) -> ExportResult:
    """Create session folder, convert WAV->MP3, and write MD/TXT/SRT outputs."""
    session_dir = existing_session_dir or (
        Path(output_root) / meta.recorded_at.strftime("%Y-%m-%d_%H%M%S")
    )
    session_dir.mkdir(parents=True, exist_ok=True)

    mp3_path = session_dir / "audio.mp3"
    audio_final_path = mp3_path
    mp3_warning = ""

    if wav_path.exists() and wav_path.suffix.lower() == ".wav":
        ok, warn = convert_wav_to_mp3(wav_path, mp3_path)
        if ok:
            audio_final_path = mp3_path
            if remove_source_wav:
                try:
                    wav_path.unlink(missing_ok=True)
                except OSError:
                    pass
        else:
            mp3_warning = warn
            fallback_wav = session_dir / "audio.wav"
            if wav_path.resolve() != fallback_wav.resolve():
                shutil.move(str(wav_path), str(fallback_wav))
            audio_final_path = fallback_wav
    elif wav_path.exists():
        audio_final_path = wav_path

    final_meta = ExportMetadata(
        recorded_at=meta.recorded_at,
        duration_sec=meta.duration_sec,
        language=meta.language,
        model_size=meta.model_size,
        device_name=meta.device_name,
        is_refined=meta.is_refined,
        audio_filename=audio_final_path.name,
    )
    md_path, txt_path, srt_path = write_transcript_files(session_dir, segments, final_meta)

    return ExportResult(
        session_dir=session_dir,
        audio_path=audio_final_path,
        markdown_path=md_path,
        text_path=txt_path,
        srt_path=srt_path,
        mp3_warning=mp3_warning,
    )


def export_local_media_transcript(
    output_root: Path,
    source_path: Path,
    segments: Sequence[Segment],
    meta: ExportMetadata,
) -> ExportResult:
    """Write MD/TXT/SRT outputs for an imported local audio/video file without modifying it."""
    stem_slug = sanitize_folder_stem(source_path.stem)
    session_dir = Path(output_root) / f"{meta.recorded_at.strftime('%Y-%m-%d_%H%M%S')}_{stem_slug}"
    session_dir.mkdir(parents=True, exist_ok=True)

    final_meta = ExportMetadata(
        recorded_at=meta.recorded_at,
        duration_sec=meta.duration_sec,
        language=meta.language,
        model_size=meta.model_size,
        device_name=meta.device_name,
        is_refined=meta.is_refined,
        audio_filename=source_path.name,
    )
    md_path, txt_path, srt_path = write_transcript_files(session_dir, segments, final_meta)

    return ExportResult(
        session_dir=session_dir,
        audio_path=source_path,
        markdown_path=md_path,
        text_path=txt_path,
        srt_path=srt_path,
    )
