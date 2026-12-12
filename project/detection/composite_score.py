# detection/composite_score.py
"""
Phase 3 — Weighted composite risk score.

Combines MediaPipe features + YOLO result into a single
risk score [0.0, 1.0] and risk level Low / Medium / High.
Weights and thresholds are read from settings_phase3.
"""

from __future__ import annotations

from config.settings_phase3 import (
    COMPOSITE_WEIGHTS,
    RISK_HIGH_THRESHOLD,
    RISK_MEDIUM_THRESHOLD,
    HEAD_YAW_MAX,
    BODY_LEAN_MAX,
    GAZE_ALT_MAX,
)


class CompositeScoreEngine:
    """
    Stateless scoring engine — one instance can be shared or per-student.
    Call calculer() on every frame where features are available.
    """

    # ── Public API ───────────────────────────────────────────────────────────

    def calculer(
        self,
        features:      dict,
        yolo_resultat: dict,
    ) -> tuple[float, str, dict]:
        """
        Compute risk score from MediaPipe features and YOLO result.

        Parameters
        ----------
        features : dict from BehaviorExtractor.extraire()
        yolo_resultat : dict from YoloDetector.analyser()
            Uses best-object fields (objet_detecte / confiance).

        Returns
        -------
        score  : float  — 0.0 to 1.0
        niveau : str    — 'Low' | 'Medium' | 'High'
        detail : dict   — per-signal breakdown for logging/UI
        """
        W = COMPOSITE_WEIGHTS

        # Signal 1 — forbidden object (YOLO best object)
        yolo_val     = yolo_resultat["confiance"] if yolo_resultat["objet_detecte"] else 0.0
        contrib_yolo = W["yolo"] * yolo_val

        # Signal 2 — head yaw (looking sideways at a neighbour)
        yaw_val      = self._norm(abs(features["head_yaw"]),        HEAD_YAW_MAX)
        contrib_yaw  = W["head_yaw"] * yaw_val

        # Signal 3 — hidden hands (consulted something under the desk)
        hand_val     = 1.0 - features["hand_visibility"]           # 0=visible, 1=hidden
        contrib_hand = W["hands"] * hand_val

        # Signal 4 — gaze alternation rate (copy pattern)
        gaze_val     = self._norm(features["gaze_alt_rate"],        GAZE_ALT_MAX)
        contrib_gaze = W["gaze"] * gaze_val

        # Signal 5 — lateral body lean
        lean_val     = self._norm(features["body_lean_angle"],      BODY_LEAN_MAX)
        contrib_lean = W["body_lean"] * lean_val

        score  = round(
            min(contrib_yolo + contrib_yaw + contrib_hand
                + contrib_gaze + contrib_lean, 1.0),
            3
        )
        niveau = self._classify(score)

        detail = {
            "score_total": score,
            "niveau":      niveau,
            "contributions": {
                "yolo":      round(contrib_yolo, 3),
                "head_yaw":  round(contrib_yaw,  3),
                "hands":     round(contrib_hand, 3),
                "gaze":      round(contrib_gaze, 3),
                "body_lean": round(contrib_lean, 3),
            },
            "raw": {
                "objet_detecte":    yolo_resultat["objet_detecte"],
                "type_objet":       yolo_resultat["type_objet"],
                "head_yaw":         features["head_yaw"],
                "hand_visibility":  features["hand_visibility"],
                "gaze_alt_rate":    features["gaze_alt_rate"],
                "body_lean_angle":  features["body_lean_angle"],
            },
        }
        return score, niveau, detail

    # ── Private helpers ──────────────────────────────────────────────────────

    @staticmethod
    def _norm(value: float, max_val: float) -> float:
        if max_val == 0:
            return 0.0
        return min(abs(value) / max_val, 1.0)

    @staticmethod
    def _classify(score: float) -> str:
        if score >= RISK_HIGH_THRESHOLD:
            return "High"
        if score >= RISK_MEDIUM_THRESHOLD:
            return "Medium"
        return "Low"
