"""
Phase 2 Qt: MainWindow.

Layout:
    QSplitter (horizontal)
      ├─ VideoWidget         (stretch 3 normal, 1 focus)   — 75/25 ↔ 25/75 (Q6)
      └─ QStackedWidget      (stretch 1 normal, 3 focus)
          ├─ DashboardWidget       [index 0]
          └─ StudentFocusWidget    [index 1]
    QStatusBar (session, FPS, latency, camera status, [STOP] button)

Shortcuts:
    ESC      Exit focus mode
    ↑ / ↓    Navigate students alphabetically (Q9)
    E        Export PNG of current focus panel
    Ctrl+Q   Quit (clean shutdown of video thread)
"""

from __future__ import annotations

import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Optional, TYPE_CHECKING

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QImage, QKeySequence, QShortcut
from PyQt6.QtWidgets import (
    QLabel, QMainWindow, QPushButton, QSplitter, QStackedWidget,
)

project_root = Path(__file__).parent.parent
if str(project_root) not in sys.path:
    sys.path.insert(0, str(project_root))

from config.concentration_settings import (
    FOCUS_LAYOUT_NORMAL_STRETCH, FOCUS_LAYOUT_FOCUS_STRETCH, QT_REPORTS_DIR,
)
from data.concentration_models import ClassStateSnapshot, StudentFocusData
from ui.qt_concentration_graph import ConcentrationGraphWidget   # noqa: F401  (registers pg config)
from ui.qt_dashboard_widget import DashboardWidget
from ui.qt_export import export_focus_report_pdf, export_focus_report_png
from ui.qt_student_focus_widget import StudentFocusWidget
from ui.qt_video_thread import VideoThread
from ui.qt_video_widget import VideoWidget

if TYPE_CHECKING:
    from core.concentration_tracker import ConcentrationTracker
    from core.face_recognition import FaceRecognizer
    from data.database import Database


def _safe_name(s: str) -> str:
    s = re.sub(r"[^\w\-]+", "_", s).strip("_")
    return s[:30] or "student"


class MainWindow(QMainWindow):
    """Phase 2 Qt main window. Owns the VideoThread."""

    finalize_requested = pyqtSignal()

    def __init__(
        self,
        camera_source,
        session_id: str,
        tracker: "ConcentrationTracker",
        recognizer: "FaceRecognizer",
        db: Optional["Database"] = None,
        parent=None,
    ):
        super().__init__(parent)
        self.camera_source = camera_source
        self.session_id = session_id
        self.tracker = tracker
        self.recognizer = recognizer
        self.db = db

        self._current_student: Optional[str] = None
        self._latest_snapshot: Optional[ClassStateSnapshot] = None
        self._video_thread: Optional[VideoThread] = None
        # Memorized prof from session-start auth (option β)
        self._authed_prof_name: Optional[str] = None

        self.setWindowTitle(
            f"Intelligent Academic Supervision System — Concentration  ({session_id})"
        )
        self.resize(1600, 900)

        self._build_ui()
        self._build_menu()
        self._wire_signals()
        self._setup_shortcuts()

    def _build_menu(self):
        """Edit / Help menus — wire the SettingsDialog + validation."""
        from PyQt6.QtGui import QAction
        bar = self.menuBar()
        edit = bar.addMenu("&Édition")
        act_settings = QAction("Paramètres…", self)
        act_settings.setShortcut("Ctrl+,")
        act_settings.triggered.connect(self._open_settings)
        edit.addAction(act_settings)
        act_validation = QAction("Validation Center (anomalies / inconnus)…", self)
        act_validation.setShortcut("Ctrl+L")
        act_validation.triggered.connect(self._open_validation)
        edit.addAction(act_validation)

        help_menu = bar.addMenu("&Aide")
        act_about = QAction("À propos", self)
        act_about.triggered.connect(self._show_about)
        help_menu.addAction(act_about)

    def _open_validation(self):
        """Open the Qt Validation Center, reusing the session-time auth if any."""
        if self.db is None:
            return
        from ui.qt_validation_ui import open_validation_window
        self._validation_win = open_validation_window(
            self.db, self.session_id,
            validator_name=self._authed_prof_name,
            parent=self,
        )

    def _open_settings(self):
        from ui.qt_settings_dialog import open_settings_dialog
        if open_settings_dialog(self):
            self.statusBar().showMessage(
                "✓ Paramètres sauvegardés — certains s'appliquent à la prochaine session.",
                4000,
            )

    def _show_about(self):
        from PyQt6.QtWidgets import QMessageBox
        QMessageBox.information(
            self, "À propos",
            "Intelligent Academic Supervision System\n"
            "Module : Concentration (attention analysis)\n\n"
            "Qt UI · 100% local · No web · No paid API",
        )

    # ============================================================
    # Build
    # ============================================================

    def _build_ui(self):
        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.setHandleWidth(3)
        self.splitter.setChildrenCollapsible(False)

        # Left — live video
        self.video = VideoWidget()
        self.splitter.addWidget(self.video)

        # Right — stacked dashboard / focus panel
        self.stack = QStackedWidget()
        self.dashboard = DashboardWidget()
        self.focus = StudentFocusWidget()
        self.stack.addWidget(self.dashboard)   # 0 = normal
        self.stack.addWidget(self.focus)       # 1 = focus
        self.splitter.addWidget(self.stack)

        # Initial 75 / 25
        self.splitter.setStretchFactor(0, FOCUS_LAYOUT_NORMAL_STRETCH[0])
        self.splitter.setStretchFactor(1, FOCUS_LAYOUT_NORMAL_STRETCH[1])
        self.splitter.setSizes([1200, 400])

        self.setCentralWidget(self.splitter)

        # Status bar
        sb = self.statusBar()
        self.session_lbl = QLabel(f"Session: {self.session_id}")
        self.session_lbl.setStyleSheet("color:#888; padding:0 8px;")
        self.fps_lbl = QLabel("FPS: 0.0")
        self.fps_lbl.setStyleSheet("color:#aaa; padding:0 8px;")
        self.latency_lbl = QLabel("Latency: 0 ms")
        self.latency_lbl.setStyleSheet("color:#aaa; padding:0 8px;")
        self.camera_lbl = QLabel("Camera: —")
        self.camera_lbl.setStyleSheet("color:#888; padding:0 8px;")

        self.stop_btn = QPushButton("⏹  STOP")
        self.stop_btn.setProperty("role", "primary")
        self.stop_btn.setStyleSheet(
            "QPushButton { background:#7a1c1c; color:#fff; "
            "border:1px solid #a02525; padding:4px 12px; border-radius:4px; }"
            "QPushButton:hover { background:#922222; }"
        )
        self.stop_btn.clicked.connect(self.close)

        sb.addPermanentWidget(self.session_lbl)
        sb.addPermanentWidget(self.fps_lbl)
        sb.addPermanentWidget(self.latency_lbl)
        sb.addPermanentWidget(self.camera_lbl)
        sb.addPermanentWidget(self.stop_btn)
        sb.showMessage("Initializing video…")

    def _wire_signals(self):
        self.video.student_clicked.connect(self.on_student_clicked)
        self.dashboard.student_clicked.connect(self.on_student_clicked)
        self.dashboard.quick_exit_requested.connect(lambda: self.handle_shutdown("quick"))
        self.dashboard.force_validate_requested.connect(lambda: self.handle_shutdown("force"))
        self.dashboard.safe_stop_requested.connect(lambda: self.handle_shutdown("safe"))
        self.dashboard.reconnect_requested.connect(self._on_reconnect_requested)
        self.focus.exit_requested.connect(self.exit_focus_mode)
        self.focus.navigate_requested.connect(self.on_navigate)
        self.focus.export_requested.connect(self.on_export)

    def _setup_shortcuts(self):
        QShortcut(QKeySequence(Qt.Key.Key_Escape), self, self._on_escape)
        QShortcut(QKeySequence(Qt.Key.Key_Up), self, lambda: self.on_navigate(-1))
        QShortcut(QKeySequence(Qt.Key.Key_Down), self, lambda: self.on_navigate(+1))
        QShortcut(QKeySequence(Qt.Key.Key_E), self, lambda: self.on_export("png"))
        QShortcut(QKeySequence("Ctrl+Q"), self, self.close)
        QShortcut(QKeySequence("F11"), self, self.toggle_fullscreen)
        # Q / F / S / R shortcuts (Phase 2)
        QShortcut(QKeySequence("Q"), self, lambda: self.handle_shutdown("quick"))
        QShortcut(QKeySequence("F"), self, lambda: self.handle_shutdown("force"))
        QShortcut(QKeySequence("S"), self, lambda: self.handle_shutdown("safe"))
        QShortcut(QKeySequence("R"), self, self._on_reconnect_requested)

    def handle_shutdown(self, kind: str):
        """Phase 2 shutdown — quick / force / safe. Stops video then closes."""
        if self._video_thread is not None:
            try:
                self._video_thread.stop()
                self._video_thread.wait(2500)
            except Exception:
                pass
        self.statusBar().showMessage(f"Phase 2 shutdown: {kind}", 3000)
        # Tell the parent (phase2.main()) we're done — finalize happens in main().
        self.close()

    def _on_reconnect_requested(self):
        if self._video_thread is not None:
            try:
                self._video_thread.request_reconnect()
                self.statusBar().showMessage("Camera reconnect requested", 3000)
            except Exception as e:
                self.statusBar().showMessage(f"Reconnect failed: {e}", 4000)

    def toggle_fullscreen(self):
        """F11 — toggle fullscreen on/off."""
        if self.isFullScreen():
            self.showNormal()
        else:
            self.showFullScreen()

    def _on_escape(self):
        """ESC — leave fullscreen first, otherwise leave focus mode."""
        if self.isFullScreen():
            self.showNormal()
        else:
            self.exit_focus_mode()

    # ============================================================
    # Video thread lifecycle
    # ============================================================

    def start_video(self):
        """Called by the entry point after the window is shown."""
        if self._video_thread is not None:
            return
        self._video_thread = VideoThread(
            self.camera_source, self.tracker, self.recognizer, self.db, parent=self,
        )
        self._video_thread.frame_ready.connect(self.update_ui)
        self._video_thread.error_occurred.connect(self.on_error)
        self._video_thread.camera_status_changed.connect(self.on_camera_status)
        self._video_thread.start()

    def stop_video(self, timeout_ms: int = 3000):
        if self._video_thread is None:
            return
        self._video_thread.stop()
        self._video_thread.wait(timeout_ms)
        self._video_thread = None

    # ============================================================
    # Slots
    # ============================================================

    def update_ui(self, qimage: QImage, snapshot: ClassStateSnapshot):
        self._latest_snapshot = snapshot

        self.video.set_frame(qimage)

        boxes = {
            name: data.face_location
            for name, data in snapshot.students.items()
            if data.face_location is not None
        }
        self.video.set_bounding_boxes(boxes)

        if self.stack.currentIndex() == 0:
            self.dashboard.update_state(snapshot)
        elif self._current_student is not None:
            data = snapshot.students.get(self._current_student)
            if data is not None:
                self.focus.update_data(data)

        self.fps_lbl.setText(f"FPS: {snapshot.fps:.1f}")
        self.latency_lbl.setText(f"Latency: {snapshot.latency_ms:.0f} ms")

    def on_camera_status(self, status: str):
        self.camera_lbl.setText(f"Camera: {status}")
        if status == "Connected":
            self.camera_lbl.setStyleSheet("color:#37c759; padding:0 8px;")
        elif status.startswith("Reconnecting"):
            self.camera_lbl.setStyleSheet("color:#ffcc33; padding:0 8px;")
        else:
            self.camera_lbl.setStyleSheet("color:#ff453a; padding:0 8px;")

    def on_error(self, msg: str):
        self.statusBar().showMessage(f"⚠ {msg}", 6000)
        print(f"[VideoThread] {msg}", file=sys.stderr)

    def on_student_clicked(self, name: str):
        self.enter_focus_mode(name)

    # ============================================================
    # Mode switching (Q6 — 75/25 ↔ 25/75)
    # ============================================================

    def enter_focus_mode(self, name: str):
        if name not in self._student_names_alphabetical():
            # Allow click on someone who's just been detected; check snapshot.
            if not (self._latest_snapshot and name in self._latest_snapshot.students):
                return
        self._current_student = name
        self.focus.set_student(name)
        if self._latest_snapshot is not None:
            data = self._latest_snapshot.students.get(name)
            if data is not None:
                self.focus.update_data(data)
        self.stack.setCurrentIndex(1)

        self.splitter.setStretchFactor(0, FOCUS_LAYOUT_FOCUS_STRETCH[0])
        self.splitter.setStretchFactor(1, FOCUS_LAYOUT_FOCUS_STRETCH[1])
        total = max(sum(self.splitter.sizes()), 800)
        new_left = max(total // 4, 250)
        self.splitter.setSizes([new_left, total - new_left])

        self.video.set_mini_mode(True)
        self.statusBar().showMessage(f"Focus: {name}  —  ESC pour revenir", 3000)

    def exit_focus_mode(self):
        if self.stack.currentIndex() != 1:
            return
        self.stack.setCurrentIndex(0)
        self._current_student = None

        self.splitter.setStretchFactor(0, FOCUS_LAYOUT_NORMAL_STRETCH[0])
        self.splitter.setStretchFactor(1, FOCUS_LAYOUT_NORMAL_STRETCH[1])
        total = max(sum(self.splitter.sizes()), 800)
        new_right = max(total // 4, 250)
        self.splitter.setSizes([total - new_right, new_right])

        self.video.set_mini_mode(False)

    # ============================================================
    # Navigation + Export
    # ============================================================

    def _student_names_alphabetical(self):
        if self._latest_snapshot is None:
            return []
        return sorted(self._latest_snapshot.students.keys())

    def on_navigate(self, direction: int):
        """Q9: alphabetical."""
        if self.stack.currentIndex() != 1 or self._current_student is None:
            return
        names = self._student_names_alphabetical()
        if not names:
            return
        try:
            idx = names.index(self._current_student)
        except ValueError:
            idx = 0
        new_name = names[(idx + direction) % len(names)]
        self.enter_focus_mode(new_name)

    def on_export(self, kind: str):
        if self.stack.currentIndex() != 1 or self._current_student is None:
            self.statusBar().showMessage(
                "Ouvre d'abord le panel d'un étudiant pour l'exporter.", 4000,
            )
            return
        try:
            QT_REPORTS_DIR.mkdir(parents=True, exist_ok=True)
        except Exception as e:
            self.statusBar().showMessage(f"Cannot create export dir: {e}", 4000)
            return

        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        safe = _safe_name(self._current_student)

        ok = False
        path: Optional[Path] = None
        if kind == "png":
            path = QT_REPORTS_DIR / f"focus_{safe}_{ts}.png"
            ok = export_focus_report_png(self.focus, path)
        elif kind == "pdf":
            data: Optional[StudentFocusData] = (
                self._latest_snapshot.students.get(self._current_student)
                if self._latest_snapshot else None
            )
            path = QT_REPORTS_DIR / f"focus_{safe}_{ts}.pdf"
            ok = export_focus_report_pdf(self.focus, data, path)
        else:
            self.statusBar().showMessage(f"Unknown export kind: {kind}", 3000)
            return

        if ok and path is not None:
            self.statusBar().showMessage(f"✅ Exporté : {path}", 6000)
        else:
            self.statusBar().showMessage("❌ Export failed", 4000)

    # ============================================================
    # Shutdown
    # ============================================================

    def closeEvent(self, event):
        self.stop_video()
        try:
            self.finalize_requested.emit()
        except Exception:
            pass
        event.accept()
