"""
Phase 2 v2: Eye State Detector
FIXES: #6 (blink recovery frame), #12 (landmark order verified),
       #15 (left/right swap documented)
"""

import numpy as np
from typing import Optional, Tuple
import sys
from pathlib import Path
project_root = Path(__file__).parent.parent
if str(project_root) not in sys.path:
    sys.path.insert(0, str(project_root))

from config.concentration_settings import (
    LEFT_EYE_LANDMARKS, RIGHT_EYE_LANDMARKS,
    LEFT_EYE_CENTER, RIGHT_EYE_CENTER,
    LEFT_EYE_INNER, LEFT_EYE_OUTER,
    RIGHT_EYE_INNER, RIGHT_EYE_OUTER,
    EAR_OPEN_THRESHOLD, EAR_CLOSED_THRESHOLD,
    BLINK_CONSECUTIVE_FRAMES,
    PHONE_PITCH_MIN, PHONE_PITCH_MAX, PHONE_YAW_MAX
)
from data.concentration_models import EyeMetrics, EyeState, GazeTarget, HeadPose


class EyeStateDetector:
    """
    Per-student eye state detector. Create one instance per student.
    FIX #23: State is explicitly per-instance.
    """

    def __init__(self, student_name: str = ""):
        self.student_name = student_name  # FIX #23: explicit ownership
        self._consecutive_closed: int = 0
        self._blink_count: int = 0
        self._last_ear: float = 0.25

    def detect(self, landmarks, frame_width: int, frame_height: int,
               head_pose: Optional[HeadPose] = None,
               has_iris: bool = True) -> EyeMetrics:

        left_ear = self._calc_ear(landmarks, LEFT_EYE_LANDMARKS, frame_width, frame_height)
        right_ear = self._calc_ear(landmarks, RIGHT_EYE_LANDMARKS, frame_width, frame_height)
        avg_ear = (left_ear + right_ear) / 2.0
        state = self._classify(avg_ear)

        # FIX #6: Capture closed count BEFORE resetting
        frames_were_closed = self._consecutive_closed
        blink_detected = False

        if state == EyeState.CLOSED:
            self._consecutive_closed += 1
        else:
            if self._consecutive_closed >= BLINK_CONSECUTIVE_FRAMES:
                blink_detected = True
                self._blink_count += 1
            self._consecutive_closed = 0

        # FIX #6: Report the count from just before reset on recovery frame
        reported_closed = (
            self._consecutive_closed if state == EyeState.CLOSED
            else frames_were_closed
        )

        gaze_h, gaze_v = 0.0, 0.0
        gaze_target = GazeTarget.UNKNOWN
        if has_iris and state != EyeState.CLOSED:
            gaze_h, gaze_v = self._estimate_gaze(landmarks, frame_width, frame_height)
            gaze_target = self._classify_target(gaze_h, gaze_v, head_pose)

        self._last_ear = avg_ear

        return EyeMetrics(
            left_ear=round(left_ear, 4), right_ear=round(right_ear, 4),
            average_ear=round(avg_ear, 4), state=state,
            blink_detected=blink_detected,
            consecutive_closed_frames=reported_closed,
            gaze_horizontal=round(gaze_h, 3), gaze_vertical=round(gaze_v, 3),
            gaze_target=gaze_target
        )

    def _calc_ear(self, landmarks, indices, w, h) -> float:
        """
        EAR = (||p2-p6|| + ||p3-p5||) / (2 * ||p1-p4||)
        FIX #12: Indices now in correct order [outer, upper-outer, upper-inner, inner, lower-inner, lower-outer]
        """
        try:
            pts = [np.array([landmarks[i].x * w, landmarks[i].y * h]) for i in indices]
            if len(pts) != 6:
                return self._last_ear
            p1, p2, p3, p4, p5, p6 = pts
            vert1 = np.linalg.norm(p2 - p6)
            vert2 = np.linalg.norm(p3 - p5)
            horiz = np.linalg.norm(p1 - p4)
            if horiz < 1e-6:
                return self._last_ear
            return float((vert1 + vert2) / (2.0 * horiz))
        except (IndexError, ValueError):
            return self._last_ear

    def _classify(self, ear: float) -> EyeState:
        if ear < EAR_CLOSED_THRESHOLD:
            return EyeState.CLOSED
        elif ear > EAR_OPEN_THRESHOLD:
            return EyeState.OPEN
        return EyeState.UNCERTAIN

    def _estimate_gaze(self, landmarks, w, h) -> Tuple[float, float]:
        try:
            li = landmarks[LEFT_EYE_CENTER]
            ri = landmarks[RIGHT_EYE_CENTER]
            lh = self._rel(li.x, landmarks[LEFT_EYE_OUTER].x, landmarks[LEFT_EYE_INNER].x)
            rh = self._rel(ri.x, landmarks[RIGHT_EYE_OUTER].x, landmarks[RIGHT_EYE_INNER].x)
            gh = max(-1, min(1, ((lh + rh) / 2.0 - 0.5) * 2.0))

            lu = landmarks[LEFT_EYE_LANDMARKS[1]]
            ll = landmarks[LEFT_EYE_LANDMARKS[4]]
            ru = landmarks[RIGHT_EYE_LANDMARKS[1]]
            rl = landmarks[RIGHT_EYE_LANDMARKS[4]]
            lv = self._rel(li.y, lu.y, ll.y)
            rv = self._rel(ri.y, ru.y, rl.y)
            gv = max(-1, min(1, ((lv + rv) / 2.0 - 0.5) * 2.0))
            return gh, gv
        except (IndexError, AttributeError):
            return 0.0, 0.0

    @staticmethod
    def _rel(val, start, end) -> float:
        span = end - start
        return 0.5 if abs(span) < 1e-6 else (val - start) / span

    def _classify_target(self, gh, gv, pose: Optional[HeadPose]) -> GazeTarget:
        if pose is None:
            return GazeTarget.UNKNOWN
        yaw = abs(pose.yaw)
        pitch = pose.pitch
        if PHONE_PITCH_MIN <= pitch <= PHONE_PITCH_MAX and yaw <= PHONE_YAW_MAX:
            return GazeTarget.PHONE
        if yaw > 30:
            return GazeTarget.NEIGHBOR
        if yaw <= 15 and -10 <= pitch <= 15:
            if abs(gh) <= 0.3 and abs(gv) <= 0.3:
                return GazeTarget.BOARD
            elif gv > 0.3:
                return GazeTarget.DESK
            return GazeTarget.ELSEWHERE
        if 10 < pitch <= 25 and yaw <= 20:
            return GazeTarget.DESK
        return GazeTarget.ELSEWHERE

    @property
    def total_blinks(self) -> int:
        return self._blink_count

    def reset(self):
        self._blink_count = 0
        self._consecutive_closed = 0
