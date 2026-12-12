"""
Phase 1 Qt main window — 2-camera attendance monitoring.

Layout :
    ┌──────────────────────────────────────────────┬───────────────┐
    │  Entry video       │   Exit video            │  Dashboard /  │
    │  (ZoneVideoThread) │   (ZoneVideoThread)     │  Focus panel  │
    └──────────────────────────────────────────────┴───────────────┘
                                Status bar (FPS Entry, FPS Exit, latency, status)

Keys :
    F11        toggle fullscreen
    ESC        leave focus mode (or leave fullscreen)
    Ctrl+Q     close cleanly
    ↑ / ↓      navigate students in focus mode (alphabetical)
"""

from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, TYPE_CHECKING

import numpy as np
from PyQt6.QtCore import Qt, QTimer, pyqtSlot
from PyQt6.QtGui import QImage, QShortcut, QKeySequence
from PyQt6.QtWidgets import (
    QHBoxLayout, QLabel, QMainWindow, QPushButton, QSplitter, QStackedWidget,
    QStatusBar, QWidget,
)

project_root = Path(__file__).parent.parent
if str(project_root) not in sys.path:
    sys.path.insert(0, str(project_root))

from config.settings import (
    CAMERA_ENTRY_SOURCE, CAMERA_EXIT_SOURCE,
    UNKNOWN_FACES_DIR, EXCEL_FILE,
)
from core.event_tracker import MovementTracker
from data.models import EventType
from ui.qt_dual_video_thread import ZoneVideoThread
from ui.qt_phase1_dashboard import Phase1Dashboard
from ui.qt_phase1_focus import Phase1FocusWidget
from ui.qt_video_widget import VideoWidget

if TYPE_CHECKING:
    from core.face_recognition import FaceRecognizer
    from core.session_manager import SessionManager
    from data.database import Database
    from data.export import ExportManager


class Phase1MainWindow(QMainWindow):
    """Phase 1 attendance monitoring window."""

    def __init__(
        self,
        db: "Database",
        recognizer: "FaceRecognizer",
        session_mgr: "SessionManager",
        session_id: str,
        students: List[str],
        exporter: Optional["ExportManager"] = None,
        entry_source=CAMERA_ENTRY_SOURCE,
        exit_source=CAMERA_EXIT_SOURCE,
        parent=None,
    ):
        super().__init__(parent)
        self.setWindowTitle(
            f"Intelligent Academic Supervision System — Présence  ({session_id})"
        )
        self.resize(1600, 900)

        # Inputs
        self.db = db
        self.recognizer = recognizer
        self.session_mgr = session_mgr
        self.session_id = session_id
        self.students = sorted(students)
        self.exporter = exporter

        # Per-zone trackers
        self.tracker_entry = MovementTracker("ENTRY")
        self.tracker_exit = MovementTracker("EXIT")

        # Counters
        self.entry_count = 0
        self.exit_count = 0
        self.unknown_count = 0
        self._student_events: Dict[str, List[dict]] = {n: [] for n in self.students}
        self._current_focus_student: Optional[str] = None

        self._build_ui()
        self._build_menu()
        self._build_shortcuts()

        # Video threads (created — started by start_video())
        self.thread_entry = ZoneVideoThread(entry_source, "ENTRY", recognizer)
        self.thread_exit = ZoneVideoThread(exit_source, "EXIT", recognizer)
        for t in (self.thread_entry, self.thread_exit):
            t.frame_ready.connect(self._on_frame_ready)
            t.known_face.connect(self._on_known_face)
            t.unknown_face.connect(self._on_unknown_face)
            t.camera_status_changed.connect(self._on_camera_status_changed)
            t.error_occurred.connect(self._on_thread_error)

        # Dashboard refresh tick (FPS / status bar)
        self._status_timer = QTimer(self)
        self._status_timer.setInterval(500)
        self._status_timer.timeout.connect(self._refresh_status_bar)
        self._status_timer.start()

        # Live attendance refresh — independent from event arrival, so the
        # dashboard always reflects the current state of session_mgr.
        self._attendance_timer = QTimer(self)
        self._attendance_timer.setInterval(1500)
        self._attendance_timer.timeout.connect(self._refresh_dashboard_attendance)
        self._attendance_timer.start()

        self._camera_status: Dict[str, str] = {"ENTRY": "—", "EXIT": "—"}

        # Memorized professor name from session-start auth — used to skip
        # the validation login when the same prof clicks Review.
        self._authed_prof_name: Optional[str] = None

        # Push initial empty state so all students show up as Absent immediately
        self._refresh_dashboard_attendance()

    def _build_menu(self):
        from PyQt6.QtGui import QAction
        bar = self.menuBar()
        edit = bar.addMenu("&Édition")
        act_settings = QAction("Paramètres…", self)
        act_settings.setShortcut("Ctrl+,")
        act_settings.triggered.connect(self._open_settings)
        edit.addAction(act_settings)
        help_menu = bar.addMenu("&Aide")
        act_about = QAction("À propos", self)
        act_about.triggered.connect(self._show_about)
        help_menu.addAction(act_about)

    def _open_settings(self):
        from ui.qt_settings_dialog import open_settings_dialog
        if open_settings_dialog(self):
            self.statusBar().showMessage(
                "✓ Paramètres sauvegardés.", 3000)

    def _show_about(self):
        from PyQt6.QtWidgets import QMessageBox
        QMessageBox.information(
            self, "À propos",
            "Intelligent Academic Supervision System\n"
            "Module : Présence (entry / exit detection)\n\n"
            "Qt UI · 2 caméras (Entry + Exit) · 100% local",
        )

    # ----------------------- UI build -----------------------

    def _build_ui(self):
        central = QWidget()
        layout = QHBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)

        self.splitter = QSplitter(Qt.Orientation.Horizontal)

        # Left half : two videos side-by-side
        self.video_split = QSplitter(Qt.Orientation.Horizontal)
        self.video_entry = VideoWidget()
        self.video_exit = VideoWidget()
        self.video_split.addWidget(self._wrap_with_label("ENTRY", self.video_entry))
        self.video_split.addWidget(self._wrap_with_label("EXIT", self.video_exit))
        self.video_split.setSizes([800, 800])

        # Right half : QStackedWidget [Dashboard | Focus]
        self.right_stack = QStackedWidget()
        self.dashboard = Phase1Dashboard()
        self.dashboard.set_student_list(self.students)
        self.dashboard.student_clicked.connect(self.enter_focus_mode)
        self.dashboard.quick_exit_requested.connect(lambda: self.handle_shutdown("quick"))
        self.dashboard.force_validate_requested.connect(lambda: self.handle_shutdown("force"))
        self.dashboard.safe_stop_requested.connect(lambda: self.handle_shutdown("safe"))
        self.dashboard.reconnect_requested.connect(self._on_reconnect_requested)
        self.dashboard.review_unknowns_requested.connect(self._on_review_unknowns)

        self.focus_panel = Phase1FocusWidget()
        self.focus_panel.exit_requested.connect(self.exit_focus_mode)
        self.focus_panel.navigate_requested.connect(self._on_navigate)

        self.right_stack.addWidget(self.dashboard)     # idx 0
        self.right_stack.addWidget(self.focus_panel)   # idx 1

        self.splitter.addWidget(self.video_split)
        self.splitter.addWidget(self.right_stack)
        self.splitter.setStretchFactor(0, 3)
        self.splitter.setStretchFactor(1, 1)
        self.splitter.setSizes([1200, 400])

        layout.addWidget(self.splitter)
        self.setCentralWidget(central)

        # Status bar
        self.setStatusBar(QStatusBar())
        self.statusBar().showMessage("Ready")

        # STOP button — same look as Phase 2 (qt_main_window.py).
        # Connected to self.close so the window's normal closeEvent runs
        # (which calls stop_video, then phase1.main() does finalize).
        self.stop_btn = QPushButton("⏹  STOP")
        self.stop_btn.setProperty("role", "primary")
        self.stop_btn.setStyleSheet(
            "QPushButton { background:#7a1c1c; color:#fff; "
            "border:1px solid #a02525; padding:4px 12px; border-radius:4px; }"
            "QPushButton:hover { background:#922222; }"
        )
        self.stop_btn.clicked.connect(self.close)
        self.statusBar().addPermanentWidget(self.stop_btn)

    @staticmethod
    def _wrap_with_label(label_text: str, video_widget: VideoWidget) -> QWidget:
        from PyQt6.QtWidgets import QVBoxLayout
        wrap = QWidget()
        v = QVBoxLayout(wrap)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        title = QLabel(label_text)
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title.setStyleSheet(
            "color:#aaa; background:#16161a; padding:3px; "
            "border-bottom:1px solid #2a2a2f; font-weight:600; font-size:11px;"
        )
        v.addWidget(title)
        v.addWidget(video_widget, 1)
        return wrap

    def _build_shortcuts(self):
        # F11 — fullscreen toggle
        QShortcut(QKeySequence("F11"), self, activated=self.toggle_fullscreen)
        # ESC — exit focus or leave fullscreen
        QShortcut(QKeySequence(Qt.Key.Key_Escape), self,
                  activated=self._on_escape)
        # Ctrl+Q — clean close
        QShortcut(QKeySequence("Ctrl+Q"), self, activated=self.close)
        # Up / Down — navigate in focus mode
        QShortcut(QKeySequence(Qt.Key.Key_Up), self,
                  activated=lambda: self._on_navigate(-1))
        QShortcut(QKeySequence(Qt.Key.Key_Down), self,
                  activated=lambda: self._on_navigate(+1))

    # ----------------------- start / stop -----------------------

    def start_video(self):
        self.thread_entry.start()
        self.thread_exit.start()

    def stop_video(self):
        for t in (self.thread_entry, self.thread_exit):
            try:
                t.stop()
                t.wait(2500)
            except Exception:
                pass

    def closeEvent(self, event):
        self.stop_video()
        event.accept()

    # ----------------------- focus mode -----------------------

    def enter_focus_mode(self, student_name: str):
        self._current_focus_student = student_name
        self._refresh_focus_panel()
        self.right_stack.setCurrentIndex(1)

    def exit_focus_mode(self):
        self._current_focus_student = None
        self.right_stack.setCurrentIndex(0)

    def _on_navigate(self, direction: int):
        """↑/↓ in focus mode — alphabetical (Q9)."""
        if self._current_focus_student is None or not self.students:
            return
        try:
            idx = self.students.index(self._current_focus_student)
        except ValueError:
            idx = 0
        nxt = (idx + direction) % len(self.students)
        self.enter_focus_mode(self.students[nxt])

    def _on_escape(self):
        if self.isFullScreen():
            self.toggle_fullscreen()
        elif self.right_stack.currentIndex() == 1:
            self.exit_focus_mode()

    def toggle_fullscreen(self):
        if self.isFullScreen():
            self.showNormal()
        else:
            self.showFullScreen()

    # ----------------------- video signal handlers -----------------------

    @pyqtSlot(str, QImage)
    def _on_frame_ready(self, zone: str, qimg: QImage):
        if zone == "ENTRY":
            self.video_entry.set_frame(qimg)
        else:
            self.video_exit.set_frame(qimg)

    @pyqtSlot(str, object, datetime)
    def _on_known_face(self, zone: str, face, now: datetime):
        """Drive the per-zone tracker; fire DB event on transition.
        ALSO calls mark_seen() so the dashboard updates the moment a face
        is recognized, without waiting for MovementTracker's 2-stable-frames
        rule to fire."""
        # 1. LIVE dashboard update — does NOT depend on MovementTracker
        try:
            self.session_mgr.mark_seen(face.name, zone, now,
                                        float(face.confidence),
                                        face.confidence_level)
        except Exception:
            pass

        # 2. Formal event log — uses MovementTracker (cooldown + stability)
        tracker = self.tracker_entry if zone == "ENTRY" else self.tracker_exit
        try:
            event = tracker.update(face.name, int(face.center_x),
                                   float(face.confidence), now)
        except Exception:
            return
        if event is None:
            # Even without a formal event, push attendance to dashboard NOW
            self._refresh_dashboard_attendance()
            return

        try:
            self.session_mgr.record_event(
                face.name, event,
                float(face.confidence), face.confidence_level,
                self.tracker_entry, self.tracker_exit,
            )
        except Exception as e:
            self.statusBar().showMessage(f"DB error: {e}", 4000)
            return

        if event == EventType.ENTRY:
            self.entry_count += 1
        else:
            self.exit_count += 1

        # Per-student event log
        ev_dict = {
            "time": now.strftime("%H:%M:%S"),
            "zone": zone,
            "confidence": float(face.confidence),
        }
        self._student_events.setdefault(face.name, []).append(ev_dict)

        # Dashboard line
        self.dashboard.add_event(zone, face.name, float(face.confidence), now)
        self._refresh_dashboard_attendance()

        if self._current_focus_student == face.name:
            self._refresh_focus_panel()

    @pyqtSlot(str, object, np.ndarray, datetime)
    def _on_unknown_face(self, zone: str, face, crop: np.ndarray, now: datetime):
        """Persist the unknown crop and bump the dashboard counter."""
        try:
            UNKNOWN_FACES_DIR.mkdir(exist_ok=True)
            ts = now.strftime("%Y%m%d_%H%M%S_%f")
            path = UNKNOWN_FACES_DIR / f"unknown_{zone}_{ts}.jpg"
            import cv2 as _cv2
            _cv2.imwrite(str(path), crop)
            self.db.save_unknown_face(
                session_id=self.session_id,
                detection_time=now.strftime("%H:%M:%S"),
                detection_date=now.strftime("%Y-%m-%d"),
                confidence=float(face.confidence),
                image_path=str(path),
            )
        except Exception as e:
            self.statusBar().showMessage(f"unknown face save failed: {e}", 4000)

        self.unknown_count += 1
        self.dashboard.set_unknowns_count(self.unknown_count)

    @pyqtSlot(str, str)
    def _on_camera_status_changed(self, zone: str, status: str):
        self._camera_status[zone] = status

    @pyqtSlot(str)
    def _on_thread_error(self, msg: str):
        self.statusBar().showMessage(msg, 6000)

    # ----------------------- dashboard helpers -----------------------

    def _on_reconnect_requested(self):
        self.thread_entry.request_reconnect()
        self.thread_exit.request_reconnect()
        self.statusBar().showMessage("Reconnect requested for both cameras", 3000)

    def _on_review_unknowns(self):
        """Open the Qt Validation Center — gated by professor name."""
        try:
            from ui.qt_validation_ui import open_validation_window
            # If the prof already authenticated at session start, reuse that
            # identity and skip the login dialog entirely (option β).
            self._validation_win = open_validation_window(
                self.db, self.session_id,
                validator_name=self._authed_prof_name,
                parent=self,
            )
            if self._validation_win is None:
                self.statusBar().showMessage(
                    "Validation annulée (nom du professeur requis)", 3000)
        except Exception as e:
            self.statusBar().showMessage(f"Validation UI failed: {e}", 4000)

    def _refresh_dashboard_attendance(self):
        """
        Push the LIVE attendance map to the dashboard.
        Uses session_mgr.get_live_attendance() (in-memory, instant) instead of
        querying the finalized `attendance` table — that one is only filled
        on finalize() and lagged the dashboard by the entire session.
        """
        try:
            attendance = self.session_mgr.get_live_attendance(self.students)
        except Exception:
            try:
                # Fall back to DB query if session_mgr missing (legacy)
                records = self.db.get_session_attendance(self.session_id)
                attendance = {
                    r.student_name: {
                        "status": r.final_status.value if r.final_status else "Absent",
                        "first_entry": r.first_entry.strftime("%H:%M:%S")
                            if r.first_entry else None,
                    }
                    for r in records
                }
            except Exception:
                return
        self.dashboard.update_attendance(attendance)

    def _refresh_focus_panel(self):
        if self._current_focus_student is None:
            return
        attendance_record = None
        try:
            for r in self.db.get_session_attendance(self.session_id):
                if r.student_name == self._current_focus_student:
                    attendance_record = r
                    break
        except Exception:
            pass
        events = self._student_events.get(self._current_focus_student, [])
        self.focus_panel.set_student_data(
            self._current_focus_student, attendance_record, events
        )

    def _refresh_status_bar(self):
        fps_e = self.thread_entry.fps
        fps_x = self.thread_exit.fps
        self.statusBar().showMessage(
            f"Session: {self.session_id}  │  "
            f"FPS  E={fps_e:.1f}  X={fps_x:.1f}  │  "
            f"ENTRY={self._camera_status['ENTRY']}  "
            f"EXIT={self._camera_status['EXIT']}  │  "
            f"Entries={self.entry_count}  Exits={self.exit_count}  "
            f"Unknowns={self.unknown_count}  │  F11 fullscreen"
        )

    # ----------------------- shutdown -----------------------

    def handle_shutdown(self, kind: str):
        """kind ∈ {'quick', 'force', 'safe'}. Stops threads, finalizes session, exports Excel."""
        self.stop_video()
        try:
            self.session_mgr.finalize(self.students)
        except Exception as e:
            self.statusBar().showMessage(f"finalize failed: {e}", 6000)

        if self.exporter is not None:
            try:
                self.exporter.export_to_excel(self.session_id, EXCEL_FILE)
            except Exception as e:
                self.statusBar().showMessage(f"export failed: {e}", 6000)

        try:
            anomalies = self.db.get_anomalies(self.session_id)
            self.dashboard.set_anomalies_count(len(anomalies))
        except Exception:
            anomalies = []

        # On force/safe, the legacy flow opened a CLI ValidationUI — keep it
        # available but don't block the GUI close. For now we just close.
        self.close()
