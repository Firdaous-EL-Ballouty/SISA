#!/usr/bin/env python3
"""
Phase 1 entry point — Qt UI, two cameras (ENTRY + EXIT).

Replaces the legacy single-camera split-screen `main.py.legacy_split`. Layout
matches Phase 2's Qt rebuild: bootstrap QApplication, apply global QSS,
splash, CLI prompt for session type/module, then show the main window.

Architecture rules:
  * No web (no Flask, no localhost server) — pure Qt + cv2 capture.
  * No paid APIs — face_recognition + dlib + OpenCV (all open source / local).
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


# ----------------------------- Qt bootstrap --------------------------------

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
                       "Module : Présence · ENTRY + EXIT cameras")


def _splash_msg(splash, msg, app):
    from ui.qt_splash import splash_msg
    splash_msg(splash, msg, app)


# ----------------------------- CLI prompts ---------------------------------

def _prompt_session_type(splash, app) -> "str | None":
    """Qt dialog. Returns 'Cours', 'Examen', or None on cancel."""
    from ui.qt_session_dialogs import choose_session_type
    splash.hide()
    app.processEvents()
    choice = choose_session_type()
    splash.show()
    app.processEvents()
    return choice


def _prompt_module_link(db, splash, app, session_type: str = "Cours"):
    """
    Qt dialog. Module + Professeur REQUIRED. Séance hidden when session_type=='Examen'.
    Returns (module_id, seance_number, enseignant_id, enseignant_name).
    """
    from ui.qt_session_dialogs import choose_module_required
    splash.hide()
    app.processEvents()
    result = choose_module_required(db, session_type)
    splash.show()
    app.processEvents()
    return result


def _resolve_collision(db, session_type, module_id, seance_number, splash, app,
                        sous_module_id=None):
    """Compute session_id; if collision, prompt overwrite/new/cancel."""
    from ui.qt_session_dialogs import resolve_session_id
    splash.hide()
    app.processEvents()
    sid = resolve_session_id(db, session_type, module_id, seance_number,
                              sous_module_id=sous_module_id)
    splash.show()
    app.processEvents()
    return sid


# ------------------------------- Main --------------------------------------

def main() -> int:
    app = _bootstrap_app()
    splash = _make_splash()
    splash.show()
    _splash_msg(splash, "Loading…", app)

    # Imports under splash
    _splash_msg(splash, "Initialising database…", app)
    from config.settings import (
        DATABASE_FILE, LOGS_DIR,
        DATA_RETENTION_DAYS, AUTO_CLEANUP_ON_STARTUP,
    )
    from data.database import Database
    from data.export import ExportManager
    db = Database(DATABASE_FILE)
    exporter = ExportManager(db)

    if AUTO_CLEANUP_ON_STARTUP:
        try:
            result = db.cleanup_old_data(DATA_RETENTION_DAYS)
            n = result.get("deleted", {}).get("sessions", 0) if result else 0
            if n:
                print(f"  🧹 Cleaned up {n} old sessions")
        except Exception as e:
            print(f"  ⚠ Cleanup skipped: {e}")

    _splash_msg(splash, "Loading face encodings…", app)
    from core.face_recognition import FaceRecognizer
    from core.secure_logger import SecureLogger
    logger = SecureLogger(LOGS_DIR)
    recognizer = FaceRecognizer()
    students = recognizer.get_student_list()
    if not students:
        splash.close()
        print("❌ No students loaded. Add face images to data/known_faces/<name>/")
        return 1
    for s in students:
        try:
            db.add_student(s)
        except Exception:
            pass
    print(f"  ✅ {len(students)} students loaded")

    # CLI prompts (under splash)
    session_type = _prompt_session_type(splash, app)
    if session_type is None:
        splash.close()
        print("👋 Cancelled by user.")
        return 0
    module_id, seance_number, ens_id, ens_name, sous_module_id, filiere_id = \
        _prompt_module_link(db, splash, app, session_type)
    if sous_module_id is None:
        splash.close()
        print("👋 Sous-module + Professeur requis — annulé.")
        return 0
    print(f"  ✅ Professeur : {ens_name} ({ens_id})")
    print(f"  ✅ Sous-module : {sous_module_id} (module {module_id})")

    sid_override = _resolve_collision(
        db, session_type, module_id, seance_number, splash, app,
        sous_module_id=sous_module_id,
    )
    if sid_override is None:
        splash.close()
        print("👋 Cancelled at collision prompt.")
        return 0

    _splash_msg(splash, "Starting session…", app)
    from core.session_manager import SessionManager
    session_mgr = SessionManager(db)
    try:
        session_id = session_mgr.start_session(
            session_type, module_id, seance_number,
            session_id_override=sid_override,
            sous_module_id=sous_module_id,
        )
    except Exception as e:
        splash.close()
        print(f"❌ Could not start session: {e}")
        return 1
    logger.log_session_start(session_id, session_type)
    print(f"  ✅ Session: {session_id} ({session_type})")

    _splash_msg(splash, "Building UI…", app)
    from ui.qt_phase1_window import Phase1MainWindow
    window = Phase1MainWindow(
        db=db,
        recognizer=recognizer,
        session_mgr=session_mgr,
        session_id=session_id,
        students=students,
        exporter=exporter,
    )
    # Memorize the auth so Review/Validation skips re-asking
    if ens_name:
        window._authed_prof_name = ens_name

    splash.finish(window)
    window.show()
    window.start_video()

    rc = app.exec()

    # Graceful finalize on close (idempotent if user already used Quick/Force/Safe)
    try:
        session_mgr.finalize(students)
    except Exception:
        pass
    try:
        records = db.get_session_attendance(session_id)
        present = sum(1 for r in records if r.final_status and
                      r.final_status.value == "Présent")
        logger.log_session_end(session_id, len(students), present)
    except Exception:
        pass

    print(f"\n📂 Database : {DATABASE_FILE}")
    print("👋 Phase 1 ended\n")
    return rc


if __name__ == "__main__":
    sys.exit(main())
