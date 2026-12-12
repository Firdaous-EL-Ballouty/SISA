# data/export.py
"""
Excel export manager.

Two modes :
  1. Per-session export   : ExportManager.export_to_excel(session_id, path)
  2. Power BI refresh     : ExportManager.export_all_sessions(path) — multi-sheet
                            workbook with every session in the DB.

CLI for cron / Task Scheduler :
  python -m data.export                        # full refresh, default path
  python -m data.export --since-days 30        # only last 30 days
  python -m data.export --output report.xlsx   # custom path
"""

import argparse
import sys
import pandas as pd
from pathlib import Path
from datetime import datetime
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from data.database import Database


class ExportManager:
    """Handle Excel exports using French column headers - OPTIMIZED"""

    def __init__(self, database: 'Database'):
        self.db = database

    def export_to_excel(self, session_id: str, output_file: 'Path'):
        """
        Export session attendance to Excel with French headings and confidence metrics
        ✅ FIXED: Single optimized query instead of N+1 queries
        
        Args:
            session_id: Session identifier to export
            output_file: Path to Excel file (will be created or updated)
        """
        # ✅ FIXED: Single query to get all data with aggregated confidence metrics
        conn = self.db._get_conn()
        cursor = conn.cursor()
        
        cursor.execute('''
            SELECT 
                a.nom as student_name,
                a.date,
                a.heure_entree,
                a.heure_sortie,
                a.session_1,
                a.heure_session_1,
                a.session_2,
                a.heure_session_2,
                a.statut,
                a.sorti_avant_fin,
                -- Aggregate confidence metrics in SQL
                COUNT(e.id) as total_detections,
                AVG(COALESCE(e.confidence, 0)) as avg_confidence,
                SUM(CASE WHEN e.confidence_level = 'HIGH_CONFIDENCE' THEN 1 ELSE 0 END) as high_conf,
                SUM(CASE WHEN e.confidence_level = 'MEDIUM_CONFIDENCE' THEN 1 ELSE 0 END) as med_conf,
                SUM(CASE WHEN e.confidence_level = 'LOW_CONFIDENCE_FLAG' THEN 1 ELSE 0 END) as low_conf,
                SUM(CASE WHEN e.confidence_level = 'UNKNOWN' THEN 1 ELSE 0 END) as unknown_conf
            FROM attendance a
            LEFT JOIN events e ON e.session_id = a.session_id AND e.nom = a.nom
            WHERE a.session_id = ?
            GROUP BY a.nom
            ORDER BY a.nom
        ''', (session_id,))
        
        rows = cursor.fetchall()
        conn.close()

        if not rows:
            print(f"⚠️ No records for session {session_id}")
            return

        data = []
        for row in rows:
            # Calculate confidence metrics
            total = row['total_detections'] if row['total_detections'] > 0 else 1
            
            high_conf = row['high_conf'] or 0
            med_conf = row['med_conf'] or 0
            low_conf = row['low_conf'] or 0
            unknown_conf = row['unknown_conf'] or 0
            
            # Calculate quality score (0-100%)
            quality_score = (
                (high_conf * 100 + med_conf * 70 + low_conf * 40 + unknown_conf * 0) / total
            ) if total > 0 else 0
            
            # Determine dominant confidence level
            if high_conf >= max(med_conf, low_conf, unknown_conf):
                dominant_level = "Haute"
            elif med_conf >= max(low_conf, unknown_conf):
                dominant_level = "Moyenne"
            elif low_conf > 0:
                dominant_level = "Faible"
            else:
                dominant_level = "Inconnue"
            
            # Build row data
            data.append({
                "Nom": row['student_name'],
                "Date": row['date'],
                "Entrée": row['heure_entree'] if row['heure_entree'] else "",
                "Sortie": row['heure_sortie'] if row['heure_sortie'] else "",
                "Session 1": row['session_1'] if row['session_1'] else "Non",
                "Heure Session 1": row['heure_session_1'] if row['heure_session_1'] else "",
                "Session 2": row['session_2'] if row['session_2'] else "Non",
                "Heure Session 2": row['heure_session_2'] if row['heure_session_2'] else "",
                "Statut": row['statut'],
                "Sorti Avant Fin": "Oui" if row['sorti_avant_fin'] else "Non",
                "Confiance Moyenne": f"{row['avg_confidence']:.3f}" if row['avg_confidence'] else "0.000",
                "Score Qualité (%)": f"{quality_score:.1f}",
                "Niveau Confiance": dominant_level,
                "Total Détections": row['total_detections'] or 0,
                "Détections Haute": high_conf,
                "Détections Moyenne": med_conf,
                "Détections Faible": low_conf,
                "Détections Inconnue": unknown_conf,
                "Timestamp Sauvegarde": pd.Timestamp.now().strftime("%Y-%m-%d %H:%M:%S")
            })

        df = pd.DataFrame(data)

        column_order = [
            "Nom", "Date", "Statut",
            "Entrée", "Sortie",
            "Session 1", "Heure Session 1",
            "Session 2", "Heure Session 2",
            "Sorti Avant Fin",
            "Confiance Moyenne", "Score Qualité (%)", "Niveau Confiance",
            "Total Détections", "Détections Haute", "Détections Moyenne",
            "Détections Faible", "Détections Inconnue",
            "Timestamp Sauvegarde"
        ]

        df = df[column_order]

        sheet_name = session_id[:31]
        output_file = Path(output_file)

        if output_file.exists():
            with pd.ExcelWriter(output_file, engine='openpyxl', mode='a', if_sheet_exists='replace') as writer:
                df.to_excel(writer, sheet_name=sheet_name, index=False)
            print(f"📁 Excel mis à jour - Nouvelle feuille: '{sheet_name}'")
        else:
            with pd.ExcelWriter(output_file, engine='openpyxl') as writer:
                df.to_excel(writer, sheet_name=sheet_name, index=False)
            print(f"📁 Nouveau fichier Excel créé avec feuille: '{sheet_name}'")

        # Update combined summary
        self._update_summary(output_file)

        print(f"✅ Exported session {session_id} to {output_file}")

    def _update_summary(self, output_file: 'Path'):
        """Create or update 'Toutes_Sessions' sheet combining all session sheets"""
        if not output_file.exists():
            return

        try:
            excel_file = pd.ExcelFile(output_file)
            all_data = []

            for sheet in excel_file.sheet_names:
                if sheet.startswith("Session_"):
                    df = pd.read_excel(excel_file, sheet_name=sheet)
                    df["Session"] = sheet
                    all_data.append(df)

            if all_data:
                combined = pd.concat(all_data, ignore_index=True)
                cols = combined.columns.tolist()
                cols.remove("Session")
                cols = ["Session"] + cols
                combined = combined[cols]
                combined = combined.sort_values(by=["Session", "Nom"])

                with pd.ExcelWriter(output_file, engine='openpyxl', mode='a', if_sheet_exists='replace') as writer:
                    combined.to_excel(writer, sheet_name="Toutes_Sessions", index=False)

                print(f"📋 Feuille de résumé mise à jour: 'Toutes_Sessions' ({len(combined)} lignes)")

        except Exception as e:
            print(f"⚠️ Erreur création feuille résumé: {e}")

    def export_unknown_faces(self, session_id: str, output_file: 'Path'):
        """Export unknown face detections to Excel for review"""
        unknown_faces = self.db.get_unknown_faces(session_id)

        if not unknown_faces:
            print(f"ℹ️  No unknown faces detected for session {session_id}")
            return

        data = []
        for face in unknown_faces:
            data.append({
                "Session": face['session_id'],
                "Date Détection": face['detection_date'],
                "Heure Détection": face['detection_time'],
                "Confiance": f"{face['confidence']:.3f}",
                "Chemin Image": face['image_path'] if face['image_path'] else "Non sauvegardée",
                "Validé": "Oui" if face['validated'] else "Non",
                "Commentaire": face['validation_comment'] if face['validation_comment'] else "",
                "Validateur": face['validator'] if face['validator'] else "",
                "Date Validation": face['validation_date'] if face['validation_date'] else ""
            })

        df = pd.DataFrame(data)

        sheet_name = f"Unknown_{session_id[:20]}" if session_id else "Unknown_All"
        output_file = Path(output_file)

        if output_file.exists():
            with pd.ExcelWriter(output_file, engine='openpyxl', mode='a', if_sheet_exists='replace') as writer:
                df.to_excel(writer, sheet_name=sheet_name, index=False)
        else:
            with pd.ExcelWriter(output_file, engine='openpyxl') as writer:
                df.to_excel(writer, sheet_name=sheet_name, index=False)

        print(f"✅ Unknown faces exported to {output_file} (sheet: {sheet_name})")
        print(f"   Total unknown faces: {len(data)}")

    # ════════════════════════════════════════════════════════════════════
    # Power BI / weekly auto-export — flat multi-sheet workbook with EVERY
    # session in the DB. One file refreshes the whole dashboard.
    #
    # Sheet layout (all in one .xlsx) :
    #   Sessions          — fact table: 1 row / session
    #   Attendance        — fact table: 1 row / (session, student)
    #   Events            — fact table: 1 row / ENTRY or EXIT event
    #   Anomalies         — Phase 1 + cross-phase anomalies
    #   Unknown_Faces     — all unknown face detections
    #   Modules           — Dim_Module
    #   Phase2_Summaries  — engagement summaries (if Phase 2 tables exist)
    #   Phase2_Anomalies  — concentration anomalies (if Phase 2 tables exist)
    #   Toutes_Sessions   — combined per-session-per-student (compat existant)
    #
    # CLI :  python -m data.export   →   refresh data/attendance_report_full.xlsx
    # ════════════════════════════════════════════════════════════════════
    def export_all_sessions(
        self, output_file: 'Path',
        since_days: int = 0,
        include_phase2: bool = True,
    ):
        """
        Export every session in the DB to one multi-sheet Excel workbook
        suitable for Power BI / Excel pivots.

        Args :
            output_file : path to the output .xlsx (overwritten if exists)
            since_days  : if > 0, only sessions whose date is within the last
                          N days. 0 = no filter.
            include_phase2 : also dump Phase 2 summaries / anomalies if the
                          Phase 2 tables exist.

        Returns dict with row counts per sheet.
        """
        from datetime import datetime, timedelta
        output_file = Path(output_file)
        output_file.parent.mkdir(parents=True, exist_ok=True)

        date_filter = ""
        params: tuple = ()
        if since_days and since_days > 0:
            cutoff = (datetime.now() - timedelta(days=since_days)).strftime("%Y-%m-%d")
            date_filter = "WHERE date >= ?"
            params = (cutoff,)

        conn = self.db._get_conn()
        cur = conn.cursor()

        # ─── Sessions ───
        cur.execute(f'''
            SELECT s.session_id, s.module_id, s.date, s.heure_debut, s.heure_fin,
                   s.type AS session_type, s.statut AS session_status, s.seance_number,
                   m.module_name,
                   (SELECT COUNT(*) FROM attendance WHERE session_id=s.session_id) AS total_students,
                   (SELECT COUNT(*) FROM attendance WHERE session_id=s.session_id AND statut='Présent')      AS n_present,
                   (SELECT COUNT(*) FROM attendance WHERE session_id=s.session_id AND statut='En retard')    AS n_late,
                   (SELECT COUNT(*) FROM attendance WHERE session_id=s.session_id AND statut='Absent')       AS n_absent,
                   (SELECT COUNT(*) FROM anomalies  WHERE session_id=s.session_id)                            AS n_anomalies,
                   (SELECT COUNT(*) FROM unknown_faces WHERE session_id=s.session_id)                         AS n_unknowns
            FROM sessions s
            LEFT JOIN modules m ON m.module_id = s.module_id
            {date_filter}
            ORDER BY s.date DESC, s.heure_debut DESC
        ''', params)
        sessions_rows = [dict(r) for r in cur.fetchall()]

        # ─── Attendance ───
        cur.execute(f'''
            SELECT a.session_id, a.nom AS student_name, a.date,
                   a.heure_entree AS first_entry, a.heure_sortie AS last_exit,
                   a.session_1, a.heure_session_1, a.session_2, a.heure_session_2,
                   a.statut AS final_status, a.sorti_avant_fin AS left_early
            FROM attendance a
            JOIN sessions s ON s.session_id = a.session_id
            {date_filter.replace("date", "s.date") if date_filter else ""}
            ORDER BY a.session_id, a.nom
        ''', params)
        attendance_rows = [dict(r) for r in cur.fetchall()]

        # ─── Events ───
        cur.execute(f'''
            SELECT e.session_id, e.nom AS student_name, e.type_event AS event_type,
                   e.heure AS event_time, e.timestamp AS event_timestamp,
                   e.confidence, e.confidence_level
            FROM events e
            JOIN sessions s ON s.session_id = e.session_id
            {date_filter.replace("date", "s.date") if date_filter else ""}
            ORDER BY e.session_id, e.heure
        ''', params)
        events_rows = [dict(r) for r in cur.fetchall()]

        # ─── Anomalies (Phase 1 + cross-phase) ───
        cur.execute(f'''
            SELECT a.session_id, a.nom AS student_name, a.type_anomalie AS anomaly_type,
                   a.description, a.heure_detection AS detection_time,
                   a.date_detection AS detection_date, a.action_recommandee AS recommended_action,
                   a.statut_validation AS validation_status,
                   a.commentaire_validation AS validation_comment,
                   a.validateur AS validator, a.date_validation AS validation_date
            FROM anomalies a
            JOIN sessions s ON s.session_id = a.session_id
            {date_filter.replace("date", "s.date") if date_filter else ""}
            ORDER BY a.session_id, a.date_detection
        ''', params)
        anomalies_rows = [dict(r) for r in cur.fetchall()]

        # ─── Unknown faces ───
        cur.execute(f'''
            SELECT u.session_id, u.detection_date, u.detection_time, u.confidence,
                   u.image_path, u.validated, u.validation_comment, u.validator,
                   u.validation_date
            FROM unknown_faces u
            JOIN sessions s ON s.session_id = u.session_id
            {date_filter.replace("date", "s.date") if date_filter else ""}
            ORDER BY u.detection_date, u.detection_time
        ''', params)
        unknowns_rows = [dict(r) for r in cur.fetchall()]

        # ─── Modules ───
        cur.execute('''
            SELECT module_id, module_name, instructor, credits, semester,
                   total_seances, description, created_date
            FROM modules
            ORDER BY module_name
        ''')
        modules_rows = [dict(r) for r in cur.fetchall()]

        # ─── Phase 2 (optional, may not exist) ───
        phase2_summaries: list = []
        phase2_anomalies: list = []
        if include_phase2:
            try:
                cur.execute(f'''
                    SELECT eg.* FROM engagement_summary eg
                    JOIN sessions s ON s.session_id = eg.session_id
                    {date_filter.replace("date", "s.date") if date_filter else ""}
                    ORDER BY eg.session_id, eg.average_attention DESC
                ''', params)
                phase2_summaries = [dict(r) for r in cur.fetchall()]
            except Exception:
                pass
            try:
                cur.execute(f'''
                    SELECT ca.* FROM concentration_anomalies ca
                    JOIN sessions s ON s.session_id = ca.session_id
                    {date_filter.replace("date", "s.date") if date_filter else ""}
                    ORDER BY ca.session_id
                ''', params)
                phase2_anomalies = [dict(r) for r in cur.fetchall()]
            except Exception:
                pass

        conn.close()

        # ─── Write workbook ───
        # Use overwrite mode so the file is fresh each refresh — Power BI reloads it.
        sheets = {
            "Sessions":         sessions_rows,
            "Attendance":       attendance_rows,
            "Events":           events_rows,
            "Anomalies":        anomalies_rows,
            "Unknown_Faces":    unknowns_rows,
            "Modules":          modules_rows,
        }
        if include_phase2:
            sheets["Phase2_Summaries"] = phase2_summaries
            sheets["Phase2_Anomalies"] = phase2_anomalies

        with pd.ExcelWriter(output_file, engine="openpyxl", mode="w") as writer:
            for sheet_name, rows in sheets.items():
                # openpyxl needs a sheet even if empty — write a 1-row placeholder
                # so Power BI doesn't choke on the missing sheet.
                if rows:
                    df = pd.DataFrame(rows)
                else:
                    df = pd.DataFrame({"_empty": ["(no data)"]})
                df.to_excel(writer, sheet_name=sheet_name[:31], index=False)

            # Build a tidy "Toutes_Sessions" merge view (compat with the previous
            # workbook layout: per-session-per-student with session_type column).
            if attendance_rows and sessions_rows:
                sess_idx = {s["session_id"]: s for s in sessions_rows}
                merged = []
                for a in attendance_rows:
                    s = sess_idx.get(a["session_id"], {})
                    merged.append({
                        **a,
                        "session_type": s.get("session_type", ""),
                        "module_id":    s.get("module_id", ""),
                        "module_name":  s.get("module_name", ""),
                        "session_date": s.get("date", ""),
                    })
                pd.DataFrame(merged).to_excel(
                    writer, sheet_name="Toutes_Sessions", index=False)

        counts = {k: len(v) for k, v in sheets.items()}
        print(f"✅ Exported {sum(counts.values())} rows across "
              f"{len(sheets)} sheets → {output_file}")
        for k, v in counts.items():
            print(f"   {k:<18} {v} rows")
        return counts


    def export_anomalies_report(self, session_id: str, output_file: 'Path'):
        """Export anomalies report for a specific session"""
        conn = self.db._get_conn()
        cursor = conn.cursor()

        cursor.execute('''
            SELECT 
                session_id,
                nom,
                type_anomalie,
                description,
                heure_detection,
                date_detection,
                action_recommandee,
                statut_validation,
                commentaire_validation,
                validateur,
                date_validation
            FROM anomalies
            WHERE session_id = ?
            ORDER BY date_detection DESC, heure_detection DESC
        ''', (session_id,))

        rows = cursor.fetchall()
        conn.close()

        if not rows:
            print(f"ℹ️  No anomalies found for session {session_id}")
            return

        data = []
        for row in rows:
            data.append({
                "Session": row['session_id'],
                "Étudiant": row['nom'],
                "Type Anomalie": row['type_anomalie'],
                "Description": row['description'],
                "Heure Détection": row['heure_detection'],
                "Date Détection": row['date_detection'],
                "Action Recommandée": row['action_recommandee'],
                "Statut Validation": row['statut_validation'],
                "Commentaire": row['commentaire_validation'] if row['commentaire_validation'] else "",
                "Validateur": row['validateur'] if row['validateur'] else "",
                "Date Validation": row['date_validation'] if row['date_validation'] else ""
            })

        df = pd.DataFrame(data)

        with pd.ExcelWriter(output_file, engine='openpyxl') as writer:
            df.to_excel(writer, sheet_name=f"Anomalies_{session_id[:20]}", index=False)

        print(f"✅ Anomalies report exported to {output_file}")


# ════════════════════════════════════════════════════════════════════════
# CLI — run with `python -m data.export`
# ════════════════════════════════════════════════════════════════════════

def _main_cli():
    """Command-line refresh of the Power BI workbook (cron-friendly)."""
    # Defer config import so this still works if .env isn't loaded.
    project_root = Path(__file__).resolve().parent.parent
    if str(project_root) not in sys.path:
        sys.path.insert(0, str(project_root))

    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, Exception):
        pass

    from config.settings import DATABASE_FILE, DATA_DIR
    from data.database import Database

    parser = argparse.ArgumentParser(
        description="Refresh the Power BI multi-sheet workbook from attendance.db."
    )
    parser.add_argument(
        "--output", "-o",
        default=str(DATA_DIR / "attendance_report_full.xlsx"),
        help="Output .xlsx path (default: data/attendance_report_full.xlsx)",
    )
    parser.add_argument(
        "--since-days", type=int, default=0,
        help="Only sessions whose date is within the last N days (0 = all).",
    )
    parser.add_argument(
        "--no-phase2", action="store_true",
        help="Skip Phase 2 sheets (engagement summaries, concentration anomalies).",
    )
    args = parser.parse_args()

    print(f"📂 DB:     {DATABASE_FILE}")
    print(f"📂 Output: {args.output}")
    if args.since_days:
        print(f"🕒 Filter: last {args.since_days} days")

    db = Database(DATABASE_FILE)
    em = ExportManager(db)
    em.export_all_sessions(
        Path(args.output),
        since_days=args.since_days,
        include_phase2=not args.no_phase2,
    )
    print(f"\n✅ Refresh done — open the .xlsx in Power BI Desktop and click 'Refresh'.")
    return 0


if __name__ == "__main__":
    sys.exit(_main_cli())
