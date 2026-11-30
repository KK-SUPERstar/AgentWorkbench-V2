from __future__ import annotations

from functools import lru_cache

from PySide6.QtCore import QByteArray, QSize, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

from agent_workbench.ui.design import colors

PATHS = {
    "grid": '<rect x="3.5" y="3.5" width="6.5" height="6.5" rx="1.2"/><rect x="14" y="3.5" width="6.5" height="6.5" rx="1.2"/><rect x="3.5" y="14" width="6.5" height="6.5" rx="1.2"/><rect x="14" y="14" width="6.5" height="6.5" rx="1.2"/>',
    "flow": '<circle cx="6" cy="6" r="2.4"/><circle cx="18" cy="6" r="2.4"/><circle cx="12" cy="18" r="2.4"/><path d="M8.4 6h7.2M7.2 8.1l3.4 7.5M16.8 8.1l-3.4 7.5"/>',
    "task": '<rect x="4" y="3.5" width="16" height="17" rx="2"/><path d="M8 8h8M8 12h8M8 16h5"/>',
    "shield": '<path d="M12 3.5l7 3v5.2c0 4.5-3 7.6-7 8.8-4-1.2-7-4.3-7-8.8V6.5z"/><path d="M9 12l2 2 4-4"/>',
    "brain": '<path d="M9.5 4.5a3 3 0 00-3 3 3 3 0 00-1.2 5.7A3 3 0 008.3 18a3 3 0 003.2 1.3V5.8a2.5 2.5 0 00-2-1.3z"/><path d="M14.5 4.5a3 3 0 013 3 3 3 0 011.2 5.7A3 3 0 0115.7 18a3 3 0 01-3.2 1.3V5.8a2.5 2.5 0 012-1.3z"/>',
    "settings": '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 00.3 1.9l.1.1-2.8 2.8-.1-.1a1.7 1.7 0 00-1.9-.3 1.7 1.7 0 00-1 1.6v.2h-4V21a1.7 1.7 0 00-1-1.6 1.7 1.7 0 00-1.9.3l-.1.1L4.2 17l.1-.1a1.7 1.7 0 00.3-1.9A1.7 1.7 0 003 14H2.8v-4H3a1.7 1.7 0 001.6-1 1.7 1.7 0 00-.3-1.9L4.2 7 7 4.2l.1.1A1.7 1.7 0 009 4.6a1.7 1.7 0 001-1.6v-.2h4V3a1.7 1.7 0 001 1.6 1.7 1.7 0 001.9-.3l.1-.1L19.8 7l-.1.1a1.7 1.7 0 00-.3 1.9 1.7 1.7 0 001.6 1h.2v4H21a1.7 1.7 0 00-1.6 1z"/>',
    "search": '<circle cx="10.8" cy="10.8" r="6.3"/><path d="M15.5 15.5L21 21"/>',
    "plus": '<path d="M12 5v14M5 12h14"/>',
    "panel": '<rect x="3.5" y="4" width="17" height="16" rx="2"/><path d="M15 4v16"/>',
    "x": '<path d="M6 6l12 12M18 6L6 18"/>',
    "chev-down": '<path d="M6 9l6 6 6-6"/>',
    "chev-right": '<path d="M9 6l6 6-6 6"/>',
    "play": '<path d="M8 5l11 7-11 7z"/>',
    "pause": '<path d="M9 5v14M15 5v14"/>',
    "stop": '<rect x="6" y="6" width="12" height="12" rx="1.5"/>',
    "folder": '<path d="M3.5 7.5h6l1.8 2H20.5v9a2 2 0 01-2 2h-13a2 2 0 01-2-2z"/><path d="M3.5 7.5V6a2 2 0 012-2h4l1.8 2h6.2a2 2 0 012 2v1.5"/>',
    "cpu": '<rect x="7" y="7" width="10" height="10" rx="1.5"/><path d="M10 2.8v3M14 2.8v3M10 18.2v3M14 18.2v3M2.8 10h3M2.8 14h3M18.2 10h3M18.2 14h3"/>',
    "globe": '<circle cx="12" cy="12" r="8.5"/><path d="M3.5 12h17M12 3.5c2.2 2.3 3.3 5 3.3 8.5S14.2 18.2 12 20.5c-2.2-2.3-3.3-5-3.3-8.5S9.8 5.8 12 3.5z"/>',
    "terminal": '<rect x="3.5" y="4" width="17" height="16" rx="2"/><path d="M7 9l3 3-3 3M12.5 15H17"/>',
    "zap": '<path d="M13 2.5L5.5 13H11l-1 8.5L18.5 11H13z"/>',
    "check": '<path d="M5 12.5l4.3 4.3L19 7"/>',
    "clock": '<circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 2"/>',
    "user": '<circle cx="12" cy="8" r="3.2"/><path d="M5 20c.8-3.4 3.3-5.2 7-5.2s6.2 1.8 7 5.2"/>',
    "paperclip": '<path d="M20 11.5l-7.8 7.8a5 5 0 01-7.1-7.1l8.3-8.3a3.4 3.4 0 014.8 4.8l-8.2 8.2a1.8 1.8 0 01-2.5-2.5l7.6-7.6"/>',
    "arrow-up": '<path d="M12 20V5M6 11l6-6 6 6"/>',
    "more": '<circle cx="5" cy="12" r="1"/><circle cx="12" cy="12" r="1"/><circle cx="19" cy="12" r="1"/>',
    "alert": '<path d="M12 3.5L21 20H3z"/><path d="M12 9v4.5M12 16.8v.2"/>',
    "lock": '<rect x="4.5" y="10" width="15" height="10.5" rx="2"/><path d="M8 10V7.5a4 4 0 018 0V10"/>',
    "eye": '<path d="M2.8 12s3.2-5.5 9.2-5.5 9.2 5.5 9.2 5.5-3.2 5.5-9.2 5.5S2.8 12 2.8 12z"/><circle cx="12" cy="12" r="2.4"/>',
    "file": '<path d="M6 3.5h7l5 5v12H6z"/><path d="M13 3.5v5h5M9 13h6M9 16.5h4"/>',
    "command": '<path d="M9 9h6v6H9zM9 9V7a2 2 0 10-2 2zM15 9V7a2 2 0 112 2zM9 15v2a2 2 0 11-2-2zM15 15v2a2 2 0 102-2z"/>',
    "layers": '<path d="M12 3.5L21 8l-9 4.5L3 8z"/><path d="M3 12l9 4.5 9-4.5M3 16l9 4.5 9-4.5"/>',
    "refresh": '<path d="M20 12a8 8 0 11-2.3-5.7M20 4v5h-5"/>',
    "link": '<path d="M10 13.5a4 4 0 005.7 0l2.8-2.8a4 4 0 00-5.7-5.7l-1.6 1.6"/><path d="M14 10.5a4 4 0 00-5.7 0l-2.8 2.8a4 4 0 005.7 5.7l1.6-1.6"/>',
    "minus": '<path d="M5 12h14"/>',
    "sun": '<circle cx="12" cy="12" r="4"/><path d="M12 2.5v2M12 19.5v2M2.5 12h2M19.5 12h2M5.2 5.2l1.4 1.4M17.4 17.4l1.4 1.4M18.8 5.2l-1.4 1.4M6.6 17.4l-1.4 1.4"/>',
    "moon": '<path d="M20 14.5A8.2 8.2 0 019.5 4a8.5 8.5 0 1010.5 10.5z"/>',
    "sidebar": '<rect x="3.5" y="4" width="17" height="16" rx="2"/><path d="M9 4v16"/>',
    "external": '<path d="M14 4h6v6M20 4l-9 9"/><path d="M18 14v5a2 2 0 01-2 2H5a2 2 0 01-2-2V8a2 2 0 012-2h5"/>',
}


@lru_cache(maxsize=256)
def icon(name: str, tint: str | None = None, size: int = 18) -> QIcon:
    stroke = tint or colors()["text_2"]
    body = PATHS.get(name, PATHS["grid"])
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" '
        f'width="{size}" height="{size}" fill="none" stroke="{stroke}" '
        f'stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">{body}</svg>'
    )
    renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
    pixmap = QPixmap(size * 2, size * 2)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    renderer.render(painter)
    painter.end()
    pixmap.setDevicePixelRatio(2.0)
    return QIcon(pixmap)


def pixmap(name: str, tint: str | None = None, size: int = 18) -> QPixmap:
    return icon(name, tint, size).pixmap(size, size)
