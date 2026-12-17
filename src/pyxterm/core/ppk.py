"""PuTTY Private Key (.ppk v2 and v3) parser and Paramiko key converter."""

from __future__ import annotations

import base64
import hashlib
import hmac
import io
import struct
from pathlib import Path

import paramiko
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec, ed25519, rsa
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.primitives.kdf.argon2 import Argon2d, Argon2i, Argon2id

_PPK_HEADER_PREFIXES = ("PuTTY-User-Key-File-2:", "PuTTY-User-Key-File-3:")

_ECDSA_CURVES: dict[str, type[ec.EllipticCurve]] = {
    "nistp256": ec.SECP256R1,
    "nistp384": ec.SECP384R1,
    "nistp521": ec.SECP521R1,
}


def is_ppk_content(text: str) -> bool:
    """Return ``True`` if ``text`` begins with a PuTTY PPK v2 or v3 header."""
    first_line = text.lstrip("\ufeff").splitlines()[0] if text.strip() else ""
    return first_line.startswith(_PPK_HEADER_PREFIXES)


def _pack_ssh_string(data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + data


class _SSHReader:
    """Reads big-endian length-prefixed SSH wire fields from a byte buffer."""

    def __init__(self, data: bytes) -> None:
        self._data = data
        self._offset = 0

    def read_bytes(self) -> bytes:
        if self._offset + 4 > len(self._data):
            raise ValueError("Unexpected end of PPK binary blob.")
        (length,) = struct.unpack(">I", self._data[self._offset : self._offset + 4])
        self._offset += 4
        if self._offset + length > len(self._data):
            raise ValueError("Truncated field in PPK binary blob.")
        chunk = self._data[self._offset : self._offset + length]
        self._offset += length
        return chunk

    def read_str(self) -> str:
        return self.read_bytes().decode("utf-8", errors="replace")

    def read_mpint(self) -> int:
        raw = self.read_bytes()
        if not raw:
            return 0
        return int.from_bytes(raw, "big", signed=False)


def _derive_ppk2_keys(passphrase: str) -> tuple[bytes, bytes, bytes]:
    pass_bytes = passphrase.encode("utf-8")
    digest0 = hashlib.sha1(b"\x00\x00\x00\x00" + pass_bytes).digest()
    digest1 = hashlib.sha1(b"\x00\x00\x00\x01" + pass_bytes).digest()
    aes_key = (digest0 + digest1)[:32]
    iv = b"\x00" * 16
    mac_key = hashlib.sha1(b"putty-private-key-file-mac-key" + pass_bytes).digest()
    return aes_key, iv, mac_key


def _derive_ppk3_keys(
    passphrase: str,
    kdf_name: str,
    memory_kb: int,
    passes: int,
    parallelism: int,
    salt: bytes,
) -> tuple[bytes, bytes, bytes]:
    kdf_map = {
        "Argon2id": Argon2id,
        "Argon2i": Argon2i,
        "Argon2d": Argon2d,
    }
    kdf_cls = kdf_map.get(kdf_name)
    if kdf_cls is None:
        raise ValueError(f"Unsupported PPKv3 key derivation function: {kdf_name!r}")

    kdf = kdf_cls(
        salt=salt,
        length=80,
        iterations=passes,
        lanes=parallelism,
        memory_cost=memory_kb,
    )
    derived = kdf.derive(passphrase.encode("utf-8"))
    return derived[0:32], derived[32:48], derived[48:80]


def _aes256_cbc_decrypt(ciphertext: bytes, key: bytes, iv: bytes) -> bytes:
    if len(ciphertext) % 16 != 0:
        raise ValueError("Encrypted PPK private block is not 16-byte aligned.")
    cipher = Cipher(algorithms.AES(key), modes.CBC(iv))
    decryptor = cipher.decryptor()
    return decryptor.update(ciphertext) + decryptor.finalize()


def _parse_key_object(
    algo: str,
    public_blob: bytes,
    private_blob: bytes,
) -> paramiko.PKey:
    pub_reader = _SSHReader(public_blob)
    priv_reader = _SSHReader(private_blob)

    pub_algo = pub_reader.read_str()
    if pub_algo != algo:
        raise ValueError(f"PPK algorithm mismatch: header={algo!r}, public={pub_algo!r}")

    if algo == "ssh-rsa":
        e = pub_reader.read_mpint()
        n = pub_reader.read_mpint()
        d = priv_reader.read_mpint()
        p = priv_reader.read_mpint()
        q = priv_reader.read_mpint()
        iqmp = priv_reader.read_mpint()
        if p <= 1 or q <= 1:
            raise ValueError("Invalid RSA prime factors in PPK file.")
        dmp1 = d % (p - 1)
        dmq1 = d % (q - 1)
        priv_key = rsa.RSAPrivateNumbers(
            p=p,
            q=q,
            d=d,
            dmp1=dmp1,
            dmq1=dmq1,
            iqmp=iqmp,
            public_numbers=rsa.RSAPublicNumbers(e=e, n=n),
        ).private_key()
        pem = priv_key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.OpenSSH,
            serialization.NoEncryption(),
        ).decode("ascii")
        return paramiko.RSAKey.from_private_key(io.StringIO(pem))

    if algo == "ssh-ed25519":
        _pub_bytes = pub_reader.read_bytes()
        priv_bytes = priv_reader.read_bytes()
        if len(priv_bytes) != 32:
            raise ValueError("Invalid Ed25519 private key length in PPK file.")
        priv_key = ed25519.Ed25519PrivateKey.from_private_bytes(priv_bytes)
        pem = priv_key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.OpenSSH,
            serialization.NoEncryption(),
        ).decode("ascii")
        return paramiko.Ed25519Key.from_private_key(io.StringIO(pem))

    if algo.startswith("ecdsa-sha2-"):
        curve_name = pub_reader.read_str()
        _point = pub_reader.read_bytes()
        curve_cls = _ECDSA_CURVES.get(curve_name)
        if curve_cls is None:
            raise ValueError(f"Unsupported ECDSA curve in PPK file: {curve_name!r}")
        scalar = priv_reader.read_mpint()
        priv_key = ec.derive_private_key(scalar, curve_cls())
        pem = priv_key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.OpenSSH,
            serialization.NoEncryption(),
        ).decode("ascii")
        return paramiko.ECDSAKey.from_private_key(io.StringIO(pem))

    raise ValueError(f"Unsupported PPK key algorithm: {algo!r}")


def load_ppk_private_key(path: Path, passphrase: str | None = None) -> paramiko.PKey:
    """Parse a PuTTY ``.ppk`` (version 2 or 3) key file into a ``paramiko.PKey``."""
    text = path.read_text(encoding="utf-8", errors="replace").lstrip("\ufeff")
    lines = text.splitlines()
    if not lines:
        raise ValueError(f"Empty PPK file: '{path}'")

    idx = 0
    header_line = lines[idx]
    idx += 1
    if header_line.startswith("PuTTY-User-Key-File-2:"):
        version = 2
        algo = header_line.split(":", 1)[1].strip()
    elif header_line.startswith("PuTTY-User-Key-File-3:"):
        version = 3
        algo = header_line.split(":", 1)[1].strip()
    else:
        raise ValueError(f"Unsupported PPK header in '{path}'.")

    headers: dict[str, str] = {}
    public_lines: list[str] = []
    private_lines: list[str] = []
    expected_mac = ""

    while idx < len(lines):
        line = lines[idx]
        idx += 1
        if ":" not in line:
            continue
        key_name, value = line.split(":", 1)
        key_name = key_name.strip()
        value = value.strip()

        if key_name == "Public-Lines":
            count = int(value)
            public_lines = lines[idx : idx + count]
            idx += count
        elif key_name == "Private-Lines":
            count = int(value)
            private_lines = lines[idx : idx + count]
            idx += count
        elif key_name == "Private-MAC":
            expected_mac = value.lower()
        else:
            headers[key_name] = value

    encryption = headers.get("Encryption", "none")
    comment = headers.get("Comment", "")
    public_blob = base64.b64decode("".join(public_lines))
    private_blob = base64.b64decode("".join(private_lines))

    if encryption == "none":
        decrypted_private = private_blob
        mac_key = (
            hashlib.sha1(b"putty-private-key-file-mac-key").digest()
            if version == 2
            else b""
        )
    elif encryption == "aes256-cbc":
        if passphrase is None:
            raise paramiko.PasswordRequiredException("PPK private key requires a passphrase.")
        if version == 2:
            aes_key, iv, mac_key = _derive_ppk2_keys(passphrase)
        else:
            kdf_name = headers.get("Key-Derivation", "")
            memory_kb = int(headers.get("Argon2-Memory", "0"))
            passes = int(headers.get("Argon2-Passes", "0"))
            parallelism = int(headers.get("Argon2-Parallelism", "1"))
            salt = bytes.fromhex(headers.get("Argon2-Salt", ""))
            aes_key, iv, mac_key = _derive_ppk3_keys(
                passphrase,
                kdf_name,
                memory_kb,
                passes,
                parallelism,
                salt,
            )
        decrypted_private = _aes256_cbc_decrypt(private_blob, aes_key, iv)
    else:
        raise ValueError(f"Unsupported PPK encryption method: {encryption!r}")

    mac_payload = (
        _pack_ssh_string(algo.encode("utf-8"))
        + _pack_ssh_string(encryption.encode("utf-8"))
        + _pack_ssh_string(comment.encode("utf-8"))
        + _pack_ssh_string(public_blob)
        + _pack_ssh_string(decrypted_private)
    )
    mac_algo = hashlib.sha1 if version == 2 else hashlib.sha256
    computed_mac = hmac.new(mac_key, mac_payload, mac_algo).hexdigest().lower()

    if not expected_mac or not hmac.compare_digest(computed_mac, expected_mac):
        if encryption != "none":
            raise ValueError("Invalid passphrase or corrupted PPK private key.")
        raise ValueError("PPK private key MAC verification failed.")

    return _parse_key_object(algo, public_blob, decrypted_private)
