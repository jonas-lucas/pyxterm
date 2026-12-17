"""Lightweight Welcome/Home tab displayed when no SSH terminal tabs are open."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from pyxterm.core.session import SessionConfig

_ROLE_SESSION_ID = Qt.ItemDataRole.UserRole


class WelcomeTab(QWidget):
    """Quick-start view offering session creation, quick connect, and recent shortcuts."""

    new_session_requested = Signal()
    quick_connect_requested = Signal()
    session_connect_requested = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)

        outer = QVBoxLayout(self)
        outer.setAlignment(Qt.AlignmentFlag.AlignCenter)

        card = QFrame(self)
        card.setMaximumWidth(560)
        card.setStyleSheet(
            "QFrame { background-color: #161b22; border: 1px solid #262c36; border-radius: 8px; }"
            "QLabel { border: none; }"
        )
        layout = QVBoxLayout(card)
        layout.setContentsMargins(28, 24, 28, 24)
        layout.setSpacing(14)

        self._title_label = QLabel("PyXTerm", card)
        layout.addWidget(self._title_label)

        self._subtitle_label = QLabel(
            "Lightweight SSH terminal and session manager.",
            card,
        )
        layout.addWidget(self._subtitle_label)

        actions = QHBoxLayout()
        new_btn = QPushButton("New SSH Session", card)
        new_btn.setObjectName("primaryButton")
        new_btn.clicked.connect(self.new_session_requested.emit)
        actions.addWidget(new_btn)

        quick_btn = QPushButton("Quick Connect", card)
        quick_btn.clicked.connect(self.quick_connect_requested.emit)
        actions.addWidget(quick_btn)
        actions.addStretch(1)
        layout.addLayout(actions)

        recent_label = QLabel("Saved Sessions (double-click to connect)", card)
        recent_label.setStyleSheet("font-weight: 600; color: #c9d1d9; margin-top: 6px;")
        layout.addWidget(recent_label)

        self.recent_list = QListWidget(card)
        self.recent_list.setMaximumHeight(180)
        self.recent_list.setStyleSheet(
            "QListWidget { background-color: #0d1117; border: 1px solid #30363d; border-radius: 4px; }"
        )
        self.recent_list.itemDoubleClicked.connect(self._on_item_double_clicked)
        layout.addWidget(self.recent_list)

        self._hints_label = QLabel(
            "Shortcuts: Ctrl+N New Session  |  Ctrl+Shift+C Copy  |  Ctrl+Shift+V Paste  |  "
            "Ctrl+=/- Terminal Zoom  |  Ctrl+Alt+=/- UI Zoom",
            card,
        )
        self._hints_label.setWordWrap(True)
        layout.addWidget(self._hints_label)

        outer.addWidget(card)
        self.apply_ui_scale(1.0)

    def apply_ui_scale(self, scale: float) -> None:
        """Scale welcome card typography proportionally to ``scale``."""
        title_pt = max(14, round(18 * scale))
        sub_pt = max(8, round(10 * scale))
        hint_pt = max(7, round(8.5 * scale))
        self._title_label.setStyleSheet(
            f"font-size: {title_pt}pt; font-weight: 700; color: #e6edf3;"
        )
        self._subtitle_label.setStyleSheet(f"font-size: {sub_pt}pt; color: #8b949e;")
        self._hints_label.setStyleSheet(f"font-size: {hint_pt}pt; color: #8b949e;")

    def set_sessions(self, sessions: list[SessionConfig]) -> None:
        """Populate the quick-launch list with saved sessions."""
        self.recent_list.clear()
        for session in sessions[:12]:
            label = f"{session.name} — {session.display_target}"
            if session.folder:
                label = f"[{session.folder}] {label}"
            item = QListWidgetItem(label)
            item.setData(_ROLE_SESSION_ID, session.id)
            self.recent_list.addItem(item)

    def _on_item_double_clicked(self, item: QListWidgetItem) -> None:
        session_id = item.data(_ROLE_SESSION_ID)
        if session_id:
            self.session_connect_requested.emit(str(session_id))
