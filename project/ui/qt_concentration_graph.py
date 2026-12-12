"""
Phase 2 Qt: Concentration time-series graph (pyqtgraph backed).

Y axis fixed [0..100], X axis last 600 s sliding window. Engagement bands
(HIGH / MEDIUM / LOW / CRITICAL) drawn as semi-transparent horizontal regions.
A small green dot pulses in the top-right while the student is being tracked
live (set_live_indicator(True)).
"""

from __future__ import annotations

from datetime import datetime
from typing import Dict, List, Optional, Tuple

import pyqtgraph as pg
from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QBrush, QColor, QPainter
from PyQt6.QtPrintSupport import QPrinter


pg.setConfigOption("background", "#1e1e23")
pg.setConfigOption("foreground", "#cccccc")
pg.setConfigOption("antialias", True)


_LEVEL_BANDS: List[Tuple[int, int, QColor]] = [
    (70, 100, QColor(55, 199, 89, 30)),     # HIGH
    (40,  70, QColor(255, 204, 51, 30)),    # MEDIUM
    (10,  40, QColor(255, 138, 61, 30)),    # LOW
    (0,   10, QColor(255, 69, 58, 30)),     # CRITICAL
]


class ConcentrationGraphWidget(pg.PlotWidget):
    """Time-series of attention scores with engagement bands and a live dot."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(220)
        self.setBackground("#1e1e23")

        self.setYRange(0, 100, padding=0)
        self.setLabel("left", "Attention", units="%")
        self.setLabel("bottom", "Seconds (relative to now)")
        self.showGrid(x=True, y=True, alpha=0.15)

        for ymin, ymax, color in _LEVEL_BANDS:
            band = pg.LinearRegionItem(
                values=[ymin, ymax], orientation="horizontal",
                brush=QBrush(color), pen=pg.mkPen(None), movable=False,
            )
            band.setZValue(-10)
            self.addItem(band)

        self._main_curve = self.plot(pen=pg.mkPen(color="#4ea1ff", width=2))
        self._compare_curves: Dict[str, pg.PlotDataItem] = {}

        self._live_dot = pg.ScatterPlotItem(
            size=10, brush=QBrush(QColor(0, 220, 100)), pen=pg.mkPen(None)
        )
        self._live_dot.setZValue(20)
        self.addItem(self._live_dot)

        self._live_active = False
        self._live_blink = False
        self._live_timer = QTimer(self)
        self._live_timer.timeout.connect(self._toggle_live)
        self._live_timer.start(700)

        self._last_t: Optional[datetime] = None

    # ------------------------- public API -------------------------

    def update_data(self, history: List[Tuple[datetime, int]]):
        if not history:
            self._main_curve.setData([], [])
            self._update_live_dot(None, None)
            return
        t_ref = history[-1][0]
        xs = [(t - t_ref).total_seconds() for t, _ in history]
        ys = [int(s) for _, s in history]
        self._main_curve.setData(xs, ys)
        # Sliding window: last 600s, snug right edge at 0
        left = min(xs[0], -600.0)
        self.setXRange(left, max(0.0, xs[-1] + 5.0), padding=0.02)
        self._last_t = t_ref
        self._update_live_dot(xs[-1], ys[-1])

    def add_compare_curve(self, name: str, history: List[Tuple[datetime, int]]):
        if not history or self._last_t is None:
            return
        xs = [(t - self._last_t).total_seconds() for t, _ in history]
        ys = [int(s) for _, s in history]
        col = QColor.fromHsl(hash(name) % 360, 200, 160)
        if name in self._compare_curves:
            self._compare_curves[name].setData(xs, ys)
            return
        curve = self.plot(xs, ys, pen=pg.mkPen(col, width=1.5, style=Qt.PenStyle.DashLine))
        self._compare_curves[name] = curve

    def clear_compare_curves(self):
        for c in self._compare_curves.values():
            self.removeItem(c)
        self._compare_curves.clear()

    def set_live_indicator(self, active: bool):
        self._live_active = bool(active)

    def export_png(self, path: str) -> bool:
        try:
            from pyqtgraph.exporters import ImageExporter
            exporter = ImageExporter(self.plotItem)
            exporter.parameters()["width"] = 1200
            exporter.export(str(path))
            return True
        except Exception:
            return False

    def export_pdf(self, path: str) -> bool:
        try:
            printer = QPrinter(QPrinter.PrinterMode.HighResolution)
            printer.setOutputFormat(QPrinter.OutputFormat.PdfFormat)
            printer.setOutputFileName(str(path))
            painter = QPainter(printer)
            try:
                self.render(painter)
            finally:
                painter.end()
            return True
        except Exception:
            return False

    # ------------------------- internals --------------------------

    def _toggle_live(self):
        self._live_blink = not self._live_blink
        self._update_live_dot_visibility()

    def _update_live_dot(self, x: Optional[float], y: Optional[float]):
        if x is None or y is None:
            self._live_dot.setData([], [])
            return
        self._live_dot.setData([x], [y])
        self._update_live_dot_visibility()

    def _update_live_dot_visibility(self):
        if not self._live_active:
            self._live_dot.setBrush(QBrush(QColor(0, 0, 0, 0)))
        elif self._live_blink:
            self._live_dot.setBrush(QBrush(QColor(0, 220, 100)))
        else:
            self._live_dot.setBrush(QBrush(QColor(0, 100, 50)))
        self._live_dot.update()
