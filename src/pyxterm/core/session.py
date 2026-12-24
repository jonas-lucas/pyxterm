"""Session configuration models and atomic JSON persistence."""

from __future__ import annotations

import copy
import json
import os
import sys
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Any


class AuthMethod(str, Enum):
    """Supported SSH authentication methods."""

    PASSWORD = "password"
    KEY = "key"
    AGENT = "agent"


class SessionProtocol(str, Enum):
    """Supported remote session protocols."""

    SSH = "ssh"
    VNC = "vnc"


class SessionStorageError(Exception):
    """Raised when session storage cannot be read or written safely."""


def get_default_data_dir() -> Path:
    """Return the platform-appropriate configuration directory for PyXTerm."""
    if sys.platform == "win32":
        base = os.environ.get("APPDATA")
        root = Path(base) if base else Path.home() / "AppData" / "Roaming"
    elif sys.platform == "darwin":
        root = Path.home() / "Library" / "Application Support"
    else:
        xdg = os.environ.get("XDG_CONFIG_HOME")
        root = Path(xdg) if xdg else Path.home() / ".config"
    return root / "pyxterm"


@dataclass(slots=True)
class SessionConfig:
    """Configuration for a saved SSH or VNC session.

    Passwords and private key passphrases are intentionally excluded from
    persistence and requested interactively at connection time.
    """

    name: str
    host: str
    username: str = ""
    port: int = 22
    protocol: SessionProtocol = SessionProtocol.SSH
    folder: str = ""
    auth_method: AuthMethod = AuthMethod.PASSWORD
    key_path: str = ""
    keepalive_interval: int = 30
    font_size: int = 10
    scrollback_lines: int = 2000
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    last_connected_at: str | None = None

    def __post_init__(self) -> None:
        if isinstance(self.protocol, str):
            self.protocol = SessionProtocol(self.protocol)
        if isinstance(self.auth_method, str):
            self.auth_method = AuthMethod(self.auth_method)
        self.name = self.name.strip()
        self.host = self.host.strip()
        self.username = self.username.strip()
        self.folder = self.folder.strip().strip("/")
        self.key_path = self.key_path.strip()

    @property
    def display_target(self) -> str:
        """Return a compact ``user@host:port`` or ``vnc://host:port`` summary string."""
        if self.protocol == SessionProtocol.VNC:
            return f"vnc://{self.host}:{self.port}"
        return f"{self.username}@{self.host}:{self.port}"

    def validate(self) -> None:
        """Validate session fields, raising ``ValueError`` on invalid input."""
        if not self.name:
            raise ValueError("Session name cannot be empty.")
        if not self.host or any(ch.isspace() for ch in self.host):
            raise ValueError("Host must be a valid hostname or IP address without spaces.")
        if self.protocol == SessionProtocol.SSH:
            if not self.username or any(ch.isspace() for ch in self.username):
                raise ValueError("Username cannot be empty or contain spaces.")
        if not (1 <= int(self.port) <= 65535):
            raise ValueError("Port must be between 1 and 65535.")
        if self.keepalive_interval < 0:
            raise ValueError("Keepalive interval cannot be negative.")
        if not (6 <= self.font_size <= 32):
            raise ValueError("Font size must be between 6 and 32.")
        if not (100 <= self.scrollback_lines <= 50000):
            raise ValueError("Scrollback lines must be between 100 and 50000.")
        if (
            self.protocol == SessionProtocol.SSH
            and self.auth_method == AuthMethod.KEY
            and not self.key_path
        ):
            raise ValueError("Private key path is required when using key authentication.")

    def to_dict(self) -> dict[str, Any]:
        """Serialize session metadata to a JSON-compatible dictionary."""
        return {
            "id": self.id,
            "name": self.name,
            "protocol": self.protocol.value,
            "host": self.host,
            "port": self.port,
            "username": self.username,
            "folder": self.folder,
            "auth_method": self.auth_method.value,
            "key_path": self.key_path,
            "keepalive_interval": self.keepalive_interval,
            "font_size": self.font_size,
            "scrollback_lines": self.scrollback_lines,
            "last_connected_at": self.last_connected_at,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> SessionConfig:
        """Create a ``SessionConfig`` from a dictionary, ignoring unknown keys."""
        proto_raw = data.get("protocol", SessionProtocol.SSH.value)
        try:
            protocol = SessionProtocol(proto_raw)
        except ValueError as exc:
            raise ValueError(f"Unsupported protocol: {proto_raw!r}") from exc

        auth_raw = data.get("auth_method", AuthMethod.PASSWORD.value)
        try:
            auth_method = AuthMethod(auth_raw)
        except ValueError as exc:
            raise ValueError(f"Unsupported auth method: {auth_raw!r}") from exc

        default_port = 5900 if protocol == SessionProtocol.VNC else 22
        return cls(
            id=str(data.get("id") or uuid.uuid4().hex[:12]),
            name=str(data["name"]),
            protocol=protocol,
            host=str(data["host"]),
            port=int(data.get("port", default_port)),
            username=str(data.get("username", "")),
            folder=str(data.get("folder", "")),
            auth_method=auth_method,
            key_path=str(data.get("key_path", "")),
            keepalive_interval=int(data.get("keepalive_interval", 30)),
            font_size=int(data.get("font_size", 10)),
            scrollback_lines=int(data.get("scrollback_lines", 2000)),
            last_connected_at=data.get("last_connected_at"),
        )


class SessionStore:
    """Manages loading, querying, and persisting ``SessionConfig`` entries."""

    SCHEMA_VERSION = 1

    def __init__(self, path: Path | None = None) -> None:
        self.path = Path(path) if path is not None else get_default_data_dir() / "sessions.json"
        self._sessions: dict[str, SessionConfig] = {}

    def load(self) -> list[SessionConfig]:
        """Load sessions from disk, returning the loaded list."""
        if not self.path.exists():
            self._sessions.clear()
            return []

        try:
            raw_text = self.path.read_text(encoding="utf-8")
            payload = json.loads(raw_text)
        except (OSError, json.JSONDecodeError) as exc:
            raise SessionStorageError(f"Failed to read sessions file '{self.path}': {exc}") from exc

        if not isinstance(payload, dict) or not isinstance(payload.get("sessions"), list):
            raise SessionStorageError(
                f"Invalid sessions file format in '{self.path}': expected 'sessions' list."
            )

        loaded: dict[str, SessionConfig] = {}
        for item in payload["sessions"]:
            if not isinstance(item, dict):
                raise SessionStorageError("Invalid session entry: expected JSON object.")
            try:
                session = SessionConfig.from_dict(item)
                session.validate()
            except (KeyError, TypeError, ValueError) as exc:
                raise SessionStorageError(f"Invalid session entry in '{self.path}': {exc}") from exc
            loaded[session.id] = session

        self._sessions = loaded
        return self.list_sessions()

    def save(self) -> None:
        """Persist all sessions atomically to disk."""
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            payload = {
                "version": self.SCHEMA_VERSION,
                "sessions": [s.to_dict() for s in self.list_sessions()],
            }
            tmp_path = self.path.with_suffix(".json.tmp")
            tmp_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
            os.replace(tmp_path, self.path)
        except OSError as exc:
            raise SessionStorageError(f"Failed to save sessions file '{self.path}': {exc}") from exc

    def list_sessions(self) -> list[SessionConfig]:
        """Return all sessions sorted by folder then name (case-insensitive)."""
        return sorted(
            (copy.copy(s) for s in self._sessions.values()),
            key=lambda s: (s.folder.lower(), s.name.lower(), s.id),
        )

    def get(self, session_id: str) -> SessionConfig | None:
        """Return a copy of the session matching ``session_id``, or ``None``."""
        session = self._sessions.get(session_id)
        return copy.copy(session) if session is not None else None

    def add(self, session: SessionConfig, *, persist: bool = True) -> SessionConfig:
        """Validate and store a new session."""
        session.validate()
        if session.id in self._sessions:
            raise ValueError(f"Session with id '{session.id}' already exists.")
        stored = copy.copy(session)
        self._sessions[stored.id] = stored
        if persist:
            self.save()
        return copy.copy(stored)

    def update(self, session: SessionConfig, *, persist: bool = True) -> SessionConfig:
        """Validate and replace an existing session."""
        session.validate()
        if session.id not in self._sessions:
            raise KeyError(f"Session '{session.id}' does not exist.")
        stored = copy.copy(session)
        self._sessions[stored.id] = stored
        if persist:
            self.save()
        return copy.copy(stored)

    def delete(self, session_id: str, *, persist: bool = True) -> bool:
        """Remove a session by ID. Returns ``True`` if it existed."""
        removed = self._sessions.pop(session_id, None)
        if removed is None:
            return False
        if persist:
            self.save()
        return True

    def duplicate(self, session_id: str, *, persist: bool = True) -> SessionConfig:
        """Create a copy of an existing session with a new ID and name suffix."""
        original = self._sessions.get(session_id)
        if original is None:
            raise KeyError(f"Session '{session_id}' does not exist.")
        clone = copy.copy(original)
        clone.id = uuid.uuid4().hex[:12]
        clone.name = f"{original.name} (Copy)"
        clone.last_connected_at = None
        return self.add(clone, persist=persist)

    def touch_last_connected(self, session_id: str, *, persist: bool = True) -> None:
        """Update the ``last_connected_at`` timestamp of a saved session."""
        session = self._sessions.get(session_id)
        if session is None:
            return
        session.last_connected_at = datetime.now(timezone.utc).isoformat()
        if persist:
            self.save()

    def folders(self) -> list[str]:
        """Return sorted unique non-empty folder names."""
        return sorted({s.folder for s in self._sessions.values() if s.folder})

    def filter(self, query: str) -> list[SessionConfig]:
        """Filter sessions by name, host, username, or folder substring."""
        needle = query.strip().lower()
        if not needle:
            return self.list_sessions()
        return [
            s
            for s in self.list_sessions()
            if needle in s.name.lower()
            or needle in s.host.lower()
            or needle in s.username.lower()
            or needle in s.folder.lower()
        ]
