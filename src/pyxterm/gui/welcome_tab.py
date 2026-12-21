"""MobaXterm-inspired Welcome/Home tab displayed alongside SSH terminal tabs."""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from pyxterm.core.session import SessionConfig

from .icons import app_logo_icon, plus_terminal_icon, quick_connect_icon, session_icon, ssh_tab_icon
from .theme import DARK_THEME_PALETTE, ThemePalette

_ROLE_SESSION_ID = Qt.ItemDataRole.UserRole


class WelcomeTab(QWidget):
    """MobaXterm-style centered Home view with quick launch, filter, and recent sessions."""

    new_session_requested = Signal()
    quick_connect_requested = Signal()
    session_connect_requested = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._palette = DARK_THEME_PALETTE
        self._ui_scale = 1.0
        self._sessions: list[SessionConfig] = []

        outer = QVBoxLayout(self)
        outer.setAlignment(Qt.AlignmentFlag.AlignCenter)

        container = QWidget(self)
        container.setMaximumWidth(620)
        container.setMinimumWidth(460)
        layout = QVBoxLayout(container)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(14)

        # Hero logo + title (matches MobaXterm's centered Home banner)
        hero = QHBoxLayout()
        hero.setAlignment(Qt.AlignmentFlag.AlignCenter)
        hero.setSpacing(14)
        self._logo_label = QLabel(container)
        hero.addWidget(self._logo_label)

        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        self._title_label = QLabel("PyXTerm", container)
        title_col.addWidget(self._title_label)
        self._subtitle_label = QLabel("Lightweight SSH Terminal & Session Manager", container)
        title_col.addWidget(self._subtitle_label)
        hero.addLayout(title_col)
        layout.addLayout(hero)

        # Primary action buttons row
        actions = QHBoxLayout()
        actions.setAlignment(Qt.AlignmentFlag.AlignCenter)
        actions.setSpacing(12)

        self._new_btn = QPushButton("New SSH session", container)
        self._new_btn.setObjectName("primaryButton")
        self._new_btn.setMinimumWidth(165)
        self._new_btn.setIconSize(QSize(16, 16))
        self._new_btn.clicked.connect(self.new_session_requested.emit)
        actions.addWidget(self._new_btn)

        self._quick_btn = QPushButton("Quick connect", container)
        self._quick_btn.setMinimumWidth(165)
        self._quick_btn.setIconSize(QSize(16, 16))
        self._quick_btn.clicked.connect(self.quick_connect_requested.emit)
        actions.addWidget(self._quick_btn)
        layout.addLayout(actions)

        # Search input right above recent sessions (just like MobaXterm)
        self.search_edit = QLineEdit(container)
        self.search_edit.setPlaceholderText("Find existing session or server name...")
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.textChanged.connect(self._rebuild_recent)
        layout.addWidget(self.search_edit)

        # Recent / saved sessions card
        self._recent_card = QFrame(container)
        card_layout = QVBoxLayout(self._recent_card)
        card_layout.setContentsMargins(14, 10, 14, 12)
        card_layout.setSpacing(8)

        self._recent_header = QLabel("Recent sessions", self._recent_card)
        self._recent_header.setAlignment(Qt.AlignmentFlag.AlignCenter)
        card_layout.addWidget(self._recent_header)

        self.recent_list = QListWidget(self._recent_card)
        self.recent_list.setMaximumHeight(190)
        self.recent_list.setIconSize(QSize(16, 16))
        self.recent_list.itemDoubleClicked.connect(self._on_item_double_clicked)
        card_layout.addWidget(self.recent_list)
        layout.addWidget(self._recent_card)

        self._hints_label = QLabel(
            "Shortcuts: Ctrl+N New Session  |  Ctrl+Shift+C Copy  |  Ctrl+Shift+V Paste  |  "
            "Ctrl+=/- Terminal Zoom  |  Ctrl+Alt+=/- UI Zoom",
            container,
        )
        self._hints_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._hints_label.setWordWrap(True)
        layout.addWidget(self._hints_label)

        outer.addWidget(container)
        self.apply_theme(DARK_THEME_PALETTE, 1.0)

    def apply_ui_scale(self, scale: float) -> None:
        """Scale welcome card typography proportionally to ``scale``."""
        self.apply_theme(self._palette, scale)

    def apply_theme(self, palette: ThemePalette, ui_scale: float | None = None) -> None:
        """Update Light/Dark palette colors, icons, and scaled typography."""
        self._palette = palette
        if ui_scale is not None:
            self._ui_scale = ui_scale
        dark = palette.dark

        logo_px = max(40, round(52 * self._ui_scale))
        self._logo_label.setPixmap(app_logo_icon(logo_px, dark=dark).pixmap(logo_px, logo_px))

        title_pt = max(16, round(21 * self._ui_scale))
        sub_pt = max(8, round(9.5 * self._ui_scale))
        hdr_pt = max(9, round(10 * self._ui_scale))
        hint_pt = max(7, round(8.5 * self._ui_scale))

        self.setStyleSheet(f"WelcomeTab {{ background-color: {palette.surface_bg}; }}")
        self._title_label.setStyleSheet(
            f"font-size: {title_pt}pt; font-weight: 600; color: {palette.text_fg};"
        )
        self._subtitle_label.setStyleSheet(
            f"font-size: {sub_pt}pt; color: {palette.muted_fg};"
        )
        self._recent_card.setStyleSheet(
            f"QFrame {{ background-color: {palette.card_bg}; "
            f"border: 1px solid {palette.border}; border-radius: 4px; }}"
            f"QLabel {{ border: none; background: transparent; }}"
        )
        self._recent_header.setStyleSheet(
            f"font-size: {hdr_pt}pt; font-weight: 600; color: {palette.text_fg};"
        )
        self.recent_list.setStyleSheet(
            f"QListWidget {{ background-color: transparent; border: none; color: {palette.text_fg}; }}"
            f"QListWidget::item {{ padding: 4px 6px; border-radius: 3px; }}"
            f"QListWidget::item:hover {{ background-color: {palette.hover_bg}; }}"
            f"QListWidget::item:selected {{ background-color: {palette.selection_bg}; color: {palette.selection_fg}; }}"
        )
        self._hints_label.setStyleSheet(
            f"font-size: {hint_pt}pt; color: {palette.muted_fg};"
        )

        self._new_btn.setIcon(session_icon(16, dark=dark))
        self._quick_btn.setIcon(quick_connect_icon(16, dark=dark))
        self._rebuild_recent()

    def set_sessions(self, sessions: list[SessionConfig]) -> None:
        """Populate the quick-launch list with saved sessions."""
        self._sessions = list(sessions)
        self._rebuild_recent()

    def _rebuild_recent(self) -> None:
        query = self.search_edit.text().strip().lower()
        self.recent_list.clear()
        dark = self._palette.dark
        icon = ssh_tab_icon("idle", 16, dark=dark)

        shown = 0
        for session in self._sessions:
            if query and not (
                query in session.name.lower()
                or query in session.host.lower()
                or query in session.username.lower()
                or query in session.folder.lower()
            ):
                continue
            label = f"{session.name}  ({session.display_target})"
            if session.folder:
                label = f"[{session.folder}] {label}"
            item = QListWidgetItem(icon, label)
            item.setData(_ROLE_SESSION_ID, session.id)
            self.recent_list.addItem(item)
            shown += 1
            if shown >= 15:
                break

        if shown == 0:
            empty_msg = (
                "No matching sessions."
                if query
                else "No saved sessions yet — click 'New SSH session' above."
            )
            placeholder = QListWidgetItem(plus_terminal_icon(16, dark=dark), empty_msg)
            placeholder.setFlags(Qt.ItemFlag.NoItemFlags)
            self.recent_list.addItem(placeholder)

    def _on_item_double_clicked(self, item: QListWidgetItem) -> None:
        session_id = item.data(_ROLE_SESSION_ID)
        if session_id:
            self.session_connect_requested.emit(str(session_id))
