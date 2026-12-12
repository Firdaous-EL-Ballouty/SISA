# ui/qt_fraud_thread.py
"""
Phase 3 — Fraud detection QThread.

Mirrors VideoThread's architecture exactly:
  - No cv2.imshow / cv2.namedWindow / cv2.waitKey
  - No shared-state mutation across threads
  - Frame is np.ascontiguousarray + qimg.copy() before emit
  - Writes to DB directly (WAL+timeout via NC1 fix)

Per-frame pipeline (every N frames, adaptive):
  1. FaceIdentityTracker.update()      → {nom: bbox}
  2. YoloDetector.analyser(full_frame) → all forbidden objects + bboxes
  3. For each tracked student:
     a. Crop frame to student bbox + padding
     b. BehaviorExtractor.extraire(crop) → 7 features
     c. Attribute YOLO objects via best_student_for_object()
     d. CompositeScoreEngine.calculer() → score, level
     e. features_vers_vecteur() + TemporalBuffer.ajouter()
     f. LSTMFraudDetector.predire()    → lstm_level
     g. AnomalyDetector.analyser()     → est_anormal
     h. FusionEngine.fusionner()       → final_level
     i. AlertManager.generer()         → incident | None
     j. If incident + High: EvidenceManager.capturer()
     k. DB write + emit fraud_event signal

Signals:
  frame_ready(QImage, dict)  annotated frame + per-student summary
  fraud_event(dict)          new incident (for live table in UI)
  error_occurred(str)
  camera_status_changed(str)
  finished_processing()
"""

from __future__ import annotations

import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Optional, TYPE_CHECKING

import cv2
import numpy as np
from PyQt6.QtCore import QThread, pyqtSignal
from PyQt6.QtGui import QImage

project_root = Path(__file__).parent.parent
if str(project_root) not in sys.path:
    sys.path.insert(0, str(project_root))

from config.settings_phase3 import (
    FRAUD_CAMERA_SOURCE,
    FRAUD_FRAME_WIDTH, FRAUD_FRAME_HEIGHT, FRAUD_FPS_TARGET,
    FRAUD_PROCESS_EVERY_N_FRAMES,
    FRAUD_TARGET_ANALYSIS_MS,
    FRAUD_FACE_BBOX_PADDING,
)
from core.camera_manager       import CameraManager
from core.face_identity_tracker import (
    FaceIdentityTracker, best_student_for_object, pad_bbox,
)
from detection.composite_score  import CompositeScoreEngine
from detection.lstm_model        import LSTMFraudDetector, TemporalBuffer, features_vers_vecteur
from detection.isolation_forest  import AnomalyDetector
from detection.fusion_engine     import FusionEngine
from alerts.alert_manager        import AlertManager
from alerts.evidence_manager     import EvidenceManager

if TYPE_CHECKING:
    from core.face_recognition import FaceRecognizer
    from data.database         import Database


# ── Risk level colours (BGR) ──────────────────────────────────────────────────
_RISK_BGR = {
    "High":   (0,   0,   220),
    "Medium": (0, 140,   255),
    "Low":    (0,   200,   0),
}


def frame_to_qimage(frame: np.ndarray) -> QImage:
    """BGR ndarray → QImage(Format_BGR888). Returned image owns its buffer."""
    contig = np.ascontiguousarray(frame)
    h, w   = contig.shape[:2]
    qimg   = QImage(contig.data, w, h, contig.strides[0],
                    QImage.Format.Format_BGR888)
    return qimg.copy()


# ── Per-student detection state ───────────────────────────────────────────────

@dataclass
class _StudentState:
    """All per-student mutable detection state (C9 fix: one instance per student)."""
    nom:        str
    extractor:  object                = field(default=None)   # BehaviorExtractor
    buffer:     TemporalBuffer        = field(default_factory=TemporalBuffer)
    lstm:       LSTMFraudDetector     = field(default_factory=LSTMFraudDetector)
    iso:        AnomalyDetector       = field(default_factory=AnomalyDetector)
    last_level: str                   = "Low"


# ── Fraud QThread ─────────────────────────────────────────────────────────────

class FraudThread(QThread):
    """Capture → detect → annotate → emit. Stopped by stop()."""

    frame_ready          = pyqtSignal(QImage, dict)   # annotated frame + summary
    fraud_event          = pyqtSignal(dict)            # new incident
    error_occurred       = pyqtSignal(str)
    camera_status_changed = pyqtSignal(str)
    finished_processing  = pyqtSignal()

    def __init__(
        self,
        session_id:    str,
        recognizer:    "FaceRecognizer",
        db:            "Database",
        camera_source  = None,
        parent         = None,
    ) -> None:
        super().__init__(parent)
        self.session_id    = session_id
        self.recognizer    = recognizer
        self.db            = db
        self.camera_source = camera_source if camera_source is not None \
                             else FRAUD_CAMERA_SOURCE

        self._running    = False
        self._is_paused  = False
        self._last_status: str = ""

        # skip counter: starts at FRAUD_PROCESS_EVERY_N_FRAMES, self-tunes
        self._skip_n = FRAUD_PROCESS_EVERY_N_FRAMES

        # Pipeline components (initialised in run())
        self._id_tracker:    Optional[FaceIdentityTracker] = None
        self._yolo           = None           # YoloDetector (lazy — needs TF/ultralytics)
        self._composite      = CompositeScoreEngine()
        self._fusion         = FusionEngine()
        self._alert_mgr      = AlertManager()
        self._evidence_mgr   = EvidenceManager()
        self._camera:        Optional[CameraManager] = None

        # Per-student state registry
        self._students: Dict[str, _StudentState] = {}

        # Stats
        self._fps:        float = 0.0
        self._latency_ms: float = 0.0

    # ── Public thread-safe API ────────────────────────────────────────────────

    def stop(self) -> None:
        self._running = False

    def pause(self, paused: bool) -> None:
        self._is_paused = bool(paused)

    @property
    def is_paused(self) -> bool:
        return self._is_paused

    # ── Main run loop ─────────────────────────────────────────────────────────

    def run(self) -> None:
        self._running = True

        # Lazy import YoloDetector (requires ultralytics — may not be installed)
        try:
            from detection.yolo_detector import YoloDetector
            self._yolo = YoloDetector()
        except Exception as exc:
            self.error_occurred.emit(
                f"YoloDetector init failed: {exc}\n"
                "  Install ultralytics and ensure yolov8n.pt is in models/"
            )
            self.finished_processing.emit()
            return

        # Identity tracker (uses Phase 1 recognizer)
        self._id_tracker = FaceIdentityTracker(self.recognizer)

        # Camera
        self._camera = CameraManager(
            self.camera_source,
            width=FRAUD_FRAME_WIDTH,
            height=FRAUD_FRAME_HEIGHT,
            fps=FRAUD_FPS_TARGET,
        )
        if not self._camera.connect():
            self.error_occurred.emit(
                f"Cannot open fraud camera: {self.camera_source!r}"
            )
            self._safe_close()
            self.finished_processing.emit()
            return

        self._emit_status_if_changed()

        frame_count     = 0
        fps_frames      = 0
        last_fps_time   = time.time()
        first_frame_done = False

        try:
            while self._running:
                t0 = time.time()

                ret, frame = self._camera.read_frame()
                if not ret:
                    self._emit_status_if_changed()
                    self.msleep(50)
                    continue
                self._emit_status_if_changed()

                frame_count += 1
                fps_frames  += 1

                should_process = (
                    frame_count % self._skip_n == 0
                    and not self._is_paused
                )

                summary: dict = {
                    "students":    {},
                    "fps":         self._fps,
                    "latency_ms":  self._latency_ms,
                    "frame_count": frame_count,
                    "skip_n":      self._skip_n,
                }

                if should_process:
                    # Force re-ID on very first processed frame
                    if not first_frame_done:
                        self._id_tracker.force_reid(frame)
                        first_frame_done = True

                    t_proc = time.time()
                    self._process_frame(frame, summary)

                    # Adaptive skip (NC10 fix)
                    elapsed_ms = (time.time() - t_proc) * 1000
                    self._adapt_skip(elapsed_ms)
                    self._latency_ms = elapsed_ms

                # FPS counter
                if time.time() - last_fps_time >= 1.0:
                    self._fps = fps_frames / (time.time() - last_fps_time)
                    fps_frames    = 0
                    last_fps_time = time.time()
                    summary["fps"] = self._fps

                annotated = self._annotate(frame, summary)
                qimg      = frame_to_qimage(annotated)
                self.frame_ready.emit(qimg, summary)

        except Exception as exc:
            self.error_occurred.emit(
                f"Fraud loop crashed: {type(exc).__name__}: {exc}"
            )
        finally:
            self._safe_close()
            self.finished_processing.emit()

    # ── Processing ────────────────────────────────────────────────────────────

    def _process_frame(self, frame: np.ndarray, summary: dict) -> None:
        """Full detection pipeline for one frame."""
        try:
            # 1. Identity + tracking
            bboxes = self._id_tracker.update(frame)   # {nom: (x1,y1,x2,y2)}

            # 2. YOLO on full frame (one call for all students)
            yolo_result = self._yolo.analyser(frame)

            # 3. Per-student pipeline
            for nom, bbox in bboxes.items():
                state = self._get_or_create_student(nom)

                # Crop to student region (padded, boundary-clamped)
                crop = self._crop_student(frame, bbox)
                if crop is None or crop.size == 0:
                    continue

                # 3a. Behaviour features from MediaPipe
                features = None
                if state.extractor is not None:
                    try:
                        features = state.extractor.extraire(crop)
                    except Exception:
                        features = None

                if features is None:
                    summary["students"][nom] = {
                        "risk_level": state.last_level,
                        "bbox":       bbox,
                        "fraud_type": None,
                    }
                    continue

                # 3b. Attribute YOLO objects to this student
                student_yolo = self._attribute_yolo(nom, bbox, yolo_result)

                # 3c. Composite score
                score, comp_level, _ = self._composite.calculer(
                    features, student_yolo
                )

                # 3d. LSTM — normalise + buffer + predict
                vector = features_vers_vecteur(features, student_yolo)
                state.buffer.ajouter(vector)

                lstm_level, lstm_conf = ("Low", 0.0)
                if state.buffer.est_plein():
                    lstm_level, lstm_conf = state.lstm.predire(
                        state.buffer.obtenir()
                    )

                # 3e. Isolation Forest
                est_anormal, _ = state.iso.analyser(vector)

                # 3f. Fusion
                final_level, _ = self._fusion.fusionner(
                    student_yolo, score, comp_level, lstm_level, est_anormal
                )
                state.last_level = final_level

                # 3g. Alert + evidence + DB write
                fraud_type = (
                    student_yolo["type_objet"]
                    if student_yolo["objet_detecte"]
                    else f"comportement_{final_level.lower()}"
                )
                confidence = max(score, lstm_conf)

                incident = self._alert_mgr.generer(
                    nom, final_level, fraud_type, confidence, self.session_id
                )
                if incident:
                    if final_level == "High":
                        proof = self._evidence_mgr.capturer(
                            frame, nom, fraud_type, self.session_id
                        )
                        incident["proof_path"] = proof

                    row_id = self.db.save_fraud_event(incident)
                    incident["id"] = row_id
                    self.fraud_event.emit(dict(incident))

                summary["students"][nom] = {
                    "risk_level": final_level,
                    "bbox":       bbox,
                    "fraud_type": fraud_type if final_level != "Low" else None,
                    "score":      round(score, 3),
                    "lstm_fill":  state.buffer.progression(),
                }

        except Exception as exc:
            self.error_occurred.emit(
                f"Frame process error: {type(exc).__name__}: {exc}"
            )

    # ── Helpers ───────────────────────────────────────────────────────────────

    def _get_or_create_student(self, nom: str) -> _StudentState:
        """
        Lazily create per-student detection state (C9 fix).
        BehaviorExtractor is instantiated here — one instance per student.
        """
        if nom not in self._students:
            extractor = None
            try:
                from detection.behavior_extractor import BehaviorExtractor
                extractor = BehaviorExtractor()
            except Exception:
                pass   # mediapipe unavailable — features will be None

            lstm = LSTMFraudDetector()
            lstm.charger()                  # graceful fallback if model missing
            iso  = AnomalyDetector()
            iso.charger()

            self._students[nom] = _StudentState(
                nom=nom, extractor=extractor, lstm=lstm, iso=iso
            )
        return self._students[nom]

    def _crop_student(
        self, frame: np.ndarray, bbox: tuple
    ) -> Optional[np.ndarray]:
        """Crop frame to padded student bbox, clamped to frame bounds."""
        padded = pad_bbox(bbox, frame.shape, FRAUD_FACE_BBOX_PADDING)
        x1, y1, x2, y2 = padded
        if x2 <= x1 or y2 <= y1:
            return None
        return frame[y1:y2, x1:x2]

    def _attribute_yolo(
        self, nom: str, bbox: tuple, yolo_result: dict
    ) -> dict:
        """
        Build a student-specific YOLO result by finding which forbidden
        objects spatially overlap this student's bbox (NC2 fix).
        """
        student_objs = [
            obj for obj in yolo_result.get("objets_interdits", [])
            if best_student_for_object({nom: bbox}, tuple(obj["boite"])) == nom
        ]

        if not student_objs:
            return {
                "objet_detecte":    False,
                "type_objet":       None,
                "confiance":        0.0,
                "boite":            None,
                "objets_interdits": [],
            }

        best = max(student_objs, key=lambda o: o["confiance"])
        return {
            "objet_detecte":    True,
            "type_objet":       best["type_objet"],
            "confiance":        best["confiance"],
            "boite":            best["boite"],
            "objets_interdits": student_objs,
        }

    def _adapt_skip(self, elapsed_ms: float) -> None:
        """
        NC10 adaptive frame skip:
        if processing is too slow, increase skip; if fast, try to decrease.
        """
        if elapsed_ms > FRAUD_TARGET_ANALYSIS_MS * 1.3:
            self._skip_n = min(self._skip_n + 1, 10)
        elif elapsed_ms < FRAUD_TARGET_ANALYSIS_MS * 0.7 and self._skip_n > 1:
            self._skip_n = max(self._skip_n - 1, 1)

    def _annotate(self, frame: np.ndarray, summary: dict) -> np.ndarray:
        """Draw student bboxes and risk overlays on the frame."""
        for nom, info in summary.get("students", {}).items():
            bbox  = info.get("bbox")
            level = info.get("risk_level", "Low")
            if bbox is None:
                continue
            x1, y1, x2, y2 = bbox
            color = _RISK_BGR.get(level, (0, 200, 0))
            cv2.rectangle(frame, (x1, y1), (x2, y2), color, 2)
            label = f"{nom} [{level}]"
            if info.get("fraud_type") and level != "Low":
                label += f" {info['fraud_type']}"
            (tw, th), _ = cv2.getTextSize(
                label, cv2.FONT_HERSHEY_SIMPLEX, 0.55, 1
            )
            cv2.rectangle(frame, (x1, y1 - th - 6), (x1 + tw + 4, y1),
                          color, -1)
            cv2.putText(frame, label, (x1 + 2, y1 - 3),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 255, 255), 1)

        # FPS + skip overlay
        cv2.putText(
            frame,
            f"FPS:{self._fps:.1f}  skip:{self._skip_n}  "
            f"lat:{self._latency_ms:.0f}ms",
            (6, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (200, 200, 200), 1,
        )
        return frame

    def _emit_status_if_changed(self) -> None:
        if self._camera is None:
            return
        s = self._camera.status
        if s != self._last_status:
            self._last_status = s
            self.camera_status_changed.emit(s)

    def _safe_close(self) -> None:
        # Close per-student MediaPipe extractors
        for state in self._students.values():
            if state.extractor is not None:
                try:
                    state.extractor.fermer()
                except Exception:
                    pass
        self._students.clear()

        # Release identity tracker
        if self._id_tracker is not None:
            try:
                self._id_tracker.reset()
            except Exception:
                pass

        # Release camera
        if self._camera is not None:
            try:
                self._camera.release()
            except Exception:
                pass
