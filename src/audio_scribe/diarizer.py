"""Lightweight pure-ONNX speaker diarization using 3D-Speaker CAM++ embeddings."""

from __future__ import annotations

import os
from pathlib import Path
import re
import threading
from typing import Callable, Sequence

import numpy as np

from .transcriber import Segment, WordTiming

CAMPP_REPO_ID = "csukuangfj/speaker-embedding-models"
CAMPP_FILENAME = "3dspeaker_speech_campplus_sv_zh_en_16k-common_advanced.onnx"

_TERMINAL_PUNCT_RE = re.compile(r'[.!?。！？]["”’\'\)\]]*$')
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


def _hz_to_mel(hz: float | np.ndarray) -> np.ndarray:
    return 1127.0 * np.log(1.0 + np.asarray(hz, dtype=np.float64) / 700.0)


def _mel_to_hz(mel: float | np.ndarray) -> np.ndarray:
    return 700.0 * (np.exp(np.asarray(mel, dtype=np.float64) / 1127.0) - 1.0)


def _build_mel_filterbank(
    sample_rate: int = 16000,
    n_fft: int = 512,
    num_mel_bins: int = 80,
    low_freq: float = 20.0,
    high_freq: float = 8000.0,
) -> np.ndarray:
    """Kaldi-compatible triangular Mel filterbank matrix of shape (n_fft//2 + 1, num_mel_bins)."""
    nyquist = sample_rate / 2.0
    high = min(high_freq, nyquist)
    low_mel = float(_hz_to_mel(low_freq))
    high_mel = float(_hz_to_mel(high))

    mel_points = np.linspace(low_mel, high_mel, num_mel_bins + 2, dtype=np.float64)
    hz_points = _mel_to_hz(mel_points)

    n_bins = n_fft // 2 + 1
    fft_freqs = np.linspace(0.0, nyquist, n_bins, dtype=np.float64)
    fb = np.zeros((n_bins, num_mel_bins), dtype=np.float32)

    for m in range(num_mel_bins):
        left = hz_points[m]
        center = hz_points[m + 1]
        right = hz_points[m + 2]
        if center <= left or right <= center:
            continue
        up = (fft_freqs - left) / (center - left)
        down = (right - fft_freqs) / (right - center)
        fb[:, m] = np.maximum(0.0, np.minimum(up, down)).astype(np.float32)

    return fb


_MEL_FB_CACHE: np.ndarray | None = None
_POVEY_WIN_CACHE: np.ndarray | None = None


def compute_kaldi_fbank(
    samples_16k: np.ndarray,
    sample_rate: int = 16000,
    num_mel_bins: int = 80,
    frame_length_ms: float = 25.0,
    frame_shift_ms: float = 10.0,
    preemphasis: float = 0.97,
) -> np.ndarray:
    """Compute Kaldi-compatible 80-dim log Mel filterbank features with global-mean CMVN.

    Matches Alibaba 3D-Speaker CAM++ ONNX expected input `(1, T, 80)`.
    """
    global _MEL_FB_CACHE, _POVEY_WIN_CACHE

    wav = np.asarray(samples_16k, dtype=np.float32).reshape(-1)
    frame_len = int(round(sample_rate * frame_length_ms / 1000.0))  # 400
    frame_shift = int(round(sample_rate * frame_shift_ms / 1000.0))  # 160
    if wav.size < frame_len:
        wav = np.pad(wav, (0, frame_len - wav.size), mode="constant")

    num_frames = 1 + (wav.size - frame_len) // frame_shift
    strides = (wav.strides[0] * frame_shift, wav.strides[0])
    frames = np.lib.stride_tricks.as_strided(
        wav, shape=(num_frames, frame_len), strides=strides
    ).copy()

    # Kaldi per-frame DC offset removal
    frames -= frames.mean(axis=1, keepdims=True)

    # Kaldi pre-emphasis
    if preemphasis > 0.0:
        shifted = np.empty_like(frames)
        shifted[:, 0] = frames[:, 0]
        shifted[:, 1:] = frames[:, :-1]
        frames -= preemphasis * shifted

    # Povey window
    if _POVEY_WIN_CACHE is None or _POVEY_WIN_CACHE.size != frame_len:
        n = np.arange(frame_len, dtype=np.float64)
        hann = 0.5 - 0.5 * np.cos(2.0 * np.pi * n / float(frame_len - 1))
        _POVEY_WIN_CACHE = np.power(np.maximum(hann, 0.0), 0.85).astype(np.float32)
    frames *= _POVEY_WIN_CACHE[None, :]

    # Power spectrum -> 80-bin log Mel filterbank
    n_fft = 512
    spec = np.fft.rfft(frames, n=n_fft, axis=1)
    power = (spec.real ** 2 + spec.imag ** 2).astype(np.float32)

    if _MEL_FB_CACHE is None:
        _MEL_FB_CACHE = _build_mel_filterbank(
            sample_rate=sample_rate, n_fft=n_fft, num_mel_bins=num_mel_bins
        )
    mel_energy = np.matmul(power, _MEL_FB_CACHE)
    feats = np.log(np.maximum(mel_energy, 1e-10)).astype(np.float32)

    # Utterance-level global-mean CMVN (required by CAM++ ONNX metadata)
    feats -= feats.mean(axis=0, keepdims=True)
    return feats[None, :, :]  # (1, T, 80)


def split_segments_by_sentences(segments: Sequence[Segment]) -> list[Segment]:
    """Split multi-sentence Whisper segments into single sentences using word timings.

    This ensures speaker turns inside a single Whisper segment (e.g. Host A ends a sentence
    and Host B immediately replies) get their own accurate [start, end] span for diarization.
    """
    out: list[Segment] = []
    for seg in segments:
        if not seg.text or not seg.text.strip():
            continue
        if not seg.words:
            out.append(seg)
            continue

        cur_words: list[WordTiming] = []
        for w in seg.words:
            cur_words.append(w)
            token = w.word.strip()
            if not token:
                continue
            if _TERMINAL_PUNCT_RE.search(token) and not any(
                token.endswith(abbr) for abbr in _ABBREV_ENDINGS
            ):
                text = "".join(item.word for item in cur_words).strip()
                if text:
                    out.append(
                        Segment(
                            start=cur_words[0].start,
                            end=max(cur_words[0].start + 0.05, cur_words[-1].end),
                            text=text,
                            words=tuple(cur_words),
                        )
                    )
                cur_words = []

        if cur_words:
            text = "".join(item.word for item in cur_words).strip()
            if text:
                out.append(
                    Segment(
                        start=cur_words[0].start,
                        end=max(cur_words[0].start + 0.05, cur_words[-1].end),
                        text=text,
                        words=tuple(cur_words),
                    )
                )
    return out


def cluster_embeddings(
    embeddings: np.ndarray,
    num_speakers: int = 0,
    similarity_threshold: float = 0.25,
    max_auto_speakers: int = 6,
) -> list[int]:
    """Complete-linkage agglomerative clustering + spherical k-means refinement.

    Complete-linkage uses the minimum pairwise cosine similarity between two clusters,
    preventing two distinct speakers from prematurely merging before outliers attach.
    A subsequent spherical k-means pass guarantees every item sits in its nearest centroid.
    """
    n = int(embeddings.shape[0])
    if n == 0:
        return []
    if n == 1 or num_speakers == 1:
        return [0] * n

    norms = np.linalg.norm(embeddings, axis=1, keepdims=True)
    emb = embeddings / np.maximum(norms, 1e-10)
    sim_matrix = np.matmul(emb, emb.T)

    clusters: list[list[int]] = [[i] for i in range(n)]
    target_k = max(1, min(int(num_speakers), n)) if num_speakers > 0 else 1

    while len(clusters) > target_k:
        best_sim = -2.0
        best_pair = (-1, -1)
        m = len(clusters)
        for i in range(m):
            idx_i = clusters[i]
            for j in range(i + 1, m):
                idx_j = clusters[j]
                # Complete linkage: minimum cosine similarity between cluster i and j
                min_sim = float(sim_matrix[np.ix_(idx_i, idx_j)].min())
                if min_sim > best_sim:
                    best_sim = min_sim
                    best_pair = (i, j)

        if best_pair[0] < 0:
            break
        if (
            num_speakers == 0
            and best_sim < similarity_threshold
            and len(clusters) <= max_auto_speakers
        ):
            break

        i, j = best_pair
        clusters[i] = clusters[i] + clusters[j]
        clusters.pop(j)

    # Auto-mode singleton absorption: attach stray 1-sentence clusters to their closest
    # multi-sentence speaker cluster (without ever merging two established speaker clusters)
    if num_speakers == 0 and len(clusters) > 2:
        multi = [c for c in clusters if len(c) >= 2]
        singles = [c for c in clusters if len(c) == 1]
        if multi and singles:
            multi_centroids = []
            for members in multi:
                mv = emb[members].mean(axis=0)
                multi_centroids.append(mv / max(float(np.linalg.norm(mv)), 1e-10))
            remaining_singles: list[list[int]] = []
            for sc in singles:
                sv = emb[sc[0]]
                sims = [float(np.dot(sv, mc)) for mc in multi_centroids]
                best_m = int(np.argmax(sims))
                if sims[best_m] >= similarity_threshold:
                    multi[best_m] = multi[best_m] + sc
                else:
                    remaining_singles.append(sc)
            clusters = multi + remaining_singles

    # Spherical K-Means refinement pass (keeps K fixed, tightens assignments)
    k = len(clusters)
    if k > 1:
        labels_arr = np.zeros(n, dtype=np.int32)
        for cid, members in enumerate(clusters):
            labels_arr[members] = cid

        for _ in range(8):
            centroids = np.zeros((k, emb.shape[1]), dtype=np.float32)
            for cid in range(k):
                mask = labels_arr == cid
                if not np.any(mask):
                    continue
                mean_v = emb[mask].mean(axis=0)
                centroids[cid] = mean_v / max(float(np.linalg.norm(mean_v)), 1e-10)

            new_labels = np.argmax(np.matmul(emb, centroids.T), axis=1).astype(np.int32)
            if np.array_equal(new_labels, labels_arr):
                break
            # Only accept if no cluster collapses when num_speakers is explicitly fixed
            if num_speakers > 0 and len(set(new_labels.tolist())) < k:
                break
            labels_arr = new_labels

        # Rebuild cluster list from refined labels
        refined: dict[int, list[int]] = {}
        for idx, cid in enumerate(labels_arr.tolist()):
            refined.setdefault(cid, []).append(idx)
        clusters = list(refined.values())

    # Order clusters by earliest segment index so Speaker 1 is always first to speak
    clusters.sort(key=lambda members: min(members))
    labels = [0] * n
    for cid, members in enumerate(clusters):
        for idx in members:
            labels[idx] = cid
    return labels


StatusCallback = Callable[[str], None]


class SpeakerDiarizer:
    """Thread-safe ONNX speaker embedding extractor and turn-level diarizer."""

    def __init__(self, model_cache_dir: Path) -> None:
        self.model_cache_dir = Path(model_cache_dir)
        self._lock = threading.Lock()
        self._session = None
        self._input_name = "x"

    def _download_model(
        self,
        use_hf_mirror: bool,
        hf_mirror_url: str,
        status_cb: StatusCallback | None = None,
    ) -> Path:
        self.model_cache_dir.mkdir(parents=True, exist_ok=True)
        cache_str = str(self.model_cache_dir.resolve())
        os.environ["HF_HOME"] = cache_str
        os.environ["HF_HUB_CACHE"] = cache_str
        os.environ["HF_XET_CACHE"] = str((self.model_cache_dir / "xet").resolve())
        os.environ["XDG_CACHE_HOME"] = cache_str
        os.environ["HF_HUB_DISABLE_SYMLINKS_WARNING"] = "1"

        endpoints: list[tuple[str, str | None]] = (
            [("镜像源", hf_mirror_url), ("官方源", None)]
            if use_hf_mirror and hf_mirror_url
            else [("官方源", None), ("镜像源", "https://hf-mirror.com")]
        )

        from huggingface_hub import hf_hub_download

        last_exc: Exception | None = None
        for label, endpoint in endpoints:
            if endpoint:
                os.environ["HF_ENDPOINT"] = endpoint
            else:
                os.environ.pop("HF_ENDPOINT", None)
            if status_cb:
                status_cb(f"正在加载声纹识别模型（CAM++ / {label}）…")
            try:
                path = hf_hub_download(
                    repo_id=CAMPP_REPO_ID,
                    filename=CAMPP_FILENAME,
                    cache_dir=cache_str,
                )
                return Path(path)
            except Exception as exc:
                last_exc = exc
        assert last_exc is not None
        raise last_exc

    def ensure_loaded(
        self,
        use_hf_mirror: bool = True,
        hf_mirror_url: str = "https://hf-mirror.com",
        status_cb: StatusCallback | None = None,
    ) -> None:
        with self._lock:
            if self._session is not None:
                return
            model_path = self._download_model(
                use_hf_mirror=use_hf_mirror,
                hf_mirror_url=hf_mirror_url,
                status_cb=status_cb,
            )
            import onnxruntime as ort

            opts = ort.SessionOptions()
            opts.intra_op_num_threads = max(1, min(4, os.cpu_count() or 2))
            self._session = ort.InferenceSession(
                str(model_path),
                sess_options=opts,
                providers=["CPUExecutionProvider"],
            )
            self._input_name = self._session.get_inputs()[0].name

    def extract_embedding(self, audio_16k: np.ndarray) -> np.ndarray:
        """Extract an L2-normalized 192-dim speaker embedding from 16kHz mono float32 audio."""
        if self._session is None:
            raise RuntimeError("声纹模型尚未加载")
        # Cap individual clip to 8s centered for speed & stability
        max_samples = 16000 * 8
        clip = audio_16k
        if clip.size > max_samples:
            offset = (clip.size - max_samples) // 2
            clip = clip[offset : offset + max_samples]

        feats = compute_kaldi_fbank(clip, sample_rate=16000)
        outputs = self._session.run(None, {self._input_name: feats})
        emb = np.asarray(outputs[0], dtype=np.float32).reshape(-1)
        norm = float(np.linalg.norm(emb))
        if norm > 1e-10:
            emb = emb / norm
        return emb

    def diarize_segments(
        self,
        audio_16k: np.ndarray,
        segments: Sequence[Segment],
        num_speakers: int = 0,
        similarity_threshold: float = 0.25,
        min_anchor_sec: float = 1.6,
        sample_rate: int = 16000,
    ) -> list[Segment]:
        """Split segments into sentences and assign Speaker 1 / Speaker 2 / ... labels.

        Uses longer anchor sentences (>= min_anchor_sec) to build stable speaker centroids,
        then assigns shorter interjections to the closest centroid so brief remarks like
        "Oh, absolutely." never spawn spurious extra speakers.
        """
        sentence_segs = split_segments_by_sentences(segments)
        if not sentence_segs:
            return []

        if audio_16k.size == 0:
            return [
                Segment(start=s.start, end=s.end, text=s.text, speaker="Speaker 1", words=s.words)
                for s in sentence_segs
            ]

        with self._lock:
            if self._session is None:
                raise RuntimeError("声纹模型尚未加载")

            all_embs: dict[int, tuple[float, np.ndarray]] = {}
            for idx, seg in enumerate(sentence_segs):
                start_i = max(0, int(round(seg.start * sample_rate)))
                end_i = min(audio_16k.size, int(round(seg.end * sample_rate)))
                dur = (end_i - start_i) / float(sample_rate)
                if dur < 0.35:
                    continue
                clip = audio_16k[start_i:end_i]
                all_embs[idx] = (dur, self.extract_embedding(clip))

        if not all_embs:
            return [
                Segment(start=s.start, end=s.end, text=s.text, speaker="Speaker 1", words=s.words)
                for s in sentence_segs
            ]

        # Select stable long sentences as clustering anchors (fallback to >= 0.7s if needed)
        anchor_indices = [idx for idx, (dur, _) in all_embs.items() if dur >= min_anchor_sec]
        min_needed = max(2, num_speakers) if num_speakers > 0 else 2
        if len(anchor_indices) < min_needed:
            anchor_indices = [idx for idx, (dur, _) in all_embs.items() if dur >= 0.70]
        if not anchor_indices:
            anchor_indices = list(all_embs.keys())

        anchor_matrix = np.stack([all_embs[idx][1] for idx in anchor_indices], axis=0)
        cluster_ids = cluster_embeddings(
            anchor_matrix,
            num_speakers=num_speakers,
            similarity_threshold=similarity_threshold,
        )

        # Compute speaker centroids from anchors
        num_clusters = max(cluster_ids) + 1
        centroids = np.zeros((num_clusters, anchor_matrix.shape[1]), dtype=np.float32)
        for cid in range(num_clusters):
            members = anchor_matrix[[i for i, c in enumerate(cluster_ids) if c == cid]]
            mean_v = members.mean(axis=0)
            norm = float(np.linalg.norm(mean_v))
            centroids[cid] = mean_v / max(norm, 1e-10)

        assigned: list[int | None] = [None] * len(sentence_segs)
        for list_pos, seg_idx in enumerate(anchor_indices):
            assigned[seg_idx] = cluster_ids[list_pos]

        # Assign shorter sentences via nearest speaker centroid (or temporal neighbor)
        for idx, seg in enumerate(sentence_segs):
            if assigned[idx] is not None:
                continue
            if idx in all_embs:
                _, emb = all_embs[idx]
                sims = np.matmul(centroids, emb)
                best_cid = int(np.argmax(sims))
                if float(sims[best_cid]) >= 0.22:
                    assigned[idx] = best_cid
                    continue

            prev_idx = next((p for p in range(idx - 1, -1, -1) if assigned[p] is not None), None)
            next_idx = next(
                (q for q in range(idx + 1, len(sentence_segs)) if assigned[q] is not None), None
            )
            if prev_idx is not None and next_idx is not None:
                prev_gap = max(0.0, seg.start - sentence_segs[prev_idx].end)
                next_gap = max(0.0, sentence_segs[next_idx].start - seg.end)
                assigned[idx] = assigned[next_idx] if next_gap <= prev_gap + 0.15 else assigned[prev_idx]
            elif prev_idx is not None:
                assigned[idx] = assigned[prev_idx]
            elif next_idx is not None:
                assigned[idx] = assigned[next_idx]
            else:
                assigned[idx] = 0

        # Final pass: renumber chronologically across all sentences so Speaker 1 appears first
        remap: dict[int, int] = {}
        next_num = 1
        labeled: list[Segment] = []
        for idx, seg in enumerate(sentence_segs):
            raw_cid = assigned[idx] if assigned[idx] is not None else 0
            if raw_cid not in remap:
                remap[raw_cid] = next_num
                next_num += 1
            labeled.append(
                Segment(
                    start=seg.start,
                    end=seg.end,
                    text=seg.text,
                    speaker=f"Speaker {remap[raw_cid]}",
                    words=seg.words,
                )
            )
        return labeled
