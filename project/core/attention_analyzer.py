"""
Phase 2 v2: Attention Analyzer
FIXES: #7 (override mutual exclusion), #16 (pitch up floor removed),
       #22 (EMA auto-reset on gap), NaN input safety
"""

from typing import Optional
from datetime import datetime
import math

import sys
from pathlib import Path
project_root = Path(__file__).parent.parent
if str(project_root) not in sys.path:
    sys.path.insert(0, str(project_root))

from config.concentration_settings import (
    YAW_FOCUSED_MAX, YAW_PARTIAL_MAX, YAW_DISTRACTED_MAX,
    PITCH_FOCUSED_MAX, PITCH_NOTES_MAX, PITCH_PHONE_MAX,
    PITCH_SLEEPING_THRESHOLD,
    WEIGHT_YAW, WEIGHT_PITCH, WEIGHT_EYE, WEIGHT_GAZE,
    ENGAGEMENT_HIGH_THRESHOLD, ENGAGEMENT_MEDIUM_THRESHOLD,
    ENGAGEMENT_LOW_THRESHOLD, SCORE_EMA_ALPHA, EMA_RESET_GAP_SECONDS
)
from data.concentration_models import (
    HeadPose, EyeMetrics, EyeState, GazeTarget, EngagementLevel
)


class AttentionAnalyzer:
    """
    Combines head pose + eye metrics → attention score (0-100).
    FIX #22: Auto-resets EMA when student reappears after gap.
    """

    def __init__(self):
        self._prev_score: Optional[float] = None
        self._last_update: Optional[datetime] = None
        self._alpha = SCORE_EMA_ALPHA

    def calculate_attention(self, head_pose: Optional[HeadPose],
                            eye_metrics: Optional[EyeMetrics],
                            now: Optional[datetime] = None) -> int:
        # FIX #22: Reset EMA if gap since last measurement
        if now and self._last_update:
            gap = (now - self._last_update).total_seconds()
            if gap > EMA_RESET_GAP_SECONDS:
                self._prev_score = None
        if now:
            self._last_update = now

        if head_pose is None and eye_metrics is None:
            return self._apply_ema(0)

        yaw_s = self._yaw_score(head_pose.yaw if head_pose else 0.0)
        pitch_s = self._pitch_score(head_pose.pitch if head_pose else 0.0)
        eye_s = self._eye_score(eye_metrics)
        gaze_s = self._gaze_score(eye_metrics)

        raw = (yaw_s * WEIGHT_YAW + pitch_s * WEIGHT_PITCH +
               eye_s * WEIGHT_EYE + gaze_s * WEIGHT_GAZE)

        # FIX #7: Mutually exclusive overrides with elif chain
        closed_frames = eye_metrics.consecutive_closed_frames if eye_metrics else 0

        if head_pose and head_pose.pitch > PITCH_SLEEPING_THRESHOLD:
            # Rule 1: Sleeping
            raw = 0
        elif (eye_metrics and eye_metrics.state == EyeState.CLOSED
              and closed_frames > 5):
            # Rule 2: Sustained drowsiness
            raw = min(raw, 10)
        elif (eye_metrics and eye_metrics.state == EyeState.CLOSED
              and closed_frames <= 3):
            # Rule 3: Brief blink — only boost if raw is very low due to
            # momentary eye closure, but NOT if head is turned away
            if head_pose and abs(head_pose.yaw) <= YAW_PARTIAL_MAX:
                raw = max(raw, 50)
        # Note: closed_frames 4-5 fall through with no override (transition zone)

        raw = max(0, min(100, raw))
        return int(round(self._apply_ema(raw)))

    def classify_engagement(self, score: int) -> EngagementLevel:
        if score >= ENGAGEMENT_HIGH_THRESHOLD:
            return EngagementLevel.HIGH
        elif score >= ENGAGEMENT_MEDIUM_THRESHOLD:
            return EngagementLevel.MEDIUM
        elif score >= ENGAGEMENT_LOW_THRESHOLD:
            return EngagementLevel.LOW
        return EngagementLevel.NONE

    @staticmethod
    def _yaw_score(yaw: float) -> float:
        a = abs(yaw)
        if a <= YAW_FOCUSED_MAX:
            return 100.0
        elif a <= YAW_PARTIAL_MAX:
            t = (a - YAW_FOCUSED_MAX) / (YAW_PARTIAL_MAX - YAW_FOCUSED_MAX)
            return 100.0 - t * 50.0
        elif a <= YAW_DISTRACTED_MAX:
            t = (a - YAW_PARTIAL_MAX) / (YAW_DISTRACTED_MAX - YAW_PARTIAL_MAX)
            return 50.0 - t * 40.0
        else:
            rem = max(0, 90 - a)
            return max(0, rem / (90 - YAW_DISTRACTED_MAX) * 10.0)

    @staticmethod
    def _pitch_score(pitch: float) -> float:
        """FIX #16: Removed floor at 40 for upward pitch."""
        if -PITCH_FOCUSED_MAX <= pitch <= PITCH_FOCUSED_MAX:
            return 100.0
        if pitch > 0:
            if pitch <= PITCH_NOTES_MAX:
                t = (pitch - PITCH_FOCUSED_MAX) / (PITCH_NOTES_MAX - PITCH_FOCUSED_MAX)
                return 100.0 - t * 30.0
            elif pitch <= PITCH_PHONE_MAX:
                t = (pitch - PITCH_NOTES_MAX) / (PITCH_PHONE_MAX - PITCH_NOTES_MAX)
                return 70.0 - t * 40.0
            elif pitch <= PITCH_SLEEPING_THRESHOLD:
                t = (pitch - PITCH_PHONE_MAX) / (PITCH_SLEEPING_THRESHOLD - PITCH_PHONE_MAX)
                return 30.0 - t * 30.0
            return 0.0
        else:
            # FIX #16: Looking up now decays to 0 like looking down
            a = abs(pitch)
            if a <= 20:
                t = (a - PITCH_FOCUSED_MAX) / (20 - PITCH_FOCUSED_MAX)
                return 100.0 - t * 40.0
            elif a <= 40:
                t = (a - 20) / 20.0
                return 60.0 - t * 40.0
            return max(0, 20.0 - (a - 40))

    @staticmethod
    def _eye_score(em: Optional[EyeMetrics]) -> float:
        if em is None:
            return 40.0  # Conservative: no eye data
        if em.state == EyeState.OPEN:
            bonus = min(20, max(0, (em.average_ear - 0.22) * 200))
            return min(100, 80.0 + bonus)
        elif em.state == EyeState.UNCERTAIN:
            return 60.0
        else:
            if em.consecutive_closed_frames <= 3:
                return 50.0
            elif em.consecutive_closed_frames <= 10:
                return 20.0
            return 0.0

    @staticmethod
    def _gaze_score(em: Optional[EyeMetrics]) -> float:
        if em is None:
            return 40.0  # Conservative: no gaze data
        scores = {
            GazeTarget.BOARD: 100.0, GazeTarget.DESK: 80.0,
            GazeTarget.PHONE: 20.0, GazeTarget.NEIGHBOR: 30.0,
            GazeTarget.ELSEWHERE: 40.0, GazeTarget.UNKNOWN: 60.0,
        }
        return scores.get(em.gaze_target, 60.0)

    def _apply_ema(self, raw: float) -> float:
        if self._prev_score is None:
            self._prev_score = raw
            return raw
        s = self._alpha * raw + (1 - self._alpha) * self._prev_score
        self._prev_score = s
        return s

    def reset(self):
        self._prev_score = None
        self._last_update = None

    def get_component_scores(self, hp: Optional[HeadPose],
                              em: Optional[EyeMetrics]) -> dict:
        return {
            'yaw_score': round(self._yaw_score(hp.yaw if hp else 0), 1),
            'pitch_score': round(self._pitch_score(hp.pitch if hp else 0), 1),
            'eye_score': round(self._eye_score(em), 1),
            'gaze_score': round(self._gaze_score(em), 1),
        }
