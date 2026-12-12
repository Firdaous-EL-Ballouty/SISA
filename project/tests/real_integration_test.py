#!/usr/bin/env python3
"""
COMPREHENSIVE REAL-CODE TEST — Phase 1 + Phase 2 v2
════════════════════════════════════════════════════
Tests the ACTUAL project code with mocked camera/ML only.
"""

import sys, os, types, time, json, traceback, statistics
import numpy as np
from pathlib import Path
from datetime import datetime, timedelta
from collections import defaultdict

# Force UTF-8 stdio so emoji/unicode prints don't crash on Windows cp1252 consoles/pipes
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except (AttributeError, Exception):
    pass

# ── Setup project path ──
PROJECT = Path(__file__).parent.parent
sys.path.insert(0, str(PROJECT))

# ══════════════════════════════════════
# MOCK EXTERNAL LIBRARIES ONLY
# ══════════════════════════════════════

# Mock face_recognition (C++ binary)
fr_mock = types.ModuleType('face_recognition')
fr_mock.face_locations = lambda img, **k: [(100,300,300,100)]
fr_mock.face_encodings = lambda img, *a, **k: [np.random.randn(128)]
fr_mock.face_distance = lambda known, face: np.array([0.35]*len(known))
fr_mock.compare_faces = lambda known, face, **k: [True]*len(known)
fr_mock.load_image_file = lambda p: np.zeros((200,200,3), dtype=np.uint8)
sys.modules['face_recognition'] = fr_mock

# Mock mediapipe
mp = types.ModuleType('mediapipe')
mp_sol = types.ModuleType('mediapipe.solutions')
mp_fm = types.ModuleType('mediapipe.solutions.face_mesh')
class MockLandmark:
    def __init__(self, x, y):
        self.x, self.y, self.z, self.visibility = x, y, 0.0, 0.95
class MockFaceLM:
    def __init__(self, cx=0.5, cy=0.4, eye_open=True):
        self.landmark = []
        for i in range(478):
            ox = ((i*7)%100-50)/2000
            oy = ((i*13)%100-50)/2000
            self.landmark.append(MockLandmark(cx+ox, cy+oy))
        self.landmark[1] = MockLandmark(cx, cy)  # nose
        self.landmark[152] = MockLandmark(cx, cy+0.12)  # chin
        self.landmark[33] = MockLandmark(cx-0.04, cy-0.02)  # L eye
        self.landmark[263] = MockLandmark(cx+0.04, cy-0.02)  # R eye
        self.landmark[61] = MockLandmark(cx-0.025, cy+0.04)  # L mouth
        self.landmark[291] = MockLandmark(cx+0.025, cy+0.04)  # R mouth
        # EAR landmarks
        off = 0.005 if eye_open else 0.0
        for idx in [160,158]: self.landmark[idx] = MockLandmark(cx-0.035, cy-0.025-off)
        self.landmark[133] = MockLandmark(cx-0.025, cy-0.02)
        for idx in [153,144]: self.landmark[idx] = MockLandmark(cx-0.035, cy-0.015+off)
        for idx in [387,385]: self.landmark[idx] = MockLandmark(cx+0.035, cy-0.025-off)
        self.landmark[362] = MockLandmark(cx+0.025, cy-0.02)
        for idx in [380,373]: self.landmark[idx] = MockLandmark(cx+0.035, cy-0.015+off)
        self.landmark[468] = MockLandmark(cx+0.032, cy-0.02)
        self.landmark[473] = MockLandmark(cx-0.032, cy-0.02)
        for idx in [469,470,471,472,474,475,476,477]:
            self.landmark[idx] = MockLandmark(cx+(0.002 if idx<473 else -0.002), cy-0.02)

_mock_faces = []
class MockFaceMesh:
    def __init__(self, **k): pass
    def process(self, frame):
        return type('R', (), {'multi_face_landmarks': _mock_faces if _mock_faces else None})()
    def close(self): pass
mp_fm.FaceMesh = MockFaceMesh
mp_sol.face_mesh = mp_fm
mp.solutions = mp_sol
sys.modules['mediapipe'] = mp
sys.modules['mediapipe.solutions'] = mp_sol
sys.modules['mediapipe.solutions.face_mesh'] = mp_fm

# Mock cv2
cv2 = types.ModuleType('cv2')
for a in ['FONT_HERSHEY_SIMPLEX','LINE_AA','WINDOW_NORMAL','CAP_PROP_BUFFERSIZE',
          'CAP_PROP_FRAME_WIDTH','CAP_PROP_FRAME_HEIGHT','CAP_PROP_FPS',
          'SOLVEPNP_ITERATIVE','COLOR_BGR2RGB']:
    setattr(cv2, a, 0)
cv2.cvtColor = lambda f,c: f
for fn in ['rectangle','putText','circle','line','arrowedLine','imshow',
           'namedWindow','destroyWindow','destroyAllWindows']:
    setattr(cv2, fn, lambda *a,**k: None)
cv2.waitKey = lambda *a: 0
cv2.resize = lambda f,sz,**k: np.zeros((360,640,3), dtype=np.uint8)
cv2.flip = lambda f,d: f
cv2.addWeighted = lambda *a,**k: None
cv2.getTextSize = lambda text, font, scale, thick: ((len(text)*8, 16), 4)
cv2.solvePnP = lambda *a,**k: (True, np.array([[0.1],[0.2],[0.05]]), np.array([[0],[0],[500.0]]))
cv2.Rodrigues = lambda v: (np.eye(3), None)
class FakeVC:
    def __init__(s,*a): s._o=True
    def isOpened(s): return s._o
    def set(s,*a): pass
    def read(s): return True, np.zeros((720,1280,3),dtype=np.uint8)
    def release(s): s._o=False
cv2.VideoCapture = FakeVC
sys.modules['cv2'] = cv2

# Mock pandas (used by export.py via pd.ExcelWriter)
try:
    import pandas as _real_pd
    # Use real pandas but mock ExcelWriter to not need openpyxl
    class MockExcelWriter:
        def __init__(self, *a, **k): pass
        def __enter__(self): return self
        def __exit__(self, *a): pass
        def close(self): pass
    _real_pd.ExcelWriter = MockExcelWriter
    # Also patch DataFrame.to_excel to be a no-op
    _real_pd.DataFrame.to_excel = lambda self, *a, **k: None
except ImportError:
    pass

# Mock openpyxl (for any direct imports)
openpyxl = types.ModuleType('openpyxl')
class FakeWB:
    def __init__(s): s.active=type('S',(),{'title':'Sheet','append':lambda s,r:None,'column_dimensions':{}})()
    def create_sheet(s,*a,**k): return s.active
    def save(s,*a): pass
openpyxl.Workbook = FakeWB
# Add openpyxl.workbook as a proper submodule attribute
openpyxl_wb = types.ModuleType('openpyxl.workbook')
openpyxl_wb.Workbook = FakeWB
openpyxl.workbook = openpyxl_wb
sys.modules['openpyxl'] = openpyxl
sys.modules['openpyxl.workbook'] = openpyxl_wb
sty = types.ModuleType('openpyxl.styles')
for c in ['Font','PatternFill','Alignment','Border','Side']:
    setattr(sty, c, lambda **k: None)
sys.modules['openpyxl.styles'] = sty
ut = types.ModuleType('openpyxl.utils')
ut.get_column_letter = lambda x: chr(64+x)
sys.modules['openpyxl.utils'] = ut
dotenv = types.ModuleType('dotenv')
dotenv.load_dotenv = lambda: None
sys.modules['dotenv'] = dotenv

# ══════════════════════════════════════
# TEST FRAMEWORK
# ══════════════════════════════════════
PASS = 0; FAIL = 0; ERRORS = []; TIMINGS = {}

def ok(c, m):
    global PASS, FAIL
    if c: PASS += 1
    else: FAIL += 1; ERRORS.append(m); print(f"  ❌ {m}")
    return c

def timed(n):
    class T:
        def __enter__(s): s.t=time.perf_counter(); return s
        def __exit__(s,*a): TIMINGS[n]=(time.perf_counter()-s.t)*1000
    return T()

def section(n):
    print(f"\n{'─'*60}\n  {n}\n{'─'*60}")

# Use a FRESH db for testing
TEST_DB = PROJECT / "data" / "test_integration.db"
if TEST_DB.exists():
    TEST_DB.unlink()

print("\n" + "="*70)
print("  COMPREHENSIVE REAL-CODE TEST")
print("  Phase 1 + Phase 2 v2 — All Modules")
print("="*70)

# ══════════════════════════════════════
# TEST 1: PHASE 1 — Config & Models
# ══════════════════════════════════════
section("1. PHASE 1 — Config & Models")

with timed("p1_config"):
    from config.settings import (
        DATABASE_FILE, LOGS_DIR, KNOWN_FACES_DIR,
        FACE_SCALE, PROCESS_EVERY_N_FRAMES,
        RECOGNITION_TOLERANCE_STRICT, RECOGNITION_TOLERANCE_NORMAL,
        COOLDOWN_SECONDS, PROJECT_ROOT
    )
ok(FACE_SCALE > 0 and FACE_SCALE <= 1.0, f"FACE_SCALE valid: {FACE_SCALE}")
ok(COOLDOWN_SECONDS > 0, f"COOLDOWN_SECONDS valid: {COOLDOWN_SECONDS}")

from data.models import (
    EventType, AttendanceStatus, ConfidenceLevel,
    FaceResult, AttendanceEvent, AttendanceRecord, Session, Module, Anomaly
)
ok(EventType.ENTRY.value == "ENTRY", "EventType.ENTRY")
ok(AttendanceStatus.PRESENT.value == "Présent", f"Status.PRESENT = {AttendanceStatus.PRESENT.value}")
ok(AttendanceStatus.ABSENT.value == "Absent", f"Status.ABSENT = {AttendanceStatus.ABSENT.value}")

from security.validators import sanitize_student_name, ValidationError, validate_session_choice
ok(sanitize_student_name("Ahmed_Test") == "Ahmed_Test", "Sanitize valid name")
try:
    sanitize_student_name("../../etc/passwd")
    ok(False, "Should block path traversal")
except (ValidationError, ValueError):
    ok(True, "Path traversal blocked")

try:
    validate_session_choice("1")
    ok(True, "Session choice '1' → Cours")
except:
    ok(False, "Session choice validation failed")

# ══════════════════════════════════════
# TEST 2: PHASE 1 — Database
# ══════════════════════════════════════
section("2. PHASE 1 — Database (real code)")

with timed("p1_db_init"):
    from data.database import Database
    # Temporarily override DATABASE_FILE for testing
    db = Database(TEST_DB)
ok(TEST_DB.exists(), "Test DB created")

# Count Phase 1 tables
import sqlite3
conn = sqlite3.connect(str(TEST_DB))
tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
ok(len(tables) >= 9, f"Phase 1 tables: {len(tables)}")
for t in ['students','sessions','events','attendance','anomalies','unknown_faces','performance_metrics','modules']:
    ok(t in tables, f"  Table '{t}' exists")

# Add students
students = ["Ahmed_K", "Sara_M", "Youssef_B", "Karim_L", "Fatima_Z", "Amina_R"]
for s in students:
    db.add_student(s)
all_students = db.get_all_students()
ok(len(all_students) == 6, f"Students added: {len(all_students)}")

# Add module
db.add_module("TEST_MOD", "Test Module", "Dr. Test", 5, "S1-2026")
modules = db.get_all_modules()
ok(len(modules) >= 1, f"Module added: {len(modules)}")

conn.close()

# ══════════════════════════════════════
# TEST 3: PHASE 1 — Core Components
# ══════════════════════════════════════
section("3. PHASE 1 — Core Components (real code)")

with timed("p1_logger"):
    from core.secure_logger import SecureLogger
    logger = SecureLogger(LOGS_DIR)
    logger.log_info("TEST", "Integration test started")
ok(True, "SecureLogger works")

with timed("p1_recognizer"):
    from core.face_recognition import FaceRecognizer
    recognizer = FaceRecognizer()
    p1_students = recognizer.get_student_list()
# Note: with mock, may return 0 students (no real images)
print(f"  FaceRecognizer loaded: {len(p1_students)} students from known_faces/")

with timed("p1_tracker"):
    from core.event_tracker import MovementTracker
    tracker_entry = MovementTracker("ENTRY")
    tracker_exit = MovementTracker("EXIT")
ok(tracker_entry.camera_type == "ENTRY", "Entry tracker init")
ok(tracker_exit.camera_type == "EXIT", "Exit tracker init")

# Test event tracking
now = datetime.now()
ev1 = tracker_entry.update("Ahmed_K", 200, 0.85, now)
ok(ev1 is None, "First detection: no event yet (need 2 stable)")
ev2 = tracker_entry.update("Ahmed_K", 202, 0.87, now + timedelta(seconds=0.1))
ok(ev2 == EventType.ENTRY, f"Second stable detection: {ev2}")

# Test cooldown
ev3 = tracker_entry.update("Ahmed_K", 203, 0.86, now + timedelta(seconds=1))
ok(ev3 is None, f"Within cooldown: {ev3}")

with timed("p1_session_mgr"):
    from core.session_manager import SessionManager
    session_mgr = SessionManager(db)
    session_id = session_mgr.start_session("Cours", "TEST_MOD", 1)
ok(session_id is not None, f"Session created: {session_id}")

# Record events
for name in students[:5]:
    session_mgr.record_event(name, EventType.ENTRY, 0.85, ConfidenceLevel.HIGH,
                            tracker_entry, tracker_exit)
print(f"  Recorded 5 ENTRY events")

# ══════════════════════════════════════
# TEST 4: PHASE 1 — Finalization
# ══════════════════════════════════════
section("4. PHASE 1 — Session Finalization")

with timed("p1_finalize"):
    session_mgr.finalize(students)
ok(True, "Session finalized without crash")

attendance = db.get_session_attendance(session_id)
ok(len(attendance) > 0, f"Attendance records: {len(attendance)}")

# Check statuses
status_map = {r.student_name: r.final_status.value for r in attendance}
for name in students[:5]:
    if name in status_map:
        print(f"  {name}: {status_map[name]}")

# Check anomalies
anomalies = db.get_anomalies(session_id)
print(f"  Phase 1 anomalies: {len(anomalies)}")

# ══════════════════════════════════════
# TEST 5: PHASE 1 — Export
# ══════════════════════════════════════
section("5. PHASE 1 — Export Manager")

with timed("p1_export"):
    from data.export import ExportManager
    exporter = ExportManager(db)
    try:
        exporter.export_to_excel(session_id, PROJECT / "data" / "test_report.xlsx")
        ok(True, "Excel export completed")
    except Exception as e:
        ok(False, f"Excel export failed: {e}")

# ══════════════════════════════════════
# TEST 6: PHASE 1 — Validation UI (no-crash)
# ══════════════════════════════════════
section("6. PHASE 1 — Validation & Unknown Face UI")

with timed("p1_validation_ui"):
    from ui.validation_ui import ValidationUI
    val_ui = ValidationUI(db)
ok(True, "ValidationUI initialized")

with timed("p1_unknown_mgr"):
    from ui.unknown_face_manager import UnknownFaceManager
    unk_mgr = UnknownFaceManager(db)
ok(True, "UnknownFaceManager initialized")

# ══════════════════════════════════════
# TEST 7: PHASE 2 — Migration
# ══════════════════════════════════════
section("7. PHASE 2 — DB Migration")

with timed("p2_migration"):
    from data.migrate_concentration import migrate
    migrate(TEST_DB)

conn = sqlite3.connect(str(TEST_DB))
tables_after = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
p2_tables = ['attention_metrics','engagement_summary','attention_events','concentration_anomalies']
for t in p2_tables:
    ok(t in tables_after, f"Phase 2 table: {t}")
ok(len(tables_after) >= 13, f"Total tables: {len(tables_after)}")

# Check WAL mode
mode = conn.execute("PRAGMA journal_mode").fetchone()[0]
ok(mode == "wal", f"WAL mode: {mode}")
conn.close()

# ══════════════════════════════════════
# TEST 8: PHASE 2 — Core Components
# ══════════════════════════════════════
section("8. PHASE 2 — Core Components (real code)")

from config.concentration_settings import (
    WEIGHT_YAW, WEIGHT_PITCH, WEIGHT_EYE, WEIGHT_GAZE,
    get_face_3d_model_points, get_camera_matrix, _PHASE1_AVAILABLE
)
ok(_PHASE1_AVAILABLE, "Phase 1 config detected by Phase 2")
ok(abs(WEIGHT_YAW+WEIGHT_PITCH+WEIGHT_EYE+WEIGHT_GAZE - 1.0) < 0.01, "Weights sum=1")

pts = get_face_3d_model_points()
ok(pts.shape == (6,3), f"3D model: {pts.shape}")
cam = get_camera_matrix(1280, 720)
ok(cam[0,0] != 1280, f"FOV focal: {cam[0,0]:.0f}")

from data.concentration_models import (
    HeadPose, EyeMetrics, EyeState, GazeTarget, EngagementLevel,
    safe_float, clamp, StudentConcentrationState
)
ok(safe_float(float('nan')) == 0.0, "NaN safety")
hp = HeadPose(yaw=200, pitch=-200, roll=float('nan'))
ok(hp.yaw == 90, f"Yaw clamped: {hp.yaw}")

from core.head_pose_estimator import HeadPoseEstimator
from core.eye_state_detector import EyeStateDetector
from core.attention_analyzer import AttentionAnalyzer
from core.concentration_tracker import ConcentrationTracker
from core.face_matcher import match_faces_to_students, _min_cost_assignment

# Score tests
a1 = AttentionAnalyzer()
s_fwd = a1.calculate_attention(HeadPose(0,0,0,0.9),
    EyeMetrics(0.28,0.27,0.275,EyeState.OPEN,gaze_target=GazeTarget.BOARD), now=datetime.now())
ok(s_fwd >= 80, f"Forward+open: {s_fwd}")

s_away = AttentionAnalyzer().calculate_attention(HeadPose(60,30,0,0.7), None)
ok(s_away < 40, f"Away (None eyes): {s_away}")

s_sleep = AttentionAnalyzer().calculate_attention(
    HeadPose(0,50,0,0.5),
    EyeMetrics(0.1,0.1,0.1,EyeState.CLOSED,consecutive_closed_frames=20,gaze_target=GazeTarget.UNKNOWN))
ok(s_sleep <= 10, f"Sleeping: {s_sleep}")

# Face matcher
cost = np.array([[10,100],[100,10]], dtype=float)
r = _min_cost_assignment(cost, 150)
ok(len(r)==2, f"Matcher 2x2: {r}")

# ══════════════════════════════════════
# TEST 9: PHASE 2 — Full Session Simulation
# ══════════════════════════════════════
section("9. PHASE 2 — 120-second Simulation")

tracker = ConcentrationTracker(session_id, actual_fps=5.0)
tracker.start_session()

import random; random.seed(42)
sim_start = datetime.now()
profiles = {
    "Ahmed_K":   ((-10,10),(-5,8),True,"Focused"),
    "Sara_M":    ((-20,20),(-5,15),True,"Partial"),
    "Youssef_B": ((-8,8),(-3,5),True,"Very focused"),
    "Karim_L":   ((-5,5),(30,45),False,"Sleeping"),
    "Fatima_Z":  ((-25,25),(0,20),True,"Distracted"),
    "Amina_R":   ((-12,12),(-5,10),True,"Good"),
}

analyzers = {n: AttentionAnalyzer() for n in students}
total_events = 0

with timed("simulation_600"):
    for tick in range(600):
        t = sim_start + timedelta(seconds=tick*0.2)
        for name in students:
            yr, pr, eo, desc = profiles[name]
            yaw = random.uniform(*yr)
            pitch = random.uniform(*pr)
            eye_open = eo
            if name=="Karim_L" and tick>100:
                pitch = random.uniform(35,50); eye_open = False
            if name=="Fatima_Z" and 200<tick<350:
                pitch = random.uniform(28,42); yaw = random.uniform(-10,10)

            pose = HeadPose(yaw, pitch, random.uniform(-5,5), 0.9)
            ear = 0.27 if eye_open else 0.12
            em = EyeMetrics(ear,ear,ear,
                EyeState.OPEN if eye_open else EyeState.CLOSED,
                consecutive_closed_frames=0 if eye_open else min(tick-100,200) if name=="Karim_L" else 0,
                gaze_target=GazeTarget.PHONE if (name=="Fatima_Z" and 200<tick<350) else GazeTarget.BOARD if eye_open else GazeTarget.UNKNOWN)
            level = EngagementLevel.HIGH if (abs(pose.yaw)<15 and pose.pitch<15 and eye_open) else EngagementLevel.LOW
            score = analyzers[name].calculate_attention(pose, em, now=t)
            events = tracker.update_student(name, score, pose, em, level, (100,200,300,50), t)
            total_events += len(events)

print(f"  3600 updates in {TIMINGS.get('simulation_600',0):.0f}ms")
print(f"  Events detected: {total_events}")

for name, st in tracker.class_state.student_states.items():
    print(f"  {name:15s} avg={st.running_average:5.1f}% drowsy={st.drowsiness_episodes} phone={st.phone_suspicions}")

ok(tracker.class_state.student_states["Karim_L"].drowsiness_episodes > 0, "Karim drowsy detected")
ok(tracker.class_state.student_states["Fatima_Z"].phone_suspicions > 0, "Fatima phone detected")
ok(tracker.class_state.student_states["Ahmed_K"].running_average > 60, f"Ahmed focused: {tracker.class_state.student_states['Ahmed_K'].running_average:.1f}")

# FIX #4: UI events survive flush
ui_before = len(tracker.get_recent_events(100))
db_events = tracker.flush_pending_events()
ui_after = len(tracker.get_recent_events(100))
ok(ui_after > 0 and ui_after == ui_before, f"FIX#4: UI survives flush: {ui_before}→{ui_after}")

# FIX #9: all_scores preserved
ok(len(tracker.class_state.student_states["Ahmed_K"].all_scores) == 600, "FIX#9: all_scores=600")

# ══════════════════════════════════════
# TEST 10: PHASE 2 — Database Operations
# ══════════════════════════════════════
section("10. PHASE 2 — DB Write/Read")

from data.concentration_db import ConcentrationDB
conc_db = ConcentrationDB(TEST_DB)

with timed("p2_save_snapshots"):
    snaps = tracker.flush_pending_snapshots()
    conc_db.save_attention_snapshots(snaps)
ok(len(snaps) > 0, f"Snapshots saved: {len(snaps)}")

with timed("p2_save_events"):
    conc_db.save_attention_events(db_events)
ok(len(db_events) > 0, f"Events saved: {len(db_events)}")

metrics = conc_db.get_attention_metrics(session_id)
ok(len(metrics) == len(snaps), f"Metrics read: {len(metrics)}")

latest = conc_db.get_latest_attention(session_id)
ok(len(latest) > 0, f"Latest per-student: {len(latest)}")

# Summaries
with timed("p2_summaries"):
    summaries = tracker.generate_summaries()
    conc_db.save_engagement_summaries(summaries)
ok(len(summaries) == 6, f"Summaries: {len(summaries)}")

for s in summaries:
    ok(s.total_measurement_time < 200, f"FIX#18: {s.student_name} time={s.total_measurement_time}s")

# ══════════════════════════════════════
# TEST 11: CROSS-PHASE — Anomalies
# ══════════════════════════════════════
section("11. CROSS-PHASE — Anomaly Detection")

attendance_map = conc_db.get_attendance_statuses(session_id)
print(f"  Phase 1 statuses: {attendance_map}")

anomalies_p2 = tracker.detect_anomalies(attendance_map)
print(f"  Phase 2 anomalies: {len(anomalies_p2)}")
for a in anomalies_p2:
    print(f"    {a.anomaly_type.value}: {a.student_name}")

conc_db.save_concentration_anomalies(anomalies_p2)

# ══════════════════════════════════════
# TEST 12: CROSS-PHASE — Attendance Override
# ══════════════════════════════════════
section("12. CROSS-PHASE — Attendance Override + Audit")

# Try override
conc_db.update_attendance_from_concentration(
    session_id, "Amina_R", "Présent",
    "Concentration data confirms presence", "TestSystem"
)

# Check audit trail
all_anomalies = conc_db.get_concentration_anomalies(session_id)
has_override = any("ATTENDANCE_OVERRIDE" in str(a.get("anomaly_type","")) for a in all_anomalies)
ok(has_override, "SEC-10: Override audit trail logged")

# ══════════════════════════════════════
# TEST 13: SECURITY
# ══════════════════════════════════════
section("13. SECURITY — NaN, Sanitization, WAL")

from core.concentration_tracker import _safe_json
j = json.loads(_safe_json({"nan": float('nan'), "inf": float('inf'), "ok": 42}))
ok(j["nan"] is None, "NaN→null")
ok(j["inf"] is None, "Inf→null")
ok(j["ok"] == 42, "Normal preserved")

# ══════════════════════════════════════
# TEST 14: DISPLAY (no-crash)
# ══════════════════════════════════════
section("14. DISPLAY — Split View Render")

from ui.concentration_display import ConcentrationDisplay
display = ConcentrationDisplay()
frame = np.zeros((720,1280,3), dtype=np.uint8)
with timed("render"):
    combined = display.render(frame, tracker.class_state, tracker.get_recent_events(6),
                             fps=15, latency_ms=30, session_id=session_id, camera_status="Connected")
# Tier 4: render() now returns just the annotated camera frame; the dashboard
# lives in HTML. Verify the camera frame round-trips with the same width.
ok(combined is not None and combined.shape[1] == 1280, f"Annotated camera: {combined.shape}")

# ══════════════════════════════════════
# TEST 15: DB INTEGRITY
# ══════════════════════════════════════
section("15. DATABASE INTEGRITY")

conn = sqlite3.connect(str(TEST_DB))
integrity = conn.execute("PRAGMA integrity_check").fetchone()[0]
ok(integrity == "ok", f"Integrity: {integrity}")

for t in ['students','sessions','events','attendance','attention_metrics',
          'engagement_summary','attention_events','concentration_anomalies']:
    c = conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
    print(f"  {t:35s} {c:6d}")
conn.close()

# ══════════════════════════════════════
# TEST 16: ANALYTICS
# ══════════════════════════════════════
section("16. ANALYTICS QUERIES")

stats = conc_db.get_session_concentration_stats(session_id)
ok(stats.get('total_students',0) > 0, f"Stats: {stats.get('total_students')} students")
print(f"  Class avg: {stats.get('class_avg_attention',0):.1f}%")
print(f"  Phone: {stats.get('phone_count',0)}")

conc_db.close()

# Cleanup
TEST_DB.unlink(missing_ok=True)

# ══════════════════════════════════════
# PERFORMANCE
# ══════════════════════════════════════
section("PERFORMANCE")
for n, ms in sorted(TIMINGS.items(), key=lambda x: -x[1]):
    bar = "█"*max(1, int(ms/10))
    print(f"  {n:30s} {ms:8.1f}ms  {bar}")

sim_ms = TIMINGS.get("simulation_600", 1)
print(f"\n  Throughput: {3600/(sim_ms/1000):.0f} student-updates/sec")
print(f"  At 6 students: {3600/(sim_ms/1000)/6:.0f} FPS equivalent")

# ══════════════════════════════════════
# FINAL
# ══════════════════════════════════════
total = PASS + FAIL
print(f"\n{'='*70}")
print(f"  RESULTS: {PASS}/{total} passed, {FAIL} failed")
if FAIL == 0:
    print("  ✅ ALL TESTS PASSED — Phase 1 + Phase 2 v2 VERIFIED")
else:
    print(f"  ❌ {FAIL} FAILURES:")
    for e in ERRORS:
        print(f"    • {e}")
print(f"{'='*70}\n")
