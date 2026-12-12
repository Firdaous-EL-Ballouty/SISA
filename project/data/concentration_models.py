"""
Phase 2 v2: Concentration Analysis - Data Models
FIXES: #9 (all_scores field), #23 (explicit per-student state),
       ENG-5 (documented field purpose), SEC-11 (neutral descriptions)
"""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional, List, Dict, Tuple, Any
from enum import Enum
import math


# =============================
# ENUMS
# =============================

class EngagementLevel(Enum):
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"
    NONE = "NONE"


class EyeState(Enum):
    OPEN = "OPEN"
    CLOSED = "CLOSED"
    UNCERTAIN = "UNCERTAIN"


class HeadDirection(Enum):
    FORWARD = "FORWARD"
    LEFT = "LEFT"
    RIGHT = "RIGHT"
    DOWN = "DOWN"
    UP = "UP"
    DOWN_EXTREME = "DOWN_EXTREME"


class GazeTarget(Enum):
    BOARD = "BOARD"
    DESK = "DESK"
    PHONE = "PHONE"
    NEIGHBOR = "NEIGHBOR"
    ELSEWHERE = "ELSEWHERE"
    UNKNOWN = "UNKNOWN"


class AttentionEventType(Enum):
    DROWSY = "DROWSY"
    DISTRACTED = "DISTRACTED"
    REFOCUSED = "REFOCUSED"
    PHONE_SUSPECTED = "PHONE_SUSPECTED"
    SLEEPING = "SLEEPING"
    SUSTAINED_FOCUS = "SUSTAINED_FOCUS"
    ATTENTION_DROP = "ATTENTION_DROP"
    ATTENTION_RECOVERY = "ATTENTION_RECOVERY"
    DETECTION_GAP = "DETECTION_GAP"  # SEC-4: student present but not detected


class ConcentrationAnomalyType(Enum):
    CONCENTRATION_WITHOUT_ENTRY = "CONCENTRATION_WITHOUT_ENTRY"
    PRESENT_ZERO_CONCENTRATION = "PRESENT_ZERO_CONCENTRATION"
    CONCENTRATION_ANOMALY = "CONCENTRATION_ANOMALY"
    # New : Phase 1 sees an EXIT but no ENTRY was registered
    EXIT_WITHOUT_ENTRY = "EXIT_WITHOUT_ENTRY"
    # New : Phase 2 marked the student present via concentration >30% over ≥5min,
    # but Phase 1 had no ENTRY (combined mode only)
    PRESENT_VIA_CONCENTRATION_NO_ENTRY = "PRESENT_VIA_CONCENTRATION_NO_ENTRY"


class EventSeverity(Enum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


# =============================
# HELPER: NaN-safe float
# =============================

def safe_float(v: float, default: float = 0.0) -> float:
    """Return default if v is NaN or Infinity. Fixes SEC-2."""
    if v is None or math.isnan(v) or math.isinf(v):
        return default
    return v


def clamp(v: float, lo: float, hi: float) -> float:
    """Clamp value to range, NaN-safe."""
    v = safe_float(v, (lo + hi) / 2)
    return max(lo, min(hi, v))


# =============================
# DATA CLASSES
# =============================

@dataclass
class HeadPose:
    """3D head orientation in degrees. All angles clamped to [-90,90]."""
    yaw: float
    pitch: float
    roll: float
    confidence: float = 0.0

    def __post_init__(self):
        self.yaw = clamp(self.yaw, -90, 90)
        self.pitch = clamp(self.pitch, -90, 90)
        self.roll = clamp(self.roll, -90, 90)
        self.confidence = clamp(self.confidence, 0, 1)

    @property
    def direction(self) -> HeadDirection:
        if self.pitch > 45:
            return HeadDirection.DOWN_EXTREME
        if self.pitch > 25:
            return HeadDirection.DOWN
        if self.pitch < -20:
            return HeadDirection.UP
        if abs(self.yaw) <= 15:
            return HeadDirection.FORWARD
        if self.yaw > 15:
            return HeadDirection.RIGHT
        return HeadDirection.LEFT


@dataclass
class EyeMetrics:
    left_ear: float
    right_ear: float
    average_ear: float
    state: EyeState
    blink_detected: bool = False
    consecutive_closed_frames: int = 0
    gaze_horizontal: float = 0.0
    gaze_vertical: float = 0.0
    gaze_target: GazeTarget = GazeTarget.UNKNOWN

    def __post_init__(self):
        self.left_ear = safe_float(self.left_ear, 0.25)
        self.right_ear = safe_float(self.right_ear, 0.25)
        self.average_ear = safe_float(self.average_ear, 0.25)
        self.gaze_horizontal = clamp(self.gaze_horizontal, -1, 1)
        self.gaze_vertical = clamp(self.gaze_vertical, -1, 1)


@dataclass
class AttentionSnapshot:
    student_name: str
    session_id: str
    timestamp: datetime
    yaw: float
    pitch: float
    roll: float
    head_direction: HeadDirection
    eye_state: EyeState
    ear_value: float
    gaze_target: GazeTarget
    attention_score: int
    engagement_level: EngagementLevel
    pose_confidence: float
    gaze_horizontal: float = 0.0
    gaze_vertical: float = 0.0
    id: Optional[int] = None


@dataclass
class AttentionEvent:
    student_name: str
    session_id: str
    timestamp: datetime
    event_type: AttentionEventType
    duration: Optional[int] = None
    severity: EventSeverity = EventSeverity.LOW
    details: Optional[str] = None
    id: Optional[int] = None


@dataclass
class EngagementSummary:
    student_name: str
    session_id: str
    average_attention: float
    median_attention: float
    min_attention: int
    max_attention: int
    std_attention: float = 0.0
    total_measurement_time: int = 0
    high_attention_time: int = 0
    medium_attention_time: int = 0
    low_attention_time: int = 0
    distraction_count: int = 0
    focus_duration_avg: float = 0.0
    drowsiness_detected: bool = False
    phone_suspected_count: int = 0
    total_blinks: int = 0
    dominant_gaze_target: str = "UNKNOWN"
    dominant_head_direction: str = "FORWARD"
    calculated_at: Optional[datetime] = None
    id: Optional[int] = None


@dataclass
class StudentConcentrationState:
    """
    Live tracking state for a single student.
    FIX #9: Added all_scores for full-session statistics.
    FIX #22: Added last_seen_time for EMA gap detection.
    SEC-4: Added last_detection_time for gap tracking.
    """
    student_name: str
    face_location: Optional[tuple] = None

    # Current metrics
    current_score: int = 0
    current_level: EngagementLevel = EngagementLevel.MEDIUM
    current_head_pose: Optional[HeadPose] = None
    current_eye_metrics: Optional[EyeMetrics] = None

    # Temporal tracking
    scores_history: List[int] = field(default_factory=list)  # Rolling window
    all_scores: List[int] = field(default_factory=list)       # FIX #9: Full session
    last_measurement_time: Optional[datetime] = None
    last_recorded_time: Optional[datetime] = None
    first_measurement_time: Optional[datetime] = None         # FIX #18: actual start

    # Event detection state
    consecutive_low_frames: int = 0
    consecutive_closed_eyes: int = 0
    is_currently_drowsy: bool = False
    is_currently_distracted: bool = False
    current_focus_start: Optional[datetime] = None
    focus_durations: List[float] = field(default_factory=list)
    last_sustained_focus_report: float = 0.0  # FIX #10: track last report

    # Phone tracking
    consecutive_phone_frames: int = 0  # FIX #8: dedicated counter

    # Running counters
    total_measurements: int = 0
    total_score_sum: float = 0.0
    distraction_episodes: int = 0
    drowsiness_episodes: int = 0
    phone_suspicions: int = 0
    blink_count: int = 0

    # Histograms
    gaze_histogram: Dict[str, int] = field(default_factory=dict)
    direction_histogram: Dict[str, int] = field(default_factory=dict)

    @property
    def running_average(self) -> float:
        if self.total_measurements == 0:
            return 0.0
        return self.total_score_sum / self.total_measurements

    def update_histograms(self, direction: HeadDirection, gaze: GazeTarget):
        d = direction.value
        self.direction_histogram[d] = self.direction_histogram.get(d, 0) + 1
        g = gaze.value
        self.gaze_histogram[g] = self.gaze_histogram.get(g, 0) + 1

    def get_dominant(self, histo: Dict[str, int], default: str) -> str:
        if not histo:
            return default
        return max(histo, key=histo.get)


@dataclass
class ClassConcentrationState:
    session_id: str
    student_states: Dict[str, StudentConcentrationState] = field(default_factory=dict)

    @property
    def class_average(self) -> float:
        scores = [s.current_score for s in self.student_states.values()
                  if s.total_measurements > 0]
        return sum(scores) / len(scores) if scores else 0.0

    @property
    def focused_count(self) -> int:
        return sum(1 for s in self.student_states.values()
                   if s.current_level == EngagementLevel.HIGH)

    @property
    def partial_count(self) -> int:
        return sum(1 for s in self.student_states.values()
                   if s.current_level == EngagementLevel.MEDIUM)

    @property
    def low_count(self) -> int:
        return sum(1 for s in self.student_states.values()
                   if s.current_level in (EngagementLevel.LOW, EngagementLevel.NONE))

    @property
    def active_students(self) -> int:
        return sum(1 for s in self.student_states.values()
                   if s.total_measurements > 0)


# =============================
# Qt UI SNAPSHOTS (Phase 2 Qt migration)
# =============================

@dataclass
class StudentFocusData:
    """
    Snapshot of one student for the Qt focus panel.
    Built by ConcentrationTracker.get_class_state() — pure data, thread-safe to
    pass across the QThread → main thread signal boundary.
    """
    name: str
    current_score: int
    current_level: EngagementLevel
    face_location: Optional[Tuple[int, int, int, int]]    # (top, right, bottom, left)
    history: List[Tuple[datetime, int]]                   # sampled every ~4s
    stats: Dict[str, Any]                                 # mean, median, std, min, max, min_time, max_time
    time_by_level: Dict[str, float]                       # HIGH/MEDIUM/LOW/CRITICAL → percent
    events: List["AttentionEvent"]                        # this student's events only
    class_avg: float
    rank_text: str                                        # e.g. "top 25%"
    phase1_info: Optional[Dict[str, Any]]                 # {entry_time, status, source: 'db'} | None
    is_currently_visible: bool                            # face_location is not None


@dataclass
class ClassStateSnapshot:
    """
    Full snapshot pushed from the video thread to the UI per frame.
    Self-contained: contains everything needed to redraw without touching the tracker.
    """
    class_avg: float
    students: Dict[str, StudentFocusData]
    recent_events: List["AttentionEvent"]                 # 10 latest, all students
    fps: float
    latency_ms: float
    timestamp: datetime
    focused_count: int = 0
    partial_count: int = 0
    low_count: int = 0
    none_count: int = 0


@dataclass
class ConcentrationAnomaly:
    """SEC-11: descriptions use neutral language, separated from behavioral labels."""
    session_id: str
    student_name: str
    anomaly_type: ConcentrationAnomalyType
    description: str
    detection_time: str
    detection_date: str
    recommended_action: str
    details: Optional[str] = None
    validation_status: str = "En attente"
    validation_comment: Optional[str] = None
    validator: Optional[str] = None
    validation_date: Optional[str] = None
    id: Optional[int] = None
