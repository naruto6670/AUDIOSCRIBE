"""Main PySide6 window supporting independent macOS and Studio Tape (Braun Editorial) UI themes."""

from __future__ import annotations

import html
import os
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSizePolicy,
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
    SUPPORTED_THEMES,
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
from .mac_widgets import MacToggleSwitch, StatusDot, VoiceMemosRecordButton
from .themes import build_stylesheet, get_speaker_color


class MainWindow(QMainWindow):
    def __init__(self, config: AppConfig) -> None:
        super().__init__()
        self.config = config
        self.controller = ScribeController(config, parent=self)
        self._devices: list[AudioDeviceInfo] = []
        self._segments: list[Segment] = []
        self._theme = config.theme or "macos_light"

        self.setWindowTitle("AudioScribe")
        self.resize(1020, 720)
        self.setMinimumSize(880, 660)
        self.setAcceptDrops(True)

        self._build_ui()
        self._load_config_into_ui()
        self._apply_theme(self._theme)
        self._refresh_devices()
        self._connect_signals()
        self.controller.probe_compute_device_async()
        self.controller.start_watchdog()

    def _make_h_divider(self) -> QFrame:
        line = QFrame()
        line.setProperty("class", "hDivider")
        return line

    def _make_v_divider(self) -> QFrame:
        line = QFrame()
        line.setProperty("class", "vDivider")
        line.setFixedHeight(18)
        return line

    def _build_ui(self) -> None:
        root = QWidget(self)
        root.setObjectName("centralRoot")
        self.setCentralWidget(root)

        split = QHBoxLayout(root)
        split.setContentsMargins(0, 0, 0, 0)
        split.setSpacing(0)

        # ==================== LEFT SIDEBAR ====================
        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(292)
        sb = QVBoxLayout(sidebar)
        sb.setContentsMargins(16, 14, 16, 10)
        sb.setSpacing(8)

        # Brand + minimal hardware status dot
        brand_box = QVBoxLayout()
        brand_box.setSpacing(3)
        self.app_title = QLabel("AudioScribe")
        self.app_title.setObjectName("appTitle")
        hw_row = QHBoxLayout()
        hw_row.setSpacing(6)
        hw_row.setContentsMargins(0, 0, 0, 0)
        self.status_dot = StatusDot("#8E8E93")
        self.device_badge = QLabel("正在检测硬件…")
        self.device_badge.setObjectName("deviceCaption")
        hw_row.addWidget(self.status_dot)
        hw_row.addWidget(self.device_badge, stretch=1)
        brand_box.addWidget(self.app_title)
        brand_box.addLayout(hw_row)
        sb.addLayout(brand_box)

        # Recorder Transport Deck
        deck = QFrame()
        deck.setObjectName("transportDeck")
        deck.setFixedHeight(122)
        deck_layout = QVBoxLayout(deck)
        deck_layout.setContentsMargins(14, 12, 14, 10)
        deck_layout.setSpacing(8)

        top_transport = QHBoxLayout()
        top_transport.setSpacing(14)
        self.record_btn = VoiceMemosRecordButton()
        self.record_btn.setToolTip("开始 / 停止内录系统声音")

        clock_col = QVBoxLayout()
        clock_col.setSpacing(3)
        clock_col.setContentsMargins(0, 2, 0, 0)
        self.timer_label = QLabel("00:00")
        self.timer_label.setObjectName("timerLabel")
        self.timer_label.setFont(QFont("Consolas", 19, QFont.Weight.DemiBold))
        self.timer_label.setMinimumHeight(28)
        self.timer_label.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        self.silence_hint_label = QLabel("点击红钮开始内录")
        self.silence_hint_label.setProperty("class", "mutedText")
        clock_col.addWidget(self.timer_label)
        clock_col.addWidget(self.silence_hint_label)
        clock_col.addStretch(1)

        top_transport.addWidget(self.record_btn, alignment=Qt.AlignmentFlag.AlignVCenter)
        top_transport.addLayout(clock_col, stretch=1)
        deck_layout.addLayout(top_transport)

        self.level_meter = AudioLevelMeter()
        self.level_meter.setFixedHeight(34)
        deck_layout.addWidget(self.level_meter)
        sb.addWidget(deck)

        sb.addWidget(self._make_h_divider())

        # Section 1: Input & Model
        self.sec1_label = QLabel("采集与模型")
        self.sec1_label.setProperty("class", "sectionHeader")
        sb.addWidget(self.sec1_label)

        dev_hdr = QHBoxLayout()
        dev_hdr.setSpacing(6)
        dev_lbl = QLabel("播放设备")
        dev_lbl.setProperty("class", "settingLabel")
        self.refresh_dev_btn = QPushButton("↻")
        self.refresh_dev_btn.setObjectName("iconBtn")
        self.refresh_dev_btn.setToolTip("刷新系统播放设备列表")
        dev_hdr.addWidget(dev_lbl)
        dev_hdr.addStretch(1)
        dev_hdr.addWidget(self.refresh_dev_btn)
        sb.addLayout(dev_hdr)

        self.device_combo = QComboBox()
        sb.addWidget(self.device_combo)

        lang_row = QHBoxLayout()
        lang_row.setSpacing(8)
        lang_lbl = QLabel("识别语言")
        lang_lbl.setProperty("class", "settingLabel")
        self.lang_combo = QComboBox()
        for code, label in SUPPORTED_LANGUAGES:
            self.lang_combo.addItem(label, code)
        self.lang_combo.setMinimumWidth(148)
        lang_row.addWidget(lang_lbl)
        lang_row.addStretch(1)
        lang_row.addWidget(self.lang_combo)
        sb.addLayout(lang_row)

        model_lbl = QLabel("转写模型")
        model_lbl.setProperty("class", "settingLabel")
        self.model_combo = QComboBox()
        for code, label in SUPPORTED_MODELS:
            self.model_combo.addItem(label, code)
        sb.addWidget(model_lbl)
        sb.addWidget(self.model_combo)

        sb.addWidget(self._make_h_divider())

        # Section 2: Recognition Switches
        self.sec2_label = QLabel("识别选项")
        self.sec2_label.setProperty("class", "sectionHeader")
        sb.addWidget(self.sec2_label)

        self.auto_refine_switch = MacToggleSwitch()
        sb.addLayout(self._make_switch_row("录完高精度精校", self.auto_refine_switch))

        self.diarize_switch = MacToggleSwitch()
        sb.addLayout(self._make_switch_row("音色区分说话人", self.diarize_switch))

        spk_sub = QHBoxLayout()
        spk_sub.setContentsMargins(10, 0, 0, 0)
        spk_lbl = QLabel("人数策略")
        spk_lbl.setProperty("class", "mutedText")
        self.speaker_count_combo = QComboBox()
        for count_val, count_label in SUPPORTED_SPEAKER_COUNTS:
            self.speaker_count_combo.addItem(count_label, count_val)
        self.speaker_count_combo.setMinimumWidth(148)
        spk_sub.addWidget(spk_lbl)
        spk_sub.addStretch(1)
        spk_sub.addWidget(self.speaker_count_combo)
        sb.addLayout(spk_sub)

        self.auto_stop_switch = MacToggleSwitch()
        sb.addLayout(self._make_switch_row("播后静音自动停止", self.auto_stop_switch))

        sil_sub = QHBoxLayout()
        sil_sub.setContentsMargins(10, 0, 0, 0)
        sil_lbl = QLabel("静音等待")
        sil_lbl.setProperty("class", "mutedText")
        self.silence_spin = QSpinBox()
        self.silence_spin.setRange(5, 300)
        self.silence_spin.setSuffix(" 秒")
        self.silence_spin.setFixedWidth(92)
        self.silence_spin.setToolTip("仅在检测到已有语音播放后才开始静音倒计时")
        sil_sub.addWidget(sil_lbl)
        sil_sub.addStretch(1)
        sil_sub.addWidget(self.silence_spin)
        sb.addLayout(sil_sub)

        self.mirror_switch = MacToggleSwitch()
        self.mirror_switch.setToolTip("下载模型时优先走 hf-mirror.com，失败自动回退官方源")
        sb.addLayout(self._make_switch_row("国内镜像加速", self.mirror_switch))

        sb.addStretch(1)
        sb.addWidget(self._make_h_divider())

        # Sidebar footer: output folder picker
        dir_row = QHBoxLayout()
        dir_row.setSpacing(6)
        self.output_dir_label = QLabel("")
        self.output_dir_label.setProperty("class", "mutedText")
        self.choose_dir_btn = QPushButton("更改…")
        self.choose_dir_btn.setObjectName("linkBtn")
        dir_row.addWidget(self.output_dir_label, stretch=1)
        dir_row.addWidget(self.choose_dir_btn)
        sb.addLayout(dir_row)

        split.addWidget(sidebar)

        # ==================== RIGHT DOCUMENT WORKSPACE ====================
        workspace = QWidget()
        ws = QVBoxLayout(workspace)
        ws.setContentsMargins(0, 0, 0, 0)
        ws.setSpacing(0)

        # Unified Top Toolbar
        toolbar = QFrame()
        toolbar.setObjectName("toolbar")
        toolbar.setFixedHeight(50)
        tb = QHBoxLayout(toolbar)
        tb.setContentsMargins(20, 0, 16, 0)
        tb.setSpacing(8)

        self.doc_title = QLabel("转写文稿")
        self.doc_title.setObjectName("docTitle")
        self.mode_badge = QLabel("就绪")
        self.mode_badge.setObjectName("modePill")
        self.mode_badge.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

        self.refine_bar = QProgressBar()
        self.refine_bar.setRange(0, 100)
        self.refine_bar.setValue(0)
        self.refine_bar.setTextVisible(False)
        self.refine_bar.setFixedWidth(100)
        self.refine_bar.setVisible(False)

        self.import_file_btn = QPushButton("导入文件")
        self.import_file_btn.setToolTip("导入本地 MP3 / MP4 / WAV 等音视频文件离线转写")
        self.refine_btn = QPushButton("重新精校")
        self.refine_btn.setEnabled(False)
        self.copy_btn = QPushButton("复制")
        self.open_dir_btn = QPushButton("打开文件夹")

        self.show_ts_btn = QPushButton("时间戳")
        self.show_ts_btn.setCheckable(True)
        self.show_ts_btn.setToolTip("在文稿中显示或隐藏时间戳")

        self.theme_combo = QComboBox()
        for code, label in SUPPORTED_THEMES:
            self.theme_combo.addItem(label, code)
        self.theme_combo.setMinimumWidth(104)
        self.theme_combo.setToolTip("实时切换独立 UI 风格（仿 macOS / 原创磁带工坊）")

        tb.addWidget(self.doc_title)
        tb.addWidget(self.mode_badge)
        tb.addWidget(self.refine_bar)
        tb.addStretch(1)
        tb.addWidget(self.import_file_btn)
        tb.addWidget(self.refine_btn)
        tb.addWidget(self.copy_btn)
        tb.addWidget(self.open_dir_btn)
        tb.addSpacing(2)
        tb.addWidget(self._make_v_divider())
        tb.addSpacing(2)
        tb.addWidget(self.show_ts_btn)
        tb.addWidget(self.theme_combo)
        ws.addWidget(toolbar)

        # Spacious Editorial Transcript Canvas
        self.transcript_view = QTextEdit()
        self.transcript_view.setObjectName("transcriptView")
        self.transcript_view.setReadOnly(True)
        self.transcript_view.setAcceptRichText(False)
        self.transcript_view.setAcceptDrops(False)
        self.transcript_view.setProperty("dragOver", False)
        self.transcript_view.setPlaceholderText(
            "点击左侧红色录音按钮内录系统声音，或将本地 MP3 / MP4 / WAV 文件拖入此处开始离线转写。"
        )
        ws.addWidget(self.transcript_view, stretch=1)

        # Subtle Bottom Status Strip
        footer = QFrame()
        footer.setObjectName("footerBar")
        footer.setFixedHeight(28)
        ft = QHBoxLayout(footer)
        ft.setContentsMargins(20, 0, 18, 0)
        ft.setSpacing(12)
        self.footer_status = QLabel("正在初始化…")
        self.footer_status.setProperty("class", "mutedText")
        drag_tip = QLabel("支持直接拖入 MP3 / MP4 / WAV / M4A")
        drag_tip.setProperty("class", "mutedText")
        ft.addWidget(self.footer_status, stretch=1)
        ft.addWidget(drag_tip)
        ws.addWidget(footer)

        split.addWidget(workspace, stretch=1)

    def _make_switch_row(self, title: str, switch: MacToggleSwitch) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        lbl = QLabel(title)
        lbl.setProperty("class", "settingLabel")
        row.addWidget(lbl)
        row.addStretch(1)
        row.addWidget(switch)
        return row

    def _set_status_text(self, message: str) -> None:
        self.footer_status.setText(message)
        self.footer_status.setToolTip(message)

    def _apply_theme(self, theme: str) -> None:
        self._theme = theme
        self.setStyleSheet(build_stylesheet(theme))

        is_studio = theme == "studio_tape"
        self.app_title.setText("AUDIOSCRIBE // 01" if is_studio else "AudioScribe")
        self.doc_title.setText("TRANSCRIPT" if is_studio else "转写文稿")
        self.sec1_label.setText("01 / 采集与模型" if is_studio else "采集与模型")
        self.sec2_label.setText("02 / 识别选项" if is_studio else "识别选项")

        for sw in (
            self.auto_refine_switch,
            self.diarize_switch,
            self.auto_stop_switch,
            self.mirror_switch,
        ):
            sw.set_style_mode(theme)
        self.record_btn.set_style_mode(theme)
        self.level_meter.set_style_mode(theme)
        self._rerender_transcript(scroll_to_bottom=False)

    def _on_theme_changed(self) -> None:
        theme = str(self.theme_combo.currentData() or "macos_light")
        self._apply_theme(theme)
        self.config.theme = theme
        self.config.save()

    def _connect_signals(self) -> None:
        self.refresh_dev_btn.clicked.connect(self._refresh_devices)
        self.record_btn.clicked.connect(self._on_record_clicked)
        self.import_file_btn.clicked.connect(self._on_import_file_clicked)
        self.copy_btn.clicked.connect(self._on_copy_clicked)
        self.refine_btn.clicked.connect(self._on_refine_clicked)
        self.open_dir_btn.clicked.connect(self._on_open_output_dir)
        self.choose_dir_btn.clicked.connect(self._on_choose_output_dir)
        self.theme_combo.currentIndexChanged.connect(self._on_theme_changed)

        self.show_ts_btn.toggled.connect(self._rerender_transcript)
        self.auto_stop_switch.toggled.connect(self.silence_spin.setEnabled)
        self.diarize_switch.toggled.connect(self.speaker_count_combo.setEnabled)

        # Persist settings on change
        self.device_combo.currentIndexChanged.connect(self._sync_ui_to_config)
        self.lang_combo.currentIndexChanged.connect(self._sync_ui_to_config)
        self.model_combo.currentIndexChanged.connect(self._sync_ui_to_config)
        self.mirror_switch.toggled.connect(self._sync_ui_to_config)
        self.auto_refine_switch.toggled.connect(self._sync_ui_to_config)
        self.diarize_switch.toggled.connect(self._sync_ui_to_config)
        self.speaker_count_combo.currentIndexChanged.connect(self._sync_ui_to_config)
        self.auto_stop_switch.toggled.connect(self._sync_ui_to_config)
        self.silence_spin.valueChanged.connect(self._sync_ui_to_config)
        self.show_ts_btn.toggled.connect(self._sync_ui_to_config)

        # Controller signals
        self.controller.state_changed.connect(self._on_state_changed)
        self.controller.status_message.connect(self._set_status_text)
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
        self._set_combo_by_data(self.theme_combo, self.config.theme)
        self.mirror_switch.setChecked(self.config.use_hf_mirror)
        self.auto_refine_switch.setChecked(self.config.auto_refine_on_stop)
        self.diarize_switch.setChecked(self.config.enable_diarization)
        self._set_combo_by_data(self.speaker_count_combo, self.config.speaker_count)
        self.speaker_count_combo.setEnabled(self.config.enable_diarization)
        self.auto_stop_switch.setChecked(self.config.auto_stop_on_silence)
        self.silence_spin.setValue(self.config.silence_stop_seconds)
        self.silence_spin.setEnabled(self.config.auto_stop_on_silence)
        self.show_ts_btn.setChecked(self.config.show_timestamps)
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
        self.config.use_hf_mirror = self.mirror_switch.isChecked()
        self.config.auto_refine_on_stop = self.auto_refine_switch.isChecked()
        self.config.enable_diarization = self.diarize_switch.isChecked()
        spk_data = self.speaker_count_combo.currentData()
        self.config.speaker_count = int(spk_data) if spk_data is not None else 0
        self.config.auto_stop_on_silence = self.auto_stop_switch.isChecked()
        self.config.silence_stop_seconds = int(self.silence_spin.value())
        self.config.show_timestamps = self.show_ts_btn.isChecked()
        self.config.theme = self._theme
        self.config.save()

    def _update_output_dir_label(self) -> None:
        p = Path(self.config.output_dir)
        short = p.name if len(str(p)) > 26 else str(p)
        self.output_dir_label.setText(f"输出目录：{short}")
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
        short = label.replace("GPU: ", "").replace(" (CUDA float16)", " · CUDA")
        self.device_badge.setText(short)
        self.device_badge.setToolTip(label)
        ready_color = "#2F6F4E" if self._theme == "studio_tape" else "#34C759"
        self.status_dot.set_color(ready_color if is_gpu else "#FF9500")

    def _on_record_clicked(self) -> None:
        state = self.controller.state
        if state == AppState.IDLE:
            dev = self.device_combo.currentData()
            if not isinstance(dev, AudioDeviceInfo):
                QMessageBox.warning(
                    self,
                    "未选择播放设备",
                    "未检测到可用的 Windows 播放设备，请点击刷新按钮重试。",
                )
                return
            self._sync_ui_to_config()
            self.timer_label.setText("00:00")
            self.silence_hint_label.setText("正在加载模型…")
            self.controller.start_recording(dev)
        elif state in (AppState.RECORDING, AppState.LOADING_MODEL):
            self.controller.stop_recording(auto_stopped=False)

    def _on_state_changed(self, state_str: str) -> None:
        state = AppState(state_str)
        is_idle = state == AppState.IDLE
        is_recording = state == AppState.RECORDING
        is_loading = state == AppState.LOADING_MODEL
        is_refining = state == AppState.REFINING

        for w in (
            self.device_combo,
            self.refresh_dev_btn,
            self.model_combo,
            self.mirror_switch,
            self.auto_stop_switch,
            self.import_file_btn,
        ):
            w.setEnabled(is_idle)
        self.silence_spin.setEnabled(is_idle and self.auto_stop_switch.isChecked())
        self.auto_refine_switch.setEnabled(is_idle or is_recording)
        self.diarize_switch.setEnabled(is_idle or is_recording)
        self.speaker_count_combo.setEnabled(
            (is_idle or is_recording) and self.diarize_switch.isChecked()
        )
        self.lang_combo.setEnabled(is_idle)

        if is_recording:
            self.record_btn.set_recording(True)
            self.record_btn.setEnabled(True)
            self.level_meter.set_recording(True)
            self.status_dot.set_color("#E84A27" if self._theme == "studio_tape" else "#FF3B30")
            self.mode_badge.setText("正在录制")
            self.refine_bar.setVisible(False)
        elif is_loading:
            self.record_btn.set_recording(True)
            self.record_btn.setEnabled(True)
            self.level_meter.set_recording(False)
            self.mode_badge.setText("加载模型中")
            self.refine_bar.setVisible(False)
        elif is_refining:
            self.record_btn.set_recording(False)
            self.record_btn.setEnabled(False)
            self.level_meter.set_recording(False)
            self.mode_badge.setText("高精度精校中")
            self.refine_bar.setVisible(True)
        elif state == AppState.EXPORTING:
            self.record_btn.set_recording(False)
            self.record_btn.setEnabled(False)
            self.mode_badge.setText("正在导出")
            self.refine_bar.setVisible(False)
        else:
            self.record_btn.set_recording(False)
            self.record_btn.setEnabled(True)
            self.level_meter.reset()
            self.refine_bar.setVisible(False)
            self.silence_hint_label.setText("点击红钮开始内录")
            if self.device_badge.text().endswith("CUDA"):
                self.status_dot.set_color("#2F6F4E" if self._theme == "studio_tape" else "#34C759")

        has_export = (
            self.controller.last_export is not None
            and self.controller.last_export.audio_path.exists()
        )
        self.refine_btn.setEnabled(is_idle and has_export)

    def _on_timer_updated(self, elapsed_sec: float, silence_sec: float, has_speech: bool) -> None:
        self.timer_label.setText(format_mmss(elapsed_sec))
        if not has_speech:
            self.silence_hint_label.setText("等待系统播放声音…")
        elif self.config.auto_stop_on_silence and silence_sec >= 1.0:
            self.silence_hint_label.setText(
                f"静音 {int(silence_sec)}s / {self.config.silence_stop_seconds}s"
            )
        else:
            self.silence_hint_label.setText("正在采集语音")

    def _build_copyable_text(self) -> str:
        paragraphs = format_paragraphs(self._segments)
        show_ts = self.show_ts_btn.isChecked()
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
            self.mode_badge.setText("高精度精校完成")
        elif not segments:
            self.mode_badge.setText("就绪")

    def _rerender_transcript(self, scroll_to_bottom: bool = False) -> None:
        paragraphs = format_paragraphs(self._segments)
        if not paragraphs:
            self.transcript_view.clear()
            return

        show_ts = self.show_ts_btn.isChecked()
        is_studio = self._theme == "studio_tape"
        is_dark = self._theme == "macos_dark"

        body_color = "#F5F5F7" if is_dark else ("#1C1B18" if is_studio else "#1D1D1F")
        ts_color = "#7D766B" if is_studio else "#8E8E93"
        rule_color = "#E6E0D4"

        html_blocks: list[str] = []
        for idx, para in enumerate(paragraphs):
            body = html.escape(para.text)
            ts = html.escape(format_mmss(para.start))

            if is_studio:
                # Print Magazine / Interview Script layout on archival paper
                if para.speaker:
                    spk_color = get_speaker_color(self._theme, para.speaker)
                    parts = para.speaker.split()
                    spk_tag = (
                        f"SPEAKER {int(parts[-1]):02d}"
                        if len(parts) == 2 and parts[-1].isdigit()
                        else para.speaker.upper()
                    )
                    meta_ts = f" &middot; {ts}" if show_ts else ""
                    sep = (
                        f'<p style="margin:0 0 12px 0; border-top:1px solid {rule_color}; '
                        f'font-size:1px; line-height:1px;">&nbsp;</p>'
                        if idx > 0
                        else ""
                    )
                    html_blocks.append(
                        f"{sep}"
                        f'<p style="margin:0 0 4px 0; line-height:130%;">'
                        f'<span style="color:{spk_color}; font-family:Consolas,monospace; '
                        f'font-size:11.5px; font-weight:700; letter-spacing:0.6px;">'
                        f"{html.escape(spk_tag)}</span>"
                        f'<span style="color:{ts_color}; font-family:Consolas,monospace; '
                        f'font-size:11px;">{meta_ts}</span></p>'
                        f'<p style="margin:0 0 16px 0; line-height:180%; color:{body_color}; '
                        f'font-family:Georgia, \'Microsoft YaHei UI\', serif; font-size:15px;">'
                        f"{body}</p>"
                    )
                else:
                    prefix = (
                        f'<span style="color:{ts_color}; font-family:Consolas,monospace; '
                        f'font-size:11px;">[{ts}]</span>&nbsp;&nbsp;'
                        if show_ts
                        else ""
                    )
                    html_blocks.append(
                        f'<p style="margin:0 0 14px 0; line-height:180%; color:{body_color}; '
                        f'font-family:Georgia, \'Microsoft YaHei UI\', serif; font-size:15px;">'
                        f"{prefix}{body}</p>"
                    )
            else:
                # Apple Podcasts / MacWhisper clean sans-serif layout
                if para.speaker:
                    spk_color = get_speaker_color(self._theme, para.speaker)
                    spk = html.escape(para.speaker)
                    ts_html = (
                        f'&nbsp;&nbsp;<span style="color:{ts_color}; font-family:Consolas,monospace; '
                        f'font-size:11px; font-weight:400;">{ts}</span>'
                        if show_ts
                        else ""
                    )
                    html_blocks.append(
                        f'<p style="margin:0 0 3px 0; line-height:130%;">'
                        f'<span style="color:{spk_color}; font-size:12px; font-weight:700;">'
                        f"{spk}</span>{ts_html}</p>"
                        f'<p style="margin:0 0 18px 0; line-height:175%; color:{body_color};">'
                        f"{body}</p>"
                    )
                else:
                    prefix = (
                        f'<span style="color:{ts_color}; font-family:Consolas,monospace; '
                        f'font-size:11.5px;">{ts}</span>&nbsp;&nbsp;&nbsp;'
                        if show_ts
                        else ""
                    )
                    html_blocks.append(
                        f'<p style="margin:0 0 14px 0; line-height:175%; color:{body_color};">'
                        f"{prefix}{body}</p>"
                    )

        self.transcript_view.setHtml("".join(html_blocks))
        if scroll_to_bottom:
            bar = self.transcript_view.verticalScrollBar()
            bar.setValue(bar.maximum())

    def _on_export_completed(self, result: ExportResult) -> None:
        self.refine_btn.setEnabled(self.controller.state == AppState.IDLE)
        if not self._segments:
            self.mode_badge.setText("已保存（无语音）")
        elif self.mode_badge.text() == "正在录制":
            self.mode_badge.setText("实时转写已保存")

    def _on_copy_clicked(self) -> None:
        text = self._build_copyable_text().strip()
        if not text:
            self._set_status_text("当前没有可复制的文稿内容。")
            return
        QApplication.clipboard().setText(text)
        self.copy_btn.setText("已复制 ✓")
        QTimer.singleShot(1500, lambda: self.copy_btn.setText("复制"))
        self._set_status_text("已复制分段落文稿到剪贴板。")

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
                self._set_status_text(f"松开鼠标即可开始离线转写：{media_path.name}")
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
            self._set_status_text("仅支持拖入本地音频/视频文件（如 .mp3、.mp4、.wav、.m4a）。")
            return
        event.acceptProposedAction()
        self._sync_ui_to_config()
        self.controller.transcribe_local_file(media_path)

    def _on_error(self, message: str) -> None:
        self._set_status_text(message)
        QMessageBox.warning(self, "AudioScribe 提示", message)

    def closeEvent(self, event) -> None:  # noqa: N802
        self._sync_ui_to_config()
        self.controller.shutdown()
        super().closeEvent(event)
