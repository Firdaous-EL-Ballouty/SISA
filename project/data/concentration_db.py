"""
Phase 2 v2: Concentration Database
FIXES: #11 (MAX(id) not timestamp), #20 (microsecond timestamps),
       SEC-1 (name sanitization), SEC-3 (WAL + retry), SEC-10 (audit trail),
       PERF-3 (persistent connection)
"""

import sqlite3
import json
import time as _time
from datetime import datetime
from typing import List, Optional, Dict
from pathlib import Path

import sys
project_root = Path(__file__).parent.parent
if str(project_root) not in sys.path:
    sys.path.insert(0, str(project_root))

from data.concentration_models import (
    AttentionSnapshot, AttentionEvent, EngagementSummary,
    ConcentrationAnomaly, ConcentrationAnomalyType
)

# SEC-1: Import sanitizer if available
try:
    from security.validators import sanitize_student_name
except ImportError:
    def sanitize_student_name(name: str) -> str:
        """Fallback: basic sanitization."""
        import re
        name = name.strip()
        if not re.match(r'^[\w\s\-\.]+$', name):
            raise ValueError(f"Invalid student name: {name}")
        return name[:100]


def _ts(dt: datetime) -> str:
    """FIX #20: Timestamp with fractional seconds for uniqueness."""
    return dt.strftime("%Y-%m-%d %H:%M:%S.") + f"{dt.microsecond:06d}"


def _retry_execute(conn, sql, params=None, max_retries=5):
    """SEC-3: Retry on SQLITE_BUSY with exponential backoff."""
    for attempt in range(max_retries):
        try:
            if params:
                return conn.execute(sql, params)
            return conn.execute(sql)
        except sqlite3.OperationalError as e:
            if "locked" in str(e).lower() or "busy" in str(e).lower():
                if attempt < max_retries - 1:
                    _time.sleep(0.1 * (2 ** attempt))
                    continue
            raise


class ConcentrationDB:
    """
    PERF-3: Persistent connection for session lifetime.
    SEC-3: WAL mode enabled for concurrent Phase 1 + Phase 2 access.
    """

    def __init__(self, db_path: Path):
        self.db_path = Path(db_path)
        self._conn: Optional[sqlite3.Connection] = None

    def _get_conn(self) -> sqlite3.Connection:
        """PERF-3: Reuse connection."""
        if self._conn is None:
            self._conn = sqlite3.connect(str(self.db_path), timeout=10)
            self._conn.row_factory = sqlite3.Row
            self._conn.execute("PRAGMA foreign_keys = ON")
            self._conn.execute("PRAGMA journal_mode = WAL")  # SEC-3
            self._conn.execute("PRAGMA busy_timeout = 5000")  # SEC-3
        return self._conn

    def close(self):
        if self._conn:
            self._conn.close()
            self._conn = None

    # ═══════════════════════════════════════
    # ATTENTION METRICS
    # ═══════════════════════════════════════

    def save_attention_snapshots(self, snapshots: List[AttentionSnapshot]):
        if not snapshots:
            return
        conn = self._get_conn()
        try:
            conn.executemany('''
                INSERT INTO attention_metrics (
                    nom, session_id, timestamp, yaw, pitch, roll,
                    attention_score, eye_state, head_direction, gaze_target,
                    ear_value, gaze_horizontal, gaze_vertical,
                    pose_confidence, engagement_level
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            ''', [
                (sanitize_student_name(s.student_name), s.session_id, _ts(s.timestamp),
                 s.yaw, s.pitch, s.roll, s.attention_score,
                 s.eye_state.value, s.head_direction.value, s.gaze_target.value,
                 s.ear_value, s.gaze_horizontal, s.gaze_vertical,
                 s.pose_confidence, s.engagement_level.value)
                for s in snapshots
            ])
            conn.commit()
        except sqlite3.Error as e:
            print(f"⚠️ Error saving snapshots: {e}")
            conn.rollback()

    def get_attention_metrics(self, session_id: str, student_name: Optional[str] = None) -> List[dict]:
        conn = self._get_conn()
        if student_name:
            cur = conn.execute(
                'SELECT * FROM attention_metrics WHERE session_id=? AND nom=? ORDER BY timestamp',
                (session_id, student_name))
        else:
            cur = conn.execute(
                'SELECT * FROM attention_metrics WHERE session_id=? ORDER BY nom, timestamp',
                (session_id,))
        return [dict(r) for r in cur.fetchall()]

    def get_latest_attention(self, session_id: str) -> Dict[str, dict]:
        """FIX #11: Use MAX(id) instead of MAX(timestamp) to avoid ties."""
        conn = self._get_conn()
        cur = conn.execute('''
            SELECT am.* FROM attention_metrics am
            INNER JOIN (
                SELECT nom, MAX(id) as max_id FROM attention_metrics
                WHERE session_id=? GROUP BY nom
            ) latest ON am.id = latest.max_id
        ''', (session_id,))
        return {r['nom']: dict(r) for r in cur.fetchall()}

    # ═══════════════════════════════════════
    # EVENTS
    # ═══════════════════════════════════════

    def save_attention_events(self, events: List[AttentionEvent]):
        if not events:
            return
        conn = self._get_conn()
        try:
            conn.executemany('''
                INSERT INTO attention_events (nom, session_id, timestamp, event_type, duration, severity, details)
                VALUES (?,?,?,?,?,?,?)
            ''', [
                (sanitize_student_name(e.student_name), e.session_id, _ts(e.timestamp),
                 e.event_type.value, e.duration, e.severity.value, e.details)
                for e in events
            ])
            conn.commit()
        except sqlite3.Error as e:
            print(f"⚠️ Error saving events: {e}")
            conn.rollback()

    def get_attention_events(self, session_id: str, student_name: Optional[str] = None) -> List[dict]:
        conn = self._get_conn()
        q = "SELECT * FROM attention_events WHERE session_id=?"
        p = [session_id]
        if student_name:
            q += " AND nom=?"
            p.append(student_name)
        q += " ORDER BY timestamp DESC"
        return [dict(r) for r in conn.execute(q, p).fetchall()]

    # ═══════════════════════════════════════
    # ENGAGEMENT SUMMARIES
    # ═══════════════════════════════════════

    def save_engagement_summaries(self, summaries: List[EngagementSummary]):
        if not summaries:
            return
        conn = self._get_conn()
        try:
            for s in summaries:
                conn.execute('''
                    INSERT INTO engagement_summary (
                        nom, session_id, average_attention, median_attention,
                        min_attention, max_attention, std_attention,
                        total_measurement_time, high_attention_time, medium_attention_time,
                        low_attention_time, distraction_count, focus_duration_avg,
                        drowsiness_detected, phone_suspected_count, total_blinks,
                        dominant_gaze_target, dominant_head_direction, calculated_at
                    ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                    ON CONFLICT(nom, session_id) DO UPDATE SET
                        average_attention=excluded.average_attention,
                        median_attention=excluded.median_attention,
                        min_attention=excluded.min_attention, max_attention=excluded.max_attention,
                        std_attention=excluded.std_attention,
                        total_measurement_time=excluded.total_measurement_time,
                        high_attention_time=excluded.high_attention_time,
                        medium_attention_time=excluded.medium_attention_time,
                        low_attention_time=excluded.low_attention_time,
                        distraction_count=excluded.distraction_count,
                        focus_duration_avg=excluded.focus_duration_avg,
                        drowsiness_detected=excluded.drowsiness_detected,
                        phone_suspected_count=excluded.phone_suspected_count,
                        total_blinks=excluded.total_blinks,
                        dominant_gaze_target=excluded.dominant_gaze_target,
                        dominant_head_direction=excluded.dominant_head_direction,
                        calculated_at=excluded.calculated_at
                ''', (
                    sanitize_student_name(s.student_name), s.session_id,
                    s.average_attention, s.median_attention,
                    s.min_attention, s.max_attention, s.std_attention,
                    s.total_measurement_time, s.high_attention_time,
                    s.medium_attention_time, s.low_attention_time,
                    s.distraction_count, s.focus_duration_avg,
                    1 if s.drowsiness_detected else 0,
                    s.phone_suspected_count, s.total_blinks,
                    s.dominant_gaze_target, s.dominant_head_direction,
                    _ts(s.calculated_at) if s.calculated_at else _ts(datetime.now())
                ))
            conn.commit()
        except sqlite3.Error as e:
            print(f"⚠️ Error saving summaries: {e}")
            conn.rollback()

    def get_engagement_summaries(self, session_id: str) -> List[dict]:
        conn = self._get_conn()
        return [dict(r) for r in conn.execute(
            'SELECT * FROM engagement_summary WHERE session_id=? ORDER BY average_attention DESC',
            (session_id,)).fetchall()]

    # ═══════════════════════════════════════
    # ANOMALIES
    # ═══════════════════════════════════════

    def save_concentration_anomalies(self, anomalies: List[ConcentrationAnomaly]):
        if not anomalies:
            return
        conn = self._get_conn()
        try:
            conn.executemany('''
                INSERT INTO concentration_anomalies (
                    session_id, nom, anomaly_type, description, detection_time,
                    detection_date, recommended_action, details, validation_status
                ) VALUES (?,?,?,?,?,?,?,?,?)
            ''', [
                (a.session_id, sanitize_student_name(a.student_name),
                 a.anomaly_type.value, a.description, a.detection_time,
                 a.detection_date, a.recommended_action, a.details, a.validation_status)
                for a in anomalies
            ])
            conn.commit()
        except sqlite3.Error as e:
            print(f"⚠️ Error saving anomalies: {e}")
            conn.rollback()

    def get_concentration_anomalies(self, session_id: str, status: Optional[str] = None) -> List[dict]:
        conn = self._get_conn()
        q = "SELECT * FROM concentration_anomalies WHERE session_id=?"
        p = [session_id]
        if status:
            q += " AND validation_status=?"
            p.append(status)
        return [dict(r) for r in conn.execute(q + " ORDER BY detection_time DESC", p).fetchall()]

    def validate_concentration_anomaly(self, anomaly_id: int, status: str, comment: str, validator: str):
        conn = self._get_conn()
        conn.execute(
            'UPDATE concentration_anomalies SET validation_status=?, validation_comment=?, validator=?, validation_date=? WHERE id=?',
            (status, comment, validator, _ts(datetime.now()), anomaly_id))
        conn.commit()

    # ═══════════════════════════════════════
    # CROSS-PHASE (SEC-10: audit trail)
    # ═══════════════════════════════════════

    def get_attendance_statuses(self, session_id: str) -> Dict[str, str]:
        conn = self._get_conn()
        try:
            return {r['nom']: r['statut'] for r in
                    conn.execute('SELECT nom, statut FROM attendance WHERE session_id=?', (session_id,))}
        except sqlite3.Error:
            return {}

    def update_attendance_from_concentration(self, session_id: str, student_name: str,
                                              new_status: str, reason: str, validator: str = "Phase2_System"):
        """SEC-10: Full audit trail for cross-phase status changes."""
        conn = self._get_conn()
        try:
            # Get current status for audit
            cur = conn.execute('SELECT statut FROM attendance WHERE session_id=? AND nom=?',
                               (session_id, sanitize_student_name(student_name)))
            row = cur.fetchone()
            old_status = row['statut'] if row else "No record"

            # Log the change as a concentration anomaly with full audit
            conn.execute('''
                INSERT INTO concentration_anomalies (
                    session_id, nom, anomaly_type, description, detection_time,
                    detection_date, recommended_action, details, validation_status, validator, validation_date
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?)
            ''', (
                session_id, sanitize_student_name(student_name),
                "ATTENDANCE_OVERRIDE",
                f"Status changed from '{old_status}' to '{new_status}'. Reason: {reason}",
                datetime.now().strftime("%H:%M:%S"), datetime.now().strftime("%Y-%m-%d"),
                "Automated by Phase 2 concentration data",
                json.dumps({"old_status": old_status, "new_status": new_status,
                            "reason": reason, "validator": validator}),
                "Validé", validator, _ts(datetime.now())
            ))

            if row:
                conn.execute('UPDATE attendance SET statut=?, timestamp_sauvegarde=? WHERE session_id=? AND nom=?',
                             (new_status, _ts(datetime.now()), session_id, sanitize_student_name(student_name)))
            else:
                conn.execute('INSERT INTO attendance (session_id, nom, date, statut, timestamp_sauvegarde) VALUES (?,?,?,?,?)',
                             (session_id, sanitize_student_name(student_name),
                              datetime.now().strftime("%Y-%m-%d"), new_status, _ts(datetime.now())))
            conn.commit()
            print(f"  ✅ Attendance updated: {student_name} → {new_status} (was: {old_status})")
        except sqlite3.Error as e:
            print(f"  ⚠️ Error updating attendance: {e}")
            conn.rollback()

    def get_session_concentration_stats(self, session_id: str) -> dict:
        conn = self._get_conn()
        cur = conn.execute('''
            SELECT COUNT(DISTINCT nom) as total_students, COUNT(*) as total_measurements,
                   AVG(attention_score) as class_avg_attention,
                   SUM(CASE WHEN attention_score >= 70 THEN 1 ELSE 0 END) as high_count,
                   SUM(CASE WHEN attention_score < 40 THEN 1 ELSE 0 END) as low_count,
                   SUM(CASE WHEN gaze_target='PHONE' THEN 1 ELSE 0 END) as phone_count
            FROM attention_metrics WHERE session_id=?
        ''', (session_id,))
        row = cur.fetchone()
        return dict(row) if row else {}
