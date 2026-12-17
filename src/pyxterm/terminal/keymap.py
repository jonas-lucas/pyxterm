"""Keyboard event translation from Qt key codes to VT100/xterm escape bytes."""

from __future__ import annotations

from PySide6.QtCore import Qt

_ARROW_KEYS: dict[int, str] = {
    int(Qt.Key.Key_Up): "A",
    int(Qt.Key.Key_Down): "B",
    int(Qt.Key.Key_Right): "C",
    int(Qt.Key.Key_Left): "D",
}

_TILDE_KEYS: dict[int, str] = {
    int(Qt.Key.Key_Insert): "2",
    int(Qt.Key.Key_Delete): "3",
    int(Qt.Key.Key_PageUp): "5",
    int(Qt.Key.Key_PageDown): "6",
}

_FUNCTION_KEYS: dict[int, bytes] = {
    int(Qt.Key.Key_F1): b"\x1bOP",
    int(Qt.Key.Key_F2): b"\x1bOQ",
    int(Qt.Key.Key_F3): b"\x1bOR",
    int(Qt.Key.Key_F4): b"\x1bOS",
    int(Qt.Key.Key_F5): b"\x1b[15~",
    int(Qt.Key.Key_F6): b"\x1b[17~",
    int(Qt.Key.Key_F7): b"\x1b[18~",
    int(Qt.Key.Key_F8): b"\x1b[19~",
    int(Qt.Key.Key_F9): b"\x1b[20~",
    int(Qt.Key.Key_F10): b"\x1b[21~",
    int(Qt.Key.Key_F11): b"\x1b[23~",
    int(Qt.Key.Key_F12): b"\x1b[24~",
}

_CTRL_SYMBOL_MAP: dict[int, bytes] = {
    int(Qt.Key.Key_Space): b"\x00",
    int(Qt.Key.Key_At): b"\x00",
    int(Qt.Key.Key_BracketLeft): b"\x1b",
    int(Qt.Key.Key_Backslash): b"\x1c",
    int(Qt.Key.Key_BracketRight): b"\x1d",
    int(Qt.Key.Key_AsciiCircum): b"\x1e",
    int(Qt.Key.Key_Underscore): b"\x1f",
}


def _xterm_modifier_code(shift: bool, alt: bool, ctrl: bool) -> int:
    """Compute the xterm CSI modifier parameter (1 + bitmask)."""
    code = 1
    if shift:
        code += 1
    if alt:
        code += 2
    if ctrl:
        code += 4
    return code


def encode_key_event(
    key: int,
    modifiers: Qt.KeyboardModifier,
    text: str = "",
    *,
    app_cursor: bool = False,
) -> bytes:
    """Encode a Qt key press into raw VT100/xterm bytes for the SSH PTY."""
    shift = bool(modifiers & Qt.KeyboardModifier.ShiftModifier)
    ctrl = bool(modifiers & Qt.KeyboardModifier.ControlModifier)
    alt = bool(modifiers & Qt.KeyboardModifier.AltModifier)

    if key in (int(Qt.Key.Key_Return), int(Qt.Key.Key_Enter)):
        return b"\x1b\r" if alt else b"\r"

    if key == int(Qt.Key.Key_Backspace):
        return b"\x1b\x7f" if alt else b"\x7f"

    if key == int(Qt.Key.Key_Tab):
        return b"\x1b[Z" if shift else b"\t"

    if key == int(Qt.Key.Key_Backtab):
        return b"\x1b[Z"

    if key == int(Qt.Key.Key_Escape):
        return b"\x1b"

    if key in _ARROW_KEYS:
        letter = _ARROW_KEYS[key]
        mod = _xterm_modifier_code(shift, alt, ctrl)
        if mod > 1:
            return f"\x1b[1;{mod}{letter}".encode("ascii")
        prefix = "\x1bO" if app_cursor else "\x1b["
        return f"{prefix}{letter}".encode("ascii")

    if key == int(Qt.Key.Key_Home):
        mod = _xterm_modifier_code(shift, alt, ctrl)
        if mod > 1:
            return f"\x1b[1;{mod}H".encode("ascii")
        return b"\x1bOH" if app_cursor else b"\x1b[H"

    if key == int(Qt.Key.Key_End):
        mod = _xterm_modifier_code(shift, alt, ctrl)
        if mod > 1:
            return f"\x1b[1;{mod}F".encode("ascii")
        return b"\x1bOF" if app_cursor else b"\x1b[F"

    if key in _TILDE_KEYS:
        code = _TILDE_KEYS[key]
        mod = _xterm_modifier_code(shift, alt, ctrl)
        if mod > 1:
            return f"\x1b[{code};{mod}~".encode("ascii")
        return f"\x1b[{code}~".encode("ascii")

    if key in _FUNCTION_KEYS:
        return _FUNCTION_KEYS[key]

    if ctrl and not alt:
        if int(Qt.Key.Key_A) <= key <= int(Qt.Key.Key_Z):
            return bytes([key - int(Qt.Key.Key_A) + 1])
        if key in _CTRL_SYMBOL_MAP:
            return _CTRL_SYMBOL_MAP[key]

    if text:
        encoded = text.encode("utf-8")
        if alt:
            return b"\x1b" + encoded
        return encoded

    return b""
