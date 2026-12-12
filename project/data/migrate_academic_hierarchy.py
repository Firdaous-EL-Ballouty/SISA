"""
Migration : academic hierarchy.

Adds the structural tables described in the spec :

    ANNEE          (annee_id PK)
    SEMESTRE       (semestre_id PK, annee_id FK)
    MODULE         (module_id PK, semestre_id FK)               — extends existing
    SOUS_MODULE    (sous_module_id PK, module_id FK)
    FILIERE        (filiere_id PK)
    FILIERE_MODULE (filiere_id, module_id) — many-to-many
    ENSEIGNANT     (enseignant_id PK)
    ENSEIGNEMENT   (id PK, enseignant_id FK, filiere_id FK, sous_module_id FK,
                    UNIQUE(filiere_id, sous_module_id))

Plus columns added to existing tables :
    students.filiere_id    → FK on filieres
    modules.semestre_id    → FK on semestres
    sessions.sous_module_id  → FK on sous_modules
    sessions.filiere_id      → FK on filieres

The migration is **idempotent** : running it twice does no harm.
Existing data is preserved (modules without semestre_id stay None).

Run :
    python -m data.migrate_academic_hierarchy
"""

from __future__ import annotations

import sqlite3
import sys
from pathlib import Path


def _column_exists(conn: sqlite3.Connection, table: str, column: str) -> bool:
    rows = conn.execute(f"PRAGMA table_info({table})").fetchall()
    return any(r[1] == column for r in rows)


def _table_exists(conn: sqlite3.Connection, name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)
    ).fetchone()
    return row is not None


def migrate(db_path: str | Path) -> dict:
    """Run the migration. Returns a count of changes per table."""
    db_path = Path(db_path)
    if not db_path.exists():
        raise FileNotFoundError(db_path)

    conn = sqlite3.connect(str(db_path))
    conn.execute("PRAGMA foreign_keys = ON")
    counts = {}

    try:
        # ─── Top of hierarchy ────────────────────────────────────────
        conn.execute("""
            CREATE TABLE IF NOT EXISTS annees (
                annee_id     TEXT PRIMARY KEY,
                label        TEXT NOT NULL,
                start_date   TEXT,
                end_date     TEXT
            )
        """)
        counts["annees"] = "ok"

        conn.execute("""
            CREATE TABLE IF NOT EXISTS semestres (
                semestre_id   TEXT PRIMARY KEY,
                annee_id      TEXT NOT NULL,
                label         TEXT NOT NULL,
                semestre_num  INTEGER NOT NULL CHECK(semestre_num IN (1, 2)),
                start_date    TEXT,
                end_date      TEXT,
                FOREIGN KEY (annee_id) REFERENCES annees(annee_id) ON DELETE CASCADE,
                UNIQUE (annee_id, semestre_num)
            )
        """)
        counts["semestres"] = "ok"

        # ─── Filières ────────────────────────────────────────────────
        conn.execute("""
            CREATE TABLE IF NOT EXISTS filieres (
                filiere_id   TEXT PRIMARY KEY,
                name         TEXT NOT NULL,
                description  TEXT
            )
        """)
        counts["filieres"] = "ok"

        # ─── Sous-modules ────────────────────────────────────────────
        conn.execute("""
            CREATE TABLE IF NOT EXISTS sous_modules (
                sous_module_id TEXT PRIMARY KEY,
                module_id      TEXT NOT NULL,
                name           TEXT NOT NULL,
                seances_count  INTEGER DEFAULT 1,
                FOREIGN KEY (module_id) REFERENCES modules(module_id) ON DELETE CASCADE
            )
        """)
        counts["sous_modules"] = "ok"

        # Instructeur principal du sous-module (FK simple vers enseignants).
        # Indépendant de la table ENSEIGNEMENT (qui est par filière).
        if not _column_exists(conn, "sous_modules", "instructeur_id"):
            conn.execute(
                "ALTER TABLE sous_modules ADD COLUMN instructeur_id TEXT "
                "REFERENCES enseignants(enseignant_id)"
            )
            counts["sous_modules.instructeur_id"] = "added"

        # ─── Filière ↔ Module ────────────────────────────────────────
        conn.execute("""
            CREATE TABLE IF NOT EXISTS filiere_module (
                filiere_id  TEXT NOT NULL,
                module_id   TEXT NOT NULL,
                PRIMARY KEY (filiere_id, module_id),
                FOREIGN KEY (filiere_id) REFERENCES filieres(filiere_id) ON DELETE CASCADE,
                FOREIGN KEY (module_id)  REFERENCES modules(module_id)   ON DELETE CASCADE
            )
        """)
        counts["filiere_module"] = "ok"

        # ─── Enseignants ─────────────────────────────────────────────
        conn.execute("""
            CREATE TABLE IF NOT EXISTS enseignants (
                enseignant_id TEXT PRIMARY KEY,
                name          TEXT NOT NULL,
                email         TEXT
            )
        """)
        counts["enseignants"] = "ok"

        # password_hash + role columns (added later, additive)
        if not _column_exists(conn, "enseignants", "password_hash"):
            conn.execute(
                "ALTER TABLE enseignants ADD COLUMN password_hash TEXT"
            )
            counts["enseignants.password_hash"] = "added"
        if not _column_exists(conn, "enseignants", "role"):
            conn.execute(
                "ALTER TABLE enseignants ADD COLUMN role TEXT DEFAULT 'prof'"
            )
            counts["enseignants.role"] = "added"

        # Seed the admin row (id='admin', password='admin') if missing.
        # Hash is computed inline so this file has zero external imports.
        import hashlib
        admin_pw = hashlib.pbkdf2_hmac(
            "sha256", b"admin",
            b"iass_v1_static_salt", 200_000,
        ).hex()
        cur = conn.execute(
            "SELECT enseignant_id FROM enseignants WHERE enseignant_id='admin'"
        ).fetchone()
        if cur is None:
            conn.execute(
                "INSERT INTO enseignants (enseignant_id, name, email, "
                "password_hash, role) VALUES (?, ?, ?, ?, ?)",
                ("admin", "Administrator", None, admin_pw, "admin"),
            )
            counts["admin_seed"] = "added"
        else:
            counts["admin_seed"] = "exists"

        # ─── Responsable module ───────────────────────────────────────
        # Relation Prof ↔ Module distincte de l'enseignement.
        # Un prof peut être responsable d'un module ET enseignant d'un autre
        # sous-module — les deux relations coexistent (Q1).
        conn.execute("""
            CREATE TABLE IF NOT EXISTS responsable_module (
                enseignant_id TEXT NOT NULL,
                module_id     TEXT NOT NULL,
                PRIMARY KEY (enseignant_id, module_id),
                FOREIGN KEY (enseignant_id) REFERENCES enseignants(enseignant_id) ON DELETE CASCADE,
                FOREIGN KEY (module_id)     REFERENCES modules(module_id)        ON DELETE CASCADE
            )
        """)
        counts["responsable_module"] = "ok"

        # ─── Enseignement ─────────────────────────────────────────────
        # UNIQUE(filiere_id, sous_module_id) : un sous-module ne peut être
        # attribué qu'à un seul enseignant dans une filière donnée.
        conn.execute("""
            CREATE TABLE IF NOT EXISTS enseignement (
                id              INTEGER PRIMARY KEY AUTOINCREMENT,
                enseignant_id   TEXT NOT NULL,
                filiere_id      TEXT NOT NULL,
                sous_module_id  TEXT NOT NULL,
                UNIQUE (filiere_id, sous_module_id),
                FOREIGN KEY (enseignant_id)  REFERENCES enseignants(enseignant_id),
                FOREIGN KEY (filiere_id)     REFERENCES filieres(filiere_id),
                FOREIGN KEY (sous_module_id) REFERENCES sous_modules(sous_module_id)
            )
        """)
        counts["enseignement"] = "ok"

        # ─── Add columns to existing tables ───────────────────────────
        if not _column_exists(conn, "students", "filiere_id"):
            conn.execute(
                "ALTER TABLE students ADD COLUMN filiere_id TEXT REFERENCES filieres(filiere_id)"
            )
            counts["students.filiere_id"] = "added"
        else:
            counts["students.filiere_id"] = "exists"

        if not _column_exists(conn, "modules", "semestre_id"):
            conn.execute(
                "ALTER TABLE modules ADD COLUMN semestre_id TEXT REFERENCES semestres(semestre_id)"
            )
            counts["modules.semestre_id"] = "added"
        else:
            counts["modules.semestre_id"] = "exists"

        if not _column_exists(conn, "sessions", "sous_module_id"):
            conn.execute(
                "ALTER TABLE sessions ADD COLUMN sous_module_id TEXT REFERENCES sous_modules(sous_module_id)"
            )
            counts["sessions.sous_module_id"] = "added"
        else:
            counts["sessions.sous_module_id"] = "exists"

        if not _column_exists(conn, "sessions", "filiere_id"):
            conn.execute(
                "ALTER TABLE sessions ADD COLUMN filiere_id TEXT REFERENCES filieres(filiere_id)"
            )
            counts["sessions.filiere_id"] = "added"
        else:
            counts["sessions.filiere_id"] = "exists"

        # ─── Indexes for the hot lookup paths ────────────────────────
        conn.execute("CREATE INDEX IF NOT EXISTS idx_sm_module ON sous_modules(module_id)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_fm_module ON filiere_module(module_id)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_en_filiere ON enseignement(filiere_id)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_en_sm      ON enseignement(sous_module_id)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_st_filiere ON students(filiere_id)")

        conn.commit()
    finally:
        conn.close()

    return counts


def _print_summary(counts: dict):
    print("\nMigration summary :")
    for k, v in counts.items():
        print(f"  {k:<32} {v}")


def _main_cli():
    project_root = Path(__file__).resolve().parent.parent
    if str(project_root) not in sys.path:
        sys.path.insert(0, str(project_root))
    from config.settings import DATABASE_FILE
    print(f"📂 Migrating {DATABASE_FILE} …")
    counts = migrate(DATABASE_FILE)
    _print_summary(counts)
    print("\n✅ Academic hierarchy migration complete.")


if __name__ == "__main__":
    _main_cli()
