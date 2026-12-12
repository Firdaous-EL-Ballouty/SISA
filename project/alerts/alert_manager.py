# alerts/alert_manager.py
"""
Phase 3 — Fraud alert generator.

Improvements over original:
  - Per-level cooldown (High=30s, Medium=10s) instead of flat 10s
  - Consecutive Medium alerts auto-escalate to High after N hits
  - Builds incident dict compatible with attendance.db fraud_events schema
"""

from __future__ import annotations

import time
import cv2
import numpy as np
from datetime import datetime
from collections import defaultdict

from config.settings_phase3 import (
    ALERT_COOLDOWN_HIGH_SEC,
    ALERT_COOLDOWN_MEDIUM_SEC,
    ALERT_ESCALATION_COUNT,
    FRAUD_VALIDATION_STATUS_PENDING,
)

_COOLDOWN = {
    "High":   ALERT_COOLDOWN_HIGH_SEC,
    "Medium": ALERT_COOLDOWN_MEDIUM_SEC,
    "Low":    0,
}


class AlertManager:
    """
    Generates fraud alerts with per-level cooldown and auto-escalation.
    One instance per session (shared across all tracked students).
    """

    def __init__(self) -> None:
        # nom → last alert timestamp per risk level
        self._last_alert:   dict[str, dict[str, float]] = defaultdict(
            lambda: {"High": 0.0, "Medium": 0.0, "Low": 0.0}
        )
        # nom → consecutive Medium alert count (for escalation)
        self._med_streak:   dict[str, int] = defaultdict(int)

    # ── Public API ───────────────────────────────────────────────────────────

    def peut_alerter(self, nom: str, niveau: str) -> bool:
        """
        True if cooldown has elapsed for this student + level.
        """
        cooldown = _COOLDOWN.get(niveau, ALERT_COOLDOWN_MEDIUM_SEC)
        return (time.time() - self._last_alert[nom][niveau]) >= cooldown

    def generer(
        self,
        nom:           str,
        niveau:        str,
        type_fraude:   str,
        confiance:     float,
        session_id:    str,
    ) -> dict | None:
        """
        Try to generate an alert for a student.

        Returns an incident dict (compatible with fraud_events table),
        or None if cooldown has not elapsed.

        Auto-escalation: if a student accumulates ALERT_ESCALATION_COUNT
        consecutive Medium alerts, the next Medium is promoted to High.
        """
        if niveau == "Low":
            return None

        # Apply consecutive-Medium escalation before checking cooldown
        if niveau == "Medium":
            self._med_streak[nom] += 1
            if self._med_streak[nom] >= ALERT_ESCALATION_COUNT:
                niveau = "High"
                self._med_streak[nom] = 0          # reset streak after escalation
        else:
            self._med_streak[nom] = 0              # High or Low resets streak

        if not self.peut_alerter(nom, niveau):
            return None

        self._last_alert[nom][niveau] = time.time()
        ts = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")

        incident = {
            # fraud_events columns
            "session_id":             session_id,
            "nom":                    nom,
            "timestamp":              ts,
            "fraud_type":             type_fraude,
            "risk_level":             niveau,
            "confidence":             round(confiance, 3),
            "proof_path":             None,                # filled by EvidenceManager if High
            "statut_validation":      FRAUD_VALIDATION_STATUS_PENDING,
            "commentaire_validation": None,
            "validateur":             None,
            "date_validation":        None,
        }

        # Terminal log
        sep = "!" if niveau == "High" else "-"
        print(f"\n  [{sep*3} FRAUD ALERT {niveau.upper()} {sep*3}]")
        print(f"  Student   : {nom}")
        print(f"  Type      : {type_fraude}")
        print(f"  Confidence: {confiance:.0%}")
        print(f"  Session   : {session_id}")
        print(f"  Time      : {ts}")
        print(f"  [{sep*22}]\n")

        return incident

    def reset_student(self, nom: str) -> None:
        """Clear cooldown + streak for a student (e.g. when they leave)."""
        self._last_alert.pop(nom, None)
        self._med_streak.pop(nom, None)

    # ── OSD overlay ──────────────────────────────────────────────────────────

    def dessiner_alerte(
        self,
        frame:       np.ndarray,
        nom:         str,
        niveau:      str,
        type_fraude: str,
    ) -> np.ndarray:
        """
        Draw a flashing alert banner on the video frame.
        Only draws for Medium and High levels.
        """
        if niveau not in ("Medium", "High"):
            return frame

        h, w    = frame.shape[:2]
        couleur = (0, 0, 200) if niveau == "High" else (0, 140, 255)
        texte   = f"FRAUD {niveau}: {nom} | {type_fraude}"

        # Flash every 0.5 s
        if int(time.time() * 2) % 2 == 0:
            cv2.rectangle(frame, (0, h - 54), (w, h), couleur, -1)
            cv2.putText(
                frame, texte,
                (14, h - 16),
                cv2.FONT_HERSHEY_SIMPLEX, 0.75,
                (255, 255, 255), 2,
            )
        return frame
