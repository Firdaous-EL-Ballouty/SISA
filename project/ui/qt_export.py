"""
Phase 2 Qt: Focus-panel export utilities (PNG + PDF).

PNG → QWidget.grab() → QPixmap.save()
PDF → QPrinter (PdfFormat) + QPainter, fitting the grabbed pixmap to A4.

No external dependencies beyond PyQt6.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QPainter, QPixmap
from PyQt6.QtPrintSupport import QPrinter

if TYPE_CHECKING:
    from PyQt6.QtWidgets import QWidget
    from data.concentration_models import StudentFocusData


def export_focus_report_png(focus_widget: "QWidget", path: Path) -> bool:
    try:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        pixmap: QPixmap = focus_widget.grab()
        return bool(pixmap.save(str(path), "PNG"))
    except Exception:
        return False


def export_focus_report_pdf(
    focus_widget: "QWidget",
    student_data: "StudentFocusData",
    path: Path,
) -> bool:
    try:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)

        printer = QPrinter(QPrinter.PrinterMode.HighResolution)
        printer.setOutputFormat(QPrinter.OutputFormat.PdfFormat)
        printer.setOutputFileName(str(path))

        painter = QPainter(printer)
        try:
            try:
                target = printer.pageRect(QPrinter.Unit.DevicePixel)
                tw, th = int(target.width()), int(target.height())
                tx, ty = int(target.x()), int(target.y())
            except Exception:
                vp = painter.viewport()
                tw, th, tx, ty = vp.width(), vp.height(), 0, 0

            src_pix: QPixmap = focus_widget.grab()
            scaled = src_pix.scaled(
                tw, th,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            painter.drawPixmap(tx, ty, scaled)
        finally:
            painter.end()
        return True
    except Exception:
        return False
