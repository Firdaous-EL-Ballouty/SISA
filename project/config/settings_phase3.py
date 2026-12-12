# config/settings_phase3.py
"""
Phase 3 — Fraud Detection Configuration
Mirrors the structure of settings.py and concentration_settings.py.

All constants are configurable via .env file or environment variables.
This file is imported lazily (only when the Fraud tab is activated),
so it raises ConfigError instead of calling sys.exit().
"""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import List

# ── Graceful import of Phase 1 helpers ───────────────────────────────────────
try:
    from config.settings import (
        get_env_int, get_env_float, get_env_bool, get_env_camera_source,
        ConfigError, PROJECT_ROOT, DATA_DIR, LOGS_DIR, DATABASE_FILE,
        KNOWN_FACES_DIR,
    )
    _PHASE1_AVAILABLE = True
except ImportError:
    _PHASE1_AVAILABLE = False
    PROJECT_ROOT = Path(__file__).parent.parent
    DATA_DIR     = PROJECT_ROOT / "data"
    LOGS_DIR     = PROJECT_ROOT / "logs"
    DATABASE_FILE = DATA_DIR / "attendance.db"
    KNOWN_FACES_DIR = DATA_DIR / "known_faces"

    class ConfigError(Exception):
        pass

    def get_env_int(key, default, min_val=None, max_val=None):
        try:
            v = int(os.getenv(key, str(default)))
        except ValueError:
            raise ConfigError(f"{key} must be an integer")
        if min_val is not None and v < min_val:
            raise ConfigError(f"{key} must be >= {min_val}, got {v}")
        if max_val is not None and v > max_val:
            raise ConfigError(f"{key} must be <= {max_val}, got {v}")
        return v

    def get_env_float(key, default, min_val=None, max_val=None):
        try:
            v = float(os.getenv(key, str(default)))
        except ValueError:
            raise ConfigError(f"{key} must be a number")
        if min_val is not None and v < min_val:
            raise ConfigError(f"{key} must be >= {min_val}, got {v}")
        if max_val is not None and v > max_val:
            raise ConfigError(f"{key} must be <= {max_val}, got {v}")
        return v

    def get_env_bool(key, default):
        return os.getenv(key, default).lower() == "true"

    def get_env_camera_source(key, default):
        value = os.getenv(key, str(default)).strip()
        if value.isdigit():
            return int(value)
        return value

# ── Project directories ───────────────────────────────────────────────────────
MODELS_DIR   = PROJECT_ROOT / "models"
EVIDENCE_DIR = PROJECT_ROOT / "evidence"
DASHBOARD_DIR = DATA_DIR / "fraud_dashboard"

# Create on import — safe with exist_ok=True (NC3 fix)
MODELS_DIR.mkdir(exist_ok=True)
EVIDENCE_DIR.mkdir(exist_ok=True)
DASHBOARD_DIR.mkdir(exist_ok=True)
LOGS_DIR.mkdir(exist_ok=True)

# ── Camera (Phase 3 — dedicated fraud camera, default index 3) ────────────────
# Set FRAUD_CAMERA_URL in .env to override
try:
    FRAUD_CAMERA_SOURCE = get_env_camera_source("FRAUD_CAMERA_URL", "3")
    FRAUD_FRAME_WIDTH   = get_env_int("FRAUD_FRAME_WIDTH",  1280, min_val=320, max_val=3840)
    FRAUD_FRAME_HEIGHT  = get_env_int("FRAUD_FRAME_HEIGHT",  720, min_val=240, max_val=2160)
    FRAUD_FPS_TARGET    = get_env_int("FRAUD_FPS_TARGET",     30, min_val=1,   max_val=60)
except ConfigError:
    raise

# ── Processing performance ────────────────────────────────────────────────────
# NC10 fix: process every frame (not every 3rd) so LSTM window = true 5 sec
try:
    FRAUD_PROCESS_EVERY_N_FRAMES = get_env_int(
        "FRAUD_PROCESS_EVERY_N_FRAMES", 1, min_val=1, max_val=10
    )
    # Adaptive skip: if one cycle exceeds this, auto-increment skip counter
    FRAUD_TARGET_ANALYSIS_MS = get_env_int(
        "FRAUD_TARGET_ANALYSIS_MS", 80, min_val=20, max_val=500
    )
    FRAUD_MAX_STUDENTS = get_env_int(
        "FRAUD_MAX_STUDENTS", 5, min_val=1, max_val=10
    )
except ConfigError:
    raise

# ── Face re-identification ────────────────────────────────────────────────────
try:
    FRAUD_REID_INTERVAL_SEC = get_env_int(
        "FRAUD_REID_INTERVAL_SEC", 30, min_val=5, max_val=300
    )
    # Pixels to expand student face bbox for MediaPipe crop
    FRAUD_FACE_BBOX_PADDING = get_env_int(
        "FRAUD_FACE_BBOX_PADDING", 60, min_val=10, max_val=200
    )
except ConfigError:
    raise

# ── YOLOv8 ───────────────────────────────────────────────────────────────────
YOLO_MODEL_PATH: Path = MODELS_DIR / "yolov8n.pt"

try:
    YOLO_CONFIDENCE_THRESHOLD = get_env_float(
        "YOLO_CONFIDENCE_THRESHOLD", 0.60, min_val=0.1, max_val=1.0
    )
except ConfigError:
    raise

FORBIDDEN_OBJECTS: List[str] = [
    "cell phone",   # smartphone
    "book",         # livre
    "backpack",     # sac à dos
    "laptop",       # ordinateur portable
    "remote",       # télécommande (ressemble à un téléphone)
]

# ── Composite score weights (must sum to 1.0) ─────────────────────────────────
COMPOSITE_WEIGHTS = {
    "yolo":      0.35,
    "head_yaw":  0.25,
    "hands":     0.20,
    "gaze":      0.15,
    "body_lean": 0.05,
}

try:
    RISK_HIGH_THRESHOLD   = get_env_float(
        "RISK_HIGH_THRESHOLD",   0.70, min_val=0.5, max_val=1.0
    )
    RISK_MEDIUM_THRESHOLD = get_env_float(
        "RISK_MEDIUM_THRESHOLD", 0.40, min_val=0.1, max_val=0.7
    )
except ConfigError:
    raise

RISK_LEVELS = ["Low", "Medium", "High"]

# ── LSTM ─────────────────────────────────────────────────────────────────────
LSTM_MODEL_PATH: Path = MODELS_DIR / "lstm_fraud_model.h5"

try:
    # 150 frames @ ~30fps = ~5 real seconds (NC10 fix — analyze every frame)
    LSTM_WINDOW_SIZE = get_env_int("LSTM_WINDOW_SIZE", 150, min_val=30, max_val=600)
    LSTM_N_FEATURES  = 7   # fixed: head_yaw, pitch, gaze_x, gaze_y,
                           #        hand_visibility, body_lean, gaze_alt_rate
except ConfigError:
    raise

# ── Isolation Forest ─────────────────────────────────────────────────────────
ISO_FOREST_MODEL_PATH: Path = MODELS_DIR / "isolation_forest_model.pkl"

try:
    ISO_FOREST_CONTAMINATION = get_env_float(
        "ISO_FOREST_CONTAMINATION", 0.05, min_val=0.01, max_val=0.5
    )
except ConfigError:
    raise

# ── Behaviour thresholds (MediaPipe) ─────────────────────────────────────────
try:
    HEAD_YAW_MAX   = get_env_float("HEAD_YAW_MAX",   90.0, min_val=10.0, max_val=180.0)
    HEAD_PITCH_MAX = get_env_float("HEAD_PITCH_MAX",  90.0, min_val=10.0, max_val=180.0)
    BODY_LEAN_MAX  = get_env_float("BODY_LEAN_MAX",   45.0, min_val=5.0,  max_val=90.0)
    GAZE_ALT_MAX   = get_env_float("GAZE_ALT_MAX",    20.0, min_val=1.0,  max_val=100.0)
except ConfigError:
    raise

# ── Alert cooldowns (per risk level — our improvement over flat 10s) ──────────
try:
    ALERT_COOLDOWN_HIGH_SEC   = get_env_int(
        "ALERT_COOLDOWN_HIGH_SEC",   30, min_val=5, max_val=300
    )
    ALERT_COOLDOWN_MEDIUM_SEC = get_env_int(
        "ALERT_COOLDOWN_MEDIUM_SEC", 10, min_val=3, max_val=120
    )
    # How many consecutive Medium alerts → escalate to High regardless of score
    ALERT_ESCALATION_COUNT = get_env_int(
        "ALERT_ESCALATION_COUNT", 3, min_val=2, max_val=10
    )
except ConfigError:
    raise

# ── Power BI CSV export ───────────────────────────────────────────────────────
FRAUD_CSV_EXPORT_PATH: Path = DASHBOARD_DIR / "fraud_events.csv"

# ── Validation UI ─────────────────────────────────────────────────────────────
FRAUD_VALIDATION_STATUS_PENDING  = "En attente"
FRAUD_VALIDATION_STATUS_APPROVED = "Validé"
FRAUD_VALIDATION_STATUS_REJECTED = "Rejeté"


# ═════════════════════════════════════════════════════════════════════════════
# Dependency + model health check  (NC2, NC4 fix)
# Call this before launching the fraud pipeline.
# Returns a list of human-readable issue strings; empty list = all good.
# ═════════════════════════════════════════════════════════════════════════════
def check_phase3_deps() -> list:
    """
    Verify all Phase 3 runtime dependencies and model files.
    Returns list of issue strings; empty = ready to run.
    """
    issues: list = []

    # 1. mediapipe — must have mp.solutions (removed in >=0.10.10)
    try:
        import mediapipe as mp
        if not hasattr(mp, "solutions"):
            issues.append(
                "mediapipe version incompatible: mp.solutions not found.\n"
                "  Fix: pip install mediapipe==0.10.9"
            )
    except ImportError:
        issues.append(
            "mediapipe not installed.\n"
            "  Fix: pip install mediapipe==0.10.9"
        )

    # 2. tensorflow — must be 2.13.x (protobuf conflict with >=2.14)
    try:
        import tensorflow as tf
        major, minor = (int(x) for x in tf.__version__.split(".")[:2])
        if (major, minor) < (2, 13):
            issues.append(
                f"tensorflow {tf.__version__} too old — need 2.13.x.\n"
                "  Fix: pip install tensorflow==2.13.0"
            )
        elif (major, minor) >= (2, 14):
            issues.append(
                f"tensorflow {tf.__version__} has protobuf conflict with mediapipe.\n"
                "  Fix: pip install tensorflow==2.13.0"
            )
    except ImportError:
        issues.append(
            "tensorflow not installed.\n"
            "  Fix: pip install tensorflow==2.13.0"
        )

    # 3. ultralytics (YOLOv8)
    try:
        import ultralytics  # noqa: F401
    except ImportError:
        issues.append(
            "ultralytics not installed.\n"
            "  Fix: pip install ultralytics>=8.0.0"
        )

    # 4. YOLOv8 model file (NC4 fix — won't auto-download in offline classrooms)
    if not YOLO_MODEL_PATH.exists():
        issues.append(
            f"YOLOv8 model not found: {YOLO_MODEL_PATH}\n"
            "  Option 1: copy yolov8n.pt from original fraud_detection_phase3/models/\n"
            "  Option 2: with internet: python -c \"from ultralytics import YOLO; YOLO('yolov8n.pt')\""
            f"\n             then move yolov8n.pt to {MODELS_DIR}/"
        )

    # 5. LSTM model
    if not LSTM_MODEL_PATH.exists():
        issues.append(
            f"LSTM model not found: {LSTM_MODEL_PATH}\n"
            "  Fix: run_system.py → [8] Train Phase 3 models"
        )

    # 6. Isolation Forest model
    if not ISO_FOREST_MODEL_PATH.exists():
        issues.append(
            f"Isolation Forest model not found: {ISO_FOREST_MODEL_PATH}\n"
            "  Fix: run_system.py → [8] Train Phase 3 models"
        )

    return issues


# ── .env additions documentation (append to your .env file if needed) ─────────
_ENV_DOCS = """
# ── Phase 3 — Fraud Detection (add to .env to override defaults) ──
# FRAUD_CAMERA_URL=3            # camera index or IP URL for fraud camera
# FRAUD_FRAME_WIDTH=1280
# FRAUD_FRAME_HEIGHT=720
# FRAUD_FPS_TARGET=30
# FRAUD_PROCESS_EVERY_N_FRAMES=1
# FRAUD_TARGET_ANALYSIS_MS=80
# FRAUD_MAX_STUDENTS=5
# FRAUD_REID_INTERVAL_SEC=30
# FRAUD_FACE_BBOX_PADDING=60
# YOLO_CONFIDENCE_THRESHOLD=0.60
# RISK_HIGH_THRESHOLD=0.70
# RISK_MEDIUM_THRESHOLD=0.40
# LSTM_WINDOW_SIZE=150
# ISO_FOREST_CONTAMINATION=0.05
# HEAD_YAW_MAX=90.0
# HEAD_PITCH_MAX=90.0
# BODY_LEAN_MAX=45.0
# GAZE_ALT_MAX=20.0
# ALERT_COOLDOWN_HIGH_SEC=30
# ALERT_COOLDOWN_MEDIUM_SEC=10
# ALERT_ESCALATION_COUNT=3
"""

# ── Summary (python -m config.settings_phase3) ───────────────────────────────
if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("   PHASE 3 CONFIGURATION SUMMARY — Fraud Detection")
    print("=" * 60)
    print(f"\n📹 Fraud Camera   : {FRAUD_CAMERA_SOURCE}")
    print(f"   Resolution     : {FRAUD_FRAME_WIDTH}x{FRAUD_FRAME_HEIGHT} @ {FRAUD_FPS_TARGET} FPS")
    print(f"\n🔍 Detection")
    print(f"   YOLO model     : {YOLO_MODEL_PATH}")
    print(f"   YOLO threshold : {YOLO_CONFIDENCE_THRESHOLD}")
    print(f"   LSTM model     : {LSTM_MODEL_PATH}")
    print(f"   LSTM window    : {LSTM_WINDOW_SIZE} frames")
    print(f"   IF model       : {ISO_FOREST_MODEL_PATH}")
    print(f"\n⚡ Performance")
    print(f"   Process every  : {FRAUD_PROCESS_EVERY_N_FRAMES} frame(s)")
    print(f"   Target ms/frame: {FRAUD_TARGET_ANALYSIS_MS} ms")
    print(f"   Max students   : {FRAUD_MAX_STUDENTS}")
    print(f"   Re-ID interval : {FRAUD_REID_INTERVAL_SEC} s")
    print(f"\n⚠️  Alerts")
    print(f"   Cooldown High  : {ALERT_COOLDOWN_HIGH_SEC} s")
    print(f"   Cooldown Medium: {ALERT_COOLDOWN_MEDIUM_SEC} s")
    print(f"   Escalate after : {ALERT_ESCALATION_COUNT} consecutive Medium alerts")
    print(f"\n📁 Paths")
    print(f"   Models         : {MODELS_DIR}")
    print(f"   Evidence       : {EVIDENCE_DIR}")
    print(f"   DB             : {DATABASE_FILE}")
    print(f"   CSV export     : {FRAUD_CSV_EXPORT_PATH}")
    print("\n🔎 Dependency check:")
    issues = check_phase3_deps()
    if issues:
        for i in issues:
            print(f"  ❌ {i}")
    else:
        print("  ✅ All dependencies OK")
    print("=" * 60)
