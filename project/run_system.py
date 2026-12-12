#!/usr/bin/env python3
"""
UNIFIED LAUNCHER — Phase 1 + Phase 2 + Phase 3
═══════════════════════════════════════════════
Runs attendance (Phase 1), concentration (Phase 2), and
fraud detection (Phase 3) in a single tabbed Qt window,
or each phase standalone.

Architecture:
    Phase 1 cameras: CAMERA_ENTRY_URL + CAMERA_EXIT_URL
    Phase 2 camera : CONCENTRATION_CAMERA_URL
    Phase 3 camera : FRAUD_CAMERA_URL  (default index 3)

    All phases share:
      - Same SQLite database (WAL mode, attendance.db)
      - Same known_faces directory + student roster
      - Cross-phase anomaly detection at finalization

Usage:
    [1] Phase 1 alone  (attendance only)
    [2] Phase 2 alone  (concentration only)
    [3] Phase 3 alone  (fraud detection only)
    [4] Phase 1 + 2 + 3 combined (recommended)

Prerequisites:
    - attendance.db initialized
    - Phase 2 + Phase 3 migrations run once
    - Known faces registered in data/known_faces/
    - Cameras configured in .env file
"""

import sys
import os
import subprocess
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).parent
sys.path.insert(0, str(PROJECT_ROOT))

# ✅ FIX: Force UTF-8 stdio on Windows so emoji prints don't crash with UnicodeEncodeError
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except (AttributeError, Exception):
    pass


def check_prerequisites():
    """Verify the system is ready to run."""
    issues = []

    from config.settings import DATABASE_FILE, KNOWN_FACES_DIR
    if not DATABASE_FILE.exists():
        issues.append(f"\u274c Database missing: {DATABASE_FILE}")
        issues.append("   \u2192 python -c \"from data.database import Database; "
                      "from config.settings import DATABASE_FILE; Database(DATABASE_FILE)\"")

    if not KNOWN_FACES_DIR.exists():
        issues.append(f"\u274c Known faces directory missing: {KNOWN_FACES_DIR}")
    else:
        student_dirs = [d for d in KNOWN_FACES_DIR.iterdir() if d.is_dir()]
        if not student_dirs:
            issues.append(f"\u26a0\ufe0f  No students registered in {KNOWN_FACES_DIR}")
            issues.append("   \u2192 Add folders with face images for each student")

    if DATABASE_FILE.exists():
        import sqlite3
        conn   = sqlite3.connect(str(DATABASE_FILE))
        tables = [r[0] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ).fetchall()]
        conn.close()

        # Phase 2 tables
        for t in ["attention_metrics","engagement_summary",
                  "attention_events","concentration_anomalies"]:
            if t not in tables:
                issues.append(f"\u26a0\ufe0f  Phase 2 table missing: {t} \u2192 run [6] Migration")
                break

        # Phase 3 table (C6 / NC11 fix)
        if "fraud_events" not in tables:
            issues.append("\u26a0\ufe0f  Phase 3 table missing: fraud_events \u2192 run [6] Migration")

    # Phase 3 ML models
    try:
        from config.settings_phase3 import (
            YOLO_MODEL_PATH, LSTM_MODEL_PATH, ISO_FOREST_MODEL_PATH,
        )
        missing_models = [
            p.name for p in (YOLO_MODEL_PATH, LSTM_MODEL_PATH, ISO_FOREST_MODEL_PATH)
            if not p.exists()
        ]
        if missing_models:
            issues.append(f"\u26a0\ufe0f  Phase 3 models missing: {', '.join(missing_models)}")
            issues.append("   \u2192 run [8] Train Phase 3 models")
    except ImportError:
        pass

    # Required packages
    required = {
        "cv2": "opencv-python", "face_recognition": "face_recognition",
        "mediapipe": "mediapipe==0.10.9", "numpy": "numpy",
        "pandas": "pandas",     "openpyxl": "openpyxl",
    }
    for mod, pkg in required.items():
        try:
            __import__(mod)
        except ImportError:
            issues.append(f"\u274c Missing package: {pkg}  \u2192 pip install {pkg}")

    return issues
def print_header():
    print("\n" + "=" * 70)
    print("   SYSTÈME INTELLIGENT DE SUPERVISION ACADÉMIQUE")
    print("   Phase 1 (Présence) + Phase 2 (Concentration) + Phase 3 (Fraude)")
    print("=" * 70 + "\n")


def print_menu():
    print("\n📋 Select a run mode:\n")
    print("  [1] Phase 1 ALONE  — Attendance        (2 cameras: ENTRY + EXIT)")
    print("      → CAMERA_ENTRY_URL + CAMERA_EXIT_URL")
    print()
    print("  [2] Phase 2 ALONE  — Concentration      (1 camera: CLASSROOM)")
    print("      → CONCENTRATION_CAMERA_URL")
    print()
    print("  [3] Phase 3 ALONE  — Fraud Detection    (1 camera: FRAUD)")
    print("      → FRAUD_CAMERA_URL  (default index 3)")
    print()
    print("  [4] Phase 1 + 2 + 3 COMBINED            (4 cameras, tabbed UI)")
    print("      → Full system · shared session · Ctrl+1/2/3 tabs")
    print()
    print("  [5] Validation — review anomalies + unknown faces")
    print()
    print("  [6] Migration  — Phase 2 + Phase 3 database setup")
    print()
    print("  [7] Administration — gestion enseignants + arborescence")
    print("      → Authentification administrateur requise")
    print()
    print("  [8] Train Phase 3 models  (LSTM + Isolation Forest, ~3 min)")
    print()
    print("  [Q] Quit\n")


def run_phase1():
    """Run Phase 1 attendance system (Qt, dual camera ENTRY+EXIT)."""
    print("\n🎬 Starting Phase 1 (Qt UI)...\n")
    try:
        # New entry point (Phase J — pending implementation).
        import phase1 as phase1_main
        rc = phase1_main.main()
        if rc:
            print(f"⚠️  Phase 1 exited with code {rc}")
    except ImportError:
        print("⚠️  phase1.py not yet built (Phase J pending).")
        print("    Use main_concentration_qt.py for Phase 2 in the meantime.")
    except KeyboardInterrupt:
        print("\n⚠️  Phase 1 interrupted by user")
    except Exception as e:
        print(f"\n❌ Phase 1 error: {e}")
        import traceback
        traceback.print_exc()


def run_phase2():
    """Run Phase 2 concentration analysis (Qt UI)."""
    print("\n🧠 Starting Phase 2 (Qt UI)...\n")
    try:
        # Tries the final name first, falls back to the transitional one.
        try:
            import phase2 as phase2_main
        except ImportError:
            import main_concentration_qt as phase2_main
        rc = phase2_main.main()
        if rc:
            print(f"⚠️  Phase 2 exited with code {rc}")
    except KeyboardInterrupt:
        print("\n⚠️  Phase 2 interrupted by user")
    except Exception as e:
        print(f"\n❌ Phase 2 error: {e}")
        import traceback
        traceback.print_exc()


def run_phase3():
    """Run Phase 3 fraud detection standalone (Qt, 1 fraud camera)."""
    print("\n🔍 Starting Phase 3 — Fraud Detection (Qt UI)...\n")
    try:
        import phase3 as phase3_main
        rc = phase3_main.main()
        if rc:
            print(f"⚠️  Phase 3 exited with code {rc}")
    except KeyboardInterrupt:
        print("\n⚠️  Phase 3 interrupted by user")
    except Exception as e:
        print(f"\n❌ Phase 3 error: {e}")
        import traceback; traceback.print_exc()


def run_combined():
    """Run Phase 1 + Phase 2 + Phase 3 together — single Qt window with tabs."""
    print("\n🎬 Starting combined mode (Qt, 4 cameras, tabbed UI)...\n")
    try:
        import phase1_2 as combined_main
        rc = combined_main.main()
        if rc:
            print(f"⚠️  Combined mode exited with code {rc}")
    except ImportError:
        print("⚠️  phase1_2.py not found.")
    except KeyboardInterrupt:
        print("\n⚠️  Combined mode interrupted by user")
    except Exception as e:
        print(f"\n❌ Combined mode error: {e}")
        import traceback; traceback.print_exc()


def run_train_models():
    """Train Phase 3 ML models: Isolation Forest (fast) + LSTM (~3 min)."""
    print("\n🤖 Training Phase 3 models...\n")
    try:
        from scripts.fraud.train_isolation_forest import main as train_if
        print("─── Isolation Forest ───")
        train_if()
    except Exception as e:
        print(f"❌ Isolation Forest training failed: {e}")

    try:
        from scripts.fraud.train_lstm import main as train_lstm
        print("\n─── LSTM ───")
        train_lstm()
    except Exception as e:
        print(f"❌ LSTM training failed: {e}")
        import traceback; traceback.print_exc()


def run_validation():
    """Run the Qt validation UI (anomalies + visages inconnus — profs only)."""
    print("\n🔍 Starting Validation (anomalies + visages inconnus — profs only)…\n")
    try:
        import sys
        from PyQt6.QtWidgets import QApplication
        from config.settings import DATABASE_FILE
        from data.database import Database
        from ui.qt_validation_ui import open_prof_validation_window

        app = QApplication.instance() or QApplication(sys.argv)
        try:
            from config.concentration_settings import QT_STYLESHEET_PATH
            if QT_STYLESHEET_PATH.exists():
                app.setStyleSheet(QT_STYLESHEET_PATH.read_text(encoding="utf-8"))
        except Exception:
            pass
        try:
            from ui.qt_icon import make_app_icon
            app.setWindowIcon(make_app_icon())
        except Exception:
            pass

        db = Database(DATABASE_FILE)
        win = open_prof_validation_window(db)
        if win is None:
            print("👋 Validation annulée.")
            return
        app.exec()
    except Exception as e:
        print(f"\n❌ Validation UI error: {e}")
        import traceback
        traceback.print_exc()


def run_migration():
    """Run Phase 2 + Phase 3 database migrations."""
    print("\n🔧 Running database migrations (Phase 2 + Phase 3)...\n")
    try:
        from config.settings import DATABASE_FILE
        # Phase 2
        print("─── Phase 2 migration ───")
        from data.migrate_concentration import migrate as migrate_p2
        migrate_p2(DATABASE_FILE)
        # Phase 3
        print("\n─── Phase 3 migration ───")
        from data.migrate_fraud import migrate as migrate_p3
        migrate_p3(DATABASE_FILE)
    except Exception as e:
        print(f"\n❌ Migration error: {e}")
        import traceback; traceback.print_exc()


def run_admin_management():
    """Run the admin console (Option 6) — enseignants + hierarchy."""
    print("\n👤 Starting Administration Console (Qt)...\n")
    try:
        import sys
        from PyQt6.QtWidgets import QApplication
        from config.settings import DATABASE_FILE
        from data.database import Database
        from ui.qt_admin_window import open_admin_window

        app = QApplication.instance() or QApplication(sys.argv)
        try:
            from config.concentration_settings import QT_STYLESHEET_PATH
            if QT_STYLESHEET_PATH.exists():
                app.setStyleSheet(QT_STYLESHEET_PATH.read_text(encoding="utf-8"))
        except Exception:
            pass
        try:
            from ui.qt_icon import make_app_icon
            app.setWindowIcon(make_app_icon())
        except Exception:
            pass

        db = Database(DATABASE_FILE)
        win = open_admin_window(db)
        if win is None:
            print("👋 Console admin annulée.")
            return
        app.exec()
    except Exception as e:
        print(f"\n❌ Admin console error: {e}")
        import traceback
        traceback.print_exc()


def main():
    print_header()
    
    # Check prerequisites
    print("🔍 Checking system...")
    issues = check_prerequisites()
    if issues:
        print("\n⚠️  Issues detected:")
        for i in issues:
            print(f"  {i}")
        print()
        response = input("Continue anyway? [y/N]: ").strip().lower()
        if response != 'y':
            print("Aborted.")
            return
    else:
        print("✅ All prerequisites OK")
    
    # Show current camera config
    try:
        from config.settings import CAMERA_ENTRY_SOURCE, CAMERA_EXIT_SOURCE
        from config.concentration_settings import CONCENTRATION_CAMERA_SOURCE
        from config.settings_phase3 import FRAUD_CAMERA_SOURCE
        print(f"\n📹 Camera configuration:")
        print(f"   Phase 1 ENTRY    : {CAMERA_ENTRY_SOURCE}")
        print(f"   Phase 1 EXIT     : {CAMERA_EXIT_SOURCE}")
        print(f"   Phase 2 CLASSROOM: {CONCENTRATION_CAMERA_SOURCE}")
        print(f"   Phase 3 FRAUD    : {FRAUD_CAMERA_SOURCE}")
    except Exception as e:
        print(f"⚠️  Could not load camera config: {e}")

    # Main menu loop
    while True:
        print_menu()
        choice = input("Your choice [1-8/Q]: ").strip().upper()

        if   choice == '1':
            run_phase1()
        elif choice == '2':
            run_phase2()
        elif choice == '3':
            run_phase3()
        elif choice == '4':
            run_combined()
        elif choice == '5':
            run_validation()
        elif choice == '6':
            run_migration()
        elif choice == '7':
            run_admin_management()
        elif choice == '8':
            run_train_models()
        elif choice == 'Q':
            print("\n👋 Goodbye!\n")
            break
        else:
            print(f"\n❌ Invalid choice: {choice}")


if __name__ == "__main__":
    main()
