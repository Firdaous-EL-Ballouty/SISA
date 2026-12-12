"""
Branded splash screen — programmatically painted (no asset files needed).

Layout :
  ┌────────────────────────────────────────────────┐
  │                                                │
  │           ┌───┐                                │
  │           │ ◉ │   ATTENDANCE                   │
  │           └───┘   Phase 1 + Phase 2            │
  │                                                │
  │           [progress message line]              │
  │                                                │
  └────────────────────────────────────────────────┘

The bottom message line is updated via QSplashScreen.showMessage().
"""

from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor, QFont, QPainter, QPen, QPixmap
from PyQt6.QtWidgets import QSplashScreen


def _draw_logo(painter: QPainter, x: int, y: int, size: int):
    """Draw the same eye motif used by qt_icon, smaller, top-left of the splash."""
    # Outer ring
    painter.setPen(QPen(QColor("#4ea1ff"), 2))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    margin = size // 8
    painter.drawEllipse(x + margin, y + margin,
                        size - 2 * margin, size - 2 * margin)

    # Lens
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor("#cccccc"))
    painter.drawEllipse(int(x + size * 0.20), int(y + size * 0.34),
                        int(size * 0.60), int(size * 0.32))

    # Pupil
    painter.setBrush(QColor("#16161a"))
    painter.drawEllipse(int(x + size * 0.40), int(y + size * 0.40),
                        int(size * 0.20), int(size * 0.20))

    # Live dot (top-right of logo)
    painter.setBrush(QColor("#37c759"))
    dot = max(2, size // 14)
    painter.drawEllipse(int(x + size - margin - dot), int(y + margin),
                        int(dot * 2), int(dot * 2))


def make_splash(title: str, subtitle: str = "") -> QSplashScreen:
    """
    Build a 720×260 dark-themed splash with the eye logo + title + subtitle.
    Caller appends short status messages via QSplashScreen.showMessage().
    """
    W, H = 720, 260
    pix = QPixmap(W, H)
    pix.fill(QColor("#16161a"))

    p = QPainter(pix)
    try:
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        # Border accent
        p.setPen(QPen(QColor("#2a2a2f"), 1))
        p.drawRect(0, 0, W - 1, H - 1)

        # Logo
        logo_size = 90
        logo_x, logo_y = 40, 50
        _draw_logo(p, logo_x, logo_y, logo_size)

        # Title — large
        p.setPen(QColor("#e6e6e6"))
        title_font = QFont("Segoe UI", 18)
        title_font.setBold(True)
        p.setFont(title_font)
        title_x = logo_x + logo_size + 28
        p.drawText(title_x, logo_y + 38, "Intelligent Academic Supervision System")

        # Subtitle — accent color
        p.setPen(QColor("#9aa0a6"))
        sub_font = QFont("Segoe UI", 11)
        p.setFont(sub_font)
        p.drawText(title_x, logo_y + 60, subtitle or title)

        # Bottom-left tag
        p.setPen(QColor("#555"))
        p.setFont(QFont("Segoe UI", 9))
        p.drawText(20, H - 14, "Local · No web · Open source")

        # Bottom-right version label
        p.drawText(W - 110, H - 14, "Qt UI · 3 cameras")

    finally:
        p.end()

    splash = QSplashScreen(pix, Qt.WindowType.WindowStaysOnTopHint)
    splash.setMask(pix.mask())   # no rounded corners but respects bg
    return splash


def splash_msg(splash: QSplashScreen, msg: str, app):
    """Update the status line at the bottom-center of the splash."""
    splash.showMessage(
        msg,
        Qt.AlignmentFlag.AlignBottom | Qt.AlignmentFlag.AlignHCenter,
        QColor("#37c759"),
    )
    app.processEvents()
