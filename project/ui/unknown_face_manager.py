# ui/unknown_face_manager.py
"""
Unknown Face Management UI - SECURITY HARDENED
"""

# ✅ FIX IMPORTS
import sys
from pathlib import Path
project_root = Path(__file__).parent.parent
if str(project_root) not in sys.path:
    sys.path.insert(0, str(project_root))

# Now your existing imports
import cv2
import shutil
from datetime import datetime

from data.database import Database
from config.settings import (
    KNOWN_FACES_DIR,
    UNKNOWN_FACES_DIR,
    MAX_IMAGE_SIZE_MB,
    LOGS_DIR
)

from security.validators import (
    sanitize_student_name,
    sanitize_filename,
    validate_file_path,
    validate_positive_integer,
    validate_text_input,
    validate_file_size,
    ValidationError
)

from core.secure_logger import SecureLogger

# ✅ KEEP THE REST OF THE FILE AS IS


class UnknownFaceManager:
    """Manage unknown face workflow - Review, Add, or Dismiss"""

    def __init__(self, database: Database):
        self.db = database
        self.logger = SecureLogger(LOGS_DIR)

    def show_menu(self):
        """Main menu for unknown face management"""
        while True:
            print("\n" + "="*60)
            print("   👤 UNKNOWN FACE MANAGEMENT")
            print("="*60)
            print("1. View Pending Unknown Faces")
            print("2. Review and Process Unknown Faces")
            print("3. View All Unknown Faces (Including Validated)")
            print("4. Statistics")
            print("5. Back to Main Menu")
            print("="*60)

            choice = input("\nChoice: ").strip()

            if choice == '1':
                self._view_pending_unknown_faces()
            elif choice == '2':
                self._process_unknown_faces()
            elif choice == '3':
                self._view_all_unknown_faces()
            elif choice == '4':
                self._show_statistics()
            elif choice == '5':
                break
            else:
                print("❌ Invalid choice")

    def _view_pending_unknown_faces(self):
        """View all unvalidated unknown faces"""
        unknown_faces = self.db.get_unknown_faces(pending_only=True)

        if not unknown_faces:
            print("\n✅ No pending unknown faces")
            return

        print(f"\n📋 {len(unknown_faces)} Pending Unknown Faces:\n")
        print(f"{'ID':<5} {'Session':<25} {'Date':<12} {'Time':<10} {'Image':<15}")
        print("-" * 80)

        for face in unknown_faces:
            has_image = "✅ Yes" if face['image_path'] and Path(face['image_path']).exists() else "❌ No"
            print(f"{face['id']:<5} {face['session_id']:<25} {face['detection_date']:<12} "
                  f"{face['detection_time']:<10} {has_image:<15}")

    def _view_all_unknown_faces(self):
        """View all unknown faces including validated ones"""
        unknown_faces = self.db.get_unknown_faces()

        if not unknown_faces:
            print("\n✅ No unknown faces recorded")
            return

        print(f"\n📋 All Unknown Faces ({len(unknown_faces)} total):\n")
        print(f"{'ID':<5} {'Session':<25} {'Date':<12} {'Status':<12} {'Action':<15}")
        print("-" * 80)

        for face in unknown_faces:
            status = "Validated" if face['validated'] else "Pending"
            action = face['validation_action'] if face['validation_action'] else "N/A"
            print(f"{face['id']:<5} {face['session_id']:<25} {face['detection_date']:<12} "
                  f"{status:<12} {action:<15}")

    def _process_unknown_faces(self):
        """Process unknown faces one by one"""
        unknown_faces = self.db.get_unknown_faces(pending_only=True)

        if not unknown_faces:
            print("\n✅ No pending unknown faces to process")
            return

        print(f"\n🔍 Processing {len(unknown_faces)} unknown faces...\n")

        for face in unknown_faces:
            self._process_single_face(face)

            if len(unknown_faces) > 1:
                continue_choice = input("\n➡️  Continue to next face? (y/n): ").strip().lower()
                if continue_choice != 'y':
                    break

        print("\n✅ Processing complete")

    def _process_single_face(self, face: dict):
        """Process a single unknown face"""
        print("\n" + "="*60)
        print(f"   Unknown Face ID: {face['id']}")
        print("="*60)
        print(f"Session:  {face['session_id']}")
        print(f"Date:     {face['detection_date']}")
        print(f"Time:     {face['detection_time']}")
        print(f"Image:    {face['image_path'] if face['image_path'] else 'No image saved'}")
        print("="*60)

        # Display image if available
        if face['image_path'] and Path(face['image_path']).exists():
            self._display_face_image(face['image_path'])

        print("\n📝 Actions:")
        print("1. Add as New Student")
        print("2. Add to Existing Student")
        print("3. Dismiss as Noise/False Detection")
        print("4. Dismiss as Visitor (Non-Student)")
        print("5. Skip (Process Later)")

        action = input("\nChoice (1-5): ").strip()

        if action == '1':
            self._add_as_new_student(face)
        elif action == '2':
            self._add_to_existing_student(face)
        elif action == '3':
            self._dismiss_face(face, "Noise/False Detection")
        elif action == '4':
            self._dismiss_face(face, "Visitor (Non-Student)")
        elif action == '5':
            print("⏭️  Skipped")
        else:
            print("❌ Invalid choice")

    def _display_face_image(self, image_path: str):
        """Display the unknown face image"""
        try:
            img = cv2.imread(image_path)
            if img is not None:
                # Resize for better visibility
                scale = 2.0
                width = int(img.shape[1] * scale)
                height = int(img.shape[0] * scale)
                img_resized = cv2.resize(img, (width, height), interpolation=cv2.INTER_CUBIC)

                cv2.imshow("Unknown Face - Press any key to close", img_resized)
                cv2.waitKey(0)
                cv2.destroyAllWindows()
            else:
                print("⚠️ Could not load image")
        except Exception as e:
            print(f"⚠️ Error displaying image: {e}")

    def _add_as_new_student(self, face: dict):
        """Add unknown face as a new student - SECURITY HARDENED"""
        print("\n➕ Adding as New Student")

        # ✅ Validate student name input
        while True:
            student_name_raw = input("Enter student name (e.g., John_Doe): ").strip()
            
            try:
                student_name = sanitize_student_name(student_name_raw)
                break  # Valid name, exit loop
            except ValidationError as e:
                print(f"❌ {e}")
                retry = input("Try again? (y/n): ").strip().lower()
                if retry != 'y':
                    return

        # ✅ Validate directory path before creation
        try:
            student_dir = KNOWN_FACES_DIR / student_name
            student_dir = validate_file_path(student_dir, KNOWN_FACES_DIR)
            student_dir.mkdir(parents=True, exist_ok=True)
        except ValidationError as e:
            print(f"❌ Security error: {e}")
            self.logger.log_error("PATH_VALIDATION", f"Invalid student directory: {e}")
            return
        except Exception as e:
            print(f"❌ Error creating directory: {e}")
            self.logger.log_error("DIRECTORY_CREATION", f"Failed to create directory: {e}", e)
            return

        # ✅ Validate and copy image
        if face['image_path']:
            try:
                source_image = Path(face['image_path'])
                
                # Validate source image exists and is safe
                if not source_image.exists():
                    print(f"⚠️ Source image not found: {source_image}")
                    return
                
                # Validate source is within expected directory
                validate_file_path(source_image, UNKNOWN_FACES_DIR)
                
                # Validate file size
                validate_file_size(source_image, MAX_IMAGE_SIZE_MB)
                
                # Generate safe filename
                timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                filename = f"{student_name}_{timestamp}.jpg"
                filename = sanitize_filename(filename)
                
                dest_image = student_dir / filename
                
                # Final path validation
                dest_image = validate_file_path(dest_image, student_dir)
                
                # Copy file
                shutil.copy(source_image, dest_image)
                print(f"✅ Image copied to: {dest_image}")
                
            except ValidationError as e:
                print(f"❌ Security error: {e}")
                self.logger.log_error("FILE_VALIDATION", f"Invalid file operation: {e}")
                return
            except Exception as e:
                print(f"⚠️ Error copying image: {e}")
                self.logger.log_error("FILE_COPY", f"Failed to copy image: {e}", e)
                return

        # Add student to database
        self.db.add_student(student_name)

        # ✅ Validate validator name
        while True:
            validator_raw = input("Your name: ").strip()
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

        # Mark face as validated
        comment = f"Added as new student: {student_name}"
        self.db.validate_unknown_face(face['id'], "Added as New Student", comment, validator)

        # ✅ Log the action
        self.logger.log_unknown_face(
            session_id=face['session_id'],
            action="Added as new student",
            details=f"Student: {student_name}, Validator: {validator}"
        )
        
        self.logger.log_student_added(
            student_name=student_name,
            source="Unknown face workflow"
        )

        print(f"\n✅ Student '{student_name}' added successfully")
        print("⚠️  IMPORTANT: Restart the system or reload face database for changes to take effect")

    def _add_to_existing_student(self, face: dict):
        """Add unknown face to an existing student's profile - SECURITY HARDENED"""
        print("\n➕ Adding to Existing Student")

        students = self.db.get_all_students()

        if not students:
            print("❌ No existing students in database")
            return

        print("\nExisting Students:")
        for i, student in enumerate(students, 1):
            print(f"{i}. {student}")

        # ✅ Validate student selection
        while True:
            choice = input("\nSelect student number (or type name): ").strip()
            
            student_name = None
            
            # Try as number first
            try:
                idx = validate_positive_integer(choice, "Student number") - 1
                if 0 <= idx < len(students):
                    student_name = students[idx]
                else:
                    print(f"❌ Number must be between 1 and {len(students)}")
                    continue
            except ValidationError:
                # Not a number, try as name
                try:
                    student_name = sanitize_student_name(choice)
                    if student_name not in students:
                        print(f"❌ Student '{student_name}' not found")
                        student_name = None
                        continue
                except ValidationError as e:
                    print(f"❌ {e}")
                    continue
            
            if student_name:
                break
            
            retry = input("Try again? (y/n): ").strip().lower()
            if retry != 'y':
                return

        # ✅ Validate directory path
        try:
            student_dir = KNOWN_FACES_DIR / student_name
            student_dir = validate_file_path(student_dir, KNOWN_FACES_DIR)
            
            if not student_dir.exists():
                print(f"⚠️ Student directory not found: {student_dir}")
                create = input("Create directory? (y/n): ").strip().lower()
                if create == 'y':
                    student_dir.mkdir(parents=True, exist_ok=True)
                else:
                    return
        except ValidationError as e:
            print(f"❌ Security error: {e}")
            self.logger.log_error("PATH_VALIDATION", f"Invalid student directory: {e}")
            return

        # ✅ Validate and copy image
        if face['image_path']:
            try:
                source_image = Path(face['image_path'])
                
                if not source_image.exists():
                    print(f"⚠️ Source image not found: {source_image}")
                    return
                
                validate_file_path(source_image, UNKNOWN_FACES_DIR)
                validate_file_size(source_image, MAX_IMAGE_SIZE_MB)
                
                timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                filename = f"{student_name}_{timestamp}.jpg"
                filename = sanitize_filename(filename)
                
                dest_image = student_dir / filename
                dest_image = validate_file_path(dest_image, student_dir)
                
                shutil.copy(source_image, dest_image)
                print(f"✅ Image added to: {dest_image}")
                
            except ValidationError as e:
                print(f"❌ Security error: {e}")
                self.logger.log_error("FILE_VALIDATION", f"Invalid file operation: {e}")
                return
            except Exception as e:
                print(f"⚠️ Error copying image: {e}")
                self.logger.log_error("FILE_COPY", f"Failed to copy image: {e}", e)
                return

        # ✅ Validate validator name
        while True:
            validator_raw = input("Your name: ").strip()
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

        comment = f"Added to existing student: {student_name}"
        self.db.validate_unknown_face(face['id'], "Added to Existing Student", comment, validator)

        # ✅ Log the action
        self.logger.log_unknown_face(
            session_id=face['session_id'],
            action="Added to existing student",
            details=f"Student: {student_name}, Validator: {validator}"
        )

        print(f"\n✅ Image added to student '{student_name}'")
        print("⚠️  IMPORTANT: Restart the system or reload face database for changes to take effect")

    def _dismiss_face(self, face: dict, reason: str):
        """Dismiss unknown face with reason - SECURITY HARDENED"""
        
        # ✅ Validate comment input
        while True:
            comment_raw = input(f"Comment (optional - why {reason}): ").strip()
            
            if not comment_raw:
                comment = ""
                break
            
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
                    return

        # ✅ Validate validator name
        while True:
            validator_raw = input("Your name: ").strip()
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

        full_comment = f"{reason}. {comment}" if comment else reason

        self.db.validate_unknown_face(face['id'], "Dismissed", full_comment, validator)

        # ✅ Log the action
        self.logger.log_unknown_face(
            session_id=face['session_id'],
            action=f"Dismissed - {reason}",
            details=f"Validator: {validator}, Comment: {comment[:100]}"
        )

        print(f"\n✅ Face dismissed: {reason}")

    def _show_statistics(self):
        """Show statistics about unknown faces"""
        stats = self.db.get_data_retention_stats()

        print("\n" + "="*60)
        print("   📊 UNKNOWN FACE STATISTICS")
        print("="*60)

        all_unknown = self.db.get_unknown_faces()
        pending = self.db.get_unknown_faces(pending_only=True)
        validated = [f for f in all_unknown if f['validated']]

        print(f"\nTotal Unknown Faces Detected: {len(all_unknown)}")
        print(f"Pending Review:               {len(pending)}")
        print(f"Validated:                    {len(validated)}")

        if validated:
            print("\n📋 Validation Actions:")
            actions = {}
            for face in validated:
                action = face['validation_action'] or 'Unknown'
                actions[action] = actions.get(action, 0) + 1

            for action, count in actions.items():
                print(f"   {action}: {count}")

        print("\n" + "="*60)
