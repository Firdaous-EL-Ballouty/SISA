"""
Phase 2: Concentration Display
════════════════════════════════
Split-view UI: Camera feed (left) + Live dashboard (right)
with per-student attention bars and scrolling event log.

Layout:
    ┌─────────────────────┬──────────────┐
    │                     │  Dashboard   │
    │   Camera Feed       │  - Class avg │
    │   (annotated)       │  - Student   │
    │                     │    bars      │
    │                     │  - Event log │
    └─────────────────────┴──────────────┘

All rendering done via OpenCV (no external GUI dependencies).
"""

import cv2
import numpy as np
from datetime import datetime
from typing import List, Optional, Dict, Tuple

import sys
from pathlib import Path
project_root = Path(__file__).parent.parent
if str(project_root) not in sys.path:
    sys.path.insert(0, str(project_root))

from config.concentration_settings import (
    CONCENTRATION_WINDOW_NAME, DASHBOARD_WIDTH,
    COLOR_HIGH_ATTENTION, COLOR_MEDIUM_ATTENTION,
    COLOR_LOW_ATTENTION, COLOR_DROWSY,
    COLOR_DASHBOARD_BG, COLOR_DASHBOARD_TEXT,
    ENGAGEMENT_HIGH_THRESHOLD, ENGAGEMENT_MEDIUM_THRESHOLD
)
from data.concentration_models import (
    StudentConcentrationState, ClassConcentrationState,
    AttentionEvent, AttentionEventType, EventSeverity,
    EngagementLevel, EyeState
)


class ConcentrationDisplay:
    """
    Renders the split-view concentration monitoring UI.
    
    Usage:
        display = ConcentrationDisplay()
        display.start()
        # In main loop:
        display.render(frame, class_state, recent_events, fps)
        # On exit:
        display.stop()
    """

    def __init__(self, dashboard_width: int = DASHBOARD_WIDTH):
        self.dashboard_width = dashboard_width
        self.window_name = CONCENTRATION_WINDOW_NAME
        self._is_running = False

        # Fonts
        self.font = cv2.FONT_HERSHEY_SIMPLEX
        self.font_small = cv2.FONT_HERSHEY_SIMPLEX

    def start(self):
        """No-op when used with the web UI; kept for backwards compatibility."""
        self._is_running = True

    def stop(self):
        """No-op when used with the web UI; kept for backwards compatibility."""
        self._is_running = False

    def render(
        self,
        camera_frame: np.ndarray,
        class_state: ClassConcentrationState,
        recent_events: List[AttentionEvent],
        fps: float = 0.0,
        latency_ms: float = 0.0,
        session_id: str = "",
        camera_status: str = "Connected"
    ) -> np.ndarray:
        """
        Render the complete split-view frame.
        
        Args:
            camera_frame: Raw camera frame (BGR)
            class_state: Current class concentration state
            recent_events: Recent attention events for log
            fps: Current processing FPS
            latency_ms: Current frame latency
            session_id: Current session ID
            camera_status: Camera connection status
            
        Returns:
            Combined frame (camera + dashboard)
        """
        h, w = camera_frame.shape[:2]

        # Draw annotations on camera frame
        annotated = self._annotate_camera(camera_frame, class_state)

        # Draw header bar on camera frame
        annotated = self._draw_header(
            annotated, session_id, fps, latency_ms, camera_status
        )

        # Create dashboard panel
        dashboard = self._create_dashboard(
            h, class_state, recent_events
        )

        # Tier 4 web UI: skip the OpenCV dashboard panel entirely — the live
        # dashboard is now an HTML page. Just return the annotated camera frame
        # so the caller can publish it to FrameStream / display it however.
        return annotated

    # ═══════════════════════════════════════
    # CAMERA ANNOTATIONS
    # ═══════════════════════════════════════

    def _annotate_camera(
        self,
        frame: np.ndarray,
        class_state: ClassConcentrationState
    ) -> np.ndarray:
        """Draw face boxes with attention scores on camera feed."""
        annotated = frame.copy()

        for name, state in class_state.student_states.items():
            if state.face_location is None or state.total_measurements == 0:
                continue

            top, right, bottom, left = state.face_location
            score = state.current_score
            level = state.current_level

            # Select color based on engagement level
            color = self._level_to_color(level)

            # Draw face rectangle
            thickness = 2
            if state.is_currently_drowsy:
                color = COLOR_DROWSY
                thickness = 3
            elif state.is_currently_distracted:
                thickness = 3

            cv2.rectangle(annotated, (left, top), (right, bottom), color, thickness)

            # Score badge above face box
            badge_text = f"{score}%"
            if state.is_currently_drowsy:
                badge_text += " DROWSY"
            elif state.current_eye_metrics and state.current_eye_metrics.state == EyeState.CLOSED:
                badge_text += " EYES"

            # Draw score badge background
            (tw, th), _ = cv2.getTextSize(badge_text, self.font, 0.5, 1)
            badge_x = left
            badge_y = max(top - 8, th + 4)

            cv2.rectangle(
                annotated,
                (badge_x - 2, badge_y - th - 4),
                (badge_x + tw + 4, badge_y + 2),
                color, -1
            )
            cv2.putText(
                annotated, badge_text,
                (badge_x, badge_y - 2),
                self.font, 0.5, (0, 0, 0), 1, cv2.LINE_AA
            )

            # Student name below face box
            name_display = name.split("_")[0] if "_" in name else name[:12]
            cv2.putText(
                annotated, name_display,
                (left, bottom + 16),
                self.font, 0.45, color, 1, cv2.LINE_AA
            )

            # Direction arrow indicator
            if state.current_head_pose:
                self._draw_direction_indicator(
                    annotated,
                    (left + (right - left) // 2, top - 25),
                    state.current_head_pose.yaw,
                    color
                )

        # Bottom bar: class summary
        self._draw_bottom_bar(annotated, class_state)

        return annotated

    def _draw_header(
        self,
        frame: np.ndarray,
        session_id: str,
        fps: float,
        latency_ms: float,
        camera_status: str
    ) -> np.ndarray:
        """Draw header bar with session info."""
        h, w = frame.shape[:2]
        header_h = 28

        # Semi-transparent header
        overlay = frame.copy()
        cv2.rectangle(overlay, (0, 0), (w, header_h), (0, 0, 0), -1)
        cv2.addWeighted(overlay, 0.6, frame, 0.4, 0, frame)

        # Left: camera info
        now_str = datetime.now().strftime("%H:%M:%S")
        cv2.putText(
            frame, f"CAM 3 | {now_str} | {fps:.0f} FPS | {latency_ms:.0f}ms",
            (8, 18), self.font, 0.4, (180, 180, 180), 1, cv2.LINE_AA
        )

        # Right: session & status
        status_color = (0, 200, 0) if camera_status == "Connected" else (0, 0, 200)
        session_text = f"{session_id[:20]}" if session_id else "No Session"
        cv2.putText(
            frame, session_text,
            (w - 200, 18), self.font, 0.35, (150, 150, 150), 1, cv2.LINE_AA
        )
        cv2.circle(frame, (w - 210, 14), 4, status_color, -1)

        return frame

    def _draw_bottom_bar(
        self,
        frame: np.ndarray,
        class_state: ClassConcentrationState
    ):
        """Draw bottom summary bar on camera feed."""
        h, w = frame.shape[:2]
        bar_h = 30

        # Semi-transparent bottom bar
        overlay = frame.copy()
        cv2.rectangle(overlay, (0, h - bar_h), (w, h), (0, 0, 0), -1)
        cv2.addWeighted(overlay, 0.65, frame, 0.35, 0, frame)

        y = h - 8

        # Class average
        avg = class_state.class_average
        avg_color = self._score_to_color(int(avg))
        cv2.putText(
            frame, f"Class avg: {avg:.0f}%",
            (8, y), self.font, 0.45, avg_color, 1, cv2.LINE_AA
        )

        # Focused / Partial / Low counts
        f_count = class_state.focused_count
        p_count = class_state.partial_count
        l_count = class_state.low_count

        x_offset = w // 3
        cv2.putText(
            frame,
            f"Focused: {f_count}",
            (x_offset, y), self.font, 0.4,
            COLOR_HIGH_ATTENTION, 1, cv2.LINE_AA
        )
        cv2.putText(
            frame,
            f"Partial: {p_count}",
            (x_offset + 100, y), self.font, 0.4,
            COLOR_MEDIUM_ATTENTION, 1, cv2.LINE_AA
        )
        cv2.putText(
            frame,
            f"Low: {l_count}",
            (x_offset + 200, y), self.font, 0.4,
            COLOR_LOW_ATTENTION, 1, cv2.LINE_AA
        )

        # Keyboard shortcuts
        cv2.putText(
            frame, "[S]top [D]etails [Q]uit",
            (w - 180, y), self.font, 0.3,
            (120, 120, 120), 1, cv2.LINE_AA
        )

    def _draw_direction_indicator(
        self,
        frame: np.ndarray,
        center: Tuple[int, int],
        yaw: float,
        color: tuple
    ):
        """Draw a small arrow showing head direction."""
        cx, cy = center
        # Scale yaw to arrow length
        arrow_len = min(15, abs(yaw) * 0.5)
        if abs(yaw) > 10:
            end_x = int(cx + np.sign(yaw) * arrow_len)
            cv2.arrowedLine(
                frame, (cx, cy), (end_x, cy),
                color, 1, tipLength=0.4
            )

    # ═══════════════════════════════════════
    # DASHBOARD PANEL
    # ═══════════════════════════════════════

    def _create_dashboard(
        self,
        height: int,
        class_state: ClassConcentrationState,
        recent_events: List[AttentionEvent]
    ) -> np.ndarray:
        """Create the right-side dashboard panel."""
        dashboard = np.full(
            (height, self.dashboard_width, 3),
            COLOR_DASHBOARD_BG, dtype=np.uint8
        )

        y = 10

        # Title
        cv2.putText(
            dashboard, "Live Dashboard",
            (10, y + 14), self.font, 0.5,
            COLOR_DASHBOARD_TEXT, 1, cv2.LINE_AA
        )
        y += 30

        # Separator line
        cv2.line(dashboard, (8, y), (self.dashboard_width - 8, y), (60, 60, 60), 1)
        y += 12

        # Class average card
        avg = class_state.class_average
        avg_color = self._score_to_color(int(avg))
        cv2.putText(
            dashboard, "Class average",
            (10, y + 12), self.font, 0.35,
            (150, 150, 150), 1, cv2.LINE_AA
        )
        cv2.putText(
            dashboard, f"{avg:.0f}%",
            (self.dashboard_width - 55, y + 12), self.font, 0.55,
            avg_color, 1, cv2.LINE_AA
        )
        y += 25

        # Separator
        cv2.line(dashboard, (8, y), (self.dashboard_width - 8, y), (50, 50, 50), 1)
        y += 10

        # Per-student section header
        cv2.putText(
            dashboard, "Per student",
            (10, y + 12), self.font, 0.35,
            (130, 130, 130), 1, cv2.LINE_AA
        )
        y += 22

        # Sort students by score (descending)
        sorted_students = sorted(
            class_state.student_states.items(),
            key=lambda x: x[1].current_score,
            reverse=True
        )

        bar_height = 14
        name_width = 70
        score_width = 40
        bar_start = name_width + 5
        bar_max_width = self.dashboard_width - bar_start - score_width - 15

        for name, state in sorted_students:
            if state.total_measurements == 0:
                continue

            score = state.current_score
            color = self._score_to_color(score)

            # Student name (truncated)
            display_name = name.split("_")[0] if "_" in name else name[:8]
            cv2.putText(
                dashboard, display_name,
                (10, y + bar_height - 2), self.font, 0.35,
                (170, 170, 170), 1, cv2.LINE_AA
            )

            # Progress bar background
            cv2.rectangle(
                dashboard,
                (bar_start, y + 1),
                (bar_start + bar_max_width, y + bar_height - 1),
                (55, 55, 55), -1
            )

            # Progress bar fill
            bar_width = int(bar_max_width * score / 100)
            if bar_width > 0:
                cv2.rectangle(
                    dashboard,
                    (bar_start, y + 1),
                    (bar_start + bar_width, y + bar_height - 1),
                    color, -1
                )

            # Score text
            cv2.putText(
                dashboard, f"{score}%",
                (self.dashboard_width - score_width - 5, y + bar_height - 2),
                self.font, 0.35, COLOR_DASHBOARD_TEXT, 1, cv2.LINE_AA
            )

            y += bar_height + 6

            if y > height - 180:
                break

        # ─── Event Log Section ───
        y = max(y + 10, height - 170)

        # Separator
        cv2.line(dashboard, (8, y), (self.dashboard_width - 8, y), (50, 50, 50), 1)
        y += 8

        cv2.putText(
            dashboard, "Recent events",
            (10, y + 12), self.font, 0.35,
            (130, 130, 130), 1, cv2.LINE_AA
        )
        y += 22

        # Show recent events
        for event in reversed(recent_events[-6:]):
            if y > height - 15:
                break

            # Event color based on type
            event_color = self._event_color(event.event_type)

            # Time
            time_str = event.timestamp.strftime("%H:%M")
            cv2.putText(
                dashboard, time_str,
                (10, y + 11), self.font, 0.3,
                (120, 120, 120), 1, cv2.LINE_AA
            )

            # Event description
            student_short = event.student_name.split("_")[0] if "_" in event.student_name else event.student_name[:8]
            event_text = f"{student_short}: {self._event_label(event)}"

            cv2.putText(
                dashboard, event_text[:30],
                (52, y + 11), self.font, 0.3,
                event_color, 1, cv2.LINE_AA
            )

            y += 18

        return dashboard

    # ═══════════════════════════════════════
    # COLOR UTILITIES
    # ═══════════════════════════════════════

    @staticmethod
    def _level_to_color(level: EngagementLevel) -> tuple:
        """Map engagement level to BGR color."""
        return {
            EngagementLevel.HIGH: COLOR_HIGH_ATTENTION,
            EngagementLevel.MEDIUM: COLOR_MEDIUM_ATTENTION,
            EngagementLevel.LOW: COLOR_LOW_ATTENTION,
            EngagementLevel.NONE: COLOR_DROWSY,
        }.get(level, COLOR_MEDIUM_ATTENTION)

    @staticmethod
    def _score_to_color(score: int) -> tuple:
        """Map attention score to BGR color."""
        if score >= ENGAGEMENT_HIGH_THRESHOLD:
            return COLOR_HIGH_ATTENTION
        elif score >= ENGAGEMENT_MEDIUM_THRESHOLD:
            return COLOR_MEDIUM_ATTENTION
        else:
            return COLOR_LOW_ATTENTION

    @staticmethod
    def _event_color(event_type: AttentionEventType) -> tuple:
        """Map event type to BGR color."""
        danger = {
            AttentionEventType.DROWSY,
            AttentionEventType.SLEEPING,
            AttentionEventType.PHONE_SUSPECTED
        }
        warning = {
            AttentionEventType.DISTRACTED,
            AttentionEventType.ATTENTION_DROP
        }
        success = {
            AttentionEventType.REFOCUSED,
            AttentionEventType.ATTENTION_RECOVERY,
            AttentionEventType.SUSTAINED_FOCUS
        }

        if event_type in danger:
            return (80, 80, 255)    # Red
        elif event_type in warning:
            return (0, 180, 255)    # Orange/Yellow
        elif event_type in success:
            return (0, 200, 80)     # Green
        return (180, 180, 180)      # Gray

    @staticmethod
    def _event_label(event: AttentionEvent) -> str:
        """Generate short label for event log display."""
        labels = {
            AttentionEventType.DROWSY: "drowsy",
            AttentionEventType.SLEEPING: "SLEEPING",
            AttentionEventType.DISTRACTED: "distracted",
            AttentionEventType.REFOCUSED: "refocused",
            AttentionEventType.PHONE_SUSPECTED: "phone?",
            AttentionEventType.ATTENTION_DROP: "attention drop",
            AttentionEventType.ATTENTION_RECOVERY: "recovered",
            AttentionEventType.SUSTAINED_FOCUS: "sustained focus",
        }
        label = labels.get(event.event_type, event.event_type.value)
        if event.duration:
            label += f" {event.duration}s"
        return label
