# detection/fusion_engine.py
"""
Phase 3 — Voting fusion of all 4 detection components.

Combines YOLO, composite score, LSTM, and IsolationForest
into a single final risk level via weighted vote.

Voting rules:
    YOLO object detected (conf >= threshold)  → +2 High
    Composite score High                      → +2 High
    Composite score Medium                    → +1 Medium
    LSTM High                                 → +2 High
    LSTM Medium                               → +1 Medium
    IsolationForest anomaly                   → +1 Medium

Decision:
    votes_high   >= 2                         → High
    votes_medium >= 2 OR votes_high == 1      → Medium
    otherwise                                 → Low
"""

from __future__ import annotations

from config.settings_phase3 import YOLO_CONFIDENCE_THRESHOLD


class FusionEngine:
    """
    Stateless fusion engine — one instance can be shared or per-student.
    Call fusionner() once per analysis cycle.
    """

    def fusionner(
        self,
        yolo_resultat: dict,
        score:         float,
        niveau_score:  str,
        niveau_lstm:   str,
        est_anormal:   bool,
    ) -> tuple[str, dict]:
        """
        Combine all 4 detector outputs into a final risk level.

        Parameters
        ----------
        yolo_resultat : dict from YoloDetector.analyser()
        score         : float from CompositeScoreEngine.calculer()
        niveau_score  : str   from CompositeScoreEngine.calculer()
        niveau_lstm   : str   from LSTMFraudDetector.predire()
        est_anormal   : bool  from AnomalyDetector.analyser()

        Returns
        -------
        niveau_final : str  — 'Low' | 'Medium' | 'High'
        votes        : dict — full audit trail of votes
        """
        votes_high   = 0
        votes_medium = 0
        detail       = {}

        # Vote 1 — YOLO (strongest signal)
        if yolo_resultat["objet_detecte"] and \
                yolo_resultat["confiance"] >= YOLO_CONFIDENCE_THRESHOLD:
            votes_high += 2
            detail["yolo"] = f"+2 High (objet={yolo_resultat['type_objet']}, " \
                              f"conf={yolo_resultat['confiance']:.0%})"
        else:
            detail["yolo"] = "0 (no forbidden object)"

        # Vote 2 — Composite score
        if niveau_score == "High":
            votes_high += 2
            detail["score"] = f"+2 High (score={score:.3f})"
        elif niveau_score == "Medium":
            votes_medium += 1
            detail["score"] = f"+1 Medium (score={score:.3f})"
        else:
            detail["score"] = f"0 Low (score={score:.3f})"

        # Vote 3 — LSTM
        if niveau_lstm == "High":
            votes_high += 2
            detail["lstm"] = "+2 High"
        elif niveau_lstm == "Medium":
            votes_medium += 1
            detail["lstm"] = "+1 Medium"
        else:
            detail["lstm"] = f"0 Low (buffer not full or Low)"

        # Vote 4 — Isolation Forest
        if est_anormal:
            votes_medium += 1
            detail["iso_forest"] = "+1 Medium (anomaly)"
        else:
            detail["iso_forest"] = "0 (normal)"

        # Final decision
        if votes_high >= 2:
            niveau_final = "High"
        elif votes_medium >= 2 or votes_high == 1:
            niveau_final = "Medium"
        else:
            niveau_final = "Low"

        votes = {
            "votes_high":   votes_high,
            "votes_medium": votes_medium,
            "detail":       detail,
            "decision":     niveau_final,
        }
        return niveau_final, votes
