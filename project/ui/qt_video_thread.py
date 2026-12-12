"""
Phase 2 Qt: Video capture + processing thread.

Owns: CameraManager, MediaPipe FaceMesh (HeadPoseEstimator), per-student analyzers.
Mutates: the ConcentrationTracker passed in from the main thread (only this
         thread writes to it, so no lock is needed).
Emits:   frame_ready(QImage, ClassStateSnapshot), error_occurred(str),
         camera_status_changed(str), finished_processing().

Architecture rules (locked spec) :
  * No cv2.imshow / cv2.namedWindow / cv2.waitKey anywhere.
  * No shared-state mutation across threads — UI reads ClassStateSnapshot copies.
  * Frame is np.ascontiguousarray + qimg.copy() before emit.
"""

from __future__ import annotations

import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Optional, TYPE_CHECKING

import cv2
import numpy as np
from PyQt6.QtCore import QThread, pyqtSignal
from PyQt6.QtGui import QImage

project_root = Path(__file__).parent.parent
if str(project_root) not in sys.path:
    sys.path.insert(0, str(project_root))

from config.concentration_settings import (
    CONC_FACE_SCALE, CONC_PROCESS_EVERY_N_FRAMES,
    CONCENTRATION_CAMERA_WIDTH, CONCENTRATION_CAMERA_HEIGHT, CONCENTRATION_CAMERA_FPS,
)
from core.camera_manager import CameraManager
from core.head_pose_estimator import HeadPoseEstimator
from core.eye_state_detector import EyeStateDetector
from core.attention_analyzer import AttentionAnalyzer
from core.face_matcher import match_faces_to_students
from data.concentration_models import EngagementLevel

if TYPE_CHECKING:
    from core.concentration_tracker import ConcentrationTracker
    from core.face_recognition import FaceRecognizer
    from data.database import Database


_LEVEL_BGR = {
    EngagementLevel.HIGH:   (0, 200, 0),
    EngagementLevel.MEDIUM: (0, 200, 255),
    EngagementLevel.LOW:    (0, 0, 255),
    EngagementLevel.NONE:   (0, 0, 200),
}


def frame_to_qimage(frame: np.ndarray) -> QImage:
    """BGR ndarray → QImage(Format_BGR888). Returned image owns its buffer."""
    contig = np.ascontiguousarray(frame)
    h, w = contig.shape[:2]
    qimg = QImage(contig.data, w, h, contig.strides[0], QImage.Format.Format_BGR888)
    return qimg.copy()


class VideoThread(QThread):
    """Capture → process → annotate → emit. Stops on `stop()`."""

    frame_ready = pyqtSignal(QImage, object)        # (QImage, ClassStateSnapshot)
    error_occurred = pyqtSignal(str)
    camera_status_changed = pyqtSignal(str)
    finished_processing = pyqtSignal()

    def __init__(
        self,
        camera_source,
        tracker: "ConcentrationTracker",
        recognizer: "FaceRecognizer",
        db: Optional["Database"] = None,
        parent=None,
    ):
        super().__init__(parent)
        self.camera_source = camera_source
        self.tracker = tracker
        self.recognizer = recognizer
        self.db = db

        self._running = False
        self._is_paused = False
        self._reconnect_requested = False

        self._pose_estimator: Optional[HeadPoseEstimator] = None
        self._camera: Optional[CameraManager] = None
        self._student_analyzers: dict = {}
        self._last_status: str = ""

        self._fps: float = 0.0
        self._latency_ms: float = 0.0

    # ------------------------ public, thread-safe API ------------------------

    def stop(self):
        self._running = False

    def pause(self, paused: bool):
        self._is_paused = bool(paused)

    def request_reconnect(self):
        self._reconnect_requested = True

    @property
    def is_paused(self) -> bool:
        return self._is_paused

    # --------------------------------- run -----------------------------------

    def run(self):
        self._running = True

        try:
            self._pose_estimator = HeadPoseEstimator()
        except Exception as e:
            self.error_occurred.emit(f"MediaPipe init failed: {e}")
            self.finished_processing.emit()
            return

        self._camera = CameraManager(
            self.camera_source,
            width=CONCENTRATION_CAMERA_WIDTH,
            height=CONCENTRATION_CAMERA_HEIGHT,
            fps=CONCENTRATION_CAMERA_FPS,
        )
        if not self._camera.connect():
            self.error_occurred.emit(f"Cannot open camera: {self.camera_source!r}")
            self._safe_close()
            self.finished_processing.emit()
            return

        self._emit_status_if_changed()

        frame_count = 0
        fps_frame_count = 0
        last_fps_time = time.time()

        try:
            while self._running:
                if self._reconnect_requested:
                    self._reconnect_requested = False
                    self._camera.reconnect()
                    self._emit_status_if_changed()

                t0 = time.time()
                ret, frame = self._camera.read_frame()
                if not ret:
                    self._emit_status_if_changed()
                    self.msleep(50)
                    continue
                self._emit_status_if_changed()

                frame_count += 1
                fps_frame_count += 1

                h, w = frame.shape[:2]
                should_process = (
                    frame_count % CONC_PROCESS_EVERY_N_FRAMES == 0
                    and not self._is_paused
                )
                if should_process:
                    self._process_frame(frame, w, h)

                annotated = self._annotate(frame)

                if time.time() - last_fps_time >= 1.0:
                    self._fps = fps_frame_count / (time.time() - last_fps_time)
                    fps_frame_count = 0
                    last_fps_time = time.time()
                    if self._fps > 0:
                        self.tracker.update_fps(self._fps / CONC_PROCESS_EVERY_N_FRAMES)

                self._latency_ms = (time.time() - t0) * 1000.0

                snapshot = self.tracker.get_class_state(
                    db=self.db, fps=self._fps, latency_ms=self._latency_ms,
                )
                qimg = frame_to_qimage(annotated)
                self.frame_ready.emit(qimg, snapshot)
        except Exception as e:
            self.error_occurred.emit(f"Video loop crashed: {type(e).__name__}: {e}")
        finally:
            self._safe_close()
            self.finished_processing.emit()

    # ----------------------------- internals ---------------------------------

    def _safe_close(self):
        try:
            if self._pose_estimator is not None:
                self._pose_estimator.close()
        except Exception:
            pass
        try:
            if self._camera is not None:
                self._camera.release()
        except Exception:
            pass

    def _emit_status_if_changed(self):
        if self._camera is None:
            return
        s = self._camera.status
        if s != self._last_status:
            self._last_status = s
            self.camera_status_changed.emit(s)

    def _process_frame(self, frame: np.ndarray, w: int, h: int):
        """Heavy CV pipeline — preserves the legacy logic from main_concentration.py."""
        now = datetime.now()
        try:
            poses, mp_results = self._pose_estimator.estimate_poses(frame)

            small = cv2.resize(frame, (0, 0), fx=CONC_FACE_SCALE, fy=CONC_FACE_SCALE)
            face_results = self.recognizer.identify_faces(small)

            inv = 1.0 / CONC_FACE_SCALE
            for fr in face_results:
                t, r, b, l = fr.location
                fr.location = (round(t * inv), round(r * inv), round(b * inv), round(l * inv))

            if not (mp_results and mp_results.multi_face_landmarks):
                return

            matches = match_faces_to_students(
                face_results, mp_results.multi_face_landmarks, w, h
            )

            for match in matches:
                name = match.name
                mp_idx = match.mp_index

                if name not in self._student_analyzers:
                    self._student_analyzers[name] = {
                        "attention": AttentionAnalyzer(),
                        "eye": EyeStateDetector(student_name=name),
                    }
                attn = self._student_analyzers[name]["attention"]
                eye_det = self._student_analyzers[name]["eye"]

                pose = poses[mp_idx] if mp_idx < len(poses) else None
                lm = mp_results.multi_face_landmarks[mp_idx].landmark
                eye_metrics = eye_det.detect(lm, w, h, head_pose=pose, has_iris=True)
                score = attn.calculate_attention(pose, eye_metrics, now=now)
                level = attn.classify_engagement(score)

                self.tracker.update_student(
                    student_name=name, attention_score=score,
                    head_pose=pose, eye_metrics=eye_metrics,
                    engagement_level=level, face_location=match.face_location,
                    now=now,
                )
        except Exception as e:
            self.error_occurred.emit(f"Process failure: {type(e).__name__}: {e}")

    def _annotate(self, frame: np.ndarray) -> np.ndarray:
        """Just face rectangles — the dashboard widget owns all other UI."""
        for _, st in self.tracker.class_state.student_states.items():
            if st.face_location is None or st.total_measurements == 0:
                continue
            top, right, bottom, left = st.face_location
            color = _LEVEL_BGR.get(st.current_level, (0, 200, 255))
            cv2.rectangle(frame, (left, top), (right, bottom), color, 2)
        return frame
