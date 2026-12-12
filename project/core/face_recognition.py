# core/face_recognition.py
"""
Face recognition engine with TWO-MODE Performance Metrics - FIXED
✅ Option 1: Basic metrics (Precision, Detection Rate) - No ground truth
✅ Option 2: Full metrics (Precision, Recall, F1, Accuracy) - With FP/FN counts
✅ FIXED: Added transaction locking to prevent race conditions
✅ FIXED: Added robust error handling
"""

import sys
from pathlib import Path

project_root = Path(__file__).parent.parent
if str(project_root) not in sys.path:
    sys.path.insert(0, str(project_root))

import face_recognition
import numpy as np
import cv2
from typing import List, Optional

from config.settings import (
    KNOWN_FACES_DIR, FACE_DETECTION_MODEL, FACE_SCALE,
    RECOGNITION_TOLERANCE_STRICT,
    RECOGNITION_TOLERANCE_NORMAL,
    RECOGNITION_TOLERANCE_LOOSE
)
from data.models import FaceResult, ConfidenceLevel


class FaceRecognizer:
    """Face detection and recognition with two-mode performance metrics - FIXED"""

    def __init__(self):
        self.known_encodings = []
        self.known_names = []
        self.scale = FACE_SCALE

        # Store thresholds
        self.tolerance_strict = RECOGNITION_TOLERANCE_STRICT
        self.tolerance_normal = RECOGNITION_TOLERANCE_NORMAL
        self.tolerance_loose = RECOGNITION_TOLERANCE_LOOSE

        self._load_faces()

    def _load_faces(self):
        """Load known faces from directory"""
        if not KNOWN_FACES_DIR.exists():
            print(f"⚠️ Directory not found: {KNOWN_FACES_DIR}")
            return

        print("\n📂 Loading faces...")

        for person_dir in KNOWN_FACES_DIR.iterdir():
            if not person_dir.is_dir():
                continue

            person_name = person_dir.name
            count = 0

            for img_file in person_dir.iterdir():
                if img_file.suffix.lower() not in ['.jpg', '.jpeg', '.png']:
                    continue

                try:
                    img = face_recognition.load_image_file(str(img_file))
                    encodings = face_recognition.face_encodings(img)

                    if encodings:
                        self.known_encodings.append(encodings[0])
                        self.known_names.append(person_name)
                        count += 1
                except Exception as e:
                    print(f"   ⚠️ Error: {img_file.name}: {e}")

            if count > 0:
                print(f"   ✅ {person_name}: {count} images")

        print(f"\n✅ Total faces loaded: {len(self.known_names)}\n")

    def identify_faces(self, frame: np.ndarray) -> List[FaceResult]:
        """Detect and identify faces in frame with adaptive confidence levels"""
        # Resize for speed
        small = cv2.resize(frame, (0, 0), fx=self.scale, fy=self.scale)
        rgb = cv2.cvtColor(small, cv2.COLOR_BGR2RGB)

        # Detect faces
        locations = face_recognition.face_locations(rgb, model=FACE_DETECTION_MODEL)
        encodings = face_recognition.face_encodings(rgb, locations)

        results = []

        for encoding, location in zip(encodings, locations):
            # Scale back coordinates
            top, right, bottom, left = [int(coord / self.scale) for coord in location]
            center_x = (left + right) // 2

            # Initialize as unknown
            name = "Unknown"
            confidence = 0.0
            is_known = False
            confidence_level = ConfidenceLevel.UNKNOWN

            if self.known_encodings:
                # Calculate distances to all known faces
                distances = face_recognition.face_distance(self.known_encodings, encoding)
                best_idx = np.argmin(distances)
                best_distance = distances[best_idx]

                # Adaptive thresholding logic
                if best_distance < self.tolerance_strict:
                    name = self.known_names[best_idx]
                    confidence = 1.0 - best_distance
                    is_known = True
                    confidence_level = ConfidenceLevel.HIGH

                elif best_distance < self.tolerance_normal:
                    name = self.known_names[best_idx]
                    confidence = 1.0 - best_distance
                    is_known = True
                    confidence_level = ConfidenceLevel.MEDIUM

                elif best_distance < self.tolerance_loose:
                    name = self.known_names[best_idx]
                    confidence = 1.0 - best_distance
                    is_known = True
                    confidence_level = ConfidenceLevel.LOW

                else:
                    name = "Unknown"
                    confidence = 0.0
                    is_known = False
                    confidence_level = ConfidenceLevel.UNKNOWN

            results.append(FaceResult(
                name=name,
                location=(top, right, bottom, left),
                confidence=confidence,
                center_x=center_x,
                is_known=is_known,
                confidence_level=confidence_level
            ))

        return results

    def recognize_faces(self, frame: np.ndarray) -> List[FaceResult]:
        """Alias for identify_faces() for backward compatibility"""
        return self.identify_faces(frame)

    def get_student_list(self) -> List[str]:
        """Get unique student names"""
        return list(set(self.known_names))

    def reload_faces(self):
        """Reload known faces from directory"""
        self.known_encodings = []
        self.known_names = []
        self._load_faces()
        print("🔄 Face database reloaded")

    # =============================
    # OPTION 1: BASIC METRICS (NO GROUND TRUTH) - FIXED
    # =============================

    def calculate_basic_metrics(self, db: 'Database', session_id: str) -> dict:
        """
        Option 1: Calculate basic metrics WITHOUT ground truth
        ✅ FIXED: Added transaction locking to prevent race conditions

        Calculates:
        - Precision (estimated from confidence levels)
        - Detection Rate (% of registered students detected)
        - Estimated TP/FP counts

        Returns:
            dict: Basic performance metrics
        """
        conn = db._get_conn()
        
        try:
            # ✅ FIXED: Start exclusive transaction to prevent race conditions
            conn.execute("BEGIN EXCLUSIVE")
            cursor = conn.cursor()

            # Get all events for this session
            cursor.execute('''
                SELECT confidence_level FROM events WHERE session_id = ?
            ''', (session_id,))
            events = cursor.fetchall()

            # Get total registered students
            cursor.execute('SELECT COUNT(*) FROM students')
            total_students = cursor.fetchone()[0]

            # Get unique students detected
            cursor.execute('''
                SELECT COUNT(DISTINCT nom) FROM events 
                WHERE session_id = ? AND nom != 'Unknown'
            ''', (session_id,))
            detected_students = cursor.fetchone()[0]

            conn.commit()  # Release lock

        except Exception as e:
            conn.rollback()
            raise
        finally:
            conn.close()

        if not events:
            print("⚠️ No events found for basic metrics calculation")
            return {
                'mode': 'basic',
                'precision': 0.0,
                'detection_rate': 0.0,
                'estimated_tp': 0,
                'estimated_fp': 0,
                'total_detections': 0,
                'total_students': total_students,
                'students_detected': 0,
                'high_confidence_pct': 0.0,
                'medium_confidence_pct': 0.0,
                'low_confidence_pct': 0.0,
                'unknown_pct': 0.0,
                'meets_cdc_requirement': False
            }

        # Count by confidence level
        high_conf = sum(1 for e in events if e['confidence_level'] == 'HIGH_CONFIDENCE')
        medium_conf = sum(1 for e in events if e['confidence_level'] == 'MEDIUM_CONFIDENCE')
        low_conf = sum(1 for e in events if e['confidence_level'] == 'LOW_CONFIDENCE_FLAG')
        unknown_conf = sum(1 for e in events if e['confidence_level'] == 'UNKNOWN')

        total = len(events)

        # Calculate percentages
        high_pct = (high_conf / total * 100) if total > 0 else 0
        medium_pct = (medium_conf / total * 100) if total > 0 else 0
        low_pct = (low_conf / total * 100) if total > 0 else 0
        unknown_pct = (unknown_conf / total * 100) if total > 0 else 0

        # Estimate TP and FP from confidence levels
        estimated_tp = high_conf + medium_conf
        estimated_fp = low_conf + unknown_conf

        # Calculate Precision (CDC requirement: ≥95%)
        if estimated_tp + estimated_fp > 0:
            precision = estimated_tp / (estimated_tp + estimated_fp)
        else:
            precision = 0.0

        # Calculate Detection Rate
        detection_rate = detected_students / total_students if total_students > 0 else 0.0

        metrics = {
            'mode': 'basic',
            'precision': round(precision, 4),
            'detection_rate': round(detection_rate, 4),
            'estimated_tp': int(estimated_tp),
            'estimated_fp': int(estimated_fp),
            'total_detections': int(total),
            'total_students': int(total_students),
            'students_detected': int(detected_students),
            'high_confidence_pct': round(high_pct, 2),
            'medium_confidence_pct': round(medium_pct, 2),
            'low_confidence_pct': round(low_pct, 2),
            'unknown_pct': round(unknown_pct, 2),
            'meets_cdc_requirement': precision >= 0.95,
            'recall': 0.0,  # Not calculated without ground truth
            'f1_score': 0.0,  # Not calculated without ground truth
            'accuracy': 0.0,  # Not calculated without ground truth
            'true_positives': 0,
            'false_positives': 0,
            'false_negatives': 0,
            'true_negatives': 0
        }

        print("\n" + "="*60)
        print("   📊 OPTION 1: BASIC METRICS (No Ground Truth)")
        print("="*60)
        print(f"✅ Precision: {precision*100:.2f}% {'✅ CDC OK' if precision >= 0.95 else '❌ CDC FAIL'} (≥95% required)")
        print(f"✅ Detection Rate: {detection_rate*100:.2f}% ({detected_students}/{total_students} students)")
        print(f"✅ Estimated TP: {estimated_tp}")
        print(f"✅ Estimated FP: {estimated_fp}")
        print(f"\n📈 Confidence Distribution:")
        print(f"   HIGH: {high_conf} ({high_pct:.1f}%)")
        print(f"   MEDIUM: {medium_conf} ({medium_pct:.1f}%)")
        print(f"   LOW: {low_conf} ({low_pct:.1f}%)")
        print(f"   UNKNOWN: {unknown_conf} ({unknown_pct:.1f}%)")
        print("="*60)
        print("ℹ️  For full metrics (Recall, F1, Accuracy), validate ground truth")
        print("="*60 + "\n")

        return metrics

    # =============================
    # OPTION 2: FULL METRICS (WITH GROUND TRUTH)
    # =============================

    def calculate_full_metrics(self, db: 'Database', session_id: str,
                               fp_count: int, fn_count: int) -> dict:
        """
        Option 2: Calculate FULL metrics WITH ground truth

        Professor provides:
        - fp_count: Number of False Positives (marked present but were absent)
        - fn_count: Number of False Negatives (marked absent but were present)

        Returns:
            dict: Complete performance metrics
        """
        conn = db._get_conn()
        
        try:
            # Start exclusive transaction
            conn.execute("BEGIN EXCLUSIVE")
            cursor = conn.cursor()

            # Get attendance records
            cursor.execute('''
                SELECT COUNT(*) FROM attendance 
                WHERE session_id = ? AND statut IN ('Présent', 'En retard', 'Partial_S1', 'Partial_S2')
            ''', (session_id,))
            detected_present = cursor.fetchone()[0]

            cursor.execute('''
                SELECT COUNT(*) FROM attendance 
                WHERE session_id = ? AND statut = 'Absent'
            ''', (session_id,))
            detected_absent = cursor.fetchone()[0]

            cursor.execute('SELECT COUNT(*) FROM students')
            total_students = cursor.fetchone()[0]
            
            # Get confidence distribution
            cursor.execute('''
                SELECT confidence_level, COUNT(*) as count
                FROM events 
                WHERE session_id = ?
                GROUP BY confidence_level
            ''', (session_id,))
            conf_dist = {row['confidence_level']: row['count'] for row in cursor.fetchall()}

            conn.commit()

        except Exception as e:
            conn.rollback()
            raise
        finally:
            conn.close()

        # Calculate confusion matrix from ground truth
        tp = detected_present - fp_count  # Remove false positives
        fp = fp_count
        fn = fn_count
        tn = detected_absent - fn_count  # Remove false negatives

        # Ensure no negative values
        tp = max(0, tp)
        tn = max(0, tn)

        # Calculate all metrics
        precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
        recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
        f1_score = 2 * (precision * recall) / (precision + recall) if (precision + recall) > 0 else 0.0
        
        total = tp + fp + fn + tn
        accuracy = (tp + tn) / total if total > 0 else 0.0
        specificity = tn / (tn + fp) if (tn + fp) > 0 else 0.0

        # Get confidence percentages
        total_events = sum(conf_dist.values())
        high_pct = (conf_dist.get('HIGH_CONFIDENCE', 0) / total_events * 100) if total_events > 0 else 0
        medium_pct = (conf_dist.get('MEDIUM_CONFIDENCE', 0) / total_events * 100) if total_events > 0 else 0
        low_pct = (conf_dist.get('LOW_CONFIDENCE_FLAG', 0) / total_events * 100) if total_events > 0 else 0
        unknown_pct = (conf_dist.get('UNKNOWN', 0) / total_events * 100) if total_events > 0 else 0

        metrics = {
            'mode': 'full',
            'precision': round(precision, 4),
            'recall': round(recall, 4),
            'f1_score': round(f1_score, 4),
            'accuracy': round(accuracy, 4),
            'specificity': round(specificity, 4),
            'true_positives': int(tp),
            'false_positives': int(fp),
            'false_negatives': int(fn),
            'true_negatives': int(tn),
            'total_students': int(total_students),
            'detected_present': int(detected_present),
            'detected_absent': int(detected_absent),
            'meets_cdc_requirement': precision >= 0.95,
            'high_confidence_pct': round(high_pct, 2),
            'medium_confidence_pct': round(medium_pct, 2),
            'low_confidence_pct': round(low_pct, 2),
            'unknown_pct': round(unknown_pct, 2),
            'total_detections': total_events
        }

        print("\n" + "="*60)
        print("   📊 OPTION 2: FULL METRICS (With Ground Truth)")
        print("="*60)
        print(f"✅ Precision: {precision*100:.2f}% {'✅ CDC OK' if precision >= 0.95 else '❌ CDC FAIL'}")
        print(f"✅ Recall: {recall*100:.2f}%")
        print(f"✅ F1-Score: {f1_score*100:.2f}%")
        print(f"✅ Accuracy: {accuracy*100:.2f}%")
        print(f"✅ Specificity: {specificity*100:.2f}%")
        print(f"\n📈 Confusion Matrix:")
        print(f"   TP (True Positive): {tp}")
        print(f"   FP (False Positive): {fp}")
        print(f"   FN (False Negative): {fn}")
        print(f"   TN (True Negative): {tn}")
        print(f"\n📊 Detection Summary:")
        print(f"   Detected Present: {detected_present}")
        print(f"   Detected Absent: {detected_absent}")
        print(f"   Total Students: {total_students}")
        print("="*60 + "\n")

        return metrics

    # =============================
    # UNIFIED INTERFACE
    # =============================

    def calculate_performance_metrics(self, db: 'Database', session_id: str,
                                      use_ground_truth: bool = False,
                                      fp_count: Optional[int] = None,
                                      fn_count: Optional[int] = None) -> dict:
        """
        Unified interface for calculating performance metrics

        Args:
            db: Database instance
            session_id: Session to analyze
            use_ground_truth: If True, calculate full metrics
            fp_count: False Positive count (required if use_ground_truth=True)
            fn_count: False Negative count (required if use_ground_truth=True)

        Returns:
            dict: Performance metrics (basic or full)
        """
        if use_ground_truth:
            if fp_count is None or fn_count is None:
                raise ValueError("fp_count and fn_count required for full metrics")
            return self.calculate_full_metrics(db, session_id, fp_count, fn_count)
        else:
            return self.calculate_basic_metrics(db, session_id)
