"""
Unified CameraManager.

Wraps cv2.VideoCapture with iterative (non-recursive) auto-reconnect, optional
resolution/FPS hints, and a status string suitable for direct UI display.

Replaces the two near-identical copies that lived in main.py (Phase 1) and
main_concentration.py (Phase 2). FIX #1: iterative retry, no recursion.
"""

from __future__ import annotations

import time
from typing import Optional, Tuple, Union

import cv2
import numpy as np


CameraSource = Union[int, str]


class CameraManager:
    """
    Open a camera source, read frames, auto-reconnect on failure.

    Source can be:
      * int            — local USB / built-in camera index
      * str URL        — IP camera (http/https/rtsp/file)
    """

    def __init__(
        self,
        source: CameraSource,
        max_retries: int = 5,
        retry_delay: float = 2.0,
        width: Optional[int] = None,
        height: Optional[int] = None,
        fps: Optional[int] = None,
    ) -> None:
        self.source = source
        self.max_retries = max_retries
        self.retry_delay = retry_delay
        self.width = width
        self.height = height
        self.fps = fps
        self.cap: Optional[cv2.VideoCapture] = None
        self.consecutive_failures = 0

    # ------------------------------------------------------------------ #
    # Connection
    # ------------------------------------------------------------------ #

    def connect(self) -> bool:
        try:
            self.cap = cv2.VideoCapture(self.source)
            if not self.cap or not self.cap.isOpened():
                return False
            self.cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
            if self.width is not None:
                self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.width)
            if self.height is not None:
                self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.height)
            if self.fps is not None:
                self.cap.set(cv2.CAP_PROP_FPS, self.fps)
            self.consecutive_failures = 0
            return True
        except Exception:
            return False

    def reconnect(self) -> bool:
        """FIX #1: iterative retry, never recursive."""
        self.release()
        for _ in range(self.max_retries):
            time.sleep(self.retry_delay)
            if self.connect():
                return True
        return False

    def release(self) -> None:
        if self.cap is not None:
            try:
                self.cap.release()
            except Exception:
                pass
            self.cap = None

    # ------------------------------------------------------------------ #
    # Read
    # ------------------------------------------------------------------ #

    def read_frame(self) -> Tuple[bool, Optional[np.ndarray]]:
        """
        Read one frame. On transient failure, do a single inline retry; on
        repeated failure, return (False, None) so the caller can decide
        whether to call reconnect().
        """
        if self.cap is None or not self.cap.isOpened():
            if not self.reconnect():
                return False, None

        ret, frame = self.cap.read()
        if not ret:
            self.consecutive_failures += 1
            if self.consecutive_failures >= self.max_retries:
                return False, None
            time.sleep(0.05)
            ret2, frame2 = self.cap.read()
            if ret2:
                self.consecutive_failures = 0
                return True, frame2
            return False, None

        self.consecutive_failures = 0
        return True, frame

    # ------------------------------------------------------------------ #
    # Status
    # ------------------------------------------------------------------ #

    @property
    def status(self) -> str:
        if self.consecutive_failures > 0:
            return f"Reconnecting ({self.consecutive_failures}/{self.max_retries})"
        if self.cap is None or not self.cap.isOpened():
            return "Disconnected"
        return "Connected"

    @property
    def is_open(self) -> bool:
        return self.cap is not None and self.cap.isOpened()

    def __enter__(self) -> "CameraManager":
        self.connect()
        return self

    def __exit__(self, *exc) -> None:
        self.release()
