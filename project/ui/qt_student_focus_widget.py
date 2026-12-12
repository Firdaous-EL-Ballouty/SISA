"""
Phase 2 Qt: Student focus panel (right side in focus mode, 75% width).

Sections (top → bottom):
  1. Header                — back button + name + LIVE indicator
  2. Graph                 — ConcentrationGraphWidget, 220–280 px tall
  3. Stats group           — current/mean/median/std/min/max (with min/max times)
  4. Time-by-level group   — 4 colored progress bars (HIGH / MEDIUM / LOW / CRITICAL)
  5. Recent events list    — last 15 of this student's events
  6. Context group         — diff vs class avg + rank + Phase 1 entry/status
  7. Action buttons        — Export PNG / Export PDF
  8. Footer shortcuts

Key contracts:
  * Q7 — when face is lost (>2s), show overlay; do NOT clear stats.
  * Q8 — heavy stats refresh runs in a 1 Hz QTimer, not in update_data().
  * Q9 — navigation order is alphabetical (driven by parent window).
"""

from __future__ import annotations

from datetime import datetime
from typing import Dict, Optional

from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtWidgets import (
    QGridLayout, QGroupBox, QHBoxLayout, QLabel, QListWidget, QListWidgetItem,
    QProgressBar, QPushButton, QVBoxLayout, QWidget,
)

import sys
from pathlib import Path
project_root = Path(__file__).parent.parent
if str(project_root) not in sys.path:
    sys.path.insert(0, str(project_root))

from data.concentration_models import StudentFocusData
from ui.qt_concentration_graph import ConcentrationGraphWidget


_LEVEL_COLORS = {
    "HIGH":     "#37c759",
    "MEDIUM":   "#ffcc33",
    "LOW":      "#ff8a3d",
    "CRITICAL": "#ff453a",
}


def _score_style(score: int) -> str:
    if score >= 70:
        return "color:#37c759; font-weight:700;"
    if score >= 40:
        return "color:#ffcc33; font-weight:700;"
    if score >= 10:
        return "color:#ff8a3d; font-weight:700;"
    return "color:#ff453a; font-weight:700;"


class StudentFocusWidget(QWidget):
    exit_requested = pyqtSignal()
    navigate_requested = pyqtSignal(int)        # +1 / -1
    export_requested = pyqtSignal(str)          # 'png' | 'pdf'

    FACE_LOST_GRACE_SEC = 2.0

    def __init__(self, parent=None):
        super().__init__(parent)
        self._current_student: Optional[str] = None
        self._latest_data: Optional[StudentFocusData] = None
        self._face_lost_since: Optional[datetime] = None
        self._build()

        # Q8 — stats panel refresh capped at 1 Hz
        self._stats_timer = QTimer(self)
        self._stats_timer.setInterval(1000)
        self._stats_timer.timeout.connect(self._refresh_stats_panel)
        self._stats_timer.start()

        # Live label pulse
        self._live_blink = False
        self._live_timer = QTimer(self)
        self._live_timer.setInterval(700)
        self._live_timer.timeout.connect(self._toggle_live_label)
        self._live_timer.start()

    # --------------------- build ---------------------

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
        self.live_label = QLabel("● LIVE")
        self.live_label.setStyleSheet(
            "color:#37c759; font-size:11px; font-weight:600;"
        )
        header.addWidget(self.back_btn)
        header.addSpacing(12)
        header.addWidget(self.name_label, 1)
        header.addWidget(self.live_label)
        root.addLayout(header)

        # Graph
        self.graph = ConcentrationGraphWidget()
        self.graph.setMaximumHeight(280)
        self.graph.set_live_indicator(True)
        root.addWidget(self.graph)

        # Face-lost overlay (Q7) — sits below graph
        self.face_lost_label = QLabel("⚠ Visage non détecté — valeurs figées")
        self.face_lost_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.face_lost_label.setStyleSheet(
            "QLabel { background:#7a3a00; color:#ffd9a8; padding:6px;"
            " border-radius:4px; font-size:11px; font-weight:600; }"
        )
        self.face_lost_label.setVisible(False)
        root.addWidget(self.face_lost_label)

        # Groups
        root.addWidget(self._build_stats_box())
        root.addWidget(self._build_time_box())

        # Events list
        events_label = QLabel("Événements récents")
        events_label.setStyleSheet("color:#888; font-size:11px;")
        root.addWidget(events_label)
        self.events_list = QListWidget()
        self.events_list.setMaximumHeight(120)
        root.addWidget(self.events_list)

        root.addWidget(self._build_context_box())

        # Action buttons
        actions = QHBoxLayout()
        self.png_btn = QPushButton("🖼  Exporter PNG")
        self.pdf_btn = QPushButton("📄  Exporter PDF")
        self.png_btn.clicked.connect(lambda: self.export_requested.emit("png"))
        self.pdf_btn.clicked.connect(lambda: self.export_requested.emit("pdf"))
        actions.addWidget(self.png_btn)
        actions.addWidget(self.pdf_btn)
        actions.addStretch()
        root.addLayout(actions)

        footer = QLabel("[ESC] Retour    [↑↓] Autre étudiant    [E] Exporter")
        footer.setStyleSheet("color:#666; font-size:10px;")
        footer.setAlignment(Qt.AlignmentFlag.AlignCenter)
        root.addWidget(footer)

    def _build_stats_box(self) -> QGroupBox:
        box = QGroupBox("Statistiques (échantillonnage 4s)")
        grid = QGridLayout(box)
        grid.setColumnStretch(1, 1)
        grid.setColumnStretch(3, 1)
        grid.setHorizontalSpacing(20)
        grid.setVerticalSpacing(4)

        self.stat_labels: Dict[str, QLabel] = {}
        rows = [
            ("current", "Score actuel"),
            ("mean",    "Moyenne"),
            ("median",  "Médiane"),
            ("std",     "Écart-type"),
            ("min",     "Min"),
            ("max",     "Max"),
        ]
        for i, (key, label) in enumerate(rows):
            r, c = divmod(i, 2)
            grid.addWidget(QLabel(label + " :"), r, c * 2)
            v = QLabel("—")
            v.setStyleSheet("font-weight:600;")
            grid.addWidget(v, r, c * 2 + 1)
            self.stat_labels[key] = v
        return box

    def _build_time_box(self) -> QGroupBox:
        box = QGroupBox("Temps par niveau")
        layout = QVBoxLayout(box)
        layout.setSpacing(4)

        self.time_bars: Dict[str, QProgressBar] = {}
        self.time_labels: Dict[str, QLabel] = {}
        for level in ("HIGH", "MEDIUM", "LOW", "CRITICAL"):
            row = QHBoxLayout()
            color = _LEVEL_COLORS[level]
            name = QLabel(level)
            name.setMinimumWidth(80)
            name.setStyleSheet(
                f"color:{color}; font-weight:600; font-size:11px; border:none;"
            )
            bar = QProgressBar()
            bar.setRange(0, 100)
            bar.setTextVisible(False)
            bar.setFixedHeight(12)
            bar.setStyleSheet(
                "QProgressBar { background:#1a1a1f; border:none; border-radius:2px; }"
                "QProgressBar::chunk { background:" + color + "; border-radius:2px; }"
            )
            pct = QLabel("0%")
            pct.setMinimumWidth(50)
            pct.setAlignment(
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
            )
            pct.setStyleSheet("font-size:11px; border:none;")
            row.addWidget(name)
            row.addWidget(bar, 1)
            row.addWidget(pct)
            layout.addLayout(row)
            self.time_bars[level] = bar
            self.time_labels[level] = pct
        return box

    def _build_context_box(self) -> QGroupBox:
        box = QGroupBox("Contexte (Classe + Phase 1)")
        layout = QGridLayout(box)
        layout.setHorizontalSpacing(20)
        layout.setVerticalSpacing(4)

        self.diff_label = QLabel("—")
        self.rank_label = QLabel("—")
        self.entry_label = QLabel("—")
        self.status_label = QLabel("—")

        layout.addWidget(QLabel("Diff vs moyenne :"), 0, 0)
        layout.addWidget(self.diff_label, 0, 1)
        layout.addWidget(QLabel("Rang :"), 0, 2)
        layout.addWidget(self.rank_label, 0, 3)
        layout.addWidget(QLabel("Entrée (P1) :"), 1, 0)
        layout.addWidget(self.entry_label, 1, 1)
        layout.addWidget(QLabel("Statut (P1) :"), 1, 2)
        layout.addWidget(self.status_label, 1, 3)
        return box

    # --------------------- public API ---------------------

    def set_student(self, name: str):
        self._current_student = name
        self.name_label.setText(name)
        self.face_lost_label.setVisible(False)
        self._face_lost_since = None
        self.events_list.clear()
        # clear graph; new data arrives shortly via update_data
        self.graph.update_data([])

    def update_data(self, data: StudentFocusData):
        self._latest_data = data
        self.name_label.setText(data.name)

        self.graph.update_data(data.history)
        self.graph.set_live_indicator(data.is_currently_visible)

        now = datetime.now()
        if not data.is_currently_visible:
            if self._face_lost_since is None:
                self._face_lost_since = now
            elif (now - self._face_lost_since).total_seconds() >= self.FACE_LOST_GRACE_SEC:
                self.face_lost_label.setVisible(True)
        else:
            self._face_lost_since = None
            self.face_lost_label.setVisible(False)

        self._refresh_events()

    def show_face_lost_overlay(self, lost: bool):
        self.face_lost_label.setVisible(bool(lost))

    # --------------------- internals ---------------------

    def _toggle_live_label(self):
        self._live_blink = not self._live_blink
        d = self._latest_data
        if d is not None and d.is_currently_visible:
            self.live_label.setText("● LIVE" if self._live_blink else "○ LIVE")
            self.live_label.setStyleSheet(
                "color:#37c759; font-size:11px; font-weight:600;"
            )
        else:
            self.live_label.setText("○ —")
            self.live_label.setStyleSheet(
                "color:#666; font-size:11px; font-weight:600;"
            )

    def _refresh_stats_panel(self):
        d = self._latest_data
        if d is None:
            return

        s = d.stats
        self.stat_labels["current"].setText(f"{d.current_score}%")
        self.stat_labels["current"].setStyleSheet(_score_style(d.current_score))

        if s.get("n_samples", 0) > 0:
            self.stat_labels["mean"].setText(f"{s['mean']}%")
            self.stat_labels["median"].setText(f"{s['median']}%")
            self.stat_labels["std"].setText(f"{s['std']}")
            mintxt = f"{s['min']}%"
            if s.get("min_time"):
                mintxt += f" @ {s['min_time'].strftime('%H:%M:%S')}"
            self.stat_labels["min"].setText(mintxt)
            maxtxt = f"{s['max']}%"
            if s.get("max_time"):
                maxtxt += f" @ {s['max_time'].strftime('%H:%M:%S')}"
            self.stat_labels["max"].setText(maxtxt)
        else:
            for k in ("mean", "median", "std", "min", "max"):
                self.stat_labels[k].setText("—")

        for level, bar in self.time_bars.items():
            pct = float(d.time_by_level.get(level, 0.0) or 0.0)
            bar.setValue(int(round(pct)))
            self.time_labels[level].setText(f"{pct:.1f}%")

        diff = d.current_score - d.class_avg
        sign = "+" if diff >= 0 else ""
        self.diff_label.setText(f"{sign}{diff:.0f} pts")
        self.diff_label.setStyleSheet(
            "color:#37c759; font-weight:600;" if diff >= 0
            else "color:#ff8a3d; font-weight:600;"
        )
        self.rank_label.setText(d.rank_text or "—")

        if d.phase1_info:
            self.entry_label.setText(d.phase1_info.get("entry_time") or "—")
            self.status_label.setText(d.phase1_info.get("status") or "—")
        else:
            self.entry_label.setText("—")
            self.status_label.setText("—")

    def _refresh_events(self):
        d = self._latest_data
        if d is None:
            return
        self.events_list.clear()
        for ev in (d.events or [])[-15:]:
            tstr = ev.timestamp.strftime("%H:%M:%S") if ev.timestamp else ""
            etype = ev.event_type.value if ev.event_type else "?"
            sev = ev.severity.value if ev.severity else ""
            line = f"{tstr}  [{sev}]  {etype}"
            if ev.duration:
                line += f" ({ev.duration}s)"
            QListWidgetItem(line, self.events_list)
