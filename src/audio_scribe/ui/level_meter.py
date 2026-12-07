"""Custom smooth QPainter audio level meter widget."""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPainterPath
from PySide6.QtWidgets import QWidget


class AudioLevelMeter(QWidget):
    """Horizontal gradient audio level meter with peak hold indicator."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._level = 0.0   # 0.0 .. 1.0
        self._peak = 0.0    # 0.0 .. 1.0
        self._db = -60.0
        self._active = False
        self.setMinimumHeight(28)
        self.setMinimumWidth(180)

    def set_level(self, rms: float, db: float) -> None:
        normalized = max(0.0, min(1.0, (db + 60.0) / 60.0))
        self._level = normalized
        self._db = max(-60.0, min(0.0, db))
        self._active = rms >= 0.008
        if normalized >= self._peak:
            self._peak = normalized
        else:
            self._peak = max(normalized, self._peak - 0.025)
        self.update()

    def reset(self) -> None:
        self._level = 0.0
        self._peak = 0.0
        self._db = -60.0
        self._active = False
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        rect = QRectF(self.rect()).adjusted(1, 2, -1, -2)
        label_width = 76.0
        bar_rect = QRectF(rect.left(), rect.top() + 3, max(20.0, rect.width() - label_width), rect.height() - 6)
        radius = bar_rect.height() / 2.0

        # Track background
        track_path = QPainterPath()
        track_path.addRoundedRect(bar_rect, radius, radius)
        painter.fillPath(track_path, QColor("#1E293B"))

        # Active level gradient bar
        if self._level > 0.005:
            fill_w = max(bar_rect.height(), bar_rect.width() * self._level)
            fill_w = min(bar_rect.width(), fill_w)
            fill_rect = QRectF(bar_rect.left(), bar_rect.top(), fill_w, bar_rect.height())

            grad = QLinearGradient(bar_rect.left(), 0, bar_rect.right(), 0)
            grad.setColorAt(0.0, QColor("#10B981"))
            grad.setColorAt(0.72, QColor("#F59E0B"))
            grad.setColorAt(1.0, QColor("#EF4444"))

            painter.save()
            painter.setClipPath(track_path)
            painter.fillRect(fill_rect, grad)
            painter.restore()

        # Peak hold marker
        if self._peak > 0.02:
            peak_x = bar_rect.left() + bar_rect.width() * self._peak
            painter.setPen(QColor("#F8FAFC"))
            painter.drawLine(
                int(peak_x),
                int(bar_rect.top() + 2),
                int(peak_x),
                int(bar_rect.bottom() - 2),
            )

        # Right-side status text
        text_rect = QRectF(bar_rect.right() + 8, rect.top(), label_width - 8, rect.height())
        font = QFont(self.font())
        font.setPointSize(9)
        font.setBold(self._active)
        painter.setFont(font)
        if self._level <= 0.01:
            painter.setPen(QColor("#64748B"))
            label = "静音"
        else:
            painter.setPen(QColor("#34D399") if self._active else QColor("#94A3B8"))
            label = f"{self._db:.0f} dB"
        painter.drawText(text_rect, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, label)
        painter.end()
