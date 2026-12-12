# core/session_manager.py
"""
Session management with ENHANCED cross-camera validation - FIXED
✅ FIXED: Improved anomaly detection logic - fewer false positives
✅ FIXED: Context-aware transit time validation
✅ FIXED: Better handling of legitimate quick transits
✅ NEW: Module validation before session creation
"""

import sys
from pathlib import Path
project_root = Path(__file__).parent.parent
if str(project_root) not in sys.path:
    sys.path.insert(0, str(project_root))

from datetime import datetime, timedelta
from typing import Dict, List, Optional

from config.settings import (
    COURSE_SESSION_DURATION, COURSE_PAUSE_DURATION, COURSE_LATE_THRESHOLD,
    EXAM_SESSION_DURATION, EXAM_PAUSE_DURATION, EXAM_LATE_THRESHOLD,
    MIN_TRANSIT_TIME_SECONDS, MAX_TRANSIT_TIME_SECONDS
)
from data.database import Database
from data.models import AttendanceEvent, AttendanceRecord, EventType, AttendanceStatus, ConfidenceLevel


class SessionManager:
    """Manage session lifecycle with intelligent dual camera validation - FIXED"""

    def __init__(self, database: Database):
        self.db = database
        self.session_id = None
        self.session_type = None
        self.start_time = None
        self.s1_end = None
        self.pause_end = None
        self.s2_end = None

        # Current session state
        self.student_states: Dict[str, dict] = {}

        # ✅ FIXED: Improved validation thresholds
        self.instant_detection_threshold = 1.0  # Less than 1 sec = likely detection error
        self.quick_transit_threshold = 3.0      # 1-3 sec = suspicious but check confidence
        self.max_normal_transit = MAX_TRANSIT_TIME_SECONDS  # 5 minutes
        self.min_position_change = 100
        self.min_confidence_for_validation = 0.5

    def start_session(self, session_type: str = "Cours", module_id: str = None,
                       seance_number: int = None,
                       session_id_override: str = None,
                       sous_module_id: str = None) -> str:
        """
        Start new session with type (Cours or Examen).

        Args:
            session_type        : "Cours" or "Examen"
            module_id           : Parent module id (auto-derived from
                                  sous_module_id when only the latter is given).
            seance_number       : 1..N for Cours, attached to the SOUS-MODULE.
                                  Ignored for Examen.
            session_id_override : Caller-supplied final session_id (already
                                  collision-resolved). When provided, it
                                  overrides the smart-id formats below.
            sous_module_id      : NEW (Q3 / Q4 / Q7) — séances are tied to a
                                  sous-module ; module_id is then computed
                                  via the sous-module's FK.

        Returns:
            session_id : Unique session identifier
        """
        # Auto-derive module_id from sous_module_id if needed
        if sous_module_id and not module_id:
            sm = self.db.get_sous_module(sous_module_id)
            if sm:
                module_id = sm.get("module_id")

        if module_id:
            module = self.db.get_module(module_id)
            if not module:
                raise ValueError(
                    f"Invalid module_id: '{module_id}'. "
                    f"Module does not exist in database."
                )
            print(f"✅ Module validated: {module['module_name']} ({module_id})")
        if sous_module_id:
            print(f"✅ Sous-module : {sous_module_id}")

        self.session_type = session_type
        self.start_time = datetime.now()

        if session_type == "Examen":
            session_duration = EXAM_SESSION_DURATION
            pause_duration = EXAM_PAUSE_DURATION
            late_threshold = EXAM_LATE_THRESHOLD
        else:
            session_duration = COURSE_SESSION_DURATION
            pause_duration = COURSE_PAUSE_DURATION
            late_threshold = COURSE_LATE_THRESHOLD

        self.late_threshold = late_threshold

        self.s1_end = self.start_time + session_duration
        self.pause_end = self.s1_end + pause_duration
        self.s2_end = self.pause_end + session_duration

        # Smart session_id — prefer sous_module_id when present (Q1-a) :
        #   Cours_<sous_module_id>_S<N>_<date>
        #   Exam_<sous_module_id>_<datetime>
        # Fallback to module_id for legacy callers.
        if session_id_override:
            self.session_id = session_id_override
        else:
            ts = self.start_time.strftime("%Y%m%d_%H%M")
            day = self.start_time.strftime("%Y%m%d")
            if session_type == "Examen" and sous_module_id:
                self.session_id = f"Exam_{sous_module_id}_{ts}"
            elif session_type == "Cours" and sous_module_id and seance_number:
                self.session_id = f"Cours_{sous_module_id}_S{seance_number}_{day}"
            elif sous_module_id:
                self.session_id = f"{session_type}_{sous_module_id}_{ts}"
            elif session_type == "Examen" and module_id:
                self.session_id = f"Exam_{module_id}_{ts}"
            elif session_type == "Cours" and module_id and seance_number:
                self.session_id = f"Cours_{module_id}_S{seance_number}_{day}"
            elif module_id:
                self.session_id = f"{session_type}_{module_id}_{ts}"
            else:
                self.session_id = f"Session_{ts}"

        print(f"\n🟢 {session_type}: {self.session_id}")
        if module_id:
            print(f"   Module: {module['module_name']}")
            if seance_number:
                print(f"   Séance: {seance_number}/{module['total_seances']}")
        print(f"   S1: {self.start_time.strftime('%H:%M')} - {self.s1_end.strftime('%H:%M')}")

        if pause_duration.total_seconds() > 0:
            print(f"   Pause: {self.s1_end.strftime('%H:%M')} - {self.pause_end.strftime('%H:%M')}")
            print(f"   S2: {self.pause_end.strftime('%H:%M')} - {self.s2_end.strftime('%H:%M')}\n")
        else:
            print(f"   (No pause for {session_type})\n")

        self.db.save_session(
            session_id=self.session_id,
            start_time=self.start_time,
            end_time=self.s2_end,
            kind=session_type,
            statut="En cours",
            module_id=module_id,
            seance_number=seance_number,
            sous_module_id=sous_module_id,
        )

        return self.session_id

    def get_phase(self) -> str:
        """Get current session phase"""
        if not self.session_id:
            return "NO_SESSION"

        now = datetime.now()

        if now < self.s1_end:
            return "SESSION_1"
        elif now < self.pause_end:
            return "PAUSE"
        elif now < self.s2_end:
            return "SESSION_2"
        else:
            return "ENDED"

    def record_event(self, student_name: str, event_type: EventType,
                     confidence: float, confidence_level: ConfidenceLevel,
                     tracker_entry=None, tracker_exit=None):
        """Record entry/exit event with cross-camera validation"""
        if not self.session_id:
            return

        now = datetime.now()
        phase = self.get_phase()

        if phase in ["PAUSE", "ENDED"]:
            return

        # ✅ FIXED: Improved validation with context-aware logic
        validation_result = self._validate_cross_camera_event(
            student_name, event_type, now, confidence,
            tracker_entry, tracker_exit
        )

        if validation_result["action"] == "FLAG":
            print(f"   ⚠️ FLAGGED: {student_name} - {validation_result['reason']}")

            # Log as anomaly but STILL record the event
            self.db.save_anomaly(
                session_id=self.session_id,
                nom=student_name,
                type_anomalie=validation_result.get('anomaly_type', 'Transit suspect'),
                description=validation_result['reason'],
                heure_detection=now.strftime('%H:%M:%S'),
                date_detection=now.strftime('%Y-%m-%d'),
                action_recommandee=validation_result.get('action_recommandee', 
                    "VALIDATION HUMAINE REQUISE - Vérifier si comportement légitime")
            )

        # Init state
        if student_name not in self.student_states:
            self.student_states[student_name] = {
                "in_class": False,
                "first_entry": None,
                "last_exit": None,
                "s1_present": False,
                "s1_time": None,
                "s2_present": False,
                "s2_time": None,
                "left_early": False,
                "low_confidence_count": 0,
                "rapid_transits": 0
            }

        state = self.student_states[student_name]

        if validation_result["action"] == "FLAG":
            state["rapid_transits"] += 1

        # FLAG LOW CONFIDENCE DETECTIONS
        if confidence_level == ConfidenceLevel.LOW:
            state["low_confidence_count"] += 1
            if state["low_confidence_count"] >= 3:
                self._flag_confidence_anomaly(student_name, now)

        # Handle ENTRY event
        if event_type == EventType.ENTRY:
            if not state["in_class"]:
                state["in_class"] = True
                if not state["first_entry"]:
                    state["first_entry"] = now
                    session_start = self.start_time
                    if now > session_start + self.late_threshold:
                        self._flag_late_arrival(student_name, now)

                if phase == "SESSION_1" and not state["s1_present"]:
                    state["s1_present"] = True
                    state["s1_time"] = now.strftime("%H:%M:%S")
                elif phase == "SESSION_2" and not state["s2_present"]:
                    state["s2_present"] = True
                    state["s2_time"] = now.strftime("%H:%M:%S")

        # Handle EXIT event
        elif event_type == EventType.EXIT:
            if state["in_class"]:
                state["in_class"] = False
                state["last_exit"] = now
                if now < self.s2_end:
                    state["left_early"] = True

        # Save event to DB
        event = AttendanceEvent(
            session_id=self.session_id,
            student_name=student_name,
            event_type=event_type,
            timestamp=now,
            confidence=confidence,
            confidence_level=confidence_level
        )
        self.db.save_event(event)

        # ✅ NEW: live upsert into the attendance table so the dashboard can
        # query Présent/Late/Absent in real-time (without waiting for finalize()).
        try:
            self._upsert_live_attendance_row(student_name, state)
        except Exception:
            # never let a DB hiccup kill the event loop
            pass

    def _upsert_live_attendance_row(self, student_name: str, state: dict):
        """
        Insert / update the attendance row for this student so the dashboard
        sees the live status. Called from record_event().
        """
        if not self.session_id or not self.db:
            return
        first_entry_str = (
            state["first_entry"].strftime("%H:%M:%S") if state.get("first_entry") else None
        )
        last_exit_str = (
            state["last_exit"].strftime("%H:%M:%S") if state.get("last_exit") else None
        )
        # Compute provisional status
        if state.get("first_entry") is None:
            statut = "Absent"
        else:
            late = state["first_entry"] > self.start_time + self.late_threshold
            if state.get("left_early"):
                statut = "Sorti avant fin"
            elif late:
                statut = "En retard"
            else:
                statut = "Présent"
        # S1/S2 partials
        if state.get("s1_present") and not state.get("s2_present") and self.session_type == "Cours":
            # S2 not yet, but the session may still be running — keep statut as is for now
            pass

        date_str = self.start_time.strftime("%Y-%m-%d")
        conn = self.db._get_conn()
        try:
            cur = conn.cursor()
            row = cur.execute(
                "SELECT id FROM attendance WHERE session_id=? AND nom=?",
                (self.session_id, student_name),
            ).fetchone()
            if row is None:
                cur.execute(
                    "INSERT INTO attendance "
                    "(session_id, nom, date, heure_entree, heure_sortie, "
                    " session_1, heure_session_1, session_2, heure_session_2, "
                    " statut, sorti_avant_fin) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        self.session_id, student_name, date_str,
                        first_entry_str, last_exit_str,
                        "Oui" if state.get("s1_present") else "Non",
                        state.get("s1_time"),
                        "Oui" if state.get("s2_present") else "Non",
                        state.get("s2_time"),
                        statut,
                        1 if state.get("left_early") else 0,
                    ),
                )
            else:
                cur.execute(
                    "UPDATE attendance SET heure_entree=?, heure_sortie=?, "
                    "session_1=?, heure_session_1=?, session_2=?, heure_session_2=?, "
                    "statut=?, sorti_avant_fin=? "
                    "WHERE session_id=? AND nom=?",
                    (
                        first_entry_str, last_exit_str,
                        "Oui" if state.get("s1_present") else "Non",
                        state.get("s1_time"),
                        "Oui" if state.get("s2_present") else "Non",
                        state.get("s2_time"),
                        statut,
                        1 if state.get("left_early") else 0,
                        self.session_id, student_name,
                    ),
                )
            conn.commit()
        finally:
            conn.close()

    def mark_seen(self, student_name: str, zone: str, now: datetime,
                   confidence: float = 1.0, confidence_level=None):
        """
        Mark a student as 'seen' by the recognizer in real-time.

        Called on EVERY recognized-face frame from a ZoneVideoThread, BEFORE
        the MovementTracker is consulted. The point is to make the dashboard
        truly live : the moment the entry cam matches a known face, the row
        switches to Présent — independently of the cooldown/stability rules
        that protect the formal events table from spam.

        Side effects :
          * Initialises student_states[name] if missing
          * For zone='ENTRY' : sets first_entry, in_class=True, s1/s2 flags,
            late flag, then upserts the attendance row.
          * For zone='EXIT'  : updates last_exit (latest), left_early if
            before s2_end, then upserts the attendance row.
        """
        if not self.session_id:
            return
        phase = self.get_phase()
        if phase in ("PAUSE", "ENDED"):
            return

        if student_name not in self.student_states:
            self.student_states[student_name] = {
                "in_class": False,
                "first_entry": None,
                "last_exit": None,
                "s1_present": False, "s1_time": None,
                "s2_present": False, "s2_time": None,
                "left_early": False,
                "low_confidence_count": 0,
                "rapid_transits": 0,
            }
        state = self.student_states[student_name]

        if zone == "ENTRY":
            if state.get("first_entry") is None:
                state["first_entry"] = now
                state["in_class"] = True
                if phase == "SESSION_1" and not state["s1_present"]:
                    state["s1_present"] = True
                    state["s1_time"] = now.strftime("%H:%M:%S")
                elif phase == "SESSION_2" and not state["s2_present"]:
                    state["s2_present"] = True
                    state["s2_time"] = now.strftime("%H:%M:%S")
                # Late check (only for first-ever ENTRY)
                try:
                    if now > self.start_time + self.late_threshold:
                        self._flag_late_arrival(student_name, now)
                except Exception:
                    pass
        elif zone == "EXIT":
            state["last_exit"] = now
            state["in_class"] = False
            if hasattr(self, "s2_end") and self.s2_end and now < self.s2_end:
                state["left_early"] = True

        # Persist immediately so the dashboard query picks it up
        try:
            self._upsert_live_attendance_row(student_name, state)
        except Exception:
            pass

    def get_live_attendance(self, all_students):
        """
        Live attendance map { student_name: {status, first_entry} } computed
        from in-memory student_states. Lets the dashboard show real-time
        Présent / Late / Absent before finalize() runs.
        """
        out = {}
        for name in all_students:
            state = self.student_states.get(name)
            if state is None or state.get("first_entry") is None:
                out[name] = {"status": "Absent", "first_entry": None}
                continue
            late = state["first_entry"] > self.start_time + self.late_threshold
            if state.get("left_early"):
                status = "Sorti avant fin"
            elif late:
                status = "En retard"
            else:
                status = "Présent"
            out[name] = {
                "status": status,
                "first_entry": state["first_entry"].strftime("%H:%M:%S"),
            }
        return out

    def _validate_cross_camera_event(self, student_name: str, event_type: EventType,
                                     now: datetime, confidence: float,
                                     tracker_entry, tracker_exit) -> dict:
        """
        ✅ FIXED: Enhanced validation with context-aware thresholds
        Reduces false positives while maintaining security
        """
        entry_data = tracker_entry.get_cross_camera_validation_data(student_name) if tracker_entry else None
        exit_data = tracker_exit.get_cross_camera_validation_data(student_name) if tracker_exit else None

        # Case 1: First event for this student - always accept
        if not entry_data and not exit_data:
            return {"action": "ACCEPT", "reason": "First detection"}

        # Case 2: ENTRY after previous ENTRY (re-entry) - acceptable
        if event_type == EventType.ENTRY and entry_data:
            last_entry_time = entry_data["last_event_time"]
            time_since_last = (now - last_entry_time).total_seconds()
            if time_since_last > 60:
                return {"action": "ACCEPT", "reason": "Re-entry after sufficient time"}

        # Case 3: EXIT after ENTRY - validate transit time with context awareness
        if event_type == EventType.EXIT and entry_data:
            if entry_data["last_event_type"] == EventType.ENTRY:
                time_since_entry = (now - entry_data["last_event_time"]).total_seconds()

                # Spatial validation
                if exit_data and "last_position" in exit_data:
                    position_change = abs(exit_data["last_position"] - entry_data["last_position"])
                else:
                    position_change = 999  # Unknown position = assume movement

                # Confidence validation
                avg_confidence = (entry_data["avg_confidence"] + confidence) / 2

                # ✅ FIXED: Context-aware validation
                
                # 1. Instant detection (< 1 second) = likely detection error
                if time_since_entry < self.instant_detection_threshold:
                    return {
                        "action": "FLAG",
                        "anomaly_type": "Détection instantanée",
                        "reason": f"Détection instantanée ({time_since_entry:.1f}s) - Probable erreur de détection",
                        "action_recommandee": "Ignorer si pas de comportement suspect visible"
                    }
                
                # 2. Quick transit (1-3 seconds) - check confidence and context
                elif self.instant_detection_threshold <= time_since_entry < self.quick_transit_threshold:
                    # Only flag if BOTH low confidence AND no movement
                    if avg_confidence < self.min_confidence_for_validation and position_change < self.min_position_change:
                        return {
                            "action": "FLAG",
                            "anomaly_type": "Transit rapide + confiance faible",
                            "reason": f"Transit rapide ({time_since_entry:.1f}s) avec confiance faible ({avg_confidence:.2f}) et mouvement minimal",
                            "action_recommandee": "Vérifier si tentative de fraude ou simple oubli d'objet"
                        }
                    else:
                        # High confidence OR clear movement = probably legitimate (forgot something)
                        return {
                            "action": "ACCEPT",
                            "reason": f"Transit rapide ({time_since_entry:.1f}s) mais confiance acceptable - Probablement oubli d'objet légitime"
                        }
                
                # 3. Unusual long transit (> 5 minutes) - log but don't flag
                elif time_since_entry > self.max_normal_transit:
                    # This is unusual but not necessarily fraud - could be bathroom break, etc.
                    # Log for statistics but don't create anomaly
                    return {
                        "action": "ACCEPT",
                        "reason": f"Transit long ({time_since_entry:.0f}s) - Acceptable (pause possible)"
                    }

        # Case 4: Multiple rapid cycles - only flag if excessive
        if entry_data and exit_data:
            total_events = entry_data.get("total_events", 0) + exit_data.get("total_events", 0)
            # ✅ FIXED: Increased threshold from 4 to 6 to reduce false positives
            if total_events > 6:
                return {
                    "action": "FLAG",
                    "anomaly_type": "Multiples entrées/sorties excessives",
                    "reason": f"Comportement inhabituel: {total_events} événements détectés",
                    "action_recommandee": "VALIDATION REQUISE - Vérifier si fraude ou comportement légitime"
                }

        # Default: Accept
        return {"action": "ACCEPT", "reason": "Validation normale"}

    def _flag_late_arrival(self, student_name: str, arrival_time: datetime):
        """Flag late arrival as anomaly"""
        minutes_late = (arrival_time - self.start_time).total_seconds() / 60

        self.db.save_anomaly(
            session_id=self.session_id,
            nom=student_name,
            type_anomalie="Retard",
            description=f"Arrivée à {arrival_time.strftime('%H:%M:%S')} ({minutes_late:.0f} min de retard)",
            heure_detection=arrival_time.strftime('%H:%M:%S'),
            date_detection=arrival_time.strftime('%Y-%m-%d'),
            action_recommandee="Vérifier justification du retard"
        )

    def _flag_confidence_anomaly(self, student_name: str, detection_time: datetime):
        """Flag repeated low-confidence detections as anomaly"""
        self.db.save_anomaly(
            session_id=self.session_id,
            nom=student_name,
            type_anomalie="Confiance faible répétée",
            description=f"Détection répétée avec confiance faible (≥3 fois)",
            heure_detection=detection_time.strftime('%H:%M:%S'),
            date_detection=detection_time.strftime('%Y-%m-%d'),
            action_recommandee="Vérifier identité - Possible substitution ou mauvaise qualité d'image"
        )

    def finalize(self, all_students: List[str]):
        """Compute final attendance and detect anomalies"""
        if not self.session_id:
            return

        print(f"\n📊 Finalizing session...")

        for student in all_students:
            if student not in self.student_states:
                self.student_states[student] = {
                    "in_class": False,
                    "first_entry": None,
                    "last_exit": None,
                    "s1_present": False,
                    "s1_time": None,
                    "s2_present": False,
                    "s2_time": None,
                    "left_early": False,
                    "rapid_transits": 0
                }

        for name, state in self.student_states.items():
            # ✅ FIXED: Only flag excessive rapid transits (increased threshold)
            if state["rapid_transits"] >= 3:  # Changed from 2 to 3
                self.db.save_anomaly(
                    session_id=self.session_id,
                    nom=name,
                    type_anomalie="Comportement suspect",
                    description=f"Multiples transits rapides détectés ({state['rapid_transits']} fois)",
                    heure_detection=datetime.now().strftime('%H:%M:%S'),
                    date_detection=datetime.now().strftime('%Y-%m-%d'),
                    action_recommandee="VALIDATION HUMAINE - Vérifier si comportement légitime ou tentative de fraude"
                )

            # Determine final status
            if state["s1_present"] and state["s2_present"]:
                status = AttendanceStatus.PRESENT
            elif state["left_early"]:
                status = AttendanceStatus.LEFT_EARLY
            elif state["s1_present"]:
                status = AttendanceStatus.PARTIAL_S1
            elif state["s2_present"]:
                status = AttendanceStatus.PARTIAL_S2
            elif state.get("last_exit") and not state.get("first_entry"):
                # Q9-a : EXIT détecté sans ENTRY → étudiant probablement présent
                # (sinon il ne sortirait pas), on le marque Présent et on lève
                # une anomalie pour validation humaine.
                status = AttendanceStatus.PRESENT
            else:
                status = AttendanceStatus.ABSENT

            record = AttendanceRecord(
                session_id=self.session_id,
                student_name=name,
                date=self.start_time.strftime("%Y-%m-%d"),
                first_entry=state["first_entry"],
                last_exit=state["last_exit"],
                session_1_present=state["s1_present"],
                session_1_time=state["s1_time"],
                session_2_present=state["s2_present"],
                session_2_time=state["s2_time"],
                final_status=status,
                left_early=state["left_early"]
            )
            self.db.save_attendance(record)

            self._detect_anomalies(name, state)

        print(f"✅ {len(self.student_states)} students processed\n")

        conn = self.db._get_conn()
        cursor = conn.cursor()
        cursor.execute('''
            UPDATE sessions
            SET statut = 'Terminée'
            WHERE session_id = ?
        ''', (self.session_id,))
        conn.commit()
        conn.close()

    def _detect_anomalies(self, student_name: str, state: dict):
        """Detect and save anomalies for human validation"""
        date_detection = self.start_time.strftime("%Y-%m-%d")

        events = self.db.get_student_events(self.session_id, student_name)
        entries = [e for e in events if e.event_type == EventType.ENTRY]
        exits = [e for e in events if e.event_type == EventType.EXIT]

        # Exit without entry
        if state["last_exit"] and not state["first_entry"]:
            self.db.save_anomaly(
                session_id=self.session_id,
                nom=student_name,
                type_anomalie="Sortie sans entrée",
                description=f"Sortie détectée à {state['last_exit'].strftime('%H:%M:%S')} sans entrée correspondante",
                heure_detection=state['last_exit'].strftime('%H:%M:%S'),
                date_detection=date_detection,
                action_recommandee="Vérifier présence manuelle - Possiblement présent avant début système"
            )

        # Entry without exit
        if state["first_entry"] and not state["last_exit"]:
            self.db.save_anomaly(
                session_id=self.session_id,
                nom=student_name,
                type_anomalie="Entrée sans sortie",
                description=f"Entrée à {state['first_entry'].strftime('%H:%M:%S')}, sortie automatique générée",
                heure_detection=state['first_entry'].strftime('%H:%M:%S'),
                date_detection=date_detection,
                action_recommandee="Comportement normal - Étudiant resté jusqu'à la fin"
            )

        # Partial presence
        if (state["s1_present"] and not state["s2_present"]) or \
                (not state["s1_present"] and state["s2_present"]):
            session = "Session 1" if state["s1_present"] else "Session 2"
            self.db.save_anomaly(
                session_id=self.session_id,
                nom=student_name,
                type_anomalie="Présence partielle",
                description=f"Présent uniquement en {session}",
                heure_detection=state['first_entry'].strftime('%H:%M:%S') if state['first_entry'] else "",
                date_detection=date_detection,
                action_recommandee="Vérifier si absence justifiée pour l'autre session"
            )

        # Early departure
        if state["left_early"]:
            self.db.save_anomaly(
                session_id=self.session_id,
                nom=student_name,
                type_anomalie="Départ anticipé",
                description=f"Sorti avant la fin (Sortie: {state['last_exit'].strftime('%H:%M:%S')})",
                heure_detection=state['last_exit'].strftime('%H:%M:%S') if state['last_exit'] else "",
                date_detection=date_detection,
                action_recommandee="Vérifier si départ autorisé"
            )
