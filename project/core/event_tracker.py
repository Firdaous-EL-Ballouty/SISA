# core/event_tracker.py
"""
Enhanced presence tracker with spatial + temporal validation
"""

# ✅ FIX IMPORTS
import sys
from pathlib import Path
project_root = Path(__file__).parent.parent
if str(project_root) not in sys.path:
    sys.path.insert(0, str(project_root))

# Now your existing imports
from datetime import datetime
from typing import Dict, Optional, List
from collections import deque

from config.settings import COOLDOWN_SECONDS
from data.models import EventType

# ✅ KEEP THE REST OF THE FILE AS IS


class MovementTracker:
    """
    Intelligent tracker that validates events using:
    - Spatial data (position changes)
    - Temporal patterns (repeated cycles)
    - Confidence levels
    """

    def __init__(self, camera_type: str):
        """
        Args:
            camera_type: "ENTRY" or "EXIT" - determines which event to trigger
        """
        self.camera_type = camera_type
        self.cooldown = COOLDOWN_SECONDS

        # Tracking data: {student_name: tracking_info}
        self.people: Dict[str, dict] = {}

        print(f"🎯 Enhanced Presence Tracker initialized for {camera_type} camera")
        print(f"   Cooldown: {self.cooldown}s\n")

    def update(self, name: str, center_x: int, confidence: float, now: datetime) -> Optional[EventType]:
        """
        Detect if person should trigger event with spatial validation

        Args:
            name: Student name
            center_x: Horizontal position in frame (for spatial validation)
            confidence: Detection confidence (0.0 to 1.0)
            now: Current timestamp

        Returns:
            EventType if event should be triggered, None otherwise
        """
        # Initialize tracking for new person
        if name not in self.people:
            self.people[name] = {
                "first_seen": now,
                "last_seen": now,
                "last_event_time": None,
                "consecutive_detections": 0,
                "positions": deque(maxlen=10),  # Last 10 positions
                "confidences": deque(maxlen=10),  # Last 10 confidence scores
                "event_history": deque(maxlen=5)  # Last 5 events (type, time, position)
            }

        person = self.people[name]
        person["last_seen"] = now
        person["consecutive_detections"] += 1
        person["positions"].append(center_x)
        person["confidences"].append(confidence)

        # Determine event type based on camera
        event_type = EventType.ENTRY if self.camera_type == "ENTRY" else EventType.EXIT

        # Check if we should trigger event
        if person["last_event_time"] is None:
            # First detection - require at least 2 consecutive frames with stable position
            if person["consecutive_detections"] >= 2:
                if self._is_stable_detection(person):
                    person["last_event_time"] = now
                    person["event_history"].append({
                        "type": event_type,
                        "time": now,
                        "position": center_x,
                        "confidence": confidence
                    })
                    return event_type
            return None

        # Check cooldown before triggering again
        elapsed = (now - person["last_event_time"]).total_seconds()
        if elapsed >= self.cooldown:
            # Check if position has changed significantly (genuine movement)
            if self._has_moved_significantly(person, center_x):
                person["last_event_time"] = now
                person["consecutive_detections"] = 0
                person["event_history"].append({
                    "type": event_type,
                    "time": now,
                    "position": center_x,
                    "confidence": confidence
                })
                return event_type

        # Still in cooldown or no significant movement
        return None

    def _is_stable_detection(self, person: dict) -> bool:
        """Check if detection is stable (not just passing by)"""
        if len(person["positions"]) < 2:
            return False

        # Check position variance - stable if positions are close
        positions = list(person["positions"])
        max_variance = max(positions) - min(positions)

        # Allow 50 pixels variance (adjust based on camera resolution)
        return max_variance < 50

    def _has_moved_significantly(self, person: dict, current_x: int) -> bool:
        """Check if person has moved significantly since last event"""
        if not person["event_history"]:
            return True

        last_event = person["event_history"][-1]
        distance = abs(current_x - last_event["position"])

        # Consider moved if >100 pixels from last event position
        return distance > 100

    def get_cross_camera_validation_data(self, name: str) -> Optional[dict]:
        """
        Get data for cross-camera validation
        Used by SessionManager to validate ENTRY→EXIT sequences
        """
        if name not in self.people:
            return None

        person = self.people[name]
        if not person["event_history"]:
            return None

        last_event = person["event_history"][-1]
        avg_confidence = sum(person["confidences"]) / len(person["confidences"]) if person["confidences"] else 0

        return {
            "last_event_type": last_event["type"],
            "last_event_time": last_event["time"],
            "last_position": last_event["position"],
            "avg_confidence": avg_confidence,
            "total_events": len(person["event_history"]),
            "event_history": list(person["event_history"])
        }

    def get_status(self, name: str) -> dict:
        """Get current tracking status for a person"""
        if name not in self.people:
            return {"tracked": False}

        person = self.people[name]

        return {
            "tracked": True,
            "camera_type": self.camera_type,
            "first_seen": person["first_seen"],
            "last_seen": person["last_seen"],
            "last_event_time": person["last_event_time"],
            "consecutive_detections": person["consecutive_detections"],
            "avg_position": sum(person["positions"]) / len(person["positions"]) if person["positions"] else 0,
            "avg_confidence": sum(person["confidences"]) / len(person["confidences"]) if person["confidences"] else 0
        }

    def reset_person(self, name: str):
        """Reset tracking for a specific person"""
        if name in self.people:
            del self.people[name]

    def cleanup_stale_tracks(self, now: datetime, max_age_seconds: float = 10.0):
        """Remove tracks that haven't been updated recently"""
        stale_names = []

        for name, person in self.people.items():
            if person["last_seen"]:
                age = (now - person["last_seen"]).total_seconds()
                if age > max_age_seconds:
                    stale_names.append(name)

        for name in stale_names:
            del self.people[name]

        if stale_names:
            print(f"🧹 Cleaned up {len(stale_names)} stale tracks from {self.camera_type} camera")