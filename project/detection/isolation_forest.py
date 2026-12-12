# detection/isolation_forest.py
"""
Phase 3 — Isolation Forest anomaly detector.

Detects behavioural patterns that deviate from the trained
normal-student profile, independent of predefined rules.
One instance per tracked student (C9 fix).
"""

from __future__ import annotations

import numpy as np
from pathlib import Path

from config.settings_phase3 import ISO_FOREST_MODEL_PATH


class AnomalyDetector:
    """
    Wraps a trained sklearn IsolationForest model.
    One instance per tracked student keeps anomaly scoring isolated.

    Usage:
        det = AnomalyDetector()
        ok  = det.charger()
        if ok:
            est_anormal, score = det.analyser(vector_7_values)
    """

    def __init__(self, model_path: Path | None = None) -> None:
        self._path  = Path(model_path) if model_path else ISO_FOREST_MODEL_PATH
        self._model = None

    def charger(self) -> bool:
        """Load model from disk. Returns True on success."""
        if not self._path.exists():
            print(
                f"[IsolationForest] Model not found: {self._path}\n"
                "  Fix: run_system.py → [8] Train Phase 3 models"
            )
            return False
        try:
            import joblib
            self._model = joblib.load(str(self._path))
            return True
        except Exception as exc:
            print(f"[IsolationForest] Load failed: {exc}")
            return False

    @property
    def model_loaded(self) -> bool:
        return self._model is not None

    def analyser(self, vector: list[float]) -> tuple[bool, float]:
        """
        Classify a normalised 7-value feature vector.

        Returns
        -------
        est_anormal : bool  — True if behaviour deviates from normal
        score       : float — decision function value
                              positive → normal, negative → anomalous
        """
        if self._model is None:
            return False, 0.0

        x          = np.array(vector, dtype=np.float32).reshape(1, -1)
        prediction = self._model.predict(x)[0]          # 1=normal, -1=anomaly
        score      = float(self._model.decision_function(x)[0])
        return (prediction == -1), round(score, 4)
