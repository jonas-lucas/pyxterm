"""MobaXterm-inspired saved sessions tree sidebar."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from pyxterm.core.session import SessionConfig

_ROLE_SESSION_ID = Qt.ItemDataRole.UserRole


class SessionSidebar(QWidget):
    """Collapsible sidebar displaying grouped SSH sessions with search and context actions."""

    new_session_requested = Signal()
    quick_connect_requested = Signal()
    session_connect_requested = Signal(str)
    session_edit_requested = Signal(str)
    session_duplicate_requested = Signal(str)
    session_delete_requested = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMinimumWidth(210)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.setSpacing(6)

        header = QHBoxLayout()
        self._title_label = QLabel("Sessions", self)
        self._title_label.setStyleSheet("font-weight: 600;")
        header.addWidget(self._title_label)
        header.addStretch(1)

        self.new_btn = QPushButton("+ New", self)
        self.new_btn.setToolTip("Create a new saved SSH session (Ctrl+N)")
        self.new_btn.clicked.connect(self.new_session_requested.emit)
        header.addWidget(self.new_btn)
        layout.addLayout(header)

        self.search_edit = QLineEdit(self)
        self.search_edit.setPlaceholderText("Filter sessions...")
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.textChanged.connect(self._apply_filter)
        layout.addWidget(self.search_edit)

        self.tree = QTreeWidget(self)
        self.tree.setHeaderHidden(True)
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.itemDoubleClicked.connect(self._on_item_double_clicked)
        self.tree.customContextMenuRequested.connect(self._on_context_menu)
        layout.addWidget(self.tree, 1)

        self.quick_btn = QPushButton("Quick Connect...", self)
        self.quick_btn.setToolTip("Connect to an SSH host without saving first (Ctrl+Shift+N)")
        self.quick_btn.clicked.connect(self.quick_connect_requested.emit)
        layout.addWidget(self.quick_btn)

        self._sessions: list[SessionConfig] = []
        self.apply_ui_scale(1.0)

    def apply_ui_scale(self, scale: float) -> None:
        """Adjust sidebar typography proportionally to ``scale``."""
        title_pt = max(9, round(11 * scale))
        self._title_label.setStyleSheet(f"font-weight: 600; font-size: {title_pt}pt;")

    def set_sessions(self, sessions: list[SessionConfig]) -> None:
        """Replace the displayed session list and preserve current search filter."""
        self._sessions = list(sessions)
        self._rebuild_tree()

    def _apply_filter(self, _text: str) -> None:
        self._rebuild_tree()

    def _rebuild_tree(self) -> None:
        query = self.search_edit.text().strip().lower()
        self.tree.clear()

        folder_nodes: dict[tuple[str, ...], QTreeWidgetItem] = {}

        def ensure_folder(parts: tuple[str, ...]) -> QTreeWidgetItem | None:
            if not parts:
                return None
            if parts in folder_nodes:
                return folder_nodes[parts]
            parent_item = ensure_folder(parts[:-1])
            item = QTreeWidgetItem([parts[-1]])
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
