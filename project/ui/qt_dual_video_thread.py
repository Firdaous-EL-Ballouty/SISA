"""
Phase 1 Qt: per-zone video thread.

Despite the file name (kept for spec compliance), this module exposes a
*single-camera* QThread (`ZoneVideoThread`) intended to be instantiated TWICE
by the Phase 1 main window — one for the ENTRY camera, one for the EXIT
camera. Each thread runs independently and emits per-frame results back to
the main thread.

Architecture rules (locked spec) :
  * No cv2.imshow / cv2.namedWindow / cv2.waitKey.
  * No shared-state mutation across threads — UI receives QImage + face list
    via signals, then drives MovementTracker + SessionManager from the main
    thread (all DB writes happen in one thread, side-stepping SQLite locking).
  * BGR ndarray → QImage(Format_BGR888) zero-copy + qimg.copy() before emit.
"""

from __future__ import annotations

import sys
import time
from datetime import datetime
from pathlib import Path
from typing import List, Optional, TYPE_CHECKING

import cv2
import numpy as np
from PyQt6.QtCore import QThread, pyqtSignal
from PyQt6.QtGui import QImage

project_root = Path(__file__).parent.parent
if str(project_root) not in sys.path:
    sys.path.insert(0, str(project_root))

from config.settings import (
    PROCESS_EVERY_N_FRAMES,
    CAMERA_WIDTH, CAMERA_HEIGHT, CAMERA_FPS,
)
from core.camera_manager import CameraManager
from data.models import ConfidenceLevel

if TYPE_CHECKING:
    from core.face_recognition import FaceRecognizer
    from data.models import FaceResult


_CONF_BGR = {
    ConfidenceLevel.HIGH:    (0, 255, 0),       # green
    ConfidenceLevel.MEDIUM:  (0, 255, 255),     # yellow
    ConfidenceLevel.LOW:     (0, 165, 255),     # orange
    ConfidenceLevel.UNKNOWN: (0, 0, 255),       # red
}


# ─── Unknown-face dedup ──────────────────────────────────────────────
# An unknown face appears in N consecutive processed frames. Without dedup,
# we'd write N rows to DB + N JPEGs/sec to disk for the same person.
#
# Strategy : keep a small ring buffer of recent unknown bounding boxes;
# new detection is "the same person" if its bbox overlaps an existing one
# (IoU > 0.3) AND was emitted within UNKNOWN_DEDUP_TTL_SEC.
# If "same person" → suppress the emission (we already saved one).
UNKNOWN_DEDUP_TTL_SEC = 30.0
UNKNOWN_DEDUP_IOU = 0.30


def _bbox_iou(a, b) -> float:
    """IoU of two (top, right, bottom, left) tuples."""
    at, ar, ab, al = a
    bt, br, bb, bl = b
    ix0 = max(al, bl); iy0 = max(at, bt)
    ix1 = min(ar, br); iy1 = min(ab, bb)
    iw = max(0, ix1 - ix0); ih = max(0, iy1 - iy0)
    inter = iw * ih
    if inter <= 0:
        return 0.0
    aa = (ar - al) * (ab - at)
    bb_ = (br - bl) * (bb - bt)
    union = aa + bb_ - inter
    return inter / union if union > 0 else 0.0


def frame_to_qimage(frame: np.ndarray) -> QImage:
    """BGR ndarray → QImage(Format_BGR888) — copy is owned by the QImage."""
    contig = np.ascontiguousarray(frame)
    h, w = contig.shape[:2]
    qimg = QImage(contig.data, w, h, contig.strides[0], QImage.Format.Format_BGR888)
    return qimg.copy()


class ZoneVideoThread(QThread):
    """
    Single-camera capture + face_recognition pipeline. Used twice in Phase 1
    (one instance for ENTRY, one for EXIT). Emits frames + face results to the
    main thread which drives the MovementTracker + DB.
    """

    # zone_name, QImage
    frame_ready = pyqtSignal(str, QImage)

    # zone_name, FaceResult, datetime
    known_face = pyqtSignal(str, object, datetime)

    # zone_name, FaceResult, np.ndarray (BGR crop), datetime
    unknown_face = pyqtSignal(str, object, np.ndarray, datetime)

    # zone_name, status string
    camera_status_changed = pyqtSignal(str, str)

    error_occurred = pyqtSignal(str)
    finished_processing = pyqtSignal()

    def __init__(
        self,
        camera_source,
        zone_name: str,
        recognizer: "FaceRecognizer",
        process_every_n: Optional[int] = None,
        flip: bool = True,
        parent=None,
    ):
        super().__init__(parent)
        self.camera_source = camera_source
        self.zone_name = zone_name
        self.recognizer = recognizer
        self.process_every_n = process_every_n or PROCESS_EVERY_N_FRAMES
        self.flip = flip

        self._running = False
        self._reconnect_requested = False
        self._camera: Optional[CameraManager] = None
        self._last_status: str = ""
        self._fps: float = 0.0

        # Unknown-face dedup: list of (timestamp_seconds, bbox)
        self._unknown_recent: list = []

    # ---------------------- public, thread-safe API ----------------------

    def stop(self):
        self._running = False

    def request_reconnect(self):
        self._reconnect_requested = True

    @property
    def fps(self) -> float:
        return self._fps

    # -------------------------------- run --------------------------------

    def run(self):
        self._running = True

        self._camera = CameraManager(
            self.camera_source,
            width=CAMERA_WIDTH, height=CAMERA_HEIGHT, fps=CAMERA_FPS,
        )
        if not self._camera.connect():
            self.error_occurred.emit(
                f"Cannot open {self.zone_name} camera: {self.camera_source!r}"
            )
            self.finished_processing.emit()
            return

        self._emit_status_if_changed()

        frame_count = 0
        fps_frame_count = 0
        last_fps_time = time.time()
        last_faces: List["FaceResult"] = []

        try:
            while self._running:
                if self._reconnect_requested:
                    self._reconnect_requested = False
                    self._camera.reconnect()
                    self._emit_status_if_changed()

                ret, frame = self._camera.read_frame()
                if not ret:
                    self._emit_status_if_changed()
                    self.msleep(50)
                    continue
                self._emit_status_if_changed()

                if self.flip:
                    frame = cv2.flip(frame, 1)

                frame_count += 1
                fps_frame_count += 1

                if frame_count % self.process_every_n == 0:
                    last_faces = self._process_frame(frame)

                annotated = self._annotate(frame, last_faces)

                if time.time() - last_fps_time >= 1.0:
                    self._fps = fps_frame_count / (time.time() - last_fps_time)
                    fps_frame_count = 0
                    last_fps_time = time.time()

                qimg = frame_to_qimage(annotated)
                self.frame_ready.emit(self.zone_name, qimg)
        except Exception as e:
            self.error_occurred.emit(
                f"{self.zone_name} loop crashed: {type(e).__name__}: {e}"
            )
        finally:
            try:
                if self._camera is not None:
                    self._camera.release()
            except Exception:
                pass
            self.finished_processing.emit()

    # ----------------------------- internals -----------------------------

    def _emit_status_if_changed(self):
        if self._camera is None:
            return
        s = self._camera.status
        if s != self._last_status:
            self._last_status = s
            self.camera_status_changed.emit(self.zone_name, s)

    def _process_frame(self, frame: np.ndarray) -> List["FaceResult"]:
        """Run face recognition on the full frame. Emit known/unknown signals."""
        now = datetime.now()
        try:
            faces = self.recognizer.identify_faces(frame)
        except Exception as e:
            self.error_occurred.emit(
                f"{self.zone_name} recognize failed: {type(e).__name__}: {e}"
            )
            return []

        for face in faces:
            if not face.is_known:
                if self._is_duplicate_unknown(face.location, now):
                    continue           # already saved a very similar bbox recently
                top, right, bottom, left = face.location
                # Defensive crop
                t = max(0, top); l = max(0, left)
                b = min(frame.shape[0], bottom); r = min(frame.shape[1], right)
                if b > t and r > l:
                    crop = frame[t:b, l:r].copy()
                    self.unknown_face.emit(self.zone_name, face, crop, now)
                    self._record_unknown(face.location, now)
            else:
                self.known_face.emit(self.zone_name, face, now)

        return faces

    # ----- unknown-face dedup -----

    def _is_duplicate_unknown(self, bbox: tuple, now: datetime) -> bool:
        """True if this bbox overlaps a recently-seen unknown bbox."""
        cutoff = now.timestamp() - UNKNOWN_DEDUP_TTL_SEC
        # Drop stale entries
        self._unknown_recent = [
            (t, b) for t, b in self._unknown_recent if t >= cutoff
        ]
        for _, prev in self._unknown_recent:
            if _bbox_iou(prev, bbox) >= UNKNOWN_DEDUP_IOU:
                return True
        return False

    def _record_unknown(self, bbox: tuple, now: datetime):
        self._unknown_recent.append((now.timestamp(), bbox))
        # Cap size as a safety net — IoU is O(N) per check
        if len(self._unknown_recent) > 32:
            self._unknown_recent = self._unknown_recent[-32:]

    @staticmethod
    def _annotate(frame: np.ndarray, faces: List["FaceResult"]) -> np.ndarray:
        """
        Aesthetic annotation : filled name bar above the bbox, confidence %
        in the bottom-right corner of the bar, thick rectangle in the colour
        that matches the confidence level. (Q6 / Q8 of the v3 plan.)
        """
        import time
        font = cv2.FONT_HERSHEY_SIMPLEX
        for face in faces:
            top, right, bottom, left = face.location
            color = _CONF_BGR.get(face.confidence_level, (0, 0, 255))

            # ── Bbox épaisse (3 px) ──
            cv2.rectangle(frame, (left, top), (right, bottom), color, 3)

            if face.is_known:
                # ── Bandeau plein au-dessus avec nom + confidence ──
                name = face.name
                conf_pct = f"{int(round(face.confidence * 100))}%"
                label = name
                (w_name, h_name), baseline = cv2.getTextSize(
                    label, font, 0.6, 2
                )
                (w_pct,  h_pct),  _        = cv2.getTextSize(
                    conf_pct, font, 0.5, 1
                )

                # Bar dimensions
                bar_h = max(h_name, h_pct) + 12
                bar_w = right - left
                bar_top = max(0, top - bar_h - 2)
                # Background fill
                cv2.rectangle(
                    frame, (left, bar_top),
                    (right, bar_top + bar_h),
                    color, -1,
                )
                # Name in dark text on coloured bar
                cv2.putText(
                    frame, label,
                    (left + 8, bar_top + bar_h - 8),
                    font, 0.6, (10, 10, 10), 2, cv2.LINE_AA,
                )
                # Confidence right-aligned
                cv2.putText(
                    frame, conf_pct,
                    (right - w_pct - 8, bar_top + bar_h - 8),
                    font, 0.5, (10, 10, 10), 1, cv2.LINE_AA,
                )
            else:
                # Unknown : red bar with "?"
                cv2.rectangle(
                    frame, (left, max(0, top - 26)),
                    (right, top), color, -1,
                )
                cv2.putText(
                    frame, "INCONNU",
                    (left + 8, top - 8),
                    font, 0.55, (255, 255, 255), 2, cv2.LINE_AA,
                )
        return frame
