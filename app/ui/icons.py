"""Vector icons rendered to QIcon at runtime (no external assets, no icon fonts)."""

from __future__ import annotations

import io

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QIcon, QImage, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

# 24x24 line icons (stroke-based, inherit `currentColor` replaced at render time).
_PATHS: dict[str, str] = {
    "dashboard": '<rect x="3" y="3" width="7" height="9" rx="1.6"/>'
                 '<rect x="14" y="3" width="7" height="5" rx="1.6"/>'
                 '<rect x="14" y="12" width="7" height="9" rx="1.6"/>'
                 '<rect x="3" y="16" width="7" height="5" rx="1.6"/>',
    "tag": '<path d="M20.6 13.4 12.6 21.4a2 2 0 0 1-2.8 0l-6.2-6.2a2 2 0 0 1 0-2.8L11.6 4.4"/>'
           '<circle cx="17.5" cy="6.5" r="1.4"/>'
           '<path d="M14 3h5a2 2 0 0 1 2 2v5"/>',
    "alert": '<path d="M10.3 4.2 2.6 17.6A2 2 0 0 0 4.3 20.6h15.4a2 2 0 0 0 1.7-3L13.7 4.2a2 2 0 0 0-3.4 0z"/>'
             '<path d="M12 9v4.5"/><path d="M12 17h.01"/>',
    "box": '<path d="M21 8 12 3 3 8v8l9 5 9-5z"/><path d="M3 8l9 5 9-5"/>'
           '<path d="M12 13v8"/>',
    "bell": '<path d="M18 8a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9"/>'
            '<path d="M10.3 21a2 2 0 0 0 3.4 0"/>',
    "gear": '<circle cx="12" cy="12" r="3.1"/>'
            '<path d="M19.4 15a1.6 1.6 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.6 1.6 0 0 0-1.8-.3 1.6 1.6 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.2a1.6 1.6 0 0 0-1-1.5 1.6 1.6 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.6 1.6 0 0 0 .3-1.8 1.6 1.6 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.2a1.6 1.6 0 0 0 1.5-1 1.6 1.6 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.6 1.6 0 0 0 1.8.3h.1a1.6 1.6 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.2a1.6 1.6 0 0 0 1 1.5 1.6 1.6 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.6 1.6 0 0 0-.3 1.8v.1a1.6 1.6 0 0 0 1.5 1h.2a2 2 0 1 1 0 4h-.2a1.6 1.6 0 0 0-1.5 1z"/>',
    "list": '<path d="M8 6h13"/><path d="M8 12h13"/><path d="M8 18h13"/>'
            '<path d="M3 6h.01"/><path d="M3 12h.01"/><path d="M3 18h.01"/>',
    "plug": '<path d="M9 2v6"/><path d="M15 2v6"/><path d="M6 8h12v3a6 6 0 0 1-12 0z"/>'
            '<path d="M12 17v5"/>',
    "search": '<circle cx="11" cy="11" r="7"/><path d="m20 20-3.6-3.6"/>',
    "refresh": '<path d="M21 12a9 9 0 1 1-2.6-6.4"/><path d="M21 3v6h-6"/>',
    "play": '<path d="M6 4.5v15l13-7.5z"/>',
    "pause": '<rect x="6" y="4" width="4" height="16" rx="1.2"/>'
             '<rect x="14" y="4" width="4" height="16" rx="1.2"/>',
    "download": '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/>'
                '<path d="m7 10 5 5 5-5"/><path d="M12 15V3"/>',
    "upload": '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/>'
              '<path d="m17 8-5-5-5 5"/><path d="M12 3v12"/>',
    "trash": '<path d="M3 6h18"/><path d="M8 6V4h8v2"/>'
             '<path d="M19 6l-1 14H6L5 6"/><path d="M10 11v6"/><path d="M14 11v6"/>',
    "external": '<path d="M15 3h6v6"/><path d="M10 14 21 3"/>'
                '<path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"/>',
    "check": '<circle cx="12" cy="12" r="9"/><path d="m8.5 12.5 2.5 2.5 4.5-5"/>',
    "close": '<circle cx="12" cy="12" r="9"/><path d="m9 9 6 6"/><path d="m15 9-6 6"/>',
    "clock": '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3.5 2"/>',
    "back": '<path d="m9 18 6-6-6-6"/>',
    "info": '<circle cx="12" cy="12" r="9"/><path d="M12 11v5"/><path d="M12 8h.01"/>',
    "bolt": '<path d="M13 2 3 14h8l-1 8 10-12h-8z"/>',
    "shield": '<path d="M12 22s8-3.6 8-10V5l-8-3-8 3v7c0 6.4 8 10 8 10z"/>'
              '<path d="m9 12 2 2 4-4"/>',
    "chart": '<path d="M3 3v18h18"/><path d="m7 15 4-4 3 3 5-6"/>',
    "database": '<ellipse cx="12" cy="5" rx="8" ry="3"/>'
                '<path d="M4 5v14c0 1.7 3.6 3 8 3s8-1.3 8-3V5"/>'
                '<path d="M4 12c0 1.7 3.6 3 8 3s8-1.3 8-3"/>',
}

_CACHE: dict[tuple[str, str, int], QIcon] = {}


def _svg(path: str, color: str, stroke: float = 1.8) -> bytes:
    body = "".join(_PATHS.get(path, _PATHS["info"]))
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="48" height="48" '
        f'fill="none" stroke="{color}" stroke-width="{stroke}" stroke-linecap="round" '
        f'stroke-linejoin="round">{body}</svg>'
    ).encode("utf-8")


def icon(name: str, color: str = "#0F172A", size: int = 20) -> QIcon:
    """Render an SVG icon to a QIcon, cached by (name, color, size)."""
    key = (name, color, size)
    cached = _CACHE.get(key)
    if cached is not None:
        return cached

    renderer = QSvgRenderer(QByteArray(_svg(name, color)))
    pixmap = QPixmap(size * 2, size * 2)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing, True)
    renderer.render(painter, QRectF(0, 0, size * 2, size * 2))
    painter.end()
    result = QIcon(pixmap)
    _CACHE[key] = result
    return result


def app_icon(size: int = 256) -> QIcon:
    """The application icon: a price tag with a downward trend, on a gradient tile."""
    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256" width="{size}" height="{size}">
  <defs>
    <linearGradient id="g" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0" stop-color="#1E3A8A"/><stop offset="1" stop-color="#2563EB"/>
    </linearGradient>
  </defs>
  <rect x="8" y="8" width="240" height="240" rx="56" fill="url(#g)"/>
  <path d="M196 96 128 164a14 14 0 0 1-20 0l-44-44a14 14 0 0 1 0-20l52-52"
        fill="none" stroke="#FFFFFF" stroke-width="15" stroke-linecap="round"/>
  <circle cx="164" cy="66" r="11" fill="#FDE68A"/>
  <path d="M78 178h100" stroke="#FDE68A" stroke-width="13" stroke-linecap="round"/>
  <path d="M150 158l28 20-28 20" fill="none" stroke="#FDE68A" stroke-width="13"
        stroke-linecap="round" stroke-linejoin="round" transform="translate(-6,-20)"/>
</svg>""".encode("utf-8")
    renderer = QSvgRenderer(QByteArray(svg))
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing, True)
    renderer.render(painter, QRectF(0, 0, size, size))
    painter.end()
    return QIcon(pixmap)


def app_icon_bytes(sizes: tuple[int, ...] = (16, 24, 32, 48, 64, 128, 256)) -> io.BytesIO:
    """ICO bytes for the Windows executable and installer."""
    images: list[QImage] = []
    for s in sizes:
        px = app_icon(s).pixmap(s, s)
        images.append(px.toImage())
    buffer = io.BytesIO()
    base = images[-1]
    base.save(buffer, "PNG")
    return buffer
