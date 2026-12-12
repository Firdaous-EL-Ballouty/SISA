#!/usr/bin/env python3
"""
phase2_replay.py — Replay a past Phase 2 concentration session from the DB.

No camera required. Reads `attention_metrics` + `engagement_summary` +
`attention_events` for a chosen session, reconstructs per-student timelines,
and shows them in the same Qt focus widget the live UI uses.

Usage :
    python phase2_replay.py                # picks session via Qt dialog
    python phase2_replay.py SESSION_ID     # specific session
"""

from __future__ import annotations

import sys
import warnings
warnings.filterwarnings("ignore", category=UserWarning)

from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple

PROJECT_ROOT = Path(__file__).parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except (AttributeError, Exception):
    pass


# ─────────────────────── Qt bootstrap (shared) ───────────────────────

def _bootstrap_app():
    from PyQt6.QtCore import Qt
    from PyQt6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication(sys.argv)
    from config.concentration_settings import QT_STYLESHEET_PATH
    if QT_STYLESHEET_PATH.exists():
        try:
            app.setStyleSheet(QT_STYLESHEET_PATH.read_text(encoding="utf-8"))
        except Exception:
            pass
    try:
        from ui.qt_icon import make_app_icon
        app.setWindowIcon(make_app_icon())
    except Exception:
        pass
    try:
        QApplication.setHighDpiScaleFactorRoundingPolicy(
            Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
        )
    except Exception:
        pass
    return app


# ─────────────────────── Session picker dialog ───────────────────────

def _pick_session(db) -> Optional[str]:
    """Show a list of past sessions; user picks one. None on cancel."""
    from PyQt6.QtWidgets import QInputDialog
    conn = db._get_conn()
    rows = conn.execute(
        "SELECT s.session_id, s.date, s.heure_debut, s.type, "
        "       (SELECT COUNT(DISTINCT nom) FROM attention_metrics am "
        "        WHERE am.session_id=s.session_id) AS n_students "
        "FROM sessions s "
        "WHERE EXISTS (SELECT 1 FROM attention_metrics am2 "
        "              WHERE am2.session_id=s.session_id) "
        "ORDER BY s.date DESC, s.heure_debut DESC"
    ).fetchall()
    conn.close()
    if not rows:
        return None
    labels = [
        f"{r[0]}   ({r[3] or 'Cours'} · {r[1]} {r[2]} · {r[4]} étudiants)"
        for r in rows
    ]
    sid_by_label = {labels[i]: rows[i][0] for i in range(len(rows))}
    choice, ok = QInputDialog.getItem(
        None, "Replay une session",
        "Choisis une session passée :", labels, 0, editable=False,
    )
    if not ok:
        return None
    return sid_by_label.get(choice)


# ─────────────────────── Data reconstruction ────────────────────────

def _reconstruct_history(metrics: List[dict]) -> List[Tuple[datetime, int]]:
    """
    metrics rows have `timestamp` (str) and `attention_score` (int).
    Returns the list sorted by timestamp.
    """
    out: List[Tuple[datetime, int]] = []
    for m in metrics:
        ts_raw = m.get("timestamp")
        if not ts_raw:
            continue
        try:
            # Try ISO-like format first; fall back to common variants
            ts = datetime.fromisoformat(ts_raw)
        except Exception:
            try:
                ts = datetime.strptime(ts_raw[:26], "%Y-%m-%d %H:%M:%S.%f")
            except Exception:
                try:
                    ts = datetime.strptime(ts_raw[:19], "%Y-%m-%d %H:%M:%S")
                except Exception:
                    continue
        score = int(m.get("attention_score", 0) or 0)
        out.append((ts, score))
    out.sort(key=lambda t: t[0])
    return out


def _stats_from_history(history: List[Tuple[datetime, int]]) -> Dict:
    """Mirror ConcentrationTracker.get_student_stats for replay."""
    import statistics
    if not history:
        return {
            "mean": 0, "median": 0, "std": 0,
            "min": 0, "max": 0, "min_time": None, "max_time": None,
            "n_samples": 0,
        }
    scores = [s for _, s in history]
    min_v = min(scores)
    max_v = max(scores)
    return {
        "mean": round(statistics.mean(scores), 1),
        "median": round(statistics.median(scores), 1),
        "std": round(statistics.stdev(scores), 2) if len(scores) > 1 else 0.0,
        "min": min_v,
        "max": max_v,
        "min_time": next(t for t, s in history if s == min_v),
        "max_time": next(t for t, s in history if s == max_v),
        "n_samples": len(scores),
    }


def _time_by_level(history: List[Tuple[datetime, int]]) -> Dict[str, float]:
    """% of samples in each band."""
    if not history:
        return {"HIGH": 0.0, "MEDIUM": 0.0, "LOW": 0.0, "CRITICAL": 0.0}
    n = len(history)
    high = med = low = crit = 0
    for _, s in history:
        if s >= 70: high += 1
        elif s >= 40: med += 1
        elif s >= 10: low += 1
        else: crit += 1
    return {
        "HIGH":     round(high / n * 100, 1),
        "MEDIUM":   round(med  / n * 100, 1),
        "LOW":      round(low  / n * 100, 1),
        "CRITICAL": round(crit / n * 100, 1),
    }


def build_focus_data(student_name: str,
                     metrics: List[dict],
                     events: List[dict],
                     all_summaries: List[dict]) -> "StudentFocusData":
    """
    Build a StudentFocusData for one student from raw DB rows.
    """
    from data.concentration_models import (
        AttentionEvent, AttentionEventType, EventSeverity, EngagementLevel,
        StudentFocusData,
    )
    history = _reconstruct_history(
        [m for m in metrics if m.get("nom") == student_name]
    )
    stats = _stats_from_history(history)
    tbl = _time_by_level(history)

    # Map AttentionEvent rows
    student_events: List[AttentionEvent] = []
    for e in events:
        if e.get("nom") != student_name:
            continue
        try:
            ts = datetime.fromisoformat(e["timestamp"])
        except Exception:
            continue
        try:
            etype = AttentionEventType(e.get("event_type", ""))
        except Exception:
            continue
        try:
            sev = EventSeverity(e.get("severity", "LOW"))
        except Exception:
            sev = EventSeverity.LOW
        student_events.append(AttentionEvent(
            student_name=student_name,
            session_id=e.get("session_id", ""),
            timestamp=ts, event_type=etype, severity=sev,
            duration=e.get("duration"),
            details=e.get("details"),
            id=e.get("id"),
        ))

    # Class average from summaries
    if all_summaries:
        class_avg = round(sum(s.get("average_attention", 0)
                              for s in all_summaries) / len(all_summaries), 1)
    else:
        class_avg = 0.0

    # Rank
    rank_text = "—"
    if all_summaries:
        sorted_avgs = sorted(
            (s.get("nom"), s.get("average_attention", 0)) for s in all_summaries
        )
        names_by_score = sorted(all_summaries,
                                key=lambda s: -s.get("average_attention", 0))
        rank = next(
            (i for i, s in enumerate(names_by_score)
             if s.get("nom") == student_name), len(names_by_score))
        pct = (rank + 1) / max(1, len(names_by_score)) * 100
        for bucket in (25, 50, 75):
            if pct <= bucket:
                rank_text = f"top {bucket}%"
                break
        else:
            rank_text = "bottom 25%"

    # Latest level
    last_score = history[-1][1] if history else 0
    if last_score >= 70:
        level = EngagementLevel.HIGH
    elif last_score >= 40:
        level = EngagementLevel.MEDIUM
    elif last_score >= 10:
        level = EngagementLevel.LOW
    else:
        level = EngagementLevel.NONE

    return StudentFocusData(
        name=student_name,
        current_score=last_score,
        current_level=level,
        face_location=None,                # replay = no live frame
        history=history,
        stats=stats,
        time_by_level=tbl,
        events=student_events,
        class_avg=class_avg,
        rank_text=rank_text,
        phase1_info=None,
        is_currently_visible=False,
    )


# ─────────────────────────── Replay window ───────────────────────────

class ReplayWindow:
    """Lightweight wrapper that opens a StudentFocusWidget per student via tabs."""
    def __init__(self, session_id: str, db, conc_db):
        from PyQt6.QtWidgets import (
            QListWidget, QListWidgetItem, QMainWindow, QSplitter, QStatusBar,
            QStackedWidget,
        )
        from PyQt6.QtCore import Qt
        from ui.qt_student_focus_widget import StudentFocusWidget

        self.session_id = session_id
        self.db = db
        self.conc_db = conc_db
        self.metrics = conc_db.get_attention_metrics(session_id)
        self.summaries = conc_db.get_engagement_summaries(session_id)
        self.events = []
        try:
            conn = conc_db._get_conn()
            self.events = [dict(r) for r in conn.execute(
                "SELECT * FROM attention_events WHERE session_id=? ORDER BY timestamp",
                (session_id,)).fetchall()]
            conn.close()
        except Exception:
            pass

        self.students = sorted({m.get("nom") for m in self.metrics if m.get("nom")})

        win = QMainWindow()
        win.setWindowTitle(f"Replay — {session_id}  ({len(self.students)} étudiants)")
        win.resize(1400, 800)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        # Left: student list
        self.list = QListWidget()
        for n in self.students:
            self.list.addItem(QListWidgetItem(n))
        self.list.currentRowChanged.connect(self._on_select)
        self.list.setMaximumWidth(260)
        self.list.setStyleSheet(
            "QListWidget { background:#1a1a1f; border:1px solid #2a2a2f; "
            " color:#cccccc; }"
            "QListWidget::item:selected { background:#2c5fa8; color:#fff; }"
        )
        splitter.addWidget(self.list)

        self.focus = StudentFocusWidget()
        # No live indicator in replay
        self.focus.graph.set_live_indicator(False)
        splitter.addWidget(self.focus)
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 4)
        splitter.setSizes([260, 1100])

        win.setCentralWidget(splitter)

        sb = QStatusBar()
        sb.showMessage(
            f"Replay · session {session_id} · "
            f"{len(self.metrics)} samples · {len(self.events)} events · "
            f"{len(self.summaries)} student summaries"
        )
        win.setStatusBar(sb)

        # Try to set app icon
        try:
            from ui.qt_icon import make_app_icon
            win.setWindowIcon(make_app_icon())
        except Exception:
            pass

        self.win = win
        if self.students:
            self.list.setCurrentRow(0)

    def _on_select(self, row: int):
        if row < 0 or row >= len(self.students):
            return
        name = self.students[row]
        data = build_focus_data(name, self.metrics, self.events, self.summaries)
        self.focus.set_student(name)
        self.focus.update_data(data)
        self.focus._refresh_stats_panel()


# ─────────────────────────────── Main ────────────────────────────────

def main(argv=None) -> int:
    argv = sys.argv if argv is None else argv
    app = _bootstrap_app()

    from config.settings import DATABASE_FILE
    from data.database import Database
    from data.concentration_db import ConcentrationDB
    db = Database(DATABASE_FILE)
    conc_db = ConcentrationDB(DATABASE_FILE)

    sid = argv[1] if len(argv) > 1 else _pick_session(db)
    if not sid:
        print("👋 Aucune session sélectionnée — sortie.")
        return 0

    print(f"📼 Replay session : {sid}")
    rw = ReplayWindow(sid, db, conc_db)
    rw.win.show()
    rc = app.exec()
    try:
        conc_db.close()
    except Exception:
        pass
    return rc


if __name__ == "__main__":
    sys.exit(main())
