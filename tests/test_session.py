"""Tests for SSH session configuration models and SessionStore persistence."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from pyxterm.core.session import AuthMethod, SessionConfig, SessionStorageError, SessionStore


def test_session_config_validation_rules() -> None:
    valid = SessionConfig(name="Prod Web", host="10.0.0.5", username="ubuntu")
    valid.validate()

    with pytest.raises(ValueError, match="Session name"):
        SessionConfig(name="   ", host="10.0.0.5", username="ubuntu").validate()

    with pytest.raises(ValueError, match="Host"):
        SessionConfig(name="Bad", host="bad host", username="ubuntu").validate()

    with pytest.raises(ValueError, match="Username"):
        SessionConfig(name="Bad", host="10.0.0.5", username="").validate()

    with pytest.raises(ValueError, match="Port"):
        SessionConfig(name="Bad", host="10.0.0.5", username="ubuntu", port=70000).validate()

    with pytest.raises(ValueError, match="Keepalive"):
        SessionConfig(
            name="Bad", host="10.0.0.5", username="ubuntu", keepalive_interval=-1
        ).validate()

    with pytest.raises(ValueError, match="Private key path"):
        SessionConfig(
            name="Key",
            host="10.0.0.5",
            username="ubuntu",
            auth_method=AuthMethod.KEY,
            key_path="",
        ).validate()


def test_session_serialization_excludes_secrets_and_ignores_unknown_keys() -> None:
    session = SessionConfig(
        id="abc123",
        name="DB Primary",
        host="db.internal",
        port=2222,
        username="postgres",
        folder="Production/Databases",
        auth_method=AuthMethod.KEY,
        key_path="~/.ssh/id_ed25519",
    )
    payload = session.to_dict()
    assert "password" not in payload
    assert "passphrase" not in payload

    payload["future_field"] = "ignored"
    restored = SessionConfig.from_dict(payload)
    assert restored == session


def test_session_store_crud_and_persistence(tmp_path: Path) -> None:
    store_path = tmp_path / "sessions.json"
    store = SessionStore(path=store_path)
    assert store.load() == []

    s1 = store.add(
        SessionConfig(name="Web 01", host="10.0.1.10", username="deploy", folder="Prod/Web")
    )
    s2 = store.add(
        SessionConfig(name="Lab Box", host="192.168.1.50", username="root", folder="")
    )

    assert store.folders() == ["Prod/Web"]
    assert [s.id for s in store.filter("10.0.1")] == [s1.id]
    assert [s.id for s in store.filter("lab")] == [s2.id]

    s1.port = 2200
    store.update(s1)
    store.touch_last_connected(s1.id)

    dup = store.duplicate(s2.id)
    assert dup.id != s2.id
    assert dup.name == "Lab Box (Copy)"

    reloaded = SessionStore(path=store_path)
    loaded = reloaded.load()
    assert len(loaded) == 3
    fetched = reloaded.get(s1.id)
    assert fetched is not None
    assert fetched.port == 2200
    assert fetched.last_connected_at is not None

    assert reloaded.delete(s2.id) is True
    assert reloaded.delete("nonexistent") is False
    assert len(reloaded.list_sessions()) == 2


def test_session_store_rejects_corrupt_json(tmp_path: Path) -> None:
    corrupt_path = tmp_path / "sessions.json"
    corrupt_path.write_text("{not valid json", encoding="utf-8")

    store = SessionStore(path=corrupt_path)
    with pytest.raises(SessionStorageError):
        store.load()


def test_session_store_rejects_invalid_schema(tmp_path: Path) -> None:
    bad_path = tmp_path / "sessions.json"
    bad_path.write_text(json.dumps({"sessions": "invalid"}), encoding="utf-8")

    store = SessionStore(path=bad_path)
    with pytest.raises(SessionStorageError):
        store.load()
