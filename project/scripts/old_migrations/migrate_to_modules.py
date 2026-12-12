#!/usr/bin/env python3
"""
migrate_to_modules.py
Safely migrate existing attendance.db to include modules support

This script:
1. Backs up your existing database
2. Adds the modules table if it doesn't exist
3. Adds module_id and seance_number columns to sessions if they don't exist
4. Creates necessary indexes
5. Verifies everything worked correctly

Safe to run multiple times - it checks what exists before making changes.
"""

import sqlite3
import sys
from pathlib import Path
from datetime import datetime
import shutil

# Add project root to path
project_root = Path(__file__).parent
sys.path.insert(0, str(project_root))

try:
    from config.settings import DATABASE_FILE
except ImportError:
    # Fallback if config can't be imported
    DATABASE_FILE = Path("data/attendance.db")


def create_backup(db_path: Path) -> Path:
    """Create a timestamped backup of the database"""
    if not db_path.exists():
        print(f"❌ Database not found: {db_path}")
        print("   No database to migrate. The new database will be created automatically.")
        return None
    
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_path = db_path.parent / f"attendance_backup_before_modules_{timestamp}.db"
    
    shutil.copy2(db_path, backup_path)
    print(f"✅ Backup created: {backup_path}")
    return backup_path


def column_exists(cursor, table_name: str, column_name: str) -> bool:
    """Check if a column exists in a table"""
    cursor.execute(f"PRAGMA table_info({table_name})")
    columns = [row[1] for row in cursor.fetchall()]
    return column_name in columns


def table_exists(cursor, table_name: str) -> bool:
    """Check if a table exists in the database"""
    cursor.execute("""
        SELECT name FROM sqlite_master 
        WHERE type='table' AND name=?
    """, (table_name,))
    return cursor.fetchone() is not None


def index_exists(cursor, index_name: str) -> bool:
    """Check if an index exists in the database"""
    cursor.execute("""
        SELECT name FROM sqlite_master 
        WHERE type='index' AND name=?
    """, (index_name,))
    return cursor.fetchone() is not None


def migrate_database(db_path: Path):
    """Perform the migration to add modules support"""
    print("\n" + "="*70)
    print("🔄 DATABASE MIGRATION - ADDING MODULES SUPPORT")
    print("="*70)
    
    # Connect to database
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    
    # Enable foreign keys
    cursor.execute("PRAGMA foreign_keys = ON")
    
    changes_made = False
    
    # Step 1: Create modules table if it doesn't exist
    print("\n📚 Step 1: Checking modules table...")
    if not table_exists(cursor, 'modules'):
        print("   Creating modules table...")
        cursor.execute('''
            CREATE TABLE modules (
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
        print("   ✅ Modules table created")
        changes_made = True
    else:
        print("   ✅ Modules table already exists")
    
    # Step 2: Add module_id column to sessions if it doesn't exist
    print("\n📅 Step 2: Checking sessions table for module_id column...")
    if not column_exists(cursor, 'sessions', 'module_id'):
        print("   Adding module_id column to sessions...")
        cursor.execute('''
            ALTER TABLE sessions 
            ADD COLUMN module_id TEXT
        ''')
        print("   ✅ module_id column added")
        changes_made = True
    else:
        print("   ✅ module_id column already exists")
    
    # Step 3: Add seance_number column to sessions if it doesn't exist
    print("\n🔢 Step 3: Checking sessions table for seance_number column...")
    if not column_exists(cursor, 'sessions', 'seance_number'):
        print("   Adding seance_number column to sessions...")
        cursor.execute('''
            ALTER TABLE sessions 
            ADD COLUMN seance_number INTEGER
        ''')
        print("   ✅ seance_number column added")
        changes_made = True
    else:
        print("   ✅ seance_number column already exists")
    
    # Step 4: Create index on module_id if it doesn't exist
    print("\n📊 Step 4: Checking index on sessions(module_id)...")
    if not index_exists(cursor, 'idx_sessions_module'):
        print("   Creating index idx_sessions_module...")
        cursor.execute('''
            CREATE INDEX idx_sessions_module 
            ON sessions(module_id)
        ''')
        print("   ✅ Index created")
        changes_made = True
    else:
        print("   ✅ Index already exists")
    
    # Commit all changes
    conn.commit()
    
    # Verify the migration
    print("\n" + "="*70)
    print("🔍 VERIFICATION")
    print("="*70)
    
    # Check tables
    cursor.execute("""
        SELECT name FROM sqlite_master 
        WHERE type='table' 
        ORDER BY name
    """)
    tables = [row[0] for row in cursor.fetchall()]
    print(f"\n✅ Tables in database: {len(tables)}")
    for table in tables:
        print(f"   - {table}")
    
    # Check sessions table structure
    cursor.execute("PRAGMA table_info(sessions)")
    columns = cursor.fetchall()
    print(f"\n✅ Columns in sessions table: {len(columns)}")
    for col in columns:
        col_name = col[1]
        col_type = col[2]
        is_new = col_name in ['module_id', 'seance_number']
        marker = " ✨ NEW" if is_new else ""
        print(f"   - {col_name} ({col_type}){marker}")
    
    # Check modules table structure if it exists
    if table_exists(cursor, 'modules'):
        cursor.execute("PRAGMA table_info(modules)")
        columns = cursor.fetchall()
        print(f"\n✅ Columns in modules table: {len(columns)}")
        for col in columns:
            print(f"   - {col[1]} ({col[2]})")
    
    # Check indexes
    cursor.execute("""
        SELECT name FROM sqlite_master 
        WHERE type='index' AND sql IS NOT NULL
        ORDER BY name
    """)
    indexes = [row[0] for row in cursor.fetchall()]
    print(f"\n✅ Indexes in database: {len(indexes)}")
    for idx in indexes:
        is_new = idx == 'idx_sessions_module'
        marker = " ✨ NEW" if is_new else ""
        print(f"   - {idx}{marker}")
    
    conn.close()
    
    # Summary
    print("\n" + "="*70)
    if changes_made:
        print("✅ MIGRATION COMPLETED SUCCESSFULLY!")
        print("="*70)
        print("\nChanges made:")
        print("   - Database structure updated for modules support")
        print("   - All existing data preserved")
        print("   - New columns added (module_id, seance_number)")
        print("   - Modules table created")
        print("   - Performance indexes created")
        print("\nYour database is now ready for modules and PowerBI!")
    else:
        print("ℹ️  NO CHANGES NEEDED")
        print("="*70)
        print("\nYour database already has modules support.")
        print("Everything is up to date!")
    print("="*70)


def main():
    """Main migration process"""
    print("\n" + "="*70)
    print("🚀 ATTENDANCE DATABASE MIGRATION TOOL")
    print("="*70)
    print(f"Database: {DATABASE_FILE}")
    print("="*70)
    
    # Create backup
    print("\n💾 Creating backup...")
    backup_path = create_backup(DATABASE_FILE)
    
    if backup_path:
        print(f"\n⚠️  If anything goes wrong, restore from: {backup_path}")
        input("\nPress ENTER to continue with migration, or Ctrl+C to cancel...")
    
    # Perform migration
    try:
        migrate_database(DATABASE_FILE)
        
        print("\n" + "="*70)
        print("📋 NEXT STEPS")
        print("="*70)
        print("\n1. Test your system:")
        print("   python main.py")
        print("\n2. Generate sample data for PowerBI:")
        print("   python populate_sample_data.py")
        print("\n3. Connect PowerBI to your database")
        print("="*70 + "\n")
        
    except Exception as e:
        print(f"\n❌ Migration failed: {e}")
        if backup_path:
            print(f"\n🔄 To restore from backup:")
            print(f"   cp {backup_path} {DATABASE_FILE}")
        sys.exit(1)


if __name__ == "__main__":
    main()
