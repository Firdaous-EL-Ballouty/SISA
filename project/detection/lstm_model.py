# detection/lstm_model.py
"""
Phase 3 — LSTM temporal fraud detector + sliding-window buffer.

C3 fix: TensorFlow version is checked at load time.
        TF 2.13.x required — TF >=2.14 breaks protobuf + Keras 3 .h5 load.
NC10 fix: LSTM_WINDOW_SIZE from settings (150 frames @ 30 fps ≈ 5 s).
"""

from __future__ import annotations

import numpy as np
from pathlib import Path

from config.settings_phase3 import (
    LSTM_MODEL_PATH,
    LSTM_WINDOW_SIZE,
    LSTM_N_FEATURES,
    HEAD_YAW_MAX,
    HEAD_PITCH_MAX,
    BODY_LEAN_MAX,
    GAZE_ALT_MAX,
)

_CLASSES = ["Low", "Medium", "High"]


# ── Model loader ─────────────────────────────────────────────────────────────

def _load_model(path: Path):
    """
    Load the Keras .h5 model with a TF version guard (C3 fix).
    Raises RuntimeError with a clear fix message on version mismatch.
    """
    try:
        import tensorflow as tf
    except ImportError:
        raise RuntimeError(
            "TensorFlow not installed.\n"
            "  Fix: pip install tensorflow==2.13.0"
        )

    major, minor = (int(x) for x in tf.__version__.split(".")[:2])

    if (major, minor) < (2, 13):
        raise RuntimeError(
            f"TensorFlow {tf.__version__} too old — need 2.13.x.\n"
            "  Fix: pip install tensorflow==2.13.0"
        )
    if (major, minor) >= (2, 14):
        raise RuntimeError(
            f"TensorFlow {tf.__version__} has a protobuf conflict with mediapipe "
            "and Keras 3 cannot load .h5 files saved with TF 2.13.\n"
            "  Fix: pip install tensorflow==2.13.0"
        )

    if not path.exists():
        raise FileNotFoundError(
            f"LSTM model not found: {path}\n"
            "  Fix: run_system.py → [8] Train Phase 3 models"
        )

    import warnings
    warnings.filterwarnings("ignore")
    return tf.keras.models.load_model(str(path))


# ── Temporal buffer ───────────────────────────────────────────────────────────

class TemporalBuffer:
    """
    Sliding-window buffer that feeds the LSTM.
    One instance per tracked student (C9 fix).
    Holds LSTM_WINDOW_SIZE frames × LSTM_N_FEATURES values.
    """

    def __init__(
        self,
        size:     int = LSTM_WINDOW_SIZE,
        features: int = LSTM_N_FEATURES,
    ) -> None:
        self._size:     int         = size
        self._features: int         = features
        self._data:     list[list]  = []

    def ajouter(self, vector: list[float]) -> None:
        """Append a normalised feature vector; drop oldest if full."""
        self._data.append(list(vector))
        if len(self._data) > self._size:
            self._data.pop(0)

    def est_plein(self) -> bool:
        return len(self._data) == self._size

    def obtenir(self) -> np.ndarray:
        """Return buffer as (WINDOW_SIZE, N_FEATURES) array."""
        return np.array(self._data, dtype=np.float32)

    def progression(self) -> int:
        """Fill percentage 0–100."""
        return int(len(self._data) / self._size * 100)

    def reset(self) -> None:
        self._data.clear()


# ── LSTM detector ─────────────────────────────────────────────────────────────

class LSTMFraudDetector:
    """
    Wraps the trained Keras LSTM model.
    One instance per tracked student (C9 fix) — each student has
    their own TemporalBuffer and prediction state.

    Usage:
        detector = LSTMFraudDetector()
        ok = detector.charger()
        if ok:
            niveau, conf = detector.predire(buffer.obtenir())
    """

    def __init__(self, model_path: Path | None = None) -> None:
        self._path:   Path       = Path(model_path) if model_path else LSTM_MODEL_PATH
        self._model              = None
        self.buffer: TemporalBuffer = TemporalBuffer()

    def charger(self) -> bool:
        """Load model from disk. Returns True on success."""
        try:
            self._model = _load_model(self._path)
            return True
        except (RuntimeError, FileNotFoundError, Exception) as exc:
            print(f"[LSTM] Load failed: {exc}")
            return False

    @property
    def model_loaded(self) -> bool:
        return self._model is not None

    def predire(self, sequence: np.ndarray) -> tuple[str, float]:
        """
        Predict risk level from a (WINDOW_SIZE, N_FEATURES) sequence.

        Returns ('Low', 0.0) if model not loaded.
        """
        if self._model is None:
            return "Low", 0.0

        entry  = sequence.reshape(1, LSTM_WINDOW_SIZE, LSTM_N_FEATURES)
        probas = self._model.predict(entry, verbose=0)[0]
        idx    = int(np.argmax(probas))
        return _CLASSES[idx], round(float(probas[idx]), 3)


# ── Feature vectoriser ────────────────────────────────────────────────────────

def features_vers_vecteur(
    features:      dict,
    yolo_resultat: dict,
) -> list[float]:
    """
    Convert BehaviorExtractor + YoloDetector outputs into a
    normalised 7-value vector for LSTM / IsolationForest input.

    All values are clipped to [0.0, 1.0].
    """
    def n(val, mx): return min(abs(val) / mx, 1.0) if mx else 0.0

    return [
        n(features["head_yaw"],        HEAD_YAW_MAX),
        n(features["head_pitch"],      HEAD_PITCH_MAX),
        (features["gaze_x"] + 1) / 2,               # [-1,1] → [0,1]
        (features["gaze_y"] + 1) / 2,
        features["hand_visibility"],                 # already [0,1]
        n(features["body_lean_angle"], BODY_LEAN_MAX),
        yolo_resultat["confiance"] if yolo_resultat["objet_detecte"] else 0.0,
    ]
