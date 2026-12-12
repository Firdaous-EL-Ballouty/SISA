#!/usr/bin/env python3
"""
Phase 3 — Standalone fraud detection entry point.

Usage:
    python phase3.py

Differences from phase1_2.py:
  - No session type prompt (always Examen — selected inside FraudTab)
  - No module/enseignant dialog (selected inside FraudTab's session combo)
  - Own FaceRecognizer instance (not shared with Phase 1/2)
  - Phase 3 dependency check at startup
  - Migration check before window opens

One camera:
    FRAUD   (Phase 3) — FRAUD_CAMERA_URL  (default index 3)

100% local — no Flask, no web, no paid API.
"""

from __future__ import annotations

import sys
import warnings
warnings.filterwarnings("ignore", category=UserWarning)

from pathlib import Path

PROJECT_ROOT = Path(__file__).parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except (AttributeError, Exception):
    pass


# ── Qt bootstrap (mirrors phase1_2.py) ───────────────────────────────────────

def _bootstrap_app():
    from PyQt6.QtCore    import Qt
    from PyQt6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication(sys.argv)

    # Reuse the same dark stylesheet as the rest of SISA
    try:
        from config.concentration_settings import QT_STYLESHEET_PATH
        if QT_STYLESHEET_PATH.exists():
            app.setStyleSheet(QT_STYLESHEET_PATH.read_text(encoding="utf-8"))
    except Exception as exc:
        print(f"⚠  Could not load stylesheet: {exc}", file=sys.stderr)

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


def _make_splash():
    try:
        from ui.qt_splash import make_splash
        return make_splash(
            "Intelligent Academic Supervision System",
            "Détection de Fraude · Phase 3 · 1 caméra"
        )
    except Exception:
        return None


def _splash_msg(splash, msg: str, app) -> None:
    if splash is None:
        print(f"  … {msg}")
        return
    try:
        from ui.qt_splash import splash_msg
        splash_msg(splash, msg, app)
    except Exception:
        print(f"  … {msg}")


def _show_fatal(title: str, msg: str) -> None:
    """Show a modal error dialog then exit."""
    try:
        from PyQt6.QtWidgets import QMessageBox
        QMessageBox.critical(None, title, msg)
    except Exception:
        print(f"\n❌  {title}\n{msg}\n", file=sys.stderr)


# ── Main ──────────────────────────────────────────────────────────────────────

def main() -> int:
    app    = _bootstrap_app()
    splash = _make_splash()
    if splash:
        splash.show()

    # ── 1. Dependency check ───────────────────────────────────────────────────
    _splash_msg(splash, "Vérification des dépendances Phase 3…", app)
    from config.settings_phase3 import check_phase3_deps, DATABASE_FILE, FRAUD_CAMERA_SOURCE
    issues = check_phase3_deps()
    if issues:
        if splash:
            splash.close()
        _show_fatal(
            "Dépendances Phase 3 manquantes",
            "Impossible de démarrer — dépendances manquantes :\n\n"
            + "\n\n".join(f"• {i}" for i in issues)
            + "\n\nInstallez les dépendances avec :\n"
            "  pip install -r requirements_phase3.txt\n\n"
            "Puis reconfigurez via :\n"
            "  run_system.py → [8] Entraîner les modèles Phase 3"
        )
        print("\n❌  Phase 3 dependency check failed:")
        for i in issues:
            print(f"   • {i.splitlines()[0]}")
        return 1
    print("  ✅ Phase 3 dependencies OK")

    # ── 2. Database init + migration check ────────────────────────────────────
    _splash_msg(splash, "Initialisation de la base de données…", app)
    from data.database import Database
    db = Database(DATABASE_FILE)

    # Verify fraud_events table exists (NC11 fix)
    conn  = db._get_conn()
    table = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='fraud_events'"
    ).fetchone()
    conn.close()

    if not table:
        if splash:
            splash.close()
        _show_fatal(
            "Migration requise",
            "La table 'fraud_events' n'existe pas encore.\n\n"
            "Lancez d'abord la migration :\n"
            "  run_system.py → [6] Migration"
        )
        print("❌  fraud_events table missing — run migration first.")
        return 1
    print(f"  ✅ Database: {DATABASE_FILE.name}")

    # ── 3. Load face recognition encodings (standalone: own instance) ─────────
    _splash_msg(splash, "Chargement des encodages de visages…", app)
    try:
        from core.face_recognition import FaceRecognizer
        recognizer = FaceRecognizer()
        students   = recognizer.get_student_list()
    except Exception as exc:
        if splash:
            splash.close()
        _show_fatal(
            "Erreur reconnaissance faciale",
            f"Impossible de charger les encodages de visages :\n{exc}\n\n"
            "Vérifiez que data/known_faces/ contient des images."
        )
        return 1

    if not students:
        if splash:
            splash.close()
        _show_fatal(
            "Aucun étudiant",
            "Aucun étudiant n'a été trouvé dans data/known_faces/.\n\n"
            "Ajoutez des images avant de démarrer la détection de fraude."
        )
        return 1
    print(f"  ✅ {len(students)} étudiants chargés")

    # Register any new students in DB
    for s in students:
        try:
            db.add_student(s)
        except Exception:
            pass

    # ── 4. Session creation dialog (always Examen, never Cours) ─────────────
    _splash_msg(splash, "Sélection du sous-module d'examen…", app)
    if splash:
        splash.hide()
    app.processEvents()

    from ui.qt_session_dialogs import choose_module_required, resolve_session_id
    result = choose_module_required(db, "Examen")
    module_id, seance_number, ens_id, ens_name, sous_module_id, filiere_id = result

    if splash:
        splash.show()
    app.processEvents()

    if sous_module_id is None:
        if splash:
            splash.close()
        print("👋 Annulé — sous-module requis pour démarrer l'examen.")
        return 0

    print(f"  ✅ Enseignant   : {ens_name} ({ens_id})")
    print(f"  ✅ Sous-module  : {sous_module_id} (module {module_id})")

    # Resolve session ID (handles collision if session already exists)
    if splash:
        splash.hide()
    app.processEvents()

    sid_override = resolve_session_id(
        db, "Examen", module_id, seance_number,
        sous_module_id=sous_module_id
    )

    if splash:
        splash.show()
    app.processEvents()

    if sid_override is None:
        if splash:
            splash.close()
        print("👋 Annulé.")
        return 0

    # Create the session in DB
    _splash_msg(splash, "Création de la session d'examen…", app)
    from core.session_manager import SessionManager
    session_mgr = SessionManager(db)
    try:
        session_id = session_mgr.start_session(
            "Examen", module_id, seance_number,
            session_id_override=sid_override,
            sous_module_id=sous_module_id,
        )
    except Exception as exc:
        if splash:
            splash.close()
        _show_fatal(
            "Erreur création session",
            f"Impossible de créer la session d'examen :\n{exc}"
        )
        return 1
    print(f"  ✅ Session créée : {session_id}")

    # ── 5. Build UI ───────────────────────────────────────────────────────────
    _splash_msg(splash, "Création de l'interface Phase 3…", app)
    from ui.qt_phase3_window import Phase3MainWindow

    window = Phase3MainWindow(
        db=db,
        recognizer=recognizer,
        session_id=session_id,
        session_type="Examen",
    )

    if splash:
        splash.finish(window)
    window.show()
    window.start_video()

    print(f"\n  📹 Caméra fraude : index {FRAUD_CAMERA_SOURCE}")
    print(f"  👥 Étudiants     : {len(students)}")
    print(f"  📂 Base de données : {DATABASE_FILE}")
    print(f"  🎓 Session       : {session_id}")
    print("\n  Cliquez ▶ Démarrer pour lancer la détection.\n")

    rc = app.exec()

    # ── 5. Cleanup ────────────────────────────────────────────────────────────
    try:
        window.handle_shutdown()
    except Exception:
        pass

    print("\n👋 Phase 3 — session terminée\n")
    return rc


if __name__ == "__main__":
    sys.exit(main())
