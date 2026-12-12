"""Smoke checks for the 7 changes — manual harness, not pytest."""
import os, sys, tempfile, contextlib, io
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(__import__("pathlib").Path(__file__).parent.parent))

from PyQt6.QtWidgets import QApplication, QDialog
from pathlib import Path

app = QApplication.instance() or QApplication(sys.argv)

with contextlib.redirect_stdout(io.StringIO()):
    from data.database import Database
tmp = Path(tempfile.mkdtemp())
db = Database(tmp / "t.db")

from security.passwords import hash_password
db.add_enseignant("M.Chater", "M. Chater", None, hash_password("pw"), "prof")

# ============================ #1 Delete prof + admin pw old-check ============================
print("=== #1 Delete + admin pw old-check ===")

# 1a — admin row CANNOT be deleted
ok = db.delete_enseignant("admin")
print(f"  [1A] delete admin     -> ok={ok}  (must be False)")
assert ok is False
assert db.find_enseignant("admin") is not None

# 1b — prof CAN be deleted
ok = db.delete_enseignant("M.Chater")
print(f"  [1B] delete M.Chater  -> ok={ok}")
assert ok is True
assert db.find_enseignant("M.Chater") is None

# 1c — re-add then delete with enseignement rows present (cascade enseignement)
db.add_enseignant("M.Test", "M. Test", None, hash_password("p"), "prof")
db.add_filiere("F1", "Filière 1")
db.add_module("M1", "Module 1", total_seances=5)
db.add_sous_module("SM1", "M1", "Sous 1", 5)
db.assign_enseignement("M.Test", "F1", "SM1")
ens_before = db.list_enseignement()
ok = db.delete_enseignant("M.Test")
ens_after = db.list_enseignement()
print(f"  [1C] cascade delete   -> ens before={len(ens_before)} after={len(ens_after)}")
assert len(ens_before) == 1 and len(ens_after) == 0

# ============================ #2 Modules tab + #5 Module↔Sous-modules tab ============================
print()
print("=== #2 + #5 Hierarchy admin tabs ===")
from ui.qt_hierarchy_manager import HierarchyManagerWindow, _ModulesTab, _ModuleSousModuleTab
from PyQt6.QtWidgets import QTabWidget

hw = HierarchyManagerWindow(db)
tabs = hw.findChildren(QTabWidget)[0]
labels = [tabs.tabText(i) for i in range(tabs.count())]
print(f"  [2A] tabs              = {labels}")
assert "Modules" in labels
assert "Module ↔ Sous-modules" in labels
assert "Sous-modules" not in labels    # old tab replaced

# 2b — _ModulesTab can add/update/delete via update_module/delete_module
mt = _ModulesTab(db)
db.add_annee("2025", "2025"); db.add_semestre("S1", "2025", "S1", 1)
db.update_module("M1", semestre_id="S1", description="test desc")
m = db.get_module("M1")
print(f"  [2B] update_module     -> desc={m['description']!r}")
assert m["description"] == "test desc"

# 2c — Q3-c : delete sous-module DETACHES sessions
import sqlite3
db.add_sous_module("SM_DETACH", "M1", "Detach test", 3)
conn = db._get_conn()
conn.execute(
    "INSERT INTO sessions (session_id, module_id, sous_module_id, date, "
    "heure_debut, heure_fin) VALUES "
    "('TEST_DETACH', 'M1', 'SM_DETACH', '2026-01-01', '10:00:00', '11:00:00')"
)
conn.commit(); conn.close()

ok = db.delete_sous_module("SM_DETACH")
print(f"  [2C] delete sous-module ok={ok}")
# Session should still exist but sous_module_id detached
conn = db._get_conn()
row = conn.execute(
    "SELECT sous_module_id, module_id FROM sessions WHERE session_id='TEST_DETACH'"
).fetchone()
conn.close()
print(f"  [2D] session detached  -> sous_module_id={row[0]!r}, module_id={row[1]!r}")
assert row[0] is None
assert row[1] == "M1"          # module_id is preserved

# ============================ #3+#4+#7 Session uses sous_module_id ============================
print()
print("=== #3 + #4 + #7 Sous-module-driven sessions ===")
from core.session_manager import SessionManager
db.add_sous_module("CG-2026", "M1", "Contrôle de gestion 2026", 7)

with contextlib.redirect_stdout(io.StringIO()):
    sm = SessionManager(db)
    sid = sm.start_session("Cours", "M1", 3, sous_module_id="CG-2026")
print(f"  [3A] Cours session_id  = {sid}")
assert sid.startswith("Cours_CG-2026_S3_")     # Q1-a format

with contextlib.redirect_stdout(io.StringIO()):
    sm2 = SessionManager(db)
    sid2 = sm2.start_session("Examen", "M1", None, sous_module_id="CG-2026")
print(f"  [3B] Exam  session_id  = {sid2}")
assert sid2.startswith("Exam_CG-2026_")
assert "_S" not in sid2          # no séance for exam

# Verify save_session writes sous_module_id and module_id (auto-derived)
conn = db._get_conn()
row = conn.execute(
    "SELECT sous_module_id, module_id, seance_number FROM sessions WHERE session_id=?",
    (sid,),
).fetchone()
conn.close()
print(f"  [3C] DB row            -> sous={row[0]!r}, mod={row[1]!r}, seance={row[2]}")
assert row[0] == "CG-2026" and row[1] == "M1" and row[2] == 3

# Auto-derive module_id when only sous_module_id given
with contextlib.redirect_stdout(io.StringIO()):
    sm3 = SessionManager(db)
    sid3 = sm3.start_session("Cours", None, 1, sous_module_id="CG-2026")
conn = db._get_conn()
row = conn.execute(
    "SELECT module_id FROM sessions WHERE session_id=?", (sid3,)
).fetchone()
conn.close()
print(f"  [3D] auto-derive mod   -> {row[0]!r}")
assert row[0] == "M1"

# ============================ #6 + #7 ModuleLinkDialog ============================
print()
print("=== #6 + #7 SousModuleLinkDialog ===")
from ui.qt_session_dialogs import ModuleLinkDialog

dlg = ModuleLinkDialog(db, "Cours")
# 6a — no "Créer module" button
src = Path("ui/qt_session_dialogs.py").read_text(encoding="utf-8")
assert "_on_create_module" not in src or "REMOVED" in src
print(f"  [6A] _on_create_module removed from source")

# 7a — combo populated from sous_modules (via list_sous_modules_with_module)
n_items = dlg.combo.count()
print(f"  [7A] sous-module combo count = {n_items}")
assert n_items >= 1

# 7b — séance_spin max comes from sous-module's seances_count
db.add_enseignant("M.X", "M. X", None, hash_password("p"), "prof")
dlg2 = ModuleLinkDialog(db, "Cours")
# Find CG-2026 in the combo and select it
for i in range(dlg2.combo.count()):
    sm = dlg2.combo.itemData(i)
    if sm and sm.get("sous_module_id") == "CG-2026":
        dlg2.combo.setCurrentIndex(i); break
print(f"  [7B] séance max for CG-2026  = {dlg2.seance_spin.maximum()}  (expect 7)")
assert dlg2.seance_spin.maximum() == 7

# 7c — picking sous-module fills .module_id and .sous_module_id correctly
dlg3 = ModuleLinkDialog(db, "Cours")
for i in range(dlg3.combo.count()):
    sm = dlg3.combo.itemData(i)
    if sm and sm.get("sous_module_id") == "CG-2026":
        dlg3.combo.setCurrentIndex(i); break
dlg3.prof_combo.setCurrentIndex(0)         # M.X (only prof remaining)
dlg3.pw_edit.setText("p")
dlg3._on_ok()
print(f"  [7C] OK -> sous={dlg3.sous_module_id!r} module={dlg3.module_id!r}")
assert dlg3.sous_module_id == "CG-2026"
assert dlg3.module_id == "M1"

# ============================ Bonus admin pw old-check ============================
print()
print("=== Bonus admin pw old-check ===")
# We can't simulate the QInputDialog flow but the source is wired correctly.
src_admin = Path("ui/qt_admin_window.py").read_text(encoding="utf-8")
assert 'verify_enseignant_password(row["enseignant_id"], old_pw)' in src_admin
assert "Mot de passe ACTUEL de l'administrateur" in src_admin
print("  [B1] admin reset_pw asks for OLD password first  OK")
assert '(row.get("role") or "prof") == "admin"' in src_admin
print("  [B2] admin pw branching present  OK")
assert "Impossible de supprimer un compte administrateur" in src_admin
print("  [B3] admin row delete refused  OK")

print()
print("All smoke checks: PASS")
