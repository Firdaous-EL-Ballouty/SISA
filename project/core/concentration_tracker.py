"""
Phase 2 v2: Concentration Tracker
FIXES: #2 (dynamic FPS timing), #4 (dual event logs), #8 (phone counter),
       #9 (all_scores), #10 (sustained focus tracking), #18 (time calcs),
       #19 (enum status), SEC-2 (NaN-safe JSON), SEC-4 (detection gap)
"""

import json
import math
import statistics
import time
from collections import defaultdict, deque
from datetime import datetime, timedelta
from typing import Optional, List, Dict, Any, TYPE_CHECKING

if TYPE_CHECKING:
    from data.database import Database

import sys
from pathlib import Path
project_root = Path(__file__).parent.parent
if str(project_root) not in sys.path:
    sys.path.insert(0, str(project_root))

from config.concentration_settings import (
    ATTENTION_RECORD_INTERVAL, DISTRACTION_DURATION_THRESHOLD,
    DROWSINESS_DURATION_THRESHOLD, ATTENTION_DROP_THRESHOLD,
    SUSTAINED_FOCUS_THRESHOLD, ZERO_CONCENTRATION_MINUTES,
    ENGAGEMENT_HIGH_THRESHOLD, ENGAGEMENT_LOW_THRESHOLD,
    SCORE_HISTORY_SIZE, PHONE_DURATION_THRESHOLD,
    DETECTION_GAP_SECONDS, MIN_BLINKS_PER_10MIN
)
from data.concentration_models import (
    StudentConcentrationState, ClassConcentrationState,
    AttentionSnapshot, AttentionEvent, EngagementSummary,
    ConcentrationAnomaly, ConcentrationAnomalyType,
    AttentionEventType, EventSeverity, EngagementLevel,
    HeadPose, EyeMetrics, EyeState, GazeTarget, HeadDirection,
    StudentFocusData, ClassStateSnapshot,
    safe_float
)


HISTORY_DEQUE_MAXLEN = 300                # ~20 minutes @ one sample / 4s
HISTORY_SAMPLE_INTERVAL_SEC = 4.0         # spec — sampling cadence for the focus graph
ENGAGEMENT_CRITICAL_THRESHOLD = 10        # below this → "CRITICAL" band in time_by_level


def _safe_json(d: dict) -> str:
    """SEC-2: Serialize dict to JSON, converting NaN/Inf to null."""
    def _clean(v):
        if isinstance(v, float) and (math.isnan(v) or math.isinf(v)):
            return None
        if isinstance(v, list):
            return [_clean(x) for x in v]
        if isinstance(v, dict):
            return {k: _clean(vv) for k, vv in v.items()}
        return v
    return json.dumps(_clean(d))


class ConcentrationTracker:
    """
    FIX #2: Accepts actual_fps for accurate time calculations.
    FIX #4: Separate UI log and DB flush log.
    """

    def __init__(self, session_id: str, actual_fps: float = 5.0):
        self.session_id = session_id
        self.class_state = ClassConcentrationState(session_id=session_id)
        self._ui_event_log: List[AttentionEvent] = []        # FIX #4: UI display
        self._pending_db_events: List[AttentionEvent] = []    # FIX #4: DB flush
        self._pending_snapshots: List[AttentionSnapshot] = []
        self._session_start: Optional[datetime] = None
        self._secs_per_update: float = 1.0 / max(actual_fps, 0.1)  # FIX #2

        # Qt focus-graph history: sparse time-series, sampled every HISTORY_SAMPLE_INTERVAL_SEC.
        # Q4: kept alongside the existing all_scores / scores_history (do not unify).
        self.history: Dict[str, deque] = defaultdict(lambda: deque(maxlen=HISTORY_DEQUE_MAXLEN))
        self._last_history_sample: Dict[str, float] = defaultdict(float)
        self.HISTORY_SAMPLE_INTERVAL_SEC = HISTORY_SAMPLE_INTERVAL_SEC

    def start_session(self):
        self._session_start = datetime.now()

    def reset_session_clock(self) -> None:
        """
        NC5 fix — reset time references after a long pause (e.g. when Phase 2
        resumes after Phase 3 fraud detection has been running for hours).
        Resets session start and per-student measurement timestamps so that
        time-based calculations (graphs, event elapsed times) stay accurate.
        Call this before unpausing VideoThread after a fraud session ends.
        """
        self._session_start = datetime.now()
        for state in self.class_state.student_states.values():
            state.last_measurement_time  = None
            state.first_measurement_time = None

    def update_fps(self, fps: float):
        """FIX #2: Update timing from actual measured FPS."""
        if fps > 0.1:
            self._secs_per_update = 1.0 / fps

    def get_or_create_state(self, name: str) -> StudentConcentrationState:
        if name not in self.class_state.student_states:
            self.class_state.student_states[name] = StudentConcentrationState(student_name=name)
        return self.class_state.student_states[name]

    def update_student(self, student_name: str, attention_score: int,
                       head_pose: Optional[HeadPose], eye_metrics: Optional[EyeMetrics],
                       engagement_level: EngagementLevel,
                       face_location: Optional[tuple], now: datetime) -> List[AttentionEvent]:

        state = self.get_or_create_state(student_name)
        events: List[AttentionEvent] = []

        # Record first measurement time (FIX #18)
        if state.first_measurement_time is None:
            state.first_measurement_time = now

        state.current_score = attention_score
        state.current_level = engagement_level
        state.current_head_pose = head_pose
        state.current_eye_metrics = eye_metrics
        state.face_location = face_location
        state.last_measurement_time = now

        state.total_measurements += 1
        state.total_score_sum += attention_score
        state.scores_history.append(attention_score)
        if len(state.scores_history) > SCORE_HISTORY_SIZE:
            state.scores_history.pop(0)
        state.all_scores.append(attention_score)  # FIX #9: never truncated

        # Qt focus-graph: sparse sampling, ~1 point per HISTORY_SAMPLE_INTERVAL_SEC.
        # Wall-clock gate so a long replay/test loop doesn't flood the deque, but
        # the stored timestamp is the simulated `now` so the graph stays accurate.
        wall_now = time.time()
        if wall_now - self._last_history_sample[student_name] >= self.HISTORY_SAMPLE_INTERVAL_SEC:
            self.history[student_name].append((now, attention_score))
            self._last_history_sample[student_name] = wall_now

        if head_pose:
            gaze = eye_metrics.gaze_target if eye_metrics else GazeTarget.UNKNOWN
            state.update_histograms(head_pose.direction, gaze)

        if eye_metrics and eye_metrics.blink_detected:
            state.blink_count += 1

        # Event detection
        events.extend(self._detect_drowsiness(state, eye_metrics, now))
        events.extend(self._detect_distraction(state, attention_score, now))
        events.extend(self._detect_phone(state, head_pose, eye_metrics, now))
        events.extend(self._detect_attention_drop(state, attention_score, now))
        events.extend(self._detect_sustained_focus(state, attention_score, now))

        # FIX #4: Store in both logs
        self._ui_event_log.extend(events)
        self._pending_db_events.extend(events)
        if len(self._ui_event_log) > 200:
            self._ui_event_log = self._ui_event_log[-100:]

        # Snapshot for DB
        should_record = (
            state.last_recorded_time is None or
            (now - state.last_recorded_time).total_seconds() >= ATTENTION_RECORD_INTERVAL
        )
        if should_record:
            self._pending_snapshots.append(self._snapshot(
                student_name, attention_score, head_pose, eye_metrics, engagement_level, now
            ))
            state.last_recorded_time = now

        return events

    # ═══════════════════════════════════════
    # EVENT DETECTION
    # ═══════════════════════════════════════

    def _detect_drowsiness(self, state, em: Optional[EyeMetrics], now) -> List[AttentionEvent]:
        events = []
        if em is None:
            return events

        if em.state == EyeState.CLOSED:
            state.consecutive_closed_eyes += 1
        else:
            if state.is_currently_drowsy:
                events.append(AttentionEvent(
                    student_name=state.student_name, session_id=self.session_id,
                    timestamp=now, event_type=AttentionEventType.REFOCUSED,
                    severity=EventSeverity.LOW, details=_safe_json({"from": "drowsy"})
                ))
                state.is_currently_drowsy = False
            state.consecutive_closed_eyes = 0

        # FIX #2: Use actual timing
        dur = state.consecutive_closed_eyes * self._secs_per_update

        if dur >= DROWSINESS_DURATION_THRESHOLD and not state.is_currently_drowsy:
            state.is_currently_drowsy = True
            state.drowsiness_episodes += 1
            sev = EventSeverity.HIGH if dur > DROWSINESS_DURATION_THRESHOLD * 2 else EventSeverity.MEDIUM

            events.append(AttentionEvent(
                student_name=state.student_name, session_id=self.session_id,
                timestamp=now, event_type=AttentionEventType.DROWSY,
                duration=int(dur), severity=sev,
                details=_safe_json({"ear": em.average_ear, "closed_frames": state.consecutive_closed_eyes})
            ))

            if state.current_head_pose and state.current_head_pose.pitch > 35:
                events.append(AttentionEvent(
                    student_name=state.student_name, session_id=self.session_id,
                    timestamp=now, event_type=AttentionEventType.SLEEPING,
                    severity=EventSeverity.CRITICAL,
                    details=_safe_json({"pitch": state.current_head_pose.pitch, "ear": em.average_ear})
                ))
        return events

    def _detect_distraction(self, state, score, now) -> List[AttentionEvent]:
        events = []
        if score < ENGAGEMENT_LOW_THRESHOLD:
            state.consecutive_low_frames += 1
            if state.current_focus_start is not None:
                d = (now - state.current_focus_start).total_seconds()
                if d > 10:
                    state.focus_durations.append(d)
                state.current_focus_start = None
        else:
            if state.is_currently_distracted:
                events.append(AttentionEvent(
                    student_name=state.student_name, session_id=self.session_id,
                    timestamp=now, event_type=AttentionEventType.ATTENTION_RECOVERY,
                    severity=EventSeverity.LOW, details=_safe_json({"score": score})
                ))
                state.is_currently_distracted = False
            state.consecutive_low_frames = 0
            if score >= ENGAGEMENT_HIGH_THRESHOLD and state.current_focus_start is None:
                state.current_focus_start = now

        dur = state.consecutive_low_frames * self._secs_per_update  # FIX #2

        if dur >= DISTRACTION_DURATION_THRESHOLD and not state.is_currently_distracted:
            state.is_currently_distracted = True
            state.distraction_episodes += 1
            events.append(AttentionEvent(
                student_name=state.student_name, session_id=self.session_id,
                timestamp=now, event_type=AttentionEventType.DISTRACTED,
                duration=int(dur), severity=EventSeverity.MEDIUM,
                details=_safe_json({"avg_score": score})
            ))
        return events

    def _detect_phone(self, state, hp, em, now) -> List[AttentionEvent]:
        """FIX #8: Dedicated consecutive phone counter instead of histogram hack."""
        events = []
        if em and em.gaze_target == GazeTarget.PHONE:
            state.consecutive_phone_frames += 1
        else:
            state.consecutive_phone_frames = 0

        phone_dur = state.consecutive_phone_frames * self._secs_per_update
        if phone_dur >= PHONE_DURATION_THRESHOLD:
            # Fire once per threshold crossing
            expected_count = int(phone_dur / PHONE_DURATION_THRESHOLD)
            if expected_count > state.phone_suspicions:
                state.phone_suspicions = expected_count
                events.append(AttentionEvent(
                    student_name=state.student_name, session_id=self.session_id,
                    timestamp=now, event_type=AttentionEventType.PHONE_SUSPECTED,
                    duration=int(phone_dur), severity=EventSeverity.MEDIUM,
                    details=_safe_json({
                        "pitch": hp.pitch if hp else 0,
                        "yaw": hp.yaw if hp else 0
                    })
                ))
        return events

    def _detect_attention_drop(self, state, score, now) -> List[AttentionEvent]:
        events = []
        if len(state.scores_history) < 5:
            return events
        window = state.scores_history[-10:-1] if len(state.scores_history) > 10 else state.scores_history[:-1]
        if not window:
            return events
        avg = statistics.mean(window)
        drop = avg - score
        if drop >= ATTENTION_DROP_THRESHOLD:
            events.append(AttentionEvent(
                student_name=state.student_name, session_id=self.session_id,
                timestamp=now, event_type=AttentionEventType.ATTENTION_DROP,
                severity=EventSeverity.LOW,
                details=_safe_json({"from": round(avg, 1), "to": score, "drop": round(drop, 1)})
            ))
        return events

    def _detect_sustained_focus(self, state, score, now) -> List[AttentionEvent]:
        """FIX #10: Use last_sustained_focus_report instead of modulo."""
        events = []
        if state.current_focus_start is None or score < ENGAGEMENT_HIGH_THRESHOLD:
            return events
        dur = (now - state.current_focus_start).total_seconds()
        if dur >= SUSTAINED_FOCUS_THRESHOLD and dur - state.last_sustained_focus_report >= SUSTAINED_FOCUS_THRESHOLD:
            state.last_sustained_focus_report = dur
            events.append(AttentionEvent(
                student_name=state.student_name, session_id=self.session_id,
                timestamp=now, event_type=AttentionEventType.SUSTAINED_FOCUS,
                duration=int(dur), severity=EventSeverity.LOW,
                details=_safe_json({"avg_score": round(state.running_average, 1)})
            ))
        return events

    # ═══════════════════════════════════════
    # SNAPSHOTS & SUMMARIES
    # ═══════════════════════════════════════

    def _snapshot(self, name, score, hp, em, level, now) -> AttentionSnapshot:
        return AttentionSnapshot(
            student_name=name, session_id=self.session_id, timestamp=now,
            yaw=hp.yaw if hp else 0.0, pitch=hp.pitch if hp else 0.0,
            roll=hp.roll if hp else 0.0,
            head_direction=hp.direction if hp else HeadDirection.FORWARD,
            eye_state=em.state if em else EyeState.UNCERTAIN,
            ear_value=em.average_ear if em else 0.0,
            gaze_target=em.gaze_target if em else GazeTarget.UNKNOWN,
            attention_score=score, engagement_level=level,
            pose_confidence=hp.confidence if hp else 0.0,
            gaze_horizontal=em.gaze_horizontal if em else 0.0,
            gaze_vertical=em.gaze_vertical if em else 0.0
        )

    def flush_pending_snapshots(self) -> List[AttentionSnapshot]:
        out = self._pending_snapshots.copy()
        self._pending_snapshots.clear()
        return out

    def flush_pending_events(self) -> List[AttentionEvent]:
        """FIX #4: Only clears DB queue, not UI log."""
        out = self._pending_db_events.copy()
        self._pending_db_events.clear()
        return out

    def get_recent_events(self, n: int = 10) -> List[AttentionEvent]:
        """FIX #4: Reads from UI log, unaffected by flush."""
        return self._ui_event_log[-n:]

    def generate_summaries(self) -> List[EngagementSummary]:
        """FIX #9, #18: Uses all_scores and actual elapsed time."""
        summaries = []
        now = datetime.now()
        for name, st in self.class_state.student_states.items():
            if st.total_measurements == 0:
                continue

            scores = st.all_scores if st.all_scores else st.scores_history  # FIX #9
            avg = st.running_average
            med = statistics.median(scores) if scores else 0
            std = statistics.stdev(scores) if len(scores) > 1 else 0

            # FIX #18: Actual elapsed time
            if st.first_measurement_time and st.last_measurement_time:
                total_t = int((st.last_measurement_time - st.first_measurement_time).total_seconds())
            else:
                total_t = 0

            n = len(scores)
            if n > 0 and total_t > 0:
                high_t = int(sum(1 for s in scores if s >= ENGAGEMENT_HIGH_THRESHOLD) / n * total_t)
                med_t = int(sum(1 for s in scores if ENGAGEMENT_LOW_THRESHOLD <= s < ENGAGEMENT_HIGH_THRESHOLD) / n * total_t)
                low_t = int(sum(1 for s in scores if s < ENGAGEMENT_LOW_THRESHOLD) / n * total_t)
            else:
                high_t = med_t = low_t = 0

            avg_focus = statistics.mean(st.focus_durations) if st.focus_durations else 0.0

            summaries.append(EngagementSummary(
                student_name=name, session_id=self.session_id,
                average_attention=round(avg, 1), median_attention=round(med, 1),
                min_attention=min(scores) if scores else 0,
                max_attention=max(scores) if scores else 0,
                std_attention=round(std, 1),
                total_measurement_time=total_t, high_attention_time=high_t,
                medium_attention_time=med_t, low_attention_time=low_t,
                distraction_count=st.distraction_episodes,
                focus_duration_avg=round(avg_focus, 1),
                drowsiness_detected=st.drowsiness_episodes > 0,
                phone_suspected_count=st.phone_suspicions,
                total_blinks=st.blink_count,
                dominant_gaze_target=st.get_dominant(st.gaze_histogram, "UNKNOWN"),
                dominant_head_direction=st.get_dominant(st.direction_histogram, "FORWARD"),
                calculated_at=now
            ))
        return summaries

    def detect_anomalies(self, attendance_statuses: Dict[str, str]) -> List[ConcentrationAnomaly]:
        """FIX #19: Uses flexible status matching instead of hardcoded strings."""
        anomalies = []
        now = datetime.now()
        absent_values = {"Absent", "absent", "ABSENT"}
        # Include all "attended at some point" statuses from Phase 1
        present_values = {
            "Présent", "Present", "présent", "present", "PRESENT",
            "Partial_S1", "Partial_S2",  # Attended only one sub-session
            "En retard", "Late", "LATE",  # Late arrival = still present
            "Sorti avant fin"  # Left early = was present
        }

        for name, st in self.class_state.student_states.items():
            if st.total_measurements < 3:
                continue
            status = attendance_statuses.get(name, "Absent")

            # SEC-11: Neutral language in descriptions
            if status in absent_values and st.running_average > 30:
                anomalies.append(ConcentrationAnomaly(
                    session_id=self.session_id, student_name=name,
                    anomaly_type=ConcentrationAnomalyType.CONCENTRATION_WITHOUT_ENTRY,
                    description=(f"Engagement data detected for {name} (avg {st.running_average:.0f}%) "
                                 f"but no entry event was recorded by the attendance system."),
                    detection_time=now.strftime("%H:%M:%S"),
                    detection_date=now.strftime("%Y-%m-%d"),
                    recommended_action="Verify presence and update attendance if confirmed",
                    details=_safe_json({"avg": round(st.running_average, 1), "n": st.total_measurements})
                ))

            # FIX: Check BOTH global avg AND recent window (last 5 min)
            recent_window_size = ZERO_CONCENTRATION_MINUTES * 6
            recent_scores = st.all_scores[-recent_window_size:] if len(st.all_scores) >= recent_window_size else []
            recent_avg = statistics.mean(recent_scores) if recent_scores else st.running_average

            global_low = status in present_values and st.running_average < 10 and st.total_measurements >= recent_window_size
            recent_low = status in present_values and len(recent_scores) >= recent_window_size and recent_avg < 10

            if global_low or recent_low:
                trigger_avg = recent_avg if recent_low else st.running_average
                anomalies.append(ConcentrationAnomaly(
                    session_id=self.session_id, student_name=name,
                    anomaly_type=ConcentrationAnomalyType.PRESENT_ZERO_CONCENTRATION,
                    description=(f"{name} recorded as present but engagement level was very low "
                                 f"({trigger_avg:.0f}% {'recent' if recent_low else 'overall'}). Review recommended."),
                    detection_time=now.strftime("%H:%M:%S"),
                    detection_date=now.strftime("%Y-%m-%d"),
                    recommended_action="Review session data for potential issues",
                    details=_safe_json({"global_avg": round(st.running_average, 1),
                                       "recent_avg": round(recent_avg, 1),
                                       "drowsy": st.drowsiness_episodes, "phone": st.phone_suspicions})
                ))

            if (len(st.scores_history) >= 20 and
                    statistics.stdev(st.scores_history[-20:]) < 1.0 and st.running_average > 95):
                anomalies.append(ConcentrationAnomaly(
                    session_id=self.session_id, student_name=name,
                    anomaly_type=ConcentrationAnomalyType.CONCENTRATION_ANOMALY,
                    description=(f"Unusually constant engagement score for {name} "
                                 f"({st.running_average:.0f}% with minimal variance). "
                                 f"Possible detection issue."),
                    detection_time=now.strftime("%H:%M:%S"),
                    detection_date=now.strftime("%Y-%m-%d"),
                    recommended_action="Check camera angle and face detection quality",
                    details=_safe_json({"avg": round(st.running_average, 1),
                                       "std": round(statistics.stdev(st.scores_history[-20:]), 3)})
                ))

            # SEC-4: Blink rate sanity check (photo detection)
            if st.first_measurement_time and st.last_measurement_time:
                elapsed_min = (st.last_measurement_time - st.first_measurement_time).total_seconds() / 60
                if elapsed_min >= 10 and st.blink_count < MIN_BLINKS_PER_10MIN:
                    anomalies.append(ConcentrationAnomaly(
                        session_id=self.session_id, student_name=name,
                        anomaly_type=ConcentrationAnomalyType.CONCENTRATION_ANOMALY,
                        description=(f"Abnormally low blink rate for {name}: "
                                     f"{st.blink_count} blinks in {elapsed_min:.0f} minutes. "
                                     f"Possible photo or non-live face."),
                        detection_time=now.strftime("%H:%M:%S"),
                        detection_date=now.strftime("%Y-%m-%d"),
                        recommended_action="Verify student is physically present (not a photo)",
                        details=_safe_json({"blinks": st.blink_count, "minutes": round(elapsed_min, 1)})
                    ))

        return anomalies

    @property
    def total_events(self) -> int:
        return len(self._ui_event_log)

    # ═══════════════════════════════════════
    # Qt UI SNAPSHOTS
    # ═══════════════════════════════════════

    def _phase1_info_for(self, db: Optional["Database"], student_name: str) -> Optional[Dict[str, Any]]:
        """Look up Phase 1 attendance for this student. None on any failure."""
        if db is None:
            return None
        try:
            for rec in db.get_session_attendance(self.session_id):
                if rec.student_name != student_name:
                    continue
                entry_time = None
                if rec.first_entry is not None:
                    try:
                        entry_time = rec.first_entry.strftime("%H:%M:%S")
                    except Exception:
                        entry_time = str(rec.first_entry)
                return {
                    "entry_time": entry_time,
                    "status": rec.final_status.value if rec.final_status else None,
                    "source": "db",
                }
        except Exception:
            return None
        return None

    def _time_by_level(self, scores: List[int]) -> Dict[str, float]:
        """Percent of frames in each band: HIGH ≥70, MEDIUM 40–69, LOW 10–39, CRITICAL <10."""
        n = len(scores)
        if n == 0:
            return {"HIGH": 0.0, "MEDIUM": 0.0, "LOW": 0.0, "CRITICAL": 0.0}
        high = med = low = crit = 0
        for s in scores:
            if s >= ENGAGEMENT_HIGH_THRESHOLD:
                high += 1
            elif s >= ENGAGEMENT_LOW_THRESHOLD * 4:    # 40
                med += 1
            elif s >= ENGAGEMENT_CRITICAL_THRESHOLD:
                low += 1
            else:
                crit += 1
        return {
            "HIGH": round(high / n * 100, 1),
            "MEDIUM": round(med / n * 100, 1),
            "LOW": round(low / n * 100, 1),
            "CRITICAL": round(crit / n * 100, 1),
        }

    def get_student_stats(self, student_name: str) -> Dict[str, Any]:
        """
        Compute mean/median/std/min/max + min_time/max_time + time_by_level
        from `history` (the 4s-sampled deque). Cheap (≤300 points) — UI calls
        this at most 1×/sec via QTimer cache (Q8).
        """
        samples = list(self.history.get(student_name, ()))
        if not samples:
            return {
                "mean": 0.0, "median": 0.0, "std": 0.0,
                "min": 0, "max": 0,
                "min_time": None, "max_time": None,
                "time_by_level": {"HIGH": 0.0, "MEDIUM": 0.0, "LOW": 0.0, "CRITICAL": 0.0},
                "n_samples": 0,
            }
        scores = [s for _, s in samples]
        # min_time / max_time: timestamp of the FIRST occurrence of the extremum
        min_v = min(scores)
        max_v = max(scores)
        min_time = next(t for t, s in samples if s == min_v)
        max_time = next(t for t, s in samples if s == max_v)
        return {
            "mean": round(statistics.mean(scores), 1),
            "median": round(statistics.median(scores), 1),
            "std": round(statistics.stdev(scores), 2) if len(scores) > 1 else 0.0,
            "min": min_v,
            "max": max_v,
            "min_time": min_time,
            "max_time": max_time,
            "time_by_level": self._time_by_level(scores),
            "n_samples": len(scores),
        }

    @staticmethod
    def _rank_text(score: int, all_scores: List[int]) -> str:
        """Rank within a class. 'top X%' where X∈{25,50,75,100}."""
        if not all_scores:
            return "—"
        # Strict-greater rank counts students currently above this one.
        higher = sum(1 for s in all_scores if s > score)
        n = len(all_scores)
        pct = (higher + 1) / n * 100
        for bucket in (25, 50, 75):
            if pct <= bucket:
                return f"top {bucket}%"
        return "bottom 25%"

    def get_class_state(self, db: Optional["Database"] = None,
                         fps: float = 0.0, latency_ms: float = 0.0) -> ClassStateSnapshot:
        """
        Build a self-contained snapshot for the UI thread. Heavy work is done here
        so the main thread just blits widgets.
        """
        now = datetime.now()
        scores_now = [
            st.current_score for st in self.class_state.student_states.values()
            if st.total_measurements > 0
        ]
        students_out: Dict[str, StudentFocusData] = {}
        class_avg = self.class_state.class_average

        # Per-student events index — single pass over the UI log
        events_by_student: Dict[str, List[AttentionEvent]] = defaultdict(list)
        for ev in self._ui_event_log:
            events_by_student[ev.student_name].append(ev)

        for name, st in self.class_state.student_states.items():
            stats_full = self.get_student_stats(name)
            time_by_level = stats_full.pop("time_by_level")
            students_out[name] = StudentFocusData(
                name=name,
                current_score=int(st.current_score),
                current_level=st.current_level,
                face_location=st.face_location,
                history=[(t, s) for t, s in self.history.get(name, ())],
                stats=stats_full,
                time_by_level=time_by_level,
                events=events_by_student.get(name, [])[-30:],
                class_avg=round(class_avg, 1),
                rank_text=self._rank_text(int(st.current_score), scores_now),
                phase1_info=self._phase1_info_for(db, name),
                is_currently_visible=st.face_location is not None,
            )

        return ClassStateSnapshot(
            class_avg=round(class_avg, 1),
            students=students_out,
            recent_events=list(self._ui_event_log[-10:]),
            fps=round(fps, 1),
            latency_ms=round(latency_ms, 1),
            timestamp=now,
            focused_count=self.class_state.focused_count,
            partial_count=self.class_state.partial_count,
            low_count=self.class_state.low_count,
            none_count=sum(
                1 for s in self.class_state.student_states.values()
                if s.current_level == EngagementLevel.NONE
            ),
        )
