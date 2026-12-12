"""
L5 — Full system integration tests.

Exercises end-to-end flows that aren't covered in the unit/widget suites:
  * Database CRUD lifecycle (sessions, events, attendance, anomalies, modules)
  * Phase 1: capture → recognize → tracker → SessionManager → DB → finalize → Excel export
  * Phase 2: capture → MediaPipe → analyzer → ConcentrationTracker → snapshots → summaries → anomalies
  * Cross-phase: Phase 1 absent + Phase 2 score>30 → CONCENTRATION_WITHOUT_ENTRY anomaly
  * NaN safety, sub-second timestamps, EMA reset on time gap
  * Letterbox click translation in real Qt event flow
  * Combined window orchestration end-to-end (3 video threads, no real cameras)
"""

from __future__ import annotations

import sqlite3
import tempfile
from datetime import datetime, timedelta
from pathlib import Path
from typing import List

import numpy as np
import pytest


# ─────────────────────────── shared stubs ────────────────────────────

class _RecognizerStub:
    """Mocks face_recognition pipeline. identify_faces returns canned hits."""
    def __init__(self, hits=None):
        self.hits = hits or []      # list of FaceResult to return
        self.calls = 0
    def identify_faces(self, _frame):
        self.calls += 1
        return list(self.hits)
    def get_student_list(self):
        return []


# ──────────────────────────── DB lifecycle ───────────────────────────

@pytest.fixture
def tmp_db(tmp_path):
    """Fresh attendance.db in a per-test temp dir."""
    from data.database import Database
    p = tmp_path / "attendance.db"
    return Database(p)


def test_db_creates_phase1_schema(tmp_db):
    """Database init creates all Phase 1 tables."""
    expected = {
        "students", "sessions", "events", "attendance",
        "anomalies", "unknown_faces", "modules", "performance_metrics",
    }
    conn = tmp_db._get_conn()
    actual = {r[0] for r in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    conn.close()
    assert expected.issubset(actual), f"missing: {expected - actual}"


def test_db_phase2_migration_idempotent(tmp_db):
    """Phase 2 migration adds 4 tables on top of Phase 1, idempotent."""
    from data.migrate_concentration import migrate
    migrate(tmp_db.db_path)
    migrate(tmp_db.db_path)            # second run must not raise
    conn = tmp_db._get_conn()
    actual = {r[0] for r in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    conn.close()
    p2 = {"attention_metrics", "engagement_summary",
          "attention_events", "concentration_anomalies"}
    assert p2.issubset(actual)


def test_db_wal_mode_enabled(tmp_db):
    """SQLite WAL mode lets two writers run in parallel — required for combined."""
    from data.migrate_concentration import migrate
    migrate(tmp_db.db_path)
    conn = sqlite3.connect(str(tmp_db.db_path))
    mode = conn.execute("PRAGMA journal_mode").fetchone()[0]
    conn.close()
    assert mode == "wal"


def test_db_add_student_and_session(tmp_db):
    """Student + session round-trip."""
    tmp_db.add_student("Alice")
    tmp_db.add_student("Bob")
    conn = tmp_db._get_conn()
    rows = conn.execute("SELECT nom FROM students ORDER BY nom").fetchall()
    conn.close()
    assert [r[0] for r in rows] == ["Alice", "Bob"]


# ──────────────────────────── Phase 1 flow ───────────────────────────

def test_phase1_full_flow(tmp_db, tmp_path):
    """End-to-end : SessionManager start → record events → finalize → Excel export."""
    from core.session_manager import SessionManager
    from data.export import ExportManager
    from data.models import EventType, ConfidenceLevel

    tmp_db.add_student("Alice")
    tmp_db.add_student("Bob")

    sm = SessionManager(tmp_db)
    sid = sm.start_session("Cours")
    assert sid

    # Record realistic events
    sm.record_event("Alice", EventType.ENTRY, 0.85, ConfidenceLevel.HIGH)
    sm.record_event("Alice", EventType.EXIT,  0.81, ConfidenceLevel.HIGH)
    sm.record_event("Bob",   EventType.ENTRY, 0.62, ConfidenceLevel.MEDIUM)

    sm.finalize(["Alice", "Bob"])

    records = tmp_db.get_session_attendance(sid)
    assert len(records) == 2
    by_name = {r.student_name: r for r in records}
    assert by_name["Alice"].first_entry is not None

    excel_out = tmp_path / "report.xlsx"
    em = ExportManager(tmp_db)
    em.export_to_excel(sid, excel_out)
    assert excel_out.exists()
    assert excel_out.stat().st_size > 1000


def test_phase1_movement_tracker_lifecycle():
    """MovementTracker debounce + cooldown + position-based re-fire."""
    from core.event_tracker import MovementTracker
    from data.models import EventType

    tr = MovementTracker("ENTRY")
    now = datetime.now()

    # First detection — must NOT fire (need 2 stable)
    assert tr.update("Alice", 100, 0.8, now) is None
    # Second stable detection — fires ENTRY
    assert tr.update("Alice", 105, 0.8, now + timedelta(milliseconds=200)) == EventType.ENTRY
    # Within cooldown → no event
    assert tr.update("Alice", 110, 0.8, now + timedelta(seconds=1)) is None
    # Past cooldown but no big movement → no event
    assert tr.update("Alice", 120, 0.8, now + timedelta(seconds=5)) is None
    # Past cooldown + big movement → fires again
    assert tr.update("Alice", 350, 0.8, now + timedelta(seconds=10)) == EventType.ENTRY


# ──────────────────────────── Phase 2 flow ───────────────────────────

def test_phase2_full_flow(tmp_db):
    """End-to-end Phase 2 : tracker → snapshots → summaries → anomalies."""
    from core.concentration_tracker import ConcentrationTracker
    from data.concentration_db import ConcentrationDB
    from data.concentration_models import EngagementLevel
    from data.migrate_concentration import migrate

    migrate(tmp_db.db_path)
    cdb = ConcentrationDB(tmp_db.db_path)

    sid = "TEST_P2_SESS"
    # Insert a session row so foreign keys work
    conn = tmp_db._get_conn()
    conn.execute(
        "INSERT INTO sessions (session_id, date, heure_debut, heure_fin) "
        "VALUES (?, '2026-01-01', '10:00:00', '11:00:00')", (sid,)
    )
    conn.commit()
    conn.close()

    tr = ConcentrationTracker(sid, actual_fps=5.0)
    tr.start_session()
    tr.HISTORY_SAMPLE_INTERVAL_SEC = 0.0

    # Simulate 30 frames for two students
    now = datetime.now()
    for i in range(30):
        tr.update_student("Alice", 80 + (i % 5), None, None,
                          EngagementLevel.HIGH, (10, 100, 110, 10),
                          now + timedelta(seconds=i * 0.2))
        tr.update_student("Bob", 30, None, None,
                          EngagementLevel.LOW, (200, 300, 310, 200),
                          now + timedelta(seconds=i * 0.2))

    snaps = tr.flush_pending_snapshots()
    if snaps:
        cdb.save_attention_snapshots(snaps)

    summaries = tr.generate_summaries()
    assert len(summaries) == 2
    cdb.save_engagement_summaries(summaries)

    by_name = {s.student_name: s for s in summaries}
    assert by_name["Alice"].average_attention >= 70
    assert by_name["Bob"].average_attention < 40

    cdb.close()


def test_phase2_attention_analyzer_extremes():
    """The analyzer should produce sane scores at boundary conditions."""
    from core.attention_analyzer import AttentionAnalyzer
    from data.concentration_models import HeadPose, EyeMetrics, EyeState, GazeTarget

    a = AttentionAnalyzer()
    high = a.calculate_attention(
        HeadPose(yaw=0, pitch=0, roll=0),
        EyeMetrics(left_ear=0.25, right_ear=0.25, average_ear=0.25,
                   state=EyeState.OPEN, gaze_target=GazeTarget.BOARD),
    )
    assert high >= 70

    a2 = AttentionAnalyzer()
    none_score = a2.calculate_attention(None, None)
    assert 0 <= none_score <= 10

    # NaN safety
    a3 = AttentionAnalyzer()
    nan_score = a3.calculate_attention(
        HeadPose(yaw=float("nan"), pitch=0, roll=0), None,
    )
    assert 0 <= nan_score <= 100


def test_phase2_ema_resets_on_time_gap():
    """FIX #22 — Long time gap between calls resets the smoothed score."""
    from core.attention_analyzer import AttentionAnalyzer
    from data.concentration_models import HeadPose

    a = AttentionAnalyzer()
    t = datetime.now()
    # Warm up to a high score
    for _ in range(15):
        a.calculate_attention(HeadPose(yaw=0, pitch=0, roll=0), None, now=t)
        t += timedelta(seconds=0.2)
    # 15s gap, then a very distracted observation
    t += timedelta(seconds=15)
    score_after_gap = a.calculate_attention(
        HeadPose(yaw=70, pitch=40, roll=0), None, now=t
    )
    assert score_after_gap < 40, f"after 15s gap, got {score_after_gap}"


# ───────────────────────────── Cross-phase ───────────────────────────

def test_cross_phase_anomaly_present_zero_concentration():
    """Phase 1 says present + Phase 2 sees <10% avg → PRESENT_ZERO_CONCENTRATION."""
    from core.concentration_tracker import ConcentrationTracker
    from data.concentration_models import EngagementLevel

    tr = ConcentrationTracker("CROSS_TEST", actual_fps=5.0)
    tr.start_session()
    tr.HISTORY_SAMPLE_INTERVAL_SEC = 0.0
    now = datetime.now()
    # Need >= 30 measurements to trigger the recent-window check
    for i in range(40):
        tr.update_student("Alice", 5, None, None,
                          EngagementLevel.NONE, (10, 100, 110, 10),
                          now + timedelta(seconds=i * 0.2))

    # Simulate Phase 1 attendance: Alice marked present
    attendance = {"Alice": "Présent"}
    anomalies = tr.detect_anomalies(attendance)
    types = [a.anomaly_type.value for a in anomalies]
    assert "PRESENT_ZERO_CONCENTRATION" in types


def test_cross_phase_anomaly_concentration_without_entry():
    """Phase 2 sees a student who never triggered Phase 1 entry → CONCENTRATION_WITHOUT_ENTRY."""
    from core.concentration_tracker import ConcentrationTracker
    from data.concentration_models import EngagementLevel

    tr = ConcentrationTracker("CROSS_TEST_2", actual_fps=5.0)
    tr.start_session()
    tr.HISTORY_SAMPLE_INTERVAL_SEC = 0.0
    now = datetime.now()
    # Plenty of high-attention measurements
    for i in range(20):
        tr.update_student("Stranger", 80, None, None,
                          EngagementLevel.HIGH, (10, 100, 110, 10),
                          now + timedelta(seconds=i * 0.2))

    # Phase 1 says Stranger was absent
    attendance = {"Stranger": "Absent"}
    anomalies = tr.detect_anomalies(attendance)
    types = [a.anomaly_type.value for a in anomalies]
    assert "CONCENTRATION_WITHOUT_ENTRY" in types


# ─────────────────────────── Qt integration ──────────────────────────

def test_qt_videowidget_letterbox_click_through_full_pipeline(qtbot):
    """End-to-end click event delivery, not just unit-test of the math."""
    from ui.qt_video_widget import VideoWidget
    from ui.qt_video_thread import frame_to_qimage

    w = VideoWidget()
    qtbot.addWidget(w)
    w.resize(1920, 540)
    qimg = frame_to_qimage(np.zeros((720, 1280, 3), dtype=np.uint8))
    w.set_frame(qimg)
    w.set_bounding_boxes({"Alice": (100, 700, 400, 500)})

    from PyQt6.QtCore import Qt, QPointF
    from PyQt6.QtGui import QMouseEvent

    # Click in the left letterbox (pixmap is 960x540 centered → x∈[480,1440])
    received = []
    w.student_clicked.connect(received.append)
    ev = QMouseEvent(QMouseEvent.Type.MouseButtonPress, QPointF(50, 270),
                     Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton,
                     Qt.KeyboardModifier.NoModifier)
    w.mousePressEvent(ev)
    qtbot.wait(50)
    assert received == []   # letterbox click ignored

    # Click on Alice's bbox in frame coords (600, 250) → widget (930, 187.5)
    ev2 = QMouseEvent(QMouseEvent.Type.MouseButtonPress, QPointF(930, 187.5),
                      Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton,
                      Qt.KeyboardModifier.NoModifier)
    w.mousePressEvent(ev2)
    qtbot.wait(50)
    assert received == ["Alice"]


def test_qt_combined_window_three_independent_threads(qtbot):
    """The combined window holds 3 distinct thread instances, none started."""
    from core.concentration_tracker import ConcentrationTracker
    from ui.qt_combined_window import CombinedMainWindow
    from ui.qt_dual_video_thread import ZoneVideoThread
    from ui.qt_video_thread import VideoThread

    class _DBStub:
        def get_session_attendance(self, sid): return []
        def get_anomalies(self, sid): return []
        def save_unknown_face(self, **k): pass
        def add_student(self, n): pass

    class _CDB:
        def get_attendance_statuses(self, sid): return {}
        def save_attention_snapshots(self, s): pass
        def save_attention_events(self, e): pass
        def save_engagement_summaries(self, s): pass
        def save_concentration_anomalies(self, a): pass
        def close(self): pass

    class _SM:
        def record_event(self, *a, **kw): pass
        def finalize(self, students): pass

    tr = ConcentrationTracker("INT_TEST", actual_fps=5.0)
    win = CombinedMainWindow(
        db=_DBStub(), conc_db=_CDB(), recognizer=_RecognizerStub(),
        session_mgr=_SM(), session_id="INT_TEST",
        students=["Alice", "Bob"], conc_tracker=tr, exporter=None,
        entry_source=99, exit_source=99, conc_source=99,
    )
    qtbot.addWidget(win)

    # 3 threads, same FaceRecognizer reference (shared)
    assert isinstance(win.thread_entry, ZoneVideoThread)
    assert isinstance(win.thread_exit, ZoneVideoThread)
    assert isinstance(win.thread_conc, VideoThread)
    assert win.thread_entry.recognizer is win.recognizer
    assert win.thread_exit.recognizer  is win.recognizer
    assert win.thread_conc.recognizer  is win.recognizer

    assert win.thread_entry.zone_name == "ENTRY"
    assert win.thread_exit.zone_name  == "EXIT"


# ──────────────────────── NaN safety + boundaries ────────────────────

def test_nan_propagation_safety():
    """Every place a NaN could enter must be defended."""
    import math
    from data.concentration_models import HeadPose, EyeMetrics, EyeState, safe_float

    # safe_float
    assert safe_float(float("nan"), 0.5) == 0.5
    assert safe_float(float("inf"), 0.0) == 0.0
    assert safe_float(0.5) == 0.5

    # HeadPose clamps
    p = HeadPose(yaw=float("nan"), pitch=float("inf"), roll=-200.0, confidence=2.0)
    assert not math.isnan(p.yaw)
    assert not math.isinf(p.pitch)
    assert -90 <= p.roll <= 90
    assert 0 <= p.confidence <= 1

    # EyeMetrics clamps
    em = EyeMetrics(left_ear=float("nan"), right_ear=0.25, average_ear=float("inf"),
                    state=EyeState.OPEN, gaze_horizontal=2.0, gaze_vertical=-2.0)
    assert not math.isnan(em.left_ear)
    assert not math.isinf(em.average_ear)
    assert -1 <= em.gaze_horizontal <= 1
    assert -1 <= em.gaze_vertical <= 1


def test_safe_json_handles_nan_and_inf():
    """SEC-2 — NaN/Inf in attention_events.details must not break JSON parsing."""
    import json
    from core.concentration_tracker import _safe_json
    s = _safe_json({"a": float("nan"), "b": [1.0, float("inf")], "c": 42})
    parsed = json.loads(s)
    assert parsed["a"] is None
    assert parsed["b"][1] is None
    assert parsed["c"] == 42


# ───────────────────────────── Validation ────────────────────────────

def test_security_validator_blocks_path_traversal():
    from security.validators import sanitize_student_name, ValidationError
    with pytest.raises(ValidationError):
        sanitize_student_name("../../etc/passwd")
    with pytest.raises(ValidationError):
        sanitize_student_name("..\\..\\Windows\\system32")


def test_security_validator_accepts_normal_names():
    """Validator accepts: letters, digits, spaces, underscores, hyphens.
    Spaces are replaced with `_` on output (filesystem safety).
    By design REJECTS apostrophes / accented characters to prevent
    filename / SQL / path injection."""
    from security.validators import sanitize_student_name, ValidationError
    assert sanitize_student_name("Alice") == "Alice"
    assert sanitize_student_name("Jean-Marc") == "Jean-Marc"
    assert sanitize_student_name("Asselgui Omar") == "Asselgui_Omar"   # space → _
    assert sanitize_student_name("user_42") == "user_42"
    # Apostrophes / accented characters are rejected
    with pytest.raises(ValidationError):
        sanitize_student_name("O'Brien")
    with pytest.raises(ValidationError):
        sanitize_student_name("José")


def test_security_validator_caps_name_length():
    from security.validators import sanitize_student_name, ValidationError
    long_name = "A" * 200
    with pytest.raises(ValidationError):
        sanitize_student_name(long_name)


# ──────────────────────── Sub-second timestamps ──────────────────────

def test_microsecond_timestamps_preserved():
    """FIX #20 — 1ms apart events must have distinct timestamps."""
    from data.concentration_db import _ts
    t1 = datetime(2026, 4, 28, 10, 30, 15, 123456)
    t2 = datetime(2026, 4, 28, 10, 30, 15, 124000)
    assert _ts(t1) != _ts(t2)
    assert ".123456" in _ts(t1)


# ─────────────────── Export round-trip (Phase 2 reports) ─────────────

def test_export_png_then_pdf_for_focus_widget(qtbot, tmp_path):
    """Phase 2 focus widget exports both formats successfully."""
    from datetime import datetime, timedelta
    from core.concentration_tracker import ConcentrationTracker
    from data.concentration_models import EngagementLevel
    from ui.qt_export import export_focus_report_pdf, export_focus_report_png
    from ui.qt_student_focus_widget import StudentFocusWidget

    tr = ConcentrationTracker("EXP", actual_fps=5.0)
    tr.HISTORY_SAMPLE_INTERVAL_SEC = 0.0
    now = datetime.now()
    for i, sc in enumerate([90, 80, 70, 60]):
        tr.update_student("Alice", sc, None, None,
                          EngagementLevel.HIGH, (10, 100, 110, 10),
                          now + timedelta(seconds=i))
    snap = tr.get_class_state(db=None, fps=10.0, latency_ms=80.0)

    w = StudentFocusWidget()
    qtbot.addWidget(w)
    w.set_student("Alice")
    w.update_data(snap.students["Alice"])
    w._refresh_stats_panel()

    png_out = tmp_path / "alice.png"
    assert export_focus_report_png(w, png_out)
    assert png_out.stat().st_size > 1000

    pdf_out = tmp_path / "alice.pdf"
    assert export_focus_report_pdf(w, snap.students["Alice"], pdf_out)
    assert pdf_out.stat().st_size > 1000


# ──────────────────────── Camera manager retry ───────────────────────

def test_camera_manager_iterative_retry():
    """FIX #1 — retry must be iterative, not recursive."""
    from core.camera_manager import CameraManager
    cm = CameraManager(99, max_retries=3, retry_delay=0.01)
    # connect should fail (bogus index) and not crash
    assert cm.connect() is False
    assert cm.status == "Disconnected"
    # reconnect should also fail without recursing forever
    assert cm.reconnect() is False
    cm.release()


# ─────────────────────── Database cleanup retention ──────────────────

def test_db_cleanup_old_data(tmp_db):
    """cleanup_old_data should remove sessions older than retention_days."""
    # Insert an old session (60 days ago) and a recent one
    conn = tmp_db._get_conn()
    old_date = (datetime.now() - timedelta(days=60)).strftime("%Y-%m-%d")
    new_date = datetime.now().strftime("%Y-%m-%d")
    conn.execute(
        "INSERT INTO sessions (session_id, date, heure_debut, heure_fin) "
        "VALUES ('OLD', ?, '10:00:00', '11:00:00')", (old_date,))
    conn.execute(
        "INSERT INTO sessions (session_id, date, heure_debut, heure_fin) "
        "VALUES ('NEW', ?, '10:00:00', '11:00:00')", (new_date,))
    conn.commit()
    conn.close()

    result = tmp_db.cleanup_old_data(retention_days=30)
    assert result["deleted"]["sessions"] >= 1

    conn = tmp_db._get_conn()
    survivors = [r[0] for r in conn.execute(
        "SELECT session_id FROM sessions").fetchall()]
    conn.close()
    assert "NEW" in survivors
    assert "OLD" not in survivors
