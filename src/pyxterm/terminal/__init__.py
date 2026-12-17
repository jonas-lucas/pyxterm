"""VT100/xterm terminal emulation and keyboard encoding."""

from .emulator import DEFAULT_PALETTE, TerminalEmulator, resolve_color
from .keymap import encode_key_event

__all__ = [
    "DEFAULT_PALETTE",
    "TerminalEmulator",
    "encode_key_event",
    "resolve_color",
]
