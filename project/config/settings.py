# config/settings.py
"""
Configuration - SPLIT PHONE CAMERA - SECURITY HARDENED - FIXED
✅ Single phone camera split into ENTRY (LEFT) and EXIT (RIGHT) zones
✅ Environment variable support with .env file
✅ FIXED: Added validation for all environment variables
"""
from pathlib import Path
from datetime import timedelta
import os
import sys
import re

# ✅ Load environment variables
try:
    from dotenv import load_dotenv
    load_dotenv()
    USING_ENV_FILE = True
except ImportError:
    USING_ENV_FILE = False
    print("⚠️  python-dotenv not installed. Using default configuration.")
    print("   Install with: pip install python-dotenv")

# =============================
# ✅ VALIDATION FUNCTIONS
# =============================

class ConfigError(Exception):
    """Configuration validation error"""
    pass

def get_env_int(key: str, default: int, min_val: int = None, max_val: int = None) -> int:
    """Get and validate integer from environment"""
    try:
        value = int(os.getenv(key, str(default)))
    except ValueError:
        raise ConfigError(f"{key} must be an integer, got: {os.getenv(key)}")
    
    if min_val is not None and value < min_val:
        raise ConfigError(f"{key} must be >= {min_val}, got: {value}")
    
    if max_val is not None and value > max_val:
        raise ConfigError(f"{key} must be <= {max_val}, got: {value}")
    
    return value

def get_env_float(key: str, default: float, min_val: float = None, max_val: float = None) -> float:
    """Get and validate float from environment"""
    try:
        value = float(os.getenv(key, str(default)))
    except ValueError:
        raise ConfigError(f"{key} must be a number, got: {os.getenv(key)}")
    
    if min_val is not None and value < min_val:
        raise ConfigError(f"{key} must be >= {min_val}, got: {value}")
    
    if max_val is not None and value > max_val:
        raise ConfigError(f"{key} must be <= {max_val}, got: {value}")
    
    return value

def get_env_url(key: str, default: str) -> str:
    """Get and validate URL from environment (HTTP/HTTPS only)"""
    value = os.getenv(key, default)
    
    # Basic URL validation
    if not re.match(r'^https?://', value):
        raise ConfigError(f"{key} must start with http:// or https://, got: {value}")
    
    return value

def get_env_camera_source(key: str, default: str):
    """
    Get camera source - supports BOTH local cameras and IP cameras.
    
    Accepted formats:
      - Integer index:  "0", "1", "2"  → USB/built-in webcam
      - HTTP URL:       "http://192.168.1.100:8080/video"  → IP Webcam phone app
      - HTTPS URL:      "https://..."  → Secure IP camera
      - RTSP URL:       "rtsp://..."   → Professional IP cameras
      - File path:      "video.mp4"    → Test with recorded video
    
    Returns: int for index, str for URL/path
    """
    value = os.getenv(key, default).strip()
    
    # Integer index (local camera)
    if value.isdigit():
        idx = int(value)
        if idx < 0 or idx > 10:
            raise ConfigError(f"{key}: camera index out of range [0-10], got: {idx}")
        return idx
    
    # URL (IP camera) - accept http, https, rtsp
    if re.match(r'^(https?|rtsp)://', value):
        return value
    
    # File path (for testing with recorded video)
    if value.endswith(('.mp4', '.avi', '.mov', '.mkv')):
        return value
    
    raise ConfigError(
        f"{key} invalid format: '{value}'\n"
        f"  Valid formats:\n"
        f"    - Local camera:  0, 1, 2\n"
        f"    - IP Webcam:     http://192.168.1.100:8080/video\n"
        f"    - RTSP:          rtsp://user:pass@192.168.1.100/stream\n"
        f"    - Video file:    /path/to/video.mp4"
    )

def get_env_bool(key: str, default: str) -> bool:
    """Get boolean from environment"""
    return os.getenv(key, default).lower() == "true"

# Project root
PROJECT_ROOT = Path(__file__).parent.parent
DATA_DIR = PROJECT_ROOT / "data"
LOGS_DIR = PROJECT_ROOT / "logs"

# Create directories
DATA_DIR.mkdir(exist_ok=True)
LOGS_DIR.mkdir(exist_ok=True)

# =============================
# ✅ CAMERA CONFIGURATION — 3 separate physical cameras
#   ENTRY door  → CAMERA_ENTRY_URL          (USB index or IP URL)
#   EXIT door   → CAMERA_EXIT_URL           (USB index or IP URL)
#   CLASSROOM   → CONCENTRATION_CAMERA_URL  (defined in concentration_settings.py)
#
# Each accepts the same formats:
#   "0", "1", "2"                 → USB / built-in webcam index
#   "http://192.168.1.100:8080/video"  → IP Webcam (Android app)
#   "rtsp://user:pass@..."        → RTSP camera
#   "/path/to/video.mp4"          → recorded video (testing)
# =============================
try:
    CAMERA_ENTRY_SOURCE = get_env_camera_source("CAMERA_ENTRY_URL", "0")
    CAMERA_EXIT_SOURCE  = get_env_camera_source("CAMERA_EXIT_URL",  "1")

    CAMERA_WIDTH  = get_env_int("CAMERA_WIDTH",  1280, min_val=320, max_val=3840)
    CAMERA_HEIGHT = get_env_int("CAMERA_HEIGHT",  720, min_val=240, max_val=2160)
    CAMERA_FPS    = get_env_int("CAMERA_FPS",      30, min_val=1,   max_val=60)

except ConfigError as e:
    print(f"❌ Configuration Error: {e}")
    print("Please check your .env file")
    sys.exit(1)

# =============================
# ⚡ PERFORMANCE OPTIMIZATION
# =============================
try:
    FACE_SCALE = get_env_float("FACE_SCALE", 0.4, min_val=0.1, max_val=1.0)
    PROCESS_EVERY_N_FRAMES = get_env_int("PROCESS_EVERY_N_FRAMES", 5, min_val=1, max_val=30)
    FACE_DETECTION_MODEL = os.getenv("FACE_DETECTION_MODEL", "hog")
    ENABLE_FRAME_SKIP = get_env_bool("ENABLE_FRAME_SKIP", "true")
    MAX_FRAME_AGE_MS = get_env_int("MAX_FRAME_AGE_MS", 200, min_val=50, max_val=1000)
except ConfigError as e:
    print(f"❌ Configuration Error: {e}")
    sys.exit(1)

# =============================
# FACE RECOGNITION
# =============================
KNOWN_FACES_DIR = DATA_DIR / "known_faces"
UNKNOWN_FACES_DIR = DATA_DIR / "unknown_faces"

try:
    RECOGNITION_TOLERANCE_STRICT = get_env_float("RECOGNITION_TOLERANCE_STRICT", 0.38, min_val=0.1, max_val=0.6)
    RECOGNITION_TOLERANCE_NORMAL = get_env_float("RECOGNITION_TOLERANCE_NORMAL", 0.48, min_val=0.1, max_val=0.7)
    RECOGNITION_TOLERANCE_LOOSE = get_env_float("RECOGNITION_TOLERANCE_LOOSE", 0.58, min_val=0.1, max_val=0.8)
    
    MIN_FACE_SIZE = get_env_int("MIN_FACE_SIZE", 40, min_val=20, max_val=200)
    MIN_CONFIDENCE_FOR_TRACKING = get_env_float("MIN_CONFIDENCE_FOR_TRACKING", 0.30, min_val=0.0, max_val=1.0)
    
    ENCODINGS_PER_STUDENT = get_env_int("ENCODINGS_PER_STUDENT", 3, min_val=1, max_val=10)
    USE_VOTING_SYSTEM = get_env_bool("USE_VOTING_SYSTEM", "false")
except ConfigError as e:
    print(f"❌ Configuration Error: {e}")
    sys.exit(1)

# Create directories
KNOWN_FACES_DIR.mkdir(exist_ok=True)
UNKNOWN_FACES_DIR.mkdir(exist_ok=True)

# =============================
# SESSION SETTINGS - COURSE
# =============================
try:
    COURSE_SESSION_DURATION = timedelta(
        minutes=get_env_int("COURSE_SESSION_DURATION_MINUTES", 3, min_val=1, max_val=300)
    )
    COURSE_PAUSE_DURATION = timedelta(
        minutes=get_env_float("COURSE_PAUSE_DURATION_MINUTES", 1.5, min_val=0, max_val=60)
    )
    COURSE_LATE_THRESHOLD = timedelta(
        minutes=get_env_int("COURSE_LATE_THRESHOLD_MINUTES", 1, min_val=0, max_val=60)
    )
except ConfigError as e:
    print(f"❌ Configuration Error: {e}")
    sys.exit(1)

# =============================
# SESSION SETTINGS - EXAM
# =============================
try:
    EXAM_SESSION_DURATION = timedelta(
        minutes=get_env_int("EXAM_SESSION_DURATION_MINUTES", 90, min_val=1, max_val=480)
    )
    EXAM_PAUSE_DURATION = timedelta(minutes=0)
    EXAM_LATE_THRESHOLD = timedelta(
        minutes=get_env_int("EXAM_LATE_THRESHOLD_MINUTES", 20, min_val=0, max_val=60)
    )
except ConfigError as e:
    print(f"❌ Configuration Error: {e}")
    sys.exit(1)

# =============================
# DATABASE
# =============================
DATABASE_FILE = DATA_DIR / "attendance.db"
EXCEL_FILE = DATA_DIR / "attendance_report.xlsx"

# =============================
# DATA RETENTION POLICY
# =============================
try:
    DATA_RETENTION_DAYS = get_env_int("DATA_RETENTION_DAYS", 30, min_val=1, max_val=365)
    AUTO_CLEANUP_ON_STARTUP = get_env_bool("AUTO_CLEANUP_ON_STARTUP", "true")
except ConfigError as e:
    print(f"❌ Configuration Error: {e}")
    sys.exit(1)

# =============================
# DISPLAY
# =============================
WINDOW_NAME = "Attendance System"
WINDOW_NAME_SINGLE = WINDOW_NAME

COLOR_ENTRY   = (0, 255, 0)        # green — kept for Qt UI accents
COLOR_EXIT    = (0, 0, 255)        # red
COLOR_KNOWN   = (0, 255, 0)
COLOR_UNKNOWN = (0, 0, 255)

# =============================
# MOVEMENT TRACKING
# =============================
try:
    COOLDOWN_SECONDS = get_env_int("COOLDOWN_SECONDS", 3, min_val=1, max_val=60)
except ConfigError as e:
    print(f"❌ Configuration Error: {e}")
    sys.exit(1)

# =============================
# PERFORMANCE MONITORING
# =============================
ENABLE_PERFORMANCE_LOGGING = get_env_bool("ENABLE_PERFORMANCE_LOGGING", "true")
try:
    PERFORMANCE_LOG_INTERVAL = get_env_float("PERFORMANCE_LOG_INTERVAL", 5.0, min_val=1.0, max_val=60.0)
except ConfigError as e:
    print(f"❌ Configuration Error: {e}")
    sys.exit(1)

# =============================
# ✅ SECURITY SETTINGS
# =============================
try:
    MAX_IMAGE_SIZE_MB = get_env_int("MAX_IMAGE_SIZE_MB", 10, min_val=1, max_val=100)
    MAX_LOG_SIZE_MB = get_env_int("MAX_LOG_SIZE_MB", 50, min_val=10, max_val=500)
    MAX_STUDENT_NAME_LENGTH = get_env_int("MAX_STUDENT_NAME_LENGTH", 50, min_val=10, max_val=100)
    MAX_COMMENT_LENGTH = get_env_int("MAX_COMMENT_LENGTH", 500, min_val=100, max_val=2000)
except ConfigError as e:
    print(f"❌ Configuration Error: {e}")
    sys.exit(1)

# =============================
# ✅ NEW: PERFORMANCE CONSTANTS
# =============================
FRAMES_PER_CLEANUP = 600  # ~20 seconds at 30 FPS
MIN_TRANSIT_TIME_SECONDS = 1.0  # Minimum realistic walk time
MAX_TRANSIT_TIME_SECONDS = 300.0  # 5 minutes max
MIN_POSITION_CHANGE_PIXELS = 100
MAX_POSITION_VARIANCE_PIXELS = 50
SIGNIFICANT_MOVEMENT_PIXELS = 100

# ✅ Print configuration summary
if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("   PHASE 1 CONFIGURATION SUMMARY (3-camera setup)")
    print("=" * 60)
    if USING_ENV_FILE:
        print("✅ Configuration loaded from .env file")
    else:
        print("⚠️  Using default configuration (no .env file found)")

    print("\n📹 Cameras:")
    print(f"   ENTRY door : {CAMERA_ENTRY_SOURCE}")
    print(f"   EXIT  door : {CAMERA_EXIT_SOURCE}")
    print(f"   Resolution : {CAMERA_WIDTH}x{CAMERA_HEIGHT}  @{CAMERA_FPS} FPS")

    print("\n⚡ Performance:")
    print(f"   Face Scale       : {FACE_SCALE}")
    print(f"   Process every    : {PROCESS_EVERY_N_FRAMES} frames")
    print(f"   Detection model  : {FACE_DETECTION_MODEL}")
    print("\n" + "=" * 60)
