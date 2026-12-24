"""VNC remote desktop viewer widget for PyXTerm."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QImage, QKeyEvent, QMouseEvent, QPainter
from PySide6.QtWidgets import QInputDialog, QLineEdit, QVBoxLayout, QWidget

from pyxterm.core.session import SessionConfig
from pyxterm.core.vnc_client import VNCCallbacks, VNCConnection, VNCConnectionError

VNCConnectionFactory = Callable[[SessionConfig, VNCCallbacks], VNCConnection]

_QT_KEY_TO_RFB_KEYSYM: dict[int, int] = {
    Qt.Key.Key_Backspace: 0xFF08,
    Qt.Key.Key_Tab: 0xFF09,
    Qt.Key.Key_Return: 0xFF0D,
    Qt.Key.Key_Escape: 0xFF1B,
    Qt.Key.Key_Delete: 0xFFFF,
    Qt.Key.Key_Home: 0xFF50,
    Qt.Key.Key_Left: 0xFF51,
    Qt.Key.Key_Up: 0xFF52,
    Qt.Key.Key_Right: 0xFF53,
    Qt.Key.Key_Down: 0xFF54,
    Qt.Key.Key_PageUp: 0xFF55,
    Qt.Key.Key_PageDown: 0xFF56,
    Qt.Key.Key_End: 0xFF57,
    Qt.Key.Key_Insert: 0xFF63,
    Qt.Key.Key_Enter: 0xFF8D,
    Qt.Key.Key_Shift: 0xFFE1,
    Qt.Key.Key_Control: 0xFFE3,
    Qt.Key.Key_Alt: 0xFFE9,
    Qt.Key.Key_Meta: 0xFFEB,
    Qt.Key.Key_F1: 0xFFBE,
    Qt.Key.Key_F2: 0xFFBF,
    Qt.Key.Key_F3: 0xFFC0,
    Qt.Key.Key_F4: 0xFFC1,
    Qt.Key.Key_F5: 0xFFC2,
    Qt.Key.Key_F6: 0xFFC3,
    Qt.Key.Key_F7: 0xFFC4,
    Qt.Key.Key_F8: 0xFFC5,
    Qt.Key.Key_F9: 0xFFC6,
    Qt.Key.Key_F10: 0xFFC7,
    Qt.Key.Key_F11: 0xFFC8,
    Qt.Key.Key_F12: 0xFFC9,
}


def qt_key_to_keysym(key: int, text: str) -> int | None:
    """Translate a Qt key code and text to an X11/RFB keysym."""
    mapped = _QT_KEY_TO_RFB_KEYSYM.get(key)
    if mapped is not None:
        return mapped
    if text:
        code = ord(text[0])
        if code >= 0x20 and code != 0x7F:
            return code
    return None


class VNCWidget(QWidget):
    """Interactive VNC framebuffer viewer tab."""

    state_changed = Signal(str)
    title_changed = Signal(str)

    _fb_updated = Signal(int, int, int, int, bytes)
    _connected_sig = Signal(int, int, str)
    _disconnected_sig = Signal(str)
    _error_sig = Signal(str)

    def __init__(
        self,
        session: SessionConfig,
        *,
        connection_factory: VNCConnectionFactory | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.session = session
        self._connection_factory = connection_factory
        self._connection: VNCConnection | None = None
        self._image: QImage | None = None
        self._state = "Disconnected"
        self._button_mask = 0

        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        self._fb_updated.connect(self._on_framebuffer_slot)
        self._connected_sig.connect(self._on_connected_slot)
        self._disconnected_sig.connect(self._on_disconnected_slot)
        self._error_sig.connect(self._on_error_slot)

    @property
    def state(self) -> str:
        """Return current connection state string."""
        return self._state

    def _set_state(self, state: str) -> None:
        self._state = state
        self.state_changed.emit(state)

    def start(self) -> None:
        """Initiate the VNC connection."""
        self.disconnect_session()
        self._set_state("Connecting...")

        callbacks = VNCCallbacks(
            on_connected=lambda w, h, name: self._connected_sig.emit(w, h, name),
            on_framebuffer=lambda x, y, w, h, data: self._fb_updated.emit(x, y, w, h, data),
            on_disconnected=lambda reason: self._disconnected_sig.emit(reason),
            on_error=lambda msg: self._error_sig.emit(msg),
            request_password=self._prompt_password,
        )

        if self._connection_factory is not None:
            conn = self._connection_factory(self.session, callbacks)
        else:
            conn = VNCConnection(self.session.host, self.session.port, callbacks=callbacks)

        self._connection = conn
        try:
            conn.connect()
        except VNCConnectionError as exc:
            self._set_state(f"Error: {exc}")
            self._connection = None

    def reconnect(self) -> None:
        """Reconnect the VNC session."""
        self.start()

    def disconnect_session(self) -> None:
        """Close the active VNC connection if open."""
        if self._connection is not None:
            self._connection.close()
            self._connection = None
        self._set_state("Disconnected")

    def close_session(self) -> None:
        """Cleanly tear down the VNC session on tab close."""
        self.disconnect_session()

    def _prompt_password(self, target: str) -> str | None:
        text, ok = QInputDialog.getText(
            self,
            "VNC Authentication",
            f"Password for {target}:",
            QLineEdit.EchoMode.Password,
        )
        return text if ok else None

    def _on_connected_slot(self, width: int, height: int, desktop_name: str) -> None:
        if width > 0 and height > 0:
            self._image = QImage(width, height, QImage.Format.Format_RGB32)
            self._image.fill(Qt.GlobalColor.black)
        self._set_state(f"Connected ({width}x{height})")
        if desktop_name:
            self.title_changed.emit(f"{self.session.name} — {desktop_name}")
        self.update()

    def _on_framebuffer_slot(self, x: int, y: int, w: int, h: int, data: bytes) -> None:
        if self._image is None or w <= 0 or h <= 0:
            return
        expected = w * h * 4
        if len(data) >= expected:
            patch = QImage(data[:expected], w, h, w * 4, QImage.Format.Format_RGB32)
            painter = QPainter(self._image)
            painter.drawImage(x, y, patch)
            painter.end()
            self.update()

    def _on_disconnected_slot(self, reason: str) -> None:
        self._set_state(f"Disconnected: {reason}")

    def _on_error_slot(self, msg: str) -> None:
        self._set_state(f"Error: {msg}")

    def paintEvent(self, event) -> None:  # type: ignore[override]
        painter = QPainter(self)
        painter.fillRect(self.rect(), Qt.GlobalColor.black)
        if self._image is not None and not self._image.isNull():
            scaled = self._image.scaled(
                self.size(),
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            x = (self.width() - scaled.width()) // 2
            y = (self.height() - scaled.height()) // 2
            painter.drawImage(x, y, scaled)
        painter.end()

    def _rendered_rect(self) -> tuple[int, int, int, int]:
        """Return (x, y, width, height) of the aspect-fitted framebuffer in widget coordinates."""
        if self._image is None or self._image.isNull() or self.width() <= 0 or self.height() <= 0:
            return (0, 0, 0, 0)
        scaled_size: QSize = self._image.size().scaled(
            self.size(),
            Qt.AspectRatioMode.KeepAspectRatio,
        )
        x_off = (self.width() - scaled_size.width()) // 2
        y_off = (self.height() - scaled_size.height()) // 2
        return (x_off, y_off, scaled_size.width(), scaled_size.height())

    def _map_pointer(self, event: QMouseEvent) -> tuple[int, int]:
        if self._image is None or self._image.isNull():
            return (0, 0)
        x_off, y_off, scaled_w, scaled_h = self._rendered_rect()
        if scaled_w <= 0 or scaled_h <= 0:
            return (0, 0)
        rel_x = event.position().x() - x_off
        rel_y = event.position().y() - y_off
        img_x = int(rel_x * self._image.width() / scaled_w)
        img_y = int(rel_y * self._image.height() / scaled_h)
        clamped_x = max(0, min(img_x, self._image.width() - 1))
        clamped_y = max(0, min(img_y, self._image.height() - 1))
        return (clamped_x, clamped_y)

    def mousePressEvent(self, event: QMouseEvent) -> None:  # type: ignore[override]
        if event.button() == Qt.MouseButton.LeftButton:
            self._button_mask |= 1
        elif event.button() == Qt.MouseButton.MiddleButton:
            self._button_mask |= 2
        elif event.button() == Qt.MouseButton.RightButton:
            self._button_mask |= 4
        if self._connection is not None:
            x, y = self._map_pointer(event)
            self._connection.send_pointer_event(x, y, self._button_mask)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # type: ignore[override]
        if event.button() == Qt.MouseButton.LeftButton:
            self._button_mask &= ~1
        elif event.button() == Qt.MouseButton.MiddleButton:
            self._button_mask &= ~2
        elif event.button() == Qt.MouseButton.RightButton:
            self._button_mask &= ~4
        if self._connection is not None:
            x, y = self._map_pointer(event)
            self._connection.send_pointer_event(x, y, self._button_mask)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # type: ignore[override]
        if self._connection is not None:
            x, y = self._map_pointer(event)
            self._connection.send_pointer_event(x, y, self._button_mask)

    def keyPressEvent(self, event: QKeyEvent) -> None:  # type: ignore[override]
        if self._connection is not None:
            keysym = qt_key_to_keysym(event.key(), event.text())
            if keysym is not None:
                self._connection.send_key_event(keysym, True)

    def keyReleaseEvent(self, event: QKeyEvent) -> None:  # type: ignore[override]
        if self._connection is not None:
            keysym = qt_key_to_keysym(event.key(), event.text())
            if keysym is not None:
                self._connection.send_key_event(keysym, False)
