#!/usr/bin/env python3
"""
populate_sample_data.py
Populate attendance.db with realistic sample data for PowerBI testing

Creates:
- Module: Contrôle de gestion (7 séances)
- 5 sample students
- Realistic attendance patterns
- Anomalies for validation
- Performance metrics
- Ground truth validations ✅ NEW
"""

import sys
from pathlib import Path
from datetime import datetime, timedelta
import random

# Add project root to path
project_root = Path(__file__).parent
sys.path.insert(0, str(project_root))

from data.database import Database
from data.models import AttendanceEvent, AttendanceRecord, EventType, AttendanceStatus, ConfidenceLevel
from config.settings import DATABASE_FILE

# Sample student names (French names for realism)
SAMPLE_STUDENTS = [
    "Ballouti Zakaria",
    "El Ballouty Firdaous",
    "Asselgui Omar",
    "Zairi Nada",
    "Ghailan Wijdane",
    "Bekkari Amr",
    "Al-Hendi Abdulrahman"
]


def create_module(db: Database):
    """Create Contrôle de gestion module"""
    print("\n" + "=" * 70)
    print("📚 CREATING MODULE: Contrôle de gestion")
    print("=" * 70)

    db.add_module(
        module_id="CG_2026",
        module_name="Contrôle de gestion",
        instructor="Dr. Chater Youness",
        credits=5,
        semester="Semestre 1 - 2026",
        total_seances=7,
        description="Management control course focusing on budgeting, performance measurement"
    )

    print("✅ Module created successfully")


def create_students(db: Database):
    """Create sample students"""
    print("\n" + "=" * 70)
    print("👥 CREATING STUDENTS")
    print("=" * 70)

    for student_name in SAMPLE_STUDENTS:
        db.add_student(student_name)

    print(f"✅ Created {len(SAMPLE_STUDENTS)} students")


def create_seances_and_sessions(db: Database):
    """
    Create 7 séances for Contrôle de gestion
    Each séance = 2 sessions (Session 1: 08:30-10:00, Session 2: 10:30-12:00)
    """
    print("\n" + "=" * 70)
    print("📅 CREATING 7 SÉANCES (14 SESSIONS TOTAL)")
    print("=" * 70)

    # Starting from last Monday
    today = datetime.now()
    days_since_monday = today.weekday()
    last_monday = today - timedelta(days=days_since_monday + 7)  # Last week's Monday

    # Create 7 séances (Mondays and Wednesdays over 4 weeks)
    seance_dates = []
    current_date = last_monday

    for seance_num in range(1, 8):
        seance_dates.append(current_date)

        # Alternate between Monday and Wednesday
        if seance_num % 2 == 1:
            current_date += timedelta(days=2)  # Monday -> Wednesday
        else:
            current_date += timedelta(days=5)  # Wednesday -> next Monday

    module_id = "CG_2026"

    for seance_num, seance_date in enumerate(seance_dates, 1):
        # Session 1: 08:30 - 10:00 (1h30)
        session1_start = seance_date.replace(hour=8, minute=30, second=0)
        session1_end = seance_date.replace(hour=10, minute=0, second=0)

        session1_id = f"Session_{seance_date.strftime('%Y%m%d')}_S1"

        db.save_session(
            session_id=session1_id,
            start_time=session1_start,
            end_time=session1_end,
            kind="Cours",
            statut="Terminée",
            module_id=module_id,
            seance_number=seance_num
        )

        print(
            f"✅ Séance {seance_num} - Session 1: {session1_start.strftime('%Y-%m-%d %H:%M')} - {session1_end.strftime('%H:%M')}")

        # Session 2: 10:30 - 12:00 (1h30)
        session2_start = seance_date.replace(hour=10, minute=30, second=0)
        session2_end = seance_date.replace(hour=12, minute=0, second=0)

        session2_id = f"Session_{seance_date.strftime('%Y%m%d')}_S2"

        db.save_session(
            session_id=session2_id,
            start_time=session2_start,
            end_time=session2_end,
            kind="Cours",
            statut="Terminée",
            module_id=module_id,
            seance_number=seance_num
        )

        print(
            f"✅ Séance {seance_num} - Session 2: {session2_start.strftime('%Y-%m-%d %H:%M')} - {session2_end.strftime('%H:%M')}")

    print(f"\n✅ Created 7 séances = 14 sessions total")
    return seance_dates


def generate_attendance_pattern(student_idx: int, seance_num: int) -> dict:
    """
    Generate realistic attendance pattern for a student

    Different student types:
    - Excellent students (always present): 0-1
    - Good students (rarely absent): 2-3
    - Average students (sometimes absent): 4
    """

    if student_idx < 2:
        # Excellent students - 95% attendance
        present = random.random() > 0.05
        late = present and random.random() < 0.05
        left_early = False
    elif student_idx < 4:
        # Good students - 85% attendance
        present = random.random() > 0.15
        late = present and random.random() < 0.10
        left_early = present and random.random() < 0.05
    else:
        # Average students - 70% attendance
        present = random.random() > 0.30
        late = present and random.random() < 0.20
        left_early = present and random.random() < 0.10

    # Session presence
    if present:
        session_1_present = True
        session_2_present = not left_early and random.random() > 0.1
    else:
        session_1_present = False
        session_2_present = False

    return {
        'present': present,
        'late': late,
        'left_early': left_early,
        'session_1_present': session_1_present,
        'session_2_present': session_2_present
    }


def generate_confidence_level(student_idx: int) -> tuple:
    """
    Generate confidence level based on student reliability
    Returns: (confidence_value, confidence_level)
    """

    if student_idx < 3:
        # Reliable students - high confidence
        confidence = random.uniform(0.85, 0.98)
        if confidence > 0.90:
            level = ConfidenceLevel.HIGH
        else:
            level = ConfidenceLevel.MEDIUM
    else:
        # Average confidence
        confidence = random.uniform(0.65, 0.90)
        if confidence > 0.80:
            level = ConfidenceLevel.HIGH
        elif confidence > 0.60:
            level = ConfidenceLevel.MEDIUM
        else:
            level = ConfidenceLevel.LOW

    return confidence, level


def create_attendance_data(db: Database, seance_dates: list):
    """Create realistic attendance data for all séances"""
    print("\n" + "=" * 70)
    print("✍️  GENERATING ATTENDANCE DATA")
    print("=" * 70)

    total_events = 0
    total_anomalies = 0

    for seance_num, seance_date in enumerate(seance_dates, 1):
        session1_id = f"Session_{seance_date.strftime('%Y%m%d')}_S1"
        session2_id = f"Session_{seance_date.strftime('%Y%m%d')}_S2"

        print(f"\n📝 Séance {seance_num} ({seance_date.strftime('%Y-%m-%d')})")

        present_count = 0
        absent_count = 0
        late_count = 0

        for student_idx, student_name in enumerate(SAMPLE_STUDENTS):
            # Get attendance pattern
            pattern = generate_attendance_pattern(student_idx, seance_num)

            if not pattern['present']:
                # Student absent
                absent_count += 1

                # Save absence record
                record = AttendanceRecord(
                    session_id=session1_id,
                    student_name=student_name,
                    date=seance_date.strftime("%Y-%m-%d"),
                    first_entry=None,
                    last_exit=None,
                    session_1_present=False,
                    session_1_time=None,
                    session_2_present=False,
                    session_2_time=None,
                    final_status=AttendanceStatus.ABSENT,
                    left_early=False
                )
                db.save_attendance(record)
                continue

            # Student present
            present_count += 1

            # Generate confidence
            confidence, conf_level = generate_confidence_level(student_idx)

            # Determine entry time
            session1_start = seance_date.replace(hour=8, minute=30, second=0)

            if pattern['late']:
                late_count += 1
                # Late by 5-25 minutes
                late_minutes = random.randint(5, 25)
                entry_time = session1_start + timedelta(minutes=late_minutes)
                status = AttendanceStatus.LATE
            else:
                # On time (arrive 0-5 minutes early or up to 3 minutes late)
                early_minutes = random.randint(-3, 5)
                entry_time = session1_start + timedelta(minutes=early_minutes)
                status = AttendanceStatus.PRESENT

            # Create ENTRY event
            entry_event = AttendanceEvent(
                session_id=session1_id,
                student_name=student_name,
                event_type=EventType.ENTRY,
                timestamp=entry_time,
                confidence=confidence,
                confidence_level=conf_level
            )
            db.save_event(entry_event)
            total_events += 1

            # Determine exit time
            session2_end = seance_date.replace(hour=12, minute=0, second=0)

            if pattern['left_early']:
                # Left early - sometime between sessions
                exit_time = seance_date.replace(hour=11, minute=random.randint(0, 30), second=0)

                # Flag as anomaly
                db.save_anomaly(
                    session_id=session1_id,
                    nom=student_name,
                    type_anomalie="Départ anticipé",
                    description=f"Sorti à {exit_time.strftime('%H:%M')} avant la fin du cours",
                    heure_detection=exit_time.strftime('%H:%M:%S'),
                    date_detection=seance_date.strftime('%Y-%m-%d'),
                    action_recommandee="Vérifier si départ autorisé"
                )
                total_anomalies += 1
            else:
                # Normal exit at end
                exit_time = session2_end + timedelta(minutes=random.randint(0, 10))

            # Create EXIT event
            exit_event = AttendanceEvent(
                session_id=session2_id if pattern['session_2_present'] else session1_id,
                student_name=student_name,
                event_type=EventType.EXIT,
                timestamp=exit_time,
                confidence=confidence,
                confidence_level=conf_level
            )
            db.save_event(exit_event)
            total_events += 1

            # Save attendance record
            record = AttendanceRecord(
                session_id=session1_id,
                student_name=student_name,
                date=seance_date.strftime("%Y-%m-%d"),
                first_entry=entry_time,
                last_exit=exit_time,
                session_1_present=pattern['session_1_present'],
                session_1_time=entry_time.strftime("%H:%M:%S") if pattern['session_1_present'] else None,
                session_2_present=pattern['session_2_present'],
                session_2_time=exit_time.strftime("%H:%M:%S") if pattern['session_2_present'] else None,
                final_status=status if not pattern['left_early'] else AttendanceStatus.LEFT_EARLY,
                left_early=pattern['left_early']
            )
            db.save_attendance(record)

        print(f"   Présents: {present_count}, Absents: {absent_count}, En retard: {late_count}")

        # Generate some additional anomalies (entry without exit, etc.)
        if seance_num in [2, 5]:  # Add anomalies to séances 2 and 5
            anomaly_student = random.choice(SAMPLE_STUDENTS[:3])
            db.save_anomaly(
                session_id=session1_id,
                nom=anomaly_student,
                type_anomalie="Sortie sans entrée",
                description="Exit détecté sans entrée correspondante - Possiblement arrivé avant le système",
                heure_detection=seance_date.replace(hour=9, minute=0).strftime('%H:%M:%S'),
                date_detection=seance_date.strftime('%Y-%m-%d'),
                action_recommandee="Vérifier présence manuelle - Marquer comme présent si confirmé"
            )
            total_anomalies += 1

    print(f"\n✅ Generated {total_events} events and {total_anomalies} anomalies")


def create_performance_metrics(db: Database, seance_dates: list):
    """Create realistic performance metrics for each session"""
    print("\n" + "=" * 70)
    print("📊 GENERATING PERFORMANCE METRICS")
    print("=" * 70)

    for seance_num, seance_date in enumerate(seance_dates, 1):
        session1_id = f"Session_{seance_date.strftime('%Y%m%d')}_S1"

        # Generate realistic metrics (improving over time)
        base_accuracy = 0.90 + (seance_num * 0.01)  # Improves from 91% to 97%
        base_precision = 0.92 + (seance_num * 0.008)  # Improves from 92.8% to 97.6%

        # Add some randomness
        accuracy = min(0.99, base_accuracy + random.uniform(-0.02, 0.02))
        precision = min(0.99, base_precision + random.uniform(-0.01, 0.01))
        recall = min(0.99, 0.88 + (seance_num * 0.012) + random.uniform(-0.02, 0.02))

        # Calculate F1 score
        f1_score = 2 * (precision * recall) / (precision + recall) if (precision + recall) > 0 else 0

        # Confusion matrix (realistic distribution)
        total_students = len(SAMPLE_STUDENTS)
        tp = int(total_students * 0.85)  # True positives
        fp = int(total_students * 0.03)  # False positives (marked present but absent)
        fn = int(total_students * 0.05)  # False negatives (marked absent but present)
        tn = total_students - tp - fp - fn  # True negatives

        # Confidence distribution
        total_detections = tp + fp + 20  # Add some unknown detections
        high_conf_pct = 70.0 + (seance_num * 2)  # Improves over time
        medium_conf_pct = 20.0
        low_conf_pct = 8.0 - (seance_num * 0.5)
        unknown_pct = 2.0

        metrics = {
            'precision': round(precision, 4),
            'recall': round(recall, 4),
            'f1_score': round(f1_score, 4),
            'accuracy': round(accuracy, 4),
            'true_positives': tp,
            'false_positives': fp,
            'false_negatives': fn,
            'true_negatives': tn,
            'total_detections': total_detections,
            'high_confidence_pct': round(high_conf_pct, 2),
            'medium_confidence_pct': round(medium_conf_pct, 2),
            'low_confidence_pct': round(max(0, low_conf_pct), 2),
            'unknown_pct': round(unknown_pct, 2)
        }

        db.save_performance_metrics(session1_id, metrics)

        print(f"✅ Séance {seance_num}: Precision={precision:.2%}, Recall={recall:.2%}, F1={f1_score:.2%}")

    print("\n✅ Performance metrics created for all séances")


def create_unknown_faces(db: Database, seance_dates: list):
    """Create some unknown face detections"""
    print("\n" + "=" * 70)
    print("👤 GENERATING UNKNOWN FACE DETECTIONS")
    print("=" * 70)

    # Add 3-5 unknown face detections across different séances
    num_unknown = random.randint(3, 5)

    for i in range(num_unknown):
        seance_date = random.choice(seance_dates)
        session_id = f"Session_{seance_date.strftime('%Y%m%d')}_S1"

        detection_time = seance_date.replace(
            hour=random.randint(8, 11),
            minute=random.randint(0, 59),
            second=0
        )

        confidence = random.uniform(0.25, 0.55)  # Low confidence for unknowns

        db.save_unknown_face(
            session_id=session_id,
            detection_time=detection_time.strftime('%H:%M:%S'),
            detection_date=seance_date.strftime('%Y-%m-%d'),
            confidence=confidence,
            image_path=None
        )

    print(f"✅ Created {num_unknown} unknown face detections")


def create_ground_truth_validations(db: Database, seance_dates: list):
    """
    Create ground truth validation records for quality assurance

    Ground truth validation shows:
    - False Positives (FP): Students marked present but actually absent
    - False Negatives (FN): Students marked absent but actually present
    - Validator who performed the validation
    - Notes about the validation process

    This demonstrates system accuracy improvement over time.
    """
    print("\n" + "=" * 70)
    print("✅ GENERATING GROUND TRUTH VALIDATIONS")
    print("=" * 70)

    # Validators (different people validating at different times)
    validators = [
        "Dr. Chater Youness"
    ]

    # Validate 5-6 séances with different quality levels
    num_to_validate = min(6, len(seance_dates))
    seances_to_validate = random.sample(range(len(seance_dates)), num_to_validate)

    total_validations = 0

    for seance_idx in sorted(seances_to_validate):
        seance_date = seance_dates[seance_idx]
        seance_num = seance_idx + 1
        session_id = f"Session_{seance_date.strftime('%Y%m%d')}_S1"

        # Different validation scenarios based on seance number
        # Early séances have more errors as the system calibrates
        if seance_num <= 2:
            # Early séances: More errors as system calibrates
            fp_count = random.randint(2, 4)  # False positives
            fn_count = random.randint(1, 3)  # False negatives
            base_note = "Calibration initiale du système - quelques erreurs de reconnaissance"
            quality = "Initial"
        elif seance_num <= 4:
            # Middle séances: Improving accuracy
            fp_count = random.randint(0, 2)
            fn_count = random.randint(0, 1)
            base_note = "Amélioration notable - système bien calibré"
            quality = "Bon"
        else:
            # Later séances: High accuracy
            fp_count = random.randint(0, 1)
            fn_count = 0
            base_note = "Excellente précision - aucune correction majeure nécessaire"
            quality = "Excellent"

        # Build detailed validation notes
        notes_parts = [base_note]

        if fp_count > 0:
            notes_parts.append(f"{fp_count} faux positifs corrigés (étudiants marqués présents mais absents)")

        if fn_count > 0:
            notes_parts.append(f"{fn_count} faux négatifs corrigés (étudiants marqués absents mais présents)")

        # Add specific validation details based on session number
        if seance_num == 1:
            notes_parts.append("Premier cours - Ajustement des seuils de confiance requis")
        elif seance_num == 2:
            notes_parts.append("Problème d'éclairage résolu après 10:00 - Amélioration notable")
        elif seance_num == 3:
            notes_parts.append("Vérification croisée avec feuille d'émargement papier")
        elif seance_num == 4:
            notes_parts.append("Calibration optimale atteinte - Performance stable")
        elif seance_num >= 5:
            notes_parts.append("Validation complète - Données fiables pour analyse statistique")

        # Add overall quality assessment
        notes_parts.append(f"Qualité globale: {quality}")

        # Combine all notes
        full_notes = " | ".join(notes_parts)

        # Select random validator
        validator = random.choice(validators)

        # Validation timestamp (4 hours to 2 days after the session)
        hours_delay = random.randint(4, 48)
        validation_time = seance_date + timedelta(hours=hours_delay)

        # Save ground truth validation to database
        conn = db._get_conn()
        cursor = conn.cursor()

        try:
            cursor.execute('''
                INSERT INTO ground_truth_validations 
                (session_id, fp_count, fn_count, validator, notes, validation_timestamp)
                VALUES (?, ?, ?, ?, ?, ?)
            ''', (
                session_id,
                fp_count,
                fn_count,
                validator,
                full_notes,
                validation_time.strftime('%Y-%m-%d %H:%M:%S')
            ))

            conn.commit()
            total_validations += 1

            print(f"✅ Séance {seance_num}: FP={fp_count}, FN={fn_count} | Validé par: {validator}")

        except Exception as e:
            print(f"❌ Error saving validation for séance {seance_num}: {e}")
        finally:
            conn.close()

    print(f"\n✅ Created {total_validations} ground truth validations")
    print(f"   Average errors decrease over time (shows system learning)")


def print_summary(db: Database):
    """Print summary of generated data"""
    print("\n" + "=" * 70)
    print("📈 DATA GENERATION SUMMARY")
    print("=" * 70)

    # Modules
    modules = db.get_all_modules()
    print(f"\n📚 Modules: {len(modules)}")
    for module in modules:
        print(f"   - {module['module_name']} ({module['module_id']})")
        print(f"     Instructor: {module['instructor']}")
        print(f"     Séances: {module['total_seances']}")

    # Students
    students = db.get_all_students()
    print(f"\n👥 Students: {len(students)}")

    # Sessions
    conn = db._get_conn()
    cursor = conn.cursor()

    cursor.execute('SELECT COUNT(*) FROM sessions')
    total_sessions = cursor.fetchone()[0]
    print(f"\n📅 Sessions: {total_sessions}")

    cursor.execute('SELECT COUNT(*) FROM events')
    total_events = cursor.fetchone()[0]
    print(f"\n📝 Events: {total_events}")

    cursor.execute('SELECT COUNT(*) FROM attendance')
    total_attendance = cursor.fetchone()[0]
    print(f"\n✅ Attendance records: {total_attendance}")

    cursor.execute('SELECT COUNT(*) FROM anomalies')
    total_anomalies = cursor.fetchone()[0]
    print(f"\n⚠️  Anomalies: {total_anomalies}")

    cursor.execute('SELECT COUNT(*) FROM performance_metrics')
    total_metrics = cursor.fetchone()[0]
    print(f"\n📊 Performance metrics: {total_metrics}")

    cursor.execute('SELECT COUNT(*) FROM unknown_faces')
    total_unknown = cursor.fetchone()[0]
    print(f"\n👤 Unknown faces: {total_unknown}")

    # Ground truth validations - NEW!
    cursor.execute('SELECT COUNT(*) FROM ground_truth_validations')
    total_validations = cursor.fetchone()[0]
    print(f"\n✅ Ground truth validations: {total_validations}")

    if total_validations > 0:
        cursor.execute('''
            SELECT 
                AVG(fp_count) as avg_fp,
                AVG(fn_count) as avg_fn,
                SUM(fp_count) as total_fp,
                SUM(fn_count) as total_fn
            FROM ground_truth_validations
        ''')
        validation_stats = cursor.fetchone()
        print(f"   Average FP per session: {validation_stats['avg_fp']:.1f}")
        print(f"   Average FN per session: {validation_stats['avg_fn']:.1f}")
        print(f"   Total corrections needed: {validation_stats['total_fp'] + validation_stats['total_fn']}")

    conn.close()

    print("\n" + "=" * 70)
    print("✅ DATABASE READY FOR POWERBI IMPORT!")
    print("=" * 70)
    print("\nNext steps:")
    print("1. Open PowerBI Desktop")
    print("2. Get Data → SQLite Database")
    print(f"3. Connect to: {DATABASE_FILE}")
    print("4. Import all tables (including ground_truth_validations)")
    print("5. Start building your dashboard!")
    print("\n💡 PowerBI Tips for Ground Truth Validations:")
    print("   - Create trend line showing FP/FN decreasing over time")
    print("   - Build DAX measures: Error_Rate = (FP + FN) / Total_Students")
    print("   - Compare ground truth vs. automated metrics")
    print("   - Show validation quality by validator")
    print("=" * 70)


def main():
    """Main execution"""
    print("\n" + "=" * 70)
    print("🚀 ATTENDANCE DATABASE - SAMPLE DATA GENERATOR")
    print("=" * 70)
    print(f"Database: {DATABASE_FILE}")
    print("=" * 70)

    # Create database instance
    db = Database(DATABASE_FILE)

    # Create backup before populating
    backup_path = db.create_backup()
    print(f"\n💾 Backup created: {backup_path}")

    # Generate data
    create_module(db)
    create_students(db)
    seance_dates = create_seances_and_sessions(db)
    create_attendance_data(db, seance_dates)
    create_performance_metrics(db, seance_dates)
    create_unknown_faces(db, seance_dates)
    create_ground_truth_validations(db, seance_dates)  # ✅ NEW: Ground truth validations

    # Print summary
    print_summary(db)


if __name__ == "__main__":
    main()