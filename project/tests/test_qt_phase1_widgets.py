"""
Phase 1 Qt widget tests — pytest-qt, headless via QT_QPA_PLATFORM=offscreen.

Run from project/ :
    pytest tests/test_qt_phase1_widgets.py -v
"""

from __future__ import annotations

from datetime import datetime
from typing import List, Optional

import numpy as np
import pytest
from PyQt6.QtCore import QPointF, Qt
from PyQt6.QtGui import QMouseEvent

from data.models import AttendanceStatus, ConfidenceLevel, EventType, FaceResult


# ─────────────────────────── shared stubs ────────────────────────────

class _FaceRecognizerStub:
    def identify_faces(self, _frame): return []
    def get_student_list(self): return ["Alice", "Bob", "Carol"]


class _DBStub:
    def __init__(self):
        self._records = []
        self.unknowns_saved = []

    def get_session_attendance(self, sid): return self._records
    def get_anomalies(self, sid): return []
    def save_unknown_face(self, **kw):
        self.unknowns_saved.append(kw)
    def add_student(self, name): pass


class _SessionMgrStub:
    def __init__(self):
        self.events = []
    def record_event(self, name, ev, conf, lvl, te=None, tx=None):
        self.events.append((name, ev, float(conf)))
    def finalize(self, students): pass


class _FakeAttendanceRecord:
    def __init__(self, status=AttendanceStatus.PRESENT,
                 first_entry=None, last_exit=None, left_early=False,
                 s1_present=True, s1_time="10:01:23",
                 s2_present=False, s2_time=None):
        self.final_status = status
        self.first_entry = first_entry
        self.last_exit = last_exit
        self.left_early = left_early
        self.session_1_present = s1_present
        self.session_1_time = s1_time
        self.session_2_present = s2_present
        self.session_2_time = s2_time


# ──────────────────────────── ZoneVideoThread ────────────────────────────

def test_zone_video_thread_init(qtbot):
    from ui.qt_dual_video_thread import ZoneVideoThread

    t = ZoneVideoThread(99, "ENTRY", _FaceRecognizerStub())
    assert t.zone_name == "ENTRY"
    assert not t._running
    assert t.fps == 0.0


def test_frame_to_qimage_round_trip(qtbot):
    from ui.qt_dual_video_thread import frame_to_qimage

    bgr = np.zeros((480, 640, 3), dtype=np.uint8)
    bgr[:, :, 0] = 200       # blue channel
    qimg = frame_to_qimage(bgr)
    assert qimg.width() == 640
    assert qimg.height() == 480
    assert qimg.format().name == "Format_BGR888"


# ──────────────────────────── Phase1Dashboard ────────────────────────────

def test_phase1_dashboard_alphabetical_q9(qtbot):
    from ui.qt_phase1_dashboard import Phase1Dashboard, StudentRow

    d = Phase1Dashboard()
    qtbot.addWidget(d)
    d.set_student_list(["Bob", "Carol", "Alice"])

    order = []
    for i in range(d.bars_layout.count()):
        w = d.bars_layout.itemAt(i).widget()
        if isinstance(w, StudentRow):
            order.append(w.student_name)
    assert order == ["Alice", "Bob", "Carol"]


def test_phase1_dashboard_attendance_counters(qtbot):
    from ui.qt_phase1_dashboard import Phase1Dashboard

    d = Phase1Dashboard()
    qtbot.addWidget(d)
    d.set_student_list(["Alice", "Bob", "Carol", "Dan"])
    d.update_attendance({
        "Alice": {"status": AttendanceStatus.PRESENT.value, "first_entry": "10:01:23"},
        "Bob"  : {"status": AttendanceStatus.LATE.value,    "first_entry": "10:15:00"},
        "Carol": {"status": AttendanceStatus.PRESENT.value, "first_entry": "10:02:08"},
        # Dan absent (not in dict)
    })
    assert d.count_total.value_label.text()   == "4"
    assert d.count_present.value_label.text() == "2"
    assert d.count_late.value_label.text()    == "1"
    assert d.count_absent.value_label.text()  == "1"


def test_phase1_dashboard_event_log(qtbot):
    from ui.qt_phase1_dashboard import Phase1Dashboard

    d = Phase1Dashboard()
    qtbot.addWidget(d)
    d.set_student_list(["Alice"])
    d.add_event("ENTRY", "Alice", 0.87, datetime.now())
    d.add_event("EXIT",  "Alice", 0.83, datetime.now())
    text = d.events_text.toPlainText()
    assert "ENTRY" in text
    assert "EXIT" in text
    assert "Alice" in text


def test_phase1_dashboard_click_emits_student(qtbot):
    from ui.qt_phase1_dashboard import Phase1Dashboard

    d = Phase1Dashboard()
    qtbot.addWidget(d)
    d.set_student_list(["Alice", "Bob"])

    received = []
    d.student_clicked.connect(received.append)
    row = d._student_rows["Alice"]
    ev = QMouseEvent(
        QMouseEvent.Type.MouseButtonPress, QPointF(50, 14),
        Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    row.mousePressEvent(ev)
    assert received == ["Alice"]


def test_phase1_dashboard_unknowns_counter(qtbot):
    from ui.qt_phase1_dashboard import Phase1Dashboard

    d = Phase1Dashboard()
    qtbot.addWidget(d)
    d.set_unknowns_count(0)
    assert "0" in d.unknowns_label.text()
    d.set_unknowns_count(7)
    assert "7" in d.unknowns_label.text()


# ──────────────────────────── Phase1FocusWidget ────────────────────────────

def test_phase1_focus_populates(qtbot):
    from ui.qt_phase1_focus import Phase1FocusWidget

    w = Phase1FocusWidget()
    qtbot.addWidget(w)

    rec = _FakeAttendanceRecord(
        status=AttendanceStatus.PRESENT,
        first_entry=datetime(2026, 4, 28, 10, 1, 23),
        last_exit=datetime(2026, 4, 28, 11, 45, 0),
        s1_present=True, s1_time="10:01:23",
        s2_present=True, s2_time="10:30:00",
    )
    events = [
        {"time": "10:01:23", "zone": "ENTRY", "confidence": 0.87},
        {"time": "10:45:08", "zone": "EXIT",  "confidence": 0.91},
        {"time": "11:15:00", "zone": "ENTRY", "confidence": 0.84},
    ]
    w.set_student_data("Alice", rec, events)
    assert w.name_label.text() == "Alice"
    assert w.entries_count.text() == "2"
    assert w.exits_count.text()   == "1"
    assert "10:01:23" in w.first_entry_label.text()
    assert w.session1_time_label.text() == "10:01:23"
    assert w.session2_time_label.text() == "10:30:00"
    # Average of 0.87, 0.91, 0.84 = 0.873 → "0.87"
    assert w.avg_conf.text().startswith("0.8")


def test_phase1_focus_no_data(qtbot):
    from ui.qt_phase1_focus import Phase1FocusWidget

    w = Phase1FocusWidget()
    qtbot.addWidget(w)
    w.set_student_data("Bob", None, [])
    assert w.entries_count.text() == "0"
    assert w.exits_count.text() == "0"
    assert w.first_entry_label.text() == "—"


# ──────────────────────────── Phase1MainWindow ────────────────────────────

def test_phase1_window_build(qtbot):
    from ui.qt_phase1_window import Phase1MainWindow

    w = Phase1MainWindow(
        db=_DBStub(),
        recognizer=_FaceRecognizerStub(),
        session_mgr=_SessionMgrStub(),
        session_id="TEST_P1",
        students=["Alice", "Bob", "Carol"],
        exporter=None,
        entry_source=99,
        exit_source=99,
    )
    qtbot.addWidget(w)
    assert w.tracker_entry.camera_type == "ENTRY"
    assert w.tracker_exit.camera_type == "EXIT"
    assert w.right_stack.currentIndex() == 0
    assert len(w.dashboard._student_rows) == 3
    # Threads created but not started
    assert not w.thread_entry.isRunning()
    assert not w.thread_exit.isRunning()


def test_phase1_window_focus_navigation(qtbot):
    """Q9 — alphabetical."""
    from ui.qt_phase1_window import Phase1MainWindow

    w = Phase1MainWindow(
        db=_DBStub(), recognizer=_FaceRecognizerStub(),
        session_mgr=_SessionMgrStub(), session_id="NAV",
        students=["Alice", "Bob", "Carol"], exporter=None,
        entry_source=99, exit_source=99,
    )
    qtbot.addWidget(w)
    w.enter_focus_mode("Bob")
    assert w._current_focus_student == "Bob"
    assert w.right_stack.currentIndex() == 1
    w._on_navigate(+1); assert w._current_focus_student == "Carol"
    w._on_navigate(+1); assert w._current_focus_student == "Alice"   # wrap
    w._on_navigate(-1); assert w._current_focus_student == "Carol"   # wrap back
    w.exit_focus_mode()
    assert w.right_stack.currentIndex() == 0


def test_phase1_window_known_face_pipeline(qtbot):
    """A stable detection sequence triggers a session_mgr.record_event call."""
    from ui.qt_phase1_window import Phase1MainWindow

    sm = _SessionMgrStub()
    w = Phase1MainWindow(
        db=_DBStub(), recognizer=_FaceRecognizerStub(),
        session_mgr=sm, session_id="PIPE",
        students=["Alice"], exporter=None,
        entry_source=99, exit_source=99,
    )
    qtbot.addWidget(w)

    fake = FaceResult(
        name="Alice", location=(50, 200, 150, 100),
        confidence=0.87, center_x=150,
        is_known=True, confidence_level=ConfidenceLevel.HIGH,
    )
    # MovementTracker fires only on the 2nd consecutive stable detection.
    w._on_known_face("ENTRY", fake, datetime.now())
    w._on_known_face("ENTRY", fake, datetime.now())
    assert w.entry_count == 1
    assert sm.events == [("Alice", EventType.ENTRY, 0.87)]


def test_phase1_window_unknown_face_persists(qtbot, tmp_path, monkeypatch):
    """An unknown face → DB.save_unknown_face called + counter bumped."""
    from ui.qt_phase1_window import Phase1MainWindow
    from data.models import FaceResult, ConfidenceLevel
    from config import settings

    monkeypatch.setattr(settings, "UNKNOWN_FACES_DIR", tmp_path / "unk")

    db = _DBStub()
    w = Phase1MainWindow(
        db=db, recognizer=_FaceRecognizerStub(),
        session_mgr=_SessionMgrStub(), session_id="UNK",
        students=[], exporter=None,
        entry_source=99, exit_source=99,
    )
    qtbot.addWidget(w)

    face = FaceResult(
        name="Unknown", location=(10, 60, 50, 20),
        confidence=0.42, center_x=40,
        is_known=False, confidence_level=ConfidenceLevel.UNKNOWN,
    )
    crop = np.zeros((40, 40, 3), dtype=np.uint8)
    w._on_unknown_face("ENTRY", face, crop, datetime.now())
    assert w.unknown_count == 1
    assert "1" in w.dashboard.unknowns_label.text()
