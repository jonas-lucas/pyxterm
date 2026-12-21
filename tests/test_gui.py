"""pytest-qt GUI tests for PyXTerm windows, dialogs, sidebar, and terminal widget."""

from __future__ import annotations

import paramiko
from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QGuiApplication, QWheelEvent

from pyxterm.core.known_hosts import HostKeyCheckResult, HostKeyStatus, KnownHostsManager
from pyxterm.core.session import AuthMethod, SessionConfig, SessionStore
from pyxterm.core.ssh_client import HostKeyDecision, SSHCallbacks
from pyxterm.gui.host_key_dialog import HostKeyDialog
from pyxterm.gui.icons import (
    app_logo_icon,
    exit_icon,
    home_icon,
    quick_connect_icon,
    session_icon,
    ssh_tab_icon,
)
from pyxterm.gui.main_window import MainWindow
from pyxterm.gui.password_dialog import SecretPromptDialog
from pyxterm.gui.session_dialog import SessionDialog
from pyxterm.gui.terminal_widget import TerminalWidget
from pyxterm.gui.theme import ThemeMode, resolve_palette


class FakeSSHConnection:
    """In-memory test double mimicking ``SSHConnection`` without network I/O."""

    def __init__(
        self,
        session: SessionConfig,
        callbacks: SSHCallbacks,
        known_hosts: KnownHostsManager,
    ) -> None:
        self.session = session
        self.callbacks = callbacks
        self.known_hosts = known_hosts
        self.started = False
        self.closed = False
        self.sent: list[bytes] = []
        self.resizes: list[tuple[int, int]] = []

    def start(self, cols: int = 80, rows: int = 24, secret: str | None = None) -> None:
        self.started = True
        self.resizes.append((cols, rows))
        if self.callbacks.on_connected is not None:
            self.callbacks.on_connected()
        self.callbacks.on_data(b"\x1b[32mconnected>\x1b[0m ")

    def send(self, data: bytes) -> None:
        self.sent.append(data)

    def resize(self, cols: int, rows: int) -> None:
        self.resizes.append((cols, rows))

    def close(self) -> None:
        self.closed = True

    def trigger_disconnect(self, reason: str = "Remote closed") -> None:
        if self.callbacks.on_disconnected is not None:
            self.callbacks.on_disconnected(reason)


def test_main_window_and_sidebar_filtering(
    qtbot,
    tmp_session_store: SessionStore,
    tmp_known_hosts: KnownHostsManager,
) -> None:
    tmp_session_store.add(
        SessionConfig(name="Prod API", host="10.0.0.10", username="deploy", folder="Prod/EU")
    )
    tmp_session_store.add(
        SessionConfig(name="Home NAS", host="192.168.1.20", username="admin", folder="")
    )

    window = MainWindow(
        session_store=tmp_session_store,
        known_hosts=tmp_known_hosts,
    )
    qtbot.addWidget(window)
    window.show()

    assert window.tabs.count() == 1
    assert window.tabs.tabText(0) == "Home"
    assert window.sidebar.tree.topLevelItemCount() == 2

    window.sidebar.search_edit.setText("nas")
    assert window.sidebar.tree.topLevelItemCount() == 1

    window.sidebar.search_edit.clear()
    assert window.sidebar.tree.topLevelItemCount() == 2

    window.toggle_sidebar_action.setChecked(False)
    assert window.sidebar.isVisible() is False
    window.toggle_sidebar_action.setChecked(True)
    assert window.sidebar.isVisible() is True


def test_session_dialog_populates_and_validates(qtbot) -> None:
    dialog = SessionDialog(folders=["Prod", "Staging"])
    qtbot.addWidget(dialog)

    dialog.name_edit.setText("Gateway")
    dialog.folder_combo.setCurrentText("Prod")
    dialog.host_edit.setText("gw.example.com")
    dialog.port_spin.setValue(2222)
    dialog.username_edit.setText("ops")
    dialog._on_accept()

    cfg = dialog.session_config()
    assert cfg.name == "Gateway"
    assert cfg.folder == "Prod"
    assert cfg.host == "gw.example.com"
    assert cfg.port == 2222
    assert cfg.username == "ops"
    assert cfg.auth_method == AuthMethod.PASSWORD


def test_terminal_widget_ssh_flow_input_copy_paste_and_close(
    qtbot,
    monkeypatch,
    tmp_session_store: SessionStore,
    tmp_known_hosts: KnownHostsManager,
) -> None:
    class _FakeClipboard:
        def __init__(self) -> None:
            self._text = ""

        def setText(self, value: str) -> None:
            self._text = value

        def text(self) -> str:
            return self._text

    fake_clipboard = _FakeClipboard()
    monkeypatch.setattr(QGuiApplication, "clipboard", staticmethod(lambda: fake_clipboard))

    created_conns: list[FakeSSHConnection] = []

    def factory(
        session: SessionConfig,
        callbacks: SSHCallbacks,
        known_hosts: KnownHostsManager,
    ) -> FakeSSHConnection:
        conn = FakeSSHConnection(session, callbacks, known_hosts)
        created_conns.append(conn)
        return conn

    session = tmp_session_store.add(
        SessionConfig(name="Test Box", host="127.0.0.1", username="user")
    )

    window = MainWindow(
        session_store=tmp_session_store,
        known_hosts=tmp_known_hosts,
        connection_factory=factory,
    )
    qtbot.addWidget(window)
    window.show()

    window.connect_saved_session(session.id)
    assert window.tabs.count() == 2
    term = window.tabs.currentWidget()
    assert isinstance(term, TerminalWidget)

    qtbot.waitUntil(lambda: term.is_connected, timeout=2000)
    qtbot.waitUntil(lambda: "connected>" in term.emulator.plain_text(), timeout=2000)

    conn = created_conns[0]
    assert conn.started is True

    # Send key input through TerminalCanvas.
    term.canvas.setFocus()
    qtbot.keyClick(term.canvas, Qt.Key.Key_L)
    qtbot.keyClick(term.canvas, Qt.Key.Key_S)
    qtbot.keyClick(term.canvas, Qt.Key.Key_Return)
    assert b"".join(conn.sent).lower().endswith(b"\r")
    assert len(conn.sent) >= 3

    # Clipboard paste forwards bytes to SSH connection.
    fake_clipboard.setText("echo hi\n")
    term.canvas.paste_clipboard()
    assert b"echo hi\r" in conn.sent

    # Selection & copy copies text from emulator.
    term.canvas._sel_start = (1, 0)
    term.canvas._sel_end = (1, 9)
    assert term.canvas.copy_selection() is True
    assert "connected" in fake_clipboard.text()

    # Exercise QPainter rendering across styled ANSI cells, selection, and cursor.
    term.emulator.feed(
        b"\r\n\x1b[1;31mBOLD_RED\x1b[0m \x1b[4;34mUNDER\x1b[0m \x1b[7mREV\x1b[0m"
    )
    pixmap = term.canvas.grab()
    assert not pixmap.isNull()

    # Simulated remote disconnect shows reconnect banner.
    conn.trigger_disconnect("Network reset")
    qtbot.waitUntil(lambda: term.connection_state == "disconnected", timeout=2000)
    assert term.banner.isVisible() is True

    # Closing the tab closes the SSH connection cleanly.
    window.close_current_tab()
    assert conn.closed is True
    assert window.tabs.count() == 1


def test_host_key_and_secret_dialogs(qtbot) -> None:
    check = HostKeyCheckResult(
        status=HostKeyStatus.CHANGED,
        host="prod.example.com",
        port=22,
        key_type="ssh-ed25519",
        fingerprint="SHA256:newkey",
        existing_fingerprint="SHA256:oldkey",
    )
    hk_dialog = HostKeyDialog(check)
    qtbot.addWidget(hk_dialog)
    assert "Changed" in hk_dialog.windowTitle()
    hk_dialog._on_trust()
    assert hk_dialog.decision == HostKeyDecision.TRUST_PERMANENTLY

    secret_dialog = SecretPromptDialog("SSH Password", "Enter password:")
    qtbot.addWidget(secret_dialog)
    secret_dialog.secret_edit.setText("hunter2")
    assert secret_dialog.secret() == "hunter2"


def test_terminal_and_ui_zoom_controls(
    qtbot,
    tmp_session_store: SessionStore,
    tmp_known_hosts: KnownHostsManager,
) -> None:
    created_conns: list[FakeSSHConnection] = []

    def factory(
        session: SessionConfig,
        callbacks: SSHCallbacks,
        known_hosts: KnownHostsManager,
    ) -> FakeSSHConnection:
        conn = FakeSSHConnection(session, callbacks, known_hosts)
        created_conns.append(conn)
        return conn

    session = tmp_session_store.add(
        SessionConfig(name="Zoom Box", host="127.0.0.1", username="user", font_size=10)
    )
    window = MainWindow(
        session_store=tmp_session_store,
        known_hosts=tmp_known_hosts,
        connection_factory=factory,
    )
    qtbot.addWidget(window)
    window.show()

    # UI zoom scales percentage and clamps within [80, 180].
    assert window.ui_zoom_percent == 100
    assert window.zoom_ui_in() == 110
    assert "110%" in window._status_ui_zoom.text()
    assert window.zoom_ui_out() == 100
    assert window.set_ui_zoom(50) == 80
    assert window.reset_ui_zoom() == 100

    # Terminal zoom updates font size, status bar, and supports Ctrl+Wheel.
    window.connect_saved_session(session.id)
    term = window.tabs.currentWidget()
    assert isinstance(term, TerminalWidget)
    qtbot.waitUntil(lambda: term.is_connected, timeout=2000)

    assert term.font_size == 10
    window.zoom_terminal_in()
    assert term.font_size == 11
    assert "11 pt" in window._status_grid.text()

    wheel_up = QWheelEvent(
        QPointF(20, 20),
        QPointF(20, 20),
        QPoint(0, 0),
        QPoint(0, 120),
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.ControlModifier,
        Qt.ScrollPhase.NoScrollPhase,
        False,
    )
    term.canvas.wheelEvent(wheel_up)
    assert term.font_size == 12

    window.reset_terminal_zoom()
    assert term.font_size == 10

    window.close_current_tab()


def test_auto_system_theme_switching_and_icons(
    qtbot,
    monkeypatch,
    tmp_session_store: SessionStore,
    tmp_known_hosts: KnownHostsManager,
) -> None:
    tmp_session_store.add(
        SessionConfig(name="Alpha Box", host="10.0.0.1", username="root")
    )
    tmp_session_store.add(
        SessionConfig(name="Beta Box", host="10.0.0.2", username="ubuntu")
    )

    assert resolve_palette(ThemeMode.LIGHT).dark is False
    assert resolve_palette(ThemeMode.DARK).dark is True
    assert resolve_palette(ThemeMode.SYSTEM, system_is_dark=False).dark is False
    assert resolve_palette(ThemeMode.SYSTEM, system_is_dark=True).dark is True

    fake_dark = [False]
    monkeypatch.setattr("pyxterm.gui.theme.detect_system_dark_mode", lambda: fake_dark[0])

    window = MainWindow(
        session_store=tmp_session_store,
        known_hosts=tmp_known_hosts,
    )
    qtbot.addWidget(window)
    window.show()

    # Starts in SYSTEM mode matching simulated light OS
    assert window.theme_mode == ThemeMode.SYSTEM
    assert window.is_dark_theme is False
    assert "Auto (Light)" in window._status_theme.text()

    # Simulates OS switching to dark mode dynamically
    fake_dark[0] = True
    window._on_system_color_scheme_changed(Qt.ColorScheme.Dark)
    assert window.is_dark_theme is True
    assert "Auto (Dark)" in window._status_theme.text()

    # Manual cycling: System -> Light -> Dark -> System
    assert window.cycle_theme_mode() == ThemeMode.LIGHT
    assert window.is_dark_theme is False
    assert window.cycle_theme_mode() == ThemeMode.DARK
    assert window.is_dark_theme is True
    assert window.cycle_theme_mode() == ThemeMode.SYSTEM

    # Welcome tab search filters recent sessions
    assert window.welcome_tab.recent_list.count() == 2
    window.welcome_tab.search_edit.setText("beta")
    assert window.welcome_tab.recent_list.count() == 1

    # Verify MobaXterm-style icons render non-null pixmaps
    for icon in (
        app_logo_icon(32, dark=True),
        session_icon(24, dark=False),
        quick_connect_icon(24, dark=True),
        home_icon(16, dark=False),
        ssh_tab_icon("connected", 16, dark=True),
        exit_icon(24, dark=False),
    ):
        assert not icon.pixmap(16, 16).isNull()
