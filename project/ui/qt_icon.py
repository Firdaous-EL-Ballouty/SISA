"""
App icon — programmatically generated, no external image file needed.

Two-tone "watching eye" mark on a dark background, rendered via QPainter into
multiple QPixmap sizes (16/32/48/64/128/256) for the OS taskbar. Returns one
QIcon ready to drop into QApplication.setWindowIcon() and QMainWindow.setWindowIcon().
"""

from __future__ import annotations

from PyQt6.QtCore import QSize, Qt
from PyQt6.QtGui import QBrush, QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap


_BG = QColor("#16161a")
_ACCENT = QColor("#37c759")          # green pulse — same as the LIVE indicator
_RING = QColor("#4ea1ff")            # blue ring — graph color


def _draw_eye(p: QPainter, size: int):
    """Draw a centered stylized eye (lens + pupil + accent ring) into the painter."""
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

    # Background
    p.fillRect(0, 0, size, size, _BG)

    # Outer ring
    pen = QPen(_RING, max(1, size // 32))
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    margin = size // 8
    p.drawEllipse(margin, margin, size - 2 * margin, size - 2 * margin)

    # Lens (almond shape)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QBrush(QColor("#1e1e23")))
    lens_w = size * 0.6
    lens_h = size * 0.32
    cx, cy = size / 2, size / 2
    path = QPainterPath()
    path.moveTo(cx - lens_w / 2, cy)
    path.quadTo(cx, cy - lens_h, cx + lens_w / 2, cy)
    path.quadTo(cx, cy + lens_h, cx - lens_w / 2, cy)
    p.fillPath(path, QBrush(QColor("#cccccc")))

    # Pupil
    p.setBrush(QBrush(QColor("#16161a")))
    p_size = size * 0.18
    p.drawEllipse(int(cx - p_size / 2), int(cy - p_size / 2),
                  int(p_size), int(p_size))

    # Accent dot (top-right)
    p.setBrush(QBrush(_ACCENT))
    dot = max(2, size // 16)
    p.drawEllipse(int(size - margin - dot * 2), int(margin),
                  int(dot * 2), int(dot * 2))


def make_app_icon() -> QIcon:
    """Return a multi-resolution QIcon for the app and all windows."""
    icon = QIcon()
    for sz in (16, 24, 32, 48, 64, 128, 256):
        pm = QPixmap(sz, sz)
        pm.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pm)
        try:
            _draw_eye(painter, sz)
        finally:
            painter.end()
        icon.addPixmap(pm)
    return icon
