# ui/validation_ui.py
"""
Validation UI - Enhanced with Unknown Face Management - SECURITY HARDENED
"""

# ✅ FIX IMPORTS
import sys
from pathlib import Path
project_root = Path(__file__).parent.parent
if str(project_root) not in sys.path:
    sys.path.insert(0, str(project_root))

# Now your existing imports
from data.database import Database
from ui.unknown_face_manager import UnknownFaceManager

from security.validators import (
    validate_positive_integer,
    validate_text_input,
    validate_validation_status,
    ValidationError
)

from core.secure_logger import SecureLogger
from config.settings import LOGS_DIR

# ✅ KEEP THE REST OF THE FILE AS IS


class ValidationUI:
    """Interactive UI for validating attendance anomalies and unknown faces"""

    def __init__(self, database: Database):
        self.db = database
        self.unknown_manager = UnknownFaceManager(database)
        self.logger = SecureLogger(LOGS_DIR)

    def show_menu(self):
        """Main validation menu"""
        while True:
            print("\n" + "="*60)
            print("   🔍 VALIDATION MENU")
            print("="*60)
            print("1. View Pending Anomalies")
            print("2. Validate Single Anomaly")
            print("3. Batch Validate Anomalies")
            print("4. View Validated Anomalies")
            print("5. 👤 Manage Unknown Faces")
            print("6. Statistics")
            print("7. Exit")
            print("="*60)

            choice = input("\nChoice: ").strip()

            if choice == '1':
                self._view_pending_anomalies()
            elif choice == '2':
                self._validate_single_anomaly()
            elif choice == '3':
                self._batch_validate()
            elif choice == '4':
                self._view_validated_anomalies()
            elif choice == '5':
                self.unknown_manager.show_menu()
            elif choice == '6':
                self._show_statistics()
            elif choice == '7':
                # ✅ ADD THIS: Before exiting, offer ground truth validation
                # Get current session_id (you'll need to pass this to ValidationUI)
                if hasattr(self, 'current_session_id') and self.current_session_id:
                    from core.face_recognition import FaceRecognizer
                    recognizer = FaceRecognizer()
                    self.prompt_ground_truth_metrics(self.current_session_id, recognizer)
                break
            else:
                print("❌ Invalid choice")

    def _view_pending_anomalies(self):
        """View all pending anomalies"""
        conn = self.db._get_conn()
        cursor = conn.cursor()

        cursor.execute('''
            SELECT * FROM anomalies
            WHERE statut_validation = 'En attente'
            ORDER BY date_detection DESC, heure_detection DESC
        ''')

        anomalies = cursor.fetchall()
        conn.close()

        if not anomalies:
            print("\n✅ No pending anomalies")
            return

        print(f"\n📋 {len(anomalies)} Pending Anomalies:\n")
        print(f"{'ID':<5} {'Student':<15} {'Type':<25} {'Date':<12} {'Time':<10}")
        print("-" * 80)

        for a in anomalies:
            print(f"{a['id']:<5} {a['nom']:<15} {a['type_anomalie']:<25} "
                  f"{a['date_detection']:<12} {a['heure_detection']:<10}")

    def _validate_single_anomaly(self):
        """Validate a single anomaly - SECURITY HARDENED"""
        self._view_pending_anomalies()

        # ✅ Validate anomaly ID input
        while True:
            anomaly_id_input = input("\n🔍 ID de l'anomalie à valider: ").strip()
            
            try:
                anomaly_id = validate_positive_integer(anomaly_id_input, "Anomaly ID")
                break
            except ValidationError as e:
                print(f"❌ {e}")
                retry = input("Try again? (y/n): ").strip().lower()
                if retry != 'y':
                    return

        # Get anomaly details
        conn = self.db._get_conn()
        cursor = conn.cursor()
        cursor.execute('SELECT * FROM anomalies WHERE id = ?', (anomaly_id,))
        anomaly = cursor.fetchone()

        if not anomaly:
            print("❌ Anomalie introuvable")
            conn.close()
            return

        # Display details
        print("\n" + "="*60)
        print(f"   Anomalie #{anomaly_id}")
        print("="*60)
        print(f"Étudiant:         {anomaly['nom']}")
        print(f"Type:             {anomaly['type_anomalie']}")
        print(f"Description:      {anomaly['description']}")
        print(f"Date:             {anomaly['date_detection']}")
        print(f"Heure:            {anomaly['heure_detection']}")
        print(f"Action suggérée:  {anomaly['action_recommandee']}")
        print("="*60)

        print("\n📝 Décision:")
        print("1. Validé (anomalie réelle)")
        print("2. Rejeté (faux positif)")
        print("3. Corrigé (corrigé manuellement)")
        print("4. En attente (besoin plus d'information)")

        # ✅ Validate decision input
        while True:
            decision = input("\nChoix (1-4): ").strip()
            
            try:
                status = validate_validation_status(decision)
                break
            except ValidationError as e:
                print(f"❌ {e}")
                continue

        # ✅ Validate comment input
        while True:
            comment_raw = input("💬 Commentaire: ").strip()
            
            try:
                comment = validate_text_input(
                    comment_raw,
                    field_name="Comment",
                    max_length=500,
                    allow_empty=True
                )
                break
            except ValidationError as e:
                print(f"❌ {e}")
                retry = input("Try again? (y/n): ").strip().lower()
                if retry != 'y':
                    conn.close()
                    return

        # ✅ Validate validator name
        while True:
            validator_raw = input("👤 Votre nom: ").strip()
            
            try:
                validator = validate_text_input(
                    validator_raw,
                    field_name="Validator name",
                    max_length=100,
                    min_length=2
                )
                break
            except ValidationError as e:
                print(f"❌ {e}")
                continue

        from datetime import datetime
        validation_date = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        # Update anomaly status
        cursor.execute('''
            UPDATE anomalies
            SET statut_validation = ?,
                commentaire_validation = ?,
                validateur = ?,
                date_validation = ?
            WHERE id = ?
        ''', (status, comment, validator, validation_date, anomaly_id))

        conn.commit()
        conn.close()

        # ✅ Log the validation
        self.logger.log_validation(
            anomaly_id=anomaly_id,
            validator=validator,
            action=status
        )

        print(f"\n✅ Anomalie #{anomaly_id} marquée comme {status}")

    def _batch_validate(self):
        """Batch validate similar anomalies - SECURITY HARDENED"""
        print("\n🔍 Batch Validation")

        conn = self.db._get_conn()
        cursor = conn.cursor()

        cursor.execute('''
            SELECT DISTINCT type_anomalie, COUNT(*) as count
            FROM anomalies
            WHERE statut_validation = 'En attente'
            GROUP BY type_anomalie
        ''')

        types = cursor.fetchall()

        if not types:
            print("\n✅ No pending anomalies")
            conn.close()
            return

        print("\nAnomaly Types:")
        for i, t in enumerate(types, 1):
            print(f"{i}. {t['type_anomalie']} ({t['count']} cases)")

        # ✅ Validate type selection
        while True:
            choice = input("\nSelect type to batch validate (number): ").strip()
            
            try:
                idx = validate_positive_integer(choice, "Type number") - 1
                if 0 <= idx < len(types):
                    selected_type = types[idx]['type_anomalie']
                    break
                else:
                    print(f"❌ Number must be between 1 and {len(types)}")
                    continue
            except ValidationError as e:
                print(f"❌ {e}")
                retry = input("Try again? (y/n): ").strip().lower()
                if retry != 'y':
                    conn.close()
                    return

        print(f"\n📋 Batch validating all '{selected_type}' anomalies")

        print("\n📝 Décision for all:")
        print("1. Validé (toutes réelles)")
        print("2. Rejeté (tous faux positifs)")
        print("3. Cancel")

        # ✅ Validate batch decision
        while True:
            decision = input("\nChoix (1-3): ").strip()
            
            if decision == '3':
                conn.close()
                return
            
            try:
                if decision == '1':
                    status = "Validé"
                    break
                elif decision == '2':
                    status = "Rejeté"
                    break
                else:
                    print("❌ Choice must be 1, 2, or 3")
                    continue
            except Exception as e:
                print(f"❌ {e}")
                continue

        # ✅ Validate comment
        while True:
            comment_raw = input("💬 Commentaire (appliqué à tous): ").strip()
            
            try:
                comment = validate_text_input(
                    comment_raw,
                    field_name="Comment",
                    max_length=500,
                    allow_empty=True
                )
                break
            except ValidationError as e:
                print(f"❌ {e}")
                retry = input("Try again? (y/n): ").strip().lower()
                if retry != 'y':
                    conn.close()
                    return

        # ✅ Validate validator name
        while True:
            validator_raw = input("👤 Votre nom: ").strip()
            
            try:
                validator = validate_text_input(
                    validator_raw,
                    field_name="Validator name",
                    max_length=100,
                    min_length=2
                )
                break
            except ValidationError as e:
                print(f"❌ {e}")
                continue

        from datetime import datetime
        validation_date = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        # Update all anomalies of this type
        cursor.execute('''
            UPDATE anomalies
            SET statut_validation = ?,
                commentaire_validation = ?,
                validateur = ?,
                date_validation = ?
            WHERE type_anomalie = ? AND statut_validation = 'En attente'
        ''', (status, comment, validator, validation_date, selected_type))

        count = cursor.rowcount
        conn.commit()
        conn.close()

        # ✅ Log batch validation
        self.logger.log_security_event("BATCH_VALIDATION", {
            "type": selected_type,
            "count": count,
            "validator": validator,
            "action": status
        })

        print(f"\n✅ {count} anomalies marquées comme {status}")

    def _view_validated_anomalies(self):
        """View already validated anomalies"""
        conn = self.db._get_conn()
        cursor = conn.cursor()

        cursor.execute('''
            SELECT * FROM anomalies
            WHERE statut_validation != 'En attente'
            ORDER BY date_validation DESC
            LIMIT 50
        ''')

        anomalies = cursor.fetchall()
        conn.close()

        if not anomalies:
            print("\n✅ No validated anomalies")
            return

        print(f"\n📋 Last {len(anomalies)} Validated Anomalies:\n")
        print(f"{'ID':<5} {'Student':<15} {'Type':<20} {'Status':<12} {'Validator':<15}")
        print("-" * 80)

        for a in anomalies:
            print(f"{a['id']:<5} {a['nom']:<15} {a['type_anomalie']:<20} "
                  f"{a['statut_validation']:<12} {a['validateur'] if a['validateur'] else 'N/A':<15}")

    def _show_statistics(self):
        """Show validation statistics"""
        conn = self.db._get_conn()
        cursor = conn.cursor()

        # Pending count
        cursor.execute("SELECT COUNT(*) FROM anomalies WHERE statut_validation = 'En attente'")
        pending = cursor.fetchone()[0]

        # Validated count by status
        cursor.execute('''
            SELECT statut_validation, COUNT(*) as count
            FROM anomalies
            WHERE statut_validation != 'En attente'
            GROUP BY statut_validation
        ''')

        validated_stats = cursor.fetchall()

        # Unknown faces stats
        cursor.execute("SELECT COUNT(*) FROM unknown_faces WHERE validated = 0")
        pending_unknown = cursor.fetchone()[0]

        cursor.execute("SELECT COUNT(*) FROM unknown_faces WHERE validated = 1")
        validated_unknown = cursor.fetchone()[0]

        conn.close()

        print("\n" + "="*60)
        print("   📊 VALIDATION STATISTICS")
        print("="*60)

        print("\n🔍 Anomalies:")
        print(f"   Pending:    {pending}")

        if validated_stats:
            print("\n   Validated:")
            for stat in validated_stats:
                print(f"      - {stat['statut_validation']}: {stat['count']}")

        print("\n👤 Unknown Faces:")
        print(f"   Pending:    {pending_unknown}")
        print(f"   Validated:  {validated_unknown}")

        print("\n" + "="*60)

    def prompt_ground_truth_metrics(self, session_id: str, recognizer) -> None:
        """
        Prompt professor to provide FP/FN counts for full metrics calculation

        This is called AFTER anomaly validation is complete
        """
        print("\n" + "=" * 70)
        print("   🎯 GROUND TRUTH VALIDATION (Optional)")
        print("=" * 70)
        print("\nYou can now calculate FULL performance metrics by providing:")
        print("  📊 False Positive (FP) count = Students marked PRESENT but were ABSENT")
        print("  📊 False Negative (FN) count = Students marked ABSENT but were PRESENT")
        print("\nThis enables calculation of:")
        print("  ✅ Recall (completeness of detection)")
        print("  ✅ F1-Score (balanced performance)")
        print("  ✅ Accuracy (overall correctness)")
        print("  ✅ Specificity (true negative rate)")
        print("\n" + "=" * 70)

        choice = input("\nCalculate full metrics with ground truth? (y/n): ").strip().lower()

        if choice != 'y':
            print("⏭️  Keeping basic metrics only (Precision + Detection Rate)")
            return

        print("\n📋 Enter Ground Truth Data:")
        print("-" * 70)

        # Get FP count
        while True:
            fp_input = input(
                "\n❌ False Positives (FP) - How many students were marked PRESENT but were actually ABSENT? ").strip()
            try:
                fp_count = int(fp_input)
                if fp_count < 0:
                    print("   ⚠️ Count cannot be negative")
                    continue
                break
            except ValueError:
                print("   ⚠️ Please enter a valid number")

        # Get FN count
        while True:
            fn_input = input(
                "\n❌ False Negatives (FN) - How many students were marked ABSENT but were actually PRESENT? ").strip()
            try:
                fn_count = int(fn_input)
                if fn_count < 0:
                    print("   ⚠️ Count cannot be negative")
                    continue
                break
            except ValueError:
                print("   ⚠️ Please enter a valid number")

        # Confirmation
        print("\n" + "=" * 70)
        print("   📊 GROUND TRUTH SUMMARY")
        print("=" * 70)
        print(f"False Positives (FP): {fp_count}")
        print(f"False Negatives (FN): {fn_count}")
        print("=" * 70)

        confirm = input("\nConfirm these values? (y/n): ").strip().lower()

        if confirm != 'y':
            print("❌ Ground truth validation cancelled")
            return

        # Calculate full metrics
        print("\n📈 Calculating full metrics with ground truth...")

        try:
            full_metrics = recognizer.calculate_performance_metrics(
                self.db,
                session_id,
                use_ground_truth=True,
                fp_count=fp_count,
                fn_count=fn_count
            )

            if full_metrics:
                # Update metrics in database
                self.db.save_performance_metrics(session_id, full_metrics)
                print("\n✅ Full metrics calculated and saved successfully!")

                # Save ground truth counts for record
                self._save_ground_truth_record(session_id, fp_count, fn_count)

            else:
                print("\n⚠️ Failed to calculate full metrics")

        except Exception as e:
            print(f"\n❌ Error calculating full metrics: {e}")
            self.logger.log_error("METRICS_CALCULATION", "Failed to calculate full metrics", e)

    def _save_ground_truth_record(self, session_id: str, fp_count: int, fn_count: int):
        """Save ground truth validation record"""
        from datetime import datetime

        validator = input("\n👤 Your name (validator): ").strip()
        notes = input("📝 Notes (optional): ").strip()

        conn = self.db._get_conn()
        cursor = conn.cursor()

        # Create ground_truth table if it doesn't exist
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS ground_truth_validations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL,
                fp_count INTEGER NOT NULL,
                fn_count INTEGER NOT NULL,
                validator TEXT,
                notes TEXT,
                validation_timestamp TEXT NOT NULL,
                FOREIGN KEY (session_id) REFERENCES sessions(session_id)
            )
        ''')

        # Insert record
        cursor.execute('''
            INSERT INTO ground_truth_validations 
            (session_id, fp_count, fn_count, validator, notes, validation_timestamp)
            VALUES (?, ?, ?, ?, ?, ?)
        ''', (session_id, fp_count, fn_count, validator, notes, datetime.now().isoformat()))

        conn.commit()
        conn.close()

        print(f"✅ Ground truth record saved (Validator: {validator})")



# ============================================
# MAIN ENTRY POINT FOR STANDALONE USAGE
# ============================================

if __name__ == "__main__":
    from pathlib import Path
    from config.settings import DATABASE_FILE

    print("\n🔍 Attendance Validation System\n")

    db = Database(DATABASE_FILE)
    ui = ValidationUI(db)

    ui.show_menu()
