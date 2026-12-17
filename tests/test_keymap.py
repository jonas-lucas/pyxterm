"""Tests for Qt key event -> VT100/xterm byte sequence encoding."""

from __future__ import annotations

from PySide6.QtCore import Qt

from pyxterm.terminal.keymap import encode_key_event

NO_MOD = Qt.KeyboardModifier.NoModifier
CTRL = Qt.KeyboardModifier.ControlModifier
SHIFT = Qt.KeyboardModifier.ShiftModifier
ALT = Qt.KeyboardModifier.AltModifier


def test_basic_control_and_navigation_keys() -> None:
    assert encode_key_event(int(Qt.Key.Key_Return), NO_MOD) == b"\r"
    assert encode_key_event(int(Qt.Key.Key_Return), ALT) == b"\x1b\r"
    assert encode_key_event(int(Qt.Key.Key_Backspace), NO_MOD) == b"\x7f"
    assert encode_key_event(int(Qt.Key.Key_Tab), NO_MOD) == b"\t"
    assert encode_key_event(int(Qt.Key.Key_Tab), SHIFT) == b"\x1b[Z"
    assert encode_key_event(int(Qt.Key.Key_Escape), NO_MOD) == b"\x1b"


def test_arrow_keys_normal_and_application_mode() -> None:
    assert encode_key_event(int(Qt.Key.Key_Up), NO_MOD, app_cursor=False) == b"\x1b[A"
    assert encode_key_event(int(Qt.Key.Key_Up), NO_MOD, app_cursor=True) == b"\x1bOA"
    assert encode_key_event(int(Qt.Key.Key_Left), CTRL) == b"\x1b[1;5D"
    assert encode_key_event(int(Qt.Key.Key_Right), ALT) == b"\x1b[1;3C"


def test_function_and_paging_keys() -> None:
    assert encode_key_event(int(Qt.Key.Key_F1), NO_MOD) == b"\x1bOP"
    assert encode_key_event(int(Qt.Key.Key_F5), NO_MOD) == b"\x1b[15~"
    assert encode_key_event(int(Qt.Key.Key_PageUp), NO_MOD) == b"\x1b[5~"
    assert encode_key_event(int(Qt.Key.Key_Delete), NO_MOD) == b"\x1b[3~"
    assert encode_key_event(int(Qt.Key.Key_Home), NO_MOD) == b"\x1b[H"
    assert encode_key_event(int(Qt.Key.Key_End), NO_MOD, app_cursor=True) == b"\x1bOF"


def test_ctrl_letters_and_utf8_text() -> None:
    assert encode_key_event(int(Qt.Key.Key_C), CTRL) == b"\x03"
    assert encode_key_event(int(Qt.Key.Key_D), CTRL) == b"\x04"
    assert encode_key_event(int(Qt.Key.Key_Space), CTRL) == b"\x00"
    assert encode_key_event(int(Qt.Key.Key_A), NO_MOD, "a") == b"a"
    assert encode_key_event(int(Qt.Key.Key_X), ALT, "x") == b"\x1bx"
    assert encode_key_event(int(Qt.Key.Key_unknown), NO_MOD, "ç") == "ç".encode("utf-8")
