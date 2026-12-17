"""Tests for SSH known_hosts storage and key fingerprint verification."""

from __future__ import annotations

from pathlib import Path

import paramiko

from pyxterm.core.known_hosts import (
    HostKeyStatus,
    KnownHostsManager,
    format_fingerprint,
    format_host_entry,
)


def test_format_host_entry_and_fingerprint() -> None:
    assert format_host_entry("example.com", 22) == "example.com"
    assert format_host_entry("example.com", 2222) == "[example.com]:2222"

    key = paramiko.RSAKey.generate(2048)
    fp = format_fingerprint(key)
    assert fp.startswith("SHA256:")
    assert "=" not in fp


def test_known_hosts_lifecycle(tmp_path: Path) -> None:
    kh_path = tmp_path / "known_hosts"
    manager = KnownHostsManager(path=kh_path)

    key1 = paramiko.RSAKey.generate(2048)
    key2 = paramiko.RSAKey.generate(2048)

    res_unknown = manager.verify("10.1.1.5", 2222, key1)
    assert res_unknown.status == HostKeyStatus.UNKNOWN

    manager.trust("10.1.1.5", 2222, key1)
    assert kh_path.exists()

    reloaded = KnownHostsManager(path=kh_path)
    res_trusted = reloaded.verify("10.1.1.5", 2222, key1)
    assert res_trusted.status == HostKeyStatus.TRUSTED

    res_changed = reloaded.verify("10.1.1.5", 2222, key2)
    assert res_changed.status == HostKeyStatus.CHANGED
    assert res_changed.existing_fingerprint == format_fingerprint(key1)
    assert res_changed.fingerprint == format_fingerprint(key2)

    reloaded.trust("10.1.1.5", 2222, key2, replace=True)
    assert reloaded.verify("10.1.1.5", 2222, key2).status == HostKeyStatus.TRUSTED
