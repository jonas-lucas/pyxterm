"""Tests for VNC session configuration, RFB client lifecycle/auth, and GUI wiring."""

from __future__ import annotations

import socket
import struct
import threading

import pytest

from pyxterm.core.session import SessionConfig, SessionProtocol
from pyxterm.core.vnc_client import (
    VNCAuthenticationError,
    VNCCallbacks,
    VNCConnection,
    VNCConnectionError,
    _vnc_des_encrypt,
)
from pyxterm.gui.session_dialog import SessionDialog
from pyxterm.gui.vnc_widget import VNCWidget, qt_key_to_keysym


def test_vnc_session_serialization_and_validation() -> None:
    vnc_sess = SessionConfig(
        name="Lab Desktop",
        protocol=SessionProtocol.VNC,
        host="10.0.0.20",
        port=5901,
    )
    vnc_sess.validate()
    assert vnc_sess.display_target == "vnc://10.0.0.20:5901"

    payload = vnc_sess.to_dict()
    assert payload["protocol"] == "vnc"
    restored = SessionConfig.from_dict(payload)
    assert restored == vnc_sess

    # Backward compatibility: legacy SSH dict without "protocol" defaults to SSH.
    legacy = {"name": "Legacy", "host": "10.0.0.1", "username": "root"}
    legacy_restored = SessionConfig.from_dict(legacy)
    assert legacy_restored.protocol == SessionProtocol.SSH
    assert legacy_restored.port == 22


def _start_mock_rfb_server(
    *,
    sec_type: int = 1,
    expected_password: str = "secret",
    fail_auth: bool = False,
) -> tuple[int, threading.Event, list[bytes]]:
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)
    port = srv.getsockname()[1]
    done = threading.Event()
    received_events: list[bytes] = []

    def _serve() -> None:
        try:
            conn, _ = srv.accept()
            with conn:
                conn.sendall(b"RFB 003.008\n")
                _client_ver = conn.recv(12)
                conn.sendall(bytes([1, sec_type]))
                _chosen = conn.recv(1)
                if sec_type == 2:
                    challenge = b"\x01" * 16
                    conn.sendall(challenge)
                    resp = conn.recv(16)
                    expected = _vnc_des_encrypt(challenge, expected_password)
                    if fail_auth or resp != expected:
                        reason = b"Bad password"
                        conn.sendall(struct.pack("!II", 1, len(reason)) + reason)
                        return
                conn.sendall(struct.pack("!I", 0))
                _client_init = conn.recv(1)
                # ServerInit: 2x2, 32bpp, name="TestVNC"
                name = b"TestVNC"
                pixel_fmt = struct.pack("!BBBBHHHBBBxxx", 32, 24, 0, 1, 255, 255, 255, 16, 8, 0)
                conn.sendall(struct.pack("!HH", 2, 2) + pixel_fmt + struct.pack("!I", len(name)) + name)

                # Read SetEncodings (8 bytes) + FramebufferUpdateRequest (10 bytes)
                conn.recv(8)
                conn.recv(10)

                # Send 1 Raw rect (2x2x4 = 16 bytes)
                fb_header = struct.pack("!BBH", 0, 0, 1)
                rect_hdr = struct.pack("!HHHHi", 0, 0, 2, 2, 0)
                conn.sendall(fb_header + rect_hdr + (b"\xff\x00\x00\xff" * 4))

                conn.settimeout(0.5)
                while not done.is_set():
                    try:
                        data = conn.recv(64)
                        if not data:
                            break
                        received_events.append(data)
                    except OSError:
                        break
        finally:
            srv.close()

    threading.Thread(target=_serve, daemon=True).start()
    return port, done, received_events


def test_vnc_connection_none_auth_framebuffer_and_events() -> None:
    port, done, _events = _start_mock_rfb_server(sec_type=1)
    connected_info: list[tuple[int, int, str]] = []
    fb_chunks: list[bytes] = []
    fb_ready = threading.Event()

    callbacks = VNCCallbacks(
        on_connected=lambda w, h, name: connected_info.append((w, h, name)),
        on_framebuffer=lambda x, y, w, h, data: (fb_chunks.append(data), fb_ready.set()),
    )
    client = VNCConnection("127.0.0.1", port, callbacks=callbacks)
    try:
        client.connect()
        assert connected_info == [(2, 2, "TestVNC")]
        assert fb_ready.wait(timeout=2.0)
        assert len(fb_chunks[0]) == 16
        client.send_key_event(0x0041, True)
        client.send_pointer_event(1, 1, 1)
    finally:
        done.set()
        client.close()


def test_vnc_connection_des_auth_success_and_failure() -> None:
    port_ok, done_ok, _ = _start_mock_rfb_server(sec_type=2, expected_password="secret")
    client_ok = VNCConnection(
        "127.0.0.1",
        port_ok,
        callbacks=VNCCallbacks(request_password=lambda _t: "secret"),
    )
    try:
        client_ok.connect()
        assert client_ok.is_connected
    finally:
        done_ok.set()
        client_ok.close()

    port_bad, done_bad, _ = _start_mock_rfb_server(sec_type=2, expected_password="secret", fail_auth=True)
    client_bad = VNCConnection(
        "127.0.0.1",
        port_bad,
        callbacks=VNCCallbacks(request_password=lambda _t: "wrong"),
    )
    try:
        with pytest.raises(VNCAuthenticationError, match="Bad password"):
            client_bad.connect()
    finally:
        done_bad.set()
        client_bad.close()


def test_vnc_connection_refused_raises() -> None:
    client = VNCConnection("127.0.0.1", 1, connect_timeout=0.5)
    with pytest.raises(VNCConnectionError):
        client.connect()


def test_session_dialog_and_vnc_widget_wiring(qtbot) -> None:
    dlg = SessionDialog()
    qtbot.addWidget(dlg)

    vnc_idx = dlg.protocol_combo.findData(SessionProtocol.VNC)
    assert vnc_idx >= 0
    dlg.protocol_combo.setCurrentIndex(vnc_idx)

    assert dlg.port_spin.value() == 5900
    assert not dlg.username_edit.isEnabled()
    assert not dlg.auth_combo.isEnabled()

    dlg.name_edit.setText("VNC Box")
    dlg.host_edit.setText("10.0.0.9")
    dlg._on_accept()
    cfg = dlg.session_config()
    assert cfg.protocol == SessionProtocol.VNC
    assert cfg.port == 5900

    class _FakeVNCConn:
        def __init__(self, cb: VNCCallbacks) -> None:
            self.cb = cb
            self.closed = False

        def connect(self) -> None:
            if self.cb.on_connected:
                self.cb.on_connected(4, 4, "FakeDesktop")

        def close(self) -> None:
            self.closed = True

    widget = VNCWidget(cfg, connection_factory=lambda _s, cb: _FakeVNCConn(cb))  # type: ignore[arg-type,return-value]
    qtbot.addWidget(widget)
    widget.start()
    qtbot.waitUntil(lambda: widget.state.startswith("Connected"))
    widget.close_session()
    assert widget.state == "Disconnected"


def test_vnc_keysym_translation_special_and_printable_keys() -> None:
    from PySide6.QtCore import Qt

    assert qt_key_to_keysym(Qt.Key.Key_Backspace, "\x08") == 0xFF08
    assert qt_key_to_keysym(Qt.Key.Key_Return, "\r") == 0xFF0D
    assert qt_key_to_keysym(Qt.Key.Key_Enter, "\r") == 0xFF8D
    assert qt_key_to_keysym(Qt.Key.Key_Tab, "\t") == 0xFF09
    assert qt_key_to_keysym(Qt.Key.Key_Escape, "\x1b") == 0xFF1B
    assert qt_key_to_keysym(Qt.Key.Key_Delete, "\x7f") == 0xFFFF
    assert qt_key_to_keysym(Qt.Key.Key_Up, "") == 0xFF52
    assert qt_key_to_keysym(Qt.Key.Key_A, "a") == ord("a")
    assert qt_key_to_keysym(Qt.Key.Key_unknown, "\x03") is None


def test_vnc_pointer_mapping_letterboxed_and_clamped(qtbot) -> None:
    from PySide6.QtCore import QEvent, QPointF, Qt
    from PySide6.QtGui import QImage, QMouseEvent

    cfg = SessionConfig(name="VNC", protocol=SessionProtocol.VNC, host="127.0.0.1")
    widget = VNCWidget(cfg)
    qtbot.addWidget(widget)
    widget.resize(200, 200)
    widget._image = QImage(100, 50, QImage.Format.Format_RGB32)

    # 100x50 inside 200x200 scales to 200x100 centered at y=50..150
    def _make_move(x: float, y: float) -> QMouseEvent:
        return QMouseEvent(
            QEvent.Type.MouseMove,
            QPointF(x, y),
            Qt.MouseButton.NoButton,
            Qt.MouseButton.NoButton,
            Qt.KeyboardModifier.NoModifier,
        )

    assert widget._map_pointer(_make_move(0.0, 50.0)) == (0, 0)
    assert widget._map_pointer(_make_move(100.0, 100.0)) == (50, 25)
    assert widget._map_pointer(_make_move(0.0, 10.0)) == (0, 0)
    assert widget._map_pointer(_make_move(250.0, 250.0)) == (99, 49)
