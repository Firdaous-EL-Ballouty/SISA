"""
Phase 2 Qt widget tests — headless via pytest-qt + QT_QPA_PLATFORM=offscreen.

Run from project/ :
    pytest tests/test_qt_widgets.py -v

Each test exercises one contract from the locked spec (Q1, Q5–Q9).
"""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pytest
from PyQt6.QtCore import QPointF, Qt
from PyQt6.QtGui import QMouseEvent


# ─── Q5 : letterbox-aware click translation ──────────────────────────────────

def test_video_widget_emits_signal_on_bbox_click(qtbot):
    from ui.qt_video_thread import frame_to_qimage
    from ui.qt_video_widget import VideoWidget

    w = VideoWidget()
    qtbot.addWidget(w)
    w.resize(1920, 540)

    qimg = frame_to_qimage(np.zeros((720, 1280, 3), dtype=np.uint8))
    w.set_frame(qimg)
    w.set_bounding_boxes({"Alice": (100, 700, 400, 500)})

    # widget=1920×540, frame=1280×720 → scale = 540/720 = 0.75 → pm=960×540
    # offset_x = (1920-960)/2 = 480 ;  offset_y = 0
    # Frame point (600, 250) → widget (480 + 600·0.75, 0 + 250·0.75) = (930, 187.5)
    with qtbot.waitSignal(w.student_clicked, timeout=1000) as blocker:
        ev = QMouseEvent(
            QMouseEvent.Type.MouseButtonPress,
            QPointF(930, 187.5),
            Qt.MouseButton.LeftButton,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
        )
        w.mousePressEvent(ev)
    assert blocker.args == ["Alice"]


def test_video_widget_ignores_letterbox_click(qtbot):
    from ui.qt_video_thread import frame_to_qimage
    from ui.qt_video_widget import VideoWidget

    w = VideoWidget()
    qtbot.addWidget(w)
    w.resize(1920, 540)
    w.set_frame(frame_to_qimage(np.zeros((720, 1280, 3), dtype=np.uint8)))
    w.set_bounding_boxes({"Alice": (100, 700, 400, 500)})

    received = []
    w.student_clicked.connect(received.append)

    # x=100 falls inside the left letterbox band (0..480) — must be ignored.
    ev = QMouseEvent(
        QMouseEvent.Type.MouseButtonPress,
        QPointF(100, 270),
        Qt.MouseButton.LeftButton,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    w.mousePressEvent(ev)
    qtbot.wait(50)
    assert received == []


# ─── DashboardWidget ────────────────────────────────────────────────────────

def test_dashboard_creates_bar_per_student(qtbot, snapshot):
    from ui.qt_dashboard_widget import DashboardWidget

    d = DashboardWidget()
    qtbot.addWidget(d)
    d.update_state(snapshot)

    assert len(d._student_rows) == 3
    # Q9 — alphabetical insertion
    assert sorted(d._student_rows.keys()) == ["Alice", "Bob", "Carol"]


def test_dashboard_removes_vanished_student(qtbot, snapshot):
    from ui.qt_dashboard_widget import DashboardWidget

    d = DashboardWidget()
    qtbot.addWidget(d)
    d.update_state(snapshot)
    assert "Carol" in d._student_rows

    snapshot.students.pop("Carol")
    d.update_state(snapshot)
    assert "Carol" not in d._student_rows


# ─── Q7 : face-lost overlay grace period ────────────────────────────────────

def test_focus_widget_shows_face_lost_overlay(qtbot, snapshot):
    from ui.qt_student_focus_widget import StudentFocusWidget

    w = StudentFocusWidget()
    qtbot.addWidget(w)
    w.set_student("Carol")    # Carol has face_location=None (no face)

    # First update — within grace, overlay must remain hidden.
    w.update_data(snapshot.students["Carol"])
    assert w.face_lost_label.isHidden() is True

    # Backdate the lost timestamp past the grace threshold.
    w._face_lost_since = datetime.now() - timedelta(
        seconds=w.FACE_LOST_GRACE_SEC + 3
    )
    w.update_data(snapshot.students["Carol"])
    assert w.face_lost_label.isHidden() is False


# ─── Q9 : alphabetical navigation ───────────────────────────────────────────

def test_navigate_alphabetical_order(qtbot, snapshot, tracker_with_data):
    from ui.qt_main_window import MainWindow

    class _StubRecognizer:
        def identify_faces(self, _): return []
        def get_student_list(self): return ["Alice", "Bob", "Carol"]

    win = MainWindow(
        camera_source=99, session_id="NAV",
        tracker=tracker_with_data, recognizer=_StubRecognizer(), db=None,
    )
    qtbot.addWidget(win)

    win._latest_snapshot = snapshot
    win.dashboard.update_state(snapshot)

    win.enter_focus_mode("Bob")
    win.on_navigate(+1)
    assert win._current_student == "Carol"
    win.on_navigate(+1)             # wrap → first
    assert win._current_student == "Alice"
    win.on_navigate(-1)             # wrap → last
    assert win._current_student == "Carol"


# ─── Q8 : stats panel cache (1 Hz) ──────────────────────────────────────────

def test_stats_cache_1s(qtbot, snapshot):
    """update_data() must NOT refresh the stats panel — only the QTimer at 1 Hz does."""
    from ui.qt_student_focus_widget import StudentFocusWidget

    w = StudentFocusWidget()
    qtbot.addWidget(w)
    w.set_student("Alice")

    # Initial labels show placeholders.
    assert w.stat_labels["mean"].text() == "—"

    # update_data feeds the widget but must NOT touch stats labels.
    w.update_data(snapshot.students["Alice"])
    assert w.stat_labels["mean"].text() == "—", \
        "update_data() should not refresh stats — that's the QTimer's job"

    # Force the throttled refresh — labels populate.
    w._refresh_stats_panel()
    # Mean of fixture's Alice [90,85,80,35,20] = 62.
    assert w.stat_labels["mean"].text() == "62%"
    # min / max include their timestamp suffix
    assert w.stat_labels["min"].text().startswith("20%")
    assert w.stat_labels["max"].text().startswith("90%")


# ─── Q1 : face_location convention ──────────────────────────────────────────

def test_face_location_convention_preserved(snapshot):
    """face_recognition tuple order = (top, right, bottom, left) end-to-end."""
    fl = snapshot.students["Alice"].face_location
    assert fl == (50, 200, 150, 100)
    top, right, bottom, left = fl
    assert top < bottom and left < right


# ─── Export ─────────────────────────────────────────────────────────────────

def test_export_png_writes_file(qtbot, tmp_path, snapshot):
    from ui.qt_export import export_focus_report_png
    from ui.qt_student_focus_widget import StudentFocusWidget

    w = StudentFocusWidget()
    qtbot.addWidget(w)
    w.set_student("Alice")
    w.update_data(snapshot.students["Alice"])
    w._refresh_stats_panel()

    out = tmp_path / "focus.png"
    ok = export_focus_report_png(w, out)
    assert ok is True
    assert out.exists()
    assert out.stat().st_size > 1000


def test_export_pdf_writes_file(qtbot, tmp_path, snapshot):
    from ui.qt_export import export_focus_report_pdf
    from ui.qt_student_focus_widget import StudentFocusWidget

    w = StudentFocusWidget()
    qtbot.addWidget(w)
    w.set_student("Alice")
    data = snapshot.students["Alice"]
    w.update_data(data)
    w._refresh_stats_panel()

    out = tmp_path / "focus.pdf"
    ok = export_focus_report_pdf(w, data, out)
    assert ok is True
    assert out.exists()
    assert out.stat().st_size > 1000


# ─── Layout flip Q6 ─────────────────────────────────────────────────────────

def test_layout_flip_focus_to_normal(qtbot, snapshot, tracker_with_data):
    """Q6: entering focus mode flips left/right size dominance."""
    from ui.qt_main_window import MainWindow

    class _S:
        def identify_faces(self, _): return []
        def get_student_list(self): return ["Alice", "Bob", "Carol"]

    win = MainWindow(99, "L", tracker_with_data, _S(), None)
    qtbot.addWidget(win)
    win.resize(1600, 900)
    win.show()
    qtbot.wait(50)
    win.splitter.setSizes([1200, 400])      # explicit 75/25
    qtbot.wait(50)

    win._latest_snapshot = snapshot
    win.dashboard.update_state(snapshot)

    s_init = win.splitter.sizes()
    assert s_init[0] > s_init[1], f"normal: left should be wider, got {s_init}"

    win.enter_focus_mode("Alice")
    qtbot.wait(50)
    s_focus = win.splitter.sizes()
    assert s_focus[1] > s_focus[0], f"focus: right should be wider, got {s_focus}"

    win.exit_focus_mode()
    qtbot.wait(50)
    s_back = win.splitter.sizes()
    assert s_back[0] > s_back[1], f"restored: left should be wider, got {s_back}"
