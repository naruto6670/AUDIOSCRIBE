"""Independent UI theme definitions: macOS (Light/Dark) and Studio Tape (Braun Editorial)."""

from __future__ import annotations

SPEAKER_COLORS: dict[str, list[str]] = {
    "macos_light": [
        "#007AFF",  # Apple System Blue
        "#AF52DE",  # Apple System Purple
        "#D97706",  # Warm Amber
        "#248A3D",  # Apple Green
        "#D70015",  # Apple Crimson
    ],
    "macos_dark": [
        "#0A84FF",
        "#BF5AF2",
        "#FF9F0A",
        "#30D158",
        "#FF453A",
    ],
    "studio_tape": [
        "#D94321",  # Braun Signal Vermilion
        "#1E559B",  # Archival Cobalt Ink
        "#2A6B4F",  # Studio Olive Green
        "#8F4B1E",  # Warm Umber
        "#6D3A82",  # Editorial Plum
    ],
}


def get_speaker_color(theme: str, speaker: str) -> str:
    palette = SPEAKER_COLORS.get(theme, SPEAKER_COLORS["macos_light"])
    parts = speaker.split()
    try:
        idx = max(0, int(parts[-1]) - 1)
    except (ValueError, IndexError):
        idx = 0
    return palette[idx % len(palette)]


def build_stylesheet(theme: str) -> str:
    if theme == "studio_tape":
        return _build_studio_tape_qss()
    return _build_macos_qss(dark=(theme == "macos_dark"))


def _build_macos_qss(dark: bool) -> str:
    if dark:
        p = {
            "sidebar": "#252527",
            "canvas": "#1C1C1E",
            "toolbar": "#2C2C2E",
            "deck": "#1E1E20",
            "border": "#38383A",
            "ctrl_bg": "#323234",
            "ctrl_hover": "#3E3E42",
            "ctrl_border": "#48484A",
            "text": "#F5F5F7",
            "sub": "#98989D",
            "muted": "#6E6E73",
            "accent": "#0A84FF",
            "drag_bg": "#1A2738",
            "pill_bg": "#323234",
            "scroll": "#48484A",
        }
    else:
        p = {
            "sidebar": "#F5F5F7",
            "canvas": "#FFFFFF",
            "toolbar": "#FBFBFD",
            "deck": "#FFFFFF",
            "border": "#E5E5EA",
            "ctrl_bg": "#FFFFFF",
            "ctrl_hover": "#F2F2F7",
            "ctrl_border": "#D2D2D7",
            "text": "#1D1D1F",
            "sub": "#6E6E73",
            "muted": "#8E8E93",
            "accent": "#007AFF",
            "drag_bg": "#F0F7FF",
            "pill_bg": "#EFEFF4",
            "scroll": "#C7C7CC",
        }

    return f"""
QMainWindow, QWidget#centralRoot {{
    background-color: {p['canvas']};
    color: {p['text']};
    font-family: "Microsoft YaHei UI", "Segoe UI", sans-serif;
    font-size: 13px;
}}
QLabel {{
    color: {p['text']};
    background-color: transparent;
}}
QFrame#sidebar {{
    background-color: {p['sidebar']};
    border-right: 1px solid {p['border']};
}}
QFrame#transportDeck {{
    background-color: {p['deck']};
    border: 1px solid {p['border']};
    border-radius: 10px;
}}
QFrame#toolbar {{
    background-color: {p['toolbar']};
    border-bottom: 1px solid {p['border']};
}}
QFrame#footerBar {{
    background-color: {p['toolbar']};
    border-top: 1px solid {p['border']};
}}
QFrame.hDivider {{
    background-color: {p['border']};
    max-height: 1px;
    min-height: 1px;
    border: none;
}}
QFrame.vDivider {{
    background-color: {p['border']};
    max-width: 1px;
    min-width: 1px;
    border: none;
}}
QLabel#appTitle {{
    font-size: 16px;
    font-weight: 700;
    color: {p['text']};
}}
QLabel#deviceCaption {{
    font-size: 11px;
    color: {p['sub']};
}}
QLabel#timerLabel {{
    font-size: 20px;
    font-weight: 600;
    color: {p['text']};
    background-color: transparent;
    padding: 0px;
}}
QLabel.sectionHeader {{
    font-size: 11px;
    font-weight: 600;
    color: {p['muted']};
}}
QLabel.settingLabel {{
    font-size: 12.5px;
    color: {p['text']};
}}
QLabel.mutedText {{
    font-size: 11.5px;
    color: {p['sub']};
}}
QLabel#docTitle {{
    font-size: 13.5px;
    font-weight: 600;
    color: {p['text']};
}}
QLabel#modePill {{
    font-size: 11px;
    font-weight: 500;
    color: {p['sub']};
    background-color: {p['pill_bg']};
    padding: 2px 8px;
    border-radius: 5px;
}}
QComboBox, QSpinBox {{
    background-color: {p['ctrl_bg']};
    color: {p['text']};
    border: 1px solid {p['ctrl_border']};
    border-radius: 6px;
    padding: 4px 8px;
    min-height: 20px;
    font-size: 12.5px;
}}
QComboBox:hover, QSpinBox:hover {{
    border-color: {p['accent']};
}}
QComboBox:disabled, QSpinBox:disabled {{
    color: {p['muted']};
    background-color: {p['sidebar']};
}}
QComboBox::drop-down {{
    border: none;
    width: 20px;
}}
QComboBox QAbstractItemView {{
    background-color: {p['ctrl_bg']};
    color: {p['text']};
    selection-background-color: {p['accent']};
    selection-color: #FFFFFF;
    border: 1px solid {p['ctrl_border']};
    outline: 0;
}}
QPushButton {{
    background-color: {p['ctrl_bg']};
    color: {p['text']};
    border: 1px solid {p['ctrl_border']};
    border-radius: 6px;
    padding: 4px 11px;
    min-height: 20px;
    font-size: 12.5px;
    font-weight: 500;
}}
QPushButton:hover {{
    background-color: {p['ctrl_hover']};
}}
QPushButton:pressed {{
    background-color: {p['border']};
}}
QPushButton:disabled {{
    color: {p['muted']};
    border-color: {p['border']};
    background-color: transparent;
}}
QPushButton:checked {{
    background-color: {p['accent']};
    border-color: {p['accent']};
    color: #FFFFFF;
}}
QPushButton#iconBtn {{
    padding: 2px 6px;
    min-width: 26px;
    max-width: 28px;
}}
QPushButton#linkBtn {{
    background-color: transparent;
    border: none;
    color: {p['accent']};
    padding: 2px 4px;
    font-size: 11.5px;
}}
QPushButton#linkBtn:hover {{
    text-decoration: underline;
    background-color: transparent;
}}
QTextEdit#transcriptView {{
    background-color: {p['canvas']};
    color: {p['text']};
    border: none;
    padding: 22px 34px;
    font-size: 14px;
    selection-background-color: {p['accent']};
    selection-color: #FFFFFF;
}}
QTextEdit#transcriptView[dragOver="true"] {{
    background-color: {p['drag_bg']};
    border: 2px dashed {p['accent']};
    border-radius: 8px;
}}
QProgressBar {{
    background-color: {p['pill_bg']};
    border: none;
    border-radius: 2px;
    max-height: 4px;
    min-height: 4px;
}}
QProgressBar::chunk {{
    background-color: {p['accent']};
    border-radius: 2px;
}}
QScrollBar:vertical {{
    background: transparent;
    width: 8px;
    margin: 4px 2px 4px 0px;
}}
QScrollBar::handle:vertical {{
    background: {p['scroll']};
    min-height: 30px;
    border-radius: 4px;
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0px;
}}
"""


def _build_studio_tape_qss() -> str:
    """Original Dieter Rams (Braun) × Teenage Engineering × Print Editorial theme."""
    return """
QMainWindow, QWidget#centralRoot {
    background-color: #FAF8F4;
    color: #1C1B18;
    font-family: "Microsoft YaHei UI", "Segoe UI", sans-serif;
    font-size: 13px;
}
QLabel {
    color: #1C1B18;
    background-color: transparent;
}
QFrame#sidebar {
    background-color: #E9E5DC;
    border-right: 1px solid #C9C3B6;
}
QFrame#transportDeck {
    background-color: #DFDAD0;
    border: 1px solid #C2BCAE;
    border-radius: 5px;
}
QFrame#toolbar {
    background-color: #F3EFE7;
    border-bottom: 1px solid #D8D2C5;
}
QFrame#footerBar {
    background-color: #F3EFE7;
    border-top: 1px solid #D8D2C5;
}
QFrame.hDivider {
    background-color: #CEC8BA;
    max-height: 1px;
    min-height: 1px;
    border: none;
}
QFrame.vDivider {
    background-color: #CEC8BA;
    max-width: 1px;
    min-width: 1px;
    border: none;
}
QLabel#appTitle {
    font-family: "Consolas", "Segoe UI", monospace;
    font-size: 15px;
    font-weight: 700;
    letter-spacing: 1px;
    color: #1C1B18;
}
QLabel#deviceCaption {
    font-family: "Consolas", "Microsoft YaHei UI", monospace;
    font-size: 10.5px;
    color: #5E594F;
}
QLabel#timerLabel {
    font-family: "Consolas", monospace;
    font-size: 19px;
    font-weight: 700;
    color: #F4EFE6;
    background-color: #232220;
    border: 1px solid #151412;
    border-radius: 3px;
    padding: 2px 8px;
}
QLabel.sectionHeader {
    font-family: "Consolas", "Microsoft YaHei UI", monospace;
    font-size: 10.5px;
    font-weight: 700;
    letter-spacing: 1px;
    color: #6B655B;
}
QLabel.settingLabel {
    font-size: 12.5px;
    color: #24221E;
}
QLabel.mutedText {
    font-size: 11px;
    color: #6B655B;
}
QLabel#docTitle {
    font-family: "Consolas", "Microsoft YaHei UI", monospace;
    font-size: 13px;
    font-weight: 700;
    letter-spacing: 0.5px;
    color: #1C1B18;
}
QLabel#modePill {
    font-family: "Consolas", "Microsoft YaHei UI", monospace;
    font-size: 10.5px;
    font-weight: 600;
    color: #F4EFE6;
    background-color: #2C2A27;
    padding: 2px 7px;
    border-radius: 3px;
}
QComboBox, QSpinBox {
    background-color: #F6F3EC;
    color: #1C1B18;
    border: 1px solid #BFB9AA;
    border-radius: 3px;
    padding: 4px 8px;
    min-height: 20px;
    font-size: 12px;
}
QComboBox:hover, QSpinBox:hover {
    border-color: #E84A27;
}
QComboBox:disabled, QSpinBox:disabled {
    color: #938C80;
    background-color: #E2DDD3;
}
QComboBox::drop-down {
    border: none;
    width: 20px;
}
QComboBox QAbstractItemView {
    background-color: #FAF8F4;
    color: #1C1B18;
    selection-background-color: #232220;
    selection-color: #F4EFE6;
    border: 1px solid #BFB9AA;
    outline: 0;
}
QPushButton {
    background-color: #F6F3EC;
    color: #1C1B18;
    border: 1px solid #B8B1A2;
    border-bottom: 2px solid #9E9788;
    border-radius: 3px;
    padding: 4px 10px;
    min-height: 20px;
    font-size: 12px;
    font-weight: 600;
}
QPushButton:hover {
    background-color: #FFFFFF;
    border-color: #8E8778;
}
QPushButton:pressed {
    background-color: #E4DFD4;
    border-bottom: 1px solid #9E9788;
}
QPushButton:disabled {
    color: #9A9386;
    border-color: #D0C9BC;
    border-bottom: 1px solid #D0C9BC;
    background-color: #EFECE4;
}
QPushButton:checked {
    background-color: #232220;
    border-color: #141312;
    border-bottom: 2px solid #E84A27;
    color: #F4EFE6;
}
QPushButton#iconBtn {
    padding: 2px 6px;
    min-width: 26px;
    max-width: 28px;
}
QPushButton#linkBtn {
    background-color: transparent;
    border: none;
    color: #C93E1E;
    padding: 2px 4px;
    font-size: 11.5px;
    font-weight: 600;
}
QPushButton#linkBtn:hover {
    text-decoration: underline;
    background-color: transparent;
}
QTextEdit#transcriptView {
    background-color: #FAF8F4;
    color: #1C1B18;
    border: none;
    padding: 26px 40px;
    font-size: 14.5px;
    selection-background-color: #E84A27;
    selection-color: #FFFFFF;
}
QTextEdit#transcriptView[dragOver="true"] {
    background-color: #F4EAE3;
    border: 2px dashed #E84A27;
    border-radius: 4px;
}
QProgressBar {
    background-color: #D8D2C5;
    border: none;
    border-radius: 1px;
    max-height: 4px;
    min-height: 4px;
}
QProgressBar::chunk {
    background-color: #E84A27;
    border-radius: 1px;
}
QScrollBar:vertical {
    background: transparent;
    width: 8px;
    margin: 4px 2px 4px 0px;
}
QScrollBar::handle:vertical {
    background: #C4BEB0;
    min-height: 30px;
    border-radius: 2px;
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0px;
}
"""
