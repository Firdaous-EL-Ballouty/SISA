#!/usr/bin/env python3
"""
Phase 3 — LSTM fraud model training script.

Generates simulated behavioral data, builds a 2-layer LSTM,
trains it, and saves the model to models/lstm_fraud_model.h5.

Run ONCE before using Phase 3:
    python scripts/fraud/train_lstm.py
    OR via run_system.py → [8] Train Phase 3 models

Save path:  <project_root>/models/lstm_fraud_model.h5
Settings:   LSTM_WINDOW_SIZE, LSTM_N_FEATURES from config/settings_phase3.py
TF version: must be 2.13.x (C3 fix — checked at startup)
"""

from __future__ import annotations

import os
import sys
import warnings
warnings.filterwarnings("ignore")

from pathlib import Path

PROJECT_ROOT = Path(__file__).parent.parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

os.environ["TF_CPP_MIN_LOG_LEVEL"] = "3"


def _check_tf() -> None:
    """C3 fix: abort with a clear message if TF version is wrong."""
    try:
        import tensorflow as tf
    except ImportError:
        print("❌  TensorFlow not installed.")
        print("    Fix: pip install tensorflow==2.13.0")
        sys.exit(1)
    major, minor = (int(x) for x in tf.__version__.split(".")[:2])
    if (major, minor) < (2, 13):
        print(f"❌  TensorFlow {tf.__version__} too old — need 2.13.x.")
        print("    Fix: pip install tensorflow==2.13.0")
        sys.exit(1)
    if (major, minor) >= (2, 14):
        print(f"❌  TensorFlow {tf.__version__} incompatible — protobuf "
              "conflict + Keras 3 .h5 load issues.")
        print("    Fix: pip install tensorflow==2.13.0")
        sys.exit(1)
    print(f"  ✅ TensorFlow {tf.__version__}")


def main() -> None:
    from config.settings_phase3 import (
        LSTM_MODEL_PATH, LSTM_WINDOW_SIZE, LSTM_N_FEATURES, MODELS_DIR,
    )

    print("=" * 60)
    print("  LSTM Fraud Model Training — Phase 3")
    print("=" * 60)

    _check_tf()

    import numpy as np
    import tensorflow as tf
    from tensorflow import keras

    N_CLASSES   = 3
    N_SEQ       = 1500          # 500 per class
    EPOCHS      = 30
    BATCH_SIZE  = 32
    W           = LSTM_WINDOW_SIZE
    F           = LSTM_N_FEATURES

    # ── 1. Generate simulated data ────────────────────────────────────────────
    print(f"\n[1/4] Generating {N_SEQ} sequences ({W}×{F}) …")

    def normal(n):
        seqs = []
        for _ in range(n):
            s = np.zeros((W, F))
            for t in range(W):
                s[t] = [
                    np.random.normal(0.05, 0.08),
                    np.random.normal(0.10, 0.06),
                    np.random.normal(0.50, 0.05),
                    np.random.normal(0.45, 0.05),
                    np.random.uniform(0.85, 1.00),
                    np.random.normal(0.02, 0.02),
                    0.0,
                ]
            seqs.append(np.clip(s, 0, 1))
        return seqs

    def suspect(n):
        seqs = []
        for _ in range(n):
            s = np.zeros((W, F))
            for t in range(W):
                yaw = 0.6 if (t % 40) < 15 else 0.1
                s[t] = [
                    np.random.normal(yaw, 0.10),
                    np.random.normal(0.12, 0.07),
                    np.random.normal(0.3 if (t % 40) < 15 else 0.5, 0.08),
                    np.random.normal(0.45, 0.06),
                    np.random.uniform(0.50, 0.90),
                    np.random.normal(0.15, 0.08),
                    0.0,
                ]
            seqs.append(np.clip(s, 0, 1))
        return seqs

    def fraude(n):
        seqs = []
        for _ in range(n):
            s   = np.zeros((W, F))
            typ = np.random.choice(["smartphone", "copie"])
            for t in range(W):
                if typ == "smartphone":
                    s[t] = [
                        np.random.normal(0.15, 0.08),
                        np.random.normal(0.65, 0.10),
                        np.random.normal(0.50, 0.05),
                        np.random.normal(0.85, 0.07),
                        np.random.uniform(0.00, 0.20),
                        np.random.normal(0.05, 0.03),
                        np.random.uniform(0.75, 0.99),
                    ]
                else:
                    c = 0.8 if (t % 20) < 10 else 0.15
                    s[t] = [
                        np.random.normal(c, 0.08),
                        np.random.normal(0.12, 0.05),
                        np.random.normal(0.1 if c > 0.5 else 0.9, 0.06),
                        np.random.normal(0.45, 0.05),
                        np.random.uniform(0.10, 0.50),
                        np.random.normal(0.35, 0.10),
                        0.0,
                    ]
            seqs.append(np.clip(s, 0, 1))
        return seqs

    n_per = N_SEQ // 3
    X = np.array(normal(n_per) + suspect(n_per) + fraude(n_per))
    Y = np.vstack([
        np.tile([1, 0, 0], (n_per, 1)),
        np.tile([0, 1, 0], (n_per, 1)),
        np.tile([0, 0, 1], (n_per, 1)),
    ])
    idx = np.random.permutation(len(X))
    X, Y = X[idx], Y[idx]
    print(f"    X shape: {X.shape}   Y shape: {Y.shape}")

    # ── 2. Build model ────────────────────────────────────────────────────────
    print("\n[2/4] Building LSTM model …")
    model = keras.Sequential([
        keras.layers.LSTM(64, input_shape=(W, F), return_sequences=True),
        keras.layers.Dropout(0.2),
        keras.layers.LSTM(32),
        keras.layers.Dropout(0.2),
        keras.layers.Dense(16, activation="relu"),
        keras.layers.Dense(N_CLASSES, activation="softmax"),
    ])
    model.compile(
        optimizer="adam",
        loss="categorical_crossentropy",
        metrics=["accuracy"],
    )
    model.summary()

    # ── 3. Train ──────────────────────────────────────────────────────────────
    print(f"\n[3/4] Training ({EPOCHS} epochs, early-stop on val_accuracy) …")
    split = int(0.8 * len(X))
    hist = model.fit(
        X[:split], Y[:split],
        epochs          = EPOCHS,
        batch_size      = BATCH_SIZE,
        validation_data = (X[split:], Y[split:]),
        callbacks       = [keras.callbacks.EarlyStopping(
            monitor="val_accuracy", patience=5, restore_best_weights=True
        )],
        verbose = 1,
    )
    best_acc = max(hist.history["val_accuracy"])
    print(f"\n    Best val_accuracy : {best_acc:.1%}")

    # ── 4. Save ───────────────────────────────────────────────────────────────
    print(f"\n[4/4] Saving model → {LSTM_MODEL_PATH}")
    MODELS_DIR.mkdir(exist_ok=True)
    model.save(str(LSTM_MODEL_PATH))

    print("\n" + "=" * 60)
    print("  ✅ LSTM model saved successfully!")
    print(f"     Path : {LSTM_MODEL_PATH}")
    print("  Next  : run_system.py → [3] Phase 3 standalone")
    print("=" * 60)


if __name__ == "__main__":
    main()
