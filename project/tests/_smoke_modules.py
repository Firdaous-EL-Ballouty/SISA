"""L3 — instantiate and exercise each core module's main classes."""

import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).parent.parent))

from datetime import datetime, timedelta

PASS = 0
FAIL = 0


def check(label, ok, info=""):
    global PASS, FAIL
    if ok:
        PASS += 1
        print(f"  PASS  {label}{('   ' + info) if info else ''}")
    else:
        FAIL += 1
        print(f"  FAIL  {label}{('   ' + info) if info else ''}")
    return ok


def section(name):
    print(f"\n── {name} ──")


# ── 1. core/camera_manager.py ───────────────────────────────────────────────
section("core.camera_manager")
from core.camera_manager import CameraManager
cm = CameraManager(99)  # bogus index
check("CameraManager init", cm.source == 99 and cm.consecutive_failures == 0)
check("CameraManager status before connect", cm.status == "Disconnected")
check("CameraManager connect(99) returns False", not cm.connect())
cm.release()

# ── 2. core/event_tracker.py ────────────────────────────────────────────────
section("core.event_tracker (MovementTracker)")
from core.event_tracker import MovementTracker
from data.models import EventType
tr = MovementTracker("ENTRY")
now = datetime.now()
e1 = tr.update("Alice", 100, 0.85, now)
check("First detection returns None", e1 is None)
e2 = tr.update("Alice", 110, 0.86, now + timedelta(milliseconds=200))
check("Second stable → ENTRY fires", e2 == EventType.ENTRY)
e3 = tr.update("Alice", 115, 0.86, now + timedelta(milliseconds=400))
check("Within cooldown → no event", e3 is None)
# After cooldown + significant movement
e4 = tr.update("Alice", 350, 0.86, now + timedelta(seconds=5))
check("After 5s + 250px move → ENTRY fires again", e4 == EventType.ENTRY)
data = tr.get_cross_camera_validation_data("Alice")
check("Cross-camera validation data present", data is not None and data["total_events"] == 2)

# ── 3. core/concentration_tracker.py ─────────────────────────────────────────
section("core.concentration_tracker (ConcentrationTracker)")
from core.concentration_tracker import ConcentrationTracker
from data.concentration_models import EngagementLevel, StudentFocusData
ct = ConcentrationTracker("SMOKE_CT", actual_fps=5.0)
ct.start_session()
ct.HISTORY_SAMPLE_INTERVAL_SEC = 0.0
now = datetime.now()
for i, sc in enumerate([90, 85, 80, 35, 20, 5]):
    ct.update_student("Alice", sc, None, None,
                      EngagementLevel.HIGH if sc >= 70 else EngagementLevel.LOW,
                      (50, 200, 150, 100), now + timedelta(seconds=i))
state = ct.class_state.student_states["Alice"]
check("scores_history capped at SCORE_HISTORY_SIZE", len(state.scores_history) == 6)
check("all_scores not truncated (FIX #9)", len(state.all_scores) == 6)
check("history has 6 samples", len(ct.history["Alice"]) == 6)
stats = ct.get_student_stats("Alice")
check("get_student_stats fields present",
      all(k in stats for k in ("mean", "median", "std", "min", "max", "n_samples", "time_by_level")))
check("min_time/max_time are datetime",
      isinstance(stats["min_time"], datetime) and isinstance(stats["max_time"], datetime))
snap = ct.get_class_state(db=None, fps=12.0, latency_ms=85.0)
check("ClassStateSnapshot type", type(snap).__name__ == "ClassStateSnapshot")
check("Snapshot has Alice", "Alice" in snap.students and isinstance(snap.students["Alice"], StudentFocusData))
check("Snapshot fps/latency stored", snap.fps == 12.0 and snap.latency_ms == 85.0)
summaries = ct.generate_summaries()
check("Summaries: 1 student", len(summaries) == 1)
check("Summary uses all_scores stats",
      summaries[0].min_attention == 5 and summaries[0].max_attention == 90)

# ── 4. core/attention_analyzer.py ───────────────────────────────────────────
section("core.attention_analyzer")
from core.attention_analyzer import AttentionAnalyzer
from data.concentration_models import HeadPose, EyeMetrics, EyeState, GazeTarget
# Each scenario uses a FRESH analyzer so the EMA doesn't carry state.
a1 = AttentionAnalyzer()
score_focused = a1.calculate_attention(
    HeadPose(yaw=0, pitch=0, roll=0),
    EyeMetrics(left_ear=0.25, right_ear=0.25, average_ear=0.25,
               state=EyeState.OPEN, gaze_target=GazeTarget.BOARD),
)
check("Focused → high score (>=70)", score_focused >= 70, f"got {score_focused}")

a2 = AttentionAnalyzer()
# Use the audit-test scenario: yaw=60+pitch=35 + closed(3) → must stay <45 (FIX #7)
score_distracted = a2.calculate_attention(
    HeadPose(yaw=60, pitch=35, roll=0),
    EyeMetrics(left_ear=0.12, right_ear=0.11, average_ear=0.115,
               state=EyeState.CLOSED, consecutive_closed_frames=3,
               gaze_target=GazeTarget.UNKNOWN),
)
check("Distracted (yaw60+pitch35+closed3) → <45 (FIX #7)",
      score_distracted < 45, f"got {score_distracted}")

a3 = AttentionAnalyzer()
score_none = a3.calculate_attention(None, None)
check("Both None on fresh analyzer → <=10", score_none <= 10, f"got {score_none}")

check("Yaw 15° = 100", AttentionAnalyzer._yaw_score(15) == 100)
check("Pitch 60° = 0", AttentionAnalyzer._pitch_score(60) == 0)

# ── 5. core/eye_state_detector.py ───────────────────────────────────────────
section("core.eye_state_detector")
from core.eye_state_detector import EyeStateDetector
det = EyeStateDetector(student_name="Alice")
check("EyeStateDetector accepts student_name (FIX #23)", det.student_name == "Alice")
check("Has _consecutive_closed counter", hasattr(det, "_consecutive_closed"))

# ── 6. core/face_matcher.py ─────────────────────────────────────────────────
section("core.face_matcher")
import numpy as np
from core.face_matcher import _min_cost_assignment
cost = np.array([[10, 100], [100, 10]], dtype=float)
result = _min_cost_assignment(cost, 150)
check("2x2 optimal assignment", set(result) == {(0, 0), (1, 1)})

# ── 7. core/head_pose_estimator.py ──────────────────────────────────────────
section("core.head_pose_estimator")
from core.head_pose_estimator import HeadPoseEstimator
hp = HeadPoseEstimator()
check("HeadPoseEstimator init", hp is not None)
hp.close()

# ── 8. core/secure_logger.py ────────────────────────────────────────────────
section("core.secure_logger")
from core.secure_logger import SecureLogger
import os
tmp_logs = Path(tempfile.mkdtemp(prefix="logs_"))
logger = SecureLogger(tmp_logs)
logger.log_security_event("UNIT_TEST", {"data": "x"})
logger.log_validation(123, "alice", "OK")
logger.log_unknown_face("S1", "DETECTED", "details")
files = list(tmp_logs.glob("*.log"))
check("SecureLogger writes log files", len(files) >= 1, f"created {len(files)} log files")

# ── 9. data/database.py ─────────────────────────────────────────────────────
section("data.database")
from data.database import Database
tmp_db = Path(tempfile.mkdtemp(prefix="db_")) / "test.db"
db = Database(tmp_db)
n_tables = db.table_count()
check("Database creates Phase 1 tables (>=8)", n_tables >= 8, f"{n_tables} tables")
db.add_student("Alice"); db.add_student("Bob")
# Create session
import sqlite3
sid = "TEST_SESS_001"
conn = sqlite3.connect(str(tmp_db))
conn.execute(
    "INSERT INTO sessions (session_id, date, heure_debut, heure_fin) "
    "VALUES (?, '2026-01-01', '10:00:00', '11:00:00')",
    (sid,),
)
conn.commit()
conn.close()
db.save_unknown_face(session_id=sid, detection_time="10:30:00",
                     detection_date="2026-01-01", confidence=0.4,
                     image_path="/tmp/x.jpg")
n_rows = db._get_conn().execute(
    "SELECT COUNT(*) FROM unknown_faces WHERE session_id=?", (sid,)).fetchone()[0]
check("save_unknown_face persists", n_rows == 1)

# Modules
modules = db.get_all_modules()
check("get_all_modules returns list", isinstance(modules, list))

# ── 10. data/concentration_db.py ────────────────────────────────────────────
section("data.concentration_db")
from data.concentration_db import ConcentrationDB, _ts, sanitize_student_name
ts = _ts(datetime(2026, 4, 28, 10, 30, 15, 123456))
check("_ts uses microseconds (FIX #20)", ".123456" in ts)
check("sanitize_student_name passes Valid_Name",
      sanitize_student_name("Valid_Name") == "Valid_Name")
cdb = ConcentrationDB(tmp_db)
cdb.close()
check("ConcentrationDB init", True)

# ── 11. data/migrate_concentration.py ───────────────────────────────────────
section("data.migrate_concentration")
from data.migrate_concentration import migrate
migrate(tmp_db)
conn = sqlite3.connect(str(tmp_db))
tables = [r[0] for r in conn.execute(
    "SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
conn.close()
expected = {"attention_metrics", "engagement_summary", "attention_events", "concentration_anomalies"}
check("Phase 2 migration creates tables",
      expected.issubset(set(tables)),
      f"missing: {expected - set(tables)}")

# ── 12. data/export.py ──────────────────────────────────────────────────────
section("data.export")
from data.export import ExportManager
em = ExportManager(db)
check("ExportManager init", em is not None)

# ── 13. data/models.py ──────────────────────────────────────────────────────
section("data.models")
from data.models import (
    AttendanceStatus, ConfidenceLevel, EventType,
    Student, AttendanceEvent, AttendanceRecord, FaceResult,
)
check("AttendanceStatus enum has PRESENT", AttendanceStatus.PRESENT.value == "Présent")
check("ConfidenceLevel enum has HIGH", ConfidenceLevel.HIGH.value == "HIGH_CONFIDENCE")
check("EventType has ENTRY/EXIT", EventType.ENTRY and EventType.EXIT)
fr = FaceResult(name="Alice", location=(50, 200, 150, 100),
                confidence=0.87, center_x=150, is_known=True,
                confidence_level=ConfidenceLevel.HIGH)
check("FaceResult constructible", fr.name == "Alice" and fr.confidence == 0.87)

# ── 14. data/concentration_models.py ────────────────────────────────────────
section("data.concentration_models")
from data.concentration_models import (
    HeadPose, EyeMetrics, EyeState, GazeTarget, StudentConcentrationState,
    ClassConcentrationState, StudentFocusData, ClassStateSnapshot,
    safe_float, clamp,
)
import math
hp = HeadPose(yaw=float("nan"), pitch=float("inf"), roll=-200.0)
check("HeadPose clamps NaN", not math.isnan(hp.yaw))
check("HeadPose clamps Inf", not math.isinf(hp.pitch))
check("HeadPose clamps roll", hp.roll >= -90)
check("safe_float drops NaN", safe_float(float("nan"), 0.5) == 0.5)
check("clamp [-90,90] works", clamp(150, -90, 90) == 90)

# ── 15. security/validators.py ──────────────────────────────────────────────
section("security.validators")
from security.validators import (
    sanitize_student_name, validate_positive_integer,
    validate_session_choice, ValidationError,
)
check("sanitize_student_name passes Alice", sanitize_student_name("Alice") == "Alice")
try:
    sanitize_student_name("../../etc/passwd")
    check("Path traversal blocked", False)
except ValidationError:
    check("Path traversal blocked", True)
check("validate_positive_integer", validate_positive_integer("42", "n") == 42)
try:
    validate_positive_integer("-5", "n")
    check("Negative blocked", False)
except ValidationError:
    check("Negative blocked", True)
check("validate_session_choice('1') -> Cours",
      validate_session_choice("1") == "Cours")
check("validate_session_choice('2') -> Examen",
      validate_session_choice("2") == "Examen")

# ── 16. core/face_recognition.py ────────────────────────────────────────────
section("core.face_recognition")
from core.face_recognition import FaceRecognizer
fr = FaceRecognizer()
students = fr.get_student_list()
check("FaceRecognizer loads encodings", isinstance(students, list))
print(f"        students loaded: {students}")

# ── 17. core/session_manager.py ─────────────────────────────────────────────
section("core.session_manager")
from core.session_manager import SessionManager
sm = SessionManager(db)
sid = sm.start_session("Cours")
check("SessionManager.start_session returns id", sid and sid.startswith("Session_"))
sm.finalize(["Alice", "Bob"])
check("SessionManager.finalize runs without error", True)

# ── 18. config/settings.py ──────────────────────────────────────────────────
section("config.settings")
import config.settings as s
check("CAMERA_ENTRY_SOURCE present", hasattr(s, "CAMERA_ENTRY_SOURCE"))
check("CAMERA_EXIT_SOURCE present", hasattr(s, "CAMERA_EXIT_SOURCE"))
check("CAMERA_URL gone", not hasattr(s, "CAMERA_URL"))
check("USE_SPLIT_ZONES gone", not hasattr(s, "USE_SPLIT_ZONES"))

# ── 19. config/concentration_settings.py ─────────────────────────────────────
section("config.concentration_settings")
import config.concentration_settings as cs
check("CONCENTRATION_CAMERA_SOURCE present",
      hasattr(cs, "CONCENTRATION_CAMERA_SOURCE"))
check("Weights normalize to 1.0",
      abs(cs.WEIGHT_YAW + cs.WEIGHT_PITCH + cs.WEIGHT_EYE + cs.WEIGHT_GAZE - 1.0) < 0.01)
check("FOCUS_LAYOUT_NORMAL_STRETCH = (3,1)",
      cs.FOCUS_LAYOUT_NORMAL_STRETCH == (3, 1))
check("FOCUS_LAYOUT_FOCUS_STRETCH = (1,3)",
      cs.FOCUS_LAYOUT_FOCUS_STRETCH == (1, 3))

# ── Summary ─────────────────────────────────────────────────────────────────
print()
print("=" * 60)
print(f"L3 Module smoke: {PASS}/{PASS+FAIL} passed, {FAIL} failed")
print("=" * 60)

# Cleanup
import shutil
shutil.rmtree(tmp_logs, ignore_errors=True)
shutil.rmtree(tmp_db.parent, ignore_errors=True)

sys.exit(0 if FAIL == 0 else 1)
