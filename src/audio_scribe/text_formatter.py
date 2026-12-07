"""Sentence merging, hallucination filtering, and readable paragraph formatting."""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Sequence

from .transcriber import Segment

# Common isolated Whisper hallucinations emitted during trailing silence
_SILENCE_HALLUCINATIONS = {
    "you",
    "you.",
    "thank you",
    "thank you.",
    "thanks for watching",
    "thanks for watching.",
    "thank you for watching",
    "thank you for watching.",
    "bye",
    "bye.",
    "subtitle by",
    "谢谢观看",
    "感谢观看",
    "请订阅",
}

_SENTENCE_END_RE = re.compile(r'([.!?。！？]+["”’\'\)\]]*)(?=\s|$)')
_ENDS_WITH_TERMINAL_RE = re.compile(r'[.!?。！？]["”’\'\)\]]*$')
_CJK_CHAR_RE = re.compile(r"[\u4e00-\u9fff\u3000-\u303f\uff00-\uffef]")

# Common abbreviations that end in '.' but are not sentence endings
_ABBREV_ENDINGS = (
    "Mr.",
    "Mrs.",
    "Ms.",
    "Dr.",
    "Prof.",
    "Sr.",
    "Jr.",
    "vs.",
    "etc.",
    "e.g.",
    "i.e.",
    "U.S.",
    "U.K.",
    "St.",
    "No.",
)


@dataclass(frozen=True)
class FormattedParagraph:
    start: float
    end: float
    text: str
    speaker: str = ""


def _needs_space(left: str, right: str) -> bool:
    if not left or not right:
        return False
    last_ch = left[-1]
    first_ch = right[0]
    if last_ch.isspace() or first_ch.isspace():
        return False
    # No space between CJK characters or before CJK punctuation
    if _CJK_CHAR_RE.match(last_ch) or _CJK_CHAR_RE.match(first_ch):
        return False
    # No space before English punctuation
    if first_ch in ",.;:!?)]}%":
        return False
    return True


def _join_texts(parts: Sequence[str]) -> str:
    out = ""
    for part in parts:
        p = part.strip()
        if not p:
            continue
        if not out:
            out = p
        elif _needs_space(out, p):
            out = f"{out} {p}"
        else:
            out = f"{out}{p}"
    return out


def clean_segments(segments: Sequence[Segment]) -> list[Segment]:
    """Remove empty segments and obvious isolated Whisper silence hallucinations."""
    cleaned: list[Segment] = []
    segs = [s for s in segments if s.text and s.text.strip()]
    total = len(segs)

    for idx, seg in enumerate(segs):
        text = re.sub(r"\s+", " ", seg.text.strip())
        norm = text.lower()
        duration = max(0.0, seg.end - seg.start)

        prev_gap = (seg.start - segs[idx - 1].end) if idx > 0 else 0.0
        next_gap = (segs[idx + 1].start - seg.end) if idx + 1 < total else 99.0

        # Drop tiny isolated phantom phrases after a long pause or at tail
        if norm in _SILENCE_HALLUCINATIONS and (
            prev_gap >= 2.0 or (idx >= total - 2 and duration <= 2.5 and next_gap >= 1.5)
        ):
            continue

        # Drop exact back-to-back duplicate hallucination loops (e.g. "you" -> "you")
        if cleaned and cleaned[-1].text.strip().lower() == norm and len(norm) <= 20:
            continue

        cleaned.append(
            Segment(
                start=seg.start,
                end=seg.end,
                text=text,
                speaker=seg.speaker,
                words=seg.words,
            )
        )
    return cleaned


def _split_sentences(text: str) -> list[str]:
    """Split text into sentences while respecting common English abbreviations."""
    if not text:
        return []
    pieces: list[str] = []
    start = 0
    for m in _SENTENCE_END_RE.finditer(text):
        end = m.end()
        candidate = text[start:end].strip()
        if any(candidate.endswith(abbr) for abbr in _ABBREV_ENDINGS):
            continue
        if candidate:
            pieces.append(candidate)
        start = end
    tail = text[start:].strip()
    if tail:
        pieces.append(tail)
    return pieces


def format_paragraphs(
    segments: Sequence[Segment],
    pause_break_sec: float = 1.4,
    max_chars: int = 360,
    max_sentences: int = 3,
) -> list[FormattedParagraph]:
    """Merge mid-sentence Whisper segments into clean, readable paragraphs.

    - Never breaks in the middle of a sentence when punctuation is present.
    - Starts a new paragraph on meaningful speaker/topic pauses (>= pause_break_sec)
      or once a paragraph reaches comfortable reading length (~2-3 sentences).
    """
    segs = clean_segments(segments)
    if not segs:
        return []

    # Step 1: Assemble complete sentences with approximate start/end timestamps & speaker
    sentences: list[tuple[float, float, str, float, str]] = []  # (start, end, text, gap, speaker)
    pending_parts: list[str] = []
    pending_start = segs[0].start
    pending_end = segs[0].end
    pending_gap_before = 0.0
    pending_speaker = segs[0].speaker

    for idx, seg in enumerate(segs):
        gap = max(0.0, seg.start - segs[idx - 1].end) if idx > 0 else 0.0
        speaker_changed = bool(pending_parts and seg.speaker != pending_speaker)

        # Flush pending fragment on speaker turn or long pause
        if pending_parts and (speaker_changed or gap >= max(2.2, pause_break_sec * 1.5)):
            sentences.append(
                (
                    pending_start,
                    pending_end,
                    _join_texts(pending_parts),
                    pending_gap_before,
                    pending_speaker,
                )
            )
            pending_parts = []

        if not pending_parts:
            pending_start = seg.start
            pending_gap_before = gap
            pending_speaker = seg.speaker

        seg_pieces = _split_sentences(seg.text)
        if not seg_pieces:
            continue

        for p_idx, piece in enumerate(seg_pieces):
            pending_parts.append(piece)
            pending_end = seg.end
            is_complete = bool(_ENDS_WITH_TERMINAL_RE.search(piece))
            if is_complete:
                sentences.append(
                    (
                        pending_start,
                        pending_end,
                        _join_texts(pending_parts),
                        pending_gap_before,
                        pending_speaker,
                    )
                )
                pending_parts = []
                pending_gap_before = 0.0
                if p_idx + 1 < len(seg_pieces):
                    frac = (p_idx + 1) / float(len(seg_pieces))
                    pending_start = seg.start + (seg.end - seg.start) * frac
                    pending_speaker = seg.speaker

    if pending_parts:
        sentences.append(
            (
                pending_start,
                pending_end,
                _join_texts(pending_parts),
                pending_gap_before,
                pending_speaker,
            )
        )

    # Step 2: Group complete sentences into readable paragraphs (always break on speaker turn)
    paragraphs: list[FormattedParagraph] = []
    cur_texts: list[str] = []
    cur_start = sentences[0][0]
    cur_end = sentences[0][1]
    cur_speaker = sentences[0][4]
    cur_len = 0

    for s_start, s_end, s_text, gap_before, s_speaker in sentences:
        should_break = False
        if cur_texts:
            if s_speaker != cur_speaker:
                should_break = True
            elif gap_before >= pause_break_sec:
                should_break = True
            elif len(cur_texts) >= max_sentences:
                should_break = True
            elif cur_len + len(s_text) > max_chars:
                should_break = True

        if should_break:
            paragraphs.append(
                FormattedParagraph(
                    start=cur_start,
                    end=cur_end,
                    text=_join_texts(cur_texts),
                    speaker=cur_speaker,
                )
            )
            cur_texts = []
            cur_len = 0

        if not cur_texts:
            cur_start = s_start
            cur_speaker = s_speaker
        cur_texts.append(s_text)
        cur_end = s_end
        cur_len += len(s_text) + 1

    if cur_texts:
        paragraphs.append(
            FormattedParagraph(
                start=cur_start,
                end=cur_end,
                text=_join_texts(cur_texts),
                speaker=cur_speaker,
            )
        )

    return paragraphs
