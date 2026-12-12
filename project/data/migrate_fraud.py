#!/usr/bin/env python3
"""
Phase 3: Fraud Detection — Database Migration
══════════════════════════════════════════════
Adds fraud detection table to the existing attendance database.
Safe to run multiple times — checks before creating.

New Table:
    fraud_events: Per-student fraud incidents with validation workflow
                  (mirrors anomalies / concentration_anomalies pattern)

Run:
    python -m data.migrate_fraud
    OR via run_system.py → [6] Migration
"""

import sqlite3
import sys
import shutil
from pathlib import Path
from datetime import datetime

project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

try:
    from config.settings import DATABASE_FILE
except ImportError:
    DATABASE_FILE = project_root / "data" / "attendance.db"


def table_exists(cursor, name: str) -> bool:
    cursor.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name=?",
        (name,)
    )
    return cursor.fetchone() is not None


def index_exists(cursor, name: str) -> bool:
    cursor.execute(
        "SELECT name FROM sqlite_master WHERE type='index' AND name=?",
        (name,)
    )
    return cursor.fetchone() is not None


def create_backup(db_path: Path) -> Path:
    """Create timestamped backup before migration."""
    if not db_path.exists():
        print(f"⚠️  Database not found: {db_path}")
        print("   Will be created when the system runs.")
        return None
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_path = db_path.parent / f"attendance_backup_phase3_{timestamp}.db"
    shutil.copy2(db_path, backup_path)
    print(f"✅ Backup created: {backup_path}")
    return backup_path


def migrate(db_path: Path) -> bool:
    """
    Add Phase 3 fraud_events table to the database.
    Returns True if any changes were made, False if already up-to-date.
    """
    print("\n" + "=" * 70)
    print("🔍 PHASE 3: FRAUD DETECTION — DATABASE MIGRATION")
    print("=" * 70)

    conn = sqlite3.connect(str(db_path), timeout=10)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    cursor.execute("PRAGMA foreign_keys = ON")
    cursor.execute("PRAGMA journal_mode = WAL")
    cursor.execute("PRAGMA busy_timeout = 5000")

    changes = 0

    # ── Table: fraud_events ────────────────────────────────────────────────
    print("\n🔒 Step 1: fraud_events table...")
    if not table_exists(cursor, "fraud_events"):
        cursor.execute("""
            CREATE TABLE fraud_events (
                id                      INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id              TEXT    NOT NULL,
                nom                     TEXT    NOT NULL,
                timestamp               TEXT    NOT NULL,
                fraud_type              TEXT    NOT NULL,
                risk_level              TEXT    NOT NULL CHECK(risk_level IN ('Low','Medium','High')),
                confidence              REAL    DEFAULT 0.0,
                proof_path              TEXT,
                statut_validation       TEXT    NOT NULL DEFAULT 'En attente',
                commentaire_validation  TEXT,
                validateur              TEXT,
                date_validation         TEXT,
                FOREIGN KEY (session_id) REFERENCES sessions(session_id),
                FOREIGN KEY (nom)        REFERENCES students(nom)
            )
        """)
        print("   ✅ Created fraud_events table")
        changes += 1
    else:
        print("   ℹ️  fraud_events already exists — skipping")

    # ── Index 1: fraud_events_session ─────────────────────────────────────
    print("\n🔒 Step 2: fraud_events_session_idx index...")
    if not index_exists(cursor, "idx_fraud_session"):
        cursor.execute("""
            CREATE INDEX idx_fraud_session
            ON fraud_events(session_id, timestamp)
        """)
        print("   ✅ Created idx_fraud_session")
        changes += 1
    else:
        print("   ℹ️  idx_fraud_session already exists — skipping")

    # ── Index 2: fraud_events_nom ─────────────────────────────────────────
    print("\n🔒 Step 3: idx_fraud_nom index...")
    if not index_exists(cursor, "idx_fraud_nom"):
        cursor.execute("""
            CREATE INDEX idx_fraud_nom
            ON fraud_events(nom, session_id)
        """)
        print("   ✅ Created idx_fraud_nom")
        changes += 1
    else:
        print("   ℹ️  idx_fraud_nom already exists — skipping")

    # ── Index 3: fraud_events_status ──────────────────────────────────────
    print("\n🔒 Step 4: idx_fraud_status index...")
    if not index_exists(cursor, "idx_fraud_status"):
        cursor.execute("""
            CREATE INDEX idx_fraud_status
            ON fraud_events(statut_validation)
        """)
        print("   ✅ Created idx_fraud_status")
        changes += 1
    else:
        print("   ℹ️  idx_fraud_status already exists — skipping")

    conn.commit()
    conn.close()

    print("\n" + "=" * 70)
    if changes > 0:
        print(f"✅ Migration complete — {changes} change(s) applied.")
    else:
        print("✅ Database already up-to-date — no changes needed.")
    print("=" * 70)
    return changes > 0


if __name__ == "__main__":
    create_backup(DATABASE_FILE)
    migrate(DATABASE_FILE)
