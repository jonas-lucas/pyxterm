# PyXTerm

[![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![License](https://img.shields.io/github/license/jonas-lucas/pcapforge)](https://github.com/jonas-lucas/pcapforge/blob/main/LICENSE)
[![CI](https://github.com/jonas-lucas/pyxterm/actions/workflows/ci.yml/badge.svg)](https://github.com/jonas-lucas/pyxterm/actions/workflows/ci.yml)
![Repo Size](https://img.shields.io/github/repo-size/jonas-lucas/pcapforge)
![Last Commit](https://img.shields.io/github/last-commit/jonas-lucas/pcapforge)

A lightweight, MobaXterm-inspired **SSH Terminal and Session Manager** built in Python with **PySide6**, **Paramiko**, and **pyte**.

Designed to stay fast and frugal with CPU and RAM—using a direct `QPainter` terminal canvas instead of a heavy embedded browser engine—while providing clean session organization, real `xterm-256color` emulation, and explicit SSH host key verification.

---

## Features (v0.2.0)

- **SSH & VNC Protocol Support**: Connect to SSH terminals (`TerminalWidget`) and VNC remote desktops (`VNCWidget`, RFB 3.3/3.8 with None and VNC-DES authentication) from a unified session manager. Note: standard RFB/VNC traffic is unencrypted; tunnel VNC over SSH when connecting across untrusted networks.

- **System-Aware Light & Dark Themes**: Automatically matches your OS Light/Dark color scheme and updates live when the system theme changes (with manual Light/Dark/Auto switching in `View → Theme`), paired with crisp MobaXterm-inspired toolbar and session icons.
- **Saved Sessions Sidebar**: Organize SSH connections into nested folders, filter instantaneously by name/host/username/folder, and connect, edit, duplicate, or delete from a context menu.
- **Tabbed SSH Workspace**: Open multiple concurrent SSH sessions in closable tabs alongside a persistent Home tab, with live connection state indicators and one-click reconnect.
- **Quick Connect**: Connect to any SSH server immediately with an option to save the session for later reuse.
- **VT100 / xterm-256color Emulation**: Powered by `pyte`, supporting 16/256/24-bit colors, bold/italic/underline/reverse attributes, alternate screen buffer (`vim`, `htop`, `less`), application cursor keys (`DECCKM`), dynamic PTY resizing, and bounded scrollback history.
- **Flexible Authentication & PuTTY Keys**: Supports interactive Password prompts, SSH Agent, OpenSSH/PEM private keys, and **PuTTY `.ppk` (v2 and v3 / Argon2id)** private keys.
- **Independent Terminal & Interface Zoom**: Zoom the terminal canvas (`Ctrl+=` / `Ctrl+-` / `Ctrl+0` or `Ctrl + Mouse Wheel`) and scale the entire application interface (`Ctrl+Alt+=` / `Ctrl+Alt+-` / `Ctrl+Alt+0`) independently.
- **Security-First Defaults**:
  - Passwords and private key passphrases are **never** written to disk; they are requested interactively at connection time.
  - Remote host keys are verified against an OpenSSH-compatible `known_hosts` file with SHA-256 fingerprint prompts for unknown or changed keys.
- **Low Resource Footprint**:
  - Built on `PySide6-Essentials` (no Chromium/WebEngine dependency).
  - Blocking socket I/O in per-session worker threads (near-zero idle CPU).
  - Run-length batched `QPainter` rendering with 16 ms frame coalescing.

---

## Quick Start

### Prerequisites

- Python **3.11** or newer

### Installation

```bash
git clone https://github.com/<your-username>/pyxterm.git
cd pyxterm

python -m venv .venv
# Windows (PowerShell):
.\.venv\Scripts\Activate.ps1
# Linux / macOS:
# source .venv/bin/activate

pip install -r requirements.txt
```

### Run PyXTerm

```bash
python main.py
```

Or as a module (after `pip install -e .`):

```bash
python -m pyxterm
# or:
pyxterm
```

---

## Running Tests

PyXTerm includes unit tests, an in-process loopback Paramiko SSH server integration suite, and `pytest-qt` GUI tests:

```bash
pip install -r requirements-dev.txt
pytest
```

---

## Project Structure

```text
pyxterm/
├── docs/                   # Detailed architecture, user, and developer guides
├── src/pyxterm/
│   ├── core/               # Session models, atomic JSON store, known_hosts, Paramiko SSH client
│   ├── terminal/           # pyte VT100/xterm emulator wrapper and Qt keymap encoder
│   └── gui/                # PySide6 main window, session sidebar, dialogs, QPainter terminal
├── tests/                  # Unit, loopback SSH integration, and pytest-qt GUI tests
├── main.py                 # Convenience root launcher
└── pyproject.toml          # Packaging and pytest configuration
```

---

## Documentation

- [User Guide](docs/user-guide.md) — Managing sessions, authentication, host key verification, and keyboard shortcuts.
- [Architecture](docs/architecture.md) — Threading model, terminal rendering pipeline, and low-resource design decisions.
- [Development Guide](docs/development.md) — Contributing, test architecture, and extension roadmap.
- [CI/CD Pipeline](docs/ci-cd.md) — GitHub Actions automated testing and release packaging.

---

## Roadmap

- [ ] Integrated SFTP file browser sidebar for active SSH sessions
- [ ] Local shell tabs (PowerShell / Bash / Zsh)
- [ ] SSH jump host (`ProxyJump`) and local/remote port forwarding
- [ ] Session import/export and customizable color themes

---

## License

Released under the [MIT License](LICENSE).

---

### Author

[Jonas Lucas](https://github.com/jonas-lucas)
