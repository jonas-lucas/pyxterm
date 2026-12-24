"""Lightweight RFB (VNC) client transport using Python's standard library.

Supports RFB 3.3 and 3.8 handshakes, None and VNC-DES authentication,
Raw framebuffer updates, and keyboard/pointer input events.
"""

from __future__ import annotations

import socket
import struct
import threading
from dataclasses import dataclass
from typing import Callable


class VNCConnectionError(Exception):
    """Raised when a VNC network or protocol error occurs."""


class VNCAuthenticationError(VNCConnectionError):
    """Raised when VNC authentication fails or is cancelled."""


def _reverse_bits(byte_val: int) -> int:
    """Reverse the 8 bits of a single byte (required by RFB VNC-DES)."""
    result = 0
    for _ in range(8):
        result = (result << 1) | (byte_val & 1)
        byte_val >>= 1
    return result


def _vnc_des_encrypt(challenge: bytes, password: str) -> bytes:
    """Encrypt a 16-byte RFB challenge using the 8-byte VNC-DES key."""
    from cryptography.hazmat.decrepit.ciphers import algorithms as decrepit_algorithms
    from cryptography.hazmat.primitives.ciphers import Cipher, modes

    raw_key = password.encode("latin-1", errors="replace")[:8].ljust(8, b"\x00")
    key = bytes(_reverse_bits(b) for b in raw_key)
    cipher = Cipher(decrepit_algorithms.TripleDES(key * 3), modes.ECB())
    encryptor = cipher.encryptor()
    return encryptor.update(challenge) + encryptor.finalize()


@dataclass(slots=True)
class VNCCallbacks:
    """Callbacks invoked by ``VNCConnection`` during its lifecycle."""

    on_connected: Callable[[int, int, str], None] | None = None
    on_framebuffer: Callable[[int, int, int, int, bytes], None] | None = None
    on_disconnected: Callable[[str], None] | None = None
    on_error: Callable[[str], None] | None = None
    request_password: Callable[[str], str | None] | None = None


class VNCConnection:
    """Threaded RFB/VNC client connection."""

    _SEC_INVALID = 0
    _SEC_NONE = 1
    _SEC_VNC_AUTH = 2

    def __init__(
        self,
        host: str,
        port: int = 5900,
        *,
        callbacks: VNCCallbacks | None = None,
        connect_timeout: float = 10.0,
    ) -> None:
        self.host = host
        self.port = int(port)
        self.callbacks = callbacks or VNCCallbacks()
        self.connect_timeout = connect_timeout

        self._sock: socket.socket | None = None
        self._stop_event = threading.Event()
        self._write_lock = threading.Lock()
        self._reader_thread: threading.Thread | None = None

        self.width: int = 0
        self.height: int = 0
        self.bits_per_pixel: int = 32
        self.desktop_name: str = ""

    @property
    def is_connected(self) -> bool:
        """Return True if the socket is open and not stopped."""
        return self._sock is not None and not self._stop_event.is_set()

    def connect(self, password: str | None = None) -> None:
        """Connect to the VNC server, authenticate, and start the reader loop."""
        self._stop_event.clear()
        try:
            sock = socket.create_connection((self.host, self.port), timeout=self.connect_timeout)
            sock.settimeout(self.connect_timeout)
            self._sock = sock
        except OSError as exc:
            raise VNCConnectionError(f"Failed to connect to {self.host}:{self.port}: {exc}") from exc

        try:
            self._handshake_and_init(password)
            # Switch to blocking with periodic timeout for clean shutdown.
            sock.settimeout(0.5)
            self._send_set_encodings()
            self.request_framebuffer_update(incremental=False)
        except Exception:
            self.close()
            raise

        self._reader_thread = threading.Thread(
            target=self._reader_loop,
            name=f"vnc-reader-{self.host}:{self.port}",
            daemon=True,
        )
        self._reader_thread.start()

    def close(self) -> None:
        """Signal shutdown and close the underlying socket."""
        self._stop_event.set()
        sock = self._sock
        self._sock = None
        if sock is not None:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            try:
                sock.close()
            except OSError:
                pass
        if (
            self._reader_thread is not None
            and self._reader_thread.is_alive()
            and threading.current_thread() is not self._reader_thread
        ):
            self._reader_thread.join(timeout=1.5)
        self._reader_thread = None

    def request_framebuffer_update(self, *, incremental: bool = True) -> None:
        """Request a full or incremental framebuffer update from the server."""
        if not self.is_connected or self.width <= 0 or self.height <= 0:
            return
        pkt = struct.pack(
            "!BBHHHH",
            3,
            1 if incremental else 0,
            0,
            0,
            self.width,
            self.height,
        )
        self._send_all(pkt)

    def send_key_event(self, keysym: int, down: bool) -> None:
        """Send an RFB KeyEvent message."""
        if not self.is_connected:
            return
        pkt = struct.pack("!BBHI", 4, 1 if down else 0, 0, keysym & 0xFFFFFFFF)
        self._send_all(pkt)

    def send_pointer_event(self, x: int, y: int, button_mask: int) -> None:
        """Send an RFB PointerEvent message."""
        if not self.is_connected:
            return
        clamped_x = max(0, min(x, max(0, self.width - 1)))
        clamped_y = max(0, min(y, max(0, self.height - 1)))
        pkt = struct.pack("!BBHH", 5, button_mask & 0xFF, clamped_x, clamped_y)
        self._send_all(pkt)

    def _recv_exact(self, length: int) -> bytes:
        sock = self._sock
        if sock is None:
            raise VNCConnectionError("VNC socket is closed.")
        chunks: list[bytes] = []
        remaining = length
        while remaining > 0:
            if self._stop_event.is_set():
                raise VNCConnectionError("VNC connection cancelled.")
            try:
                chunk = sock.recv(remaining)
            except socket.timeout as exc:
                raise VNCConnectionError("Timed out waiting for VNC server.") from exc
            except OSError as exc:
                raise VNCConnectionError(f"VNC read error: {exc}") from exc
            if not chunk:
                raise VNCConnectionError("VNC server closed the connection.")
            chunks.append(chunk)
            remaining -= len(chunk)
        return b"".join(chunks)

    def _send_all(self, data: bytes) -> None:
        with self._write_lock:
            sock = self._sock
            if sock is None:
                return
            try:
                sock.sendall(data)
            except OSError as exc:
                raise VNCConnectionError(f"VNC write error: {exc}") from exc

    def _handshake_and_init(self, password: str | None) -> None:
        banner = self._recv_exact(12)
        if not banner.startswith(b"RFB "):
            raise VNCConnectionError("Invalid RFB protocol banner.")
        minor = banner[8:11]
        is_38 = minor >= b"008"
        self._send_all(b"RFB 003.008\n" if is_38 else b"RFB 003.003\n")

        if is_38:
            count = self._recv_exact(1)[0]
            if count == 0:
                reason_len = struct.unpack("!I", self._recv_exact(4))[0]
                reason = self._recv_exact(reason_len).decode("utf-8", errors="replace")
                raise VNCConnectionError(f"VNC handshake rejected: {reason}")
            sec_types = list(self._recv_exact(count))
            if self._SEC_NONE in sec_types:
                chosen = self._SEC_NONE
            elif self._SEC_VNC_AUTH in sec_types:
                chosen = self._SEC_VNC_AUTH
            else:
                raise VNCConnectionError(f"Unsupported VNC security types: {sec_types}")
            self._send_all(bytes([chosen]))
        else:
            chosen = struct.unpack("!I", self._recv_exact(4))[0]
            if chosen == self._SEC_INVALID:
                reason_len = struct.unpack("!I", self._recv_exact(4))[0]
                reason = self._recv_exact(reason_len).decode("utf-8", errors="replace")
                raise VNCConnectionError(f"VNC handshake rejected: {reason}")

        if chosen == self._SEC_VNC_AUTH:
            challenge = self._recv_exact(16)
            secret = password
            if secret is None and self.callbacks.request_password is not None:
                secret = self.callbacks.request_password(f"{self.host}:{self.port}")
            if secret is None:
                raise VNCAuthenticationError("VNC password is required.")
            response = _vnc_des_encrypt(challenge, secret)
            secret = ""
            self._send_all(response)
            self._check_security_result(is_38=is_38)
        elif chosen == self._SEC_NONE:
            if is_38:
                self._check_security_result(is_38=True)
        else:
            raise VNCConnectionError(f"Unsupported VNC security type: {chosen}")

        # ClientInit: shared = 1
        self._send_all(b"\x01")
        server_init = self._recv_exact(24)
        self.width, self.height = struct.unpack("!HH", server_init[:4])
        self.bits_per_pixel = server_init[4]
        name_len = struct.unpack("!I", server_init[20:24])[0]
        self.desktop_name = self._recv_exact(name_len).decode("utf-8", errors="replace")

        if self.callbacks.on_connected is not None:
            self.callbacks.on_connected(self.width, self.height, self.desktop_name)

    def _check_security_result(self, *, is_38: bool) -> None:
        result = struct.unpack("!I", self._recv_exact(4))[0]
        if result == 0:
            return
        reason = "Authentication failed."
        if is_38:
            try:
                reason_len = struct.unpack("!I", self._recv_exact(4))[0]
                reason = self._recv_exact(reason_len).decode("utf-8", errors="replace")
            except VNCConnectionError:
                pass
        raise VNCAuthenticationError(reason)

    def _send_set_encodings(self) -> None:
        # Request Raw encoding (0)
        pkt = struct.pack("!BBHi", 2, 0, 1, 0)
        self._send_all(pkt)

    def _reader_loop(self) -> None:
        reason = "Disconnected"
        try:
            while not self._stop_event.is_set():
                sock = self._sock
                if sock is None:
                    break
                try:
                    header = sock.recv(1)
                except socket.timeout:
                    continue
                if not header:
                    reason = "Server closed connection."
                    break
                msg_type = header[0]
                if msg_type == 0:
                    self._handle_framebuffer_update()
                elif msg_type == 1:
                    # SetColourMapEntries: skip
                    _ = self._recv_exact(5)
                    num_colors = struct.unpack("!H", _[3:5])[0]
                    self._recv_exact(num_colors * 6)
                elif msg_type == 2:
                    # Bell
                    pass
                elif msg_type == 3:
                    # ServerCutText
                    _ = self._recv_exact(7)
                    text_len = struct.unpack("!I", _[3:7])[0]
                    self._recv_exact(text_len)
        except VNCConnectionError as exc:
            reason = str(exc)
            if not self._stop_event.is_set() and self.callbacks.on_error is not None:
                self.callbacks.on_error(reason)
        except OSError as exc:
            reason = str(exc)
            if not self._stop_event.is_set() and self.callbacks.on_error is not None:
                self.callbacks.on_error(reason)
        finally:
            if self.callbacks.on_disconnected is not None:
                self.callbacks.on_disconnected(reason)

    def _handle_framebuffer_update(self) -> None:
        _pad, num_rects = struct.unpack("!BH", self._recv_exact(3))
        bpp_bytes = max(1, self.bits_per_pixel // 8)
        for _ in range(num_rects):
            x, y, w, h, encoding = struct.unpack("!HHHHi", self._recv_exact(12))
            if encoding == 0:  # Raw
                raw = self._recv_exact(w * h * bpp_bytes)
                if self.callbacks.on_framebuffer is not None:
                    self.callbacks.on_framebuffer(x, y, w, h, raw)
            else:
                raise VNCConnectionError(f"Unsupported RFB encoding: {encoding}")
        self.request_framebuffer_update(incremental=True)
