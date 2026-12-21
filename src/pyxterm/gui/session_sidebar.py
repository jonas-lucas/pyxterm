"""MobaXterm-inspired saved sessions tree sidebar with left icon rail."""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QToolButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from pyxterm.core.session import SessionConfig

from .icons import (
    folder_icon,
    plus_terminal_icon,
    quick_connect_icon,
    sessions_star_icon,
    ssh_tab_icon,
)
from .theme import DARK_THEME_PALETTE, ThemePalette

_ROLE_SESSION_ID = Qt.ItemDataRole.UserRole


class SessionSidebar(QWidget):
    """Collapsible MobaXterm-style sidebar displaying grouped SSH sessions."""

    new_session_requested = Signal()
    quick_connect_requested = Signal()
    session_connect_requested = Signal(str)
    session_edit_requested = Signal(str)
    session_duplicate_requested = Signal(str)
    session_delete_requested = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMinimumWidth(230)
        self._palette = DARK_THEME_PALETTE
        self._ui_scale = 1.0
        self._sessions: list[SessionConfig] = []

        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # Slim MobaXterm-style vertical tool rail on the far left
        self._rail = QFrame(self)
        self._rail.setObjectName("leftRail")
        self._rail.setFixedWidth(34)
        rail_layout = QVBoxLayout(self._rail)
        rail_layout.setContentsMargins(3, 6, 3, 6)
        rail_layout.setSpacing(6)

        self._rail_sessions_btn = QToolButton(self._rail)
        self._rail_sessions_btn.setCheckable(True)
        self._rail_sessions_btn.setChecked(True)
        self._rail_sessions_btn.setToolTip("Saved Sessions")
        self._rail_sessions_btn.setIconSize(QSize(18, 18))
        rail_layout.addWidget(self._rail_sessions_btn)

        self._rail_quick_btn = QToolButton(self._rail)
        self._rail_quick_btn.setToolTip("Quick Connect (Ctrl+Shift+N)")
        self._rail_quick_btn.setIconSize(QSize(18, 18))
        self._rail_quick_btn.clicked.connect(self.quick_connect_requested.emit)
        rail_layout.addWidget(self._rail_quick_btn)

        rail_layout.addStretch(1)
        outer.addWidget(self._rail)

        # Main sessions tree panel
        panel = QWidget(self)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.setSpacing(6)

        header = QHBoxLayout()
        self._title_label = QLabel("Saved sessions", panel)
        header.addWidget(self._title_label)
        header.addStretch(1)

        self.new_btn = QPushButton("New", panel)
        self.new_btn.setToolTip("Create a new saved SSH session (Ctrl+N)")
        self.new_btn.clicked.connect(self.new_session_requested.emit)
        header.addWidget(self.new_btn)
        layout.addLayout(header)

        self.search_edit = QLineEdit(panel)
        self.search_edit.setPlaceholderText("Quick connect / Filter...")
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.textChanged.connect(self._apply_filter)
        layout.addWidget(self.search_edit)

        self.tree = QTreeWidget(panel)
        self.tree.setHeaderHidden(True)
        self.tree.setIconSize(QSize(16, 16))
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.itemDoubleClicked.connect(self._on_item_double_clicked)
        self.tree.customContextMenuRequested.connect(self._on_context_menu)
        layout.addWidget(self.tree, 1)

        footer = QHBoxLayout()
        footer.setSpacing(4)
        self.new_bottom_btn = QPushButton("New session", panel)
        self.new_bottom_btn.clicked.connect(self.new_session_requested.emit)
        footer.addWidget(self.new_bottom_btn, 1)

        self.quick_btn = QPushButton("Quick connect", panel)
        self.quick_btn.setToolTip("Connect to an SSH host without saving first (Ctrl+Shift+N)")
        self.quick_btn.clicked.connect(self.quick_connect_requested.emit)
        footer.addWidget(self.quick_btn, 1)
        layout.addLayout(footer)

        outer.addWidget(panel, 1)
        self.apply_theme(DARK_THEME_PALETTE, 1.0)

    def apply_ui_scale(self, scale: float) -> None:
        """Adjust sidebar typography proportionally to ``scale``."""
        self.apply_theme(self._palette, scale)

    def apply_theme(self, palette: ThemePalette, ui_scale: float | None = None) -> None:
        """Apply Light/Dark theme colors, icons, and scaled typography."""
        self._palette = palette
        if ui_scale is not None:
            self._ui_scale = ui_scale
        dark = palette.dark
        title_pt = max(9, round(10.5 * self._ui_scale))
        self._title_label.setStyleSheet(
            f"font-weight: 600; font-size: {title_pt}pt; color: {palette.text_fg};"
        )
        self._rail_sessions_btn.setIcon(sessions_star_icon(18, dark=dark))
        self._rail_quick_btn.setIcon(quick_connect_icon(18, dark=dark))
        self.new_btn.setIcon(plus_terminal_icon(14, dark=dark))
        self.new_bottom_btn.setIcon(plus_terminal_icon(14, dark=dark))
        self.quick_btn.setIcon(quick_connect_icon(14, dark=dark))
        self._rebuild_tree()

    def set_sessions(self, sessions: list[SessionConfig]) -> None:
        """Replace the displayed session list and preserve current search filter."""
        self._sessions = list(sessions)
        self._rebuild_tree()

    def _apply_filter(self, _text: str) -> None:
        self._rebuild_tree()

    def _rebuild_tree(self) -> None:
        query = self.search_edit.text().strip().lower()
        self.tree.clear()
        dark = self._palette.dark

        folder_nodes: dict[tuple[str, ...], QTreeWidgetItem] = {}

        def ensure_folder(parts: tuple[str, ...]) -> QTreeWidgetItem | None:
            if not parts:
                return None
            if parts in folder_nodes:
                return folder_nodes[parts]
            parent_item = ensure_folder(parts[:-1])
            item = QTreeWidgetItem([parts[-1]])
            item.setIcon(0, folder_icon(16, dark=dark))
            item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsSelectable)
            if parent_item is None:
                self.tree.addTopLevelItem(item)
            else:
                parent_item.addChild(item)
            item.setExpanded(True)
            folder_nodes[parts] = item
            return item

        for session in self._sessions:
            if query and not (
                query in session.name.lower()
                or query in session.host.lower()
                or query in session.username.lower()
                or query in session.folder.lower()
            ):
                continue

            parts = tuple(p for p in session.folder.split("/") if p)
            parent_item = ensure_folder(parts)
            item = QTreeWidgetItem([f"{session.name}  ({session.username}@{session.host})"])
            item.setIcon(0, ssh_tab_icon("idle", 16, dark=dark))
            item.setData(0, _ROLE_SESSION_ID, session.id)
            item.setToolTip(
                0,
                f"{session.display_target}\nAuth: {session.auth_method.value}",
            )
            if parent_item is None:
                self.tree.addTopLevelItem(item)
            else:
                parent_item.addChild(item)

    def selected_session_id(self) -> str | None:
        """Return the currently selected session ID in the tree, if any."""
        item = self.tree.currentItem()
        if item is None:
            return None
        session_id = item.data(0, _ROLE_SESSION_ID)
        return str(session_id) if session_id else None

    def _on_item_double_clicked(self, item: QTreeWidgetItem, _column: int) -> None:
        session_id = item.data(0, _ROLE_SESSION_ID)
        if session_id:
            self.session_connect_requested.emit(str(session_id))

    def _on_context_menu(self, pos) -> None:
        item = self.tree.itemAt(pos)
        if item is None:
            menu = QMenu(self)
            new_action = QAction("New SSH Session...", menu)
            new_action.triggered.connect(self.new_session_requested.emit)
            menu.addAction(new_action)
            menu.exec(self.tree.viewport().mapToGlobal(pos))
            return

        session_id = item.data(0, _ROLE_SESSION_ID)
        if not session_id:
            return
        sid = str(session_id)

        menu = QMenu(self)
        connect_action = QAction("Connect", menu)
        connect_action.triggered.connect(lambda: self.session_connect_requested.emit(sid))
        menu.addAction(connect_action)

        menu.addSeparator()

        edit_action = QAction("Edit...", menu)
        edit_action.triggered.connect(lambda: self.session_edit_requested.emit(sid))
        menu.addAction(edit_action)

        duplicate_action = QAction("Duplicate", menu)
        duplicate_action.triggered.connect(lambda: self.session_duplicate_requested.emit(sid))
        menu.addAction(duplicate_action)

        delete_action = QAction("Delete", menu)
        delete_action.triggered.connect(lambda: self.session_delete_requested.emit(sid))
        menu.addAction(delete_action)

        menu.exec(self.tree.viewport().mapToGlobal(pos))
