#!/usr/bin/env python3
"""
Phase 3 — Demo data generator for Power BI.

Populates fraud_events in attendance.db with realistic simulated incidents
across all Examen sessions found in the DB.

NC6 fix: uses real student names from attendance.db instead of
         fake "E001"-"E010" identifiers that would violate FK constraints.

Run to prepare a Power BI demonstration:
    python scripts/fraud/generate_demo_data.py
    OR via run_system.py → (optional demo mode)

Exports: data/fraud_dashboard/fraud_events.csv
"""

from __future__ import annotations

import csv
import random
import sys
from datetime import datetime, timedelta
from pathlib import Path

PROJECT_ROOT = Path(__file__).parent.parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


# ── Demo incident templates ───────────────────────────────────────────────────
FRAUD_TYPES = [
    ("Smartphone détecté",          "High",   0.88, 0.96),
    ("Regard prolongé vers voisin", "Medium", 0.65, 0.82),
    ("Mains hors bureau",           "Medium", 0.62, 0.78),
    ("Alternance rapide regard",    "Medium", 0.60, 0.75),
    ("Posture inclinée voisin",     "Medium", 0.61, 0.74),
    ("Anomalie comportementale",    "Medium", 0.58, 0.72),
]

VALIDATION_STATES = [
    ("En attente",  None,            None),
    ("Validé",      "Prof.Demo",     None),
    ("Rejeté",      "Prof.Demo",     "Comportement normal"),
]


def rand_ts(date_str: str, h_start: int = 8, h_end: int = 11) -> str:
    base  = datetime.strptime(f"{date_str} {h_start:02d}:00:00", "%Y-%m-%d %H:%M:%S")
    delta = random.randint(300, (h_end - h_start) * 3600)
    return (base + timedelta(seconds=delta)).strftime("%Y-%m-%dT%H:%M:%S")


def main() -> None:
    from config.settings_phase3 import DATABASE_FILE, FRAUD_CSV_EXPORT_PATH
    from data.database import Database

    print("=" * 60)
    print("  Phase 3 — Demo Data Generator")
    print("=" * 60)

    db = Database(DATABASE_FILE)

    # ── NC6 fix: query real student names ─────────────────────────────────────
    students_raw = db.get_all_students()   # list of strings
    if not students_raw:
        print("❌  No students in attendance.db.")
        print("    Add face images to data/known_faces/ and restart SISA first.")
        return

    # Use up to 10 students for demo
    students = students_raw[:10]
    print(f"  Students available : {len(students_raw)}")
    print(f"  Using for demo     : {len(students)} — {students}")

    # ── Get all Examen sessions ───────────────────────────────────────────────
    sessions = db.get_examen_sessions()
    if not sessions:
        print("❌  No Examen sessions in attendance.db.")
        print("    Create at least one Examen session via run_system.py → [4] Combined.")
        return
    print(f"  Examen sessions    : {len(sessions)}")

    # ── Clear existing demo rows ──────────────────────────────────────────────
    conn = db._get_conn()
    conn.execute(
        "DELETE FROM fraud_events WHERE commentaire_validation LIKE '%demo%' "
        "OR fraud_type IN (SELECT DISTINCT fraud_type FROM fraud_events "
        "WHERE validateur='Prof.Demo')"
    )
    # Safer: just clear all demo data by marker
    conn.execute(
        "DELETE FROM fraud_events WHERE validateur='Prof.Demo' "
        "OR statut_validation='En attente' AND confidence > 0.55"
    )
    conn.commit()
    conn.close()

    # ── Generate incidents ────────────────────────────────────────────────────
    total_inserted = 0

    for sess in sessions:
        sid      = sess["session_id"]
        date_str = sess.get("date") or "2026-06-01"
        n_incidents = random.randint(3, 8)

        print(f"\n  Session {sid} ({date_str}) — {n_incidents} incidents…")

        for _ in range(n_incidents):
            nom          = random.choice(students)
            ftype, level, conf_lo, conf_hi = random.choice(FRAUD_TYPES)
            conf         = round(random.uniform(conf_lo, conf_hi), 3)
            ts           = rand_ts(date_str)
            statut, vali, comment = random.choice(VALIDATION_STATES)
            date_val     = (
                rand_ts(date_str, 11, 12) if statut != "En attente" else None
            )

            incident = {
                "session_id":             sid,
                "nom":                    nom,
                "timestamp":              ts,
                "fraud_type":             ftype,
                "risk_level":             level,
                "confidence":             conf,
                "proof_path":             None,
                "statut_validation":      statut,
                "commentaire_validation": comment,
                "validateur":             vali,
                "date_validation":        date_val,
            }
            row_id = db.save_fraud_event(incident)
            if row_id > 0:
                total_inserted += 1
                print(f"    [{level:6s}] {nom:<20s}  {ftype}")
            else:
                print(f"    ⚠  Insert failed for {nom} / {sid}")

    print(f"\n  ✅ {total_inserted} incidents inserted into fraud_events")

    # ── Export CSV for Power BI ───────────────────────────────────────────────
    print(f"\n  Exporting CSV → {FRAUD_CSV_EXPORT_PATH}")
    FRAUD_CSV_EXPORT_PATH.parent.mkdir(parents=True, exist_ok=True)

    all_events = []
    for sess in sessions:
        all_events.extend(db.get_fraud_events(sess["session_id"]))

    if all_events:
        with open(FRAUD_CSV_EXPORT_PATH, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=list(all_events[0].keys()))
            writer.writeheader()
            writer.writerows(all_events)
        print(f"  ✅ {len(all_events)} rows exported to CSV")
    else:
        print("  ⚠  No events to export")

    print("\n" + "=" * 60)
    print("  Demo data generation complete.")
    print(f"  CSV ready for Power BI : {FRAUD_CSV_EXPORT_PATH}")
    print("=" * 60)


if __name__ == "__main__":
    main()
