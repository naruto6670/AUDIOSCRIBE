"""macOS Voice Memos-inspired scrolling live audio waveform meter."""

from __future__ import annotations

from collections import deque

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter
from PySide6.QtWidgets import QWidget


class AudioLevelMeter(QWidget):
    """Minimalist scrolling vertical-bar waveform inspired by Apple Voice Memos.

    Preserves the `set_level(rms, db)` and `reset()` public API.
    """

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._num_bars = 36
        self._history: deque[float] = deque([0.0] * self._num_bars, maxlen=self._num_bars)
        self._db = -60.0
        self._active = False
        self._recording = False
        self._dark = False

        self.setFixedHeight(36)
        self.setMinimumWidth(160)

    def set_dark_mode(self, dark: bool) -> None:
        self._dark = dark
        self.update()

    def set_recording(self, recording: bool) -> None:
        self._recording = recording
        self.update()

    def set_level(self, rms: float, db: float) -> None:
        # Map [-54 dB .. -2 dB] smoothly into [0 .. 1] for expressive speech waveform
        norm = max(0.0, min(1.0, (db + 54.0) / 50.0))
        # Subtle perceptual curve so quiet speech still registers cleanly
        visual = norm ** 0.85 if norm > 0.02 else 0.0
        self._history.append(visual)
        self._db = max(-60.0, min(0.0, db))
        self._active = rms >= 0.008
        self.update()

    def reset(self) -> None:
        self._history = deque([0.0] * self._num_bars, maxlen=self._num_bars)
        self._db = -60.0
        self._active = False
        self._recording = False
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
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

        # Hair-thin center baseline (Apple Voice Memos signature detail)
        mid_y = wave_rect.center().y()
        baseline_color = QColor("#38383A") if self._dark else QColor("#E5E5EA")
        painter.setPen(baseline_color)
        painter.drawLine(
            int(wave_rect.left()),
            int(mid_y),
            int(wave_rect.right()),
            int(mid_y),
        )

        # Draw crisp slim vertical bars (no gradients, no neon)
        n = len(self._history)
        slot_w = wave_rect.width() / float(max(1, n))
        bar_w = max(2.0, min(3.0, slot_w * 0.48))
        max_h = wave_rect.height() - 4.0

        idle_bar = QColor("#48484A") if self._dark else QColor("#D1D1D6")
        if self._recording:
            active_bar = QColor("#FF453A") if self._dark else QColor("#FF3B30")
        else:
            active_bar = QColor("#0A84FF") if self._dark else QColor("#007AFF")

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

        # Subtle tabular dB readout on the right
        text_rect = QRectF(wave_rect.right() + 6.0, rect.top(), db_width, rect.height())
        font = QFont("Consolas", 9)
        painter.setFont(font)
        if not self._active and self._db <= -55.0:
            painter.setPen(QColor("#8E8E93"))
            label = "静音"
        else:
            painter.setPen(
                (QColor("#F5F5F7") if self._dark else QColor("#1D1D1F"))
                if self._active
                else QColor("#8E8E93")
            )
            label = f"{self._db:.0f} dB"
        painter.drawText(text_rect, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, label)
        painter.end()
