"""
Phase 1 Qt: student focus widget (right side in focus mode, 75% width).

When the user clicks an attendance row or face bbox, the right panel switches
to this widget which shows :
  * Header : back button + name + status pill
  * Status group : final status (Présent / Late / Absent / etc.)
  * Timeline group : Session 1 entry/exit + Session 2 entry/exit
  * Counters group : total entries, total exits, avg confidence
  * Recent events list (this student only, last 20 events)
  * Footer : keyboard shortcuts

Single update entry point : set_student_data(name, attendance_record, events).
"""

from __future__ import annotations

from datetime import datetime
from typing import Iterable, List, Optional

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QGridLayout, QGroupBox, QHBoxLayout, QLabel, QListWidget, QListWidgetItem,
    QPushButton, QVBoxLayout, QWidget,
)

import sys
from pathlib import Path
project_root = Path(__file__).parent.parent
if str(project_root) not in sys.path:
    sys.path.insert(0, str(project_root))

from data.models import AttendanceStatus


_STATUS_COLORS = {
    AttendanceStatus.PRESENT.value:    "#37c759",
    AttendanceStatus.LATE.value:       "#ffcc33",
    AttendanceStatus.ABSENT.value:     "#ff453a",
    AttendanceStatus.PARTIAL_S1.value: "#5da9ff",
    AttendanceStatus.PARTIAL_S2.value: "#5da9ff",
    AttendanceStatus.LEFT_EARLY.value: "#ff8a3d",
}


class Phase1FocusWidget(QWidget):
    """Per-student detail panel for Phase 1."""

    exit_requested = pyqtSignal()
    navigate_requested = pyqtSignal(int)        # +1 / -1

    def __init__(self, parent=None):
        super().__init__(parent)
        self._current_student: Optional[str] = None
        self._build()

    def _build(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(10)

        # Header
        header = QHBoxLayout()
        self.back_btn = QPushButton("← Retour")
        self.back_btn.clicked.connect(self.exit_requested.emit)
        self.name_label = QLabel("—")
        self.name_label.setStyleSheet(
            "font-size:20px; font-weight:600; color:#e6e6e6;"
        )
        self.status_pill = QLabel("—")
        self.status_pill.setStyleSheet(
            "color:#888; font-size:12px; font-weight:600; "
            "padding:3px 10px; border-radius:10px; background:#25252c;"
        )
        header.addWidget(self.back_btn)
        header.addSpacing(12)
        header.addWidget(self.name_label, 1)
        header.addWidget(self.status_pill)
        root.addLayout(header)

        # Status group
        root.addWidget(self._build_status_box())

        # Timeline group
        root.addWidget(self._build_timeline_box())

        # Counters group
        root.addWidget(self._build_counters_box())

        # Events list
        events_label = QLabel("Detection events")
        events_label.setStyleSheet("color:#888; font-size:11px;")
        root.addWidget(events_label)
        self.events_list = QListWidget()
        self.events_list.setStyleSheet(
            "QListWidget { background:#1a1a1f; border:1px solid #2a2a2f; "
            "border-radius:4px; color:#cccccc; "
            "font-family:'Consolas','Courier New',monospace; font-size:11px; }"
        )
        root.addWidget(self.events_list, 1)

        footer = QLabel("[ESC] Retour    [↑↓] Autre étudiant")
        footer.setStyleSheet("color:#666; font-size:10px;")
        footer.setAlignment(Qt.AlignmentFlag.AlignCenter)
        root.addWidget(footer)

    def _build_status_box(self) -> QGroupBox:
        box = QGroupBox("Final status")
        layout = QGridLayout(box)
        layout.setHorizontalSpacing(20)

        self.status_value = QLabel("—")
        self.status_value.setStyleSheet("font-size:16px; font-weight:700;")

        self.left_early_label = QLabel("—")
        self.left_early_label.setStyleSheet("font-size:12px;")

        layout.addWidget(QLabel("Status :"), 0, 0)
        layout.addWidget(self.status_value, 0, 1)
        layout.addWidget(QLabel("Left early :"), 0, 2)
        layout.addWidget(self.left_early_label, 0, 3)
        layout.setColumnStretch(1, 1)
        layout.setColumnStretch(3, 1)
        return box

    def _build_timeline_box(self) -> QGroupBox:
        box = QGroupBox("Timeline")
        layout = QGridLayout(box)
        layout.setHorizontalSpacing(20)
        layout.setVerticalSpacing(4)

        self.first_entry_label = QLabel("—")
        self.last_exit_label = QLabel("—")
        self.session1_entry_label = QLabel("—")
        self.session1_time_label = QLabel("—")
        self.session2_entry_label = QLabel("—")
        self.session2_time_label = QLabel("—")

        for w in (self.first_entry_label, self.last_exit_label,
                  self.session1_entry_label, self.session1_time_label,
                  self.session2_entry_label, self.session2_time_label):
            w.setStyleSheet("font-weight:600;")

        layout.addWidget(QLabel("First entry :"), 0, 0)
        layout.addWidget(self.first_entry_label,  0, 1)
        layout.addWidget(QLabel("Last exit :"),   0, 2)
        layout.addWidget(self.last_exit_label,    0, 3)
        layout.addWidget(QLabel("Session 1 :"),   1, 0)
        layout.addWidget(self.session1_entry_label, 1, 1)
        layout.addWidget(QLabel("at"),            1, 2)
        layout.addWidget(self.session1_time_label, 1, 3)
        layout.addWidget(QLabel("Session 2 :"),   2, 0)
        layout.addWidget(self.session2_entry_label, 2, 1)
        layout.addWidget(QLabel("at"),            2, 2)
        layout.addWidget(self.session2_time_label, 2, 3)
        layout.setColumnStretch(1, 1)
        layout.setColumnStretch(3, 1)
        return box

    def _build_counters_box(self) -> QGroupBox:
        box = QGroupBox("Detection counters")
        layout = QGridLayout(box)
        layout.setHorizontalSpacing(20)

        self.entries_count = QLabel("0")
        self.exits_count = QLabel("0")
        self.avg_conf = QLabel("—")

        for w in (self.entries_count, self.exits_count, self.avg_conf):
            w.setStyleSheet("font-size:14px; font-weight:700;")

        layout.addWidget(QLabel("Total entries :"), 0, 0)
        layout.addWidget(self.entries_count,        0, 1)
        layout.addWidget(QLabel("Total exits :"),   0, 2)
        layout.addWidget(self.exits_count,          0, 3)
        layout.addWidget(QLabel("Avg confidence :"),0, 4)
        layout.addWidget(self.avg_conf,             0, 5)
        for c in (1, 3, 5):
            layout.setColumnStretch(c, 1)
        return box

    # --------------------- public API ---------------------

    def set_student_data(
        self,
        name: str,
        attendance: Optional["object"],   # AttendanceRecord-like
        events: Iterable[dict],            # iterable of {time, zone, confidence}
    ):
        """
        attendance : AttendanceRecord with attributes :
            final_status (AttendanceStatus), first_entry, last_exit, left_early,
            session_1_present, session_1_time, session_2_present, session_2_time
        events : list of dicts with keys time/zone/confidence
        """
        self._current_student = name
        self.name_label.setText(name)

        if attendance is None:
            self._set_no_data()
        else:
            status = attendance.final_status.value if attendance.final_status else "—"
            color = _STATUS_COLORS.get(status, "#888")
            self.status_pill.setText(status)
            self.status_pill.setStyleSheet(
                f"color:{color}; font-size:12px; font-weight:600; "
                f"padding:3px 10px; border-radius:10px; background:#25252c;"
            )
            self.status_value.setText(status)
            self.status_value.setStyleSheet(
                f"font-size:16px; font-weight:700; color:{color};"
            )
            self.left_early_label.setText("Yes" if attendance.left_early else "No")
            self.first_entry_label.setText(self._fmt_dt(attendance.first_entry))
            self.last_exit_label.setText(self._fmt_dt(attendance.last_exit))
            self.session1_entry_label.setText("✓" if attendance.session_1_present else "—")
            self.session1_time_label.setText(attendance.session_1_time or "—")
            self.session2_entry_label.setText("✓" if attendance.session_2_present else "—")
            self.session2_time_label.setText(attendance.session_2_time or "—")

        # Events
        events_list = list(events)
        entries = sum(1 for e in events_list if e.get("zone") == "ENTRY")
        exits = sum(1 for e in events_list if e.get("zone") == "EXIT")
        self.entries_count.setText(str(entries))
        self.exits_count.setText(str(exits))
        confs = [e.get("confidence", 0.0) for e in events_list if e.get("confidence")]
        self.avg_conf.setText(f"{sum(confs)/len(confs):.2f}" if confs else "—")

        self.events_list.clear()
        for ev in events_list[-20:]:
            t = ev.get("time", "")
            z = ev.get("zone", "?")
            c = ev.get("confidence")
            line = f"{t}  {z:<5}  conf={c:.2f}" if c is not None else f"{t}  {z}"
            QListWidgetItem(line, self.events_list)

    @staticmethod
    def _fmt_dt(value) -> str:
        if value is None:
            return "—"
        if isinstance(value, datetime):
            return value.strftime("%H:%M:%S")
        return str(value)

    def _set_no_data(self):
        self.status_pill.setText("—")
        self.status_value.setText("—")
        self.left_early_label.setText("—")
        self.first_entry_label.setText("—")
        self.last_exit_label.setText("—")
        self.session1_entry_label.setText("—")
        self.session1_time_label.setText("—")
        self.session2_entry_label.setText("—")
        self.session2_time_label.setText("—")
