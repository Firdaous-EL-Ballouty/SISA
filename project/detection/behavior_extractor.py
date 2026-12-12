# detection/behavior_extractor.py
"""
Phase 3 — Behavioural feature extraction using MediaPipe.

One instance per tracked student (C9 fix): each student gets their own
BehaviorExtractor so that gaze history and state are isolated.
Runs on a cropped frame region (student bbox ± padding) for performance.

Extracts 7 features per frame:
    1. head_yaw         — left/right head rotation (degrees)
    2. head_pitch       — up/down head tilt (degrees)
    3. gaze_x           — horizontal gaze direction (-1 to +1)
    4. gaze_y           — vertical gaze direction (-1 to +1)
    5. hand_visibility  — hands visible: 1.0=both, 0.5=one, 0.0=none
    6. body_lean_angle  — lateral body lean (degrees)
    7. gaze_alt_rate    — gaze direction changes per minute
"""

from __future__ import annotations

import time
import cv2
import numpy as np

try:
    import mediapipe as mp
    _mp_face = mp.solutions.face_mesh
    _mp_hand = mp.solutions.hands
    _mp_pose = mp.solutions.pose
    _MP_OK   = True
except (ImportError, AttributeError):
    _MP_OK = False

from config.settings_phase3 import (
    HEAD_YAW_MAX, HEAD_PITCH_MAX, BODY_LEAN_MAX, GAZE_ALT_MAX,
)


class BehaviorExtractor:
    """
    MediaPipe-based extractor for one student.
    Instantiate once per student; call extraire() on each cropped frame.
    Call fermer() when the student is no longer tracked.
    """

    def __init__(self) -> None:
        if not _MP_OK:
            raise RuntimeError(
                "mediapipe not available or mp.solutions missing.\n"
                "Install: pip install mediapipe==0.10.9"
            )

        # max_num_faces=1: one instance = one student's cropped region
        self.face_mesh = _mp_face.FaceMesh(
            max_num_faces=1,
            refine_landmarks=True,
            min_detection_confidence=0.5,
            min_tracking_confidence=0.5,
        )
        self.hands = _mp_hand.Hands(
            max_num_hands=2,
            min_detection_confidence=0.5,
            min_tracking_confidence=0.5,
        )
        self.pose = _mp_pose.Pose(
            min_detection_confidence=0.5,
            min_tracking_confidence=0.5,
        )

        # Per-instance gaze history — isolated from other students (C9 fix)
        self._gaze_history:  list[float] = []
        self._temps_debut:   float       = time.time()

    # ── Public API ───────────────────────────────────────────────────────────

    def extraire(self, frame: np.ndarray) -> dict | None:
        """
        Analyse a (cropped) frame and return the 7 feature dict,
        or None if no face is detected.
        """
        if frame is None or frame.size == 0:
            return None

        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        face_result = self.face_mesh.process(rgb)

        if not face_result.multi_face_landmarks:
            return None

        landmarks = face_result.multi_face_landmarks[0].landmark
        h, w      = frame.shape[:2]

        head_yaw, head_pitch = self._head_orientation(landmarks, h, w)
        gaze_x, gaze_y       = self._gaze_direction(landmarks)
        hand_vis             = self._hand_visibility(rgb)
        body_lean            = self._body_lean(rgb)
        gaze_alt             = self._gaze_alt_rate(gaze_x)

        return {
            "head_yaw":        round(head_yaw,   2),
            "head_pitch":      round(head_pitch,  2),
            "gaze_x":          round(gaze_x,      3),
            "gaze_y":          round(gaze_y,      3),
            "hand_visibility": round(hand_vis,    2),
            "body_lean_angle": round(body_lean,   2),
            "gaze_alt_rate":   round(gaze_alt,    2),
        }

    def fermer(self) -> None:
        """Release MediaPipe resources."""
        self.face_mesh.close()
        self.hands.close()
        self.pose.close()

    # ── Private helpers ──────────────────────────────────────────────────────

    def _head_orientation(self, lm, h: int, w: int) -> tuple[float, float]:
        """PnP-based yaw and pitch estimation."""
        pts2d = np.array([
            [lm[1].x   * w, lm[1].y   * h],   # nose tip
            [lm[152].x * w, lm[152].y  * h],   # chin
            [lm[33].x  * w, lm[33].y   * h],   # left eye corner
            [lm[263].x * w, lm[263].y  * h],   # right eye corner
            [lm[61].x  * w, lm[61].y   * h],   # left mouth corner
            [lm[291].x * w, lm[291].y  * h],   # right mouth corner
        ], dtype=np.float64)

        pts3d = np.array([
            [ 0.0,   0.0,   0.0  ],
            [ 0.0,  -63.6, -12.5 ],
            [-43.3, -32.7, -26.0 ],
            [ 43.3, -32.7, -26.0 ],
            [-28.9, -28.9, -24.1 ],
            [ 28.9, -28.9, -24.1 ],
        ], dtype=np.float64)

        focal  = float(w)
        cx, cy = w / 2.0, h / 2.0
        cam_mtx = np.array([[focal, 0, cx],
                             [0, focal, cy],
                             [0,     0,  1]], dtype=np.float64)
        dist    = np.zeros((4, 1))

        _, rvec, _ = cv2.solvePnP(pts3d, pts2d, cam_mtx, dist,
                                   flags=cv2.SOLVEPNP_ITERATIVE)
        rmat, _    = cv2.Rodrigues(rvec)
        angles, *_ = cv2.RQDecomp3x3(rmat)

        yaw   = angles[1] * 360.0
        pitch = angles[0] * 360.0
        return yaw, pitch

    def _gaze_direction(self, lm) -> tuple[float, float]:
        """Iris-based gaze estimation, normalised to [-1, 1]."""
        ix = np.mean([lm[i].x for i in [474, 475, 476, 477]])
        iy = np.mean([lm[i].y for i in [474, 475, 476, 477]])

        lx, rx = lm[33].x,  lm[133].x
        ty, by = lm[159].y, lm[145].y

        dw = rx - lx
        dh = by - ty
        if dw == 0 or dh == 0:
            return 0.0, 0.0

        gx = max(-1.0, min(1.0, (ix - lx) / dw * 2 - 1))
        gy = max(-1.0, min(1.0, (iy - ty) / dh * 2 - 1))
        return gx, gy

    def _hand_visibility(self, rgb: np.ndarray) -> float:
        """Return 1.0 / 0.5 / 0.0 for both / one / no hands visible."""
        res = self.hands.process(rgb)
        if not res.multi_hand_landmarks:
            return 0.0
        return 1.0 if len(res.multi_hand_landmarks) >= 2 else 0.5

    def _body_lean(self, rgb: np.ndarray) -> float:
        """Shoulder angle as proxy for lateral body lean (degrees)."""
        res = self.pose.process(rgb)
        if not res.pose_landmarks:
            return 0.0
        lm = res.pose_landmarks.landmark
        ls = lm[_mp_pose.PoseLandmark.LEFT_SHOULDER]
        rs = lm[_mp_pose.PoseLandmark.RIGHT_SHOULDER]
        angle = abs(np.degrees(np.arctan2(rs.y - ls.y, rs.x - ls.x)))
        return min(angle if angle <= 90 else 180 - angle, BODY_LEAN_MAX)

    def _gaze_alt_rate(self, gaze_x: float) -> float:
        """Estimate left↔right gaze alternation rate (changes / minute)."""
        THRESHOLD = 0.3
        self._gaze_history.append(gaze_x)
        if len(self._gaze_history) > 30:
            self._gaze_history.pop(0)

        changes = sum(
            1 for i in range(1, len(self._gaze_history))
            if abs(self._gaze_history[i] - self._gaze_history[i - 1]) > THRESHOLD
            and ((self._gaze_history[i - 1] > 0) != (self._gaze_history[i] > 0))
        )
        return min(float(changes * 60), GAZE_ALT_MAX)
