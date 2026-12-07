"""Dual-mode audio meter: macOS Voice Memos waveform & Studio Tape hardware LED VU meter."""

from __future__ import annotations

from collections import deque

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QWidget


class AudioLevelMeter(QWidget):
    """Adaptive audio level visualization preserving `set_level(rms, db)` & `reset()`.

    - macOS themes: minimalist scrolling Voice Memos vertical-bar waveform.
    - Studio Tape theme: recessed graphite hardware 22-segment analog LED VU meter with peak hold.
    """

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._num_bars = 36
        self._history: deque[float] = deque([0.0] * self._num_bars, maxlen=self._num_bars)
        self._level = 0.0
        self._peak = 0.0
        self._db = -60.0
        self._active = False
        self._recording = False
        self._style_mode = "macos_light"

        self.setFixedHeight(32)
        self.setMinimumWidth(160)

    def set_style_mode(self, mode: str) -> None:
        self._style_mode = mode
        self.update()

    def set_dark_mode(self, dark: bool) -> None:
        self.set_style_mode("macos_dark" if dark else "macos_light")

    def set_recording(self, recording: bool) -> None:
        self._recording = recording
        self.update()

    def set_level(self, rms: float, db: float) -> None:
        norm = max(0.0, min(1.0, (db + 54.0) / 50.0))
        visual = norm ** 0.85 if norm > 0.02 else 0.0
        self._history.append(visual)
        self._level = visual
        if visual >= self._peak:
            self._peak = visual
        else:
            self._peak = max(visual, self._peak - 0.035)
        self._db = max(-60.0, min(0.0, db))
        self._active = rms >= 0.008
        self.update()

    def reset(self) -> None:
        self._history = deque([0.0] * self._num_bars, maxlen=self._num_bars)
        self._level = 0.0
        self._peak = 0.0
        self._db = -60.0
        self._active = False
        self._recording = False
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        if self._style_mode == "studio_tape":
            self._paint_studio_vu()
        else:
            self._paint_macos_waveform()

    def _paint_macos_waveform(self) -> None:
        dark = self._style_mode == "macos_dark"
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        rect = QRectF(self.rect()).adjusted(2, 2, -2, -2)
        db_width = 48.0
        wave_rect = QRectF(
            rect.left(),
            rect.top(),
            max(40.0, rect.width() - db_width - 6.0),
            rect.height(),
        )

        mid_y = wave_rect.center().y()
        baseline_color = QColor("#38383A") if dark else QColor("#E5E5EA")
        painter.setPen(baseline_color)
        painter.drawLine(
            int(wave_rect.left()),
            int(mid_y),
            int(wave_rect.right()),
            int(mid_y),
        )

        n = len(self._history)
        slot_w = wave_rect.width() / float(max(1, n))
        bar_w = max(2.0, min(3.0, slot_w * 0.48))
        max_h = wave_rect.height() - 4.0

        idle_bar = QColor("#48484A") if dark else QColor("#D1D1D6")
        if self._recording:
            active_bar = QColor("#FF453A") if dark else QColor("#FF3B30")
        else:
            active_bar = QColor("#0A84FF") if dark else QColor("#007AFF")

        painter.setPen(Qt.PenStyle.NoPen)
        for i, val in enumerate(self._history):
            x = wave_rect.left() + i * slot_w + (slot_w - bar_w) / 2.0
            if val <= 0.02:
                bar_h = 3.0
                painter.setBrush(idle_bar)
            else:
                bar_h = max(4.0, val * max_h)
                painter.setBrush(active_bar)
            y = mid_y - bar_h / 2.0
            painter.drawRoundedRect(QRectF(x, y, bar_w, bar_h), bar_w / 2.0, bar_w / 2.0)

        text_rect = QRectF(wave_rect.right() + 6.0, rect.top(), db_width, rect.height())
        painter.setFont(QFont("Consolas", 9))
        if not self._active and self._db <= -55.0:
            painter.setPen(QColor("#8E8E93"))
            label = "静音"
        else:
            painter.setPen(
                (QColor("#F5F5F7") if dark else QColor("#1D1D1F"))
                if self._active
                else QColor("#8E8E93")
            )
            label = f"{self._db:.0f} dB"
        painter.drawText(text_rect, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, label)
        painter.end()

    def _paint_studio_vu(self) -> None:
        """Broadcast-style recessed matte-black segmented LED VU meter."""
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        rect = QRectF(self.rect()).adjusted(0.5, 1.0, -0.5, -1.0)
        # Recessed dark hardware instrument window
        painter.setPen(QPen(QColor("#141312"), 1.0))
        painter.setBrush(QColor("#232220"))
        painter.drawRoundedRect(rect, 3.0, 3.0)

        inner = rect.adjusted(6.0, 4.0, -6.0, -3.0)
        db_w = 42.0
        meter_rect = QRectF(inner.left(), inner.top(), max(40.0, inner.width() - db_w - 6.0), 11.0)

        num_segs = 20
        gap = 2.0
        seg_w = (meter_rect.width() - gap * (num_segs - 1)) / float(num_segs)
        lit_count = int(round(self._level * num_segs))
        peak_idx = int(round(self._peak * num_segs)) - 1

        painter.setPen(Qt.PenStyle.NoPen)
        for i in range(num_segs):
            x = meter_rect.left() + i * (seg_w + gap)
            seg_rect = QRectF(x, meter_rect.top(), seg_w, meter_rect.height())
            is_lit = i < lit_count
            is_peak = self._peak > 0.04 and i == peak_idx

            if i >= num_segs - 3:
                on_color = QColor("#E84A27")   # Braun vermilion peak zone
                off_color = QColor("#3D2722")
            elif i >= num_segs - 7:
                on_color = QColor("#EAB308")   # Warm studio amber
                off_color = QColor("#3D3520")
            else:
                on_color = QColor("#67C284")   # Muted analog phosphor green
                off_color = QColor("#2C352E")

            painter.setBrush(on_color if (is_lit or is_peak) else off_color)
            painter.drawRoundedRect(seg_rect, 1.0, 1.0)

        # Engraved miniature dB scale labels underneath the LED row
        scale_y = meter_rect.bottom() + 1.5
        painter.setFont(QFont("Consolas", 7))
        painter.setPen(QColor("#8C867B"))
        marks = [(0.0, "-48"), (0.35, "-24"), (0.68, "-12"), (0.86, "-3"), (1.0, "0")]
        for frac, text in marks:
            mx = meter_rect.left() + meter_rect.width() * frac
            align = Qt.AlignmentFlag.AlignLeft if frac == 0.0 else (
                Qt.AlignmentFlag.AlignRight if frac == 1.0 else Qt.AlignmentFlag.AlignHCenter
            )
            box = QRectF(mx - 14.0 if 0.0 < frac < 1.0 else (mx - 20.0 if frac == 1.0 else mx), scale_y, 28.0, 10.0)
            painter.drawText(box, align | Qt.AlignmentFlag.AlignTop, text)

        # Right-side warm cream LED numeric readout
        db_rect = QRectF(meter_rect.right() + 4.0, inner.top(), db_w, inner.height())
        painter.setFont(QFont("Consolas", 8.5, QFont.Weight.Bold))
        if not self._active and self._db <= -55.0:
            painter.setPen(QColor("#7D776C"))
            label = "MUTE"
        else:
            painter.setPen(QColor("#E84A27") if self._db > -6.0 else QColor("#F4EFE6"))
            label = f"{self._db:.0f}dB"
        painter.drawText(db_rect, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, label)
        painter.end()
