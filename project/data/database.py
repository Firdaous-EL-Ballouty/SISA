# data/database.py
"""
Database operations - WITH MODULES TABLE - POWERBI COMPATIBLE
✅ Added modules table for PowerBI Dim_Module support
✅ All previous fixes maintained (indexes, locking, null safety, backups)
✅ Minimal changes - only modules table added
"""
import sqlite3
from pathlib import Path
from typing import List, Optional
from datetime import datetime, timedelta
import shutil

from data.models import Student, AttendanceEvent, AttendanceRecord, EventType, AttendanceStatus


class Database:
    """SQLite database manager with performance metrics and modules - POWERBI READY"""

    def __init__(self, db_path: Path):
        self.db_path = Path(db_path)
        self.backup_dir = self.db_path.parent / "backups"
        self.backup_dir.mkdir(exist_ok=True)
        self._init_db()
        # Auto-apply the academic-hierarchy migration if not yet applied.
        # Idempotent — safe to call on every startup.
        try:
            from data.migrate_academic_hierarchy import migrate as _mig_hier
            _mig_hier(self.db_path)
        except Exception:
            pass

    def _get_conn(self):
        conn = sqlite3.connect(str(self.db_path), timeout=10)      # NC1: wait up to 10s on lock
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA journal_mode = WAL")                   # NC1: concurrent multi-writer
        conn.execute("PRAGMA busy_timeout = 5000")                  # NC1: 5s retry on busy
        return conn

    def table_count(self) -> int:
        """Return number of user tables in the database."""
        conn = self._get_conn()
        try:
            row = conn.execute(
                "SELECT COUNT(*) FROM sqlite_master WHERE type='table' "
                "AND name NOT LIKE 'sqlite_%'"
            ).fetchone()
            return row[0] if row else 0
        finally:
            conn.close()

    def _init_db(self):
        """Create tables including modules table for PowerBI compatibility"""
        conn = self._get_conn()
        cursor = conn.cursor()

        # Students table
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS students (
                nom TEXT PRIMARY KEY,
                date_enregistrement TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')

        # ✅ NEW: Modules table for PowerBI Dim_Module
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS modules (
                module_id TEXT PRIMARY KEY,
                module_name TEXT NOT NULL,
                instructor TEXT,
                credits INTEGER,
                semester TEXT,
                total_seances INTEGER DEFAULT 7,
                description TEXT,
                created_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')

        # Sessions table (with module_id foreign key)
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS sessions (
                session_id TEXT PRIMARY KEY,
                module_id TEXT,
                date TEXT NOT NULL,
                heure_debut TEXT NOT NULL,
                heure_fin TEXT NOT NULL,
                type TEXT DEFAULT 'Cours',
                statut TEXT DEFAULT 'Terminée',
                seance_number INTEGER,
                FOREIGN KEY (module_id) REFERENCES modules(module_id) ON DELETE SET NULL
            )
        ''')

        # Events table
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL,
                nom TEXT NOT NULL,
                type_event TEXT NOT NULL,
                heure TEXT NOT NULL,
                timestamp TEXT DEFAULT CURRENT_TIMESTAMP,
                confidence REAL,
                confidence_level TEXT,
                FOREIGN KEY (session_id) REFERENCES sessions(session_id) ON DELETE CASCADE,
                FOREIGN KEY (nom) REFERENCES students(nom) ON DELETE CASCADE
            )
        ''')

        # Attendance table
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS attendance (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL,
                nom TEXT NOT NULL,
                date TEXT NOT NULL,
                heure_entree TEXT,
                heure_sortie TEXT,
                session_1 TEXT,
                heure_session_1 TEXT,
                session_2 TEXT,
                heure_session_2 TEXT,
                statut TEXT NOT NULL,
                sorti_avant_fin INTEGER DEFAULT 0,
                timestamp_sauvegarde TEXT DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (session_id) REFERENCES sessions(session_id) ON DELETE CASCADE,
                FOREIGN KEY (nom) REFERENCES students(nom) ON DELETE CASCADE
            )
        ''')

        # Anomalies table
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS anomalies (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL,
                nom TEXT NOT NULL,
                type_anomalie TEXT NOT NULL,
                description TEXT,
                heure_detection TEXT,
                date_detection TEXT,
                action_recommandee TEXT,
                statut_validation TEXT DEFAULT 'En attente',
                commentaire_validation TEXT,
                validateur TEXT,
                date_validation TEXT,
                FOREIGN KEY (session_id) REFERENCES sessions(session_id) ON DELETE CASCADE,
                FOREIGN KEY (nom) REFERENCES students(nom) ON DELETE CASCADE
            )
        ''')

        # Unknown faces table
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS unknown_faces (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL,
                detection_time TEXT NOT NULL,
                detection_date TEXT NOT NULL,
                confidence REAL,
                image_path TEXT,
                validated INTEGER DEFAULT 0,
                validation_action TEXT,
                validation_comment TEXT,
                validator TEXT,
                validation_date TEXT,
                FOREIGN KEY (session_id) REFERENCES sessions(session_id) ON DELETE CASCADE
            )
        ''')

        # Performance metrics table
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS performance_metrics (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL,
                date TEXT NOT NULL,
                precision REAL NOT NULL,
                recall REAL NOT NULL,
                f1_score REAL NOT NULL,
                accuracy REAL NOT NULL,
                true_positives INTEGER NOT NULL,
                false_positives INTEGER NOT NULL,
                false_negatives INTEGER NOT NULL,
                true_negatives INTEGER NOT NULL,
                total_detections INTEGER NOT NULL,
                high_confidence_pct REAL NOT NULL,
                medium_confidence_pct REAL NOT NULL,
                low_confidence_pct REAL NOT NULL,
                unknown_pct REAL NOT NULL,
                timestamp_saved TEXT DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (session_id) REFERENCES sessions(session_id) ON DELETE CASCADE
            )
        ''')

        # Create indexes for performance
        cursor.execute('CREATE INDEX IF NOT EXISTS idx_events_session_id ON events(session_id)')
        cursor.execute('CREATE INDEX IF NOT EXISTS idx_events_student ON events(nom, session_id)')
        cursor.execute('CREATE INDEX IF NOT EXISTS idx_events_timestamp ON events(timestamp DESC)')
        cursor.execute('CREATE INDEX IF NOT EXISTS idx_attendance_session ON attendance(session_id, nom)')
        cursor.execute('CREATE INDEX IF NOT EXISTS idx_anomalies_pending ON anomalies(statut_validation, session_id)')
        cursor.execute('CREATE INDEX IF NOT EXISTS idx_unknown_faces_pending ON unknown_faces(validated, session_id)')
        
        # ✅ NEW: Index for module queries
        cursor.execute('CREATE INDEX IF NOT EXISTS idx_sessions_module ON sessions(module_id)')

        conn.commit()
        conn.close()

    # ✅ NEW: Module management methods
    def add_module(self, module_id: str, module_name: str, instructor: str = None,
                   credits: int = None, semester: str = None, total_seances: int = 7,
                   description: str = None):
        """Add a new module to the database"""
        conn = self._get_conn()
        cursor = conn.cursor()
        try:
            cursor.execute('''
                INSERT INTO modules (module_id, module_name, instructor, credits, semester, total_seances, description)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            ''', (module_id, module_name, instructor, credits, semester, total_seances, description))
            conn.commit()
            print(f"✅ Module added: {module_name} ({module_id})")
        except sqlite3.IntegrityError:
            print(f"⚠️  Module {module_id} already exists")
        finally:
            conn.close()

    def get_all_modules(self) -> List[dict]:
        """Get all modules from database"""
        conn = self._get_conn()
        cursor = conn.cursor()
        cursor.execute('SELECT * FROM modules ORDER BY module_name')
        
        modules = []
        for row in cursor.fetchall():
            modules.append({
                'module_id': row['module_id'],
                'module_name': row['module_name'],
                'instructor': row['instructor'],
                'credits': row['credits'],
                'semester': row['semester'],
                'total_seances': row['total_seances'],
                'description': row['description']
            })
        
        conn.close()
        return modules

    def session_exists(self, session_id: str) -> bool:
        """True if a session row with this ID is present."""
        conn = self._get_conn()
        try:
            row = conn.execute(
                "SELECT 1 FROM sessions WHERE session_id=? LIMIT 1",
                (session_id,),
            ).fetchone()
            return row is not None
        finally:
            conn.close()

    def delete_session_cascade(self, session_id: str) -> dict:
        """
        Delete a session and ALL associated data : events, attendance, anomalies,
        unknown_faces, performance_metrics, plus Phase 2 tables when present
        (attention_metrics, engagement_summary, attention_events,
        concentration_anomalies). Returns row counts that were deleted.
        """
        counts: dict = {}
        conn = self._get_conn()
        try:
            cur = conn.cursor()
            tables = [
                "events", "attendance", "anomalies", "unknown_faces",
                "performance_metrics", "ground_truth_validations",
                "attention_metrics", "engagement_summary",
                "attention_events", "concentration_anomalies",
            ]
            for tbl in tables:
                try:
                    cur.execute(f"DELETE FROM {tbl} WHERE session_id=?", (session_id,))
                    counts[tbl] = cur.rowcount
                except sqlite3.OperationalError:
                    # table might not exist (Phase 2 tables before migration)
                    counts[tbl] = 0
            cur.execute("DELETE FROM sessions WHERE session_id=?", (session_id,))
            counts["sessions"] = cur.rowcount
            conn.commit()
            return counts
        finally:
            conn.close()

    def get_module(self, module_id: str) -> Optional[dict]:
        """Get a specific module by ID"""
        conn = self._get_conn()
        cursor = conn.cursor()
        cursor.execute('SELECT * FROM modules WHERE module_id = ?', (module_id,))
        row = cursor.fetchone()
        conn.close()

        if row:
            return {
                'module_id': row['module_id'],
                'module_name': row['module_name'],
                'instructor': row['instructor'],
                'credits': row['credits'],
                'semester': row['semester'],
                'total_seances': row['total_seances'],
                'description': row['description']
            }
        return None

    # ════════════════════════════════════════════════════════════════
    # Academic hierarchy CRUD
    #     ANNEE → SEMESTRE → MODULE → SOUS_MODULE
    #     FILIERE  ↔  MODULE  via FILIERE_MODULE
    #     ENSEIGNEMENT (enseignant_id, filiere_id, sous_module_id)
    # All these tables are created by data/migrate_academic_hierarchy.py.
    # The helpers below tolerate the tables being absent (return [] / None).
    # ════════════════════════════════════════════════════════════════

    def _safe_query(self, sql: str, params=()) -> List[dict]:
        try:
            conn = self._get_conn()
            try:
                rows = conn.execute(sql, params).fetchall()
                return [dict(r) for r in rows]
            finally:
                conn.close()
        except sqlite3.OperationalError:
            return []

    def _safe_exec(self, sql: str, params=()) -> bool:
        try:
            conn = self._get_conn()
            try:
                conn.execute(sql, params)
                conn.commit()
                return True
            finally:
                conn.close()
        except sqlite3.OperationalError:
            return False

    # Années
    def list_annees(self) -> List[dict]:
        return self._safe_query(
            "SELECT * FROM annees ORDER BY label DESC"
        )

    def add_annee(self, annee_id: str, label: str,
                   start_date=None, end_date=None) -> bool:
        return self._safe_exec(
            "INSERT OR REPLACE INTO annees (annee_id, label, start_date, end_date) "
            "VALUES (?, ?, ?, ?)",
            (annee_id, label, start_date, end_date),
        )

    # Semestres
    def list_semestres(self, annee_id: Optional[str] = None) -> List[dict]:
        if annee_id:
            return self._safe_query(
                "SELECT * FROM semestres WHERE annee_id=? "
                "ORDER BY semestre_num", (annee_id,))
        return self._safe_query(
            "SELECT * FROM semestres ORDER BY annee_id DESC, semestre_num"
        )

    def add_semestre(self, semestre_id: str, annee_id: str,
                      label: str, semestre_num: int,
                      start_date=None, end_date=None) -> bool:
        if semestre_num not in (1, 2):
            raise ValueError("semestre_num must be 1 or 2")
        return self._safe_exec(
            "INSERT OR REPLACE INTO semestres "
            "(semestre_id, annee_id, label, semestre_num, start_date, end_date) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (semestre_id, annee_id, label, semestre_num, start_date, end_date),
        )

    # Filières
    def list_filieres(self) -> List[dict]:
        return self._safe_query("SELECT * FROM filieres ORDER BY name")

    def add_filiere(self, filiere_id: str, name: str,
                    description: Optional[str] = None) -> bool:
        return self._safe_exec(
            "INSERT OR REPLACE INTO filieres (filiere_id, name, description) "
            "VALUES (?, ?, ?)",
            (filiere_id, name, description),
        )

    # Sous-modules
    def list_sous_modules(self, module_id: Optional[str] = None) -> List[dict]:
        if module_id:
            return self._safe_query(
                "SELECT * FROM sous_modules WHERE module_id=? ORDER BY name",
                (module_id,))
        return self._safe_query("SELECT * FROM sous_modules ORDER BY module_id, name")

    def add_sous_module(self, sous_module_id: str, module_id: str,
                         name: str, seances_count: int = 1,
                         instructeur_id: Optional[str] = None) -> bool:
        """
        Constraint : seances_count must be ≤ the parent module's total_seances.
        Raises ValueError if violated, returns the result of the SQL otherwise.
        """
        parent = self.get_module(module_id)
        if parent is not None:
            parent_total = int(parent.get("total_seances") or 0)
            if parent_total > 0 and int(seances_count) > parent_total:
                raise ValueError(
                    f"Le nombre de séances du sous-module ({seances_count}) "
                    f"ne peut pas dépasser celui du module parent ({parent_total})."
                )
        return self._safe_exec(
            "INSERT OR REPLACE INTO sous_modules "
            "(sous_module_id, module_id, name, seances_count, instructeur_id) "
            "VALUES (?, ?, ?, ?, ?)",
            (sous_module_id, module_id, name, seances_count, instructeur_id),
        )

    def set_sous_module_instructeur(self, sous_module_id: str,
                                       instructeur_id: Optional[str]) -> bool:
        return self._safe_exec(
            "UPDATE sous_modules SET instructeur_id=? WHERE sous_module_id=?",
            (instructeur_id, sous_module_id),
        )

    # ── Responsable de module ──
    def list_responsable_module(self, module_id: Optional[str] = None,
                                  enseignant_id: Optional[str] = None) -> List[dict]:
        if module_id:
            return self._safe_query(
                "SELECT r.enseignant_id, r.module_id, e.name AS enseignant_name "
                "FROM responsable_module r "
                "INNER JOIN enseignants e ON e.enseignant_id = r.enseignant_id "
                "WHERE r.module_id=? ORDER BY e.name",
                (module_id,),
            )
        if enseignant_id:
            return self._safe_query(
                "SELECT r.enseignant_id, r.module_id, m.module_name "
                "FROM responsable_module r "
                "INNER JOIN modules m ON m.module_id = r.module_id "
                "WHERE r.enseignant_id=? ORDER BY m.module_name",
                (enseignant_id,),
            )
        return self._safe_query(
            "SELECT r.enseignant_id, r.module_id, e.name AS enseignant_name, "
            "       m.module_name FROM responsable_module r "
            "INNER JOIN enseignants e ON e.enseignant_id = r.enseignant_id "
            "INNER JOIN modules m     ON m.module_id     = r.module_id "
            "ORDER BY m.module_name, e.name"
        )

    def assign_responsable_module(self, enseignant_id: str, module_id: str) -> bool:
        return self._safe_exec(
            "INSERT OR IGNORE INTO responsable_module "
            "(enseignant_id, module_id) VALUES (?, ?)",
            (enseignant_id, module_id),
        )

    def unassign_responsable_module(self, enseignant_id: str, module_id: str) -> bool:
        return self._safe_exec(
            "DELETE FROM responsable_module WHERE enseignant_id=? AND module_id=?",
            (enseignant_id, module_id),
        )

    def get_sous_modules_taught_by(self, enseignant_id: str) -> List[str]:
        """List of sous_module_ids the prof teaches via ENSEIGNEMENT."""
        rows = self._safe_query(
            "SELECT DISTINCT sous_module_id FROM enseignement "
            "WHERE enseignant_id=?",
            (enseignant_id,),
        )
        return [r["sous_module_id"] for r in rows]

    def get_sous_module(self, sous_module_id: str) -> Optional[dict]:
        rows = self._safe_query(
            "SELECT sm.*, m.module_name "
            "FROM sous_modules sm "
            "LEFT JOIN modules m ON m.module_id = sm.module_id "
            "WHERE sm.sous_module_id=? LIMIT 1",
            (sous_module_id,),
        )
        return rows[0] if rows else None

    def list_sous_modules_with_module(self) -> List[dict]:
        """
        List sous-modules joined with parent module name + instructeur name.
        Used by the session dialog combo and by the admin tab.
        """
        return self._safe_query(
            "SELECT sm.*, m.module_name, e.name AS instructeur_name "
            "FROM sous_modules sm "
            "LEFT JOIN modules     m ON m.module_id     = sm.module_id "
            "LEFT JOIN enseignants e ON e.enseignant_id = sm.instructeur_id "
            "ORDER BY m.module_name, sm.name"
        )

    def delete_sous_module(self, sous_module_id: str) -> bool:
        """
        Delete a sous-module. DETACH (Q3-c) :
          * sessions.sous_module_id  → set NULL  (sessions are kept)
          * enseignement rows for this sous_module → deleted
          * sous_modules row → deleted
        """
        try:
            conn = self._get_conn()
            try:
                conn.execute(
                    "UPDATE sessions SET sous_module_id=NULL WHERE sous_module_id=?",
                    (sous_module_id,),
                )
                conn.execute(
                    "DELETE FROM enseignement WHERE sous_module_id=?",
                    (sous_module_id,),
                )
                conn.execute(
                    "DELETE FROM sous_modules WHERE sous_module_id=?",
                    (sous_module_id,),
                )
                conn.commit()
                return True
            finally:
                conn.close()
        except sqlite3.OperationalError:
            return False

    # ── Modules CRUD (admin) ──
    def update_module(self, module_id: str, **fields) -> bool:
        """
        Partial update : only the keys present in `fields` get written.
        Allowed keys : module_name, instructor, credits, semester, total_seances,
                       description, semestre_id.
        """
        allowed = {
            "module_name", "instructor", "credits", "semester",
            "total_seances", "description", "semestre_id",
        }
        keys = [k for k in fields.keys() if k in allowed]
        if not keys:
            return False
        sets = ", ".join(f"{k}=?" for k in keys)
        params = tuple(fields[k] for k in keys) + (module_id,)
        return self._safe_exec(
            f"UPDATE modules SET {sets} WHERE module_id=?", params
        )

    def delete_module(self, module_id: str) -> bool:
        """
        Detach (Q3-c style) :
          * sessions referencing this module → set module_id NULL
          * sous_modules attached → also detach via delete_sous_module()
          * filiere_module rows → cleanly deleted
          * modules row → deleted
        """
        try:
            for sm in self.list_sous_modules(module_id):
                self.delete_sous_module(sm["sous_module_id"])
            conn = self._get_conn()
            try:
                conn.execute(
                    "UPDATE sessions SET module_id=NULL WHERE module_id=?",
                    (module_id,),
                )
                conn.execute(
                    "DELETE FROM filiere_module WHERE module_id=?",
                    (module_id,),
                )
                conn.execute(
                    "DELETE FROM modules WHERE module_id=?",
                    (module_id,),
                )
                conn.commit()
                return True
            finally:
                conn.close()
        except sqlite3.OperationalError:
            return False

    # Filière ↔ Module
    def get_filiere_modules(self, filiere_id: str) -> List[dict]:
        return self._safe_query(
            "SELECT m.* FROM modules m "
            "INNER JOIN filiere_module fm ON fm.module_id = m.module_id "
            "WHERE fm.filiere_id = ? ORDER BY m.module_name",
            (filiere_id,),
        )

    def link_filiere_module(self, filiere_id: str, module_id: str) -> bool:
        return self._safe_exec(
            "INSERT OR IGNORE INTO filiere_module (filiere_id, module_id) "
            "VALUES (?, ?)", (filiere_id, module_id))

    def unlink_filiere_module(self, filiere_id: str, module_id: str) -> bool:
        return self._safe_exec(
            "DELETE FROM filiere_module WHERE filiere_id=? AND module_id=?",
            (filiere_id, module_id))

    # Enseignants
    def list_enseignants(self) -> List[dict]:
        return self._safe_query(
            "SELECT enseignant_id, name, email, role FROM enseignants ORDER BY name"
        )

    def add_enseignant(self, enseignant_id: str, name: str,
                        email: Optional[str] = None,
                        password_hash: Optional[str] = None,
                        role: Optional[str] = "prof") -> bool:
        """
        Insert / update an enseignant row. password_hash should already be
        hashed by security.passwords.hash_password() — never store plain text.
        """
        return self._safe_exec(
            "INSERT OR REPLACE INTO enseignants "
            "(enseignant_id, name, email, password_hash, role) "
            "VALUES (?, ?, ?, COALESCE(?, "
            "  (SELECT password_hash FROM enseignants WHERE enseignant_id=?)), "
            "COALESCE(?, "
            "  (SELECT role FROM enseignants WHERE enseignant_id=?), 'prof'))",
            (enseignant_id, name, email,
             password_hash, enseignant_id,
             role, enseignant_id),
        )

    def find_enseignant(self, name_or_id: str) -> Optional[dict]:
        """
        Look up by enseignant_id or name. Both matches are case-insensitive
        AND space-insensitive — so 'M.Chater', 'm.chater' and 'M. Chater'
        all find the same row.
        """
        if not name_or_id:
            return None
        norm = "".join(name_or_id.lower().split())
        rows = self._safe_query(
            "SELECT enseignant_id, name, email, password_hash, role "
            "FROM enseignants WHERE "
            "  REPLACE(LOWER(enseignant_id), ' ', '') = ? "
            "  OR REPLACE(LOWER(name), ' ', '') = ? "
            "LIMIT 1",
            (norm, norm),
        )
        return rows[0] if rows else None

    def verify_enseignant_password(self, name_or_id: str, password: str) -> Optional[dict]:
        """
        Returns the enseignant row dict if (name+password) matches an existing
        record, else None. Lookup is by id OR name (the user can type either).
        """
        from security.passwords import verify_password
        row = self.find_enseignant(name_or_id)
        if row is None:
            return None
        if not verify_password(password, row.get("password_hash") or ""):
            return None
        return row

    def set_enseignant_password(self, enseignant_id: str, plain_password: str) -> bool:
        from security.passwords import hash_password
        return self._safe_exec(
            "UPDATE enseignants SET password_hash=? WHERE enseignant_id=?",
            (hash_password(plain_password), enseignant_id),
        )

    def delete_enseignant(self, enseignant_id: str) -> bool:
        """
        Delete a professor account.

        REFUSES to delete any account with role='admin' (returns False).
        Cleans up `enseignement` rows referencing this prof first to avoid
        FK violations.
        """
        row = self.find_enseignant(enseignant_id)
        if row is None:
            return False
        if (row.get("role") or "prof") == "admin":
            return False
        try:
            conn = self._get_conn()
            try:
                conn.execute(
                    "DELETE FROM enseignement WHERE enseignant_id=?",
                    (row["enseignant_id"],),
                )
                conn.execute(
                    "DELETE FROM enseignants WHERE enseignant_id=?",
                    (row["enseignant_id"],),
                )
                conn.commit()
                return True
            finally:
                conn.close()
        except sqlite3.OperationalError:
            return False

    # Enseignement
    def list_enseignement(self, filiere_id: Optional[str] = None) -> List[dict]:
        if filiere_id:
            return self._safe_query(
                "SELECT e.id, e.enseignant_id, e.filiere_id, e.sous_module_id, "
                "ens.name AS enseignant_name, sm.name AS sous_module_name, "
                "sm.module_id "
                "FROM enseignement e "
                "INNER JOIN enseignants  ens ON ens.enseignant_id  = e.enseignant_id "
                "INNER JOIN sous_modules sm  ON sm.sous_module_id  = e.sous_module_id "
                "WHERE e.filiere_id = ? "
                "ORDER BY sm.module_id, sm.name",
                (filiere_id,),
            )
        return self._safe_query(
            "SELECT e.id, e.enseignant_id, e.filiere_id, e.sous_module_id, "
            "ens.name AS enseignant_name, sm.name AS sous_module_name, "
            "sm.module_id "
            "FROM enseignement e "
            "INNER JOIN enseignants  ens ON ens.enseignant_id  = e.enseignant_id "
            "INNER JOIN sous_modules sm  ON sm.sous_module_id  = e.sous_module_id "
            "ORDER BY e.filiere_id, sm.module_id, sm.name"
        )

    def assign_enseignement(self, enseignant_id: str, filiere_id: str,
                              sous_module_id: str) -> bool:
        """
        Insert an enseignement row. UNIQUE(filiere_id, sous_module_id) means an
        update needs DELETE+INSERT. We use INSERT OR REPLACE on the enseignant
        link by deleting the existing row first.
        """
        try:
            conn = self._get_conn()
            try:
                conn.execute(
                    "DELETE FROM enseignement WHERE filiere_id=? AND sous_module_id=?",
                    (filiere_id, sous_module_id),
                )
                conn.execute(
                    "INSERT INTO enseignement "
                    "(enseignant_id, filiere_id, sous_module_id) VALUES (?, ?, ?)",
                    (enseignant_id, filiere_id, sous_module_id),
                )
                conn.commit()
                return True
            finally:
                conn.close()
        except sqlite3.OperationalError:
            return False

    def unassign_enseignement(self, filiere_id: str, sous_module_id: str) -> bool:
        return self._safe_exec(
            "DELETE FROM enseignement WHERE filiere_id=? AND sous_module_id=?",
            (filiere_id, sous_module_id))

    # Students filière link
    def set_student_filiere(self, student_name: str, filiere_id: Optional[str]) -> bool:
        return self._safe_exec(
            "UPDATE students SET filiere_id=? WHERE nom=?",
            (filiere_id, student_name))

    def get_students_by_filiere(self, filiere_id: str) -> List[str]:
        rows = self._safe_query(
            "SELECT nom FROM students WHERE filiere_id=? ORDER BY nom",
            (filiere_id,),
        )
        return [r["nom"] for r in rows]

    # Database backup functionality
    def create_backup(self, backup_name: Optional[str] = None) -> Path:
        """Create database backup"""
        if not backup_name:
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            backup_name = f"attendance_backup_{timestamp}.db"
        
        backup_path = self.backup_dir / backup_name
        
        conn_source = sqlite3.connect(str(self.db_path))
        conn_backup = sqlite3.connect(str(backup_path))
        
        with conn_backup:
            conn_source.backup(conn_backup)
        
        conn_source.close()
        conn_backup.close()
        
        return backup_path
    
    def cleanup_old_backups(self, keep_days: int = 7):
        """Delete backups older than keep_days"""
        cutoff = datetime.now() - timedelta(days=keep_days)
        
        deleted_count = 0
        for backup_file in self.backup_dir.glob("attendance_backup_*.db"):
            try:
                file_time = datetime.fromtimestamp(backup_file.stat().st_mtime)
                if file_time < cutoff:
                    backup_file.unlink()
                    deleted_count += 1
            except Exception:
                pass
        
        return deleted_count

    # Student helpers
    def add_student(self, nom: str):
        """Add student to students table"""
        conn = self._get_conn()
        cursor = conn.cursor()
        try:
            cursor.execute('INSERT OR IGNORE INTO students (nom) VALUES (?)', (nom,))
            conn.commit()
        except Exception as e:
            print(f"⚠️ Error adding student {nom}: {e}")
        finally:
            conn.close()

    def get_all_students(self) -> List[str]:
        conn = self._get_conn()
        cursor = conn.cursor()
        cursor.execute('SELECT nom FROM students ORDER BY nom')
        names = [row['nom'] for row in cursor.fetchall()]
        conn.close()
        return names

    # Sessions & Events (UPDATED to include module_id)
    def save_session(self, session_id: str, start_time: datetime, end_time: datetime,
                     kind: str = "Cours", statut: str = "Terminée",
                     module_id: str = None, seance_number: int = None,
                     sous_module_id: str = None, filiere_id: str = None):
        """Save session with optional module_id / sous_module_id / filiere_id."""
        conn = self._get_conn()
        cursor = conn.cursor()
        cursor.execute('''
            INSERT OR REPLACE INTO sessions
              (session_id, module_id, date, heure_debut, heure_fin, type,
               statut, seance_number, sous_module_id, filiere_id)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', (
            session_id,
            module_id,
            start_time.strftime("%Y-%m-%d"),
            start_time.strftime("%H:%M:%S"),
            end_time.strftime("%H:%M:%S"),
            kind,
            statut,
            seance_number,
            sous_module_id,
            filiere_id,
        ))
        conn.commit()
        conn.close()

    def save_event(self, event: AttendanceEvent):
        conn = self._get_conn()
        cursor = conn.cursor()
        heure = event.timestamp.strftime("%H:%M:%S")
        iso_ts = event.timestamp.isoformat()
        cursor.execute('''
            INSERT INTO events (session_id, nom, type_event, heure, timestamp, confidence, confidence_level)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        ''', (
            event.session_id,
            event.student_name,
            event.event_type.value,
            heure,
            iso_ts,
            event.confidence,
            event.confidence_level.value
        ))
        conn.commit()
        conn.close()

    def save_attendance(self, record: AttendanceRecord):
        """
        UPSERT — coexists with live upserts done by SessionManager during the
        session. Two rows for the same (session_id, nom) are NOT created.
        """
        conn = self._get_conn()
        cursor = conn.cursor()

        def _to_time_str(dt):
            if not dt:
                return None
            if isinstance(dt, datetime):
                return dt.strftime("%H:%M:%S")
            return str(dt)

        heure_entree = _to_time_str(record.first_entry)
        heure_sortie = _to_time_str(record.last_exit)
        s1 = "Oui" if record.session_1_present else "Non"
        s2 = "Oui" if record.session_2_present else "Non"
        statut = record.final_status.value
        left_early = 1 if record.left_early else 0

        existing = cursor.execute(
            "SELECT id FROM attendance WHERE session_id=? AND nom=?",
            (record.session_id, record.student_name),
        ).fetchone()

        if existing is None:
            cursor.execute('''
                INSERT INTO attendance (
                    session_id, nom, date, heure_entree, heure_sortie,
                    session_1, heure_session_1, session_2, heure_session_2,
                    statut, sorti_avant_fin, timestamp_sauvegarde
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
            ''', (
                record.session_id, record.student_name, record.date,
                heure_entree, heure_sortie,
                s1, record.session_1_time, s2, record.session_2_time,
                statut, left_early,
            ))
        else:
            cursor.execute('''
                UPDATE attendance
                SET date=?, heure_entree=?, heure_sortie=?,
                    session_1=?, heure_session_1=?,
                    session_2=?, heure_session_2=?,
                    statut=?, sorti_avant_fin=?,
                    timestamp_sauvegarde=CURRENT_TIMESTAMP
                WHERE session_id=? AND nom=?
            ''', (
                record.date, heure_entree, heure_sortie,
                s1, record.session_1_time, s2, record.session_2_time,
                statut, left_early,
                record.session_id, record.student_name,
            ))

        conn.commit()
        conn.close()

    # Queries
    def get_session_attendance(self, session_id: str) -> List[AttendanceRecord]:
        conn = self._get_conn()
        cursor = conn.cursor()
        cursor.execute('SELECT * FROM attendance WHERE session_id = ?', (session_id,))

        records = []
        for row in cursor.fetchall():
            def _parse_time_field(v):
                if not v:
                    return None
                try:
                    return datetime.fromisoformat(v)
                except Exception:
                    try:
                        t = datetime.strptime(v, "%H:%M:%S")
                        return datetime.combine(datetime.now().date(), t.time())
                    except Exception:
                        return None

            first_entry = _parse_time_field(row['heure_entree'])
            last_exit = _parse_time_field(row['heure_sortie'])

            try:
                final_status = AttendanceStatus(row['statut'])
            except Exception:
                final_status = AttendanceStatus.ABSENT

            records.append(AttendanceRecord(
                id=row['id'],
                session_id=row['session_id'],
                student_name=row['nom'],
                date=row['date'],
                first_entry=first_entry,
                last_exit=last_exit,
                session_1_present=(row['session_1'] == 'Oui'),
                session_1_time=row['heure_session_1'],
                session_2_present=(row['session_2'] == 'Oui'),
                session_2_time=row['heure_session_2'],
                final_status=final_status,
                left_early=bool(row['sorti_avant_fin'])
            ))

        conn.close()
        return records

    def get_student_events(self, session_id: str, student_name: str) -> List['AttendanceEvent']:
        """Get all events for a specific student in a session - FIXED with null safety"""
        from data.models import AttendanceEvent, EventType, ConfidenceLevel

        conn = self._get_conn()
        cursor = conn.cursor()

        cursor.execute('''
            SELECT * FROM events
            WHERE session_id = ? AND nom = ?
            ORDER BY timestamp ASC
        ''', (session_id, student_name))

        events = []
        for row in cursor.fetchall():
            try:
                conf_level_str = row.get('confidence_level')
                if conf_level_str:
                    try:
                        conf_level = ConfidenceLevel(conf_level_str)
                    except ValueError:
                        conf_level = ConfidenceLevel.UNKNOWN
                else:
                    conf_level = ConfidenceLevel.UNKNOWN
                
                confidence = row.get('confidence')
                if confidence is None or not isinstance(confidence, (int, float)):
                    confidence = 0.0
                
                timestamp_str = row.get('timestamp')
                try:
                    timestamp = datetime.fromisoformat(timestamp_str)
                except (ValueError, TypeError, AttributeError):
                    timestamp = datetime.now()

                events.append(AttendanceEvent(
                    id=row.get('id'),
                    session_id=row.get('session_id', ''),
                    student_name=row.get('nom', 'Unknown'),
                    event_type=EventType(row.get('type_event', 'ENTRY')),
                    timestamp=timestamp,
                    confidence=confidence,
                    confidence_level=conf_level
                ))
                
            except Exception:
                continue

        conn.close()
        return events

    # Anomalies
    def save_anomaly(self, session_id: str, nom: str, type_anomalie: str, description: str,
                     heure_detection: str, date_detection: str, action_recommandee: str):
        conn = self._get_conn()
        cursor = conn.cursor()
        cursor.execute('''
            INSERT INTO anomalies (
                session_id, nom, type_anomalie, description, heure_detection, date_detection, action_recommandee
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
        ''', (session_id, nom, type_anomalie, description, heure_detection, date_detection, action_recommandee))
        conn.commit()
        conn.close()

    def get_anomalies(self, session_id: str = None, pending_only: bool = False) -> List[dict]:
        """Get anomalies for a session"""
        conn = self._get_conn()
        cursor = conn.cursor()

        query = 'SELECT * FROM anomalies WHERE 1=1'
        params = []

        if session_id:
            query += ' AND session_id = ?'
            params.append(session_id)

        if pending_only:
            query += ' AND statut_validation = ?'
            params.append('En attente')

        query += ' ORDER BY date_detection DESC, heure_detection DESC'

        cursor.execute(query, params)

        results = []
        for row in cursor.fetchall():
            results.append({
                'id': row['id'],
                'session_id': row['session_id'],
                'nom': row['nom'],
                'type_anomalie': row['type_anomalie'],
                'description': row['description'],
                'heure_detection': row['heure_detection'],
                'date_detection': row['date_detection'],
                'action_recommandee': row['action_recommandee'],
                'statut_validation': row['statut_validation'],
                'commentaire_validation': row['commentaire_validation'],
                'validateur': row['validateur'],
                'date_validation': row['date_validation']
            })

        conn.close()
        return results

    # Unknown Faces
    def save_unknown_face(self, session_id: str, detection_time: str, detection_date: str,
                          confidence: float, image_path: str = None):
        """Save unknown face detection"""
        conn = self._get_conn()
        cursor = conn.cursor()
        cursor.execute('''
            INSERT INTO unknown_faces (
                session_id, detection_time, detection_date, confidence, image_path
            ) VALUES (?, ?, ?, ?, ?)
        ''', (session_id, detection_time, detection_date, confidence, image_path))
        conn.commit()
        conn.close()

    def get_unknown_faces(self, session_id: str = None, pending_only: bool = False) -> List[dict]:
        """Get unknown face detections"""
        conn = self._get_conn()
        cursor = conn.cursor()

        query = 'SELECT * FROM unknown_faces WHERE 1=1'
        params = []

        if session_id:
            query += ' AND session_id = ?'
            params.append(session_id)

        if pending_only:
            query += ' AND validated = 0'

        query += ' ORDER BY detection_date DESC, detection_time DESC'

        cursor.execute(query, params)

        results = []
        for row in cursor.fetchall():
            results.append({
                'id': row['id'],
                'session_id': row['session_id'],
                'detection_time': row['detection_time'],
                'detection_date': row['detection_date'],
                'confidence': row['confidence'],
                'image_path': row['image_path'],
                'validated': bool(row['validated']),
                'validation_action': row['validation_action'],
                'validation_comment': row['validation_comment'],
                'validator': row['validator'],
                'validation_date': row['validation_date']
            })

        conn.close()
        return results

    def validate_unknown_face(self, face_id: int, action: str, comment: str, validator: str):
        """Mark unknown face as validated with action taken"""
        conn = self._get_conn()
        cursor = conn.cursor()

        cursor.execute('''
            UPDATE unknown_faces
            SET validated = 1,
                validation_action = ?,
                validation_comment = ?,
                validator = ?,
                validation_date = ?
            WHERE id = ?
        ''', (action, comment, validator, datetime.now().strftime("%Y-%m-%d %H:%M:%S"), face_id))

        conn.commit()
        conn.close()

    # Performance Metrics
    def save_performance_metrics(self, session_id: str, metrics: dict):
        """Save performance metrics to database"""
        conn = self._get_conn()
        cursor = conn.cursor()

        cursor.execute('''
            INSERT INTO performance_metrics (
                session_id, date, precision, recall, f1_score, accuracy,
                true_positives, false_positives, false_negatives, true_negatives,
                total_detections, high_confidence_pct, medium_confidence_pct,
                low_confidence_pct, unknown_pct
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', (
            session_id,
            datetime.now().strftime("%Y-%m-%d"),
            metrics.get('precision', 0.0),
            metrics.get('recall', 0.0),
            metrics.get('f1_score', 0.0),
            metrics.get('accuracy', 0.0),
            metrics.get('true_positives', 0),
            metrics.get('false_positives', 0),
            metrics.get('false_negatives', 0),
            metrics.get('true_negatives', 0),
            metrics.get('total_detections', 0),
            metrics.get('high_confidence_pct', 0.0),
            metrics.get('medium_confidence_pct', 0.0),
            metrics.get('low_confidence_pct', 0.0),
            metrics.get('unknown_pct', 0.0)
        ))

        conn.commit()
        conn.close()

    def get_performance_metrics(self, session_id: str = None) -> List[dict]:
        """Get performance metrics for session(s)"""
        conn = self._get_conn()
        cursor = conn.cursor()

        if session_id:
            cursor.execute('SELECT * FROM performance_metrics WHERE session_id = ?', (session_id,))
        else:
            cursor.execute('SELECT * FROM performance_metrics ORDER BY date DESC')

        results = []
        for row in cursor.fetchall():
            results.append({
                'session_id': row['session_id'],
                'date': row['date'],
                'precision': row['precision'],
                'recall': row['recall'],
                'f1_score': row['f1_score'],
                'accuracy': row['accuracy'],
                'true_positives': row['true_positives'],
                'false_positives': row['false_positives'],
                'false_negatives': row['false_negatives'],
                'true_negatives': row['true_negatives'],
                'total_detections': row['total_detections'],
                'high_confidence_pct': row['high_confidence_pct'],
                'medium_confidence_pct': row['medium_confidence_pct'],
                'low_confidence_pct': row['low_confidence_pct'],
                'unknown_pct': row['unknown_pct'],
                'timestamp_saved': row['timestamp_saved']
            })

        conn.close()
        return results

    # Data Retention & Cleanup
    def cleanup_old_data(self, retention_days: int) -> dict:
        """Delete data older than retention period (GDPR compliance)"""
        cutoff_date = (datetime.now() - timedelta(days=retention_days)).strftime('%Y-%m-%d')

        conn = self._get_conn()
        cursor = conn.cursor()

        cursor.execute('SELECT COUNT(*) FROM events WHERE date(timestamp) < ?', (cutoff_date,))
        events_count = cursor.fetchone()[0]

        cursor.execute('SELECT COUNT(*) FROM attendance WHERE date < ?', (cutoff_date,))
        attendance_count = cursor.fetchone()[0]

        cursor.execute('SELECT COUNT(*) FROM anomalies WHERE date_detection < ?', (cutoff_date,))
        anomalies_count = cursor.fetchone()[0]

        cursor.execute('SELECT image_path FROM unknown_faces WHERE detection_date < ?', (cutoff_date,))
        old_image_paths = [row['image_path'] for row in cursor.fetchall() if row['image_path']]

        cursor.execute('SELECT COUNT(*) FROM unknown_faces WHERE detection_date < ?', (cutoff_date,))
        unknown_count = cursor.fetchone()[0]

        cursor.execute('DELETE FROM sessions WHERE date < ?', (cutoff_date,))

        conn.commit()
        conn.close()

        images_deleted = 0
        for image_path in old_image_paths:
            try:
                img_file = Path(image_path)
                if img_file.exists():
                    img_file.unlink()
                    images_deleted += 1
            except Exception:
                pass

        return {
            'cutoff_date': cutoff_date,
            'deleted': {
                'sessions': cursor.rowcount,
                'events': events_count,
                'attendance': attendance_count,
                'anomalies': anomalies_count,
                'unknown_faces': unknown_count
            },
            'images_deleted': images_deleted
        }

    def get_data_retention_stats(self) -> dict:
        """Get statistics about data age"""
        conn = self._get_conn()
        cursor = conn.cursor()

        cursor.execute('SELECT MIN(date) as oldest, MAX(date) as newest, COUNT(*) as total FROM sessions')
        sessions_stats = cursor.fetchone()

        cursor.execute('SELECT MIN(date) as oldest, MAX(date) as newest, COUNT(*) as total FROM attendance')
        attendance_stats = cursor.fetchone()

        cursor.execute('SELECT COUNT(*) as total FROM unknown_faces WHERE validated = 0')
        pending_unknown = cursor.fetchone()

        conn.close()

        return {
            'sessions': {
                'oldest': sessions_stats['oldest'],
                'newest': sessions_stats['newest'],
                'total': sessions_stats['total']
            },
            'attendance': {
                'oldest': attendance_stats['oldest'],
                'newest': attendance_stats['newest'],
                'total': attendance_stats['total']
            },
            'pending_unknown_faces': pending_unknown['total']
        }

    # ═══════════════════════════════════════════════════════════════════════
    # Phase 3 — Fraud Detection Methods
    # ═══════════════════════════════════════════════════════════════════════

    def save_fraud_event(self, incident: dict) -> int:
        """
        Insert one fraud event into fraud_events table.
        Returns the new row id (or -1 on failure).
        incident keys must match fraud_events columns.
        """
        conn = self._get_conn()
        try:
            cursor = conn.cursor()
            cursor.execute("""
                INSERT INTO fraud_events
                    (session_id, nom, timestamp, fraud_type, risk_level,
                     confidence, proof_path, statut_validation,
                     commentaire_validation, validateur, date_validation)
                VALUES
                    (:session_id, :nom, :timestamp, :fraud_type, :risk_level,
                     :confidence, :proof_path, :statut_validation,
                     :commentaire_validation, :validateur, :date_validation)
            """, incident)
            conn.commit()
            return cursor.lastrowid
        except Exception as exc:
            print(f"[DB] save_fraud_event failed: {exc}")
            return -1
        finally:
            conn.close()

    def get_fraud_events(self, session_id: str) -> list:
        """Return all fraud events for a session, ordered by timestamp desc."""
        conn = self._get_conn()
        try:
            rows = conn.execute("""
                SELECT * FROM fraud_events
                WHERE session_id = ?
                ORDER BY timestamp DESC
            """, (session_id,)).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()

    def update_fraud_event_status(
        self,
        event_id:  int,
        status:    str,
        comment:   str,
        validator: str,
    ) -> None:
        """Update validation status of a fraud event (professor review)."""
        from datetime import datetime
        conn = self._get_conn()
        try:
            conn.execute("""
                UPDATE fraud_events
                SET statut_validation      = ?,
                    commentaire_validation = ?,
                    validateur             = ?,
                    date_validation        = ?
                WHERE id = ?
            """, (status, comment, validator,
                  datetime.now().strftime("%Y-%m-%dT%H:%M:%S"), event_id))
            conn.commit()
        finally:
            conn.close()

    def get_fraud_event_count(self, session_id: str) -> dict:
        """Return counts by risk level for a session (for status bar)."""
        conn = self._get_conn()
        try:
            rows = conn.execute("""
                SELECT risk_level, COUNT(*) as cnt
                FROM fraud_events
                WHERE session_id = ?
                GROUP BY risk_level
            """, (session_id,)).fetchall()
            counts = {"High": 0, "Medium": 0, "Low": 0, "total": 0}
            for r in rows:
                counts[r["risk_level"]] = r["cnt"]
                counts["total"]        += r["cnt"]
            return counts
        finally:
            conn.close()

    def get_examen_sessions(self) -> list:
        """Return all Examen-type sessions for the fraud tab session selector."""
        conn = self._get_conn()
        try:
            rows = conn.execute("""
                SELECT session_id, date, heure_debut, heure_fin,
                       module_id, filiere_id, statut
                FROM sessions
                WHERE type = 'Examen'
                ORDER BY date DESC, heure_debut DESC
            """).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()
