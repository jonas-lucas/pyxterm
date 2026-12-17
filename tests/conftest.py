"""Shared pytest fixtures for PyXTerm unit, integration, and GUI tests."""

from __future__ import annotations

import socket
import threading
from collections.abc import Generator
from dataclasses import dataclass
from pathlib import Path

import paramiko
import pytest

from pyxterm.core.known_hosts import KnownHostsManager
from pyxterm.core.session import SessionStore


@pytest.fixture
def tmp_session_store(tmp_path: Path) -> SessionStore:
    """Return an isolated ``SessionStore`` backed by a temporary directory."""
    return SessionStore(path=tmp_path / "sessions.json")


@pytest.fixture
def tmp_known_hosts(tmp_path: Path) -> KnownHostsManager:
    """Return an isolated ``KnownHostsManager`` backed by a temporary file."""
    return KnownHostsManager(path=tmp_path / "known_hosts")


class _TestSSHServerInterface(paramiko.ServerInterface):
    def __init__(
        self,
        expected_user: str,
        expected_password: str,
        expected_pubkey: paramiko.PKey | None = None,
    ) -> None:
        self.expected_user = expected_user
        self.expected_password = expected_password
        self.expected_pubkey = expected_pubkey
        self.shell_requested = threading.Event()
        self.last_pty_size: tuple[int, int] | None = None

    def check_channel_request(self, kind: str, chanid: int) -> int:
        if kind == "session":
            return paramiko.OPEN_SUCCEEDED
        return paramiko.OPEN_FAILED_ADMINISTRATIVELY_PROHIBITED

    def check_auth_password(self, username: str, password: str) -> int:
        if username == self.expected_user and password == self.expected_password:
            return paramiko.AUTH_SUCCESSFUL
        return paramiko.AUTH_FAILED

    def check_auth_publickey(self, username: str, key: paramiko.PKey) -> int:
        if (
            self.expected_pubkey is not None
            and username == self.expected_user
            and key == self.expected_pubkey
        ):
            return paramiko.AUTH_SUCCESSFUL
        return paramiko.AUTH_FAILED

    def get_allowed_auths(self, username: str) -> str:
        return "password,publickey"

    def check_channel_pty_request(
        self,
        channel: paramiko.Channel,
        term: bytes,
        width: int,
        height: int,
        pixelwidth: int,
        pixelheight: int,
        modes: bytes,
    ) -> bool:
        self.last_pty_size = (width, height)
        return True

    def check_channel_shell_request(self, channel: paramiko.Channel) -> bool:
        self.shell_requested.set()
        return True

    def check_channel_window_change_request(
        self,
        channel: paramiko.Channel,
        width: int,
        height: int,
        pixelwidth: int,
        pixelheight: int,
    ) -> bool:
        self.last_pty_size = (width, height)
        return True


@dataclass
class LoopbackSSHServer:
    """In-process Paramiko SSH server listening on ``127.0.0.1`` for integration tests."""

    host: str
    port: int
    host_key: paramiko.PKey
    client_key: paramiko.PKey
    client_key_path: Path
    username: str
    password: str
    server_interface: _TestSSHServerInterface
    _sock: socket.socket
    _stop: threading.Event
    _thread: threading.Thread

    def close(self) -> None:
        self._stop.set()
        try:
            self._sock.close()
        except OSError:
            pass
        self._thread.join(timeout=2.0)


@pytest.fixture
def loopback_ssh_server(tmp_path: Path) -> Generator[LoopbackSSHServer, None, None]:
    """Spin up a lightweight loopback SSH echo server for real Paramiko testing."""
    host_key = paramiko.RSAKey.generate(2048)
    client_key = paramiko.RSAKey.generate(2048)
    client_key_path = tmp_path / "id_test_rsa"
    client_key.write_private_key_file(str(client_key_path))

    username = "tester"
    password = "secret-password"
    iface = _TestSSHServerInterface(username, password, expected_pubkey=client_key)

    srv_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv_sock.bind(("127.0.0.1", 0))
    srv_sock.listen(5)
    srv_sock.settimeout(0.2)
    port = srv_sock.getsockname()[1]

    stop_event = threading.Event()
    active_transports: list[paramiko.Transport] = []

    def serve() -> None:
        while not stop_event.is_set():
            try:
                client_sock, _ = srv_sock.accept()
            except socket.timeout:
                continue
            except OSError:
                break

            transport = paramiko.Transport(client_sock)
            transport.add_server_key(host_key)
            active_transports.append(transport)
            try:
                transport.start_server(server=iface)
            except (paramiko.SSHException, OSError, EOFError):
                transport.close()
                continue

            chan = transport.accept(5.0)
            if chan is None:
                transport.close()
                continue

            threading.Thread(
                target=_handle_echo_channel,
                args=(chan, transport, stop_event),
                daemon=True,
            ).start()

    def _handle_echo_channel(
        chan: paramiko.Channel,
        transport: paramiko.Transport,
        stop: threading.Event,
    ) -> None:
        try:
            iface.shell_requested.wait(timeout=3.0)
            chan.sendall(b"Welcome to test SSH\r\n$ ")
            chan.settimeout(0.2)
            while not stop.is_set() and not chan.closed:
                try:
                    data = chan.recv(1024)
                except socket.timeout:
                    continue
                except OSError:
                    break
                if not data:
                    break
                if b"\x04" in data:
                    chan.sendall(b"\r\nlogout\r\n")
                    break
                chan.sendall(b"ECHO:" + data)
        finally:
            try:
                chan.send_exit_status(0)
            except Exception:
                pass
            try:
                chan.close()
            except Exception:
                pass
            try:
                transport.close()
            except Exception:
                pass

    thread = threading.Thread(target=serve, daemon=True)
    thread.start()

    server = LoopbackSSHServer(
        host="127.0.0.1",
        port=port,
        host_key=host_key,
        client_key=client_key,
        client_key_path=client_key_path,
        username=username,
        password=password,
        server_interface=iface,
        _sock=srv_sock,
        _stop=stop_event,
        _thread=thread,
    )
    try:
        yield server
    finally:
        server.close()
        for tr in active_transports:
            try:
                tr.close()
            except Exception:
                pass
