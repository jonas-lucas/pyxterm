"""VT100/xterm terminal screen buffer wrapper backed by ``pyte``."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass

import pyte
from pyte import modes as pyte_modes
from pyte.screens import Char, StaticDefaultDict

# Private DECCKM mode (Application Cursor Keys): ?1 -> 1 << 5 in pyte.
_DECCKM_MODE = 1 << 5
_ALT_SCREEN_PRIVATE_MODES = frozenset({47, 1047, 1049})


class _AltAwareHistoryScreen(pyte.HistoryScreen):
    """``HistoryScreen`` extended with xterm alternate screen buffer (?1049/?1047/?47)."""

    def __init__(self, columns: int, lines: int, history: int = 2000) -> None:
        super().__init__(columns, lines, history=history)
        self._in_alt_screen = False
        self._saved_primary_buffer: defaultdict | None = None
        self._saved_primary_cursor: tuple[int, int] | None = None

    def set_mode(self, *modes: int, **kwargs) -> None:
        if kwargs.get("private") and any(m in _ALT_SCREEN_PRIVATE_MODES for m in modes):
            if not self._in_alt_screen:
                self._saved_primary_buffer = self.buffer
                self._saved_primary_cursor = (self.cursor.x, self.cursor.y)
                self.buffer = defaultdict(lambda: StaticDefaultDict(self.default_char))
                self._in_alt_screen = True
                self.erase_in_display(2)
                self.cursor_position()
        super().set_mode(*modes, **kwargs)

    def reset_mode(self, *modes: int, **kwargs) -> None:
        super().reset_mode(*modes, **kwargs)
        if kwargs.get("private") and any(m in _ALT_SCREEN_PRIVATE_MODES for m in modes):
            if self._in_alt_screen and self._saved_primary_buffer is not None:
                self.buffer = self._saved_primary_buffer
                self._saved_primary_buffer = None
                if self._saved_primary_cursor is not None:
                    cx, cy = self._saved_primary_cursor
                    self.cursor.x = min(cx, self.columns - 1)
                    self.cursor.y = min(cy, self.lines - 1)
                    self._saved_primary_cursor = None
                self._in_alt_screen = False
                self.dirty.update(range(self.lines))

    def index(self) -> None:
        if self._in_alt_screen:
            # Avoid pushing full-screen TUI scrolling into primary scrollback history.
            pyte.Screen.index(self)
        else:
            super().index()

DEFAULT_FG = "#e2e8f0"
DEFAULT_BG = "#0f1419"

DEFAULT_PALETTE: dict[str, str] = {
    "black": "#1e242b",
    "red": "#e06c75",
    "green": "#98c379",
    "brown": "#e5c07b",
    "yellow": "#e5c07b",
    "blue": "#61afef",
    "magenta": "#c678dd",
    "cyan": "#56b6c2",
    "white": "#d7dae0",
    "brightblack": "#5c6370",
    "brightred": "#ff7b86",
    "brightgreen": "#a9dc76",
    "brightbrown": "#ffd866",
    "brightyellow": "#ffd866",
    "brightblue": "#78bce8",
    "brightmagenta": "#e08ef7",
    "brightcyan": "#6ce0ee",
    "brightwhite": "#ffffff",
}


@dataclass(frozen=True, slots=True)
class CursorState:
    """Snapshot of the terminal cursor position and visibility."""

    row: int
    col: int
    visible: bool


def resolve_color(color_name: str, *, is_foreground: bool) -> str:
    """Translate a ``pyte`` color token into a ``#RRGGBB`` hex color string."""
    if not color_name or color_name == "default":
        return DEFAULT_FG if is_foreground else DEFAULT_BG
    mapped = DEFAULT_PALETTE.get(color_name)
    if mapped is not None:
        return mapped
    if len(color_name) == 6:
        try:
            int(color_name, 16)
            return f"#{color_name}"
        except ValueError:
            pass
    return DEFAULT_FG if is_foreground else DEFAULT_BG


class TerminalEmulator:
    """Lightweight VT100/xterm terminal emulator with bounded scrollback."""

    def __init__(self, cols: int = 80, rows: int = 24, history: int = 2000) -> None:
        self._cols = max(10, cols)
        self._rows = max(4, rows)
        self._history_limit = max(100, history)
        self._screen = _AltAwareHistoryScreen(self._cols, self._rows, history=self._history_limit)
        self._stream = pyte.ByteStream(self._screen)
        self._scroll_offset = 0

    @property
    def cols(self) -> int:
        """Current terminal width in character columns."""
        return self._cols

    @property
    def rows(self) -> int:
        """Current terminal height in character rows."""
        return self._rows

    @property
    def scroll_offset(self) -> int:
        """Number of lines scrolled up into history (0 means live bottom)."""
        return self._scroll_offset

    @property
    def max_scroll_offset(self) -> int:
        """Maximum available scrollback lines currently buffered."""
        return len(self._screen.history.top)

    @property
    def application_cursor_keys(self) -> bool:
        """Return ``True`` when DECCKM application cursor mode is enabled."""
        return _DECCKM_MODE in self._screen.mode

    @property
    def title(self) -> str:
        """Current window title set via OSC escape sequences, if any."""
        return self._screen.title or ""

    @property
    def cursor(self) -> CursorState:
        """Return cursor position and visibility (hidden while scrolled up)."""
        visible = (
            self._scroll_offset == 0
            and not self._screen.cursor.hidden
            and pyte_modes.DECTCEM in self._screen.mode
        )
        return CursorState(
            row=self._screen.cursor.y,
            col=self._screen.cursor.x,
            visible=visible,
        )

    @property
    def default_char(self) -> Char:
        """Return the screen's blank default cell template."""
        return self._screen.default_char

    def feed(self, data: bytes) -> None:
        """Feed raw SSH byte stream into the terminal emulator."""
        if not data:
            return
        self._stream.feed(data)
        self._scroll_offset = min(self._scroll_offset, self.max_scroll_offset)

    def feed_text(self, text: str) -> None:
        """Convenience helper to write local UTF-8 status lines into the screen."""
        if not text:
            return
        self.feed(text.encode("utf-8", errors="replace"))

    def resize(self, cols: int, rows: int) -> bool:
        """Resize the terminal grid; returns ``True`` if dimensions changed."""
        cols = max(10, cols)
        rows = max(4, rows)
        if cols == self._cols and rows == self._rows:
            return False
        self._cols = cols
        self._rows = rows
        self._screen.resize(lines=rows, columns=cols)
        self._scroll_offset = min(self._scroll_offset, self.max_scroll_offset)
        return True

    def scroll_by(self, delta: int) -> int:
        """Adjust scrollback offset (positive = scroll up, negative = scroll down)."""
        return self.scroll_to(self._scroll_offset + delta)

    def scroll_to(self, offset: int) -> int:
        """Set scrollback offset clamped to ``[0, max_scroll_offset]``."""
        clamped = max(0, min(offset, self.max_scroll_offset))
        self._scroll_offset = clamped
        return clamped

    def scroll_to_bottom(self) -> None:
        """Return viewport to the live bottom row."""
        self._scroll_offset = 0

    def reset(self) -> None:
        """Clear screen, scrollback history, and reset terminal modes."""
        self._screen = _AltAwareHistoryScreen(self._cols, self._rows, history=self._history_limit)
        self._stream = pyte.ByteStream(self._screen)
        self._scroll_offset = 0

    def visible_rows(self) -> list[Mapping[int, Char]]:
        """Return the list of ``rows`` line mappings currently visible in the viewport."""
        buffer = self._screen.buffer
        if self._scroll_offset == 0:
            return [buffer[r] for r in range(self._rows)]

        history_top = self._screen.history.top
        history_len = len(history_top)
        start_idx = max(0, history_len - self._scroll_offset)
        result: list[Mapping[int, Char]] = []

        # Avoid copying the entire deque when only a window of rows is needed.
        hist_slice_end = min(history_len, start_idx + self._rows)
        for idx in range(start_idx, hist_slice_end):
            result.append(history_top[idx])

        remaining = self._rows - len(result)
        for r in range(remaining):
            result.append(buffer[r])
        return result

    def row_text(self, row_map: Mapping[int, Char]) -> str:
        """Extract trimmed text from a single row mapping."""
        if not row_map:
            return ""
        chars = [row_map[c].data if c in row_map else " " for c in range(self._cols)]
        return "".join(chars).rstrip()

    def get_text_in_range(
        self,
        start_row: int,
        start_col: int,
        end_row: int,
        end_col: int,
    ) -> str:
        """Extract selected text from visible rows using inclusive-start, exclusive-end cols."""
        rows = self.visible_rows()
        if not rows:
            return ""

        if (start_row, start_col) > (end_row, end_col):
            start_row, start_col, end_row, end_col = end_row, end_col, start_row, start_col

        start_row = max(0, min(start_row, len(rows) - 1))
        end_row = max(0, min(end_row, len(rows) - 1))
        start_col = max(0, min(start_col, self._cols))
        end_col = max(0, min(end_col, self._cols))

        lines: list[str] = []
        for r in range(start_row, end_row + 1):
            row_map = rows[r]
            c_from = start_col if r == start_row else 0
            c_to = end_col if r == end_row else self._cols
            segment = "".join(row_map[c].data if c in row_map else " " for c in range(c_from, c_to))
            if r < end_row:
                lines.append(segment.rstrip())
            else:
                lines.append(segment.rstrip() if end_col >= self._cols else segment)
        return "\n".join(lines)

    def plain_text(self) -> str:
        """Return visible screen lines joined by newlines (trailing blank lines trimmed)."""
        lines = [self.row_text(row_map) for row_map in self.visible_rows()]
        while lines and not lines[-1]:
            lines.pop()
        return "\n".join(lines)
