# core/face_identity_tracker.py
"""
Phase 3 — Multi-student face identity tracker.

Responsibilities:
  1. Re-identify up to N students every FRAUD_REID_INTERVAL_SEC seconds
     using Phase 1's FaceRecognizer (shared instance in combined mode,
     fresh instance in standalone mode).
  2. Track each student between re-IDs using OpenCV TrackerCSRT
     (fast, accurate short-term tracking without repeated face encoding).
  3. Provide a per-frame dict  {nom: (x1, y1, x2, y2)}  to the fraud thread.
  4. Attribute YOLO-detected forbidden objects to specific students
     via bounding-box spatial overlap (C8 / NC2 fix).

Coordinate convention used internally: (x1, y1, x2, y2) = (left, top, right, bottom).
FaceResult.location from Phase 1 is (top, right, bottom, left) — converted on entry.
OpenCV TrackerCSRT uses (x, y, w, h) — converted at tracker init/update.
"""

from __future__ import annotations

import time
import threading
import cv2
import numpy as np
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from config.settings_phase3 import (
    FRAUD_REID_INTERVAL_SEC,
    FRAUD_MAX_STUDENTS,
    FRAUD_FACE_BBOX_PADDING,
)


# ── Coordinate helpers (C8 fix) ───────────────────────────────────────────────

def face_result_to_xyxy(location: Tuple[int,int,int,int]) -> Tuple[int,int,int,int]:
    """Convert FaceResult.location (top, right, bottom, left) → (x1, y1, x2, y2)."""
    top, right, bottom, left = location
    return left, top, right, bottom


def xyxy_to_xywh(bbox: Tuple[int,int,int,int]) -> Tuple[int,int,int,int]:
    """Convert (x1,y1,x2,y2) → (x,y,w,h) for OpenCV tracker init."""
    x1, y1, x2, y2 = bbox
    return x1, y1, max(x2 - x1, 1), max(y2 - y1, 1)


def xywh_to_xyxy(xywh: Tuple) -> Tuple[int,int,int,int]:
    """Convert OpenCV tracker output (x,y,w,h) → (x1,y1,x2,y2)."""
    x, y, w, h = (int(v) for v in xywh)
    return x, y, x + w, y + h


def pad_bbox(bbox: Tuple[int,int,int,int],
             frame_shape: Tuple[int,...],
             pad: int = FRAUD_FACE_BBOX_PADDING) -> Tuple[int,int,int,int]:
    """
    Expand a face bbox by `pad` pixels on each side, clamped to frame bounds.
    Used to give MediaPipe enough context around a cropped student face.
    """
    h, w = frame_shape[:2]
    x1, y1, x2, y2 = bbox
    return (
        max(0,     x1 - pad),
        max(0,     y1 - pad),
        min(w - 1, x2 + pad),
        min(h - 1, y2 + pad),
    )


def boxes_overlap(
    box_a: Tuple[int,int,int,int],
    box_b: Tuple[int,int,int,int],
    threshold: float = 0.25,
) -> bool:
    """
    True if box_b overlaps box_a by at least `threshold` of box_b's area.
    Used to decide if a YOLO-detected object belongs to a specific student.
    """
    ax1, ay1, ax2, ay2 = box_a
    bx1, by1, bx2, by2 = box_b
    ix1, iy1 = max(ax1, bx1), max(ay1, by1)
    ix2, iy2 = min(ax2, bx2), min(ay2, by2)
    if ix2 <= ix1 or iy2 <= iy1:
        return False
    inter   = (ix2 - ix1) * (iy2 - iy1)
    b_area  = max((bx2 - bx1) * (by2 - by1), 1)
    return (inter / b_area) >= threshold


def best_student_for_object(
    student_bboxes: Dict[str, Tuple[int,int,int,int]],
    obj_bbox:       Tuple[int,int,int,int],
) -> Optional[str]:
    """
    Return the student whose face bbox best overlaps with obj_bbox,
    or None if no overlap exceeds the threshold.

    Picks best match (NC2 fix: avoids attributing one object to two students).
    """
    best_nom:    Optional[str]   = None
    best_overlap: float          = 0.0

    ax1, ay1, ax2, ay2 = obj_bbox
    b_area = max((ax2 - ax1) * (ay2 - ay1), 1)

    for nom, sbbox in student_bboxes.items():
        sx1, sy1, sx2, sy2 = sbbox
        ix1, iy1 = max(ax1, sx1), max(ay1, sy1)
        ix2, iy2 = min(ax2, sx2), min(ay2, sy2)
        if ix2 <= ix1 or iy2 <= iy1:
            continue
        overlap = (ix2 - ix1) * (iy2 - iy1) / b_area
        if overlap > best_overlap:
            best_overlap = overlap
            best_nom     = nom

    return best_nom if best_overlap >= 0.25 else None


# ── Per-student tracking entry ────────────────────────────────────────────────

def _make_tracker() -> cv2.Tracker:
    """Create a CSRT tracker (falls back to KCF if CSRT unavailable)."""
    if hasattr(cv2, "TrackerCSRT_create"):
        return cv2.TrackerCSRT_create()
    if hasattr(cv2, "TrackerKCF_create"):
        return cv2.TrackerKCF_create()
    raise RuntimeError("No suitable OpenCV tracker found (need CSRT or KCF).")


@dataclass
class _StudentEntry:
    nom:         str
    bbox:        Optional[Tuple[int,int,int,int]] = None   # (x1,y1,x2,y2)
    tracker:     Optional[cv2.Tracker]            = None
    track_ok:    bool                             = False
    last_seen:   float                            = field(default_factory=time.time)
    reid_count:  int                              = 0       # how many re-IDs confirmed


# ── Main tracker class ────────────────────────────────────────────────────────

class FaceIdentityTracker:
    """
    Tracks up to FRAUD_MAX_STUDENTS students in the fraud camera frame.

    Thread model: designed to be called from a single QThread (qt_fraud_thread).
    The background re-ID fires in that same thread when the interval elapses;
    no extra threads are spawned here.

    Usage (inside qt_fraud_thread):
        tracker = FaceIdentityTracker(recognizer)
        ...
        # each frame:
        bboxes = tracker.update(frame)   # {nom: (x1,y1,x2,y2)}
        for nom, bbox in bboxes.items():
            crop = frame[y1:y2, x1:x2]  # per-student crop for MediaPipe
    """

    def __init__(
        self,
        recognizer,                          # Phase 1 FaceRecognizer instance
        max_students:     int   = FRAUD_MAX_STUDENTS,
        reid_interval:    float = float(FRAUD_REID_INTERVAL_SEC),
        lost_timeout_sec: float = 10.0,      # drop student after N sec with no track
    ) -> None:
        self._recognizer      = recognizer
        self._max_students    = max_students
        self._reid_interval   = reid_interval
        self._lost_timeout    = lost_timeout_sec

        self._students:   Dict[str, _StudentEntry] = {}
        self._last_reid:  float = 0.0             # epoch time of last re-ID

    # ── Public API ────────────────────────────────────────────────────────────

    def update(self, frame: np.ndarray) -> Dict[str, Tuple[int,int,int,int]]:
        """
        Process one frame:
          1. If re-ID interval elapsed → run FaceRecognizer, refresh bboxes.
          2. Otherwise → update CSRT trackers for each student.
          3. Prune students who have been lost for > lost_timeout_sec.

        Returns {nom: (x1, y1, x2, y2)} for all currently tracked students.
        """
        now = time.time()

        # Re-identification step
        if now - self._last_reid >= self._reid_interval:
            self._run_reid(frame)
            self._last_reid = now
        else:
            self._update_trackers(frame)

        # Prune lost students
        lost = [
            nom for nom, s in self._students.items()
            if not s.track_ok and (now - s.last_seen) > self._lost_timeout
        ]
        for nom in lost:
            del self._students[nom]

        return {
            nom: s.bbox
            for nom, s in self._students.items()
            if s.bbox is not None and s.track_ok
        }

    def force_reid(self, frame: np.ndarray) -> None:
        """Force immediate re-identification (call at session start)."""
        self._run_reid(frame)
        self._last_reid = time.time()

    @property
    def tracked_students(self) -> List[str]:
        """Names of all currently tracked students."""
        return [n for n, s in self._students.items() if s.bbox is not None]

    def reset(self) -> None:
        """Clear all tracked students (call on session end)."""
        self._students.clear()
        self._last_reid = 0.0

    # ── Private helpers ───────────────────────────────────────────────────────

    def _run_reid(self, frame: np.ndarray) -> None:
        """
        Run FaceRecognizer on the full frame.
        Update existing student entries; add new ones up to max_students.
        """
        try:
            results = self._recognizer.identify_faces(frame)
        except Exception as exc:
            print(f"[FaceIdentityTracker] re-ID failed: {exc}")
            return

        seen_this_reid = set()

        for fr in results:
            if not fr.is_known or fr.name == "Unknown":
                continue

            nom  = fr.name
            bbox = face_result_to_xyxy(fr.location)   # C8: convert coords
            seen_this_reid.add(nom)

            if nom in self._students:
                # Update existing entry
                entry = self._students[nom]
                entry.bbox       = bbox
                entry.track_ok   = True
                entry.last_seen  = time.time()
                entry.reid_count += 1
                # Reinitialise tracker with fresh bbox
                entry.tracker = _make_tracker()
                entry.tracker.init(frame, xyxy_to_xywh(bbox))
            else:
                # New student — respect max cap
                if len(self._students) >= self._max_students:
                    continue
                tracker = _make_tracker()
                tracker.init(frame, xyxy_to_xywh(bbox))
                self._students[nom] = _StudentEntry(
                    nom       = nom,
                    bbox      = bbox,
                    tracker   = tracker,
                    track_ok  = True,
                    last_seen = time.time(),
                    reid_count= 1,
                )

        # Mark students not seen in this re-ID as unconfirmed
        # (they may be temporarily occluded; tracker keeps them until timeout)
        for nom, entry in self._students.items():
            if nom not in seen_this_reid:
                entry.reid_count = max(0, entry.reid_count - 1)

    def _update_trackers(self, frame: np.ndarray) -> None:
        """
        Update all CSRT trackers for the current frame.
        Sets track_ok=False on tracker failure.
        """
        for entry in self._students.values():
            if entry.tracker is None or not entry.track_ok:
                continue
            try:
                ok, xywh = entry.tracker.update(frame)
                if ok:
                    entry.bbox      = xywh_to_xyxy(xywh)
                    entry.last_seen = time.time()
                else:
                    entry.track_ok = False
            except Exception:
                entry.track_ok = False
