"""SSH known_hosts storage and host key fingerprint verification."""

from __future__ import annotations

import base64
import hashlib
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

import paramiko

from .session import get_default_data_dir


class HostKeyStatus(str, Enum):
    """Verification outcome for a remote SSH server's public key."""

    TRUSTED = "trusted"
    UNKNOWN = "unknown"
    CHANGED = "changed"


@dataclass(frozen=True, slots=True)
class HostKeyCheckResult:
    """Result returned when verifying a remote host key."""

    status: HostKeyStatus
    host: str
    port: int
    key_type: str
    fingerprint: str
    existing_fingerprint: str | None = None


def format_host_entry(host: str, port: int) -> str:
    """Return OpenSSH-compatible known_hosts hostname entry."""
    return host if port == 22 else f"[{host}]:{port}"


def format_fingerprint(key: paramiko.PKey) -> str:
    """Return an OpenSSH-style ``SHA256:<base64>`` key fingerprint."""
    digest = hashlib.sha256(key.asbytes()).digest()
    encoded = base64.b64encode(digest).decode("ascii").rstrip("=")
    return f"SHA256:{encoded}"


class KnownHostsManager:
    """Manages trusted SSH host keys in an OpenSSH-compatible known_hosts file."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = Path(path) if path is not None else get_default_data_dir() / "known_hosts"
        self._host_keys = paramiko.HostKeys()
        self.reload()

    def reload(self) -> None:
        """Reload host keys from disk if the file exists."""
        self._host_keys.clear()
        if self.path.exists():
            self._host_keys.load(str(self.path))

    def verify(self, host: str, port: int, key: paramiko.PKey) -> HostKeyCheckResult:
        """Check whether ``key`` matches a previously trusted key for ``host:port``."""
        entry = format_host_entry(host, port)
        key_type = key.get_name()
        fingerprint = format_fingerprint(key)

        host_entries = self._host_keys.lookup(entry)
        if not host_entries:
            return HostKeyCheckResult(
                status=HostKeyStatus.UNKNOWN,
                host=host,
                port=port,
                key_type=key_type,
                fingerprint=fingerprint,
            )

        existing_key = host_entries.get(key_type)
        if existing_key is None:
            # Host is known under a different key algorithm; pick first for display.
            first_existing = next(iter(host_entries.values()))
            return HostKeyCheckResult(
                status=HostKeyStatus.UNKNOWN,
                host=host,
                port=port,
                key_type=key_type,
                fingerprint=fingerprint,
                existing_fingerprint=format_fingerprint(first_existing),
            )

        if existing_key == key:
            return HostKeyCheckResult(
                status=HostKeyStatus.TRUSTED,
                host=host,
                port=port,
                key_type=key_type,
                fingerprint=fingerprint,
            )

        return HostKeyCheckResult(
            status=HostKeyStatus.CHANGED,
            host=host,
            port=port,
            key_type=key_type,
            fingerprint=fingerprint,
            existing_fingerprint=format_fingerprint(existing_key),
        )

    def trust(self, host: str, port: int, key: paramiko.PKey, *, replace: bool = False) -> None:
        """Add (or replace) a trusted host key and persist the known_hosts file."""
        entry = format_host_entry(host, port)
        key_type = key.get_name()
        if replace:
            existing = self._host_keys.lookup(entry)
            if existing and key_type in existing:
                del existing[key_type]
        self._host_keys.add(entry, key_type, key)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._host_keys.save(str(self.path))
