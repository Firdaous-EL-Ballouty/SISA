# ui/camera_display.py
"""
Camera display with enhanced UI
"""

# ✅ FIX IMPORTS
import sys
from pathlib import Path

project_root = Path(__file__).parent.parent
if str(project_root) not in sys.path:
    sys.path.insert(0, str(project_root))

# Now your existing imports
import cv2
import numpy as np
from typing import List
from datetime import datetime
from config.settings import COLOR_KNOWN, COLOR_UNKNOWN
from data.models import FaceResult, ConfidenceLevel

# ✅ KEEP THE REST OF THE FILE AS IS


class CameraDisplay:
    # ✅ Registry to allow toggling ENTRY/EXIT fullscreen without changing main.py
    _registry = {}  # {"ENTRY": CameraDisplay, "EXIT": CameraDisplay}

    def __init__(self, camera_id, camera_type: str = "ENTRY"):
        """
        Args:
            camera_id: Camera index or URL
            camera_type: "ENTRY" or "EXIT"
        """
        self.camera_id = camera_id
        self.camera_type = camera_type
        self.cap = None

        # ✅ Register this instance by camera type
        CameraDisplay._registry[self.camera_type] = self

        self.is_fullscreen = False  # ✅ Track fullscreen state

        # Session info for display
        self.session_name = "No Session"
        self.total_students_db = 0
        self.current_faces_count = 0
        self.session_start_time = None

        # Window name based on type
        self.window_name = f"{camera_type} Camera"

    def start(self) -> bool:
        self.cap = cv2.VideoCapture(self.camera_id)
        if not self.cap.isOpened():
            print(f"Cannot open {self.camera_type} camera: {self.camera_id}")
            return False

        # Optimize camera buffer
        self.cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        self.cap.set(cv2.CAP_PROP_FPS, 30)

        # ✅ Create window with NORMAL flag to allow resizing
        cv2.namedWindow(self.window_name, cv2.WINDOW_NORMAL)

        # Optional: Start in fullscreen mode (comment out if you don't want this)
        # cv2.setWindowProperty(self.window_name, cv2.WND_PROP_FULLSCREEN, cv2.WINDOW_FULLSCREEN)

        print(f"{self.camera_type} camera started: {self.camera_id}")
        return True

    def read_frame(self):
        if not self.cap:
            return False, None
        ret, frame = self.cap.read()
        if ret:
            frame = cv2.flip(frame, 1)
        return ret, frame

    def set_session_info(self, session_name: str, total_students: int, start_time: datetime = None):
        """Update session information for display"""
        self.session_name = session_name
        self.total_students_db = total_students
        if start_time and not self.session_start_time:
            self.session_start_time = start_time

    def draw_faces(self, frame: np.ndarray, faces: List[FaceResult]) -> np.ndarray:
        """
        Draw SMALL borders on faces with confidence rate above
        """
        self.current_faces_count = len(faces)

        for face in faces:
            top, right, bottom, left = face.location

            # Color-code by confidence level
            if face.confidence_level == ConfidenceLevel.HIGH:
                color = (0, 255, 0)  # Green
            elif face.confidence_level == ConfidenceLevel.MEDIUM:
                color = (0, 255, 255)  # Yellow
            elif face.confidence_level == ConfidenceLevel.LOW:
                color = (0, 165, 255)  # Orange
            else:
                color = (0, 0, 255)  # Red

            # SMALL border (thickness=1 instead of 2)
            cv2.rectangle(frame, (left, top), (right, bottom), color, 1)

            # Confidence rate ABOVE the face
            if face.is_known:
                confidence_text = f"{face.confidence:.2f}"

                # Small font size for confidence
                font_scale = 0.4
                thickness = 1

                # Position: centered above face
                (text_w, text_h), _ = cv2.getTextSize(
                    confidence_text,
                    cv2.FONT_HERSHEY_SIMPLEX,
                    font_scale,
                    thickness
                )

                text_x = left + (right - left - text_w) // 2
                text_y = top - 5

                # Background for readability
                cv2.rectangle(
                    frame,
                    (text_x - 2, text_y - text_h - 2),
                    (text_x + text_w + 2, text_y + 2),
                    (0, 0, 0),
                    -1
                )

                # Confidence text
                cv2.putText(
                    frame,
                    confidence_text,
                    (text_x, text_y),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    font_scale,
                    color,
                    thickness
                )

        return frame

    def draw_header(self, frame: np.ndarray, fps: float, latency_ms: float):
        """
        Draw header with all requested information:
        1. Session name
        2. Number of students in database
        3. Number of students detected
        4. Current time
        5. FPS and latency
        """
        h, w = frame.shape[:2]

        # Black semi-transparent background for header
        overlay = frame.copy()
        cv2.rectangle(overlay, (0, 0), (w, 100), (0, 0, 0), -1)
        cv2.addWeighted(overlay, 0.6, frame, 0.4, 0, frame)

        y_pos = 20
        font = cv2.FONT_HERSHEY_SIMPLEX

        # Camera type (ENTRY or EXIT)
        camera_color = (0, 255, 0) if self.camera_type == "ENTRY" else (0, 0, 255)
        cv2.putText(frame, f"[{self.camera_type}]", (10, y_pos),
                    font, 0.6, camera_color, 2)

        # 1. Session name
        y_pos += 25
        cv2.putText(frame, f"Session: {self.session_name}", (10, y_pos),
                    font, 0.5, (255, 255, 255), 1)

        # 2. Number of students in database
        y_pos += 20
        cv2.putText(frame, f"Students DB: {self.total_students_db}", (10, y_pos),
                    font, 0.5, (0, 255, 255), 1)

        # 3. Number of students detected
        y_pos += 20
        cv2.putText(frame, f"Detected: {self.current_faces_count}", (10, y_pos),
                    font, 0.5, (0, 255, 0), 1)

        # 4. Current time (right side)
        now = datetime.now()
        time_str = now.strftime("%H:%M:%S")
        (time_w, _), _ = cv2.getTextSize(time_str, font, 0.7, 2)
        time_x = w - time_w - 10
        cv2.putText(frame, time_str, (time_x, 30),
                    font, 0.7, (255, 255, 255), 2)

        # 5. FPS and latency (right side, below time)
        fps_text = f"FPS: {fps:.1f}"
        latency_text = f"Latency: {latency_ms:.0f}ms"

        cv2.putText(frame, fps_text, (time_x, 55),
                    font, 0.4, (0, 255, 0), 1)
        cv2.putText(frame, latency_text, (time_x, 75),
                    font, 0.4, (255, 255, 0), 1)

    def show(self, frame: np.ndarray):
        cv2.imshow(self.window_name, frame)

    def toggle_fullscreen(self):
        """Toggle fullscreen mode"""
        self.is_fullscreen = not self.is_fullscreen
        if self.is_fullscreen:
            cv2.setWindowProperty(self.window_name, cv2.WND_PROP_FULLSCREEN, cv2.WINDOW_FULLSCREEN)
            print(f"✅ {self.camera_type} camera: Fullscreen ON")
        else:
            cv2.setWindowProperty(self.window_name, cv2.WND_PROP_FULLSCREEN, cv2.WINDOW_NORMAL)
            print(f"✅ {self.camera_type} camera: Fullscreen OFF")

    def check_quit(self) -> bool:
        """
        Keyboard controls (no main.py changes):
        - o/O: toggle fullscreen for ENTRY window
        - p/P: toggle fullscreen for EXIT window
        NOTE: q/Q is reserved for force shutdown elsewhere -> ignored here
        """
        key = cv2.waitKey(1) & 0xFF
        if key == 255:
            return False  # no key pressed

        # Toggle ENTRY fullscreen
        if key in (ord('o'), ord('O')):
            entry = CameraDisplay._registry.get("ENTRY")
            if entry:
                entry.toggle_fullscreen()
            return False

        # Toggle EXIT fullscreen
        if key in (ord('p'), ord('P')):
            exit_disp = CameraDisplay._registry.get("EXIT")
            if exit_disp:
                exit_disp.toggle_fullscreen()
            return False

        # q/Q intentionally ignored here
        return False

    def stop(self):
        if self.cap:
            self.cap.release()

        # Optional cleanup: remove self from registry if it matches the current reference
        if CameraDisplay._registry.get(self.camera_type) is self:
            del CameraDisplay._registry[self.camera_type]

        cv2.destroyWindow(self.window_name)
