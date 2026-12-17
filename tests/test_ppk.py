"""Tests for PuTTY .ppk (v2 and v3) private key parsing and SSH authentication."""

from __future__ import annotations

import base64
import hashlib
import hmac
import os
import struct
import threading
from pathlib import Path
from typing import TYPE_CHECKING

import paramiko
import pytest
from cryptography.hazmat.primitives.asymmetric import ec, ed25519, rsa
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.primitives.kdf.argon2 import Argon2id

from pyxterm.core.known_hosts import KnownHostsManager, format_fingerprint
from pyxterm.core.ppk import _derive_ppk2_keys, is_ppk_content, load_ppk_private_key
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


def _pack_str(data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + data


def _pack_mpint(val: int) -> bytes:
    raw = val.to_bytes((val.bit_length() + 7) // 8, "big")
    if raw[0] & 0x80:
        raw = b"\x00" + raw
    return _pack_str(raw)


def _wrap_b64_lines(blob: bytes) -> list[str]:
    encoded = base64.b64encode(blob).decode("ascii")
    return [encoded[i : i + 64] for i in range(0, len(encoded), 64)]


def _build_ppk(
    *,
    version: int,
    algo: str,
    public_blob: bytes,
    private_blob: bytes,
    passphrase: str | None = None,
    comment: str = "test-key",
) -> str:
    encryption = "aes256-cbc" if passphrase is not None else "none"
    padded_priv = private_blob
    if encryption == "aes256-cbc":
        pad_len = (-len(private_blob)) % 16
        padded_priv = private_blob + b"\x00" * pad_len

    kdf_headers: list[str] = []
    if version == 2:
        if passphrase is not None:
            aes_key, iv, mac_key = _derive_ppk2_keys(passphrase)
        else:
            aes_key, iv = b"", b""
            mac_key = hashlib.sha1(b"putty-private-key-file-mac-key").digest()
    else:
        if passphrase is not None:
            salt = b"0123456789abcdef"
            memory_kb = 64
            passes = 2
            parallelism = 1
            derived = Argon2id(
                salt=salt,
                length=80,
                iterations=passes,
                lanes=parallelism,
                memory_cost=memory_kb,
            ).derive(passphrase.encode("utf-8"))
            aes_key, iv, mac_key = derived[0:32], derived[32:48], derived[48:80]
            kdf_headers = [
                "Key-Derivation: Argon2id",
                f"Argon2-Memory: {memory_kb}",
                f"Argon2-Passes: {passes}",
                f"Argon2-Parallelism: {parallelism}",
                f"Argon2-Salt: {salt.hex()}",
            ]
        else:
            aes_key, iv, mac_key = b"", b"", b""

    if encryption == "aes256-cbc":
        encryptor = Cipher(algorithms.AES(aes_key), modes.CBC(iv)).encryptor()
        stored_priv = encryptor.update(padded_priv) + encryptor.finalize()
    else:
        stored_priv = padded_priv

    mac_payload = (
        _pack_str(algo.encode("utf-8"))
        + _pack_str(encryption.encode("utf-8"))
        + _pack_str(comment.encode("utf-8"))
        + _pack_str(public_blob)
        + _pack_str(padded_priv)
    )
    mac_algo = hashlib.sha1 if version == 2 else hashlib.sha256
    mac_hex = hmac.new(mac_key, mac_payload, mac_algo).hexdigest()

    pub_lines = _wrap_b64_lines(public_blob)
    priv_lines = _wrap_b64_lines(stored_priv)

    lines = [
        f"PuTTY-User-Key-File-{version}: {algo}",
        f"Encryption: {encryption}",
        f"Comment: {comment}",
        f"Public-Lines: {len(pub_lines)}",
        *pub_lines,
        *kdf_headers,
        f"Private-Lines: {len(priv_lines)}",
        *priv_lines,
        f"Private-MAC: {mac_hex}",
    ]
    return "\n".join(lines) + "\n"


def _rsa_blobs(key: rsa.RSAPrivateKey) -> tuple[bytes, bytes]:
    nums = key.private_numbers()
    pub = nums.public_numbers
    public_blob = _pack_str(b"ssh-rsa") + _pack_mpint(pub.e) + _pack_mpint(pub.n)
    private_blob = (
        _pack_mpint(nums.d)
        + _pack_mpint(nums.p)
        + _pack_mpint(nums.q)
        + _pack_mpint(nums.iqmp)
    )
    return public_blob, private_blob


def test_ppk2_rsa_unencrypted_and_encrypted(tmp_path: Path) -> None:
    rsa_key = rsa.generate_private_key(65537, 2048)
    pub_blob, priv_blob = _rsa_blobs(rsa_key)

    plain_path = tmp_path / "plain.ppk"
    plain_text = _build_ppk(
        version=2,
        algo="ssh-rsa",
        public_blob=pub_blob,
        private_blob=priv_blob,
    )
    plain_path.write_text(plain_text, encoding="utf-8")
    assert is_ppk_content(plain_text) is True

    loaded = load_private_key(str(plain_path))
    assert loaded.get_name() == "ssh-rsa"

    enc_path = tmp_path / "encrypted.ppk"
    enc_path.write_text(
        _build_ppk(
            version=2,
            algo="ssh-rsa",
            public_blob=pub_blob,
            private_blob=priv_blob,
            passphrase="my-secret-passphrase",
        ),
        encoding="utf-8",
    )

    with pytest.raises(paramiko.PasswordRequiredException):
        load_private_key(str(enc_path))

    with pytest.raises(AuthenticationError, match="Invalid passphrase"):
        load_private_key(str(enc_path), passphrase="wrong")

    decrypted = load_private_key(str(enc_path), passphrase="my-secret-passphrase")
    assert format_fingerprint(decrypted) == format_fingerprint(loaded)


def test_ppk3_ed25519_and_ecdsa_argon2id(tmp_path: Path) -> None:
    ed_key = ed25519.Ed25519PrivateKey.generate()
    ed_pub_raw = ed_key.public_key().public_bytes_raw()
    ed_priv_raw = ed_key.private_bytes_raw()
    ed_path = tmp_path / "ed25519_v3.ppk"
    ed_path.write_text(
        _build_ppk(
            version=3,
            algo="ssh-ed25519",
            public_blob=_pack_str(b"ssh-ed25519") + _pack_str(ed_pub_raw),
            private_blob=_pack_str(ed_priv_raw),
            passphrase="argon-pass",
        ),
        encoding="utf-8",
    )
    loaded_ed = load_ppk_private_key(ed_path, passphrase="argon-pass")
    assert loaded_ed.get_name() == "ssh-ed25519"

    ec_key = ec.generate_private_key(ec.SECP256R1())
    ec_nums = ec_key.private_numbers()
    x_bytes = ec_nums.public_numbers.x.to_bytes(32, "big")
    y_bytes = ec_nums.public_numbers.y.to_bytes(32, "big")
    ec_point = b"\x04" + x_bytes + y_bytes
    ec_path = tmp_path / "ecdsa_v3.ppk"
    ec_path.write_text(
        _build_ppk(
            version=3,
            algo="ecdsa-sha2-nistp256",
            public_blob=(
                _pack_str(b"ecdsa-sha2-nistp256")
                + _pack_str(b"nistp256")
                + _pack_str(ec_point)
            ),
            private_blob=_pack_mpint(ec_nums.private_value),
        ),
        encoding="utf-8",
    )
    loaded_ec = load_ppk_private_key(ec_path)
    assert loaded_ec.get_name() == "ecdsa-sha2-nistp256"


def test_ssh_connection_with_ppk_key_against_loopback(
    tmp_path: Path,
    loopback_ssh_server: LoopbackSSHServer,
    tmp_known_hosts: KnownHostsManager,
) -> None:
    # Build a PPKv2 file from the loopback server's authorized client RSA key.
    raw_rsa = loopback_ssh_server.client_key.key
    pub_blob, priv_blob = _rsa_blobs(raw_rsa)
    ppk_path = tmp_path / "vm-oracle-rsa.ppk"
    ppk_path.write_text(
        _build_ppk(
            version=2,
            algo="ssh-rsa",
            public_blob=pub_blob,
            private_blob=priv_blob,
            passphrase="ppk-loopback-secret",
        ),
        encoding="utf-8",
    )

    got_welcome = threading.Event()
    errors: list[str] = []

    session = SessionConfig(
        name="OraclePPK",
        host=loopback_ssh_server.host,
        port=loopback_ssh_server.port,
        username=loopback_ssh_server.username,
        auth_method=AuthMethod.KEY,
        key_path=str(ppk_path),
    )
    conn = SSHConnection(
        session=session,
        known_hosts=tmp_known_hosts,
        callbacks=SSHCallbacks(
            on_data=lambda chunk: got_welcome.set() if b"Welcome" in chunk else None,
            on_error=errors.append,
            verify_host_key=lambda _c: HostKeyDecision.CONNECT_ONCE,
            request_secret=lambda _t, _p: "ppk-loopback-secret",
        ),
    )
    conn.start()
    assert got_welcome.wait(timeout=5.0), f"Errors: {errors}"
    conn.close()
    conn.wait(timeout=3.0)
    assert not errors
