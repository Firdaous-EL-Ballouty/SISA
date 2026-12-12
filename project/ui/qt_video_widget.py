"""
Phase 2 Qt: VideoWidget — displays the live camera frame.

Q5: click translation handles letterboxing — clicks on the black bands above/below
or left/right of the displayed pixmap are ignored. Only clicks that fall on the
actual frame pixels are mapped back to frame coordinates and hit-tested against
bounding boxes.

Bounding box convention preserved as `(top, right, bottom, left)` (Q1).
"""

from __future__ import annotations

from typing import Dict, Optional, Tuple

from PyQt6.QtCore import Qt, QSize, pyqtSignal
from PyQt6.QtGui import QImage, QMouseEvent, QPixmap
from PyQt6.QtWidgets import QLabel, QSizePolicy


BoundingBox = Tuple[int, int, int, int]   # (top, right, bottom, left)


class VideoWidget(QLabel):
    """Live frame display + clickable face bounding boxes."""

    student_clicked = pyqtSignal(str)
    students_compare_requested = pyqtSignal(list)   # Ctrl+click — wired post-MVP

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setMinimumSize(320, 180)
        self.setStyleSheet("background-color: #0e0e10; color: #888;")
        self.setText("Waiting for camera…")

        # Last frame's intrinsic resolution. Needed for widget→frame mapping.
        self._frame_w: int = 0
        self._frame_h: int = 0

        self._boxes: Dict[str, BoundingBox] = {}
        self._mini_mode: bool = False

    # -------------------------- public slots ------------------------

    def set_frame(self, qimage: QImage):
        if qimage is None or qimage.isNull():
            return
        self._frame_w = qimage.width()
        self._frame_h = qimage.height()

        pix = QPixmap.fromImage(qimage)
        scaled = pix.scaled(
            self.size(),
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        self.setPixmap(scaled)

    def set_bounding_boxes(self, boxes: Dict[str, BoundingBox]):
        self._boxes = dict(boxes)

    def set_mini_mode(self, enabled: bool):
        """Cosmetic only — actual sizing is the parent layout's job."""
        self._mini_mode = bool(enabled)
        self.setStyleSheet(
            "background-color: #0a0a0c; color: #888; border: 1px solid #2a2a2f;"
            if enabled else
            "background-color: #0e0e10; color: #888;"
        )

    def sizeHint(self) -> QSize:
        return QSize(320, 180) if self._mini_mode else QSize(960, 540)

    # ------------------------- click handling ------------------------

    def mousePressEvent(self, event: QMouseEvent):
        if event.button() != Qt.MouseButton.LeftButton:
            return super().mousePressEvent(event)

        wx = event.position().x()
        wy = event.position().y()
        coords = self._widget_to_frame_coords(wx, wy)
        if coords is None:
            return  # clicked the letterbox bands → ignore (Q5)
        fx, fy = coords

        name = self._hit_test(fx, fy)
        if name is None:
            return

        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self.students_compare_requested.emit([name])
        else:
            self.student_clicked.emit(name)

    # --------------------------- helpers -----------------------------

    def _widget_to_frame_coords(
        self, wx: float, wy: float
    ) -> Optional[Tuple[float, float]]:
        """Map widget pixel → frame pixel, accounting for KeepAspectRatio letterbox."""
        if self._frame_w <= 0 or self._frame_h <= 0:
            return None
        ww = float(self.width())
        wh = float(self.height())
        if ww <= 0 or wh <= 0:
            return None

        scale = min(ww / self._frame_w, wh / self._frame_h)
        if scale <= 0:
            return None
        pm_w = self._frame_w * scale
        pm_h = self._frame_h * scale
        ox = (ww - pm_w) / 2.0
        oy = (wh - pm_h) / 2.0

        # Reject clicks outside the actual pixmap rect (i.e. on black bars).
        if wx < ox or wx > ox + pm_w:
            return None
        if wy < oy or wy > oy + pm_h:
            return None

        return (wx - ox) / scale, (wy - oy) / scale

    def _hit_test(self, fx: float, fy: float) -> Optional[str]:
        for name, (top, right, bottom, left) in self._boxes.items():
            if left <= fx <= right and top <= fy <= bottom:
                return name
        return None
