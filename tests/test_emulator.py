"""Tests for the pyte-backed TerminalEmulator."""

from __future__ import annotations

from pyxterm.terminal.emulator import DEFAULT_BG, DEFAULT_FG, TerminalEmulator, resolve_color


def test_emulator_basic_text_and_utf8() -> None:
    emu = TerminalEmulator(cols=40, rows=10, history=100)
    emu.feed(b"Hello PyXTerm!\r\nConex\xc3\xa3o SSH ok")
    text = emu.plain_text()
    assert "Hello PyXTerm!" in text
    assert "Conexão SSH ok" in text


def test_emulator_ansi_colors_and_resolve_color() -> None:
    assert resolve_color("default", is_foreground=True) == DEFAULT_FG
    assert resolve_color("default", is_foreground=False) == DEFAULT_BG
    assert resolve_color("ff8800", is_foreground=True) == "#ff8800"
    assert resolve_color("red", is_foreground=True).startswith("#")

    emu = TerminalEmulator(cols=40, rows=10)
    emu.feed(b"\x1b[31mRED\x1b[0m \x1b[38;2;10;20;30mRGB")
    rows = emu.visible_rows()
    assert rows[0][0].fg == "red"
    assert rows[0][4].fg == "0a141e"


def test_emulator_alternate_screen_restores_primary_buffer() -> None:
    emu = TerminalEmulator(cols=40, rows=10)
    emu.feed(b"primary line\r\n")
    emu.feed(b"\x1b[?1049h")
    emu.feed(b"inside vim")
    assert "inside vim" in emu.plain_text()

    emu.feed(b"\x1b[?1049l")
    assert "primary line" in emu.plain_text()
    assert "inside vim" not in emu.plain_text()


def test_emulator_scrollback_bounds_and_navigation() -> None:
    emu = TerminalEmulator(cols=40, rows=5, history=100)
    for i in range(25):
        emu.feed(f"line-{i:02d}\r\n".encode("ascii"))

    assert emu.max_scroll_offset > 0
    assert emu.scroll_offset == 0
    assert emu.cursor.visible is True

    emu.scroll_by(5)
    assert emu.scroll_offset == 5
    assert emu.cursor.visible is False
    scrolled_text = emu.plain_text()
    assert "line-24" not in scrolled_text

    emu.scroll_to_bottom()
    assert emu.scroll_offset == 0
    assert emu.cursor.visible is True


def test_emulator_decckm_and_selection_extraction() -> None:
    emu = TerminalEmulator(cols=30, rows=6)
    assert emu.application_cursor_keys is False
    emu.feed(b"\x1b[?1h")
    assert emu.application_cursor_keys is True
    emu.feed(b"\x1b[?1l")
    assert emu.application_cursor_keys is False

    emu.feed(b"alpha beta\r\ngamma delta")
    selected = emu.get_text_in_range(0, 6, 1, 5)
    assert selected == "beta\ngamma"

    # Reversed endpoints produce the same selection.
    assert emu.get_text_in_range(1, 5, 0, 6) == "beta\ngamma"


def test_emulator_resize_updates_dimensions() -> None:
    emu = TerminalEmulator(cols=80, rows=24)
    assert emu.resize(80, 24) is False
    assert emu.resize(100, 30) is True
    assert (emu.cols, emu.rows) == (100, 30)
