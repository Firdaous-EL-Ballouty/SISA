# alerts/evidence_manager.py
"""
Phase 3 — Visual evidence capture on High-risk alerts.

Saves a timestamped JPEG to the top-level evidence/ folder.
Stores relative paths in the database so evidence is portable
across machines (fixes the Windows absolute-path issue in original).
"""

from __future__ import annotations

import cv2
import numpy as np
from datetime import datetime
from pathlib import Path

from config.settings_phase3 import EVIDENCE_DIR, PROJECT_ROOT


class EvidenceManager:
    """
    Captures and stores visual evidence for High fraud alerts.
    Uses relative paths so the DB remains portable.
    """

    def __init__(self, evidence_dir: Path | None = None) -> None:
        self._dir = Path(evidence_dir) if evidence_dir else EVIDENCE_DIR
        self._dir.mkdir(parents=True, exist_ok=True)

    # ── Public API ───────────────────────────────────────────────────────────

    def capturer(
        self,
        frame:       np.ndarray,
        nom:         str,
        type_fraude: str,
        session_id:  str,
    ) -> str | None:
        """
        Save a frame as JPEG evidence.

        Returns a path string relative to project root (portable),
        or None on failure.
        """
        if frame is None or frame.size == 0:
            return None

        ts       = datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:19]
        safe_nom = nom.replace(" ", "_").replace("/", "-")
        filename = f"{ts}_{safe_nom}.jpg"
        abs_path = self._dir / filename

        annotated = self._annotate(frame.copy(), nom, type_fraude, session_id)

        ok = cv2.imwrite(str(abs_path), annotated)
        if not ok:
            print(f"[Evidence] Failed to write {abs_path}")
            return None

        # Return RELATIVE path from project root (portable across machines)
        try:
            rel = abs_path.relative_to(PROJECT_ROOT)
            return str(rel)
        except ValueError:
            return str(abs_path)

    # ── Private helpers ──────────────────────────────────────────────────────

    @staticmethod
    def _annotate(
        frame:       np.ndarray,
        nom:         str,
        type_fraude: str,
        session_id:  str,
    ) -> np.ndarray:
        """Burn evidence metadata into the bottom of the frame."""
        h = frame.shape[0]
        ts    = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        label = f"EVIDENCE | {nom} | {type_fraude} | {session_id} | {ts}"
        cv2.putText(
            frame, label,
            (8, h - 8),
            cv2.FONT_HERSHEY_SIMPLEX, 0.45,
            (0, 0, 255), 1,
        )
        return frame
