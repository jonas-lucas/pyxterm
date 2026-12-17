"""Main application window combining the session sidebar and tabbed SSH workspace."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QCloseEvent, QKeySequence
from PySide6.QtWidgets import (
    QApplication,
    QLabel,
    QMainWindow,
    QMessageBox,
    QSplitter,
    QTabBar,
    QTabWidget,
    QToolBar,
    QWidget,
)

from pyxterm import __app_name__, __version__
from pyxterm.core.known_hosts import KnownHostsManager
from pyxterm.core.session import SessionConfig, SessionStorageError, SessionStore

from .session_dialog import SessionDialog
from .session_sidebar import SessionSidebar
from .terminal_widget import ConnectionFactory, TerminalWidget
from .theme import build_stylesheet
from .welcome_tab import WelcomeTab


class MainWindow(QMainWindow):
    """Primary PyXTerm window with collapsible sessions sidebar and SSH terminal tabs."""

    def __init__(
        self,
        *,
        session_store: SessionStore | None = None,
        known_hosts: KnownHostsManager | None = None,
        connection_factory: ConnectionFactory | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.session_store = session_store or SessionStore()
        self.known_hosts = known_hosts or KnownHostsManager()
        self._connection_factory = connection_factory
        self._ui_zoom_percent = 100

        self.setWindowTitle(f"{__app_name__} {__version__}")
        self.resize(1120, 720)
        self.setStyleSheet(build_stylesheet(1.0))

        self._splitter = QSplitter(Qt.Orientation.Horizontal, self)
        self.sidebar = SessionSidebar(self._splitter)
        self.tabs = QTabWidget(self._splitter)
        self.tabs.setTabsClosable(True)
        self.tabs.setMovable(True)
        self.tabs.setDocumentMode(True)

        self.welcome_tab = WelcomeTab(self.tabs)
        home_idx = self.tabs.addTab(self.welcome_tab, "Home")
        # Keep the Home tab permanently open like MobaXterm.
        self.tabs.tabBar().setTabButton(home_idx, QTabBar.ButtonPosition.RightSide, None)
        self.tabs.tabBar().setTabButton(home_idx, QTabBar.ButtonPosition.LeftSide, None)

        self._splitter.addWidget(self.sidebar)
        self._splitter.addWidget(self.tabs)
        self._splitter.setStretchFactor(0, 0)
        self._splitter.setStretchFactor(1, 1)
        self._splitter.setSizes([260, 860])
        self.setCentralWidget(self._splitter)

        self._status_target = QLabel("Ready", self)
        self._status_state = QLabel("", self)
        self._status_grid = QLabel("", self)
        self._status_ui_zoom = QLabel("UI 100%", self)
        status_bar = self.statusBar()
        status_bar.addWidget(self._status_target, 1)
        status_bar.addPermanentWidget(self._status_state)
        status_bar.addPermanentWidget(self._status_grid)
        status_bar.addPermanentWidget(self._status_ui_zoom)

        self._setup_actions_and_menus()
        self._connect_signals()
        self._load_sessions()
        self._update_active_tab_status()

    def _setup_actions_and_menus(self) -> None:
        self.new_session_action = QAction("New SSH Session", self)
        self.new_session_action.setShortcut(QKeySequence("Ctrl+N"))
        self.new_session_action.triggered.connect(self.open_new_session_dialog)

        self.quick_connect_action = QAction("Quick Connect", self)
        self.quick_connect_action.setShortcut(QKeySequence("Ctrl+Shift+N"))
        self.quick_connect_action.triggered.connect(self.open_quick_connect_dialog)

        self.close_tab_action = QAction("Close Tab", self)
        self.close_tab_action.setShortcut(QKeySequence("Ctrl+W"))
        self.close_tab_action.triggered.connect(self.close_current_tab)

        self.toggle_sidebar_action = QAction("Sessions Sidebar", self)
        self.toggle_sidebar_action.setCheckable(True)
        self.toggle_sidebar_action.setChecked(True)
        self.toggle_sidebar_action.setShortcut(QKeySequence("Ctrl+B"))
        self.toggle_sidebar_action.toggled.connect(self.sidebar.setVisible)

        self.reconnect_action = QAction("Reconnect", self)
        self.reconnect_action.triggered.connect(self.reconnect_current_tab)

        self.disconnect_action = QAction("Disconnect", self)
        self.disconnect_action.triggered.connect(self.disconnect_current_tab)

        self.term_zoom_in_action = QAction("Terminal Zoom In", self)
        self.term_zoom_in_action.setShortcuts([QKeySequence("Ctrl+="), QKeySequence("Ctrl++")])
        self.term_zoom_in_action.triggered.connect(self.zoom_terminal_in)

        self.term_zoom_out_action = QAction("Terminal Zoom Out", self)
        self.term_zoom_out_action.setShortcut(QKeySequence("Ctrl+-"))
        self.term_zoom_out_action.triggered.connect(self.zoom_terminal_out)

        self.term_zoom_reset_action = QAction("Reset Terminal Zoom", self)
        self.term_zoom_reset_action.setShortcut(QKeySequence("Ctrl+0"))
        self.term_zoom_reset_action.triggered.connect(self.reset_terminal_zoom)

        self.ui_zoom_in_action = QAction("Interface Zoom In", self)
        self.ui_zoom_in_action.setShortcuts([QKeySequence("Ctrl+Alt+="), QKeySequence("Ctrl+Alt++")])
        self.ui_zoom_in_action.triggered.connect(self.zoom_ui_in)

        self.ui_zoom_out_action = QAction("Interface Zoom Out", self)
        self.ui_zoom_out_action.setShortcut(QKeySequence("Ctrl+Alt+-"))
        self.ui_zoom_out_action.triggered.connect(self.zoom_ui_out)

        self.ui_zoom_reset_action = QAction("Reset Interface Zoom", self)
        self.ui_zoom_reset_action.setShortcut(QKeySequence("Ctrl+Alt+0"))
        self.ui_zoom_reset_action.triggered.connect(self.reset_ui_zoom)

        self.exit_action = QAction("Exit", self)
        self.exit_action.setShortcut(QKeySequence("Ctrl+Q"))
        self.exit_action.triggered.connect(self.close)

        self.about_action = QAction("About PyXTerm", self)
        self.about_action.triggered.connect(self._show_about)

        menu_bar = self.menuBar()
        file_menu = menu_bar.addMenu("&File")
        file_menu.addAction(self.new_session_action)
        file_menu.addAction(self.quick_connect_action)
        file_menu.addSeparator()
        file_menu.addAction(self.close_tab_action)
        file_menu.addSeparator()
        file_menu.addAction(self.exit_action)

        session_menu = menu_bar.addMenu("&Session")
        session_menu.addAction(self.reconnect_action)
        session_menu.addAction(self.disconnect_action)

        view_menu = menu_bar.addMenu("&View")
        view_menu.addAction(self.toggle_sidebar_action)
        view_menu.addSeparator()
        term_zoom_menu = view_menu.addMenu("Terminal Zoom")
        term_zoom_menu.addAction(self.term_zoom_in_action)
        term_zoom_menu.addAction(self.term_zoom_out_action)
        term_zoom_menu.addAction(self.term_zoom_reset_action)

        ui_zoom_menu = view_menu.addMenu("Interface Zoom")
        ui_zoom_menu.addAction(self.ui_zoom_in_action)
        ui_zoom_menu.addAction(self.ui_zoom_out_action)
        ui_zoom_menu.addAction(self.ui_zoom_reset_action)

        help_menu = menu_bar.addMenu("&Help")
        help_menu.addAction(self.about_action)

        toolbar = QToolBar("Main Toolbar", self)
        toolbar.setMovable(False)
        toolbar.addAction(self.new_session_action)
        toolbar.addAction(self.quick_connect_action)
        toolbar.addSeparator()
        toolbar.addAction(self.toggle_sidebar_action)
        toolbar.addSeparator()
        toolbar.addAction(self.reconnect_action)
        toolbar.addAction(self.disconnect_action)
        self.addToolBar(toolbar)

    def _connect_signals(self) -> None:
        self.sidebar.new_session_requested.connect(self.open_new_session_dialog)
        self.sidebar.quick_connect_requested.connect(self.open_quick_connect_dialog)
        self.sidebar.session_connect_requested.connect(self.connect_saved_session)
        self.sidebar.session_edit_requested.connect(self.edit_saved_session)
        self.sidebar.session_duplicate_requested.connect(self.duplicate_saved_session)
        self.sidebar.session_delete_requested.connect(self.delete_saved_session)

        self.welcome_tab.new_session_requested.connect(self.open_new_session_dialog)
        self.welcome_tab.quick_connect_requested.connect(self.open_quick_connect_dialog)
        self.welcome_tab.session_connect_requested.connect(self.connect_saved_session)

        self.tabs.tabCloseRequested.connect(self.close_tab)
        self.tabs.currentChanged.connect(self._update_active_tab_status)

    def _load_sessions(self) -> None:
        try:
            sessions = self.session_store.load()
        except SessionStorageError as exc:
            QMessageBox.warning(self, "Session Storage Error", str(exc))
            sessions = []
        self._refresh_session_views(sessions)

    def _refresh_session_views(self, sessions: list[SessionConfig] | None = None) -> None:
        items = sessions if sessions is not None else self.session_store.list_sessions()
        self.sidebar.set_sessions(items)
        self.welcome_tab.set_sessions(items)

    def open_new_session_dialog(self) -> None:
        """Open a modal to create and save a new SSH session."""
        dialog = SessionDialog(
            folders=self.session_store.folders(),
            parent=self,
        )
        if dialog.exec() != SessionDialog.DialogCode.Accepted:
            return
        session = dialog.session_config()
        try:
            self.session_store.add(session)
        except (SessionStorageError, ValueError) as exc:
            QMessageBox.warning(self, "Save Error", str(exc))
            return
        self._refresh_session_views()

    def open_quick_connect_dialog(self) -> None:
        """Open a quick-connect modal and immediately launch an SSH tab."""
        dialog = SessionDialog(
            folders=self.session_store.folders(),
            quick_connect=True,
            parent=self,
        )
        if dialog.exec() != SessionDialog.DialogCode.Accepted:
            return
        session = dialog.session_config()
        if dialog.should_save:
            try:
                self.session_store.add(session)
                self._refresh_session_views()
            except (SessionStorageError, ValueError) as exc:
                QMessageBox.warning(self, "Save Error", str(exc))
        self.open_ssh_tab(session)

    def edit_saved_session(self, session_id: str) -> None:
        """Edit an existing saved session."""
        existing = self.session_store.get(session_id)
        if existing is None:
            return
        dialog = SessionDialog(
            session=existing,
            folders=self.session_store.folders(),
            parent=self,
        )
        if dialog.exec() != SessionDialog.DialogCode.Accepted:
            return
        updated = dialog.session_config()
        try:
            self.session_store.update(updated)
        except (SessionStorageError, ValueError, KeyError) as exc:
            QMessageBox.warning(self, "Update Error", str(exc))
            return
        self._refresh_session_views()

    def duplicate_saved_session(self, session_id: str) -> None:
        """Duplicate a saved session in the sidebar."""
        try:
            self.session_store.duplicate(session_id)
        except (SessionStorageError, KeyError) as exc:
            QMessageBox.warning(self, "Duplicate Error", str(exc))
            return
        self._refresh_session_views()

    def delete_saved_session(self, session_id: str) -> None:
        """Confirm and delete a saved session."""
        session = self.session_store.get(session_id)
        if session is None:
            return
        answer = QMessageBox.question(
            self,
            "Delete Session",
            f"Delete saved session '{session.name}' ({session.display_target})?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            self.session_store.delete(session_id)
        except SessionStorageError as exc:
            QMessageBox.warning(self, "Delete Error", str(exc))
            return
        self._refresh_session_views()

    def connect_saved_session(self, session_id: str) -> None:
        """Open a new SSH terminal tab for a saved session."""
        session = self.session_store.get(session_id)
        if session is None:
            return
        try:
            self.session_store.touch_last_connected(session_id)
        except SessionStorageError:
            pass
        self.open_ssh_tab(session)

    def open_ssh_tab(self, session: SessionConfig) -> TerminalWidget:
        """Create a ``TerminalWidget`` tab, connect SSH, and focus it."""
        term = TerminalWidget(
            session=session,
            known_hosts=self.known_hosts,
            connection_factory=self._connection_factory,
            parent=self.tabs,
        )
        idx = self.tabs.addTab(term, session.name)
        self.tabs.setTabToolTip(idx, session.display_target)
        self.tabs.setCurrentIndex(idx)

        term.status_changed.connect(lambda state, w=term: self._on_tab_status_changed(w, state))
        term.grid_changed.connect(lambda _c, _r, w=term: self._on_tab_grid_changed(w))
        term.font_size_changed.connect(lambda _sz, w=term: self._on_tab_grid_changed(w))
        term.connect_ssh()
        self._update_active_tab_status()
        return term

    def close_current_tab(self) -> None:
        """Close the active terminal tab (the Home tab remains open)."""
        idx = self.tabs.currentIndex()
        if idx > 0:
            self.close_tab(idx)

    def close_tab(self, index: int) -> None:
        """Close a terminal tab by index and clean up its SSH connection."""
        if index <= 0:
            return
        widget = self.tabs.widget(index)
        if isinstance(widget, TerminalWidget):
            widget.close_session()
            widget.deleteLater()
        self.tabs.removeTab(index)
        self._update_active_tab_status()

    def reconnect_current_tab(self) -> None:
        """Reconnect the currently selected terminal tab."""
        widget = self.tabs.currentWidget()
        if isinstance(widget, TerminalWidget):
            widget.connect_ssh()

    def disconnect_current_tab(self) -> None:
        """Disconnect the currently selected terminal tab."""
        widget = self.tabs.currentWidget()
        if isinstance(widget, TerminalWidget):
            widget.disconnect_ssh()

    @property
    def ui_zoom_percent(self) -> int:
        """Current interface zoom percentage (default 100)."""
        return self._ui_zoom_percent

    def set_ui_zoom(self, percent: int) -> int:
        """Scale the application UI controls and typography (80% to 180%)."""
        clamped = max(80, min(180, percent))
        self._ui_zoom_percent = clamped
        scale = clamped / 100.0
        self.setStyleSheet(build_stylesheet(scale))
        self.sidebar.apply_ui_scale(scale)
        self.welcome_tab.apply_ui_scale(scale)
        app = QApplication.instance()
        if isinstance(app, QApplication):
            font = app.font()
            font.setPointSizeF(max(7.0, round(9.5 * scale, 1)))
            app.setFont(font)
        self._status_ui_zoom.setText(f"UI {clamped}%")
        return clamped

    def zoom_ui_in(self) -> int:
        """Increase interface zoom by 10%."""
        return self.set_ui_zoom(self._ui_zoom_percent + 10)

    def zoom_ui_out(self) -> int:
        """Decrease interface zoom by 10%."""
        return self.set_ui_zoom(self._ui_zoom_percent - 10)

    def reset_ui_zoom(self) -> int:
        """Reset interface zoom to 100%."""
        return self.set_ui_zoom(100)

    def zoom_terminal_in(self) -> None:
        """Zoom in the active terminal tab's font size."""
        widget = self.tabs.currentWidget()
        if isinstance(widget, TerminalWidget):
            widget.zoom_in()

    def zoom_terminal_out(self) -> None:
        """Zoom out the active terminal tab's font size."""
        widget = self.tabs.currentWidget()
        if isinstance(widget, TerminalWidget):
            widget.zoom_out()

    def reset_terminal_zoom(self) -> None:
        """Reset the active terminal tab's font size to its default."""
        widget = self.tabs.currentWidget()
        if isinstance(widget, TerminalWidget):
            widget.reset_zoom()

    def _on_tab_status_changed(self, widget: TerminalWidget, state: str) -> None:
        idx = self.tabs.indexOf(widget)
        if idx >= 0:
            prefix = {"connecting": "[...] ", "connected": "", "disconnected": "[x] "}.get(state, "")
            self.tabs.setTabText(idx, f"{prefix}{widget.session.name}")
        if self.tabs.currentWidget() is widget:
            self._update_active_tab_status()

    def _on_tab_grid_changed(self, widget: TerminalWidget) -> None:
        if self.tabs.currentWidget() is widget:
            self._update_active_tab_status()

    def _update_active_tab_status(self) -> None:
        widget = self.tabs.currentWidget()
        if isinstance(widget, TerminalWidget):
            self._status_target.setText(widget.session.display_target)
            self._status_state.setText(widget.connection_state.capitalize())
            self._status_grid.setText(
                f"{widget.canvas.cols}x{widget.canvas.rows} | {widget.font_size} pt"
            )
            self.reconnect_action.setEnabled(True)
            self.disconnect_action.setEnabled(widget.is_connected)
            self.close_tab_action.setEnabled(True)
            self.term_zoom_in_action.setEnabled(True)
            self.term_zoom_out_action.setEnabled(True)
            self.term_zoom_reset_action.setEnabled(True)
        else:
            self._status_target.setText("Ready")
            self._status_state.setText("Home")
            self._status_grid.setText("")
            self.reconnect_action.setEnabled(False)
            self.disconnect_action.setEnabled(False)
            self.close_tab_action.setEnabled(False)
            self.term_zoom_in_action.setEnabled(False)
            self.term_zoom_out_action.setEnabled(False)
            self.term_zoom_reset_action.setEnabled(False)

    def _show_about(self) -> None:
        QMessageBox.about(
            self,
            f"About {__app_name__}",
            f"<b>{__app_name__} {__version__}</b><br>"
            "Lightweight SSH Terminal and Session Manager built with Python, PySide6, Paramiko, and pyte.",
        )

    def closeEvent(self, event: QCloseEvent) -> None:
        for idx in range(self.tabs.count() - 1, 0, -1):
            widget = self.tabs.widget(idx)
            if isinstance(widget, TerminalWidget):
                widget.close_session()
        super().closeEvent(event)
