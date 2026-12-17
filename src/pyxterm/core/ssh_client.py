"""Paramiko-based SSH transport, authentication, and shell channel lifecycle."""

from __future__ import annotations

import socket
import threading
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Callable

import paramiko

from .known_hosts import HostKeyCheckResult, HostKeyStatus, KnownHostsManager
from .ppk import is_ppk_content, load_ppk_private_key
from .session import AuthMethod, SessionConfig


class SSHConnectionError(Exception):
    """Base error raised for SSH connection or authentication failures."""


class HostKeyRejectedError(SSHConnectionError):
    """Raised when the user rejects an untrusted or changed SSH host key."""


class AuthenticationError(SSHConnectionError):
    """Raised when SSH authentication fails."""


class HostKeyDecision(str, Enum):
    """User decision when presented with an unknown or changed host key."""

    TRUST_PERMANENTLY = "trust_permanently"
    CONNECT_ONCE = "connect_once"
    REJECT = "reject"


@dataclass(frozen=True, slots=True)
class SSHCallbacks:
    """Callbacks invoked by ``SSHConnection`` during its lifecycle."""

    on_data: Callable[[bytes], None]
    on_connected: Callable[[], None] | None = None
    on_disconnected: Callable[[str | None], None] | None = None
    on_error: Callable[[str], None] | None = None
    verify_host_key: Callable[[HostKeyCheckResult], HostKeyDecision] | None = None
    request_secret: Callable[[str, str], str | None] | None = None


def load_private_key(key_path: str, passphrase: str | None = None) -> paramiko.PKey:
    """Load an OpenSSH/PEM or PuTTY (.ppk) private key file."""
    expanded = Path(key_path).expanduser()
    if not expanded.is_file():
        raise AuthenticationError(f"Private key file not found: {expanded}")

    try:
        head = expanded.read_text(encoding="utf-8", errors="replace")[:128]
    except OSError as exc:
        raise AuthenticationError(f"Cannot read private key '{expanded}': {exc}") from exc

    if expanded.suffix.lower() == ".ppk" or is_ppk_content(head):
        try:
            return load_ppk_private_key(expanded, passphrase=passphrase)
        except paramiko.PasswordRequiredException:
            raise
        except (ValueError, OSError, paramiko.SSHException) as exc:
            raise AuthenticationError(f"Failed to load PPK private key '{expanded}': {exc}") from exc

    key_classes: list[type[paramiko.PKey]] = []
    for name in ("Ed25519Key", "ECDSAKey", "RSAKey"):
        cls = getattr(paramiko, name, None)
        if cls is not None:
            key_classes.append(cls)

    last_error: Exception | None = None
    for key_cls in key_classes:
        try:
            return key_cls.from_private_key_file(str(expanded), password=passphrase)
        except paramiko.PasswordRequiredException:
            raise
        except paramiko.SSHException as exc:
            last_error = exc
        except OSError as exc:
            raise AuthenticationError(f"Cannot read private key '{expanded}': {exc}") from exc

    detail = f": {last_error}" if last_error else ""
    raise AuthenticationError(f"Unsupported or invalid private key '{expanded}'{detail}")


class SSHConnection:
    """Manages an active SSH session in a dedicated background reader thread."""

    def __init__(
        self,
        session: SessionConfig,
        callbacks: SSHCallbacks,
        known_hosts: KnownHostsManager | None = None,
        *,
        connect_timeout: float = 15.0,
        term_type: str = "xterm-256color",
    ) -> None:
        self.session = session
        self.callbacks = callbacks
        self.known_hosts = known_hosts or KnownHostsManager()
        self.connect_timeout = connect_timeout
        self.term_type = term_type

        self._transport: paramiko.Transport | None = None
        self._channel: paramiko.Channel | None = None
        self._thread: threading.Thread | None = None
        self._stop_event = threading.Event()
        self._send_lock = threading.Lock()
        self._state_lock = threading.Lock()
        self._connected = False
        self._initial_cols = 80
        self._initial_rows = 24

    @property
    def is_connected(self) -> bool:
        """Return ``True`` while the SSH channel is open."""
        with self._state_lock:
            return self._connected and self._channel is not None and not self._channel.closed

    def start(self, cols: int = 80, rows: int = 24, secret: str | None = None) -> None:
        """Begin connecting and reading SSH output in a background thread."""
        with self._state_lock:
            if self._thread is not None and self._thread.is_alive():
                return
            self._stop_event.clear()
            self._initial_cols = max(10, cols)
            self._initial_rows = max(4, rows)
            self._thread = threading.Thread(
                target=self._run,
                args=(secret,),
                name=f"ssh-{self.session.host}",
                daemon=True,
            )
            self._thread.start()

    def send(self, data: bytes) -> None:
        """Send raw terminal input bytes to the remote shell channel."""
        if not data:
            return
        with self._send_lock:
            channel = self._channel
            if channel is None or channel.closed:
                return
            try:
                channel.sendall(data)
            except (OSError, paramiko.SSHException):
                pass

    def resize(self, cols: int, rows: int) -> None:
        """Notify the remote PTY of a terminal grid resize."""
        cols = max(10, cols)
        rows = max(4, rows)
        with self._send_lock:
            self._initial_cols = cols
            self._initial_rows = rows
            channel = self._channel
            if channel is None or channel.closed:
                return
            try:
                channel.resize_pty(width=cols, height=rows)
            except (OSError, paramiko.SSHException):
                pass

    def close(self) -> None:
        """Close the SSH channel and transport cleanly."""
        self._stop_event.set()
        with self._send_lock:
            channel = self._channel
            transport = self._transport
            self._channel = None
            self._transport = None
        with self._state_lock:
            self._connected = False

        if channel is not None:
            try:
                channel.close()
            except Exception:
                pass
        if transport is not None:
            try:
                transport.close()
            except Exception:
                pass

    def wait(self, timeout: float | None = None) -> None:
        """Wait for the background reader thread to exit (primarily for tests)."""
        thread = self._thread
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=timeout)

    def _run(self, initial_secret: str | None) -> None:
        disconnect_reason: str | None = None
        try:
            self._connect_and_open_shell(initial_secret)
            if self.callbacks.on_connected is not None:
                self.callbacks.on_connected()
            disconnect_reason = self._read_loop()
        except HostKeyRejectedError as exc:
            disconnect_reason = str(exc)
            if self.callbacks.on_error is not None:
                self.callbacks.on_error(str(exc))
        except (SSHConnectionError, paramiko.SSHException, OSError) as exc:
            disconnect_reason = str(exc)
            if self.callbacks.on_error is not None:
                self.callbacks.on_error(str(exc))
        finally:
            self.close()
            if self.callbacks.on_disconnected is not None:
                self.callbacks.on_disconnected(disconnect_reason)

    def _connect_and_open_shell(self, initial_secret: str | None) -> None:
        sock = socket.create_connection(
            (self.session.host, int(self.session.port)),
            timeout=self.connect_timeout,
        )
        transport = paramiko.Transport(sock)
        transport.banner_timeout = self.connect_timeout
        transport.auth_timeout = self.connect_timeout

        with self._send_lock:
            self._transport = transport

        transport.start_client(timeout=self.connect_timeout)

        remote_key = transport.get_remote_server_key()
        if remote_key is None:
            raise SSHConnectionError("Remote server did not provide a host key.")

        self._verify_host_key(remote_key)
        self._authenticate(transport, initial_secret)

        if self.session.keepalive_interval > 0:
            transport.set_keepalive(self.session.keepalive_interval)

        channel = transport.open_session(timeout=self.connect_timeout)
        channel.get_pty(
            term=self.term_type,
            width=self._initial_cols,
            height=self._initial_rows,
        )
        channel.invoke_shell()
        channel.settimeout(0.5)

        with self._send_lock:
            self._channel = channel
        with self._state_lock:
            self._connected = True

    def _verify_host_key(self, remote_key: paramiko.PKey) -> None:
        check = self.known_hosts.verify(self.session.host, int(self.session.port), remote_key)
        if check.status == HostKeyStatus.TRUSTED:
            return

        if self.callbacks.verify_host_key is None:
            raise HostKeyRejectedError(
                f"Host key for {self.session.host}:{self.session.port} is {check.status.value}."
            )

        decision = self.callbacks.verify_host_key(check)
        if decision == HostKeyDecision.REJECT:
            raise HostKeyRejectedError(
                f"Connection aborted: host key for {self.session.host}:{self.session.port} was rejected."
            )
        if decision == HostKeyDecision.TRUST_PERMANENTLY:
            self.known_hosts.trust(
                self.session.host,
                int(self.session.port),
                remote_key,
                replace=(check.status == HostKeyStatus.CHANGED),
            )

    def _authenticate(self, transport: paramiko.Transport, initial_secret: str | None) -> None:
        username = self.session.username
        method = self.session.auth_method

        try:
            if method == AuthMethod.PASSWORD:
                password = initial_secret
                if password is None and self.callbacks.request_secret is not None:
                    password = self.callbacks.request_secret(
                        "SSH Password",
                        f"Enter password for {self.session.display_target}:",
                    )
                if password is None:
                    raise AuthenticationError("Authentication cancelled by user.")
                transport.auth_password(username, password)
                return

            if method == AuthMethod.KEY:
                passphrase = initial_secret
                try:
                    pkey = load_private_key(self.session.key_path, passphrase=passphrase)
                except paramiko.PasswordRequiredException:
                    if self.callbacks.request_secret is None:
                        raise AuthenticationError("Private key requires a passphrase.")
                    passphrase = self.callbacks.request_secret(
                        "Private Key Passphrase",
                        f"Enter passphrase for '{self.session.key_path}':",
                    )
                    if passphrase is None:
                        raise AuthenticationError("Passphrase entry cancelled by user.")
                    pkey = load_private_key(self.session.key_path, passphrase=passphrase)
                transport.auth_publickey(username, pkey)
                return

            if method == AuthMethod.AGENT:
                agent = paramiko.Agent()
                try:
                    agent_keys = agent.get_keys()
                    if not agent_keys:
                        raise AuthenticationError("No keys available in the SSH agent.")
                    for key in agent_keys:
                        try:
                            transport.auth_publickey(username, key)
                            return
                        except paramiko.AuthenticationException:
                            continue
                    raise AuthenticationError("SSH agent authentication failed for all available keys.")
                finally:
                    agent.close()

            raise AuthenticationError(f"Unsupported authentication method: {method}")
        except paramiko.AuthenticationException as exc:
            raise AuthenticationError(f"Authentication failed for {username}: {exc}") from exc

    def _read_loop(self) -> str | None:
        while not self._stop_event.is_set():
            channel = self._channel
            if channel is None or channel.closed:
                return None
            try:
                chunk = channel.recv(4096)
                if not chunk:
                    if channel.exit_status_ready():
                        code = channel.recv_exit_status()
                        return f"Remote shell exited (status {code})."
                    return "Connection closed by remote host."
                self.callbacks.on_data(chunk)
            except socket.timeout:
                continue
            except OSError as exc:
                if self._stop_event.is_set():
                    return None
                return f"Connection lost: {exc}"
        return None
