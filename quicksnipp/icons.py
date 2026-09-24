"""Simple line icons for the toolbar (one consistent set).

We do NOT mix FreeDesktop/system icons here — those vary by distro and looked
odd next to custom drawings. These are Lucide-style 24×24 stroke SVGs (ISC),
recolored to match the light/dark theme.
"""

from __future__ import annotations

from PyQt6.QtCore import QByteArray, Qt
from PyQt6.QtGui import QColor, QIcon, QPainter, QPixmap
from PyQt6.QtSvg import QSvgRenderer

# Minimal Lucide-style paths (viewBox 0 0 24 24, stroke icons).
# Source style: https://lucide.dev (ISC License) — simplified for our tools.
_SVG_PATHS: dict[str, str] = {
    "snip": (
        '<path d="M14.5 4h-5L7 7H4a2 2 0 0 0-2 2v9a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2V9a2 2 0 0 0-2-2h-3l-2.5-3z"/>'
        '<circle cx="12" cy="13" r="3"/>'
    ),
    "video": (
        '<path d="m16 13 5.223 3.482a.5.5 0 0 0 .777-.416V7.87a.5.5 0 0 0-.752-.432L16 10.5"/>'
        '<rect x="2" y="6" width="14" height="12" rx="2"/>'
    ),
    "undo": '<path d="M3 7v6h6"/><path d="M21 17a9 9 0 0 0-9-9 9 9 0 0 0-6.1 2.3L3 13"/>',
    "redo": '<path d="M21 7v6h-6"/><path d="M3 17a9 9 0 0 1 9-9 9 9 0 0 1 6.1 2.3L21 13"/>',
    "pen": (
        '<path d="M12 20h9"/>'
        '<path d="M16.376 3.622a1 1 0 0 1 3.002 3.002L7.368 18.635a2 2 0 0 1-.855.506l-2.872.838a.5.5 0 0 1-.62-.62l.838-2.872a2 2 0 0 1 .506-.854z"/>'
    ),
    "highlighter": (
        '<path d="m9 11-6 6v3h9l3-3"/>'
        '<path d="m22 12-4.6 4.6a2 2 0 0 1-2.8 0l-5.2-5.2a2 2 0 0 1 0-2.8L14 4"/>'
    ),
    "eraser": (
        '<path d="m7 21-4.3-4.3c-1-1-1-2.5 0-3.4l9.6-9.6c1-1 2.5-1 3.4 0l5.6 5.6c1 1 1 2.5 0 3.4L13 21"/>'
        '<path d="M22 21H7"/><path d="m5 11 9 9"/>'
    ),
    "arrow": (
        '<path d="M5 12h14"/><path d="m12 5 7 7-7 7"/>'
    ),
    "line": '<path d="M5 19 19 5"/>',
    "rect": '<rect x="3" y="3" width="18" height="18" rx="2"/>',
    "ellipse": '<circle cx="12" cy="12" r="10"/>',
    "step": (
        '<circle cx="12" cy="12" r="10"/>'
        '<path d="M10 8v8"/><path d="M10 8h2.5a2.5 2.5 0 0 1 0 5H10"/>'
    ),
    "text": (
        '<polyline points="4 7 4 4 20 4 20 7"/>'
        '<line x1="9" x2="15" y1="20" y2="20"/>'
        '<line x1="12" x2="12" y1="4" y2="20"/>'
    ),
    "blur": (
        '<circle cx="6" cy="8" r="1.5" fill="COL" stroke="none"/>'
        '<circle cx="12" cy="6" r="2" fill="COL" stroke="none"/>'
        '<circle cx="18" cy="9" r="1.5" fill="COL" stroke="none"/>'
        '<circle cx="8" cy="14" r="2" fill="COL" stroke="none"/>'
        '<circle cx="15" cy="13" r="1.5" fill="COL" stroke="none"/>'
        '<circle cx="11" cy="19" r="1.5" fill="COL" stroke="none"/>'
        '<circle cx="18" cy="18" r="2" fill="COL" stroke="none"/>'
    ),
    "crop": (
        '<path d="M6 2v14a2 2 0 0 0 2 2h14"/>'
        '<path d="M18 22V8a2 2 0 0 0-2-2H2"/>'
    ),
    "copy": (
        '<rect x="9" y="9" width="13" height="13" rx="2"/>'
        '<path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/>'
    ),
    "save": (
        '<path d="M15.2 3a2 2 0 0 1 1.4.6l3.8 3.8a2 2 0 0 1 .6 1.4V19a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2z"/>'
        '<path d="M17 21v-7a1 1 0 0 0-1-1H8a1 1 0 0 0-1 1v7"/>'
        '<path d="M7 3v4a1 1 0 0 0 1 1h7"/>'
    ),
    "paste": (
        '<path d="M15 2H9a1 1 0 0 0-1 1v2h8V3a1 1 0 0 0-1-1Z"/>'
        '<path d="M8 4H6a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V6a2 2 0 0 0-2-2h-2"/>'
    ),
    "discard": '<path d="M18 6 6 18"/><path d="m6 6 12 12"/>',
    "zoom_in": (
        '<circle cx="11" cy="11" r="8"/><path d="m21 21-4.3-4.3"/>'
        '<path d="M11 8v6"/><path d="M8 11h6"/>'
    ),
    "zoom_out": (
        '<circle cx="11" cy="11" r="8"/><path d="m21 21-4.3-4.3"/>'
        '<path d="M8 11h6"/>'
    ),
    "zoom_fit": (
        '<path d="M8 3H5a2 2 0 0 0-2 2v3"/><path d="M21 8V5a2 2 0 0 0-2-2h-3"/>'
        '<path d="M3 16v3a2 2 0 0 0 2 2h3"/><path d="M16 21h3a2 2 0 0 0 2-2v-3"/>'
    ),
    "zoom_100": (
        '<rect x="3" y="3" width="18" height="18" rx="2"/>'
        '<path d="M8 12h8"/><path d="M12 8v8"/>'
    ),
}


def _svg_document(inner: str, color: QColor) -> bytes:
    hex_color = color.name(QColor.NameFormat.HexRgb)
    inner = inner.replace("COL", hex_color)
    doc = f"""<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24"
     fill="none" stroke="{hex_color}" stroke-width="2" stroke-linecap="round"
     stroke-linejoin="round">
{inner}
</svg>"""
    return doc.encode("utf-8")


def icon_for(key: str, color: QColor | str | None = None,
             size: int = 20, prefer_theme: bool = False) -> QIcon:
    """Return a simple line icon. `prefer_theme` is ignored (kept for API compat)."""
    del prefer_theme
    if isinstance(color, str):
        color = QColor(color)
    if color is None or not color.isValid():
        color = QColor("#cccccc")

    inner = _SVG_PATHS.get(key)
    if inner is None:
        inner = _SVG_PATHS["ellipse"]

    renderer = QSvgRenderer(QByteArray(_svg_document(inner, color)))
    # Crisp on HiDPI: render at 2× then let Qt scale the icon.
    px = max(16, int(size)) * 2
    pm = QPixmap(px, px)
    pm.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pm)
    renderer.render(painter)
    painter.end()
    icon = QIcon()
    icon.addPixmap(pm)
    return icon
