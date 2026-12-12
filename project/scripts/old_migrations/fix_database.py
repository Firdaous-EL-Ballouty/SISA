"""
Database Schema Fix - Run this to fix foreign key mismatch
This will recreate the database with correct schema
"""
import sqlite3
from pathlib import Path
from datetime import datetime

# Path to your database
DB_PATH = Path("data/attendance.db")
BACKUP_PATH = Path("data/attendance_backup_{}.db".format(datetime.now().strftime("%Y%m%d_%H%M%S")))

def backup_database():
    """Backup existing database"""
    if DB_PATH.exists():
        import shutil
        shutil.copy(DB_PATH, BACKUP_PATH)
        print(f"✅ Backup created: {BACKUP_PATH}")
    else:
        print("ℹ️  No existing database to backup")

def fix_schema():
    """Recreate database with correct foreign key schema"""
    
    # Backup first
    backup_database()
    
    # Delete old database
    if DB_PATH.exists():
        DB_PATH.unlink()
        print("🗑️  Old database deleted")
    
    # Create new database with correct schema
    conn = sqlite3.connect(str(DB_PATH))
    conn.execute("PRAGMA foreign_keys = ON")
    cursor = conn.cursor()
    
    print("\n📊 Creating new database schema...\n")
    
    # Students table - nom is PRIMARY KEY (simpler for foreign keys)
    cursor.execute('''
    CREATE TABLE students (
        nom TEXT PRIMARY KEY,
        date_enregistrement TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    ''')
    print("✅ Created: students table")
    
    # Sessions table
    cursor.execute('''
    CREATE TABLE sessions (
        session_id TEXT PRIMARY KEY,
        date TEXT NOT NULL,
        heure_debut TEXT NOT NULL,
        heure_fin TEXT NOT NULL,
        type TEXT DEFAULT 'Cours',
        statut TEXT DEFAULT 'Terminée'
    )
    ''')
    print("✅ Created: sessions table")
    
    # Events table - nom references students(nom)
    cursor.execute('''
    CREATE TABLE events (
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
    print("✅ Created: events table")
    
    # Attendance table
    cursor.execute('''
    CREATE TABLE attendance (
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
    print("✅ Created: attendance table")
    
    # Anomalies table
    cursor.execute('''
    CREATE TABLE anomalies (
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
    print("✅ Created: anomalies table")
    
    # Unknown faces table
    cursor.execute('''
    CREATE TABLE unknown_faces (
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
    print("✅ Created: unknown_faces table")
    
    conn.commit()
    
    # Verify schema
    cursor.execute("PRAGMA foreign_key_check")
    fk_errors = cursor.fetchall()
    
    if fk_errors:
        print("\n⚠️  Foreign key errors found:")
        for error in fk_errors:
            print(f"   {error}")
    else:
        print("\n✅ Foreign key constraints verified - no errors")
    
    conn.close()
    
    print(f"\n✅ Database fixed: {DB_PATH}")
    print("⚠️  Note: All old data was cleared. Students will be re-added on next run.\n")

if __name__ == "__main__":
    print("\n" + "="*60)
    print("   DATABASE SCHEMA FIX")
    print("="*60)
    
    confirm = input("\n⚠️  This will recreate the database (backup will be made).\nContinue? (yes/no): ").strip().lower()
    
    if confirm == 'yes':
        fix_schema()
    else:
        print("❌ Operation cancelled")
