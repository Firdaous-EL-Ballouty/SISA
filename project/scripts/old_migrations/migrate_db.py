import sqlite3
from pathlib import Path

db_path = Path("data/attendance.db")

if db_path.exists():
    conn = sqlite3.connect(str(db_path))
    cursor = conn.cursor()

    # Check if column exists
    cursor.execute("PRAGMA table_info(events)")
    columns = [col[1] for col in cursor.fetchall()]

    if 'confidence_level' not in columns:
        print("Adding confidence_level column...")
        cursor.execute('''
            ALTER TABLE events 
            ADD COLUMN confidence_level TEXT DEFAULT 'UNKNOWN'
        ''')
        conn.commit()
        print("✅ Migration complete")
    else:
        print("✅ Column already exists")

    conn.close()
else:
    print("No database found, will be created on first run")
