#!/usr/bin/env python3
"""
FULL INTEGRATION TEST — Phase 1 + Phase 2 v2
═══════════════════════════════════════════════
Simulates a complete 2-minute classroom session with 6 students.
Tests every module, every code path, profiles performance.

Run from project/ directory:
    python tests/full_integration_test.py
"""

import sys
import os
import types
import time
import math
import sqlite3
import statistics
import traceback
from pathlib import Path
from datetime import datetime, timedelta
from collections import defaultdict

# Force UTF-8 stdio so emoji/unicode prints don't crash on Windows cp1252 consoles/pipes
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except (AttributeError, Exception):
    pass

# ═══════════════════════════════════════
# SETUP: Mocks for unavailable libraries
# ═══════════════════════════════════════
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

# Mock face_recognition (C++ binary; real install may be missing or not have fixture images)
import numpy as _np_for_mock
_fr_mock = types.ModuleType('face_recognition')
_fr_mock.face_locations = lambda img, **k: [(100, 300, 300, 100)]
_fr_mock.face_encodings = lambda img, *a, **k: [_np_for_mock.random.randn(128)]
_fr_mock.face_distance = lambda known, face: _np_for_mock.array([0.35] * len(known))
_fr_mock.compare_faces = lambda known, face, **k: [True] * len(known)
_fr_mock.load_image_file = lambda p: _np_for_mock.zeros((200, 200, 3), dtype=_np_for_mock.uint8)
sys.modules['face_recognition'] = _fr_mock

# Mock mediapipe
mp_mock = types.ModuleType('mediapipe')
mp_solutions = types.ModuleType('mediapipe.solutions')
mp_face_mesh_mod = types.ModuleType('mediapipe.solutions.face_mesh')

class MockLandmark:
    def __init__(self, x, y, z=0.0, vis=0.95):
        self.x = x
        self.y = y
        self.z = z
        self.visibility = vis

class MockFaceLandmarks:
    def __init__(self, cx, cy, w=1280, h=720, yaw_shift=0.0, pitch_shift=0.0, eye_open=True):
        """Generate 478 realistic landmarks for a face centered at (cx, cy)."""
        self.landmark = []
        face_w = 0.08
        face_h = 0.12
        nx = cx / w
        ny = cy / h
        yaw_off = yaw_shift * 0.001
        pitch_off = pitch_shift * 0.001

        for i in range(478):
            if i == 1:  # Nose tip
                self.landmark.append(MockLandmark(nx + yaw_off, ny + pitch_off))
            elif i == 152:  # Chin
                self.landmark.append(MockLandmark(nx + yaw_off, ny + face_h + pitch_off))
            elif i == 33:  # Left eye outer
                self.landmark.append(MockLandmark(nx - face_w * 0.4 + yaw_off, ny - face_h * 0.15))
            elif i == 263:  # Right eye outer
                self.landmark.append(MockLandmark(nx + face_w * 0.4 + yaw_off, ny - face_h * 0.15))
            elif i == 61:  # Left mouth
                self.landmark.append(MockLandmark(nx - face_w * 0.25 + yaw_off, ny + face_h * 0.3))
            elif i == 291:  # Right mouth
                self.landmark.append(MockLandmark(nx + face_w * 0.25 + yaw_off, ny + face_h * 0.3))
            # EAR landmarks for left eye [33, 160, 158, 133, 153, 144]
            elif i == 160:
                self.landmark.append(MockLandmark(nx - face_w * 0.35, ny - face_h * 0.18 - (0.005 if eye_open else 0.0)))
            elif i == 158:
                self.landmark.append(MockLandmark(nx - face_w * 0.3, ny - face_h * 0.18 - (0.005 if eye_open else 0.0)))
            elif i == 133:
                self.landmark.append(MockLandmark(nx - face_w * 0.25, ny - face_h * 0.15))
            elif i == 153:
                self.landmark.append(MockLandmark(nx - face_w * 0.3, ny - face_h * 0.12 + (0.005 if eye_open else 0.0)))
            elif i == 144:
                self.landmark.append(MockLandmark(nx - face_w * 0.35, ny - face_h * 0.12 + (0.005 if eye_open else 0.0)))
            # EAR landmarks for right eye [263, 387, 385, 362, 380, 373]
            elif i == 387:
                self.landmark.append(MockLandmark(nx + face_w * 0.35, ny - face_h * 0.18 - (0.005 if eye_open else 0.0)))
            elif i == 385:
                self.landmark.append(MockLandmark(nx + face_w * 0.3, ny - face_h * 0.18 - (0.005 if eye_open else 0.0)))
            elif i == 362:
                self.landmark.append(MockLandmark(nx + face_w * 0.25, ny - face_h * 0.15))
            elif i == 380:
                self.landmark.append(MockLandmark(nx + face_w * 0.3, ny - face_h * 0.12 + (0.005 if eye_open else 0.0)))
            elif i == 373:
                self.landmark.append(MockLandmark(nx + face_w * 0.35, ny - face_h * 0.12 + (0.005 if eye_open else 0.0)))
            # Iris landmarks
            elif i == 468:  # Right iris center
                self.landmark.append(MockLandmark(nx + face_w * 0.32, ny - face_h * 0.15))
            elif i == 473:  # Left iris center
                self.landmark.append(MockLandmark(nx - face_w * 0.32, ny - face_h * 0.15))
            elif i in (469, 470, 471, 472, 474, 475, 476, 477):
                self.landmark.append(MockLandmark(nx + (0.002 if i < 473 else -0.002), ny - face_h * 0.15))
            else:
                # Generic landmark within face area
                offset_x = ((i * 7) % 100 - 50) / 1000.0
                offset_y = ((i * 13) % 100 - 50) / 1000.0
                self.landmark.append(MockLandmark(nx + offset_x, ny + offset_y))

class MockFaceMeshResults:
    def __init__(self, faces_data):
        if faces_data:
            self.multi_face_landmarks = [MockFaceLandmarks(**fd) for fd in faces_data]
        else:
            self.multi_face_landmarks = None

class MockFaceMesh:
    def __init__(self, **kwargs):
        self._scenarios = []
        self._call_idx = 0

    def set_scenarios(self, scenarios):
        self._scenarios = scenarios

    def process(self, frame):
        if self._call_idx < len(self._scenarios):
            data = self._scenarios[self._call_idx]
        else:
            data = self._scenarios[-1] if self._scenarios else []
        self._call_idx += 1
        return MockFaceMeshResults(data)

    def close(self):
        pass

_global_face_mesh = MockFaceMesh()

class FaceMeshFactory:
    def __init__(self, **kwargs):
        pass
    def process(self, frame):
        return _global_face_mesh.process(frame)
    def close(self):
        pass

mp_face_mesh_mod.FaceMesh = FaceMeshFactory
mp_solutions.face_mesh = mp_face_mesh_mod
mp_mock.solutions = mp_solutions
mp_mock.__version__ = "0.10.14-mock"
sys.modules['mediapipe'] = mp_mock
sys.modules['mediapipe.solutions'] = mp_solutions
sys.modules['mediapipe.solutions.face_mesh'] = mp_face_mesh_mod

# Mock cv2 display functions (numpy already available)
import numpy as np
try:
    import cv2
except ImportError:
    cv2_mock = types.ModuleType('cv2')
    cv2_mock.FONT_HERSHEY_SIMPLEX = 0
    cv2_mock.LINE_AA = 16
    cv2_mock.WINDOW_NORMAL = 0
    cv2_mock.CAP_PROP_BUFFERSIZE = 38
    cv2_mock.CAP_PROP_FRAME_WIDTH = 3
    cv2_mock.CAP_PROP_FRAME_HEIGHT = 4
    cv2_mock.CAP_PROP_FPS = 5
    cv2_mock.SOLVEPNP_ITERATIVE = 0
    cv2_mock.cvtColor = lambda f, c: f
    cv2_mock.COLOR_BGR2RGB = 4
    cv2_mock.rectangle = lambda *a, **k: None
    cv2_mock.putText = lambda *a, **k: None
    cv2_mock.circle = lambda *a, **k: None
    cv2_mock.line = lambda *a, **k: None
    cv2_mock.arrowedLine = lambda *a, **k: None
    cv2_mock.addWeighted = lambda *a, **k: None
    cv2_mock.imshow = lambda *a, **k: None
    cv2_mock.waitKey = lambda *a: 0
    cv2_mock.namedWindow = lambda *a, **k: None
    cv2_mock.destroyWindow = lambda *a: None
    cv2_mock.destroyAllWindows = lambda: None
    cv2_mock.resize = lambda f, sz, **k: np.zeros((360, 640, 3), dtype=np.uint8)
    cv2_mock.flip = lambda f, d: f
    cv2_mock.VideoCapture = lambda *a: None

    def mock_solvePnP(obj, img, cam, dist, **kwargs):
        rvec = np.array([[0.1], [0.2], [0.05]])
        tvec = np.array([[0], [0], [500.0]])
        return True, rvec, tvec
    cv2_mock.solvePnP = mock_solvePnP
    cv2_mock.Rodrigues = lambda v: (np.eye(3), None)

    sys.modules['cv2'] = cv2_mock
    import cv2

print("\n" + "=" * 70)
print("  FULL INTEGRATION TEST — Phase 1 + Phase 2 v2")
print("  Simulated 2-min session, 6 students")
print("=" * 70)

# ═══════════════════════════════════════
# COUNTERS
# ═══════════════════════════════════════
PASS = 0
FAIL = 0
ERRORS = []
TIMINGS = {}

def ok(cond, msg):
    global PASS, FAIL
    if cond:
        PASS += 1
        return True
    FAIL += 1
    ERRORS.append(msg)
    print(f"  ❌ {msg}")
    return False

def timed(name):
    class Timer:
        def __enter__(self):
            self.t = time.perf_counter()
            return self
        def __exit__(self, *a):
            TIMINGS[name] = (time.perf_counter() - self.t) * 1000
    return Timer()

def section(name):
    print(f"\n{'─' * 50}")
    print(f"  {name}")
    print(f"{'─' * 50}")

# ═══════════════════════════════════════
# TEST 1: Phase 1 Infrastructure
# ═══════════════════════════════════════
section("TEST 1: Phase 1 Infrastructure")

with timed("config_import"):
    from config.settings import DATABASE_FILE, LOGS_DIR, KNOWN_FACES_DIR, PROJECT_ROOT
ok(DATABASE_FILE.parent.exists(), "DATA_DIR exists")
ok(LOGS_DIR.exists(), "LOGS_DIR exists")

with timed("db_init"):
    from data.database import Database
    db = Database(DATABASE_FILE)
ok(DATABASE_FILE.exists(), "Database file created")

tc = db.table_count()
ok(tc >= 9, f"Phase 1 tables: {tc} (expected >=9)")
print(f"  ✅ Phase 1 DB: {tc} tables")

from core.face_recognition import FaceRecognizer
recognizer = FaceRecognizer()
# If the on-disk known_faces directory does not have the 6 expected students
# (CI / fresh checkout), seed the fixture roster the rest of this test relies on.
EXPECTED_ROSTER = [
    "Ahmed_Khalil", "Sara_Mansouri", "Youssef_Benali",
    "Karim_Lahlou", "Fatima_Zahra", "Amina_Radi",
]
if set(EXPECTED_ROSTER) - set(recognizer.get_student_list()):
    recognizer.known_names = list(EXPECTED_ROSTER)
    recognizer.known_encodings = [np.random.randn(128) for _ in EXPECTED_ROSTER]
students = recognizer.get_student_list()
ok(len(students) == 6, f"Students loaded: {len(students)}")
for s in students:
    db.add_student(s)

from core.secure_logger import SecureLogger
logger = SecureLogger(LOGS_DIR)
ok(True, "SecureLogger initialized")

from core.session_manager import SessionManager
session_mgr = SessionManager(db)
session_id = session_mgr.start_session("Cours")
ok(session_id is not None, f"Session created: {session_id}")

# Simulate some Phase 1 attendance
from data.models import EventType, ConfidenceLevel
for i, name in enumerate(students[:5]):  # 5 of 6 marked present
    session_mgr.record_event(name, EventType.ENTRY, 0.85, ConfidenceLevel.HIGH)
session_mgr.finalize(students)
print(f"  ✅ Phase 1 session finalized: 5 present, 1 absent ({students[5]})")

# ═══════════════════════════════════════
# TEST 2: Phase 2 DB Migration
# ═══════════════════════════════════════
section("TEST 2: Phase 2 Database Migration")

with timed("migration"):
    from data.migrate_concentration import migrate
    migrate(DATABASE_FILE)

conn = sqlite3.connect(str(DATABASE_FILE))
tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
conn.close()

p2_tables = ["attention_metrics", "engagement_summary", "attention_events", "concentration_anomalies"]
for t in p2_tables:
    ok(t in tables, f"Table {t} exists")
print(f"  ✅ Total tables after migration: {len(tables)}")

# Check WAL mode
conn = sqlite3.connect(str(DATABASE_FILE))
mode = conn.execute("PRAGMA journal_mode").fetchone()[0]
conn.close()
ok(mode == "wal", f"WAL mode active: {mode}")

# ═══════════════════════════════════════
# TEST 3: Phase 2 Core Components
# ═══════════════════════════════════════
section("TEST 3: Phase 2 Core Components")

with timed("config_p2"):
    from config.concentration_settings import (
        get_face_3d_model_points, get_camera_matrix,
        WEIGHT_YAW, WEIGHT_PITCH, WEIGHT_EYE, WEIGHT_GAZE,
        print_concentration_config, _PHASE1_AVAILABLE
    )
ok(_PHASE1_AVAILABLE, "Phase 1 config detected")
ok(abs(WEIGHT_YAW + WEIGHT_PITCH + WEIGHT_EYE + WEIGHT_GAZE - 1.0) < 0.01, "Weights sum to 1.0")

pts = get_face_3d_model_points()
ok(pts.shape == (6, 3), f"3D model points: {pts.shape}")

cam = get_camera_matrix(1280, 720)
ok(cam[0, 0] != 1280, f"Focal length FOV-based: {cam[0, 0]:.0f} (not 1280)")

with timed("models_p2"):
    from data.concentration_models import (
        HeadPose, EyeMetrics, EyeState, GazeTarget,
        EngagementLevel, AttentionEventType, StudentConcentrationState,
        safe_float, clamp
    )
ok(safe_float(float('nan')) == 0.0, "NaN → 0.0")
ok(safe_float(float('inf')) == 0.0, "Inf → 0.0")
ok(clamp(float('nan'), -90, 90) == 0.0, "clamp NaN")
hp = HeadPose(yaw=200, pitch=-200, roll=float('nan'))
ok(hp.yaw == 90, f"HeadPose yaw clamped: {hp.yaw}")
ok(hp.pitch == -90, f"HeadPose pitch clamped: {hp.pitch}")
ok(not math.isnan(hp.roll), f"HeadPose roll NaN safe: {hp.roll}")

with timed("head_pose_init"):
    from core.head_pose_estimator import HeadPoseEstimator
    pose_est = HeadPoseEstimator()
ok(True, "HeadPoseEstimator initialized")

with timed("eye_det_init"):
    from core.eye_state_detector import EyeStateDetector
    eye_det = EyeStateDetector(student_name="Test")
ok(eye_det.student_name == "Test", "EyeStateDetector per-student")

with timed("analyzer_init"):
    from core.attention_analyzer import AttentionAnalyzer
    analyzer = AttentionAnalyzer()

# Score tests
score_fwd = analyzer.calculate_attention(HeadPose(0, 0, 0, 0.9), EyeMetrics(
    0.28, 0.27, 0.275, EyeState.OPEN, gaze_target=GazeTarget.BOARD), now=datetime.now())
ok(score_fwd >= 80, f"Forward+open score: {score_fwd}")

score_away = AttentionAnalyzer().calculate_attention(HeadPose(60, 30, 0, 0.7), None)
ok(score_away < 40, f"Away score: {score_away}")

score_sleep = AttentionAnalyzer().calculate_attention(
    HeadPose(0, 50, 0, 0.5),
    EyeMetrics(0.1, 0.1, 0.1, EyeState.CLOSED, consecutive_closed_frames=20, gaze_target=GazeTarget.UNKNOWN))
ok(score_sleep <= 10, f"Sleeping score: {score_sleep}")

# ═══════════════════════════════════════
# TEST 4: Concentration Tracker Full Simulation
# ═══════════════════════════════════════
section("TEST 4: Full Session Simulation (120 seconds)")

from core.concentration_tracker import ConcentrationTracker
tracker = ConcentrationTracker(session_id, actual_fps=5.0)
tracker.start_session()

# Simulate 120 seconds at ~5 updates/second = 600 updates
sim_start = datetime.now()
total_events = 0
per_student_updates = defaultdict(int)

# Student behavior profiles for simulation
profiles = {
    "Ahmed_Khalil":    {"yaw_range": (-10, 10), "pitch_range": (-5, 8), "eye_open": True, "desc": "Focused"},
    "Sara_Mansouri":   {"yaw_range": (-20, 20), "pitch_range": (-5, 15), "eye_open": True, "desc": "Partial"},
    "Youssef_Benali":  {"yaw_range": (-8, 8), "pitch_range": (-3, 5), "eye_open": True, "desc": "Very focused"},
    "Karim_Lahlou":    {"yaw_range": (-5, 5), "pitch_range": (30, 45), "eye_open": False, "desc": "Sleeping"},
    "Fatima_Zahra":    {"yaw_range": (-25, 25), "pitch_range": (0, 20), "eye_open": True, "desc": "Distracted"},
    "Amina_Radi":      {"yaw_range": (-12, 12), "pitch_range": (-5, 10), "eye_open": True, "desc": "Good"},
}

import random
random.seed(42)

with timed("simulation_600_updates"):
    for tick in range(600):
        now = sim_start + timedelta(seconds=tick * 0.2)

        for name in students:
            prof = profiles.get(name, profiles["Amina_Radi"])
            yaw = random.uniform(*prof["yaw_range"])
            pitch = random.uniform(*prof["pitch_range"])

            # Karim falls asleep around tick 100
            if name == "Karim_Lahlou" and tick > 100:
                pitch = random.uniform(35, 50)
                eye_open = False
            else:
                eye_open = prof["eye_open"]

            # Fatima looks at phone around tick 200-350
            if name == "Fatima_Zahra" and 200 < tick < 350:
                pitch = random.uniform(28, 42)
                yaw = random.uniform(-10, 10)

            pose = HeadPose(yaw=yaw, pitch=pitch, roll=random.uniform(-5, 5), confidence=0.9)
            ear = 0.27 if eye_open else 0.12
            em = EyeMetrics(ear, ear, ear,
                           EyeState.OPEN if eye_open else EyeState.CLOSED,
                           consecutive_closed_frames=0 if eye_open else min(tick - 100, 200) if name == "Karim_Lahlou" else 0,
                           gaze_target=GazeTarget.PHONE if (name == "Fatima_Zahra" and 200 < tick < 350) else GazeTarget.BOARD if eye_open else GazeTarget.UNKNOWN)

            level = EngagementLevel.HIGH if pose.pitch < 15 and abs(pose.yaw) < 15 and eye_open else EngagementLevel.LOW

            events = tracker.update_student(
                name, analyzer.calculate_attention(pose, em, now=now),
                pose, em, level, (100, 200, 300, 50), now
            )
            total_events += len(events)
            per_student_updates[name] += 1

print(f"  Simulated 600 updates × 6 students = {sum(per_student_updates.values())} total updates")
print(f"  Total events detected: {total_events}")

# ═══════════════════════════════════════
# TEST 5: Event Detection Verification
# ═══════════════════════════════════════
section("TEST 5: Event Detection Results")

for name, state in tracker.class_state.student_states.items():
    prof = profiles.get(name, {})
    avg = state.running_average
    print(f"  {name:20s} avg={avg:5.1f}% measurements={state.total_measurements} "
          f"drowsy={state.drowsiness_episodes} distract={state.distraction_episodes} "
          f"phone={state.phone_suspicions} blinks={state.blink_count}")

# Verify expected behaviors
karim = tracker.class_state.student_states["Karim_Lahlou"]
ok(karim.drowsiness_episodes > 0, f"Karim drowsy detected: {karim.drowsiness_episodes} episodes")

fatima = tracker.class_state.student_states["Fatima_Zahra"]
ok(fatima.phone_suspicions > 0 or fatima.distraction_episodes > 0,
   f"Fatima phone/distraction: phone={fatima.phone_suspicions} distract={fatima.distraction_episodes}")

ahmed = tracker.class_state.student_states["Ahmed_Khalil"]
ok(ahmed.running_average > 60, f"Ahmed focused avg: {ahmed.running_average:.1f}")

youssef = tracker.class_state.student_states["Youssef_Benali"]
ok(youssef.running_average > 70, f"Youssef very focused: {youssef.running_average:.1f}")

# UI events survive flush
ui_events_before = len(tracker.get_recent_events(100))
ok(ui_events_before > 0, f"UI events exist before flush: {ui_events_before}")

# all_scores not truncated
ok(len(ahmed.all_scores) == 600, f"FIX #9: all_scores full: {len(ahmed.all_scores)}")
ok(len(ahmed.scores_history) <= 30, f"scores_history capped: {len(ahmed.scores_history)}")

# ═══════════════════════════════════════
# TEST 6: Database Operations
# ═══════════════════════════════════════
section("TEST 6: Database Write/Read")

from data.concentration_db import ConcentrationDB
conc_db = ConcentrationDB(DATABASE_FILE)

# Save snapshots
with timed("flush_snapshots"):
    snapshots = tracker.flush_pending_snapshots()
    conc_db.save_attention_snapshots(snapshots)
ok(len(snapshots) > 0, f"Snapshots saved: {len(snapshots)}")

# Save events (flush DB queue)
with timed("flush_events"):
    events_to_save = tracker.flush_pending_events()
    conc_db.save_attention_events(events_to_save)
ok(len(events_to_save) > 0, f"Events saved to DB: {len(events_to_save)}")

# FIX #4: Verify UI events survive the DB flush
ui_events_after = len(tracker.get_recent_events(100))
ok(ui_events_after > 0, f"FIX #4: UI events survive DB flush: {ui_events_before} → {ui_events_after}")

# Read back
with timed("read_metrics"):
    metrics = conc_db.get_attention_metrics(session_id)
ok(len(metrics) == len(snapshots), f"Metrics read back: {len(metrics)}")

with timed("read_latest"):
    latest = conc_db.get_latest_attention(session_id)
ok(len(latest) > 0, f"Latest per-student: {len(latest)} students")

# ═══════════════════════════════════════
# TEST 7: Engagement Summaries
# ═══════════════════════════════════════
section("TEST 7: Engagement Summaries")

with timed("gen_summaries"):
    summaries = tracker.generate_summaries()
ok(len(summaries) == 6, f"Summaries: {len(summaries)}")

with timed("save_summaries"):
    conc_db.save_engagement_summaries(summaries)

for s in summaries:
    ok(s.total_measurement_time < 200, f"FIX #18: {s.student_name} time={s.total_measurement_time}s (should be ~120)")
    ok(s.min_attention == min(s.student_name and tracker.class_state.student_states[s.student_name].all_scores),
       f"FIX #9: {s.student_name} min from all_scores")
    ok(s.median_attention >= 0, f"{s.student_name} median={s.median_attention}")

# Read back
with timed("read_summaries"):
    db_summaries = conc_db.get_engagement_summaries(session_id)
ok(len(db_summaries) == 6, f"Summaries read back: {len(db_summaries)}")

# ═══════════════════════════════════════
# TEST 8: Cross-Phase Anomaly Detection
# ═══════════════════════════════════════
section("TEST 8: Cross-Phase Anomalies")

attendance_statuses = conc_db.get_attendance_statuses(session_id)
print(f"  Phase 1 attendance: {attendance_statuses}")

# Amina_Radi was marked Absent (6th student, not given ENTRY event)
# But she has concentration data → should trigger CONCENTRATION_WITHOUT_ENTRY
with timed("detect_anomalies"):
    anomalies = tracker.detect_anomalies(attendance_statuses)

print(f"  Anomalies detected: {len(anomalies)}")
for a in anomalies:
    print(f"    {a.anomaly_type.value}: {a.student_name}")

conc_db.save_concentration_anomalies(anomalies)

# Verify specific anomalies
anomaly_types = {a.anomaly_type.value for a in anomalies}
amina_status = attendance_statuses.get("Amina_Radi", "Absent")
if amina_status == "Absent":
    ok("CONCENTRATION_WITHOUT_ENTRY" in anomaly_types,
       "Amina: CONCENTRATION_WITHOUT_ENTRY detected")

# Karim is Present but sleeping → should trigger PRESENT_ZERO_CONCENTRATION
karim_status = attendance_statuses.get("Karim_Lahlou", "")
karim_avg = tracker.class_state.student_states["Karim_Lahlou"].running_average
print(f"  Karim status={karim_status}, avg={karim_avg:.1f}%")
if karim_avg < 10 and "Présent" in karim_status:
    ok("PRESENT_ZERO_CONCENTRATION" in anomaly_types,
       "Karim: PRESENT_ZERO_CONCENTRATION detected")

# ═══════════════════════════════════════
# TEST 9: Attendance Override with Audit Trail
# ═══════════════════════════════════════
section("TEST 9: Cross-Phase Attendance Update")

with timed("attendance_override"):
    conc_db.update_attendance_from_concentration(
        session_id, "Amina_Radi", "Présent",
        "Concentration data confirms presence", "Phase2_System"
    )

# Verify the override was logged
anomalies_after = conc_db.get_concentration_anomalies(session_id)
override_logged = any(
    "ATTENDANCE_OVERRIDE" in str(a.get("anomaly_type", ""))
    for a in anomalies_after
)
ok(override_logged, "SEC-10: Attendance override has audit trail")

# ═══════════════════════════════════════
# TEST 10: Face Matcher
# ═══════════════════════════════════════
section("TEST 10: Face Matcher")

from core.face_matcher import match_faces_to_students, _min_cost_assignment

# Cost matrix tests
cost = np.array([[10, 100], [100, 10]], dtype=float)
result = _min_cost_assignment(cost, 150)
ok(len(result) == 2, f"2x2 optimal: {len(result)} assignments")

cost_conflict = np.array([[5, 100], [10, 100]], dtype=float)
result2 = _min_cost_assignment(cost_conflict, 150)
ok(len(set(r for r, _ in result2)) == 2, f"No row duplicates: {result2}")

cost_far = np.array([[200]], dtype=float)
result3 = _min_cost_assignment(cost_far, 150)
ok(len(result3) == 0, "Rejects too-far matches")

# ═══════════════════════════════════════
# TEST 11: Security Checks
# ═══════════════════════════════════════
section("TEST 11: Security")

from core.concentration_tracker import _safe_json
import json

j = _safe_json({"a": float('nan'), "b": [1, float('inf')], "c": 42})
parsed = json.loads(j)
ok(parsed["a"] is None, f"SEC-2: NaN→null: {parsed['a']}")
ok(parsed["b"][1] is None, f"SEC-2: Inf→null: {parsed['b'][1]}")
ok(parsed["c"] == 42, "Normal values preserved")

from security.validators import sanitize_student_name, ValidationError
ok(sanitize_student_name("Valid_Name") == "Valid_Name", "Valid name OK")
try:
    sanitize_student_name("../../etc/passwd")
    ok(False, "Path traversal should be blocked")
except (ValidationError, ValueError):
    ok(True, "SEC-1: Path traversal blocked")

# ═══════════════════════════════════════
# TEST 12: Display Module (no-crash test)
# ═══════════════════════════════════════
section("TEST 12: Display Module")

try:
    from ui.concentration_display import ConcentrationDisplay
    display = ConcentrationDisplay()
    frame = np.zeros((720, 1280, 3), dtype=np.uint8)
    with timed("render_frame"):
        combined = display.render(
            frame, tracker.class_state,
            tracker.get_recent_events(6),
            fps=15.0, latency_ms=30.0,
            session_id=session_id, camera_status="Connected"
        )
    ok(combined is not None, f"Display rendered: {combined.shape}")
    # Tier 4: render() returns annotated camera (no hstack'd dashboard panel)
    ok(combined.shape[1] == 1280, f"Annotated camera width: {combined.shape[1]}")
except Exception as e:
    ok(False, f"Display error: {e}")
    traceback.print_exc()

# ═══════════════════════════════════════
# TEST 13: DB Integrity Check
# ═══════════════════════════════════════
section("TEST 13: Database Integrity")

conn = sqlite3.connect(str(DATABASE_FILE))
integrity = conn.execute("PRAGMA integrity_check").fetchone()[0]
ok(integrity == "ok", f"DB integrity: {integrity}")

# Count records
for table in ["students", "sessions", "events", "attendance",
              "attention_metrics", "engagement_summary", "attention_events",
              "concentration_anomalies"]:
    count = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
    print(f"  {table:30s}: {count:6d} records")

conn.close()

# ═══════════════════════════════════════
# TEST 14: Session Stats Query
# ═══════════════════════════════════════
section("TEST 14: Analytics Queries")

with timed("session_stats"):
    stats = conc_db.get_session_concentration_stats(session_id)
ok(stats.get("total_students", 0) == 6, f"Stats: {stats.get('total_students')} students")
ok(stats.get("total_measurements", 0) > 0, f"Stats: {stats.get('total_measurements')} measurements")
print(f"  Class avg attention: {stats.get('class_avg_attention', 0):.1f}%")
print(f"  Phone detections: {stats.get('phone_count', 0)}")

# Cleanup
conc_db.close()
pose_est.close()

# ═══════════════════════════════════════
# PERFORMANCE REPORT
# ═══════════════════════════════════════
section("PERFORMANCE REPORT")

for name, ms in sorted(TIMINGS.items(), key=lambda x: -x[1]):
    bar = "█" * max(1, int(ms / 10))
    print(f"  {name:30s} {ms:8.1f}ms  {bar}")

total_sim_time = TIMINGS.get("simulation_600_updates", 0)
if total_sim_time > 0:
    updates_per_sec = 3600 / (total_sim_time / 1000)
    print(f"\n  Throughput: {updates_per_sec:.0f} student-updates/second")
    print(f"  At 6 students: {updates_per_sec / 6:.0f} frames/second equivalent")

# ═══════════════════════════════════════
# FINAL REPORT
# ═══════════════════════════════════════
total = PASS + FAIL
print(f"\n{'=' * 70}")
print(f"  FINAL RESULTS: {PASS}/{total} passed, {FAIL} failed")
if FAIL == 0:
    print(f"  ✅ ALL TESTS PASSED")
else:
    print(f"  ❌ {FAIL} FAILURES:")
    for e in ERRORS:
        print(f"    • {e}")
print(f"{'=' * 70}\n")

# Write report to file
with open(project_root / "tests" / "integration_report.txt", "w") as f:
    f.write(f"Integration Test Report — {datetime.now()}\n")
    f.write(f"{'=' * 50}\n")
    f.write(f"Results: {PASS}/{total} passed, {FAIL} failed\n\n")
    f.write("Performance:\n")
    for name, ms in sorted(TIMINGS.items(), key=lambda x: -x[1]):
        f.write(f"  {name:30s} {ms:8.1f}ms\n")
    if ERRORS:
        f.write(f"\nFailures:\n")
        for e in ERRORS:
            f.write(f"  • {e}\n")
print(f"  Report saved: tests/integration_report.txt")
