# data/database_migration.py
"""
Database migration to support two-mode metrics
Run this ONCE to update your database schema
"""

import sqlite3
from pathlib import Path


def migrate_database(db_path: Path):

    print("\n" + "=" * 60)
    print("   🔄 DATABASE MIGRATION: Ground Truth Support")
    print("=" * 60)

    conn = sqlite3.connect(str(db_path))
    cursor = conn.cursor()

    # =============================
    # 1. Create ground_truth_validations table
    # =============================

    print("\n1️⃣ Creating ground_truth_validations table...")

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS ground_truth_validations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id TEXT NOT NULL,
            fp_count INTEGER NOT NULL,
            fn_count INTEGER NOT NULL,
            validator TEXT,
            notes TEXT,
            validation_timestamp TEXT NOT NULL,
            FOREIGN KEY (session_id) REFERENCES sessions(session_id) ON DELETE CASCADE
        )
    ''')

    print("   ✅ ground_truth_validations table created")

    # =============================
    # 2. Add mode column to performance_metrics
    # =============================

    print("\n2️⃣ Updating performance_metrics table...")

    # Check if mode column exists
    cursor.execute("PRAGMA table_info(performance_metrics)")
    columns = [col[1] for col in cursor.fetchall()]

    if 'mode' not in columns:
        cursor.execute('''
            ALTER TABLE performance_metrics 
            ADD COLUMN mode TEXT DEFAULT 'basic'
        ''')
        print("   ✅ Added 'mode' column (basic/full)")
    else:
        print("   ℹ️  'mode' column already exists")

    # Add detection_rate column if missing
    if 'detection_rate' not in columns:
        cursor.execute('''
            ALTER TABLE performance_metrics 
            ADD COLUMN detection_rate REAL DEFAULT 0.0
        ''')
        print("   ✅ Added 'detection_rate' column")
    else:
        print("   ℹ️  'detection_rate' column already exists")

    # Add estimated_tp/estimated_fp for basic mode
    if 'estimated_tp' not in columns:
        cursor.execute('''
            ALTER TABLE performance_metrics 
            ADD COLUMN estimated_tp INTEGER DEFAULT 0
        ''')
        print("   ✅ Added 'estimated_tp' column")
    else:
        print("   ℹ️  'estimated_tp' column already exists")

    if 'estimated_fp' not in columns:
        cursor.execute('''
            ALTER TABLE performance_metrics 
            ADD COLUMN estimated_fp INTEGER DEFAULT 0
        ''')
        print("   ✅ Added 'estimated_fp' column")
    else:
        print("   ℹ️  'estimated_fp' column already exists")

    # Add students_detected for detection rate
    if 'students_detected' not in columns:
        cursor.execute('''
            ALTER TABLE performance_metrics 
            ADD COLUMN students_detected INTEGER DEFAULT 0
        ''')
        print("   ✅ Added 'students_detected' column")
    else:
        print("   ℹ️  'students_detected' column already exists")

    # Add total_students
    if 'total_students' not in columns:
        cursor.execute('''
            ALTER TABLE performance_metrics 
            ADD COLUMN total_students INTEGER DEFAULT 0
        ''')
        print("   ✅ Added 'total_students' column")
    else:
        print("   ℹ️  'total_students' column already exists")

    # Add detected_present/detected_absent for full mode
    if 'detected_present' not in columns:
        cursor.execute('''
            ALTER TABLE performance_metrics 
            ADD COLUMN detected_present INTEGER DEFAULT 0
        ''')
        print("   ✅ Added 'detected_present' column")
    else:
        print("   ℹ️  'detected_present' column already exists")

    if 'detected_absent' not in columns:
        cursor.execute('''
            ALTER TABLE performance_metrics 
            ADD COLUMN detected_absent INTEGER DEFAULT 0
        ''')
        print("   ✅ Added 'detected_absent' column")
    else:
        print("   ℹ️  'detected_absent' column already exists")

    # Add specificity for full mode
    if 'specificity' not in columns:
        cursor.execute('''
            ALTER TABLE performance_metrics 
            ADD COLUMN specificity REAL DEFAULT 0.0
        ''')
        print("   ✅ Added 'specificity' column")
    else:
        print("   ℹ️  'specificity' column already exists")

    # Add meets_cdc_requirement flag
    if 'meets_cdc_requirement' not in columns:
        cursor.execute('''
            ALTER TABLE performance_metrics 
            ADD COLUMN meets_cdc_requirement INTEGER DEFAULT 0
        ''')
        print("   ✅ Added 'meets_cdc_requirement' column")
    else:
        print("   ℹ️  'meets_cdc_requirement' column already exists")

    conn.commit()
    conn.close()

    print("\n" + "=" * 60)
    print("   ✅ MIGRATION COMPLETE")
    print("=" * 60)
    print("\nDatabase now supports:")
    print("  ✅ Option 1: Basic metrics (Precision, Detection Rate)")
    print("  ✅ Option 2: Full metrics (+ Recall, F1, Accuracy, Specificity)")
    print("  ✅ Ground truth validation tracking")
    print("=" * 60 + "\n")


# =============================
# UPDATED save_performance_metrics()
# =============================

def save_performance_metrics_updated(db, session_id: str, metrics: dict):
    """
    REPLACE your existing save_performance_metrics() with this version

    Now handles both basic and full metrics modes
    """
    conn = db._get_conn()
    cursor = conn.cursor()

    mode = metrics.get('mode', 'basic')

    if mode == 'basic':
        # ✅ OPTION 1: Basic metrics only
        cursor.execute('''
            INSERT INTO performance_metrics (
                session_id, date, mode,
                precision, detection_rate,
                estimated_tp, estimated_fp,
                total_detections, total_students, students_detected,
                high_confidence_pct, medium_confidence_pct, low_confidence_pct, unknown_pct,
                meets_cdc_requirement,
                true_positives, false_positives, false_negatives, true_negatives,
                recall, f1_score, accuracy, specificity
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', (
            session_id,
            metrics.get('date', ''),
            mode,
            metrics.get('precision', 0.0),
            metrics.get('detection_rate', 0.0),
            metrics.get('estimated_tp', 0),
            metrics.get('estimated_fp', 0),
            metrics.get('total_detections', 0),
            metrics.get('total_students', 0),
            metrics.get('students_detected', 0),
            metrics.get('high_confidence_pct', 0.0),
            metrics.get('medium_confidence_pct', 0.0),
            metrics.get('low_confidence_pct', 0.0),
            metrics.get('unknown_pct', 0.0),
            1 if metrics.get('meets_cdc_requirement', False) else 0,
            0, 0, 0, 0,  # TP, FP, FN, TN (not used in basic mode)
            0.0, 0.0, 0.0, 0.0  # Recall, F1, Accuracy, Specificity (not used in basic mode)
        ))

    else:  # mode == 'full'
        # ✅ OPTION 2: Full metrics with ground truth
        cursor.execute('''
            INSERT INTO performance_metrics (
                session_id, date, mode,
                precision, recall, f1_score, accuracy, specificity,
                true_positives, false_positives, false_negatives, true_negatives,
                total_students, detected_present, detected_absent,
                meets_cdc_requirement,
                high_confidence_pct, medium_confidence_pct, low_confidence_pct, unknown_pct,
                detection_rate, estimated_tp, estimated_fp, total_detections, students_detected
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', (
            session_id,
            metrics.get('date', ''),
            mode,
            metrics.get('precision', 0.0),
            metrics.get('recall', 0.0),
            metrics.get('f1_score', 0.0),
            metrics.get('accuracy', 0.0),
            metrics.get('specificity', 0.0),
            metrics.get('true_positives', 0),
            metrics.get('false_positives', 0),
            metrics.get('false_negatives', 0),
            metrics.get('true_negatives', 0),
            metrics.get('total_students', 0),
            metrics.get('detected_present', 0),
            metrics.get('detected_absent', 0),
            1 if metrics.get('meets_cdc_requirement', False) else 0,
            metrics.get('high_confidence_pct', 0.0),
            metrics.get('medium_confidence_pct', 0.0),
            metrics.get('low_confidence_pct', 0.0),
            metrics.get('unknown_pct', 0.0),
            0.0, 0, 0, 0, 0  # Detection rate and estimates (from basic mode, not used here)
        ))

    conn.commit()
    conn.close()


if __name__ == "__main__":
    from config.settings import DATABASE_FILE

    migrate_database(DATABASE_FILE)