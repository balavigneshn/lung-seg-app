"""Small line icons for the toolbar and menus, drawn from SVG so they stay sharp at any size."""

from functools import lru_cache

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

from ..engine.settings import resource_dir

_STROKE = 'fill="none" stroke="{c}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"'

# 24 x 24 line drawings.
_PATHS = {
    "add_patients": '<circle cx="9" cy="8" r="4" {s}/><path d="M2 21c0-4 3-6 7-6s7 2 7 6" {s}/>'
                    '<path d="M19 8v6M16 11h6" {s}/>',
    "results": '<path d="M3 6a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z" {s}/>',
    "run": '<path d="M7 4.5v15l12-7.5z" fill="{c}" stroke="{c}" stroke-width="2" stroke-linejoin="round"/>',
    "cancel": '<rect x="6" y="6" width="12" height="12" rx="1.5" fill="{c}"/>',
    "delete": '<path d="M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7V4h6v3" {s}/>',
    "explorer": '<path d="M3 6a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v2H3z" {s}/>'
                '<path d="M3 10h18l-2 9H5z" {s}/>',
    "rerun": '<path d="M20 11a8 8 0 1 0-2.3 5.7" {s}/><path d="M20 4v7h-7" {s}/>',
    "remove": '<path d="M6 6l12 12M18 6L6 18" {s}/>',
    "open": '<path d="M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12z" {s}/><circle cx="12" cy="12" r="3" {s}/>',
    "home": '<path d="M3 11l9-7 9 7" {s}/><path d="M5 9.5V20h5v-6h4v6h5V9.5" {s}/>',
    "clear": '<path d="M4 6h11M4 12h8M4 18h6" {s}/><path d="M15 14l6 6M21 14l-6 6" {s}/>',
    "restore": '<path d="M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12z" {s}/><circle cx="12" cy="12" r="3" {s}/>',
    "slices": '<path d="M12 3l9 4.5-9 4.5-9-4.5z" {s}/><path d="M3 12l9 4.5 9-4.5M3 16.5l9 4.5 9-4.5" {s}/>',
    "cube": '<path d="M12 2.5l8.5 4.8v9.4L12 21.5l-8.5-4.8V7.3z" {s}/><path d="M3.5 7.3L12 12l8.5-4.7M12 12v9.5" {s}/>',
    "chart": '<path d="M4 20V10M10 20V4M16 20v-7M21 20H3" {s}/>',
    "table": '<rect x="3" y="4" width="18" height="16" rx="2" {s}/><path d="M3 10h18M3 15h18M9 4v16" {s}/>',
}

COLORS = {"run": "#ffffff", "cancel": "#d0453a", "delete": "#d0453a"}
DEFAULT_COLOR = "#3a4a5c"


def _svg(name: str, color: str) -> bytes:
    body = _PATHS[name].format(s=_STROKE.format(c=color), c=color)
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">{body}</svg>'.encode()


def _render(svg: bytes, size: int) -> QPixmap:
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing)
    QSvgRenderer(QByteArray(svg)).render(painter, QRectF(0, 0, size, size))
    painter.end()
    return pixmap


@lru_cache(maxsize=None)
def icon(name: str) -> QIcon:
    color = COLORS.get(name, DEFAULT_COLOR)
    result = QIcon()
    for size in (16, 24, 32, 48):
        result.addPixmap(_render(_svg(name, color), size), QIcon.Normal)
        result.addPixmap(_render(_svg(name, "#b0b8c0"), size), QIcon.Disabled)
    return result


@lru_cache(maxsize=None)
def icon_white(name: str) -> QIcon:
    """The same icon in white, for teal (primary) buttons."""
    result = QIcon()
    for size in (16, 24, 32, 48):
        result.addPixmap(_render(_svg(name, "#ffffff"), size))
    return result


@lru_cache(maxsize=None)
def app_icon() -> QIcon:
    """The app logo (window, taskbar). The .ico for the .exe and shortcut is made from the same SVG."""
    path = resource_dir() / "assets" / "logo.svg"
    if not path.exists():
        return QIcon()
    svg = path.read_bytes()
    result = QIcon()
    for size in (16, 24, 32, 48, 64, 128, 256):
        result.addPixmap(_render(svg, size))
    return result
