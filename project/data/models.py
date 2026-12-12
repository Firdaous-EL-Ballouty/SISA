# data/models.py
"""
Data models - defines structure of all objects
"""
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional, Tuple
from enum import Enum


# =============================
# ENUMS
# =============================

class EventType(Enum):
    """Type of attendance event"""
    ENTRY = "ENTRY"
    EXIT = "EXIT"


class AttendanceStatus(Enum):
    """Final attendance status for a student"""
    PRESENT = "Présent"
    ABSENT = "Absent"
    LATE = "En retard"
    PARTIAL_S1 = "Partial_S1"  # Only present in session 1
    PARTIAL_S2 = "Partial_S2"  # Only present in session 2
    LEFT_EARLY = "Sorti avant fin"


class ConfidenceLevel(Enum):
    """Confidence level categories for face recognition"""
    HIGH = "HIGH_CONFIDENCE"
    MEDIUM = "MEDIUM_CONFIDENCE"
    LOW = "LOW_CONFIDENCE_FLAG"
    UNKNOWN = "UNKNOWN"


# =============================
# DATA CLASSES
# =============================

@dataclass
class Student:
    """Student model"""
    name: str
    registration_date: Optional[datetime] = None


@dataclass
class FaceResult:
    """Result of face detection and recognition"""
    name: str
    location: Tuple[int, int, int, int]  # (top, right, bottom, left)
    confidence: float
    center_x: int
    is_known: bool
    confidence_level: ConfidenceLevel


@dataclass
class AttendanceEvent:
    """Individual attendance event (entry or exit)"""
    session_id: str
    student_name: str
    event_type: EventType
    timestamp: datetime
    confidence: float
    confidence_level: ConfidenceLevel
    id: Optional[int] = None


@dataclass
class AttendanceRecord:
    """Complete attendance record for a student in a session"""
    session_id: str
    student_name: str
    date: str
    first_entry: Optional[datetime]
    last_exit: Optional[datetime]
    session_1_present: bool
    session_1_time: Optional[str]
    session_2_present: bool
    session_2_time: Optional[str]
    final_status: AttendanceStatus
    left_early: bool
    id: Optional[int] = None


@dataclass
class Session:
    """Session model"""
    session_id: str
    module_id: Optional[str]
    date: str
    start_time: str
    end_time: str
    session_type: str  # "Cours" or "Examen"
    status: str
    seance_number: Optional[int] = None


@dataclass
class Module:
    """Module/Course model"""
    module_id: str
    module_name: str
    instructor: Optional[str] = None
    credits: Optional[int] = None
    semester: Optional[str] = None
    total_seances: int = 7
    description: Optional[str] = None
    created_date: Optional[datetime] = None


@dataclass
class Anomaly:
    """Anomaly detection record"""
    id: Optional[int]
    session_id: str
    student_name: str
    anomaly_type: str
    description: str
    detection_time: str
    detection_date: str
    recommended_action: str
    validation_status: str = "En attente"
    validation_comment: Optional[str] = None
    validator: Optional[str] = None
    validation_date: Optional[str] = None


@dataclass
class UnknownFace:
    """Unknown face detection record"""
    id: Optional[int]
    session_id: str
    detection_time: str
    detection_date: str
    confidence: float
    image_path: Optional[str] = None
    validated: bool = False
    validation_action: Optional[str] = None
    validation_comment: Optional[str] = None
    validator: Optional[str] = None
    validation_date: Optional[str] = None


@dataclass
class PerformanceMetrics:
    """Performance metrics for a session"""
    session_id: str
    date: str
    mode: str  # "basic" or "full"
    precision: float
    recall: float = 0.0
    f1_score: float = 0.0
    accuracy: float = 0.0
    specificity: float = 0.0
    true_positives: int = 0
    false_positives: int = 0
    false_negatives: int = 0
    true_negatives: int = 0
    total_detections: int = 0
    total_students: int = 0
    students_detected: int = 0
    detected_present: int = 0
    detected_absent: int = 0
    estimated_tp: int = 0
    estimated_fp: int = 0
    detection_rate: float = 0.0
    high_confidence_pct: float = 0.0
    medium_confidence_pct: float = 0.0
    low_confidence_pct: float = 0.0
    unknown_pct: float = 0.0
    meets_cdc_requirement: bool = False
    id: Optional[int] = None
    timestamp_saved: Optional[str] = None
