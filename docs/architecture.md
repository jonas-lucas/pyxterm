# PyXTerm Architecture

PyXTerm separates domain logic, terminal emulation, and Qt presentation into three decoupled layers under `src/pyxterm/`:

```text
┌──────────────────────────────────────────────────────────┐
│                       gui/ (PySide6)                     │
│  MainWindow ─ SessionSidebar ─ SessionDialog ─ Terminal  │
└───────────────┬───────────────────────────────┬──────────┘
                │                               │
                ▼                               ▼
┌───────────────────────────────┐ ┌────────────────────────┐
│          core/                │ │       terminal/        │
│  SessionStore, KnownHosts,    │ │  TerminalEmulator (pyte)│
│  SSHConnection (Paramiko)     │ │  keymap (Qt -> VT100)  │
└───────────────────────────────┘ └────────────────────────┘
```

---

## Module Breakdown

### `pyxterm.core`

- **`session.py`**: Defines `AuthMethod`, `SessionConfig` (using `@dataclass(slots=True)`), and `SessionStore`. Persistence uses atomic file replacement (`os.replace` from a `.tmp` sibling) so interrupted writes never corrupt `sessions.json`.
- **`known_hosts.py`**: Wraps `paramiko.HostKeys` to verify server keys against an OpenSSH-formatted `known_hosts` file and compute `SHA256:...` fingerprints.
- **`ssh_client.py`**: `SSHConnection` encapsulates socket creation, `paramiko.Transport` setup, host-key verification, authentication (`password`, `key`, `agent`), keepalives, PTY allocation (`xterm-256color`), and a blocking `recv(4096)` reader loop on a daemon thread.

### `pyxterm.terminal`

- **`emulator.py`**: `TerminalEmulator` wraps a custom `_AltAwareHistoryScreen` subclass of `pyte.HistoryScreen` plus `pyte.ByteStream`. It adds support for xterm alternate screen buffers (`?1049`, `?1047`, `?47`), `DECCKM` detection, bounded scrollback history, and coordinate-based text extraction for copy/paste.
- **`keymap.py`**: Pure mapping function `encode_key_event()` converting Qt key codes and modifiers into VT100/xterm escape byte sequences.

### `pyxterm.gui`

- **`terminal_widget.py`**:
  - `TerminalCanvas` renders the visible terminal grid directly via `QPainter`.
  - `TerminalWidget` binds `TerminalCanvas`, a `QScrollBar`, a disconnect/reconnect banner, and `SSHConnection` using queued Qt signals (`Qt.ConnectionType.QueuedConnection`).
- **`session_sidebar.py`**: Tree view of grouped sessions with live substring filtering and context menu actions.
- **`main_window.py`**: Coordinates the sidebar, tabbed workspace, menus, toolbar, status bar, and clean connection teardown on exit.

---

## Threading & Synchronization

`SSHConnection` performs all network I/O on a dedicated background thread (`ssh-<host>`):

1. Incoming SSH bytes are emitted via `_data_received` (`QueuedConnection`) so `TerminalEmulator.feed()` and `QPainter` always execute on the Qt GUI thread without mutex contention.
2. Interactive prompts triggered from the worker thread (`verify_host_key` and `request_secret`) emit queued signals carrying a `threading.Event` and block the worker thread until the user responds to the modal dialog on the main thread.
3. Closing a tab sets `_closing = True` and calls `SSHConnection.close()`, closing the Paramiko channel and transport so the reader thread terminates promptly.

---

## Low CPU & Memory Design

- **No WebEngine / DOM overhead**: Uses `PySide6-Essentials` and direct `QPainter` rendering instead of embedding Chromium (`QWebEngineView`) or mutating rich `QTextDocument` blocks.
- **Run-length cell batching**: `TerminalCanvas.paintEvent` groups horizontally adjacent cells sharing identical style attributes (`fg`, `bg`, `bold`, `italics`, `underscore`, `reverse`, `selected`) into single `fillRect` and `drawText` calls.
- **Frame coalescing**: High-volume terminal output schedules a single-shot `16 ms` `QTimer` (~60 FPS cap) instead of repainting on every socket chunk.
- **Zero idle polling**: The SSH reader thread blocks on `channel.recv(4096)` with a `0.5 s` socket timeout for clean shutdown detection, keeping idle CPU near 0%.
- **Bounded memory**: `HistoryScreen` caps scrollback lines per tab (`2,000` by default), and `SessionConfig` uses `slots=True`.
