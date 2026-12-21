"""System-aware Light/Dark theme engine and monospace font helpers for PyXTerm."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont, QFontDatabase, QGuiApplication


class ThemeMode(str, Enum):
    """Application theme preference."""

    SYSTEM = "system"
    LIGHT = "light"
    DARK = "dark"


@dataclass(frozen=True, slots=True)
class ThemePalette:
    """Color tokens for Light and Dark UI themes."""

    dark: bool
    window_bg: str
    surface_bg: str
    sidebar_bg: str
    card_bg: str
    toolbar_bg: str
    tab_inactive_bg: str
    tab_active_bg: str
    input_bg: str
    text_fg: str
    muted_fg: str
    border: str
    accent: str
    accent_hover: str
    hover_bg: str
    hover_border: str
    selection_bg: str
    selection_fg: str


DARK_THEME_PALETTE = ThemePalette(
    dark=True,
    window_bg="#1e1e1e",
    surface_bg="#252526",
    sidebar_bg="#191b1f",
    card_bg="#25262b",
    toolbar_bg="#252526",
    tab_inactive_bg="#2d2d30",
    tab_active_bg="#1e1e1e",
    input_bg="#16181c",
    text_fg="#e6edf3",
    muted_fg="#9da5b4",
    border="#343842",
    accent="#388bfd",
    accent_hover="#58a6ff",
    hover_bg="#333740",
    hover_border="#484f5c",
    selection_bg="#1f6feb",
    selection_fg="#ffffff",
)

LIGHT_THEME_PALETTE = ThemePalette(
    dark=False,
    window_bg="#f5f6f8",
    surface_bg="#ffffff",
    sidebar_bg="#ffffff",
    card_bg="#f1f3f5",
    toolbar_bg="#f8f9fa",
    tab_inactive_bg="#e7eaee",
    tab_active_bg="#ffffff",
    input_bg="#ffffff",
    text_fg="#1f2328",
    muted_fg="#59636e",
    border="#d0d7de",
    accent="#0969da",
    accent_hover="#0550ae",
    hover_bg="#e5f1fb",
    hover_border="#99c8f2",
    selection_bg="#0078d7",
    selection_fg="#ffffff",
)


def detect_system_dark_mode() -> bool:
    """Detect whether the host OS is currently using a dark color scheme."""
    app = QGuiApplication.instance()
    if app is not None:
        scheme = app.styleHints().colorScheme()
        if scheme == Qt.ColorScheme.Dark:
            return True
        if scheme == Qt.ColorScheme.Light:
            return False
        palette = app.palette()
        return palette.window().color().lightness() < 128
    return True


def resolve_palette(mode: ThemeMode, system_is_dark: bool | None = None) -> ThemePalette:
    """Return the active ``ThemePalette`` for a given ``ThemeMode``."""
    if mode == ThemeMode.DARK:
        return DARK_THEME_PALETTE
    if mode == ThemeMode.LIGHT:
        return LIGHT_THEME_PALETTE
    is_dark = detect_system_dark_mode() if system_is_dark is None else system_is_dark
    return DARK_THEME_PALETTE if is_dark else LIGHT_THEME_PALETTE


def build_stylesheet(
    ui_scale: float = 1.0,
    *,
    dark: bool | None = None,
    palette: ThemePalette | None = None,
) -> str:
    """Build the PyXTerm Qt stylesheet scaled by ``ui_scale`` for Light or Dark mode."""
    if palette is None:
        if dark is None:
            dark = detect_system_dark_mode()
        palette = DARK_THEME_PALETTE if dark else LIGHT_THEME_PALETTE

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
    color: {palette.text_fg};
}}

QMainWindow, QDialog {{
    background-color: {palette.window_bg};
    color: {palette.text_fg};
}}

QMenuBar {{
    background-color: {palette.surface_bg};
    color: {palette.text_fg};
    border-bottom: 1px solid {palette.border};
}}

QMenuBar::item {{
    padding: 4px 8px;
}}

QMenuBar::item:selected, QMenu::item:selected {{
    background-color: {palette.selection_bg};
    color: {palette.selection_fg};
}}

QMenu {{
    background-color: {palette.surface_bg};
    color: {palette.text_fg};
    border: 1px solid {palette.border};
}}

QToolBar {{
    background-color: {palette.toolbar_bg};
    border-bottom: 1px solid {palette.border};
    spacing: 4px;
    padding: 3px 6px;
}}

QToolButton {{
    background-color: transparent;
    color: {palette.text_fg};
    border: 1px solid transparent;
    border-radius: 3px;
    padding: {input_pad_v}px {input_pad_h}px;
}}

QToolButton:hover {{
    background-color: {palette.hover_bg};
    border-color: {palette.hover_border};
}}

QToolButton:checked {{
    background-color: {palette.hover_bg};
    border-color: {palette.accent};
}}

QToolButton:pressed {{
    background-color: {palette.border};
}}

QPushButton {{
    background-color: {palette.card_bg};
    color: {palette.text_fg};
    border: 1px solid {palette.border};
    border-radius: 3px;
    padding: {btn_pad_v}px {btn_pad_h}px;
}}

QPushButton:hover {{
    background-color: {palette.hover_bg};
    border-color: {palette.hover_border};
}}

QPushButton#primaryButton {{
    background-color: {palette.hover_bg if not palette.dark else palette.selection_bg};
    border-color: {palette.accent};
    color: {palette.text_fg if not palette.dark else '#ffffff'};
    font-weight: 600;
}}

QPushButton#primaryButton:hover {{
    background-color: {palette.accent};
    color: #ffffff;
}}

QLineEdit, QSpinBox, QComboBox {{
    background-color: {palette.input_bg};
    color: {palette.text_fg};
    border: 1px solid {palette.border};
    border-radius: 3px;
    padding: {input_pad_v}px {input_pad_h}px;
}}

QLineEdit:focus, QSpinBox:focus, QComboBox:focus {{
    border-color: {palette.accent};
}}

QTreeWidget {{
    background-color: {palette.sidebar_bg};
    color: {palette.text_fg};
    border: 1px solid {palette.border};
    outline: none;
}}

QTreeWidget::item {{
    padding: {item_pad_v}px {item_pad_h}px;
}}

QTreeWidget::item:hover {{
    background-color: {palette.hover_bg};
}}

QTreeWidget::item:selected {{
    background-color: {palette.selection_bg};
    color: {palette.selection_fg};
}}

QTabWidget::pane {{
    border-top: 1px solid {palette.border};
    background-color: {palette.surface_bg};
}}

QTabBar::tab {{
    background-color: {palette.tab_inactive_bg};
    color: {palette.muted_fg};
    border: 1px solid {palette.border};
    border-bottom: none;
    padding: {tab_pad_v}px {tab_pad_h}px;
    margin-right: 2px;
    border-top-left-radius: 3px;
    border-top-right-radius: 3px;
}}

QTabBar::tab:selected {{
    background-color: {palette.tab_active_bg};
    color: {palette.text_fg};
    border-top: 2px solid {palette.accent};
}}

QStatusBar {{
    background-color: {palette.surface_bg};
    color: {palette.muted_fg};
    border-top: 1px solid {palette.border};
}}

QSplitter::handle {{
    background-color: {palette.border};
    width: 2px;
}}

QFrame#leftRail {{
    background-color: {palette.toolbar_bg};
    border-right: 1px solid {palette.border};
}}
"""


DARK_STYLESHEET = build_stylesheet(1.0, dark=True)
LIGHT_STYLESHEET = build_stylesheet(1.0, dark=False)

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
