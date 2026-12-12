# Phase 3 — Fraud Detection: Setup & Run Guide

## What Was Integrated

Phase 3 (fraud detection) is now **fully integrated** into SISA (Phase 1+2).
All fraud data writes to the existing `attendance.db`. No separate database.

### New Files (23)
```
config/settings_phase3.py          ← All Phase 3 constants + dep checker
requirements_phase3.txt            ← Pinned deps (install order matters)
detection/                         ← Detection pipeline (6 modules)
  behavior_extractor.py            ← MediaPipe 7-feature extractor (per-student)
  yolo_detector.py                 ← YOLOv8 forbidden-object detector
  composite_score.py               ← Weighted score 0→1
  lstm_model.py                    ← LSTM temporal detector + TemporalBuffer
  isolation_forest.py              ← Unsupervised anomaly detector
  fusion_engine.py                 ← 4-way voting → Low/Medium/High
alerts/
  alert_manager.py                 ← Cooldown + per-level escalation
  evidence_manager.py              ← JPEG snapshot on High alerts
core/face_identity_tracker.py      ← Multi-student CSRT tracking + re-ID
data/migrate_fraud.py              ← Idempotent migration (fraud_events table)
ui/qt_fraud_thread.py              ← QThread: camera 3 → full pipeline
ui/qt_fraud_tab.py                 ← Fraud tab widget (combined + standalone)
ui/qt_fraud_validation_ui.py       ← Professor review dialog (auth-gated)
ui/qt_phase3_window.py             ← Standalone Phase 3 main window
phase3.py                          ← Standalone entry point
scripts/fraud/
  train_lstm.py                    ← Train LSTM model (~3 min)
  train_isolation_forest.py        ← Train Isolation Forest (~5 sec)
  generate_demo_data.py            ← Power BI demo data (real student names)
```

### Modified Files (4 — minimal changes only)
```
data/database.py                   ← +3 lines WAL/timeout + 5 fraud methods
core/concentration_tracker.py      ← +1 method reset_session_clock()
ui/qt_combined_window.py           ← +3rd tab + 9 minimal hooks
run_system.py                      ← +8-option menu + Phase 3 functions
```

---

## First-Time Setup (run once)

### Step 1 — Install Phase 3 dependencies
```bash
# Order matters — do NOT reorder
pip install mediapipe==0.10.9
pip install tensorflow==2.13.0
pip install ultralytics>=8.0.0
# OR:
pip install -r requirements_phase3.txt
```

### Step 2 — Add YOLOv8 model
```bash
# Option A: copy from original Phase 3 folder
cp fraud_detection_phase3/models/yolov8n.pt models/

# Option B: download with internet
python -c "from ultralytics import YOLO; YOLO('yolov8n.pt')"
mv yolov8n.pt models/
```

### Step 3 — Run migrations
```bash
python run_system.py
# → [6] Migration
```

### Step 4 — Train ML models
```bash
python run_system.py
# → [8] Train Phase 3 models
# Isolation Forest: ~5 seconds
# LSTM: ~3 minutes (requires TF 2.13.0)
```

### Step 5 — Configure camera
Add to your `.env` file:
```env
FRAUD_CAMERA_URL=3       # camera index for fraud camera (default: 3)
```

---

## Running Phase 3

### Standalone (fraud only)
```bash
python run_system.py → [3]
# OR directly:
python phase3.py
```

### Combined (full system — recommended)
```bash
python run_system.py → [4]
# Opens tabbed window:
#   Tab 1 (Ctrl+1): Phase 1 — Attendance
#   Tab 2 (Ctrl+2): Phase 2 — Concentration
#   Tab 3 (Ctrl+3): Phase 3 — Fraud Detection
```

### In combined mode — starting fraud detection
1. Click **Phase 3 — Fraude** tab (or Ctrl+3)
2. Select an **Examen** session from the dropdown
3. Click **▶ Démarrer la détection de fraude**
4. Phase 2 tab automatically greys out (CPU freed for fraud pipeline)
5. To stop: click **⏹ Arrêter** → Phase 2 automatically resumes

---

## Cameras
| Camera | Index | Purpose |
|--------|-------|---------|
| Entry  | 0     | Phase 1 — door in |
| Exit   | 1     | Phase 1 — door out |
| Class  | 2     | Phase 2 — concentration |
| Fraud  | 3     | Phase 3 — desk-level fraud |

---

## Detection Pipeline
```
Frame (every N frames, adaptive)
  ↓
FaceIdentityTracker → {nom: bbox} for up to 5 students
  ↓
YoloDetector (full frame) → all forbidden objects + bboxes
  ↓
For each student:
  ├─ BehaviorExtractor (cropped region) → 7 MediaPipe features
  ├─ Attribute YOLO objects by spatial overlap
  ├─ CompositeScoreEngine → score 0→1
  ├─ TemporalBuffer → LSTM → temporal risk level
  ├─ IsolationForest → anomaly detection
  └─ FusionEngine (4-way vote) → Low / Medium / High
        │
        ├─ Medium → AlertManager (cooldown 10s) → DB save
        └─ High   → EvidenceManager (JPEG) + AlertManager (cooldown 30s) → DB save
```

---

## Database
All fraud data lives in `data/attendance.db`:
```sql
fraud_events (
  id, session_id, nom, timestamp, fraud_type,
  risk_level, confidence, proof_path,
  statut_validation,          -- En attente / Validé / Rejeté
  commentaire_validation, validateur, date_validation
)
```

### Professor review
- Combined mode: Phase 3 tab → **📋 Valider alertes**
- Standalone: Édition → **Valider les alertes de fraude…**
- Requires professor authentication (same as Phase 1)

### Power BI export
```bash
python scripts/fraud/generate_demo_data.py
# → data/fraud_dashboard/fraud_events.csv
```

---

## Conflict Resolutions Applied
| # | Conflict | Fix |
|---|----------|-----|
| C1 | session_manager.py collision | Phase 3 version dropped |
| C2 | mediapipe ≥0.10.10 breaks mp.solutions | Pinned ==0.10.9 |
| C3 | TF ≥2.14 breaks .h5 load | Pinned ==2.13.0 + version guard |
| C4 | stop_video() missing fraud thread | getattr guard added |
| C5 | handle_shutdown() missing finalize | try/except block added |
| C6 | run_system.py menu shift | Atomic 8-option replacement |
| C7 | Ctrl+3 missing | QShortcut added |
| C8 | Coord system mismatch | face_result_to_xyxy() + boxes_overlap() |
| C9 | Single-student extractor | Per-student lazy instantiation |
| C10 | LSTM frame rate wrong | PROCESS_EVERY_N=1, adaptive skip |
| C11 | Migration not auto-run | _check_migration() before Start |
| NC1 | DB no timeout | timeout=10 + WAL + busy_timeout=5000 |
| NC2 | YOLO single object | objets_interdits[] with bboxes |
| NC3 | models/evidence/ missing | mkdir(exist_ok=True) in settings |
| NC4 | YOLOv8 offline crash | check_phase3_deps() at startup |
| NC5 | ConcentrationTracker stale | reset_session_clock() added |
| NC6 | Demo data fake IDs | get_all_students() from DB |
| NC7 | FaceRecognizer 4th thread | Own instance in standalone mode |
