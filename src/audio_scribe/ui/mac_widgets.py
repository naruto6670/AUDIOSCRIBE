"""Dual-personality custom Qt widgets supporting both macOS and Studio Tape (Braun) themes."""

from __future__ import annotations

from PySide6.QtCore import QEasingCurve, QPointF, QRectF, QSize, Qt, QVariantAnimation
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QAbstractButton, QWidget


class MacToggleSwitch(QAbstractButton):
    """Adaptive toggle switch:
    - macOS themes: native Sonoma rounded pill switch
    - Studio Tape theme: precision mechanical slide rocker with vermilion pip
    """

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(36, 20)

        self._pos = 0.0
        self._style_mode = "macos_light"
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(140)
        self._anim.setEasingCurve(QEasingCurve.Type.InOutCubic)
        self._anim.valueChanged.connect(self._on_anim_value)
        self.toggled.connect(self._start_anim)

    def set_style_mode(self, mode: str) -> None:
        self._style_mode = mode
        self.update()

    def set_dark_mode(self, dark: bool) -> None:
        self.set_style_mode("macos_dark" if dark else "macos_light")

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
        if self._style_mode == "studio_tape":
            self._paint_studio_rocker()
        else:
            self._paint_macos_pill()

    def _paint_macos_pill(self) -> None:
        dark = self._style_mode == "macos_dark"
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        w, h = float(self.width()), float(self.height())
        radius = h / 2.0

        if not self.isEnabled():
            off_c = QColor("#3A3A3C") if dark else QColor("#E5E5EA")
            on_c = QColor("#2D5A88") if dark else QColor("#99C8FF")
        else:
            off_c = QColor("#48484A") if dark else QColor("#D1D1D6")
            on_c = QColor("#0A84FF") if dark else QColor("#007AFF")

        t = self._pos
        track = QColor(
            int(off_c.red() + (on_c.red() - off_c.red()) * t),
            int(off_c.green() + (on_c.green() - off_c.green()) * t),
            int(off_c.blue() + (on_c.blue() - off_c.blue()) * t),
        )

        track_path = QPainterPath()
        track_path.addRoundedRect(QRectF(0.5, 0.5, w - 1.0, h - 1.0), radius, radius)
        painter.fillPath(track_path, track)

        margin = 2.0
        knob_d = h - margin * 2.0
        knob_x = margin + (w - margin * 2.0 - knob_d) * t
        knob_rect = QRectF(knob_x, margin, knob_d, knob_d)

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(0, 0, 0, 42 if not dark else 70))
        painter.drawEllipse(knob_rect.translated(0.0, 0.8))

        painter.setBrush(QColor("#FFFFFF") if self.isEnabled() else QColor("#F2F2F7"))
        painter.drawEllipse(knob_rect)
        painter.end()

    def _paint_studio_rocker(self) -> None:
        """Braun / Teenage Engineering recessed mechanical slide switch."""
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        w, h = float(self.width()), float(self.height())
        t = self._pos

        # Recessed machined slot
        off_c = QColor("#CFC9BC")
        on_c = QColor("#262522") if self.isEnabled() else QColor("#7D776C")
        slot = QColor(
            int(off_c.red() + (on_c.red() - off_c.red()) * t),
            int(off_c.green() + (on_c.green() - off_c.green()) * t),
            int(off_c.blue() + (on_c.blue() - off_c.blue()) * t),
        )
        painter.setPen(QPen(QColor("#A8A194"), 1.0))
        painter.setBrush(slot)
        painter.drawRoundedRect(QRectF(0.5, 1.5, w - 1.0, h - 3.0), 3.0, 3.0)

        # Tactile rectangular slider cap with knurl lines and vermilion pip
        cap_w = 16.0
        cap_h = h - 5.0
        cap_x = 2.5 + (w - 5.0 - cap_w) * t
        cap_rect = QRectF(cap_x, 2.5, cap_w, cap_h)

        painter.setPen(QPen(QColor("#8E877A"), 0.8))
        painter.setBrush(QColor("#FAF8F4") if self.isEnabled() else QColor("#E4DFD5"))
        painter.drawRoundedRect(cap_rect, 2.0, 2.0)

        # Active indicator pip (vermilion orange when ON, muted dot when OFF)
        pip_color = QColor("#E84A27") if t > 0.5 else QColor("#A69F92")
        if not self.isEnabled():
            pip_color = QColor("#B8B1A3")
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(pip_color)
        cx, cy = cap_rect.center().x(), cap_rect.center().y()
        painter.drawEllipse(QPointF(cx, cy), 2.3, 2.3)
        painter.end()


class VoiceMemosRecordButton(QAbstractButton):
    """Adaptive primary transport button:
    - macOS themes: Apple Voice Memos outer ring + morphing red circle/square
    - Studio Tape theme: Braun / Teenage Engineering beveled vermilion hardware keycap
    """

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(54, 54)

        self._recording = False
        self._hovered = False
        self._pressed = False
        self._style_mode = "macos_light"
        self._morph = 0.0

        self._anim = QVariantAnimation(self)
        self._anim.setDuration(170)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim.valueChanged.connect(self._on_morph)

    def set_style_mode(self, mode: str) -> None:
        self._style_mode = mode
        self.update()

    def set_dark_mode(self, dark: bool) -> None:
        self.set_style_mode("macos_dark" if dark else "macos_light")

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
        if self._style_mode == "studio_tape":
            self._paint_studio_keycap()
        else:
            self._paint_macos_voice_memos()

    def _paint_macos_voice_memos(self) -> None:
        dark = self._style_mode == "macos_dark"
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        cx, cy = self.width() / 2.0, self.height() / 2.0
        outer_r = min(cx, cy) - 2.5

        ring_color = QColor("#636366") if dark else QColor("#C7C7CC")
        if not self.isEnabled():
            ring_color = QColor("#3A3A3C") if dark else QColor("#E5E5EA")
        painter.setPen(QPen(ring_color, 2.2))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(QPointF(cx, cy), outer_r, outer_r)

        if not self.isEnabled():
            fill = QColor("#636366") if dark else QColor("#D1D1D6")
        else:
            fill = QColor("#FF453A") if dark else QColor("#FF3B30")
            if self._pressed:
                fill = fill.darker(118)
            elif self._hovered:
                fill = fill.darker(106)

        t = self._morph
        size = 40.0 * (1.0 - t) + 20.0 * t
        if self._pressed:
            size *= 0.94
        corner = (size / 2.0) * (1.0 - t) + 5.0 * t
        rect = QRectF(cx - size / 2.0, cy - size / 2.0, size, size)

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(fill)
        painter.drawRoundedRect(rect, corner, corner)
        painter.end()

    def _paint_studio_keycap(self) -> None:
        """Braun / Teenage Engineering tactile physical keycap button."""
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        w, h = float(self.width()), float(self.height())
        # Machined bezel well
        well_rect = QRectF(1.0, 1.0, w - 2.0, h - 2.0)
        painter.setPen(QPen(QColor("#A9A295"), 1.0))
        painter.setBrush(QColor("#C6C0B4"))
        painter.drawRoundedRect(well_rect, 8.0, 8.0)

        press_y = 2.0 if self._pressed else 0.0

        # Physical bottom bevel shadow (disappears when pressed)
        if not self._pressed:
            shadow_rect = QRectF(4.0, 6.0, w - 8.0, h - 8.5)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor("#8E2C14") if (self.isEnabled() and not self._recording) else QColor("#141312"))
            painter.drawRoundedRect(shadow_rect, 6.5, 6.5)

        # Keycap face: Braun vermilion when idle, matte charcoal when recording
        if not self.isEnabled():
            face = QColor("#B7B0A2")
        elif self._recording:
            face = QColor("#262522")
            if self._hovered and not self._pressed:
                face = QColor("#34322E")
        else:
            face = QColor("#E84A27")
            if self._hovered and not self._pressed:
                face = QColor("#F05532")

        cap_rect = QRectF(4.0, 3.5 + press_y, w - 8.0, h - 9.5)
        painter.setPen(QPen(QColor(255, 255, 255, 45), 1.0))
        painter.setBrush(face)
        painter.drawRoundedRect(cap_rect, 6.5, 6.5)

        # Center recessed tactile symbol (white circle when idle -> vermilion square when recording)
        cx, cy = cap_rect.center().x(), cap_rect.center().y()
        t = self._morph
        glyph_size = 15.0 * (1.0 - t) + 14.0 * t
        corner = (glyph_size / 2.0) * (1.0 - t) + 2.5 * t
        glyph_color = QColor("#E84A27") if self._recording else QColor("#FAF8F4")
        if not self.isEnabled():
            glyph_color = QColor("#E6E1D7")

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(glyph_color)
        painter.drawRoundedRect(
            QRectF(cx - glyph_size / 2.0, cy - glyph_size / 2.0, glyph_size, glyph_size),
            corner,
            corner,
        )
        painter.end()


class StatusDot(QWidget):
    """Minimal 8px hardware status LED dot."""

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
