"""Crisp, zero-dependency QPainter vector icons inspired by MobaXterm."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap

_ICON_CACHE: dict[tuple[str, int, bool], QIcon] = {}


def _new_canvas(size: int) -> tuple[QPixmap, QPainter]:
    dpr = 2
    pm = QPixmap(size * dpr, size * dpr)
    pm.setDevicePixelRatio(dpr)
    pm.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pm)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    return pm, painter


def _cached(key: tuple[str, int, bool], draw_fn) -> QIcon:
    cached = _ICON_CACHE.get(key)
    if cached is not None:
        return cached
    _, size, dark = key
    pm, painter = _new_canvas(size)
    try:
        draw_fn(painter, float(size), dark)
    finally:
        painter.end()
    icon = QIcon(pm)
    _ICON_CACHE[key] = icon
    return icon


def _draw_app_logo(p: QPainter, s: float, _dark: bool) -> None:
    # Dark terminal tile
    pad = s * 0.08
    rect = QRectF(pad, pad, s - 2 * pad, s - 2 * pad)
    p.setPen(QPen(QColor("#30363d"), max(1.0, s * 0.04)))
    p.setBrush(QColor("#1c2128"))
    p.drawRoundedRect(rect, s * 0.14, s * 0.14)

    # Prompt ">_"
    p.setPen(QPen(QColor("#e6edf3"), max(1.5, s * 0.075), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    p.drawLine(QPointF(s * 0.24, s * 0.28), QPointF(s * 0.38, s * 0.38))
    p.drawLine(QPointF(s * 0.38, s * 0.38), QPointF(s * 0.24, s * 0.48))
    p.drawLine(QPointF(s * 0.43, s * 0.48), QPointF(s * 0.56, s * 0.48))

    # Colorful mosaic accent corner (MobaXterm-inspired)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#e5534b"))
    p.drawRoundedRect(QRectF(s * 0.52, s * 0.54, s * 0.18, s * 0.18), 1.5, 1.5)
    p.setBrush(QColor("#388bfd"))
    p.drawRoundedRect(QRectF(s * 0.70, s * 0.54, s * 0.18, s * 0.18), 1.5, 1.5)
    p.setBrush(QColor("#3fb950"))
    p.drawRoundedRect(QRectF(s * 0.52, s * 0.72, s * 0.18, s * 0.18), 1.5, 1.5)
    p.setBrush(QColor("#d29922"))
    p.drawRoundedRect(QRectF(s * 0.70, s * 0.72, s * 0.18, s * 0.18), 1.5, 1.5)


def _draw_session(p: QPainter, s: float, dark: bool) -> None:
    bezel = QColor("#8b949e" if dark else "#4b5563")
    p.setPen(QPen(bezel, max(1.2, s * 0.06)))
    p.setBrush(QColor("#0f172a"))
    p.drawRoundedRect(QRectF(s * 0.12, s * 0.15, s * 0.76, s * 0.54), s * 0.08, s * 0.08)

    # Stand
    p.drawLine(QPointF(s * 0.50, s * 0.69), QPointF(s * 0.50, s * 0.83))
    p.drawLine(QPointF(s * 0.30, s * 0.84), QPointF(s * 0.70, s * 0.84))

    # Prompt inside monitor
    p.setPen(QPen(QColor("#38bdf8"), max(1.3, s * 0.07), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    p.drawLine(QPointF(s * 0.25, s * 0.32), QPointF(s * 0.37, s * 0.41))
    p.drawLine(QPointF(s * 0.37, s * 0.41), QPointF(s * 0.25, s * 0.50))
    p.setPen(QPen(QColor("#4ade80"), max(1.3, s * 0.07), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    p.drawLine(QPointF(s * 0.44, s * 0.50), QPointF(s * 0.64, s * 0.50))


def _draw_quick_connect(p: QPainter, s: float, dark: bool) -> None:
    # Network hub + lightning bolt
    line_col = QColor("#60a5fa" if dark else "#2563eb")
    p.setPen(QPen(line_col, max(1.3, s * 0.06)))
    p.drawLine(QPointF(s * 0.50, s * 0.24), QPointF(s * 0.24, s * 0.72))
    p.drawLine(QPointF(s * 0.50, s * 0.24), QPointF(s * 0.76, s * 0.72))
    p.drawLine(QPointF(s * 0.24, s * 0.72), QPointF(s * 0.76, s * 0.72))

    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#38bdf8"))
    p.drawEllipse(QPointF(s * 0.50, s * 0.24), s * 0.12, s * 0.12)
    p.setBrush(QColor("#22c55e"))
    p.drawEllipse(QPointF(s * 0.24, s * 0.72), s * 0.11, s * 0.11)
    p.setBrush(QColor("#f59e0b"))
    p.drawEllipse(QPointF(s * 0.76, s * 0.72), s * 0.11, s * 0.11)


def _draw_star(p: QPainter, s: float, _dark: bool) -> None:
    import math

    cx, cy = s * 0.50, s * 0.52
    outer = s * 0.40
    inner = s * 0.18
    path = QPainterPath()
    for i in range(10):
        angle = -math.pi / 2 + i * math.pi / 5
        r = outer if i % 2 == 0 else inner
        pt = QPointF(cx + r * math.cos(angle), cy + r * math.sin(angle))
        if i == 0:
            path.moveTo(pt)
        else:
            path.lineTo(pt)
    path.closeSubpath()
    p.setPen(QPen(QColor("#b45309"), max(1.0, s * 0.05)))
    p.setBrush(QColor("#facc15"))
    p.drawPath(path)


def _draw_reconnect(p: QPainter, s: float, _dark: bool) -> None:
    pen = QPen(QColor("#22c55e"), max(1.6, s * 0.09), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    rect = QRectF(s * 0.18, s * 0.18, s * 0.64, s * 0.64)
    p.drawArc(rect, 35 * 16, 290 * 16)

    # Arrowhead
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#22c55e"))
    arrow = QPainterPath()
    arrow.moveTo(s * 0.80, s * 0.18)
    arrow.lineTo(s * 0.86, s * 0.40)
    arrow.lineTo(s * 0.64, s * 0.36)
    arrow.closeSubpath()
    p.drawPath(arrow)


def _draw_disconnect(p: QPainter, s: float, _dark: bool) -> None:
    p.setPen(QPen(QColor("#f97316"), max(1.6, s * 0.09), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    p.drawLine(QPointF(s * 0.24, s * 0.24), QPointF(s * 0.76, s * 0.76))
    p.drawLine(QPointF(s * 0.76, s * 0.24), QPointF(s * 0.24, s * 0.76))


def _draw_exit(p: QPainter, s: float, _dark: bool) -> None:
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#dc2626"))
    p.drawEllipse(QPointF(s * 0.50, s * 0.50), s * 0.40, s * 0.40)

    pen = QPen(QColor("#ffffff"), max(1.5, s * 0.08), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawArc(QRectF(s * 0.28, s * 0.28, s * 0.44, s * 0.44), 125 * 16, 290 * 16)
    p.drawLine(QPointF(s * 0.50, s * 0.22), QPointF(s * 0.50, s * 0.48))


def _draw_home(p: QPainter, s: float, _dark: bool) -> None:
    roof = QPainterPath()
    roof.moveTo(s * 0.50, s * 0.14)
    roof.lineTo(s * 0.88, s * 0.48)
    roof.lineTo(s * 0.76, s * 0.48)
    roof.lineTo(s * 0.76, s * 0.84)
    roof.lineTo(s * 0.24, s * 0.84)
    roof.lineTo(s * 0.24, s * 0.48)
    roof.lineTo(s * 0.12, s * 0.48)
    roof.closeSubpath()

    p.setPen(QPen(QColor("#9a3412"), max(1.0, s * 0.06)))
    p.setBrush(QColor("#f97316"))
    p.drawPath(roof)
    p.setBrush(QColor("#fef3c7"))
    p.drawRect(QRectF(s * 0.42, s * 0.56, s * 0.16, s * 0.28))


def _draw_folder(p: QPainter, s: float, _dark: bool) -> None:
    tab = QPainterPath()
    tab.moveTo(s * 0.12, s * 0.26)
    tab.lineTo(s * 0.40, s * 0.26)
    tab.lineTo(s * 0.48, s * 0.36)
    tab.lineTo(s * 0.88, s * 0.36)
    tab.lineTo(s * 0.88, s * 0.80)
    tab.lineTo(s * 0.12, s * 0.80)
    tab.closeSubpath()

    p.setPen(QPen(QColor("#b45309"), max(1.0, s * 0.06)))
    p.setBrush(QColor("#fbbf24"))
    p.drawPath(tab)


def _draw_plus_terminal(p: QPainter, s: float, _dark: bool) -> None:
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#16a34a"))
    p.drawEllipse(QPointF(s * 0.50, s * 0.50), s * 0.40, s * 0.40)

    p.setPen(QPen(QColor("#ffffff"), max(1.5, s * 0.11), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    p.drawLine(QPointF(s * 0.50, s * 0.28), QPointF(s * 0.50, s * 0.72))
    p.drawLine(QPointF(s * 0.28, s * 0.50), QPointF(s * 0.72, s * 0.50))


def _draw_zoom(p: QPainter, s: float, dark: bool, *, zoom_in: bool) -> None:
    fg = QColor("#93c5fd" if dark else "#1d4ed8")
    p.setPen(QPen(fg, max(1.4, s * 0.08), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    p.setBrush(QColor(56, 139, 253, 35))
    p.drawEllipse(QPointF(s * 0.42, s * 0.42), s * 0.26, s * 0.26)
    p.drawLine(QPointF(s * 0.61, s * 0.61), QPointF(s * 0.84, s * 0.84))

    p.drawLine(QPointF(s * 0.30, s * 0.42), QPointF(s * 0.54, s * 0.42))
    if zoom_in:
        p.drawLine(QPointF(s * 0.42, s * 0.30), QPointF(s * 0.42, s * 0.54))


def _draw_sidebar_toggle(p: QPainter, s: float, dark: bool) -> None:
    stroke = QColor("#cbd5e1" if dark else "#334155")
    p.setPen(QPen(stroke, max(1.2, s * 0.07)))
    p.setBrush(QColor("#1e293b" if dark else "#e2e8f0"))
    p.drawRoundedRect(QRectF(s * 0.12, s * 0.18, s * 0.76, s * 0.64), s * 0.08, s * 0.08)
    p.setBrush(QColor("#38bdf8" if dark else "#0284c7"))
    p.drawRect(QRectF(s * 0.12, s * 0.18, s * 0.26, s * 0.64))


def _draw_theme(p: QPainter, s: float, dark: bool) -> None:
    stroke = QColor("#e2e8f0" if dark else "#334155")
    p.setPen(QPen(stroke, max(1.2, s * 0.07)))
    p.setBrush(QColor("#facc15" if dark else "#1e293b"))
    p.drawEllipse(QPointF(s * 0.50, s * 0.50), s * 0.34, s * 0.34)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#0f172a" if dark else "#f8fafc"))
    p.drawPie(QRectF(s * 0.16, s * 0.16, s * 0.68, s * 0.68), 90 * 16, 180 * 16)


def _draw_ssh_status(p: QPainter, s: float, dark: bool, state: str) -> None:
    _draw_session(p, s, dark)
    badge_colors = {
        "connected": "#22c55e",
        "connecting": "#f59e0b",
        "disconnected": "#ef4444",
    }
    col = badge_colors.get(state)
    if col:
        p.setPen(QPen(QColor("#0f172a" if dark else "#ffffff"), 1.0))
        p.setBrush(QColor(col))
        p.drawEllipse(QPointF(s * 0.78, s * 0.76), s * 0.16, s * 0.16)


def app_logo_icon(size: int = 64, *, dark: bool = True) -> QIcon:
    return _cached(("app_logo", size, dark), _draw_app_logo)


def session_icon(size: int = 24, *, dark: bool = True) -> QIcon:
    return _cached(("session", size, dark), _draw_session)


def quick_connect_icon(size: int = 24, *, dark: bool = True) -> QIcon:
    return _cached(("quick_connect", size, dark), _draw_quick_connect)


def sessions_star_icon(size: int = 24, *, dark: bool = True) -> QIcon:
    return _cached(("sessions_star", size, dark), _draw_star)


def reconnect_icon(size: int = 24, *, dark: bool = True) -> QIcon:
    return _cached(("reconnect", size, dark), _draw_reconnect)


def disconnect_icon(size: int = 24, *, dark: bool = True) -> QIcon:
    return _cached(("disconnect", size, dark), _draw_disconnect)


def exit_icon(size: int = 24, *, dark: bool = True) -> QIcon:
    return _cached(("exit", size, dark), _draw_exit)


def home_icon(size: int = 16, *, dark: bool = True) -> QIcon:
    return _cached(("home", size, dark), _draw_home)


def folder_icon(size: int = 16, *, dark: bool = True) -> QIcon:
    return _cached(("folder", size, dark), _draw_folder)


def plus_terminal_icon(size: int = 16, *, dark: bool = True) -> QIcon:
    return _cached(("plus_terminal", size, dark), _draw_plus_terminal)


def zoom_in_icon(size: int = 24, *, dark: bool = True) -> QIcon:
    return _cached(("zoom_in", size, dark), lambda p, s, d: _draw_zoom(p, s, d, zoom_in=True))


def zoom_out_icon(size: int = 24, *, dark: bool = True) -> QIcon:
    return _cached(("zoom_out", size, dark), lambda p, s, d: _draw_zoom(p, s, d, zoom_in=False))


def sidebar_toggle_icon(size: int = 24, *, dark: bool = True) -> QIcon:
    return _cached(("sidebar_toggle", size, dark), _draw_sidebar_toggle)


def theme_icon(size: int = 24, *, dark: bool = True) -> QIcon:
    return _cached(("theme", size, dark), _draw_theme)


def ssh_tab_icon(state: str = "idle", size: int = 16, *, dark: bool = True) -> QIcon:
    return _cached(
        (f"ssh_{state}", size, dark),
        lambda p, s, d: _draw_ssh_status(p, s, d, state),
    )
