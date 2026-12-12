"""
Phase 2 Qt: Dashboard widget (right panel in normal mode).

Composition:
  * Title       — "Live Dashboard"
  * Avg card    — class average (big number + bar + Focused/Partial/Low counts)
  * Per-student — scrollable list of StudentProgressBar rows, sorted by score
  * Events log  — read-only mono text, last events, capped height

Single update entry point: update_state(snapshot).
"""

from __future__ import annotations

from typing import Dict

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QProgressBar, QPushButton, QScrollArea,
    QSizePolicy, QTextEdit, QVBoxLayout, QWidget,
)

import sys
from pathlib import Path
project_root = Path(__file__).parent.parent
if str(project_root) not in sys.path:
    sys.path.insert(0, str(project_root))

from data.concentration_models import (
    ClassStateSnapshot, EngagementLevel,
)


def _level_color(level: EngagementLevel) -> str:
    return {
        EngagementLevel.HIGH:   "#37c759",
        EngagementLevel.MEDIUM: "#ffcc33",
        EngagementLevel.LOW:    "#ff8a3d",
        EngagementLevel.NONE:   "#ff453a",
    }.get(level, "#888888")


def _score_color(score: int) -> str:
    if score >= 70:
        return "#37c759"
    if score >= 40:
        return "#ffcc33"
    if score >= 10:
        return "#ff8a3d"
    return "#ff453a"


class StudentProgressBar(QWidget):
    """One row: name + colored progress bar + percent. Click → emit `clicked`."""

    clicked = pyqtSignal()
    compare_requested = pyqtSignal()

    def __init__(self, student_name: str, parent=None):
        super().__init__(parent)
        self.student_name = student_name
        self.setFixedHeight(34)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 4, 8, 4)
        layout.setSpacing(8)

        self.name_label = QLabel(student_name)
        self.name_label.setMinimumWidth(120)
        self.name_label.setMaximumWidth(180)
        self.name_label.setStyleSheet("color:#cccccc; font-size:12px;")

        self.bar = QProgressBar()
        self.bar.setRange(0, 100)
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(14)

        self.percent_label = QLabel("0%")
        self.percent_label.setMinimumWidth(40)
        self.percent_label.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        self.percent_label.setStyleSheet("font-weight:600;")

        layout.addWidget(self.name_label)
        layout.addWidget(self.bar, 1)
        layout.addWidget(self.percent_label)

    def update_score(self, score: int, level: EngagementLevel):
        self.bar.setValue(int(score))
        col = _level_color(level)
        self.bar.setStyleSheet(
            "QProgressBar { background:#1e1e23; border:1px solid #2a2a2f; border-radius:3px; }"
            "QProgressBar::chunk { background:" + col + "; border-radius:3px; }"
        )
        self.percent_label.setText(f"{int(score)}%")
        self.percent_label.setStyleSheet(f"color:{col}; font-weight:600;")

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
                self.compare_requested.emit()
            else:
                self.clicked.emit()
        super().mousePressEvent(event)


class DashboardWidget(QWidget):
    """Live dashboard panel — receives a ClassStateSnapshot per frame."""

    student_clicked = pyqtSignal(str)
    students_compare_requested = pyqtSignal(list)
    quick_exit_requested      = pyqtSignal()
    force_validate_requested  = pyqtSignal()
    safe_stop_requested       = pyqtSignal()
    reconnect_requested       = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)

        self._student_rows: Dict[str, StudentProgressBar] = {}

        root = QVBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(10)

        title = QLabel("Live Dashboard")
        title.setStyleSheet("font-size:18px; font-weight:600; color:#e6e6e6;")
        root.addWidget(title)

        root.addWidget(self._build_avg_card())

        per_student_label = QLabel("Per student")
        per_student_label.setStyleSheet("color:#888; font-size:11px; padding-top:6px;")
        root.addWidget(per_student_label)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.bars_container = QWidget()
        self.bars_layout = QVBoxLayout(self.bars_container)
        self.bars_layout.setContentsMargins(0, 0, 0, 0)
        self.bars_layout.setSpacing(2)
        self.bars_layout.addStretch()
        self.scroll.setWidget(self.bars_container)
        root.addWidget(self.scroll, 1)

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

        # Action buttons (Q / F / S / R) — same set as Phase 1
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

    def _build_avg_card(self) -> QFrame:
        card = QFrame()
        card.setStyleSheet(
            "QFrame { background:#1e1e23; border:1px solid #2a2a2f; border-radius:6px; }"
        )
        layout = QVBoxLayout(card)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(6)

        row = QHBoxLayout()
        label = QLabel("Class average")
        label.setStyleSheet("color:#9aa0a6; font-size:11px; border:none;")
        self.avg_value = QLabel("0%")
        self.avg_value.setStyleSheet(
            "font-size:32px; font-weight:700; color:#e6e6e6; border:none;"
        )
        self.avg_value.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        row.addWidget(label)
        row.addStretch()
        row.addWidget(self.avg_value)
        layout.addLayout(row)

        self.avg_bar = QProgressBar()
        self.avg_bar.setRange(0, 100)
        self.avg_bar.setTextVisible(False)
        self.avg_bar.setFixedHeight(8)
        layout.addWidget(self.avg_bar)

        counts_row = QHBoxLayout()
        counts_row.setSpacing(12)
        self.focused_label = QLabel("● Focused: 0")
        self.partial_label = QLabel("● Partial: 0")
        self.low_label = QLabel("● Low: 0")
        self.focused_label.setStyleSheet("color:#37c759; font-size:11px; border:none;")
        self.partial_label.setStyleSheet("color:#ffcc33; font-size:11px; border:none;")
        self.low_label.setStyleSheet("color:#ff453a; font-size:11px; border:none;")
        counts_row.addWidget(self.focused_label)
        counts_row.addWidget(self.partial_label)
        counts_row.addWidget(self.low_label)
        counts_row.addStretch()
        layout.addLayout(counts_row)

        return card

    # --------------------- public API ---------------------

    def update_state(self, snapshot: ClassStateSnapshot):
        avg = int(snapshot.class_avg)
        self.avg_value.setText(f"{avg}%")
        self.avg_bar.setValue(avg)
        col = _score_color(avg)
        self.avg_bar.setStyleSheet(
            "QProgressBar { background:#16161a; border:none; border-radius:3px; }"
            "QProgressBar::chunk { background:" + col + "; border-radius:3px; }"
        )

        self.focused_label.setText(f"● Focused: {snapshot.focused_count}")
        self.partial_label.setText(f"● Partial: {snapshot.partial_count}")
        self.low_label.setText(f"● Low: {snapshot.low_count}")

        # Sorted by current score desc — but we only ADD/REMOVE rows, never re-sort
        # the live list (avoids flicker). Insert in alphabetical order on first sight
        # so navigation is stable (Q9).
        seen = set()
        for name, data in snapshot.students.items():
            seen.add(name)
            row = self._student_rows.get(name)
            if row is None:
                row = StudentProgressBar(name)
                row.clicked.connect(lambda n=name: self.student_clicked.emit(n))
                row.compare_requested.connect(
                    lambda n=name: self.students_compare_requested.emit([n])
                )
                # Alphabetical insertion (Q9 — stable order)
                idx = 0
                for i in range(self.bars_layout.count() - 1):
                    w = self.bars_layout.itemAt(i).widget()
                    if isinstance(w, StudentProgressBar) and w.student_name < name:
                        idx = i + 1
                    else:
                        break
                self.bars_layout.insertWidget(idx, row)
                self._student_rows[name] = row
            row.update_score(data.current_score, data.current_level)

        for name in list(self._student_rows.keys()):
            if name not in seen:
                row = self._student_rows.pop(name)
                self.bars_layout.removeWidget(row)
                row.deleteLater()

        if snapshot.recent_events:
            lines = []
            for ev in snapshot.recent_events[-12:]:
                tstr = ev.timestamp.strftime("%H:%M:%S") if ev.timestamp else ""
                short = (ev.student_name or "?")[:14]
                etype = ev.event_type.value if ev.event_type else "?"
                line = f"{tstr}  {short:<14}  {etype}"
                if ev.duration:
                    line += f" ({ev.duration}s)"
                lines.append(line)
            self.events_text.setPlainText("\n".join(lines))
        else:
            self.events_text.setPlainText("No events yet.")
