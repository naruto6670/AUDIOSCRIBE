"""Main PySide6 desktop window for AudioScribe."""

from __future__ import annotations

import html
import os
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSpinBox,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from ..audio_capture import AudioDeviceInfo
from ..config import (
    AppConfig,
    SUPPORTED_LANGUAGES,
    SUPPORTED_MODELS,
    SUPPORTED_SPEAKER_COUNTS,
)
from ..controller import AppState, ScribeController
from ..exporter import (
    ExportResult,
    SUPPORTED_MEDIA_EXTENSIONS,
    format_mmss,
    is_supported_media_file,
)
from ..text_formatter import format_paragraphs
from ..transcriber import Segment
from .level_meter import AudioLevelMeter

SPEAKER_COLORS = [
    ("#064E3B", "#6EE7B7"),  # Speaker 1: emerald
    ("#78350F", "#FCD34D"),  # Speaker 2: amber
    ("#831843", "#F9A8D4"),  # Speaker 3: pink
    ("#0C4A6E", "#7DD3FC"),  # Speaker 4: sky
    ("#4C1D95", "#C4B5FD"),  # Speaker 5+: violet
]

STYLESHEET = """
QMainWindow, QWidget#centralRoot {
    background-color: #0F172A;
    color: #E2E8F0;
    font-family: "Microsoft YaHei UI", "Segoe UI", sans-serif;
    font-size: 13px;
}
QLabel {
    color: #E2E8F0;
    background-color: transparent;
}
QFrame.card {
    background-color: #1E293B;
    border: 1px solid #334155;
    border-radius: 10px;
}
QLabel.title {
    font-size: 18px;
    font-weight: 700;
    color: #F8FAFC;
}
QLabel.muted {
    color: #94A3B8;
    font-size: 12px;
}
QLabel.section {
    color: #CBD5E1;
    font-size: 13px;
    font-weight: 600;
}
QLabel#timerLabel {
    color: #F8FAFC;
}
QLabel#deviceBadge {
    padding: 4px 10px;
    border-radius: 12px;
    font-size: 12px;
    font-weight: 600;
    background-color: #334155;
    color: #CBD5E1;
}
QLabel#modeBadge {
    padding: 2px 8px;
    border-radius: 8px;
    font-size: 11px;
    font-weight: 600;
    background-color: #334155;
    color: #94A3B8;
}
QComboBox, QSpinBox {
    background-color: #0F172A;
    color: #F1F5F9;
    border: 1px solid #475569;
    border-radius: 6px;
    padding: 5px 10px;
    min-height: 22px;
}
QComboBox:hover, QSpinBox:hover {
    border-color: #60A5FA;
}
QComboBox::drop-down {
    border: none;
    width: 24px;
}
QComboBox QAbstractItemView {
    background-color: #1E293B;
    color: #F1F5F9;
    selection-background-color: #2563EB;
    border: 1px solid #475569;
}
QCheckBox {
    spacing: 6px;
    color: #E2E8F0;
    background-color: transparent;
}
QPushButton {
    background-color: #334155;
    color: #F8FAFC;
    border: 1px solid #475569;
    border-radius: 7px;
    padding: 6px 14px;
    font-weight: 600;
}
QPushButton:hover {
    background-color: #475569;
}
QPushButton:disabled {
    background-color: #1E293B;
    color: #64748B;
    border-color: #334155;
}
QPushButton#recordBtn {
    background-color: #2563EB;
    border-color: #3B82F6;
    color: #FFFFFF;
    font-size: 14px;
    padding: 9px 20px;
    min-width: 140px;
}
QPushButton#recordBtn:hover {
    background-color: #1D4ED8;
}
QPushButton#recordBtn[recording="true"] {
    background-color: #DC2626;
    border-color: #EF4444;
}
QPushButton#recordBtn[recording="true"]:hover {
    background-color: #B91C1C;
}
QTextEdit#transcriptView {
    background-color: #0B1220;
    color: #F1F5F9;
    border: 1px solid #334155;
    border-radius: 8px;
    padding: 14px 16px;
    font-size: 14px;
    selection-background-color: #2563EB;
}
QTextEdit#transcriptView[dragOver="true"] {
    border: 2px dashed #60A5FA;
    background-color: #0F1E36;
}
QProgressBar {
    background-color: #0F172A;
    border: 1px solid #334155;
    border-radius: 5px;
    text-align: center;
    height: 14px;
    font-size: 11px;
    color: #E2E8F0;
}
QProgressBar::chunk {
    background-color: #3B82F6;
    border-radius: 4px;
}
QStatusBar {
    background-color: #0B1220;
    color: #94A3B8;
    border-top: 1px solid #1E293B;
}
"""


class MainWindow(QMainWindow):
    def __init__(self, config: AppConfig) -> None:
        super().__init__()
        self.config = config
        self.controller = ScribeController(config, parent=self)
        self._devices: list[AudioDeviceInfo] = []
        self._segments: list[Segment] = []

        self.setWindowTitle("AudioScribe · 系统声音内录与本地音视频转写")
        self.resize(900, 680)
        self.setMinimumSize(780, 560)
        self.setAcceptDrops(True)
        self.setStyleSheet(STYLESHEET)

        self._build_ui()
        self._load_config_into_ui()
        self._refresh_devices()
        self._connect_signals()
        self.controller.probe_compute_device_async()
        self.controller.start_watchdog()

    def _build_ui(self) -> None:
        root = QWidget(self)
        root.setObjectName("centralRoot")
        self.setCentralWidget(root)

        outer = QVBoxLayout(root)
        outer.setContentsMargins(16, 14, 16, 12)
        outer.setSpacing(12)

        # --- Header ---
        header = QHBoxLayout()
        title_box = QVBoxLayout()
        title_box.setSpacing(2)
        title_lbl = QLabel("AudioScribe · 系统声音内录转写")
        title_lbl.setProperty("class", "title")
        subtitle_lbl = QLabel(
            "Windows WASAPI 无杂音内录 · 支持拖入本地 MP3/MP4 离线转写 · 音色区分说话人"
        )
        subtitle_lbl.setProperty("class", "muted")
        title_box.addWidget(title_lbl)
        title_box.addWidget(subtitle_lbl)

        self.device_badge = QLabel("正在检测 GPU…")
        self.device_badge.setObjectName("deviceBadge")
        header.addLayout(title_box, stretch=1)
        header.addWidget(self.device_badge, alignment=Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        outer.addLayout(header)

        # --- Settings Card ---
        settings_card = QFrame()
        settings_card.setProperty("class", "card")
        settings_layout = QVBoxLayout(settings_card)
        settings_layout.setContentsMargins(14, 12, 14, 12)
        settings_layout.setSpacing(10)

        # Row 1: Playback device
        row1 = QHBoxLayout()
        row1.addWidget(QLabel("播放设备："))
        self.device_combo = QComboBox()
        self.device_combo.setMinimumWidth(380)
        self.refresh_dev_btn = QPushButton("刷新设备")
        row1.addWidget(self.device_combo, stretch=1)
        row1.addWidget(self.refresh_dev_btn)
        settings_layout.addLayout(row1)

        # Row 2: Language, Model, Mirror
        row2 = QHBoxLayout()
        row2.addWidget(QLabel("识别语言："))
        self.lang_combo = QComboBox()
        for code, label in SUPPORTED_LANGUAGES:
            self.lang_combo.addItem(label, code)
        self.lang_combo.setMinimumWidth(135)

        row2.addWidget(self.lang_combo)
        row2.addSpacing(12)
        row2.addWidget(QLabel("模型："))
        self.model_combo = QComboBox()
        for code, label in SUPPORTED_MODELS:
            self.model_combo.addItem(label, code)
        row2.addWidget(self.model_combo, stretch=1)
        row2.addSpacing(12)

        self.mirror_checkbox = QCheckBox("国内镜像加速 (hf-mirror)")
        self.mirror_checkbox.setToolTip("首次下载模型时优先走 hf-mirror.com，失败自动回退官方源")
        row2.addWidget(self.mirror_checkbox)
        settings_layout.addLayout(row2)

        # Row 3: Auto-refine, Speaker Diarization, & Auto-stop on silence
        row3 = QHBoxLayout()
        self.auto_refine_checkbox = QCheckBox("录完自动高精度精校")
        self.diarize_checkbox = QCheckBox("音色区分说话人：")
        self.diarize_checkbox.setToolTip("在精校阶段通过本地声纹模型区分 Speaker 1 / Speaker 2 并按说话人自动分段")
        self.speaker_count_combo = QComboBox()
        for count_val, count_label in SUPPORTED_SPEAKER_COUNTS:
            self.speaker_count_combo.addItem(count_label, count_val)
        self.speaker_count_combo.setMinimumWidth(135)

        self.auto_stop_checkbox = QCheckBox("播后静音自动停止：")
        self.silence_spin = QSpinBox()
        self.silence_spin.setRange(5, 300)
        self.silence_spin.setSuffix(" 秒")
        self.silence_spin.setToolTip("仅在检测到已有语音播放后才开始静音倒计时")

        row3.addWidget(self.auto_refine_checkbox)
        row3.addSpacing(14)
        row3.addWidget(self.diarize_checkbox)
        row3.addWidget(self.speaker_count_combo)
        row3.addSpacing(14)
        row3.addWidget(self.auto_stop_checkbox)
        row3.addWidget(self.silence_spin)
        row3.addStretch(1)
        settings_layout.addLayout(row3)

        outer.addWidget(settings_card)

        # --- Recording Control Bar Card ---
        ctrl_card = QFrame()
        ctrl_card.setProperty("class", "card")
        ctrl_layout = QHBoxLayout(ctrl_card)
        ctrl_layout.setContentsMargins(14, 12, 14, 12)
        ctrl_layout.setSpacing(14)

        self.record_btn = QPushButton("● 开始录制")
        self.record_btn.setObjectName("recordBtn")
        self.record_btn.setProperty("recording", False)

        self.import_file_btn = QPushButton("导入 MP3/MP4")
        self.import_file_btn.setToolTip("选择本地音频或视频文件直接转写（也可直接拖拽文件到窗口中）")
        self.import_file_btn.setMinimumHeight(38)

        self.level_meter = AudioLevelMeter()

        timer_col = QVBoxLayout()
        timer_col.setSpacing(2)
        self.timer_label = QLabel("00:00")
        self.timer_label.setObjectName("timerLabel")
        timer_font = QFont("Consolas", 16, QFont.Weight.Bold)
        self.timer_label.setFont(timer_font)
        self.timer_label.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.silence_hint_label = QLabel("准备就绪")
        self.silence_hint_label.setProperty("class", "muted")
        self.silence_hint_label.setAlignment(Qt.AlignmentFlag.AlignRight)
        timer_col.addWidget(self.timer_label)
        timer_col.addWidget(self.silence_hint_label)

        ctrl_layout.addWidget(self.record_btn)
        ctrl_layout.addWidget(self.import_file_btn)
        ctrl_layout.addWidget(self.level_meter, stretch=1)
        ctrl_layout.addLayout(timer_col)
        outer.addWidget(ctrl_card)

        # --- Transcript Panel ---
        transcript_card = QFrame()
        transcript_card.setProperty("class", "card")
        t_layout = QVBoxLayout(transcript_card)
        t_layout.setContentsMargins(14, 10, 14, 12)
        t_layout.setSpacing(8)

        t_header = QHBoxLayout()
        t_title = QLabel("转写文稿")
        t_title.setProperty("class", "section")
        self.mode_badge = QLabel("等待录制")
        self.mode_badge.setObjectName("modeBadge")

        self.refine_bar = QProgressBar()
        self.refine_bar.setRange(0, 100)
        self.refine_bar.setValue(0)
        self.refine_bar.setFixedWidth(180)
        self.refine_bar.setVisible(False)

        self.show_ts_checkbox = QCheckBox("显示时间戳")

        t_header.addWidget(t_title)
        t_header.addWidget(self.mode_badge)
        t_header.addStretch(1)
        t_header.addWidget(self.refine_bar)
        t_header.addSpacing(8)
        t_header.addWidget(self.show_ts_checkbox)
        t_layout.addLayout(t_header)

        self.transcript_view = QTextEdit()
        self.transcript_view.setObjectName("transcriptView")
        self.transcript_view.setReadOnly(True)
        self.transcript_view.setAcceptRichText(False)
        self.transcript_view.setAcceptDrops(False)
        self.transcript_view.setProperty("dragOver", False)
        self.transcript_view.setPlaceholderText(
            "点击「开始录制」内录网页声音，或直接将本地 .mp3 / .mp4 / .wav / .m4a 等音视频文件拖拽到此窗口开始转写。"
        )
        t_layout.addWidget(self.transcript_view, stretch=1)
        outer.addWidget(transcript_card, stretch=1)

        # --- Bottom Action Bar ---
        bottom = QHBoxLayout()
        self.copy_btn = QPushButton("复制全文")
        self.refine_btn = QPushButton("重新高精度精校")
        self.refine_btn.setEnabled(False)
        self.open_dir_btn = QPushButton("打开输出文件夹")
        self.choose_dir_btn = QPushButton("更改保存目录…")

        self.output_dir_label = QLabel("")
        self.output_dir_label.setProperty("class", "muted")

        bottom.addWidget(self.copy_btn)
        bottom.addWidget(self.refine_btn)
        bottom.addWidget(self.open_dir_btn)
        bottom.addWidget(self.choose_dir_btn)
        bottom.addSpacing(8)
        bottom.addWidget(self.output_dir_label, stretch=1)
        outer.addLayout(bottom)

        self.statusBar().showMessage("正在初始化…")

    def _connect_signals(self) -> None:
        self.refresh_dev_btn.clicked.connect(self._refresh_devices)
        self.record_btn.clicked.connect(self._on_record_clicked)
        self.import_file_btn.clicked.connect(self._on_import_file_clicked)
        self.copy_btn.clicked.connect(self._on_copy_clicked)
        self.refine_btn.clicked.connect(self._on_refine_clicked)
        self.open_dir_btn.clicked.connect(self._on_open_output_dir)
        self.choose_dir_btn.clicked.connect(self._on_choose_output_dir)

        self.show_ts_checkbox.toggled.connect(self._rerender_transcript)
        self.auto_stop_checkbox.toggled.connect(self.silence_spin.setEnabled)
        self.diarize_checkbox.toggled.connect(self.speaker_count_combo.setEnabled)

        # Persist settings on change
        self.device_combo.currentIndexChanged.connect(self._sync_ui_to_config)
        self.lang_combo.currentIndexChanged.connect(self._sync_ui_to_config)
        self.model_combo.currentIndexChanged.connect(self._sync_ui_to_config)
        self.mirror_checkbox.toggled.connect(self._sync_ui_to_config)
        self.auto_refine_checkbox.toggled.connect(self._sync_ui_to_config)
        self.diarize_checkbox.toggled.connect(self._sync_ui_to_config)
        self.speaker_count_combo.currentIndexChanged.connect(self._sync_ui_to_config)
        self.auto_stop_checkbox.toggled.connect(self._sync_ui_to_config)
        self.silence_spin.valueChanged.connect(self._sync_ui_to_config)
        self.show_ts_checkbox.toggled.connect(self._sync_ui_to_config)

        # Controller signals
        self.controller.state_changed.connect(self._on_state_changed)
        self.controller.status_message.connect(self.statusBar().showMessage)
        self.controller.device_badge_updated.connect(self._on_device_badge)
        self.controller.level_updated.connect(self.level_meter.set_level)
        self.controller.timer_updated.connect(self._on_timer_updated)
        self.controller.live_segments_added.connect(self._on_live_segments_added)
        self.controller.transcript_replaced.connect(self._on_transcript_replaced)
        self.controller.refine_progress.connect(self.refine_bar.setValue)
        self.controller.export_completed.connect(self._on_export_completed)
        self.controller.error_occurred.connect(self._on_error)

    def _load_config_into_ui(self) -> None:
        self._set_combo_by_data(self.lang_combo, self.config.language)
        self._set_combo_by_data(self.model_combo, self.config.model_size)
        self.mirror_checkbox.setChecked(self.config.use_hf_mirror)
        self.auto_refine_checkbox.setChecked(self.config.auto_refine_on_stop)
        self.diarize_checkbox.setChecked(self.config.enable_diarization)
        self._set_combo_by_data(self.speaker_count_combo, self.config.speaker_count)
        self.speaker_count_combo.setEnabled(self.config.enable_diarization)
        self.auto_stop_checkbox.setChecked(self.config.auto_stop_on_silence)
        self.silence_spin.setValue(self.config.silence_stop_seconds)
        self.silence_spin.setEnabled(self.config.auto_stop_on_silence)
        self.show_ts_checkbox.setChecked(self.config.show_timestamps)
        self._update_output_dir_label()

    @staticmethod
    def _set_combo_by_data(combo: QComboBox, value: object) -> None:
        idx = combo.findData(value)
        if idx >= 0:
            combo.setCurrentIndex(idx)

    def _sync_ui_to_config(self) -> None:
        dev = self.device_combo.currentData()
        if isinstance(dev, AudioDeviceInfo):
            self.config.device_name = dev.name
        self.config.language = str(self.lang_combo.currentData() or "auto")
        self.config.model_size = str(self.model_combo.currentData() or "large-v3-turbo")
        self.config.use_hf_mirror = self.mirror_checkbox.isChecked()
        self.config.auto_refine_on_stop = self.auto_refine_checkbox.isChecked()
        self.config.enable_diarization = self.diarize_checkbox.isChecked()
        spk_data = self.speaker_count_combo.currentData()
        self.config.speaker_count = int(spk_data) if spk_data is not None else 0
        self.config.auto_stop_on_silence = self.auto_stop_checkbox.isChecked()
        self.config.silence_stop_seconds = int(self.silence_spin.value())
        self.config.show_timestamps = self.show_ts_checkbox.isChecked()
        self.config.save()

    def _update_output_dir_label(self) -> None:
        self.output_dir_label.setText(f"保存位置：{self.config.output_dir}")
        self.output_dir_label.setToolTip(self.config.output_dir)

    def _refresh_devices(self) -> None:
        self.device_combo.blockSignals(True)
        self.device_combo.clear()
        self._devices = self.controller.refresh_devices()
        selected_idx = 0
        for i, dev in enumerate(self._devices):
            self.device_combo.addItem(dev.display_name, dev)
            if self.config.device_name and dev.name == self.config.device_name:
                selected_idx = i
        if self._devices:
            self.device_combo.setCurrentIndex(selected_idx)
        else:
            self.device_combo.addItem("未检测到可用播放设备", None)
        self.device_combo.blockSignals(False)

    def _on_device_badge(self, label: str, is_gpu: bool) -> None:
        self.device_badge.setText(label)
        if is_gpu:
            self.device_badge.setStyleSheet(
                "padding: 4px 10px; border-radius: 12px; font-size: 12px; font-weight: 600;"
                "background-color: #064E3B; color: #6EE7B7;"
            )
        else:
            self.device_badge.setStyleSheet(
                "padding: 4px 10px; border-radius: 12px; font-size: 12px; font-weight: 600;"
                "background-color: #78350F; color: #FDE68A;"
            )

    def _on_record_clicked(self) -> None:
        state = self.controller.state
        if state == AppState.IDLE:
            dev = self.device_combo.currentData()
            if not isinstance(dev, AudioDeviceInfo):
                QMessageBox.warning(self, "未选择播放设备", "未检测到可用的 Windows 播放设备，请点击「刷新设备」重试。")
                return
            self._sync_ui_to_config()
            self.timer_label.setText("00:00")
            self.silence_hint_label.setText("正在准备模型…")
            self.controller.start_recording(dev)
        elif state in (AppState.RECORDING, AppState.LOADING_MODEL):
            self.controller.stop_recording(auto_stopped=False)

    def _on_state_changed(self, state_str: str) -> None:
        state = AppState(state_str)
        is_idle = state == AppState.IDLE
        is_recording = state == AppState.RECORDING
        is_loading = state == AppState.LOADING_MODEL
        is_refining = state == AppState.REFINING

        # Lock settings while busy
        for w in (
            self.device_combo,
            self.refresh_dev_btn,
            self.model_combo,
            self.mirror_checkbox,
            self.auto_stop_checkbox,
            self.import_file_btn,
        ):
            w.setEnabled(is_idle)
        self.silence_spin.setEnabled(is_idle and self.auto_stop_checkbox.isChecked())
        self.auto_refine_checkbox.setEnabled(is_idle or is_recording)
        self.diarize_checkbox.setEnabled(is_idle or is_recording)
        self.speaker_count_combo.setEnabled((is_idle or is_recording) and self.diarize_checkbox.isChecked())
        self.lang_combo.setEnabled(is_idle)

        if is_recording:
            self.record_btn.setText("■ 停止并保存")
            self.record_btn.setProperty("recording", True)
            self.record_btn.setEnabled(True)
            self._set_mode_badge("实时字幕录制中", "#1E3A8A", "#93C5FD")
            self.refine_bar.setVisible(False)
        elif is_loading:
            self.record_btn.setText("取消启动")
            self.record_btn.setProperty("recording", True)
            self.record_btn.setEnabled(True)
            self._set_mode_badge("正在加载模型…", "#334155", "#CBD5E1")
            self.refine_bar.setVisible(False)
        elif is_refining:
            self.record_btn.setText("精校中…")
            self.record_btn.setProperty("recording", False)
            self.record_btn.setEnabled(False)
            self._set_mode_badge("高精度全篇精校中", "#4C1D95", "#DDD6FE")
            self.refine_bar.setVisible(True)
        elif state == AppState.EXPORTING:
            self.record_btn.setText("导出中…")
            self.record_btn.setProperty("recording", False)
            self.record_btn.setEnabled(False)
            self.refine_bar.setVisible(False)
        else:
            self.record_btn.setText("● 开始录制")
            self.record_btn.setProperty("recording", False)
            self.record_btn.setEnabled(True)
            self.level_meter.reset()
            self.refine_bar.setVisible(False)
            self.silence_hint_label.setText("准备就绪")

        # Re-polish dynamic property styling
        self.record_btn.style().unpolish(self.record_btn)
        self.record_btn.style().polish(self.record_btn)

        has_export = (
            self.controller.last_export is not None
            and self.controller.last_export.audio_path.exists()
        )
        self.refine_btn.setEnabled(is_idle and has_export)

    def _set_mode_badge(self, text: str, bg: str, fg: str) -> None:
        self.mode_badge.setText(text)
        self.mode_badge.setStyleSheet(
            f"padding: 2px 8px; border-radius: 8px; font-size: 11px; font-weight: 600;"
            f"background-color: {bg}; color: {fg};"
        )

    def _on_timer_updated(self, elapsed_sec: float, silence_sec: float, has_speech: bool) -> None:
        self.timer_label.setText(format_mmss(elapsed_sec))
        if not has_speech:
            self.silence_hint_label.setText("等待播放声音…")
        elif self.config.auto_stop_on_silence and silence_sec >= 1.0:
            self.silence_hint_label.setText(
                f"静音 {int(silence_sec)}s / {self.config.silence_stop_seconds}s"
            )
        else:
            self.silence_hint_label.setText("正在采集语音")

    @staticmethod
    def _speaker_style(speaker: str) -> tuple[str, str]:
        parts = speaker.split()
        try:
            idx = max(0, int(parts[-1]) - 1)
        except (ValueError, IndexError):
            idx = 0
        return SPEAKER_COLORS[idx % len(SPEAKER_COLORS)]

    def _build_copyable_text(self) -> str:
        paragraphs = format_paragraphs(self._segments)
        show_ts = self.show_ts_checkbox.isChecked()
        blocks: list[str] = []
        for para in paragraphs:
            if show_ts and para.speaker:
                blocks.append(f"[{format_mmss(para.start)}] {para.speaker}: {para.text}")
            elif show_ts:
                blocks.append(f"[{format_mmss(para.start)}] {para.text}")
            elif para.speaker:
                blocks.append(f"{para.speaker}: {para.text}")
            else:
                blocks.append(para.text)
        return "\n\n".join(blocks)

    def _on_live_segments_added(self, new_segments: list[Segment]) -> None:
        self._segments.extend(new_segments)
        self._rerender_transcript(scroll_to_bottom=True)

    def _on_transcript_replaced(self, segments: list[Segment], is_refined: bool) -> None:
        self._segments = list(segments)
        self._rerender_transcript(scroll_to_bottom=False)
        if is_refined:
            self._set_mode_badge("高精度精校完成", "#064E3B", "#6EE7B7")
        elif not segments:
            self._set_mode_badge("等待录制", "#334155", "#94A3B8")

    def _rerender_transcript(self, scroll_to_bottom: bool = False) -> None:
        paragraphs = format_paragraphs(self._segments)
        if not paragraphs:
            self.transcript_view.clear()
            return

        show_ts = self.show_ts_checkbox.isChecked()
        html_blocks: list[str] = []
        for para in paragraphs:
            body = html.escape(para.text)
            prefix_parts: list[str] = []
            if show_ts:
                ts = html.escape(format_mmss(para.start))
                prefix_parts.append(
                    f'<span style="color:#60A5FA; font-family:Consolas,monospace; '
                    f'font-size:12px; font-weight:600;">[{ts}]</span>'
                )
            if para.speaker:
                bg, fg = self._speaker_style(para.speaker)
                spk = html.escape(para.speaker)
                prefix_parts.append(
                    f'<span style="background-color:{bg}; color:{fg}; '
                    f'font-size:12px; font-weight:700; padding:1px 6px; '
                    f'border-radius:4px;">{spk}</span>'
                )
            prefix = (" ".join(prefix_parts) + "&nbsp;&nbsp;") if prefix_parts else ""
            html_blocks.append(
                f'<p style="margin:0 0 14px 0; line-height:175%; color:#F1F5F9;">'
                f"{prefix}{body}</p>"
            )

        self.transcript_view.setHtml("".join(html_blocks))
        if scroll_to_bottom:
            bar = self.transcript_view.verticalScrollBar()
            bar.setValue(bar.maximum())

    def _on_export_completed(self, result: ExportResult) -> None:
        self.refine_btn.setEnabled(self.controller.state == AppState.IDLE)
        if not self._segments:
            self._set_mode_badge("已保存音频（无语音）", "#78350F", "#FDE68A")
        elif self.mode_badge.text() == "实时字幕录制中":
            self._set_mode_badge("实时转写已保存", "#1E3A8A", "#93C5FD")

    def _on_copy_clicked(self) -> None:
        text = self._build_copyable_text().strip()
        if not text:
            self.statusBar().showMessage("当前没有可复制的文稿内容。")
            return
        QApplication.clipboard().setText(text)
        self.copy_btn.setText("已复制 ✓")
        QTimer.singleShot(1500, lambda: self.copy_btn.setText("复制全文"))
        self.statusBar().showMessage("已复制分段落文稿到剪贴板。")

    def _on_refine_clicked(self) -> None:
        self._sync_ui_to_config()
        self.controller.refine_last_recording()

    def _on_open_output_dir(self) -> None:
        target = (
            self.controller.last_export.session_dir
            if self.controller.last_export and self.controller.last_export.session_dir.exists()
            else Path(self.config.output_dir)
        )
        target.mkdir(parents=True, exist_ok=True)
        try:
            os.startfile(str(target))
        except OSError as exc:
            self._on_error(f"打开目录失败: {exc}")

    def _on_choose_output_dir(self) -> None:
        chosen = QFileDialog.getExistingDirectory(
            self, "选择音频与文稿保存目录", self.config.output_dir
        )
        if chosen:
            self.config.output_dir = chosen
            self.config.save()
            self._update_output_dir_label()

    def _on_import_file_clicked(self) -> None:
        if self.controller.state != AppState.IDLE:
            return
        exts = " ".join(f"*{ext}" for ext in sorted(SUPPORTED_MEDIA_EXTENSIONS))
        chosen, _ = QFileDialog.getOpenFileName(
            self,
            "选择要转写的本地音频或视频文件",
            self.config.output_dir,
            f"音视频文件 ({exts});;所有文件 (*.*)",
        )
        if chosen:
            self._sync_ui_to_config()
            self.controller.transcribe_local_file(Path(chosen))

    def _set_drag_highlight(self, active: bool) -> None:
        if self.transcript_view.property("dragOver") != active:
            self.transcript_view.setProperty("dragOver", active)
            self.transcript_view.style().unpolish(self.transcript_view)
            self.transcript_view.style().polish(self.transcript_view)

    @staticmethod
    def _extract_dropped_media_path(event) -> Path | None:
        mime = event.mimeData()
        if not mime or not mime.hasUrls():
            return None
        for url in mime.urls():
            if url.isLocalFile():
                p = Path(url.toLocalFile())
                if is_supported_media_file(p):
                    return p
        return None

    def dragEnterEvent(self, event) -> None:  # noqa: N802
        if self.controller.state == AppState.IDLE:
            media_path = self._extract_dropped_media_path(event)
            if media_path is not None:
                event.acceptProposedAction()
                self._set_drag_highlight(True)
                self.statusBar().showMessage(f"松开鼠标即可开始本地转写：{media_path.name}")
                return
        event.ignore()

    def dragLeaveEvent(self, event) -> None:  # noqa: N802
        self._set_drag_highlight(False)
        super().dragLeaveEvent(event)

    def dropEvent(self, event) -> None:  # noqa: N802
        self._set_drag_highlight(False)
        if self.controller.state != AppState.IDLE:
            event.ignore()
            return
        media_path = self._extract_dropped_media_path(event)
        if media_path is None:
            event.ignore()
            self.statusBar().showMessage("仅支持拖入本地音频/视频文件（如 .mp3、.mp4、.wav、.m4a）。")
            return
        event.acceptProposedAction()
        self._sync_ui_to_config()
        self.controller.transcribe_local_file(media_path)

    def _on_error(self, message: str) -> None:
        self.statusBar().showMessage(message)
        QMessageBox.warning(self, "AudioScribe 提示", message)

    def closeEvent(self, event) -> None:  # noqa: N802
        self._sync_ui_to_config()
        self.controller.shutdown()
        super().closeEvent(event)
