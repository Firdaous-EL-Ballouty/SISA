#!/usr/bin/env python3
"""
Phase 2: Database Migration
═════════════════════════════
Adds concentration analysis tables to the existing attendance database.
Safe to run multiple times - checks before creating.

New Tables:
    - attention_metrics: Per-student per-timestamp attention snapshots
    - engagement_summary: Aggregated per-student per-session summaries
    - attention_events: Significant behavioral events
    - concentration_anomalies: Phase 2 specific anomalies

Run:
    python migrate_concentration.py
"""

import sqlite3
import sys
import shutil
from pathlib import Path
from datetime import datetime

# Add project root to path
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

try:
    from config.settings import DATABASE_FILE
except ImportError:
    DATABASE_FILE = Path("data/attendance.db")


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
        print(f"⚠️ Database not found: {db_path}")
        print("  Will be created when the system runs.")
        return None

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_path = db_path.parent / f"attendance_backup_phase2_{timestamp}.db"
    shutil.copy2(db_path, backup_path)
    print(f"✅ Backup created: {backup_path}")
    return backup_path


def migrate(db_path: Path):
    """Add Phase 2 tables to the database."""
    print("\n" + "=" * 70)
    print("🧠 PHASE 2: CONCENTRATION ANALYSIS - DATABASE MIGRATION")
    print("=" * 70)

    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    cursor.execute("PRAGMA foreign_keys = ON")
    cursor.execute("PRAGMA journal_mode = WAL")  # SEC-3: concurrent access

    changes = 0

    # ─── Table 1: attention_metrics ───
    print("\n📊 Step 1: attention_metrics table...")
    if not table_exists(cursor, "attention_metrics"):
        cursor.execute('''
        CREATE TABLE attention_metrics (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nom TEXT NOT NULL,
            session_id TEXT NOT NULL,
            timestamp DATETIME NOT NULL,

            -- Head pose data
            yaw REAL NOT NULL,
            pitch REAL NOT NULL,
            roll REAL NOT NULL,

            -- Attention indicators
            attention_score INTEGER NOT NULL,
            eye_state TEXT,
            head_direction TEXT,
            gaze_target TEXT,
            ear_value REAL,

            -- Gaze estimation
            gaze_horizontal REAL,
            gaze_vertical REAL,

            -- Confidence
            pose_confidence REAL,
            engagement_level TEXT,

            FOREIGN KEY (nom) REFERENCES students(nom) ON DELETE CASCADE,
            FOREIGN KEY (session_id) REFERENCES sessions(session_id) ON DELETE CASCADE
        )
        ''')
        print("  ✅ Created attention_metrics")
        changes += 1
    else:
        print("  ✅ Already exists")

    # Index for fast queries
    if not index_exists(cursor, "idx_attention_student_session"):
        cursor.execute('''
        CREATE INDEX idx_attention_student_session
        ON attention_metrics(nom, session_id, timestamp)
        ''')
        print("  ✅ Created index idx_attention_student_session")
        changes += 1

    if not index_exists(cursor, "idx_attention_session_time"):
        cursor.execute('''
        CREATE INDEX idx_attention_session_time
        ON attention_metrics(session_id, timestamp)
        ''')
        print("  ✅ Created index idx_attention_session_time")
        changes += 1

    # ─── Table 2: engagement_summary ───
    print("\n📈 Step 2: engagement_summary table...")
    if not table_exists(cursor, "engagement_summary"):
        cursor.execute('''
        CREATE TABLE engagement_summary (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nom TEXT NOT NULL,
            session_id TEXT NOT NULL,

            -- Overall metrics
            average_attention REAL NOT NULL,
            median_attention REAL,
            min_attention INTEGER,
            max_attention INTEGER,
            std_attention REAL,

            -- Time-based metrics (seconds)
            total_measurement_time INTEGER,
            high_attention_time INTEGER,
            medium_attention_time INTEGER,
            low_attention_time INTEGER,

            -- Behavioral indicators
            distraction_count INTEGER,
            focus_duration_avg REAL,
            drowsiness_detected INTEGER DEFAULT 0,
            phone_suspected_count INTEGER DEFAULT 0,
            total_blinks INTEGER DEFAULT 0,

            -- Dominant states
            dominant_gaze_target TEXT,
            dominant_head_direction TEXT,

            -- Metadata
            calculated_at DATETIME NOT NULL,

            FOREIGN KEY (nom) REFERENCES students(nom) ON DELETE CASCADE,
            FOREIGN KEY (session_id) REFERENCES sessions(session_id) ON DELETE CASCADE,
            UNIQUE(nom, session_id)
        )
        ''')
        print("  ✅ Created engagement_summary")
        changes += 1
    else:
        print("  ✅ Already exists")

    # ─── Table 3: attention_events ───
    print("\n🔔 Step 3: attention_events table...")
    if not table_exists(cursor, "attention_events"):
        cursor.execute('''
        CREATE TABLE attention_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nom TEXT NOT NULL,
            session_id TEXT NOT NULL,
            timestamp DATETIME NOT NULL,
            event_type TEXT NOT NULL,
            duration INTEGER,
            severity TEXT,
            details TEXT,

            FOREIGN KEY (nom) REFERENCES students(nom) ON DELETE CASCADE,
            FOREIGN KEY (session_id) REFERENCES sessions(session_id) ON DELETE CASCADE
        )
        ''')
        print("  ✅ Created attention_events")
        changes += 1
    else:
        print("  ✅ Already exists")

    if not index_exists(cursor, "idx_attention_events_session"):
        cursor.execute('''
        CREATE INDEX idx_attention_events_session
        ON attention_events(session_id, timestamp DESC)
        ''')
        changes += 1

    # ─── Table 4: concentration_anomalies ───
    print("\n⚠️ Step 4: concentration_anomalies table...")
    if not table_exists(cursor, "concentration_anomalies"):
        cursor.execute('''
        CREATE TABLE concentration_anomalies (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id TEXT NOT NULL,
            nom TEXT NOT NULL,
            anomaly_type TEXT NOT NULL,
            description TEXT,
            detection_time TEXT,
            detection_date TEXT,
            recommended_action TEXT,
            details TEXT,
            validation_status TEXT DEFAULT 'En attente',
            validation_comment TEXT,
            validator TEXT,
            validation_date TEXT,

            FOREIGN KEY (session_id) REFERENCES sessions(session_id) ON DELETE CASCADE,
            FOREIGN KEY (nom) REFERENCES students(nom) ON DELETE CASCADE
        )
        ''')
        print("  ✅ Created concentration_anomalies")
        changes += 1
    else:
        print("  ✅ Already exists")

    if not index_exists(cursor, "idx_conc_anomalies_pending"):
        cursor.execute('''
        CREATE INDEX idx_conc_anomalies_pending
        ON concentration_anomalies(validation_status, session_id)
        ''')
        changes += 1

    conn.commit()

    # ─── Verification ───
    print("\n" + "=" * 70)
    print("🔍 VERIFICATION")
    print("=" * 70)

    cursor.execute("""
    SELECT name FROM sqlite_master WHERE type='table' ORDER BY name
    """)
    tables = [row[0] for row in cursor.fetchall()]
    print(f"\n✅ Total tables in database: {len(tables)}")

    phase2_tables = ["attention_metrics", "engagement_summary",
                     "attention_events", "concentration_anomalies"]
    for t in phase2_tables:
        status = "✅" if t in tables else "❌ MISSING"
        print(f"  {status} {t}")

    cursor.execute("""
    SELECT name FROM sqlite_master WHERE type='index' AND sql IS NOT NULL ORDER BY name
    """)
    indexes = [row[0] for row in cursor.fetchall()]
    print(f"\n✅ Total indexes: {len(indexes)}")

    conn.close()

    # Summary
    print("\n" + "=" * 70)
    if changes > 0:
        print(f"✅ MIGRATION COMPLETED - {changes} changes made")
        print("=" * 70)
        print("\nPhase 2 database is ready!")
        print("  • attention_metrics: Per-measurement snapshots")
        print("  • engagement_summary: Per-student session summaries")
        print("  • attention_events: Behavioral event log")
        print("  • concentration_anomalies: Cross-phase anomalies")
    else:
        print("ℹ️ NO CHANGES NEEDED - Database already has Phase 2 tables")
        print("=" * 70)


def main():
    print("\n" + "=" * 70)
    print("🚀 PHASE 2 DATABASE MIGRATION TOOL")
    print("=" * 70)
    print(f"Database: {DATABASE_FILE}")
    print("=" * 70)

    # Backup
    print("\n💾 Creating backup...")
    backup_path = create_backup(DATABASE_FILE)

    if backup_path:
        print(f"\n⚠️ If anything goes wrong, restore from: {backup_path}")
        input("\nPress ENTER to continue, or Ctrl+C to cancel...")

    try:
        migrate(DATABASE_FILE)
        print("\n📋 NEXT STEPS:")
        print("  1. Run Phase 2: python main_concentration.py")
        print("  2. Or run integrated: python main.py (when integration is ready)")
        print("=" * 70 + "\n")
    except Exception as e:
        print(f"\n❌ Migration failed: {e}")
        if backup_path:
            print(f"\n🔄 To restore: cp {backup_path} {DATABASE_FILE}")
        sys.exit(1)


if __name__ == "__main__":
    main()
