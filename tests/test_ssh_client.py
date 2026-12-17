"""Integration and unit tests for Paramiko-based SSHConnection."""

from __future__ import annotations

import threading
from pathlib import Path
from typing import TYPE_CHECKING

import paramiko
import pytest

from pyxterm.core.known_hosts import HostKeyStatus, KnownHostsManager
from pyxterm.core.session import AuthMethod, SessionConfig
from pyxterm.core.ssh_client import (
    AuthenticationError,
    HostKeyDecision,
    SSHCallbacks,
    SSHConnection,
    load_private_key,
)

if TYPE_CHECKING:
    from tests.conftest import LoopbackSSHServer


def test_load_private_key_missing_file_raises(tmp_path: Path) -> None:
    with pytest.raises(AuthenticationError, match="not found"):
        load_private_key(str(tmp_path / "does_not_exist"))


def test_ssh_password_auth_echo_resize_and_trust(
    loopback_ssh_server: LoopbackSSHServer,
    tmp_known_hosts: KnownHostsManager,
) -> None:
    received = bytearray()
    got_welcome = threading.Event()
    got_echo = threading.Event()
    disconnected = threading.Event()
    errors: list[str] = []
    prompted_statuses: list[HostKeyStatus] = []

    def on_data(chunk: bytes) -> None:
        received.extend(chunk)
        if b"Welcome to test SSH" in received:
            got_welcome.set()
        if b"ECHO:ping" in received:
            got_echo.set()

    def verify_host_key(check) -> HostKeyDecision:
        prompted_statuses.append(check.status)
        return HostKeyDecision.TRUST_PERMANENTLY

    session = SessionConfig(
        name="Loopback",
        host=loopback_ssh_server.host,
        port=loopback_ssh_server.port,
        username=loopback_ssh_server.username,
        auth_method=AuthMethod.PASSWORD,
    )
    conn = SSHConnection(
        session=session,
        known_hosts=tmp_known_hosts,
        callbacks=SSHCallbacks(
            on_data=on_data,
            on_error=errors.append,
            on_disconnected=lambda _reason: disconnected.set(),
            verify_host_key=verify_host_key,
            request_secret=lambda _t, _p: loopback_ssh_server.password,
        ),
    )

    conn.start(cols=90, rows=30)
    assert got_welcome.wait(timeout=5.0), f"Errors: {errors}"
    assert prompted_statuses == [HostKeyStatus.UNKNOWN]
    assert loopback_ssh_server.server_interface.last_pty_size == (90, 30)

    conn.resize(120, 40)
    conn.send(b"ping")
    assert got_echo.wait(timeout=3.0)
    assert loopback_ssh_server.server_interface.last_pty_size == (120, 40)

    conn.close()
    conn.wait(timeout=3.0)
    assert disconnected.is_set()
    assert not errors

    # Second connection should auto-trust without prompting.
    prompted_statuses.clear()
    got_welcome.clear()
    received.clear()
    conn2 = SSHConnection(
        session=session,
        known_hosts=tmp_known_hosts,
        callbacks=SSHCallbacks(
            on_data=on_data,
            on_error=errors.append,
            verify_host_key=verify_host_key,
            request_secret=lambda _t, _p: loopback_ssh_server.password,
        ),
    )
    conn2.start(cols=80, rows=24)
    assert got_welcome.wait(timeout=5.0), f"Errors: {errors}"
    assert prompted_statuses == []
    conn2.close()
    conn2.wait(timeout=3.0)


def test_ssh_rejects_untrusted_host_key(
    loopback_ssh_server: LoopbackSSHServer,
    tmp_known_hosts: KnownHostsManager,
) -> None:
    errors: list[str] = []
    disconnected = threading.Event()

    session = SessionConfig(
        name="RejectHost",
        host=loopback_ssh_server.host,
        port=loopback_ssh_server.port,
        username=loopback_ssh_server.username,
    )
    conn = SSHConnection(
        session=session,
        known_hosts=tmp_known_hosts,
        callbacks=SSHCallbacks(
            on_data=lambda _b: None,
            on_error=errors.append,
            on_disconnected=lambda _r: disconnected.set(),
            verify_host_key=lambda _check: HostKeyDecision.REJECT,
        ),
    )
    conn.start()
    assert disconnected.wait(timeout=5.0)
    conn.wait(timeout=2.0)
    assert any("rejected" in err.lower() for err in errors)


def test_ssh_detects_changed_host_key(
    loopback_ssh_server: LoopbackSSHServer,
    tmp_known_hosts: KnownHostsManager,
) -> None:
    stale_key = paramiko.RSAKey.generate(2048)
    tmp_known_hosts.trust(loopback_ssh_server.host, loopback_ssh_server.port, stale_key)

    observed: list[HostKeyStatus] = []
    disconnected = threading.Event()

    session = SessionConfig(
        name="ChangedHost",
        host=loopback_ssh_server.host,
        port=loopback_ssh_server.port,
        username=loopback_ssh_server.username,
    )
    conn = SSHConnection(
        session=session,
        known_hosts=tmp_known_hosts,
        callbacks=SSHCallbacks(
            on_data=lambda _b: None,
            on_disconnected=lambda _r: disconnected.set(),
            verify_host_key=lambda check: (
                observed.append(check.status) or HostKeyDecision.REJECT
            ),
        ),
    )
    conn.start()
    assert disconnected.wait(timeout=5.0)
    conn.wait(timeout=2.0)
    assert observed == [HostKeyStatus.CHANGED]


def test_ssh_wrong_password_reports_auth_error(
    loopback_ssh_server: LoopbackSSHServer,
    tmp_known_hosts: KnownHostsManager,
) -> None:
    errors: list[str] = []
    disconnected = threading.Event()

    session = SessionConfig(
        name="BadAuth",
        host=loopback_ssh_server.host,
        port=loopback_ssh_server.port,
        username=loopback_ssh_server.username,
    )
    conn = SSHConnection(
        session=session,
        known_hosts=tmp_known_hosts,
        callbacks=SSHCallbacks(
            on_data=lambda _b: None,
            on_error=errors.append,
            on_disconnected=lambda _r: disconnected.set(),
            verify_host_key=lambda _c: HostKeyDecision.CONNECT_ONCE,
            request_secret=lambda _t, _p: "wrong-password",
        ),
    )
    conn.start()
    assert disconnected.wait(timeout=5.0)
    conn.wait(timeout=2.0)
    assert any("authentication failed" in err.lower() for err in errors)


def test_ssh_public_key_auth_succeeds(
    loopback_ssh_server: LoopbackSSHServer,
    tmp_known_hosts: KnownHostsManager,
) -> None:
    got_welcome = threading.Event()
    errors: list[str] = []

    session = SessionConfig(
        name="KeyAuth",
        host=loopback_ssh_server.host,
        port=loopback_ssh_server.port,
        username=loopback_ssh_server.username,
        auth_method=AuthMethod.KEY,
        key_path=str(loopback_ssh_server.client_key_path),
    )
    conn = SSHConnection(
        session=session,
        known_hosts=tmp_known_hosts,
        callbacks=SSHCallbacks(
            on_data=lambda chunk: got_welcome.set() if b"Welcome" in chunk else None,
            on_error=errors.append,
            verify_host_key=lambda _c: HostKeyDecision.CONNECT_ONCE,
        ),
    )
    conn.start()
    assert got_welcome.wait(timeout=5.0), f"Errors: {errors}"
    conn.close()
    conn.wait(timeout=3.0)
    assert not errors
