"""Low-overhead QPainter terminal canvas and SSH session tab widget."""

from __future__ import annotations

import math
import threading
from typing import Callable

from PySide6.QtCore import QEvent, QRect, QTimer, Qt, Signal
from PySide6.QtGui import (
    QAction,
    QColor,
    QFont,
    QFontMetricsF,
    QGuiApplication,
    QInputMethodEvent,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QWheelEvent,
)
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPushButton,
    QScrollBar,
    QVBoxLayout,
    QWidget,
)

from pyxterm.core.known_hosts import HostKeyCheckResult, KnownHostsManager
from pyxterm.core.session import SessionConfig
from pyxterm.core.ssh_client import HostKeyDecision, SSHCallbacks, SSHConnection
from pyxterm.terminal.emulator import DEFAULT_BG, DEFAULT_FG, TerminalEmulator, resolve_color
from pyxterm.terminal.keymap import encode_key_event

from .host_key_dialog import HostKeyDialog
from .password_dialog import SecretPromptDialog
from .theme import monospace_font

ConnectionFactory = Callable[[SessionConfig, SSHCallbacks, KnownHostsManager], SSHConnection]

_SELECTION_BG = QColor("#264f78")
_CURSOR_BG = QColor("#d7dae0")
_CURSOR_FG = QColor("#0f1419")


class TerminalCanvas(QWidget):
    """Direct ``QPainter`` renderer for ``TerminalEmulator`` with coalesced repaints."""

    MIN_FONT_SIZE = 6
    MAX_FONT_SIZE = 32

    input_bytes = Signal(bytes)
    grid_resized = Signal(int, int)
    scroll_changed = Signal()
    font_size_changed = Signal(int)

    def __init__(self, emulator: TerminalEmulator, font_size: int = 10, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.emulator = emulator
        self._padding = 6
        self._default_font_size = max(self.MIN_FONT_SIZE, min(self.MAX_FONT_SIZE, font_size))
        self._font_size = self._default_font_size
        self._font = monospace_font(self._font_size)
        self._bold_font = QFont(self._font)
        self._italic_font = QFont(self._font)
        self._bold_italic_font = QFont(self._font)
        self._cell_w = 8
        self._cell_h = 16
        self._ascent = 12.0
        self._rebuild_fonts()

        self._color_cache: dict[str, QColor] = {}
        self._sel_start: tuple[int, int] | None = None
        self._sel_end: tuple[int, int] | None = None
        self._selecting = False

        # Coalesce bursts of SSH output to ~60 FPS to keep CPU usage minimal.
        self._repaint_timer = QTimer(self)
        self._repaint_timer.setSingleShot(True)
        self._repaint_timer.setInterval(16)
        self._repaint_timer.timeout.connect(self.update)

        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, True)
        self.setAttribute(Qt.WidgetAttribute.WA_InputMethodEnabled, True)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._show_context_menu)

    @property
    def cols(self) -> int:
        return self.emulator.cols

    @property
    def rows(self) -> int:
        return self.emulator.rows

    @property
    def font_size(self) -> int:
        """Current terminal font point size."""
        return self._font_size

    def _rebuild_fonts(self) -> None:
        self._font = monospace_font(self._font_size)
        self._bold_font = QFont(self._font)
        self._bold_font.setBold(True)
        self._italic_font = QFont(self._font)
        self._italic_font.setItalic(True)
        self._bold_italic_font = QFont(self._font)
        self._bold_italic_font.setBold(True)
        self._bold_italic_font.setItalic(True)
        self._recompute_metrics()

    def set_font_size(self, size: int) -> int:
        """Update terminal font size (clamped) and resize grid accordingly."""
        clamped = max(self.MIN_FONT_SIZE, min(self.MAX_FONT_SIZE, size))
        if clamped == self._font_size:
            return self._font_size
        self._font_size = clamped
        self._rebuild_fonts()
        self._update_grid_size()
        self.font_size_changed.emit(self._font_size)
        self.update()
        return self._font_size

    def zoom_in(self) -> int:
        """Increase terminal font size by 1 pt."""
        return self.set_font_size(self._font_size + 1)

    def zoom_out(self) -> int:
        """Decrease terminal font size by 1 pt."""
        return self.set_font_size(self._font_size - 1)

    def reset_zoom(self) -> int:
        """Restore terminal font size to the session default."""
        return self.set_font_size(self._default_font_size)

    def _update_grid_size(self) -> None:
        usable_w = max(self._cell_w * 10, self.width() - 2 * self._padding)
        usable_h = max(self._cell_h * 4, self.height() - 2 * self._padding)
        cols = max(10, usable_w // self._cell_w)
        rows = max(4, usable_h // self._cell_h)
        if self.emulator.resize(cols, rows):
            self.grid_resized.emit(cols, rows)
            self.scroll_changed.emit()

    def _recompute_metrics(self) -> None:
        fm = QFontMetricsF(self._font)
        self._cell_w = max(6, int(math.ceil(fm.horizontalAdvance("M"))))
        self._cell_h = max(10, int(math.ceil(fm.height())))
        self._ascent = fm.ascent()

    def _qcolor(self, color_name: str, *, is_foreground: bool) -> QColor:
        hex_code = resolve_color(color_name, is_foreground=is_foreground)
        cached = self._color_cache.get(hex_code)
        if cached is None:
            cached = QColor(hex_code)
            self._color_cache[hex_code] = cached
        return cached

    def schedule_repaint(self) -> None:
        """Schedule a coalesced repaint on the next frame tick."""
        if not self._repaint_timer.isActive():
            self._repaint_timer.start()

    def clear_selection(self) -> None:
        """Clear any active mouse text selection."""
        if self._sel_start is not None or self._sel_end is not None:
            self._sel_start = None
            self._sel_end = None
            self.update()

    def has_selection(self) -> bool:
        """Return ``True`` when a non-empty character range is selected."""
        return (
            self._sel_start is not None
            and self._sel_end is not None
            and self._sel_start != self._sel_end
        )

    def selected_text(self) -> str:
        """Return currently selected text, or an empty string."""
        if not self.has_selection() or self._sel_start is None or self._sel_end is None:
            return ""
        return self.emulator.get_text_in_range(
            self._sel_start[0],
            self._sel_start[1],
            self._sel_end[0],
            self._sel_end[1],
        )

    def copy_selection(self) -> bool:
        """Copy selected text to the system clipboard. Returns ``True`` if copied."""
        text = self.selected_text()
        if not text:
            return False
        clipboard = QGuiApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(text)
        return True

    def paste_clipboard(self) -> None:
        """Send clipboard text to the terminal input stream."""
        clipboard = QGuiApplication.clipboard()
        if clipboard is None:
            return
        text = clipboard.text()
        if not text:
            return
        normalized = text.replace("\r\n", "\r").replace("\n", "\r")
        self.emulator.scroll_to_bottom()
        self.scroll_changed.emit()
        self.input_bytes.emit(normalized.encode("utf-8"))

    def event(self, ev: QEvent) -> bool:
        # Prevent Qt from hijacking Tab / Shift+Tab for focus navigation.
        if ev.type() == QEvent.Type.KeyPress:
            key_ev = ev  # type: ignore[assignment]
            if isinstance(key_ev, QKeyEvent) and key_ev.key() in (
                int(Qt.Key.Key_Tab),
                int(Qt.Key.Key_Backtab),
            ):
                self.keyPressEvent(key_ev)
                return True
        return super().event(ev)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._update_grid_size()
        self.update()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        key = event.key()
        mods = event.modifiers()
        ctrl_shift = (
            bool(mods & Qt.KeyboardModifier.ControlModifier)
            and bool(mods & Qt.KeyboardModifier.ShiftModifier)
        )

        if ctrl_shift and key == int(Qt.Key.Key_C):
            self.copy_selection()
            event.accept()
            return

        if ctrl_shift and key == int(Qt.Key.Key_V):
            self.paste_clipboard()
            event.accept()
            return

        if (
            mods == Qt.KeyboardModifier.ShiftModifier
            and key in (int(Qt.Key.Key_PageUp), int(Qt.Key.Key_PageDown))
        ):
            step = max(1, self.emulator.rows - 2)
            delta = step if key == int(Qt.Key.Key_PageUp) else -step
            self.emulator.scroll_by(delta)
            self.scroll_changed.emit()
            self.update()
            event.accept()
            return

        if (
            mods & Qt.KeyboardModifier.ControlModifier
            and not (mods & Qt.KeyboardModifier.AltModifier)
        ):
            if key in (int(Qt.Key.Key_Plus), int(Qt.Key.Key_Equal)):
                self.zoom_in()
                event.accept()
                return
            if key == int(Qt.Key.Key_Minus):
                self.zoom_out()
                event.accept()
                return
            if key == int(Qt.Key.Key_0):
                self.reset_zoom()
                event.accept()
                return

        if (
            mods == Qt.KeyboardModifier.ControlModifier
            and key == int(Qt.Key.Key_C)
            and self.has_selection()
            and not self._is_connected_parent()
        ):
            self.copy_selection()
            event.accept()
            return

        payload = encode_key_event(
            key,
            mods,
            event.text(),
            app_cursor=self.emulator.application_cursor_keys,
        )
        if payload:
            self.clear_selection()
            self.emulator.scroll_to_bottom()
            self.scroll_changed.emit()
            self.input_bytes.emit(payload)
            event.accept()
            return

        super().keyPressEvent(event)

    def inputMethodEvent(self, event: QInputMethodEvent) -> None:
        commit = event.commitString()
        if commit:
            self.clear_selection()
            self.emulator.scroll_to_bottom()
            self.scroll_changed.emit()
            self.input_bytes.emit(commit.encode("utf-8"))
        event.accept()

    def wheelEvent(self, event: QWheelEvent) -> None:
        delta_y = event.angleDelta().y()
        if delta_y != 0:
            if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
                if delta_y > 0:
                    self.zoom_in()
                else:
                    self.zoom_out()
                event.accept()
                return
            lines = 3 if delta_y > 0 else -3
            self.emulator.scroll_by(lines)
            self.scroll_changed.emit()
            self.update()
            event.accept()
            return
        super().wheelEvent(event)

    def _cell_from_pos(self, x: float, y: float) -> tuple[int, int]:
        col = int((x - self._padding) // self._cell_w)
        row = int((y - self._padding) // self._cell_h)
        col = max(0, min(col, self.emulator.cols))
        row = max(0, min(row, self.emulator.rows - 1))
        return row, col

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.setFocus()
            pos = event.position()
            cell = self._cell_from_pos(pos.x(), pos.y())
            self._sel_start = cell
            self._sel_end = cell
            self._selecting = True
            self.update()
            event.accept()
            return
        if event.button() == Qt.MouseButton.MiddleButton:
            self.setFocus()
            self.paste_clipboard()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._selecting and (event.buttons() & Qt.MouseButton.LeftButton):
            pos = event.position()
            self._sel_end = self._cell_from_pos(pos.x(), pos.y())
            self.update()
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self._selecting:
            pos = event.position()
            self._sel_end = self._cell_from_pos(pos.x(), pos.y())
            self._selecting = False
            self.update()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def _normalized_selection(self) -> tuple[tuple[int, int], tuple[int, int]] | None:
        if not self.has_selection() or self._sel_start is None or self._sel_end is None:
            return None
        if self._sel_start <= self._sel_end:
            return self._sel_start, self._sel_end
        return self._sel_end, self._sel_start

    def _is_cell_selected(
        self,
        row: int,
        col: int,
        sel: tuple[tuple[int, int], tuple[int, int]] | None,
    ) -> bool:
        if sel is None:
            return False
        (sr, sc), (er, ec) = sel
        if row < sr or row > er:
            return False
        if sr == er:
            return sc <= col < ec
        if row == sr:
            return col >= sc
        if row == er:
            return col < ec
        return True

    def _is_connected_parent(self) -> bool:
        parent = self.parent()
        return bool(getattr(parent, "is_connected", False))

    def _show_context_menu(self, pos) -> None:
        menu = QMenu(self)
        copy_action = QAction("Copy (Ctrl+Shift+C)", menu)
        copy_action.setEnabled(self.has_selection())
        copy_action.triggered.connect(self.copy_selection)
        menu.addAction(copy_action)

        paste_action = QAction("Paste (Ctrl+Shift+V)", menu)
        paste_action.triggered.connect(self.paste_clipboard)
        menu.addAction(paste_action)

        menu.addSeparator()
        clear_action = QAction("Clear Scrollback", menu)
        clear_action.triggered.connect(self._clear_screen)
        menu.addAction(clear_action)

        menu.exec(self.mapToGlobal(pos))

    def _clear_screen(self) -> None:
        self.emulator.reset()
        self.clear_selection()
        self.scroll_changed.emit()
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        default_bg = self._qcolor("default", is_foreground=False)
        painter.fillRect(self.rect(), default_bg)

        rows = self.emulator.visible_rows()
        cols = self.emulator.cols
        default_char = self.emulator.default_char
        selection = self._normalized_selection()
        cursor = self.emulator.cursor
        has_focus = self.hasFocus()

        pad = self._padding
        cw = self._cell_w
        ch = self._cell_h

        for r, row_map in enumerate(rows):
            y = pad + r * ch
            c = 0
            while c < cols:
                cell = row_map.get(c, default_char)
                selected = self._is_cell_selected(r, c, selection)
                style = (
                    cell.fg,
                    cell.bg,
                    cell.bold,
                    cell.italics,
                    cell.underscore,
                    cell.reverse,
                    selected,
                )

                run_chars = [cell.data or " "]
                run_end = c + 1
                while run_end < cols:
                    nxt = row_map.get(run_end, default_char)
                    nxt_sel = self._is_cell_selected(r, run_end, selection)
                    nxt_style = (
                        nxt.fg,
                        nxt.bg,
                        nxt.bold,
                        nxt.italics,
                        nxt.underscore,
                        nxt.reverse,
                        nxt_sel,
                    )
                    if nxt_style != style:
                        break
                    run_chars.append(nxt.data or " ")
                    run_end += 1

                fg_name, bg_name, bold, italics, underscore, reverse, is_sel = style
                if reverse:
                    fg_color = self._qcolor(bg_name if bg_name != "default" else DEFAULT_BG, is_foreground=False)
                    bg_color = self._qcolor(fg_name if fg_name != "default" else DEFAULT_FG, is_foreground=True)
                else:
                    fg_color = self._qcolor(fg_name, is_foreground=True)
                    bg_color = self._qcolor(bg_name, is_foreground=False)

                if is_sel:
                    bg_color = _SELECTION_BG

                run_x = pad + c * cw
                run_w = (run_end - c) * cw

                if bg_color != default_bg:
                    painter.fillRect(QRect(run_x, y, run_w, ch), bg_color)

                text = "".join(run_chars)
                if text.strip():
                    if bold and italics:
                        painter.setFont(self._bold_italic_font)
                    elif bold:
                        painter.setFont(self._bold_font)
                    elif italics:
                        painter.setFont(self._italic_font)
                    else:
                        painter.setFont(self._font)
                    painter.setPen(fg_color)
                    painter.drawText(run_x, int(y + self._ascent), text)

                if underscore:
                    painter.setPen(fg_color)
                    underline_y = y + ch - 2
                    painter.drawLine(run_x, underline_y, run_x + run_w - 1, underline_y)

                c = run_end

        if cursor.visible and 0 <= cursor.row < len(rows) and 0 <= cursor.col < cols:
            cx = pad + cursor.col * cw
            cy = pad + cursor.row * ch
            if has_focus:
                painter.fillRect(QRect(cx, cy, cw, ch), _CURSOR_BG)
                cell = rows[cursor.row].get(cursor.col, default_char)
                ch_text = cell.data or " "
                if ch_text.strip():
                    painter.setFont(self._font)
                    painter.setPen(_CURSOR_FG)
                    painter.drawText(cx, int(cy + self._ascent), ch_text)
            else:
                painter.setPen(_CURSOR_BG)
                painter.drawRect(QRect(cx, cy, cw - 1, ch - 1))


class TerminalWidget(QWidget):
    """Complete SSH terminal tab combining canvas, scrollbar, status banner, and SSH transport."""

    status_changed = Signal(str)
    title_changed = Signal(str)
    grid_changed = Signal(int, int)
    font_size_changed = Signal(int)

    _data_received = Signal(bytes)
    _connected_signal = Signal()
    _disconnected_signal = Signal(object)
    _error_signal = Signal(str)
    _host_key_prompt_signal = Signal(object, object, object)
    _secret_prompt_signal = Signal(str, str, object, object)

    def __init__(
        self,
        session: SessionConfig,
        known_hosts: KnownHostsManager | None = None,
        connection_factory: ConnectionFactory | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.session = session
        self.known_hosts = known_hosts or KnownHostsManager()
        self._connection_factory = connection_factory or self._default_connection_factory
        self._connection: SSHConnection | None = None
        self._state = "idle"
        self._closing = False

        self.emulator = TerminalEmulator(
            cols=80,
            rows=24,
            history=session.scrollback_lines,
        )

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self.banner = QFrame(self)
        self.banner.setStyleSheet(
            "QFrame { background-color: #21262d; border-bottom: 1px solid #30363d; padding: 4px 8px; }"
        )
        banner_layout = QHBoxLayout(self.banner)
        banner_layout.setContentsMargins(8, 4, 8, 4)
        self.banner_label = QLabel("", self.banner)
        self.banner_label.setStyleSheet("color: #f0883e; border: none;")
        banner_layout.addWidget(self.banner_label, 1)

        self.reconnect_btn = QPushButton("Reconnect", self.banner)
        self.reconnect_btn.setObjectName("primaryButton")
        self.reconnect_btn.clicked.connect(self.connect_ssh)
        banner_layout.addWidget(self.reconnect_btn)
        self.banner.setVisible(False)
        root.addWidget(self.banner)

        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)

        self.canvas = TerminalCanvas(self.emulator, font_size=session.font_size, parent=self)
        self.scrollbar = QScrollBar(Qt.Orientation.Vertical, self)
        self.scrollbar.setMinimum(0)
        self.scrollbar.setMaximum(0)
        self.scrollbar.valueChanged.connect(self._on_scrollbar_moved)

        body.addWidget(self.canvas, 1)
        body.addWidget(self.scrollbar)
        root.addLayout(body, 1)

        self.canvas.input_bytes.connect(self._send_to_ssh)
        self.canvas.grid_resized.connect(self._on_grid_resized)
        self.canvas.scroll_changed.connect(self._sync_scrollbar)
        self.canvas.font_size_changed.connect(self.font_size_changed.emit)

        self._data_received.connect(self._on_data_received, Qt.ConnectionType.QueuedConnection)
        self._connected_signal.connect(self._on_connected, Qt.ConnectionType.QueuedConnection)
        self._disconnected_signal.connect(self._on_disconnected, Qt.ConnectionType.QueuedConnection)
        self._error_signal.connect(self._on_error, Qt.ConnectionType.QueuedConnection)
        self._host_key_prompt_signal.connect(
            self._handle_host_key_prompt, Qt.ConnectionType.QueuedConnection
        )
        self._secret_prompt_signal.connect(
            self._handle_secret_prompt, Qt.ConnectionType.QueuedConnection
        )

    @staticmethod
    def _default_connection_factory(
        session: SessionConfig,
        callbacks: SSHCallbacks,
        known_hosts: KnownHostsManager,
    ) -> SSHConnection:
        return SSHConnection(session=session, callbacks=callbacks, known_hosts=known_hosts)

    @property
    def is_connected(self) -> bool:
        return self._state == "connected"

    @property
    def connection_state(self) -> str:
        return self._state

    @property
    def font_size(self) -> int:
        return self.canvas.font_size

    def zoom_in(self) -> int:
        return self.canvas.zoom_in()

    def zoom_out(self) -> int:
        return self.canvas.zoom_out()

    def reset_zoom(self) -> int:
        return self.canvas.reset_zoom()

    def connect_ssh(self) -> None:
        """Start (or restart) the SSH connection for this terminal tab."""
        self.disconnect_ssh()
        self._closing = False
        self.banner.setVisible(False)
        self._set_state("connecting")
        self.emulator.feed_text(f"Connecting to {self.session.display_target}...\r\n")
        self.canvas.schedule_repaint()

        callbacks = SSHCallbacks(
            on_data=self._data_received.emit,
            on_connected=self._connected_signal.emit,
            on_disconnected=self._disconnected_signal.emit,
            on_error=self._error_signal.emit,
            verify_host_key=self._prompt_host_key_from_worker,
            request_secret=self._prompt_secret_from_worker,
        )
        conn = self._connection_factory(self.session, callbacks, self.known_hosts)
        self._connection = conn
        conn.start(cols=self.canvas.cols, rows=self.canvas.rows)
        self.canvas.setFocus()

    def disconnect_ssh(self) -> None:
        """Close the active SSH connection if open."""
        conn = self._connection
        if conn is not None:
            conn.close()
            self._connection = None

    def close_session(self) -> None:
        """Terminate connection and release resources before closing the tab."""
        self._closing = True
        self.disconnect_ssh()

    def _set_state(self, state: str) -> None:
        self._state = state
        self.status_changed.emit(state)

    def _send_to_ssh(self, data: bytes) -> None:
        if self._connection is not None and self.is_connected:
            self._connection.send(data)

    def _on_grid_resized(self, cols: int, rows: int) -> None:
        if self._connection is not None and self.is_connected:
            self._connection.resize(cols, rows)
        self.grid_changed.emit(cols, rows)

    def _on_data_received(self, chunk: bytes) -> None:
        self.emulator.feed(chunk)
        self._sync_scrollbar()
        self.canvas.schedule_repaint()
        if self.emulator.title:
            self.title_changed.emit(self.emulator.title)

    def _on_connected(self) -> None:
        self._set_state("connected")
        self.banner.setVisible(False)
        if self._connection is not None:
            self._connection.resize(self.canvas.cols, self.canvas.rows)
        self.canvas.setFocus()

    def _on_error(self, message: str) -> None:
        self.emulator.feed_text(f"\r\n[SSH Error] {message}\r\n")
        self._sync_scrollbar()
        self.canvas.schedule_repaint()

    def _on_disconnected(self, reason: str | None) -> None:
        if self._closing:
            return
        self._set_state("disconnected")
        detail = reason or "Session closed."
        self.emulator.feed_text(f"\r\n[{detail}]\r\n")
        self.banner_label.setText(f"Disconnected: {detail}")
        self.banner.setVisible(True)
        self._sync_scrollbar()
        self.canvas.schedule_repaint()

    def _sync_scrollbar(self) -> None:
        max_off = self.emulator.max_scroll_offset
        self.scrollbar.blockSignals(True)
        self.scrollbar.setMaximum(max_off)
        self.scrollbar.setPageStep(self.emulator.rows)
        # Qt scrollbar: 0 = top (oldest history), max_off = bottom (live).
        self.scrollbar.setValue(max_off - self.emulator.scroll_offset)
        self.scrollbar.blockSignals(False)

    def _on_scrollbar_moved(self, value: int) -> None:
        max_off = self.emulator.max_scroll_offset
        self.emulator.scroll_to(max_off - value)
        self.canvas.update()

    def _prompt_host_key_from_worker(self, check: HostKeyCheckResult) -> HostKeyDecision:
        done = threading.Event()
        result: list[HostKeyDecision] = [HostKeyDecision.REJECT]
        self._host_key_prompt_signal.emit(check, result, done)
        done.wait()
        return result[0]

    def _handle_host_key_prompt(
        self,
        check: HostKeyCheckResult,
        result: list[HostKeyDecision],
        done: threading.Event,
    ) -> None:
        try:
            if not self._closing:
                dialog = HostKeyDialog(check, parent=self)
                dialog.exec()
                result[0] = dialog.decision
        finally:
            done.set()

    def _prompt_secret_from_worker(self, title: str, prompt: str) -> str | None:
        done = threading.Event()
        result: list[str | None] = [None]
        self._secret_prompt_signal.emit(title, prompt, result, done)
        done.wait()
        return result[0]

    def _handle_secret_prompt(
        self,
        title: str,
        prompt: str,
        result: list[str | None],
        done: threading.Event,
    ) -> None:
        try:
            if not self._closing:
                dialog = SecretPromptDialog(title, prompt, parent=self)
                if dialog.exec() == SecretPromptDialog.DialogCode.Accepted:
                    result[0] = dialog.secret()
        finally:
            done.set()
