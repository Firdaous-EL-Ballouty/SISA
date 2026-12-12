"""
Phase 2 v2: Concentration Settings
FIXES: #14 (FOV-based focal length), #15 (corrected landmark indices),
       SEC-9 (lazy numpy), ENG-3 (graceful Phase 1 import)
"""

import os
import sys
from pathlib import Path

# ENG-3: Graceful Phase 1 import — don't sys.exit, raise importable error
# NOTE: get_env_camera_source is NOT in Phase 1's settings.py — defined locally
_PHASE1_AVAILABLE = True
try:
    from config.settings import (
        get_env_int, get_env_float, get_env_bool,
        ConfigError, DATA_DIR, LOGS_DIR, DATABASE_FILE, EXCEL_FILE,
        PROJECT_ROOT, KNOWN_FACES_DIR
    )
except ImportError:
    _PHASE1_AVAILABLE = False

    class ConfigError(Exception):
        pass

    def get_env_int(key, default, min_val=None, max_val=None):
        try:
            v = int(os.getenv(key, str(default)))
        except ValueError:
            raise ConfigError(f"{key} must be int")
        if min_val is not None and v < min_val:
            raise ConfigError(f"{key} >= {min_val}")
        if max_val is not None and v > max_val:
            raise ConfigError(f"{key} <= {max_val}")
        return v

    def get_env_float(key, default, min_val=None, max_val=None):
        try:
            v = float(os.getenv(key, str(default)))
        except ValueError:
            raise ConfigError(f"{key} must be float")
        if min_val is not None and v < min_val:
            raise ConfigError(f"{key} >= {min_val}")
        if max_val is not None and v > max_val:
            raise ConfigError(f"{key} <= {max_val}")
        return v

    def get_env_bool(key, default):
        return os.getenv(key, default).lower() == "true"

    PROJECT_ROOT = Path(__file__).parent.parent
    DATA_DIR = PROJECT_ROOT / "data"
    LOGS_DIR = PROJECT_ROOT / "logs"
    DATABASE_FILE = DATA_DIR / "attendance.db"
    EXCEL_FILE = DATA_DIR / "attendance_report.xlsx"
    KNOWN_FACES_DIR = DATA_DIR / "known_faces"
    DATA_DIR.mkdir(exist_ok=True)
    LOGS_DIR.mkdir(exist_ok=True)


# ═══════════════════════════════════════
# CAMERA SOURCE HELPER (always defined, handles BOTH index and URL)
# ═══════════════════════════════════════
def get_env_camera_source(key, default):
    """
    Get camera source from environment.
    Accepts:
      - Integer index: "0", "1", "2" for USB cameras
      - URL: "http://...", "https://...", "rtsp://..." for IP cameras
    Returns int for index, string for URL.
    """
    v = os.getenv(key, str(default)).strip()
    if v.isdigit():
        return int(v)
    # URL/path — return as-is (OpenCV handles RTSP, HTTP, file paths)
    return v


# ═══════════════════════════════════════
# CAMERA 3 CONFIGURATION
# ═══════════════════════════════════════
CONCENTRATION_CAMERA_SOURCE = get_env_camera_source("CONCENTRATION_CAMERA_URL", "2")
CONCENTRATION_CAMERA_WIDTH = get_env_int("CONCENTRATION_CAMERA_WIDTH", 1280, 640, 1920)
CONCENTRATION_CAMERA_HEIGHT = get_env_int("CONCENTRATION_CAMERA_HEIGHT", 720, 480, 1080)
CONCENTRATION_CAMERA_FPS = get_env_int("CONCENTRATION_CAMERA_FPS", 15, 5, 30)


# FIX #14: Camera FOV for focal length estimation
CAMERA_HORIZONTAL_FOV_DEGREES = get_env_float("CAMERA_HORIZONTAL_FOV", 70.0, 40.0, 120.0)

# ═══════════════════════════════════════
# PERFORMANCE
# ═══════════════════════════════════════
CONC_FACE_SCALE = get_env_float("CONC_FACE_SCALE", 0.5, 0.2, 1.0)
CONC_PROCESS_EVERY_N_FRAMES = get_env_int("CONC_PROCESS_EVERY_N_FRAMES", 3, 1, 15)
CONC_FACE_DETECTION_MODEL = os.getenv("CONC_FACE_DETECTION_MODEL", "hog")
MAX_TRACKED_STUDENTS = get_env_int("MAX_TRACKED_STUDENTS", 6, 1, 15)

# ═══════════════════════════════════════
# RECORDING
# ═══════════════════════════════════════
ATTENTION_RECORD_INTERVAL = get_env_int("ATTENTION_RECORD_INTERVAL", 10, 3, 60)
EVENT_CHECK_INTERVAL_FRAMES = get_env_int("EVENT_CHECK_INTERVAL_FRAMES", 15, 5, 60)

# ═══════════════════════════════════════
# HEAD POSE THRESHOLDS (degrees)
# ═══════════════════════════════════════
YAW_FOCUSED_MAX = get_env_float("YAW_FOCUSED_MAX", 15.0, 5.0, 30.0)
YAW_PARTIAL_MAX = get_env_float("YAW_PARTIAL_MAX", 30.0, 15.0, 50.0)
YAW_DISTRACTED_MAX = get_env_float("YAW_DISTRACTED_MAX", 50.0, 30.0, 90.0)
PITCH_FOCUSED_MAX = get_env_float("PITCH_FOCUSED_MAX", 10.0, 5.0, 20.0)
PITCH_NOTES_MAX = get_env_float("PITCH_NOTES_MAX", 25.0, 15.0, 40.0)
PITCH_PHONE_MAX = get_env_float("PITCH_PHONE_MAX", 40.0, 25.0, 60.0)
PITCH_SLEEPING_THRESHOLD = get_env_float("PITCH_SLEEPING_THRESHOLD", 45.0, 30.0, 70.0)

# ═══════════════════════════════════════
# ATTENTION SCORE WEIGHTS
# ═══════════════════════════════════════
WEIGHT_YAW = get_env_float("WEIGHT_YAW", 0.35, 0.0, 1.0)
WEIGHT_PITCH = get_env_float("WEIGHT_PITCH", 0.30, 0.0, 1.0)
WEIGHT_EYE = get_env_float("WEIGHT_EYE", 0.25, 0.0, 1.0)
WEIGHT_GAZE = get_env_float("WEIGHT_GAZE", 0.10, 0.0, 1.0)
_tw = WEIGHT_YAW + WEIGHT_PITCH + WEIGHT_EYE + WEIGHT_GAZE
if abs(_tw - 1.0) > 0.01:
    WEIGHT_YAW /= _tw
    WEIGHT_PITCH /= _tw
    WEIGHT_EYE /= _tw
    WEIGHT_GAZE /= _tw

# ═══════════════════════════════════════
# EYE DETECTION
# ═══════════════════════════════════════
EAR_OPEN_THRESHOLD = get_env_float("EAR_OPEN_THRESHOLD", 0.21, 0.10, 0.35)
EAR_CLOSED_THRESHOLD = get_env_float("EAR_CLOSED_THRESHOLD", 0.18, 0.08, 0.30)
BLINK_CONSECUTIVE_FRAMES = get_env_int("BLINK_CONSECUTIVE_FRAMES", 2, 1, 5)
DROWSY_CONSECUTIVE_FRAMES = get_env_int("DROWSY_CONSECUTIVE_FRAMES", 15, 5, 45)

# ═══════════════════════════════════════
# ENGAGEMENT LEVELS
# ═══════════════════════════════════════
ENGAGEMENT_HIGH_THRESHOLD = get_env_int("ENGAGEMENT_HIGH_THRESHOLD", 70, 50, 90)
ENGAGEMENT_MEDIUM_THRESHOLD = get_env_int("ENGAGEMENT_MEDIUM_THRESHOLD", 40, 20, 60)
ENGAGEMENT_LOW_THRESHOLD = get_env_int("ENGAGEMENT_LOW_THRESHOLD", 10, 0, 30)

# ═══════════════════════════════════════
# EVENT DETECTION
# ═══════════════════════════════════════
DISTRACTION_DURATION_THRESHOLD = get_env_int("DISTRACTION_DURATION_THRESHOLD", 30, 10, 120)
DROWSINESS_DURATION_THRESHOLD = get_env_int("DROWSINESS_DURATION_THRESHOLD", 15, 5, 60)
ATTENTION_DROP_THRESHOLD = get_env_int("ATTENTION_DROP_THRESHOLD", 40, 20, 80)
SUSTAINED_FOCUS_THRESHOLD = get_env_int("SUSTAINED_FOCUS_THRESHOLD", 120, 30, 600)
ZERO_CONCENTRATION_MINUTES = get_env_int("ZERO_CONCENTRATION_MINUTES", 5, 2, 30)
PHONE_PITCH_MIN = get_env_float("PHONE_PITCH_MIN", 25.0, 15.0, 40.0)
PHONE_PITCH_MAX = get_env_float("PHONE_PITCH_MAX", 50.0, 35.0, 70.0)
PHONE_YAW_MAX = get_env_float("PHONE_YAW_MAX", 15.0, 5.0, 30.0)
PHONE_DURATION_THRESHOLD = get_env_int("PHONE_DURATION_THRESHOLD", 10, 5, 60)

# SEC-4: Detection gap threshold
DETECTION_GAP_SECONDS = get_env_int("DETECTION_GAP_SECONDS", 300, 60, 600)
# SEC-4: Minimum blinks expected per 10 minutes (photo detection)
MIN_BLINKS_PER_10MIN = get_env_int("MIN_BLINKS_PER_10MIN", 5, 0, 50)

# ═══════════════════════════════════════
# MEDIAPIPE
# ═══════════════════════════════════════
MP_MAX_NUM_FACES = get_env_int("MP_MAX_NUM_FACES", 6, 1, 10)
MP_MIN_DETECTION_CONFIDENCE = get_env_float("MP_MIN_DETECTION_CONFIDENCE", 0.5, 0.1, 0.9)
MP_MIN_TRACKING_CONFIDENCE = get_env_float("MP_MIN_TRACKING_CONFIDENCE", 0.5, 0.1, 0.9)
MP_REFINE_LANDMARKS = get_env_bool("MP_REFINE_LANDMARKS", "true")

# ═══════════════════════════════════════
# SMOOTHING
# ═══════════════════════════════════════
SCORE_EMA_ALPHA = get_env_float("SCORE_EMA_ALPHA", 0.3, 0.1, 0.9)
SCORE_HISTORY_SIZE = get_env_int("SCORE_HISTORY_SIZE", 30, 10, 100)
# FIX #22: Max gap before EMA reset (seconds)
EMA_RESET_GAP_SECONDS = get_env_float("EMA_RESET_GAP_SECONDS", 10.0, 2.0, 60.0)

# ═══════════════════════════════════════
# DISPLAY
# ═══════════════════════════════════════
CONCENTRATION_WINDOW_NAME = "Phase 2: Concentration Analysis"
DASHBOARD_WIDTH = 320
COLOR_HIGH_ATTENTION = (0, 200, 0)
COLOR_MEDIUM_ATTENTION = (0, 200, 255)
COLOR_LOW_ATTENTION = (0, 0, 255)
COLOR_DROWSY = (0, 0, 200)
COLOR_DASHBOARD_BG = (30, 30, 30)
COLOR_DASHBOARD_TEXT = (220, 220, 220)

# FIX #13: Phase 2 specific keys (not conflicting with S/Q/F/R)
KEY_DETAILS = ord('d')
KEY_PAUSE = ord('p')
KEY_EXPORT = ord('e')
KEY_TOGGLE_OVERLAY = ord('o')

# ═══════════════════════════════════════
# Qt UI (Phase 2 migration)
# ═══════════════════════════════════════
# Q1/Q6 — splitter stretch factors per mode (video : panel)
FOCUS_LAYOUT_NORMAL_STRETCH = (3, 1)   # 75% video / 25% dashboard
FOCUS_LAYOUT_FOCUS_STRETCH  = (1, 3)   # 25% video / 75% focus panel

# QSS stylesheet path (relative to PROJECT_ROOT, resolved by main_concentration_qt.py)
QT_STYLESHEET_PATH = PROJECT_ROOT / "ui" / "qt_styles.qss"

# Reports (export PNG/PDF) directory — created on demand
QT_REPORTS_DIR = LOGS_DIR / "reports"

# ═══════════════════════════════════════
# MEDIAPIPE LANDMARK INDICES
# FIX #15: Verified against MediaPipe FaceMesh spec
# MediaPipe uses a mirrored view (camera view), so:
#   "Right eye" landmarks appear on the LEFT side of the image
#   "Left eye" landmarks appear on the RIGHT side of the image
# We use MediaPipe's naming convention here.
# ═══════════════════════════════════════
NOSE_TIP = 1
CHIN = 152
LEFT_EYE_LEFT = 33      # Left eye outer corner (image-right side)
RIGHT_EYE_RIGHT = 263   # Right eye outer corner (image-left side)
LEFT_MOUTH = 61
RIGHT_MOUTH = 291

# FIX #15: Correct EAR landmarks order: [outer, upper-outer, upper-inner, inner, lower-inner, lower-outer]
# Right eye (appears on LEFT side of image in camera view)
RIGHT_EYE_LANDMARKS = [263, 387, 385, 362, 380, 373]
# Left eye (appears on RIGHT side of image in camera view)
LEFT_EYE_LANDMARKS = [33, 160, 158, 133, 153, 144]

# Iris landmarks (requires refine_landmarks=True)
LEFT_IRIS = [474, 475, 476, 477]
RIGHT_IRIS = [469, 470, 471, 472]
LEFT_EYE_CENTER = 473
RIGHT_EYE_CENTER = 468

# Eye corners for gaze reference
LEFT_EYE_INNER = 133
LEFT_EYE_OUTER = 33
RIGHT_EYE_INNER = 362
RIGHT_EYE_OUTER = 263

# ═══════════════════════════════════════
# 3D MODEL POINTS (lazy loaded)
# SEC-9: numpy not imported at module level
# ═══════════════════════════════════════
_FACE_3D_MODEL_POINTS = None
_PNP_LANDMARK_INDICES = [NOSE_TIP, CHIN, LEFT_EYE_LEFT, RIGHT_EYE_RIGHT, LEFT_MOUTH, RIGHT_MOUTH]


def get_face_3d_model_points():
    """Lazy-load numpy array. SEC-9 fix."""
    global _FACE_3D_MODEL_POINTS
    if _FACE_3D_MODEL_POINTS is None:
        import numpy as np
        _FACE_3D_MODEL_POINTS = np.array([
            (0.0, 0.0, 0.0),
            (0.0, -330.0, -65.0),
            (-225.0, 170.0, -135.0),
            (225.0, 170.0, -135.0),
            (-150.0, -150.0, -125.0),
            (150.0, -150.0, -125.0)
        ], dtype=np.float64)
    return _FACE_3D_MODEL_POINTS


def get_camera_matrix(frame_width: int, frame_height: int):
    """
    FIX #14: Compute camera matrix from estimated FOV instead of
    assuming focal_length = frame_width (which implies 90° FOV).
    """
    import numpy as np
    import math
    fov_rad = math.radians(CAMERA_HORIZONTAL_FOV_DEGREES)
    focal_length = (frame_width / 2.0) / math.tan(fov_rad / 2.0)
    cx = frame_width / 2.0
    cy = frame_height / 2.0
    return np.array([
        [focal_length, 0, cx],
        [0, focal_length, cy],
        [0, 0, 1]
    ], dtype=np.float64)


def print_concentration_config():
    print("\n" + "=" * 60)
    print("  PHASE 2 v2: CONCENTRATION ANALYSIS CONFIGURATION")
    print("=" * 60)
    print(f"\n  Camera: {CONCENTRATION_CAMERA_SOURCE} "
          f"({CONCENTRATION_CAMERA_WIDTH}x{CONCENTRATION_CAMERA_HEIGHT} "
          f"FOV={CAMERA_HORIZONTAL_FOV_DEGREES}°)")
    print(f"  Process every {CONC_PROCESS_EVERY_N_FRAMES} frames, "
          f"max {MAX_TRACKED_STUDENTS} students")
    print(f"  Weights: yaw={WEIGHT_YAW:.0%} pitch={WEIGHT_PITCH:.0%} "
          f"eye={WEIGHT_EYE:.0%} gaze={WEIGHT_GAZE:.0%}")
    print(f"  EAR: open>{EAR_OPEN_THRESHOLD} closed<{EAR_CLOSED_THRESHOLD}")
    print(f"  Levels: high>={ENGAGEMENT_HIGH_THRESHOLD}% "
          f"med>={ENGAGEMENT_MEDIUM_THRESHOLD}% low>={ENGAGEMENT_LOW_THRESHOLD}%")
    if not _PHASE1_AVAILABLE:
        print("  ⚠️  Phase 1 not found — using standalone config")
    print("=" * 60)
