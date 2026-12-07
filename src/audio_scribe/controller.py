"""Qt controller orchestrating recording, live chunk transcription, refine, and export."""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from pathlib import Path
import queue
import threading
import time

import numpy as np
from PySide6.QtCore import QObject, QTimer, Signal

from .audio_capture import AudioDeviceInfo, LoopbackRecorder, list_loopback_devices
from .config import AppConfig
from .cuda_env import detect_compute_device
from .diarizer import SpeakerDiarizer
from .exporter import (
    ExportMetadata,
    ExportResult,
    export_local_media_transcript,
    export_session,
    is_supported_media_file,
    write_transcript_files,
)
from .transcriber import Segment, WhisperEngine, load_audio_16k
from .vad_chunker import LiveVadChunker, SpeechChunk


class AppState(str, Enum):
    IDLE = "idle"
    LOADING_MODEL = "loading_model"
    RECORDING = "recording"
    REFINING = "refining"
    EXPORTING = "exporting"


class ScribeController(QObject):
    state_changed = Signal(str)
    status_message = Signal(str)
    device_badge_updated = Signal(str, bool)  # (label, is_gpu)
    level_updated = Signal(float, float)      # (rms, db)
    timer_updated = Signal(float, float, bool)  # (elapsed_sec, silence_sec, has_speech)
    live_segments_added = Signal(list)        # list[Segment]
    transcript_replaced = Signal(list, bool)  # (list[Segment], is_refined)
    refine_progress = Signal(int)             # 0..100
    export_completed = Signal(object)         # ExportResult
    error_occurred = Signal(str)

    def __init__(self, config: AppConfig, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.config = config
        self._state = AppState.IDLE
        self._engine = WhisperEngine(Path(config.model_cache_dir))
        self._diarizer = SpeakerDiarizer(Path(config.model_cache_dir))

        self._recorder: LoopbackRecorder | None = None
        self._chunker: LiveVadChunker | None = None
        self._chunk_lock = threading.Lock()
        self._live_queue: queue.Queue[SpeechChunk | None] = queue.Queue()
        self._live_worker_thread: threading.Thread | None = None
        self._live_stop_event = threading.Event()

        self._live_segments: list[Segment] = []
        self._current_segments: list[Segment] = []
        self._is_refined = False

        self._session_started_at: datetime | None = None
        self._session_device_name: str = ""
        self._session_temp_wav: Path | None = None
        self._last_export: ExportResult | None = None
        self._last_duration_sec: float = 0.0

        self._current_rms = 0.0
        self._current_db = -60.0
        self._stop_requested = False

        # 100ms watchdog handles UI elapsed clock, meter decay, and WASAPI idle silence
        self._watchdog = QTimer(self)
        self._watchdog.setInterval(100)
        self._watchdog.timeout.connect(self._on_watchdog_tick)

    @property
    def state(self) -> AppState:
        return self._state

    @property
    def last_export(self) -> ExportResult | None:
        return self._last_export

    @property
    def current_segments(self) -> list[Segment]:
        return list(self._current_segments)

    def _set_state(self, new_state: AppState) -> None:
        self._state = new_state
        self.state_changed.emit(new_state.value)

    def probe_compute_device_async(self) -> None:
        def _run() -> None:
            info = detect_compute_device()
            try:
                self.device_badge_updated.emit(info.label, info.device == "cuda")
                if info.warning:
                    self.status_message.emit(info.warning)
                else:
                    self.status_message.emit(f"就绪 · 检测到 {info.label}")
            except RuntimeError:
                pass

        threading.Thread(target=_run, daemon=True, name="gpu-probe").start()

    def refresh_devices(self) -> list[AudioDeviceInfo]:
        try:
            return list_loopback_devices()
        except Exception as exc:
            self.error_occurred.emit(f"枚举系统播放设备失败: {exc}")
            return []

    def start_recording(self, device: AudioDeviceInfo) -> None:
        if self._state != AppState.IDLE:
            return

        self._stop_requested = False
        self._live_segments = []
        self._current_segments = []
        self._is_refined = False
        self._session_started_at = datetime.now()
        self._session_device_name = device.display_name
        self._last_duration_sec = 0.0
        self.transcript_replaced.emit([], False)
        self.refine_progress.emit(0)
        self._set_state(AppState.LOADING_MODEL)

        model_size = self.config.model_size
        use_mirror = self.config.use_hf_mirror
        mirror_url = self.config.hf_mirror_url
        auto_stop_sec = (
            float(self.config.silence_stop_seconds)
            if self.config.auto_stop_on_silence
            else None
        )

        def _startup() -> None:
            try:
                info = self._engine.ensure_loaded(
                    model_size=model_size,
                    use_hf_mirror=use_mirror,
                    hf_mirror_url=mirror_url,
                    status_cb=lambda msg: self.status_message.emit(msg),
                )
                self.device_badge_updated.emit(info.label, info.device == "cuda")
                if info.warning:
                    self.status_message.emit(info.warning)

                if self._stop_requested:
                    self._set_state(AppState.IDLE)
                    self.status_message.emit("已取消录制")
                    return

                temp_dir = Path(self.config.output_dir) / "_tmp"
                temp_dir.mkdir(parents=True, exist_ok=True)
                stamp = self._session_started_at.strftime("%Y%m%d_%H%M%S")
                self._session_temp_wav = temp_dir / f"recording_{stamp}.wav"

                self._chunker = LiveVadChunker(
                    sample_rate=16000,
                    auto_stop_silence_sec=auto_stop_sec,
                )
                self._drain_live_queue()
                self._live_stop_event.clear()
                self._live_worker_thread = threading.Thread(
                    target=self._live_worker_loop,
                    args=(self.config.language,),
                    daemon=True,
                    name="live-whisper",
                )
                self._live_worker_thread.start()

                self._recorder = LoopbackRecorder(
                    device=device,
                    wav_path=self._session_temp_wav,
                    on_frame=self._on_audio_frame,
                    on_error=lambda msg: self.error_occurred.emit(msg),
                )
                self._recorder.start()
                self._set_state(AppState.RECORDING)
                self.status_message.emit(
                    f"正在内录系统声音：{device.display_name}（播放音频后将自动出字幕）"
                )
            except Exception as exc:
                self._cleanup_after_failure()
                self.error_occurred.emit(f"启动录制失败: {exc}")
                self._set_state(AppState.IDLE)

        threading.Thread(target=_startup, daemon=True, name="record-start").start()

    def start_watchdog(self) -> None:
        if not self._watchdog.isActive():
            self._watchdog.start()

    def stop_watchdog(self) -> None:
        if self._watchdog.isActive():
            self._watchdog.stop()

    def _on_audio_frame(self, samples_16k: np.ndarray, rms: float, db: float) -> None:
        self._current_rms = rms
        self._current_db = db
        self.level_updated.emit(rms, db)

        with self._chunk_lock:
            chunker = self._chunker
            if chunker is None:
                return
            update = chunker.feed(samples_16k, rms=rms)

        for chunk in update.chunks:
            self._live_queue.put(chunk)

        if update.should_auto_stop and not self._stop_requested:
            self.stop_recording(auto_stopped=True)

    def _on_watchdog_tick(self) -> None:
        if self._state != AppState.RECORDING or self._recorder is None:
            return

        now = time.monotonic()
        elapsed = max(0.0, now - self._recorder.started_monotonic)
        idle_gap = now - self._recorder.last_callback_monotonic

        # Smoothly decay meter when WASAPI stops emitting callbacks during silence
        if idle_gap > 0.15:
            self._current_rms *= 0.55
            if self._current_rms < 0.001:
                self._current_rms = 0.0
                self._current_db = -60.0
            else:
                self._current_db = max(-60.0, self._current_db - 6.0)
            self.level_updated.emit(self._current_rms, self._current_db)

        silence_sec = 0.0
        has_speech = False
        should_stop = False
        chunks_to_queue: list[SpeechChunk] = []

        with self._chunk_lock:
            chunker = self._chunker
            if chunker is not None:
                if idle_gap > 0.25:
                    upd = chunker.tick_idle(0.1)
                    chunks_to_queue = upd.chunks
                    should_stop = upd.should_auto_stop
                    silence_sec = upd.silence_elapsed_sec
                    has_speech = upd.has_detected_speech
                else:
                    silence_sec = chunker.post_speech_silence_sec
                    has_speech = chunker.has_detected_speech

        for chunk in chunks_to_queue:
            self._live_queue.put(chunk)

        self.timer_updated.emit(elapsed, silence_sec, has_speech)

        if should_stop and not self._stop_requested:
            self.stop_recording(auto_stopped=True)

    def _live_worker_loop(self, language: str) -> None:
        while not self._live_stop_event.is_set():
            try:
                chunk = self._live_queue.get(timeout=0.15)
            except queue.Empty:
                continue
            if chunk is None:
                break
            if self._live_stop_event.is_set():
                break
            try:
                segs = self._engine.transcribe_live_chunk(
                    chunk.audio,
                    offset_sec=chunk.start_sec,
                    language=language,
                )
                if segs and not self._live_stop_event.is_set():
                    self._live_segments.extend(segs)
                    self._current_segments = list(self._live_segments)
                    self.live_segments_added.emit(segs)
            except Exception as exc:
                self.status_message.emit(f"实时字幕片段跳过: {exc}")

    def _drain_live_queue(self) -> None:
        while True:
            try:
                self._live_queue.get_nowait()
            except queue.Empty:
                break

    def stop_recording(self, auto_stopped: bool = False) -> None:
        if self._state == AppState.LOADING_MODEL:
            self._stop_requested = True
            self.status_message.emit("正在取消启动…")
            return

        if self._state != AppState.RECORDING or self._stop_requested:
            return
        self._stop_requested = True

        reason = "检测到持续静音，已自动停止录制" if auto_stopped else "已停止录制"
        self.status_message.emit(f"{reason}，正在整理录音文件…")
        self.level_updated.emit(0.0, -60.0)

        auto_refine = self.config.auto_refine_on_stop
        enable_diarization = self.config.enable_diarization
        speaker_count = self.config.speaker_count
        use_mirror = self.config.use_hf_mirror
        mirror_url = self.config.hf_mirror_url
        language = self.config.language
        model_size = self.config.model_size
        output_root = Path(self.config.output_dir)

        def _finalize() -> None:
            try:
                recorder = self._recorder
                self._recorder = None
                stats = recorder.stop() if recorder is not None else None

                # Flush tail speech chunk if user wants live-only transcript
                if not auto_refine:
                    with self._chunk_lock:
                        tail_chunks = self._chunker.flush() if self._chunker else []
                    for c in tail_chunks:
                        self._live_queue.put(c)
                    self._live_queue.put(None)
                    if self._live_worker_thread and self._live_worker_thread.is_alive():
                        self._live_worker_thread.join(timeout=15.0)
                else:
                    # Cancel pending draft live chunks immediately for full-audio refine
                    self._live_stop_event.set()
                    self._drain_live_queue()
                    self._live_queue.put(None)
                    if self._live_worker_thread and self._live_worker_thread.is_alive():
                        self._live_worker_thread.join(timeout=10.0)

                self._chunker = None

                if stats is None or stats.total_frames == 0 or not stats.wav_path.exists():
                    if stats and stats.wav_path.exists():
                        stats.wav_path.unlink(missing_ok=True)
                    self.status_message.emit(
                        "未捕获到系统声音（0 秒），请确认选中的播放设备正确且音频正在播放。"
                    )
                    self._set_state(AppState.IDLE)
                    return

                self._last_duration_sec = stats.duration_sec
                final_segments = list(self._live_segments)
                detected_lang = language
                is_refined = False

                if auto_refine:
                    self._set_state(AppState.REFINING)
                    self.status_message.emit("正在使用本地模型进行全篇高精度精校…")
                    res = self._engine.transcribe_full_file(
                        stats.wav_path,
                        language=language,
                        progress_cb=lambda pct, _txt: self.refine_progress.emit(pct),
                    )
                    final_segments = res.segments
                    detected_lang = res.language
                    is_refined = True

                    if enable_diarization and final_segments:
                        final_segments = self._apply_diarization(
                            stats.wav_path,
                            final_segments,
                            speaker_count=speaker_count,
                            use_mirror=use_mirror,
                            mirror_url=mirror_url,
                        )

                    self._current_segments = list(final_segments)
                    self._is_refined = True
                    self.transcript_replaced.emit(final_segments, True)

                self._set_state(AppState.EXPORTING)
                self.status_message.emit("正在通过 FFmpeg 压制 MP3 并导出文稿…")
                meta = ExportMetadata(
                    recorded_at=self._session_started_at or datetime.now(),
                    duration_sec=stats.duration_sec,
                    language=detected_lang,
                    model_size=model_size,
                    device_name=self._session_device_name,
                    is_refined=is_refined,
                )
                export_res = export_session(
                    output_root=output_root,
                    wav_path=stats.wav_path,
                    segments=final_segments,
                    meta=meta,
                    remove_source_wav=True,
                )
                self._last_export = export_res
                self.export_completed.emit(export_res)

                suffix = f"（提示：{export_res.mp3_warning}）" if export_res.mp3_warning else ""
                self.status_message.emit(
                    f"完成！已保存至 {export_res.session_dir}{suffix}"
                )
            except Exception as exc:
                self.error_occurred.emit(f"停止或导出过程中发生错误: {exc}")
            finally:
                self._stop_requested = False
                self._set_state(AppState.IDLE)

        threading.Thread(target=_finalize, daemon=True, name="record-finalize").start()

    def refine_last_recording(self) -> None:
        """Re-run high-precision transcription on the latest exported audio file."""
        if self._state != AppState.IDLE:
            return
        if self._last_export is None or not self._last_export.audio_path.exists():
            self.error_occurred.emit("当前没有可重新精校的录音文件。")
            return

        audio_path = self._last_export.audio_path
        session_dir = self._last_export.session_dir
        model_size = self.config.model_size
        language = self.config.language
        enable_diarization = self.config.enable_diarization
        speaker_count = self.config.speaker_count
        use_mirror = self.config.use_hf_mirror
        mirror_url = self.config.hf_mirror_url

        self._set_state(AppState.REFINING)
        self.refine_progress.emit(0)

        def _run_refine() -> None:
            try:
                info = self._engine.ensure_loaded(
                    model_size=model_size,
                    use_hf_mirror=use_mirror,
                    hf_mirror_url=mirror_url,
                    status_cb=lambda msg: self.status_message.emit(msg),
                )
                self.device_badge_updated.emit(info.label, info.device == "cuda")
                self.status_message.emit(f"正在重新高精度精校：{audio_path.name}…")

                res = self._engine.transcribe_full_file(
                    audio_path,
                    language=language,
                    progress_cb=lambda pct, _txt: self.refine_progress.emit(pct),
                )
                final_segments = res.segments
                if enable_diarization and final_segments:
                    final_segments = self._apply_diarization(
                        audio_path,
                        final_segments,
                        speaker_count=speaker_count,
                        use_mirror=use_mirror,
                        mirror_url=mirror_url,
                    )
                self._current_segments = list(final_segments)
                self._is_refined = True
                self.transcript_replaced.emit(final_segments, True)

                meta = ExportMetadata(
                    recorded_at=self._session_started_at or datetime.now(),
                    duration_sec=res.duration_sec or self._last_duration_sec,
                    language=res.language,
                    model_size=model_size,
                    device_name=self._session_device_name,
                    is_refined=True,
                    audio_filename=audio_path.name,
                )
                md_p, txt_p, srt_p = write_transcript_files(session_dir, final_segments, meta)
                self._last_export = ExportResult(
                    session_dir=session_dir,
                    audio_path=audio_path,
                    markdown_path=md_p,
                    text_path=txt_p,
                    srt_path=srt_p,
                )
                self.export_completed.emit(self._last_export)
                self.status_message.emit(f"重新精校完成，已更新文稿至 {session_dir}")
            except Exception as exc:
                self.error_occurred.emit(f"重新精校失败: {exc}")
            finally:
                self._set_state(AppState.IDLE)

        threading.Thread(target=_run_refine, daemon=True, name="manual-refine").start()

    def transcribe_local_file(self, file_path: Path) -> None:
        """Transcribe and optionally diarize a local audio/video file (.mp3, .mp4, etc.)."""
        if self._state != AppState.IDLE:
            self.error_occurred.emit("当前正在录制或处理中，请等待完成后再导入文件。")
            return

        src = Path(file_path)
        if not src.exists():
            self.error_occurred.emit(f"文件不存在：{src}")
            return
        if not is_supported_media_file(src):
            self.error_occurred.emit(
                f"暂不支持的文件格式：{src.suffix or '未知'}（支持 MP3/MP4/WAV/M4A/MKV/MOV/WEBM 等音视频文件）"
            )
            return

        model_size = self.config.model_size
        language = self.config.language
        enable_diarization = self.config.enable_diarization
        speaker_count = self.config.speaker_count
        use_mirror = self.config.use_hf_mirror
        mirror_url = self.config.hf_mirror_url
        output_root = Path(self.config.output_dir)

        self._session_started_at = datetime.now()
        self._session_device_name = f"本地文件：{src.name}"
        self._current_segments = []
        self._is_refined = False
        self.transcript_replaced.emit([], False)
        self.refine_progress.emit(0)
        self._set_state(AppState.REFINING)

        def _run_file() -> None:
            try:
                info = self._engine.ensure_loaded(
                    model_size=model_size,
                    use_hf_mirror=use_mirror,
                    hf_mirror_url=mirror_url,
                    status_cb=lambda msg: self.status_message.emit(msg),
                )
                self.device_badge_updated.emit(info.label, info.device == "cuda")
                self.status_message.emit(f"正在转写本地文件：{src.name}…")

                res = self._engine.transcribe_full_file(
                    src,
                    language=language,
                    progress_cb=lambda pct, _txt: self.refine_progress.emit(pct),
                )
                final_segments = res.segments
                if enable_diarization and final_segments:
                    final_segments = self._apply_diarization(
                        src,
                        final_segments,
                        speaker_count=speaker_count,
                        use_mirror=use_mirror,
                        mirror_url=mirror_url,
                    )

                self._last_duration_sec = res.duration_sec
                self._current_segments = list(final_segments)
                self._is_refined = True
                self.transcript_replaced.emit(final_segments, True)

                self._set_state(AppState.EXPORTING)
                self.status_message.emit("正在导出转写文稿（MD / TXT / SRT）…")
                meta = ExportMetadata(
                    recorded_at=self._session_started_at or datetime.now(),
                    duration_sec=res.duration_sec,
                    language=res.language,
                    model_size=model_size,
                    device_name=f"本地文件：{src.name}",
                    is_refined=True,
                    audio_filename=src.name,
                )
                export_res = export_local_media_transcript(
                    output_root=output_root,
                    source_path=src,
                    segments=final_segments,
                    meta=meta,
                )
                self._last_export = export_res
                self.export_completed.emit(export_res)
                self.status_message.emit(
                    f"本地文件转写完成！文稿已保存至 {export_res.session_dir}"
                )
            except Exception as exc:
                self.error_occurred.emit(f"本地文件转写失败: {exc}")
            finally:
                self._set_state(AppState.IDLE)

        threading.Thread(target=_run_file, daemon=True, name="local-file-transcribe").start()

    def _apply_diarization(
        self,
        audio_path: Path,
        segments: list[Segment],
        speaker_count: int,
        use_mirror: bool,
        mirror_url: str,
    ) -> list[Segment]:
        try:
            self._diarizer.ensure_loaded(
                use_hf_mirror=use_mirror,
                hf_mirror_url=mirror_url,
                status_cb=lambda msg: self.status_message.emit(msg),
            )
            self.status_message.emit("正在进行音色识别与说话人分段…")
            audio_16k = load_audio_16k(audio_path, sample_rate=16000)
            return self._diarizer.diarize_segments(
                audio_16k,
                segments,
                num_speakers=speaker_count,
            )
        except Exception as exc:
            self.status_message.emit(f"音色识别跳过（仍保留完整转写）: {exc}")
            return segments

    def _cleanup_after_failure(self) -> None:
        self._live_stop_event.set()
        self._drain_live_queue()
        if self._recorder is not None:
            try:
                self._recorder.stop()
            except Exception:
                pass
            self._recorder = None
        self._chunker = None

    def shutdown(self) -> None:
        self.stop_watchdog()
        self._live_stop_event.set()
        self._drain_live_queue()
        self._live_queue.put(None)
        if self._recorder is not None:
            try:
                self._recorder.stop()
            except Exception:
                pass
            self._recorder = None
