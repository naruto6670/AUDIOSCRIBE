"""Authentic macOS-inspired custom Qt widgets (toggle switch, Voice Memos button, status dot)."""

from __future__ import annotations

from PySide6.QtCore import QEasingCurve, QPointF, QRectF, QSize, Qt, QVariantAnimation
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QAbstractButton, QWidget


class MacToggleSwitch(QAbstractButton):
    """Native macOS Sonoma-style pill toggle switch with smooth thumb animation."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(36, 20)

        self._pos = 0.0
        self._dark = False
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(140)
        self._anim.setEasingCurve(QEasingCurve.Type.InOutCubic)
        self._anim.valueChanged.connect(self._on_anim_value)
        self.toggled.connect(self._start_anim)

    def set_dark_mode(self, dark: bool) -> None:
        self._dark = dark
        self.update()

    def setChecked(self, checked: bool) -> None:  # noqa: N802
        super().setChecked(checked)
        self._anim.stop()
        self._pos = 1.0 if checked else 0.0
        self.update()

    def _start_anim(self, checked: bool) -> None:
        self._anim.stop()
        self._anim.setStartValue(self._pos)
        self._anim.setEndValue(1.0 if checked else 0.0)
        self._anim.start()

    def _on_anim_value(self, value: float) -> None:
        self._pos = float(value)
        self.update()

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(36, 20)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        w, h = float(self.width()), float(self.height())
        radius = h / 2.0

        # Track color (interpolated cleanly between off gray and Apple System Blue/Green)
        if not self.isEnabled():
            off_c = QColor("#3A3A3C") if self._dark else QColor("#E5E5EA")
            on_c = QColor("#2D5A88") if self._dark else QColor("#99C8FF")
        else:
            off_c = QColor("#48484A") if self._dark else QColor("#D1D1D6")
            on_c = QColor("#0A84FF") if self._dark else QColor("#007AFF")

        t = self._pos
        track = QColor(
            int(off_c.red() + (on_c.red() - off_c.red()) * t),
            int(off_c.green() + (on_c.green() - off_c.green()) * t),
            int(off_c.blue() + (on_c.blue() - off_c.blue()) * t),
        )

        track_path = QPainterPath()
        track_path.addRoundedRect(QRectF(0.5, 0.5, w - 1.0, h - 1.0), radius, radius)
        painter.fillPath(track_path, track)

        # Crisp white circular thumb with subtle macOS shadow
        margin = 2.0
        knob_d = h - margin * 2.0
        knob_x = margin + (w - margin * 2.0 - knob_d) * t
        knob_rect = QRectF(knob_x, margin, knob_d, knob_d)

        shadow_rect = knob_rect.translated(0.0, 0.8)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(0, 0, 0, 42 if not self._dark else 70))
        painter.drawEllipse(shadow_rect)

        painter.setBrush(QColor("#FFFFFF") if self.isEnabled() else QColor("#F2F2F7"))
        painter.drawEllipse(knob_rect)
        painter.end()


class VoiceMemosRecordButton(QAbstractButton):
    """Apple Voice Memos-inspired circular Record / rounded-square Stop button."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(54, 54)

        self._recording = False
        self._hovered = False
        self._pressed = False
        self._dark = False
        self._morph = 0.0  # 0.0 = circle (idle), 1.0 = rounded square (recording)

        self._anim = QVariantAnimation(self)
        self._anim.setDuration(170)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim.valueChanged.connect(self._on_morph)

    def set_dark_mode(self, dark: bool) -> None:
        self._dark = dark
        self.update()

    def set_recording(self, recording: bool) -> None:
        if self._recording == recording:
            return
        self._recording = recording
        self._anim.stop()
        self._anim.setStartValue(self._morph)
        self._anim.setEndValue(1.0 if recording else 0.0)
        self._anim.start()

    def _on_morph(self, val: float) -> None:
        self._morph = float(val)
        self.update()

    def enterEvent(self, event) -> None:  # noqa: N802
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._hovered = False
        self._pressed = False
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        self._pressed = True
        self.update()
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        self._pressed = False
        self.update()
        super().mouseReleaseEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        cx, cy = self.width() / 2.0, self.height() / 2.0
        outer_r = min(cx, cy) - 2.5

        # Outer hairline ring (classic Voice Memos chrome)
        ring_color = QColor("#636366") if self._dark else QColor("#C7C7CC")
        if not self.isEnabled():
            ring_color = QColor("#3A3A3C") if self._dark else QColor("#E5E5EA")
        painter.setPen(QPen(ring_color, 2.2))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(QPointF(cx, cy), outer_r, outer_r)

        # Inner red morphing glyph (circle -> rounded square)
        if not self.isEnabled():
            fill = QColor("#636366") if self._dark else QColor("#D1D1D6")
        else:
            fill = QColor("#FF453A") if self._dark else QColor("#FF3B30")
            if self._pressed:
                fill = fill.darker(118)
            elif self._hovered:
                fill = fill.darker(106)

        t = self._morph
        # Idle diameter ~ 40px -> Recording square ~ 20px
        size = 40.0 * (1.0 - t) + 20.0 * t
        if self._pressed:
            size *= 0.94
        corner = (size / 2.0) * (1.0 - t) + 5.0 * t
        rect = QRectF(cx - size / 2.0, cy - size / 2.0, size, size)

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(fill)
        painter.drawRoundedRect(rect, corner, corner)
        painter.end()


class StatusDot(QWidget):
    """Minimal 8px macOS indicator dot (green/amber/red)."""

    def __init__(self, color: str = "#8E8E93", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._color = QColor(color)
        self.setFixedSize(10, 10)

    def set_color(self, hex_color: str) -> None:
        self._color = QColor(hex_color)
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(self._color)
        painter.drawEllipse(QRectF(1.5, 1.5, 7.0, 7.0))
        painter.end()
