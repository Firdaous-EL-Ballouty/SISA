#!/usr/bin/env python3
"""
Phase 3 — Isolation Forest training script.

Generates simulated normal-behavior vectors, trains an IsolationForest,
and saves the model to models/isolation_forest_model.pkl.

Run ONCE before using Phase 3 (takes < 10 seconds):
    python scripts/fraud/train_isolation_forest.py
    OR via run_system.py → [8] Train Phase 3 models

Save path: <project_root>/models/isolation_forest_model.pkl
Settings:  ISO_FOREST_CONTAMINATION, ISO_FOREST_MODEL_PATH from settings_phase3.py
"""

from __future__ import annotations

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).parent.parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


def main() -> None:
    import numpy as np
    import joblib
    from sklearn.ensemble import IsolationForest

    from config.settings_phase3 import (
        ISO_FOREST_MODEL_PATH, ISO_FOREST_CONTAMINATION, MODELS_DIR,
    )

    print("=" * 60)
    print("  Isolation Forest Training — Phase 3")
    print("=" * 60)

    N = 5000

    # ── 1. Generate normal-behavior vectors ───────────────────────────────────
    print(f"\n[1/3] Generating {N} normal-behavior vectors …")
    data = np.zeros((N, 7))
    for i in range(N):
        data[i] = [
            np.random.normal(0.06, 0.08),
            np.random.normal(0.12, 0.07),
            np.random.normal(0.50, 0.07),
            np.random.normal(0.48, 0.06),
            np.random.uniform(0.80, 1.00),
            np.random.normal(0.03, 0.03),
            0.0,
        ]
    data = np.clip(data, 0, 1)
    print(f"    Shape: {data.shape}")

    # ── 2. Train ──────────────────────────────────────────────────────────────
    print(f"\n[2/3] Training IsolationForest "
          f"(contamination={ISO_FOREST_CONTAMINATION}) …")
    model = IsolationForest(
        n_estimators  = 100,
        contamination = ISO_FOREST_CONTAMINATION,
        random_state  = 42,
        n_jobs        = -1,
    )
    model.fit(data)
    print("    Training complete.")

    # ── 3. Quick sanity check ─────────────────────────────────────────────────
    print("\n[3/3] Quick sanity check …")
    v_normal  = np.array([[0.05, 0.10, 0.50, 0.48, 0.95, 0.02, 0.0 ]])
    v_anomaly = np.array([[0.15, 0.70, 0.50, 0.90, 0.00, 0.05, 0.95]])

    p_n = model.predict(v_normal)[0]
    s_n = model.decision_function(v_normal)[0]
    p_a = model.predict(v_anomaly)[0]
    s_a = model.decision_function(v_anomaly)[0]

    label = lambda p: "Normal ✅" if p == 1 else "Anomaly ⚠"
    print(f"    Normal  vector : {label(p_n)} (score={s_n:.4f})")
    print(f"    Anomaly vector : {label(p_a)} (score={s_a:.4f})")

    # Warn if sanity check fails (not fatal — data is random)
    if p_n != 1:
        print("    ⚠  Normal vector flagged as anomaly — rerun to regenerate.")
    if p_a != -1:
        print("    ⚠  Anomaly vector not flagged — rerun to regenerate.")

    # ── 4. Save ───────────────────────────────────────────────────────────────
    print(f"\n[4/3] Saving model → {ISO_FOREST_MODEL_PATH}")
    MODELS_DIR.mkdir(exist_ok=True)
    joblib.dump(model, str(ISO_FOREST_MODEL_PATH))

    print("\n" + "=" * 60)
    print("  ✅ Isolation Forest saved successfully!")
    print(f"     Path : {ISO_FOREST_MODEL_PATH}")
    print("  Next  : run_system.py → [3] Phase 3 standalone")
    print("=" * 60)


if __name__ == "__main__":
    main()
