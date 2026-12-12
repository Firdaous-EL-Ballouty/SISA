"""
Combined window tests — Phase 1 + Phase 2 in a single Qt window with tabs.

Run from project/ :
    pytest tests/test_qt_combined.py -v
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import List

import numpy as np
import pytest

from data.models import AttendanceStatus, ConfidenceLevel, EventType, FaceResult
from data.concentration_models import EngagementLevel


# ─────────────────────────────── stubs ────────────────────────────────

class _RecognizerStub:
    def identify_faces(self, _frame): return []
    def get_student_list(self): return ["Alice", "Bob", "Carol"]


class _DBStub:
    def __init__(self):
        self._records = []
    def get_session_attendance(self, sid): return self._records
    def get_anomalies(self, sid): return []
    def save_unknown_face(self, **kw): pass
    def add_student(self, name): pass


class _ConcDBStub:
    def __init__(self):
        self.snapshots_saved = []
        self.events_saved = []
        self.summaries_saved = []
        self.anomalies_saved = []
    def get_attendance_statuses(self, sid): return {}
    def save_attention_snapshots(self, s): self.snapshots_saved.extend(s)
    def save_attention_events(self, e):    self.events_saved.extend(e)
    def save_engagement_summaries(self, s): self.summaries_saved.extend(s)
    def save_concentration_anomalies(self, a): self.anomalies_saved.extend(a)
    def close(self): pass


class _SessionMgrStub:
    def __init__(self):
        self.events = []
        self.finalized = False
    def record_event(self, name, ev, conf, lvl, te=None, tx=None):
        self.events.append((name, ev, float(conf)))
    def finalize(self, students):
        self.finalized = True


# ─────────────────────────── fixture ────────────────────────────

@pytest.fixture
def combined_window(qtbot):
    """Build a CombinedMainWindow with everything stubbed and 3 students populated."""
    from ui.qt_combined_window import CombinedMainWindow
    from core.concentration_tracker import ConcentrationTracker

    tracker = ConcentrationTracker("TEST_COMBINED", actual_fps=5.0)
    tracker.start_session()
    tracker.HISTORY_SAMPLE_INTERVAL_SEC = 0.0    # populate history every update

    win = CombinedMainWindow(
        db=_DBStub(),
        conc_db=_ConcDBStub(),
        recognizer=_RecognizerStub(),
        session_mgr=_SessionMgrStub(),
        session_id="TEST_COMBINED",
        students=["Alice", "Bob", "Carol"],
        conc_tracker=tracker,
        exporter=None,
        entry_source=99, exit_source=99, conc_source=99,
    )
    qtbot.addWidget(win)
    return win


# ─────────────────────────── tests ────────────────────────────

def test_combined_window_two_tabs(combined_window):
    win = combined_window
    assert win.tabs.count() == 2
    assert "Phase 1" in win.tabs.tabText(0)
    assert "Phase 2" in win.tabs.tabText(1)


def test_combined_window_phase1_widgets(combined_window):
    win = combined_window
    from ui.qt_video_widget import VideoWidget
    from ui.qt_phase1_dashboard import Phase1Dashboard
    from ui.qt_phase1_focus import Phase1FocusWidget

    assert isinstance(win.p1_video_entry, VideoWidget)
    assert isinstance(win.p1_video_exit, VideoWidget)
    assert isinstance(win.p1_dashboard, Phase1Dashboard)
    assert isinstance(win.p1_focus, Phase1FocusWidget)
    assert len(win.p1_dashboard._student_rows) == 3


def test_combined_window_phase2_widgets(combined_window):
    win = combined_window
    from ui.qt_video_widget import VideoWidget
    from ui.qt_dashboard_widget import DashboardWidget
    from ui.qt_student_focus_widget import StudentFocusWidget

    assert isinstance(win.p2_video, VideoWidget)
    assert isinstance(win.p2_dashboard, DashboardWidget)
    assert isinstance(win.p2_focus, StudentFocusWidget)


def test_combined_window_three_threads_built(combined_window):
    win = combined_window
    from ui.qt_dual_video_thread import ZoneVideoThread
    from ui.qt_video_thread import VideoThread

    assert isinstance(win.thread_entry, ZoneVideoThread)
    assert isinstance(win.thread_exit, ZoneVideoThread)
    assert isinstance(win.thread_conc, VideoThread)
    assert win.thread_entry.zone_name == "ENTRY"
    assert win.thread_exit.zone_name == "EXIT"
    # None of them should be running until start_video()
    assert not win.thread_entry.isRunning()
    assert not win.thread_exit.isRunning()
    assert not win.thread_conc.isRunning()


def test_combined_window_phase1_focus_navigation(combined_window):
    """Q9 — alphabetical for Phase 1."""
    win = combined_window
    win.enter_focus_mode_p1("Bob")
    assert win._current_focus_p1 == "Bob"
    assert win.p1_stack.currentIndex() == 1

    win._on_navigate_p1(+1); assert win._current_focus_p1 == "Carol"
    win._on_navigate_p1(+1); assert win._current_focus_p1 == "Alice"   # wrap
    win._on_navigate_p1(-1); assert win._current_focus_p1 == "Carol"   # wrap back

    win.exit_focus_mode_p1()
    assert win.p1_stack.currentIndex() == 0


def test_combined_window_phase2_focus_with_snapshot(combined_window):
    win = combined_window
    # Populate Phase 2 tracker with one student so the snapshot has data
    now = datetime.now()
    for i, sc in enumerate([90, 85, 80]):
        win.conc_tracker.update_student(
            "Alice", sc, None, None, EngagementLevel.HIGH,
            (50, 200, 150, 100), now + timedelta(seconds=i),
        )
    snap = win.conc_tracker.get_class_state(db=None, fps=10.0, latency_ms=80.0)
    win._latest_p2_snapshot = snap
    win.p2_dashboard.update_state(snap)

    win.enter_focus_mode_p2("Alice")
    assert win._current_focus_p2 == "Alice"
    assert win.p2_stack.currentIndex() == 1

    win.exit_focus_mode_p2()
    assert win.p2_stack.currentIndex() == 0


def test_combined_window_active_tab_navigation(combined_window):
    """↑/↓ routes navigation to whichever tab is currently focused."""
    win = combined_window

    # Tab 0 (Phase 1) + focus mode → navigate Phase 1 list
    win.tabs.setCurrentIndex(0)
    win.enter_focus_mode_p1("Alice")
    win._on_navigate_active_tab(+1)
    assert win._current_focus_p1 == "Bob"
    win.exit_focus_mode_p1()

    # Tab 1 (Phase 2) + focus mode → navigates Phase 2 list
    # Need a snapshot first
    now = datetime.now()
    win.conc_tracker.update_student(
        "Alice", 90, None, None, EngagementLevel.HIGH,
        (10, 100, 110, 10), now,
    )
    win.conc_tracker.update_student(
        "Carol", 70, None, None, EngagementLevel.HIGH,
        (200, 300, 310, 200), now,
    )
    snap = win.conc_tracker.get_class_state(db=None, fps=10.0, latency_ms=50.0)
    win._latest_p2_snapshot = snap

    win.tabs.setCurrentIndex(1)
    win.enter_focus_mode_p2("Alice")
    win._on_navigate_active_tab(+1)
    assert win._current_focus_p2 == "Carol"   # Alice → Carol (alphabetical)


def test_combined_window_p1_known_face_pipeline(combined_window):
    """Two stable detections fire session_mgr.record_event."""
    win = combined_window
    fake = FaceResult(
        name="Alice", location=(50, 200, 150, 100),
        confidence=0.92, center_x=150,
        is_known=True, confidence_level=ConfidenceLevel.HIGH,
    )
    win._on_p1_known_face("ENTRY", fake, datetime.now())
    win._on_p1_known_face("ENTRY", fake, datetime.now())
    assert win.entry_count == 1
    assert ("Alice", EventType.ENTRY, 0.92) in win.session_mgr.events


def test_combined_window_p2_frame_routes(combined_window):
    """A Phase 2 frame_ready signal updates dashboard + video bbox map."""
    win = combined_window

    now = datetime.now()
    win.conc_tracker.update_student(
        "Alice", 90, None, None, EngagementLevel.HIGH,
        (10, 100, 110, 10), now,
    )
    snap = win.conc_tracker.get_class_state(db=None, fps=10.0, latency_ms=50.0)

    from ui.qt_dual_video_thread import frame_to_qimage
    qimg = frame_to_qimage(np.zeros((360, 640, 3), dtype=np.uint8))
    win._on_p2_frame_ready(qimg, snap)

    assert win._latest_p2_snapshot is snap
    # The bounding boxes were pushed to the video widget
    assert "Alice" in win.p2_video._boxes


def test_combined_window_handle_shutdown(combined_window):
    """handle_shutdown stops threads + finalises Phase 1 + saves Phase 2 data."""
    win = combined_window
    # Populate a couple Phase 2 frames so finalize has something to save
    now = datetime.now()
    for i, sc in enumerate([90, 80, 70]):
        win.conc_tracker.update_student(
            "Alice", sc, None, None, EngagementLevel.HIGH,
            (10, 100, 110, 10), now + timedelta(seconds=i),
        )

    win.handle_shutdown("safe")
    assert win.session_mgr.finalized is True
    # Phase 2 summaries saved
    assert len(win.conc_db.summaries_saved) >= 1


def test_combined_window_shortcuts_present(combined_window):
    win = combined_window
    assert hasattr(win, "toggle_fullscreen")
    assert hasattr(win, "_on_escape")
    # F11 should not be active until invoked, but the method must exist + run
    assert callable(win.toggle_fullscreen)
