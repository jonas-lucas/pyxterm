# Development Guide

## Environment Setup

```bash
python -m venv .venv
# Windows (PowerShell):
.\.venv\Scripts\Activate.ps1
# Linux / macOS:
# source .venv/bin/activate

pip install -e ".[dev]"
```

If you prefer `requirements` files:

```bash
pip install -r requirements-dev.txt
```

---

## Test Suite Architecture

All automated tests live under `tests/` and run offline without external network access:

| Test File | Scope |
| --- | --- |
| `tests/test_session.py` | `SessionConfig` validation, JSON serialization, `SessionStore` CRUD, and error handling for malformed JSON. |
| `tests/test_known_hosts.py` | OpenSSH `known_hosts` formatting, SHA-256 fingerprints, unknown/trusted/changed key detection. |
| `tests/test_emulator.py` | `pyte` UTF-8 decoding, ANSI/RGB colors, alternate screen buffer restore, bounded scrollback, selection slicing. |
| `tests/test_keymap.py` | VT100/xterm key encoding (arrows, `DECCKM`, function keys, `Ctrl`/`Alt` modifiers). |
| `tests/test_ssh_client.py` | End-to-end Paramiko tests against an in-process loopback SSH echo server (`conftest.py`). |
| `tests/test_gui.py` | `pytest-qt` tests covering `MainWindow`, `SessionSidebar`, `SessionDialog`, `HostKeyDialog`, `SecretPromptDialog`, and `TerminalWidget` (`QPainter` grab, input, copy/paste, disconnect/close). |

Run the full test suite:

```bash
pytest
```

Run a specific module:

```bash
pytest tests/test_ssh_client.py
```

---

## Coding Conventions

- Keep core logic (`core/` and `terminal/`) independent of `QWidget` classes so non-GUI behavior stays fast to test in isolation.
- Inject dependencies (`SessionStore`, `KnownHostsManager`, `connection_factory`) into GUI classes to allow deterministic testing without real disk state or network servers.
- Never persist plaintext passwords or private key passphrases in `sessions.json`.
- Target Python **3.11+** type hints (`from __future__ import annotations`, PEP 585/604 annotations).

---

## Extending PyXTerm

Future protocol or productivity modules (such as SFTP, Local Shell, or Port Forwarding) can follow the same pattern as SSH:

1. Implement transport/session logic under `src/pyxterm/core/`.
2. Add a session type discriminator to `SessionConfig` while keeping backward compatibility in `SessionConfig.from_dict()`.
3. Mount a dedicated tab widget inside `MainWindow.tabs` and cover both core and GUI flows with offline `pytest` + `pytest-qt` tests.

For details on automated GitHub Actions verification and release builds, see [CI/CD Pipeline](ci-cd.md).
