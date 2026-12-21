# PyXTerm User Guide

## Managing Sessions

PyXTerm stores saved SSH connection profiles in a local JSON file (`sessions.json`) and displays them in the collapsible **Sessions** sidebar on the left.

### Creating a Saved Session

1. Click **+ New** in the sidebar (or press `Ctrl+N`).
2. Fill in the connection details:
   - **Session Name**: Display label shown in the sidebar and tab bar.
   - **Folder**: Optional folder path. Use `/` to nest folders (e.g., `Production/Web`).
   - **Remote Host / Port**: Hostname or IPv4/IPv6 address and TCP port (default `22`).
   - **Username**: SSH login user.
   - **Authentication**:
     - **Password (prompt on connect)**: Prompts for the password interactively each time you connect.
     - **Private Key File**: Path to an OpenSSH/PEM (Ed25519, ECDSA, RSA) or **PuTTY `.ppk` (v2/v3)** private key. If encrypted, PyXTerm prompts for its passphrase on connect.
     - **SSH Agent**: Uses keys loaded in your running SSH agent (e.g., OpenSSH Agent or Pageant).
   - **SSH Keepalive**: Interval in seconds between keepalive packets (`0` disables keepalives).
   - **Font / Scrollback**: Terminal font point size and maximum buffered scrollback lines (`100`–`50,000`).
3. Click **Save**.

### Connecting, Editing, and Organizing

- **Connect**: Double-click any session in the sidebar or on the Home tab.
- **Filter**: Type in the **Filter sessions...** box to match by session name, host, username, or folder.
- **Context Menu**: Right-click any session to **Connect**, **Edit...**, **Duplicate**, or **Delete**.
- **Quick Connect** (`Ctrl+Shift+N`): Connect immediately without filling out a persistent profile (you can still check *Save to session list* if you want to keep it).

---

## Host Key Verification

On the first connection to an SSH server, PyXTerm displays the server's key type and SHA-256 fingerprint:

- **Trust & Save**: Saves the host key to `known_hosts` and trusts it automatically in future connections.
- **Connect Once**: Accepts the key for the current session only without persisting it.
- **Cancel**: Aborts the connection immediately.

If a previously trusted server presents a different key, PyXTerm warns you with both the previous and new fingerprints before proceeding.

---

## Keyboard & Mouse Shortcuts

| Action | Shortcut / Gesture |
| --- | --- |
| New SSH Session | `Ctrl+N` |
| Quick Connect | `Ctrl+Shift+N` |
| Toggle Sessions Sidebar | `Ctrl+B` |
| Close Active Terminal Tab | `Ctrl+W` |
| Quit PyXTerm | `Ctrl+Q` |
| Copy Selected Text | `Ctrl+Shift+C` (or right-click → **Copy**) |
| Paste Clipboard | `Ctrl+Shift+V` or Middle-click (or right-click → **Paste**) |
| Scroll History | Mouse wheel or `Shift+PageUp` / `Shift+PageDown` |
| Terminal Zoom In / Out / Reset | `Ctrl+=` (`Ctrl + Wheel Up`) / `Ctrl+-` (`Ctrl + Wheel Down`) / `Ctrl+0` |
| Interface Zoom In / Out / Reset | `Ctrl+Alt+=` / `Ctrl+Alt+-` / `Ctrl+Alt+0` |
| Send Interrupt (`SIGINT`) | `Ctrl+C` |

---

## Appearance & Theme

By default, PyXTerm uses **System (Auto)** theme mode, automatically matching your operating system's Light or Dark mode and updating immediately if you change your OS theme. You can also switch manually via **View → Theme** (`System (Auto)`, `Light`, or `Dark`) or using the **Theme** button on the toolbar.

---

## Configuration File Locations

PyXTerm stores `sessions.json` and `known_hosts` in your platform's user configuration directory:

- **Windows**: `%APPDATA%\pyxterm\`
- **macOS**: `~/Library/Application Support/pyxterm/`
- **Linux**: `${XDG_CONFIG_HOME:-~/.config}/pyxterm/`

> **Security note**: Passwords and key passphrases are never stored on disk.
