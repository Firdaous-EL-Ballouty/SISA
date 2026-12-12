"""
Phase 2 v2: Head Pose Estimator
FIXES: #14 (FOV-based camera matrix), NaN safety, input clamping
"""

import cv2
import numpy as np
import mediapipe as mp
from typing import Optional, List, Tuple
import time
import math

import sys
from pathlib import Path
project_root = Path(__file__).parent.parent
if str(project_root) not in sys.path:
    sys.path.insert(0, str(project_root))

from config.concentration_settings import (
    NOSE_TIP, _PNP_LANDMARK_INDICES,
    get_face_3d_model_points, get_camera_matrix,
    MP_MAX_NUM_FACES, MP_MIN_DETECTION_CONFIDENCE,
    MP_MIN_TRACKING_CONFIDENCE, MP_REFINE_LANDMARKS
)
from data.concentration_models import HeadPose


class HeadPoseEstimator:
    """
    Estimates 3D head pose from facial landmarks using solvePnP.
    FIX #14: Uses FOV-based camera matrix.
    Thread Safety: NOT thread-safe.
    """

    def __init__(self):
        self.mp_face_mesh = mp.solutions.face_mesh
        self.face_mesh = self.mp_face_mesh.FaceMesh(
            static_image_mode=False,
            max_num_faces=MP_MAX_NUM_FACES,
            refine_landmarks=MP_REFINE_LANDMARKS,
            min_detection_confidence=MP_MIN_DETECTION_CONFIDENCE,
            min_tracking_confidence=MP_MIN_TRACKING_CONFIDENCE
        )
        self._camera_matrix: Optional[np.ndarray] = None
        self._dist_coeffs = np.zeros((4, 1), dtype=np.float64)
        self._frame_size: Optional[Tuple[int, int]] = None
        self._last_process_time: float = 0.0
        self._model_points = get_face_3d_model_points()

    def _ensure_camera_matrix(self, w: int, h: int) -> np.ndarray:
        """FIX #14: Use FOV-based focal length."""
        if self._camera_matrix is not None and self._frame_size == (w, h):
            return self._camera_matrix
        self._camera_matrix = get_camera_matrix(w, h)
        self._frame_size = (w, h)
        return self._camera_matrix

    def estimate_poses(self, frame: np.ndarray) -> Tuple[List[HeadPose], Optional[object]]:
        """
        Estimate head poses for ALL faces in the frame.
        FIX #3: Returns indexed list matching multi_face_landmarks order.
        """
        start = time.perf_counter()
        h, w = frame.shape[:2]
        cam = self._ensure_camera_matrix(w, h)

        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        rgb.flags.writeable = False
        results = self.face_mesh.process(rgb)

        poses: List[HeadPose] = []
        if not results.multi_face_landmarks:
            self._last_process_time = (time.perf_counter() - start) * 1000
            return poses, results

        for face_lm in results.multi_face_landmarks:
            pose = self._estimate_single_pose(face_lm.landmark, w, h, cam)
            poses.append(pose)  # Append even if None, to maintain index alignment

        self._last_process_time = (time.perf_counter() - start) * 1000
        return poses, results

    def _estimate_single_pose(self, landmarks, w: int, h: int,
                              cam: np.ndarray) -> Optional[HeadPose]:
        try:
            image_points = np.array([
                (landmarks[idx].x * w, landmarks[idx].y * h)
                for idx in _PNP_LANDMARK_INDICES
            ], dtype=np.float64)

            # NaN check
            if np.any(np.isnan(image_points)) or np.any(np.isinf(image_points)):
                return None

            ok, rvec, tvec = cv2.solvePnP(
                self._model_points, image_points, cam, self._dist_coeffs,
                flags=cv2.SOLVEPNP_ITERATIVE
            )
            if not ok:
                return None

            rmat, _ = cv2.Rodrigues(rvec)
            yaw, pitch, roll = self._rmat_to_euler(rmat)

            # NaN check on output
            if any(math.isnan(v) for v in (yaw, pitch, roll)):
                return None

            conf = self._confidence(landmarks)
            return HeadPose(yaw=round(yaw, 1), pitch=round(pitch, 1),
                           roll=round(roll, 1), confidence=round(conf, 3))
        except Exception:
            return None

    @staticmethod
    def _rmat_to_euler(R: np.ndarray) -> Tuple[float, float, float]:
        sy = np.sqrt(R[0, 0] ** 2 + R[1, 0] ** 2)
        if sy > 1e-6:
            pitch = np.arctan2(-R[2, 0], sy)
            yaw = np.arctan2(R[1, 0], R[0, 0])
            roll = np.arctan2(R[2, 1], R[2, 2])
        else:
            pitch = np.arctan2(-R[2, 0], sy)
            yaw = np.arctan2(-R[1, 2], R[1, 1])
            roll = 0.0
        return float(np.degrees(yaw)), float(np.degrees(pitch)), float(np.degrees(roll))

    @staticmethod
    def _confidence(landmarks) -> float:
        vis = []
        for idx in _PNP_LANDMARK_INDICES:
            if hasattr(landmarks[idx], 'visibility'):
                vis.append(landmarks[idx].visibility)
        return float(np.mean(vis)) if vis else 0.5

    def get_face_bounding_boxes(self, results, w: int, h: int) -> List[Tuple[int, int, int, int]]:
        boxes = []
        if not results or not results.multi_face_landmarks:
            return boxes
        for face_lm in results.multi_face_landmarks:
            xs = [lm.x * w for lm in face_lm.landmark]
            ys = [lm.y * h for lm in face_lm.landmark]
            mx = (max(xs) - min(xs)) * 0.15
            my = (max(ys) - min(ys)) * 0.15
            boxes.append((
                max(0, int(min(ys) - my)),
                min(w, int(max(xs) + mx)),
                min(h, int(max(ys) + my)),
                max(0, int(min(xs) - mx))
            ))
        return boxes

    @property
    def last_process_time_ms(self) -> float:
        return self._last_process_time

    def close(self):
        if self.face_mesh:
            self.face_mesh.close()
            self.face_mesh = None

    def __del__(self):
        self.close()
