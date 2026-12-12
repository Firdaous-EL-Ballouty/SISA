#!/usr/bin/env python3
"""
Demo seed script — populates the DB with a complete academic hierarchy AND
9 demo sessions covering every anomaly type, so you can rehearse Option 4
(Validation Center) and Power BI dashboards before the jury demo.

USAGE
─────
    python scripts/populate_demo_anomalies.py            # --reset (default)
    python scripts/populate_demo_anomalies.py --append   # keep existing data

WHAT GETS CREATED
─────────────────
  * 1 année  : 2025-2026
  * 2 semestres  (S1, S2)
  * 1 filière (GINFO — Génie Informatique)
  * 1 module  (ACG — Achat et contrôle de gestion)
  * 2 sous-modules : CG-2026, ACHAT-2026
  * 3 étudiants : noms lus depuis project/data/known_faces/ (vrais étudiants)
  * 2 profs : M.Chater (pw=pw1234), Mme.Diop (pw=pw2026)
  * Enseignements : Chater→CG-2026 dans GINFO, Diop→ACHAT-2026 dans GINFO
  * Responsable module ACG = M.Chater
  * 9 sessions historiques avec une anomalie chacune

ANOMALIES COUVERTES PAR LES 9 SESSIONS
──────────────────────────────────────
  S1 — Tout normal             (3 présents, aucune anomalie)
  S2 — Late arrival            (1 étudiant arrivé après le seuil)
  S3 — Exit without entry      (sortie sans entrée)
  S4 — Entry without exit      (resté jusqu'à la fin)
  S5 — Left early              (parti avant la fin)
  S6 — Concentration anomaly   (avg quasi-constant)
  S7 — Concentration without entry (Phase 2 attentive, Phase 1 absent)
  S8 — Present zero concentration  (Phase 1 présent, Phase 2 endormi)
  S9 — Unknown face detected   (visage inconnu)
"""

from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime, timedelta
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass


# ─────────────────────────── Helpers ───────────────────────────

def _list_real_students(known_faces_dir: Path) -> list:
    """Pull student names from the data/known_faces/ folder (sanitized)."""
    if not known_faces_dir.exists():
        return []
    out = []
    for d in sorted(known_faces_dir.iterdir()):
        if d.is_dir() and any(d.glob("*.jpg")) | any(d.glob("*.jpeg")) | any(d.glob("*.png")):
            # Convert "Asselgui Omar" → "Asselgui_Omar" to match validator
            out.append(d.name.replace(" ", "_"))
    return out


def _reset_db(db_path: Path):
    """Drop everything by deleting the DB file (keeps backups/ folder)."""
    if db_path.exists():
        db_path.unlink()
    # Also wipe WAL/SHM siblings
    for suffix in (".db-wal", ".db-shm"):
        p = db_path.with_suffix(db_path.suffix + suffix.replace(".db", ""))
        if p.exists():
            p.unlink()


# ─────────────────────────── Seed ───────────────────────────

def seed(reset: bool = True):
    from config.settings import DATABASE_FILE, KNOWN_FACES_DIR
    from data.database import Database
    from data.migrate_concentration import migrate as mig_p2
    from security.passwords import hash_password

    db_path = Path(DATABASE_FILE)
    if reset:
        print(f"🗑  Reset : suppression de {db_path}")
        _reset_db(db_path)

    db = Database(db_path)            # re-creates schema + auto-migrates hierarchy
    mig_p2(db_path)

    students = _list_real_students(Path(KNOWN_FACES_DIR))
    if not students:
        students = ["Etudiant_1", "Etudiant_2", "Etudiant_3"]
        print(f"⚠ Aucun étudiant dans known_faces/, utilisation de noms synthétiques")
    while len(students) < 3:
        students.append(f"Etudiant_{len(students) + 1}")
    students = students[:3]
    s1_name, s2_name, s3_name = students
    print(f"📚 Étudiants : {students}")

    for s in students:
        db.add_student(s)

    # ── Hiérarchie académique ──
    db.add_annee("2025-2026", "Année 2025-2026",
                 "2025-09-01", "2026-06-30")
    db.add_semestre("2025-S1", "2025-2026", "Semestre 1", 1)
    db.add_semestre("2025-S2", "2025-2026", "Semestre 2", 2)
    db.add_filiere("GINFO", "Génie Informatique",
                   "Filière informatique 3ème année")
    db.add_module("ACG", "Achat et contrôle de gestion", total_seances=14)
    db.update_module("ACG", semestre_id="2025-S1",
                       description="Module ACG — semestre 1")
    db.add_sous_module("CG-2026",     "ACG", "Contrôle de gestion 2026", 7)
    db.add_sous_module("ACHAT-2026",  "ACG", "Achat 2026", 7)
    db.link_filiere_module("GINFO", "ACG")
    for s in students:
        db.set_student_filiere(s, "GINFO")

    # ── Enseignants ──
    db.add_enseignant("M.Chater", "M. Chater", "chater@univ.example",
                       hash_password("pw1234"), "prof")
    db.add_enseignant("Mme.Diop", "Mme. Diop", "diop@univ.example",
                       hash_password("pw2026"), "prof")
    db.assign_enseignement("M.Chater", "GINFO", "CG-2026")
    db.assign_enseignement("Mme.Diop", "GINFO", "ACHAT-2026")
    db.assign_responsable_module("M.Chater", "ACG")
    db.set_sous_module_instructeur("CG-2026",    "M.Chater")
    db.set_sous_module_instructeur("ACHAT-2026", "Mme.Diop")

    print("✅ Hiérarchie créée (Année, Semestres, Filière, Module, Sous-modules, Enseignants)")

    # ── 9 sessions historiques avec anomalies ──
    base_date = datetime.now() - timedelta(days=20)

    def _new_session(idx: int, sous_module_id: str, seance: int,
                      kind: str = "Cours") -> str:
        sid = f"{kind}_{sous_module_id}_S{seance}_{(base_date + timedelta(days=idx)).strftime('%Y%m%d')}"
        start = base_date + timedelta(days=idx, hours=9)
        end = start + timedelta(hours=2)
        db.save_session(
            session_id=sid,
            start_time=start, end_time=end,
            kind=kind, statut="Terminée",
            module_id="ACG", seance_number=seance,
            sous_module_id=sous_module_id, filiere_id="GINFO",
        )
        return sid

    def _attendance(session_id: str, student: str, status: str,
                     entry: str = "09:05:00", exit_: str = "11:00:00",
                     s1: bool = True, s2: bool = True,
                     s1_t: str = "09:05:00", s2_t: str = "10:35:00",
                     left_early: bool = False):
        from data.models import AttendanceRecord, AttendanceStatus
        rec = AttendanceRecord(
            session_id=session_id, student_name=student,
            date=session_id.split("_")[-1],
            first_entry=datetime.strptime(entry, "%H:%M:%S") if entry else None,
            last_exit=datetime.strptime(exit_, "%H:%M:%S") if exit_ else None,
            session_1_present=s1, session_1_time=s1_t,
            session_2_present=s2, session_2_time=s2_t,
            final_status=AttendanceStatus(status),
            left_early=left_early,
        )
        db.save_attendance(rec)

    def _anomaly(session_id: str, student: str, type_a: str,
                  description: str, action: str = "Vérifier"):
        db.save_anomaly(
            session_id=session_id, nom=student,
            type_anomalie=type_a, description=description,
            heure_detection=base_date.strftime("%H:%M:%S"),
            date_detection=session_id.split("_")[-1],
            action_recommandee=action,
        )

    def _unknown_face(session_id: str):
        # Pas de vrai crop — juste une row pour le compte/anomalie
        db.save_unknown_face(
            session_id=session_id,
            detection_time="09:30:00",
            detection_date=session_id.split("_")[-1],
            confidence=0.42, image_path="(demo — pas d'image)",
        )

    # S1 — Tout normal
    sid = _new_session(0, "CG-2026", 1)
    for s in students:
        _attendance(sid, s, "Présent")
    print(f"  S1 {sid} — 3 présents normaux")

    # S2 — Late arrival
    sid = _new_session(1, "CG-2026", 2)
    _attendance(sid, s1_name, "En retard", entry="09:35:00", s1_t="09:35:00")
    for s in students[1:]:
        _attendance(sid, s, "Présent")
    _anomaly(sid, s1_name, "Arrivée tardive",
              f"{s1_name} arrivé à 09:35 (seuil 09:30)")
    print(f"  S2 {sid} — late arrival ({s1_name})")

    # S3 — Exit without entry (Q9-a : Présent + anomaly)
    sid = _new_session(2, "CG-2026", 3)
    _attendance(sid, s1_name, "Présent", entry=None, exit_="10:45:00",
                 s1=False, s1_t=None)
    for s in students[1:]:
        _attendance(sid, s, "Présent")
    _anomaly(sid, s1_name, "Sortie sans entrée",
              f"Sortie détectée à 10:45 sans entrée correspondante",
              "Vérifier présence manuelle — possiblement présent avant début système")
    print(f"  S3 {sid} — exit without entry ({s1_name})")

    # S4 — Entry without exit
    sid = _new_session(3, "ACHAT-2026", 1)
    _attendance(sid, s2_name, "Présent", exit_=None)
    for s in (s1_name, s3_name):
        _attendance(sid, s, "Présent")
    _anomaly(sid, s2_name, "Entrée sans sortie",
              f"Entrée à 09:05, sortie automatique générée",
              "Comportement normal — étudiant resté jusqu'à la fin")
    print(f"  S4 {sid} — entry without exit ({s2_name})")

    # S5 — Left early
    sid = _new_session(4, "ACHAT-2026", 2)
    _attendance(sid, s3_name, "Sorti avant fin",
                 entry="09:05:00", exit_="10:00:00",
                 s2=False, s2_t=None, left_early=True)
    for s in (s1_name, s2_name):
        _attendance(sid, s, "Présent")
    _anomaly(sid, s3_name, "Départ anticipé",
              f"Sorti avant la fin (Sortie: 10:00)",
              "Vérifier si départ autorisé")
    print(f"  S5 {sid} — left early ({s3_name})")

    # S6 — Concentration anomaly (constant)
    sid = _new_session(5, "CG-2026", 4)
    for s in students:
        _attendance(sid, s, "Présent")
    _anomaly(sid, s2_name, "CONCENTRATION_ANOMALY",
              f"Score d'attention quasi-constant à 97% (std<1) — soupçon photo/freeze",
              "Vérifier angle caméra et qualité détection")
    print(f"  S6 {sid} — concentration anomaly ({s2_name})")

    # S7 — Concentration without entry (Phase 2 attentif mais Phase 1 absent)
    sid = _new_session(6, "CG-2026", 5)
    _attendance(sid, s1_name, "Absent",
                 entry=None, exit_=None,
                 s1=False, s1_t=None, s2=False, s2_t=None)
    for s in (s2_name, s3_name):
        _attendance(sid, s, "Présent")
    _anomaly(sid, s1_name, "CONCENTRATION_WITHOUT_ENTRY",
              f"Engagement data détecté pour {s1_name} (avg 78%) mais aucune entrée",
              "Vérifier présence et mettre à jour si confirmé")
    print(f"  S7 {sid} — concentration without entry ({s1_name})")

    # S8 — Present zero concentration (présent mais somnolent)
    sid = _new_session(7, "CG-2026", 6)
    for s in students:
        _attendance(sid, s, "Présent")
    _anomaly(sid, s3_name, "PRESENT_ZERO_CONCENTRATION",
              f"{s3_name} marqué présent mais concentration moyenne très basse (8%)",
              "Vérifier — possible somnolence ou désengagement total")
    print(f"  S8 {sid} — present zero concentration ({s3_name})")

    # S9 — Unknown face detected
    sid = _new_session(8, "ACHAT-2026", 3)
    for s in students:
        _attendance(sid, s, "Présent")
    _unknown_face(sid)
    _unknown_face(sid)        # un 2ème pour montrer le filtre
    _anomaly(sid, "—", "Visage inconnu",
              "Visage non reconnu détecté pendant la session",
              "Voir 'Visages inconnus' pour assigner ou rejeter")
    print(f"  S9 {sid} — unknown face")

    print()
    print("✅ Demo seed COMPLETE.")
    print(f"   DB : {db_path}")
    print()
    print("Comptes créés :")
    print("   admin / admin               (rôle administrateur)")
    print("   M.Chater / pw1234           (responsable ACG + enseignant CG-2026)")
    print("   Mme.Diop / pw2026           (enseignante ACHAT-2026)")
    print()
    print("Pour la démo :")
    print("   python run_system.py    →  option [6]  →  console admin")
    print("   python run_system.py    →  option [4]  →  M.Chater / pw1234")
    print("                                            verra anomalies CG-2026")
    print("   python run_system.py    →  option [4]  →  Mme.Diop / pw2026")
    print("                                            verra anomalies ACHAT-2026")


# ─────────────────────────── CLI ───────────────────────────

def _main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--reset",  action="store_true", default=True,
                   help="(default) wipe the DB before seeding")
    p.add_argument("--append", action="store_false", dest="reset",
                   help="keep existing data and append the demo content")
    args = p.parse_args()
    seed(reset=args.reset)


if __name__ == "__main__":
    _main()
