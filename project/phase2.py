#!/usr/bin/env python3
"""
Phase 2 entry point — Qt UI, single CLASSROOM camera (concentration analysis).

Replaces the legacy `main_concentration.py` (Tier-4 Flask) and the transitional
`main_concentration_qt.py`. 100% local UI: no web server, no paid API.

Boot sequence:
    1. QApplication + global QSS stylesheet
    2. Splash screen
    3. Heavy init: Database, ConcentrationDB, FaceRecognizer (loads encodings),
       SessionManager (creates or joins a session), ConcentrationTracker
    4. MainWindow.show() — VideoThread starts, frames flow
    5. On window close: flush pending data, save summaries, detect anomalies, close DBs

Shortcuts (in the main window):
    F11      Toggle fullscreen
    ESC      Leave fullscreen, then leave focus mode
    ↑ / ↓    Navigate students (alphabetical)
    E        Export current focus panel to PNG
    Ctrl+Q   Clean quit
"""

from __future__ import annotations

import sys
import warnings
warnings.filterwarnings("ignore", category=UserWarning)

from pathlib import Path

# ---------------------------- Path / stdio setup ----------------------------

PROJECT_ROOT = Path(__file__).parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except (AttributeError, Exception):
    pass


def _bootstrap_app():
    """Build QApplication + apply global stylesheet + app icon. Idempotent."""
    from PyQt6.QtCore import Qt
    from PyQt6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication(sys.argv)

    from config.concentration_settings import QT_STYLESHEET_PATH
    if QT_STYLESHEET_PATH.exists():
        try:
            app.setStyleSheet(QT_STYLESHEET_PATH.read_text(encoding="utf-8"))
        except Exception as e:
            print(f"⚠ Could not load stylesheet: {e}", file=sys.stderr)

    try:
        from ui.qt_icon import make_app_icon
        app.setWindowIcon(make_app_icon())
    except Exception as e:
        print(f"⚠ Could not set app icon: {e}", file=sys.stderr)

    # HiDPI behaviour — round to nearest int for predictability
    try:
        QApplication.setHighDpiScaleFactorRoundingPolicy(
            Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
        )
    except Exception:
        pass
    return app


def _make_splash():
    from ui.qt_splash import make_splash
    return make_splash("Intelligent Academic Supervision System",
                       "Module : Concentration · CLASSROOM camera · attention scoring")


def _splash_msg(splash, msg, app):
    from ui.qt_splash import splash_msg
    splash_msg(splash, msg, app)


# --------------------------- Init helpers ----------------------------------

def _init_session(db, splash, app):
    """
    Qt flow for Phase 2 startup.
    Returns (session_id, enseignant_id, enseignant_name) or (None, None, None) on cancel.

    Two paths :
      - JOIN  : paste an existing Phase 1 session_id, prompt prof + password
      - NEW   : full module + prof + password flow
    """
    from core.session_manager import SessionManager
    from ui.qt_session_dialogs import (
        choose_phase2_entry, prompt_existing_session_id, prompt_prof_password,
        choose_session_type, choose_module_required, resolve_session_id,
    )

    splash.hide(); app.processEvents()

    choice = choose_phase2_entry()
    if choice is None:
        splash.show(); app.processEvents()
        return None, None, None

    if choice == "join":
        sid = prompt_existing_session_id()
        if not sid:
            splash.show(); app.processEvents()
            return None, None, None
        # Auth required even for join — prof + password
        eid, ename = prompt_prof_password(db)
        splash.show(); app.processEvents()
        if eid is None:
            return None, None, None
        return sid, eid, ename

    # choice == "new" — full Cours/Examen + sous-module + prof + password flow
    session_type = choose_session_type()
    if session_type is None:
        splash.show(); app.processEvents()
        return None, None, None
    module_id, seance_number, eid, ename, sous_module_id, filiere_id = \
        choose_module_required(db, session_type)
    if sous_module_id is None:
        splash.show(); app.processEvents()
        return None, None, None
    sid_override = resolve_session_id(
        db, session_type, module_id, seance_number,
        sous_module_id=sous_module_id,
    )
    if sid_override is None:
        splash.show(); app.processEvents()
        return None, None, None

    splash.show(); app.processEvents()
    sm = SessionManager(db)
    sid = sm.start_session(session_type, module_id, seance_number,
                            session_id_override=sid_override,
                            sous_module_id=sous_module_id)
    return sid, eid, ename


def _finalize_session(tracker, conc_db, db, session_id, logger) -> None:
    """Flush + save summaries + detect anomalies. Mirrors the legacy logic."""
    print("\n📊 Finalizing concentration session…")
    snapshots = tracker.flush_pending_snapshots()
    events = tracker.flush_pending_events()
    if snapshots:
        conc_db.save_attention_snapshots(snapshots)
    if events:
        conc_db.save_attention_events(events)
        for ev in events:
            try:
                logger.log_info(
                    "ATTN_EVENT",
                    f"{ev.event_type.value} severity={ev.severity.value}",
                )
            except Exception:
                pass

    summaries = tracker.generate_summaries()
    if summaries:
        conc_db.save_engagement_summaries(summaries)
        print(f"  ✅ {len(summaries)} engagement summaries saved")
        for s in summaries:
            print(f"    {s.student_name}: avg={s.average_attention:.0f}%, "
                  f"time={s.total_measurement_time}s")

    try:
        attendance = conc_db.get_attendance_statuses(session_id)
        anomalies = tracker.detect_anomalies(attendance)
        if anomalies:
            conc_db.save_concentration_anomalies(anomalies)
            print(f"  ⚠ {len(anomalies)} anomalies detected")
        else:
            print("  ✅ No anomalies")
    except Exception as e:
        print(f"  ⚠ Anomaly detection skipped: {e}")

    try:
        stats = conc_db.get_session_concentration_stats(session_id)
        if stats and stats.get("total_measurements"):
            print(f"\n  Students:     {stats['total_students']}")
            print(f"  Measurements: {stats['total_measurements']}")
            print(f"  Class avg:    {stats['class_avg_attention']:.1f}%")
    except Exception:
        pass

    try:
        conc_db.close()
    except Exception:
        pass
    print("👋 Session finalized\n")


# ----------------------------- Main ----------------------------------------

def main() -> int:
    app = _bootstrap_app()
    splash = _make_splash()
    splash.show()
    _splash_msg(splash, "Loading…", app)

    # ── Heavy imports + init under splash ──
    _splash_msg(splash, "Initialising database…", app)
    from config.settings import DATABASE_FILE, LOGS_DIR
    from data.database import Database
    from data.concentration_db import ConcentrationDB
    db = Database(DATABASE_FILE)
    conc_db = ConcentrationDB(DATABASE_FILE)

    _splash_msg(splash, "Loading face encodings…", app)
    from core.face_recognition import FaceRecognizer
    recognizer = FaceRecognizer()
    students = recognizer.get_student_list()
    if not students:
        splash.close()
        print("❌ No students loaded. Add face images to data/known_faces/<name>/")
        return 1
    print(f"  ✅ {len(students)} students loaded")

    _splash_msg(splash, "Configuring tracker…", app)
    from config.concentration_settings import (
        CONCENTRATION_CAMERA_SOURCE, CONCENTRATION_CAMERA_FPS,
        CONC_PROCESS_EVERY_N_FRAMES, print_concentration_config,
    )
    print_concentration_config()
    from core.concentration_tracker import ConcentrationTracker
    estimated_fps = CONCENTRATION_CAMERA_FPS / max(CONC_PROCESS_EVERY_N_FRAMES, 1)
    session_id, ens_id, ens_name = _init_session(db, splash, app)
    if session_id is None:
        splash.close()
        print("👋 Démarrage annulé.")
        return 0
    tracker = ConcentrationTracker(session_id, actual_fps=estimated_fps)
    tracker.start_session()
    print(f"  ✅ Session: {session_id}")
    if ens_name:
        print(f"  ✅ Professeur : {ens_name} ({ens_id})")

    _splash_msg(splash, "Building UI…", app)
    from core.secure_logger import SecureLogger
    from ui.qt_main_window import MainWindow
    logger = SecureLogger(LOGS_DIR)
    window = MainWindow(
        camera_source=CONCENTRATION_CAMERA_SOURCE,
        session_id=session_id,
        tracker=tracker,
        recognizer=recognizer,
        db=db,
    )
    # Memorize the auth so the Validation dialog later skips re-asking the password
    if ens_name:
        window._authed_prof_name = ens_name

    splash.finish(window)
    window.show()
    window.start_video()

    rc = app.exec()

    # Window has closed — finalize.
    _finalize_session(tracker, conc_db, db, session_id, logger)
    return rc


if __name__ == "__main__":
    sys.exit(main())
