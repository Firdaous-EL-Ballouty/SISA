"""
Phase 1 Qt: dashboard panel (right side in normal mode).

Composition (top → bottom) :
  * Title       — "Attendance Dashboard"
  * Counters    — Total / Présent / Late / Absent / Anomalies
  * Per-student list (scroll) — colored status pill + first entry time
  * Recent events log         — read-only, monospace, ENTRY / EXIT lines
  * Unknowns counter + Review button
  * Action row  — [Q]uick / [F]orce / [S]afe / [R]econnect

Single update entry point : update_state(students, attendance_summary, events).
Click on a student row → emit student_clicked(name).
"""

from __future__ import annotations

from datetime import datetime
from typing import Dict, List, Optional

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea, QSizePolicy,
    QTextEdit, QVBoxLayout, QWidget,
)

import sys
from pathlib import Path
project_root = Path(__file__).parent.parent
if str(project_root) not in sys.path:
    sys.path.insert(0, str(project_root))

from data.models import AttendanceStatus


# Colors keyed by AttendanceStatus value
_STATUS_COLORS = {
    AttendanceStatus.PRESENT.value:    "#37c759",  # green
    AttendanceStatus.LATE.value:       "#ffcc33",  # yellow
    AttendanceStatus.ABSENT.value:     "#ff453a",  # red
    AttendanceStatus.PARTIAL_S1.value: "#5da9ff",  # blue
    AttendanceStatus.PARTIAL_S2.value: "#5da9ff",
    AttendanceStatus.LEFT_EARLY.value: "#ff8a3d",  # orange
}
_DEFAULT_COLOR = "#888888"


def _status_color(status: str) -> str:
    return _STATUS_COLORS.get(status, _DEFAULT_COLOR)


class StudentRow(QWidget):
    """One row : ● status_pill   Student name   first_entry_time"""

    clicked = pyqtSignal(str)

    def __init__(self, student_name: str, parent=None):
        super().__init__(parent)
        self.student_name = student_name
        self.setFixedHeight(30)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 2, 8, 2)
        layout.setSpacing(8)

        self.status_dot = QLabel("●")
        self.status_dot.setMinimumWidth(12)
        self.status_dot.setStyleSheet(f"color:{_DEFAULT_COLOR}; font-size:14px;")

        self.name_label = QLabel(student_name)
        self.name_label.setMinimumWidth(140)
        self.name_label.setStyleSheet("color:#cccccc; font-size:12px;")

        self.time_label = QLabel("—")
        self.time_label.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        self.time_label.setMinimumWidth(80)
        self.time_label.setStyleSheet("color:#999; font-size:11px;")

        layout.addWidget(self.status_dot)
        layout.addWidget(self.name_label, 1)
        layout.addWidget(self.time_label)

    def update_status(self, status: str, first_entry: Optional[str]):
        self.status_dot.setStyleSheet(
            f"color:{_status_color(status)}; font-size:14px;"
        )
        self.time_label.setText(first_entry or "—")

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(self.student_name)
        super().mousePressEvent(event)


class Phase1Dashboard(QWidget):
    """Phase 1 right-panel dashboard. Receives state via update_state()."""

    student_clicked = pyqtSignal(str)
    quick_exit_requested = pyqtSignal()
    force_validate_requested = pyqtSignal()
    safe_stop_requested = pyqtSignal()
    reconnect_requested = pyqtSignal()
    review_unknowns_requested = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)

        self._student_rows: Dict[str, StudentRow] = {}
        self._events: List[str] = []     # capped log lines

        root = QVBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(10)

        title = QLabel("Attendance Dashboard")
        title.setStyleSheet("font-size:18px; font-weight:600; color:#e6e6e6;")
        root.addWidget(title)

        # Counter cards
        root.addWidget(self._build_counter_row())

        # Per-student section
        per_student_label = QLabel("Per student")
        per_student_label.setStyleSheet("color:#888; font-size:11px; padding-top:4px;")
        root.addWidget(per_student_label)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.bars_container = QWidget()
        self.bars_layout = QVBoxLayout(self.bars_container)
        self.bars_layout.setContentsMargins(0, 0, 0, 0)
        self.bars_layout.setSpacing(1)
        self.bars_layout.addStretch()
        self.scroll.setWidget(self.bars_container)
        root.addWidget(self.scroll, 1)

        # Events log
        events_label = QLabel("Recent events")
        events_label.setStyleSheet("color:#888; font-size:11px;")
        root.addWidget(events_label)

        self.events_text = QTextEdit()
        self.events_text.setReadOnly(True)
        self.events_text.setMaximumHeight(150)
        self.events_text.setStyleSheet(
            "QTextEdit { background:#1a1a1f; border:1px solid #2a2a2f; "
            "border-radius:4px; color:#cccccc; "
            "font-family:'Consolas','Courier New',monospace; font-size:11px; }"
        )
        root.addWidget(self.events_text)

        # Unknowns row
        unk_row = QHBoxLayout()
        self.unknowns_label = QLabel("Unknown faces : 0")
        self.unknowns_label.setStyleSheet("color:#ff8a3d; font-size:11px; font-weight:600;")
        self.review_btn = QPushButton("Review")
        self.review_btn.setMaximumWidth(80)
        self.review_btn.clicked.connect(self.review_unknowns_requested.emit)
        unk_row.addWidget(self.unknowns_label, 1)
        unk_row.addWidget(self.review_btn)
        root.addLayout(unk_row)

        # Action buttons
        actions = QHBoxLayout()
        for label, signal in [
            ("[Q]uick",     self.quick_exit_requested),
            ("[F]orce",     self.force_validate_requested),
            ("[S]afe stop", self.safe_stop_requested),
            ("[R]econnect", self.reconnect_requested),
        ]:
            b = QPushButton(label)
            b.clicked.connect(signal.emit)
            actions.addWidget(b)
        root.addLayout(actions)

    def _build_counter_row(self) -> QFrame:
        card = QFrame()
        card.setStyleSheet(
            "QFrame { background:#1e1e23; border:1px solid #2a2a2f; border-radius:6px; }"
        )
        layout = QHBoxLayout(card)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(6)

        self.count_total = self._make_counter("Total",     "0", "#cccccc")
        self.count_present = self._make_counter("Présent", "0", "#37c759")
        self.count_late = self._make_counter("Late",       "0", "#ffcc33")
        self.count_absent = self._make_counter("Absent",   "0", "#ff453a")
        self.count_anomalies = self._make_counter("Anom.", "0", "#ff8a3d")

        for w in (self.count_total, self.count_present,
                  self.count_late, self.count_absent, self.count_anomalies):
            layout.addWidget(w)
        return card

    @staticmethod
    def _make_counter(label: str, value: str, color: str) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        v.setAlignment(Qt.AlignmentFlag.AlignCenter)

        lbl = QLabel(label)
        lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lbl.setStyleSheet("color:#9aa0a6; font-size:10px; border:none;")

        val = QLabel(value)
        val.setAlignment(Qt.AlignmentFlag.AlignCenter)
        val.setStyleSheet(
            f"color:{color}; font-size:20px; font-weight:700; border:none;"
        )
        val.setProperty("counter_value", True)

        v.addWidget(val)
        v.addWidget(lbl)
        # store handle on the wrapper for easy update
        w.value_label = val
        return w

    # --------------------- public API ---------------------

    def set_student_list(self, students: List[str]):
        """Initialise the per-student rows once. Stable alphabetical order."""
        for name in sorted(students):
            if name in self._student_rows:
                continue
            row = StudentRow(name)
            row.clicked.connect(self.student_clicked.emit)
            self.bars_layout.insertWidget(self.bars_layout.count() - 1, row)
            self._student_rows[name] = row
        self.count_total.value_label.setText(str(len(self._student_rows)))

    def update_attendance(self, attendance: Dict[str, dict]):
        """
        attendance maps student_name → {status: str, first_entry: str|None}.
        Recomputes counters and refreshes each row.
        """
        present = late = absent = 0
        for name, row in self._student_rows.items():
            info = attendance.get(name, {"status": AttendanceStatus.ABSENT.value})
            status = info.get("status", AttendanceStatus.ABSENT.value)
            row.update_status(status, info.get("first_entry"))
            if status == AttendanceStatus.PRESENT.value:
                present += 1
            elif status == AttendanceStatus.LATE.value:
                late += 1
            elif status == AttendanceStatus.ABSENT.value:
                absent += 1

        self.count_present.value_label.setText(str(present))
        self.count_late.value_label.setText(str(late))
        self.count_absent.value_label.setText(str(absent))

    def set_anomalies_count(self, n: int):
        self.count_anomalies.value_label.setText(str(n))

    def set_unknowns_count(self, n: int):
        self.unknowns_label.setText(f"Unknown faces : {n}")

    def add_event(self, zone: str, name: str, confidence: float, ts: datetime):
        """Append one ENTRY/EXIT line to the rolling log."""
        line = (f"{ts.strftime('%H:%M:%S')}  {zone:<5}  "
                f"{name[:18]:<18}  conf={confidence:.2f}")
        self._events.append(line)
        if len(self._events) > 80:
            self._events = self._events[-80:]
        self.events_text.setPlainText("\n".join(reversed(self._events)))
