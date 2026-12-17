"""Minimalist dark theme and monospace font helpers for PyXTerm."""

from __future__ import annotations

from PySide6.QtGui import QFont, QFontDatabase


def build_stylesheet(ui_scale: float = 1.0) -> str:
    """Build the PyXTerm dark stylesheet scaled by ``ui_scale``."""
    s = max(0.75, min(2.0, ui_scale))
    base_pt = max(7, round(9.5 * s))
    tab_pad_v = max(4, round(6 * s))
    tab_pad_h = max(8, round(12 * s))
    btn_pad_v = max(3, round(5 * s))
    btn_pad_h = max(8, round(12 * s))
    input_pad_v = max(3, round(4 * s))
    input_pad_h = max(6, round(8 * s))
    item_pad_v = max(2, round(4 * s))
    item_pad_h = max(4, round(6 * s))

    return f"""
QWidget {{
    font-size: {base_pt}pt;
}}

QMainWindow, QDialog {{
    background-color: #161b22;
    color: #e6edf3;
}}

QMenuBar {{
    background-color: #161b22;
    color: #c9d1d9;
    border-bottom: 1px solid #262c36;
}}

QMenuBar::item:selected, QMenu::item:selected {{
    background-color: #1f6feb;
    color: #ffffff;
}}

QMenu {{
    background-color: #1c2128;
    color: #e6edf3;
    border: 1px solid #30363d;
}}

QToolBar {{
    background-color: #1c2128;
    border-bottom: 1px solid #262c36;
    spacing: 6px;
    padding: 4px 6px;
}}

QToolButton {{
    background-color: transparent;
    color: #e6edf3;
    border: 1px solid transparent;
    border-radius: 4px;
    padding: {input_pad_v}px {input_pad_h}px;
}}

QToolButton:hover {{
    background-color: #262c36;
    border-color: #30363d;
}}

QToolButton:pressed {{
    background-color: #30363d;
}}

QPushButton {{
    background-color: #21262d;
    color: #e6edf3;
    border: 1px solid #30363d;
    border-radius: 4px;
    padding: {btn_pad_v}px {btn_pad_h}px;
}}

QPushButton:hover {{
    background-color: #30363d;
}}

QPushButton#primaryButton {{
    background-color: #1f6feb;
    border-color: #388bfd;
    color: #ffffff;
    font-weight: 600;
}}

QPushButton#primaryButton:hover {{
    background-color: #388bfd;
}}

QLineEdit, QSpinBox, QComboBox {{
    background-color: #0d1117;
    color: #e6edf3;
    border: 1px solid #30363d;
    border-radius: 4px;
    padding: {input_pad_v}px {input_pad_h}px;
}}

QLineEdit:focus, QSpinBox:focus, QComboBox:focus {{
    border-color: #388bfd;
}}

QTreeWidget {{
    background-color: #0d1117;
    color: #e6edf3;
    border: 1px solid #262c36;
    outline: none;
}}

QTreeWidget::item {{
    padding: {item_pad_v}px {item_pad_h}px;
}}

QTreeWidget::item:selected {{
    background-color: #1f6feb;
    color: #ffffff;
}}

QTabWidget::pane {{
    border: none;
    background-color: #0f1419;
}}

QTabBar::tab {{
    background-color: #1c2128;
    color: #8b949e;
    border: 1px solid #262c36;
    border-bottom: none;
    padding: {tab_pad_v}px {tab_pad_h}px;
    margin-right: 2px;
}}

QTabBar::tab:selected {{
    background-color: #0f1419;
    color: #e6edf3;
    border-top: 2px solid #388bfd;
}}

QStatusBar {{
    background-color: #161b22;
    color: #8b949e;
    border-top: 1px solid #262c36;
}}

QSplitter::handle {{
    background-color: #262c36;
    width: 2px;
}}
"""


DARK_STYLESHEET = build_stylesheet(1.0)

_PREFERRED_MONO_FONTS = (
    "Cascadia Mono",
    "Consolas",
    "JetBrains Mono",
    "DejaVu Sans Mono",
    "Liberation Mono",
)


def monospace_font(point_size: int = 10) -> QFont:
    """Return a crisp monospace font available on the host system."""
    available = set(QFontDatabase.families())
    for family in _PREFERRED_MONO_FONTS:
        if family in available:
            font = QFont(family, point_size)
            font.setStyleHint(QFont.StyleHint.Monospace)
            return font
    font = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
    font.setPointSize(point_size)
    return font
