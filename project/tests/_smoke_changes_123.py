"""Smoke checks for the 3 structural changes (manual harness, not pytest)."""
import os, sys, tempfile, contextlib, io
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(__import__("pathlib").Path(__file__).parent.parent))

from PyQt6.QtWidgets import QApplication, QTabWidget, QDialog
from pathlib import Path

app = QApplication.instance() or QApplication(sys.argv)

with contextlib.redirect_stdout(io.StringIO()):
    from data.database import Database
tmp = Path(tempfile.mkdtemp())
db = Database(tmp / "t.db")

from security.passwords import hash_password
db.add_enseignant("M.Chater", "M. Chater", None, hash_password("pw"), "prof")

# ============================ CHANGE 1 ============================
print("=== CHANGE 1 ===")
from ui.qt_validation_ui import (
    _ProfOnlyLoginDialog, open_prof_validation_window, ValidationWindow,
)

dlg = _ProfOnlyLoginDialog(db)
dlg.name_edit.setText("Inexistant"); dlg.pw_edit.setText("x"); dlg._on_login()
print(f"  [1A] non-existent rejected      err={dlg.error_lbl.text()[:40]!r}")
assert dlg.authenticated_row is None and "existe pas" in dlg.error_lbl.text()

dlg = _ProfOnlyLoginDialog(db)
dlg.name_edit.setText("M.Chater"); dlg.pw_edit.setText("WRONG"); dlg._on_login()
print(f"  [1B] wrong pw rejected          err={dlg.error_lbl.text()[:40]!r}")
assert dlg.authenticated_row is None and "incorrect" in dlg.error_lbl.text().lower()

dlg = _ProfOnlyLoginDialog(db)
dlg.name_edit.setText("admin"); dlg.pw_edit.setText("admin"); dlg._on_login()
print(f"  [1C] admin redirected           err={dlg.error_lbl.text()[:60]!r}")
assert dlg.authenticated_row is None
assert "option 6" in dlg.error_lbl.text().lower()

dlg = _ProfOnlyLoginDialog(db)
dlg.name_edit.setText("M.Chater"); dlg.pw_edit.setText("pw"); dlg._on_login()
print(f"  [1D] prof accepted              row={dlg.authenticated_row['enseignant_id']!r}")
assert dlg.authenticated_row["enseignant_id"] == "M.Chater"

win = open_prof_validation_window(db, "SID", validator_name="M. Chater")
tabs = win.findChildren(QTabWidget)[0]
labels = [tabs.tabText(i) for i in range(tabs.count())]
print(f"  [1E] open_prof_window tabs      = {labels}")
assert "Visages inconnus" in labels[0] and "Anomalies" in labels[1]

# Source check : authenticate_validator's admin branch now uses QMessageBox
src = Path("ui/qt_validation_ui.py").read_text(encoding="utf-8")
assert "_AdminConsoleDialog(db, parent=parent).exec()" not in src
assert 'Option 6 du menu principal' in src
print(f"  [1F] authenticate_validator: admin redirected via msgbox (no console popup)")

# ============================ CHANGE 2 ============================
print()
print("=== CHANGE 2 ===")
from ui.qt_admin_window import _AdminLoginDialog, AdminManagementWindow, open_admin_window

dlg = _AdminLoginDialog(db)
dlg.name_edit.setText("M.Chater"); dlg.pw_edit.setText("pw"); dlg._on_login()
print(f"  [2A] prof rejected              err={dlg.error_lbl.text()!r}")
assert dlg.authenticated_row is None
assert "administrateur" in dlg.error_lbl.text().lower()

dlg = _AdminLoginDialog(db)
dlg.name_edit.setText("admin"); dlg.pw_edit.setText("admin"); dlg._on_login()
print(f"  [2B] admin accepted             role={dlg.authenticated_row['role']!r}")
assert dlg.authenticated_row["role"] == "admin"

# Build the window with a stubbed auth
import ui.qt_admin_window as adm
class _FakeLogin:
    def __init__(self, *a, **kw):
        self.authenticated_row = {"enseignant_id": "admin",
                                    "name": "Administrator", "role": "admin"}
    def exec(self):
        return QDialog.DialogCode.Accepted
adm._AdminLoginDialog = _FakeLogin
win = AdminManagementWindow(db)
print(f"  [2C] admin window built         auth_failed={win.auth_failed}")
assert win.auth_failed is False
tabs2 = win.centralWidget()
print(f"  [2D] 2 tabs                     = {[tabs2.tabText(i) for i in range(tabs2.count())]}")
assert tabs2.count() == 2
assert "Enseignants" in tabs2.tabText(0)
assert "Arborescence" in tabs2.tabText(1)

# act_hier removed from 3 windows
phase1_src = Path("ui/qt_phase1_window.py").read_text(encoding="utf-8")
combined_src = Path("ui/qt_combined_window.py").read_text(encoding="utf-8")
mainwin_src = Path("ui/qt_main_window.py").read_text(encoding="utf-8")
for name, s in [("phase1", phase1_src), ("combined", combined_src), ("main", mainwin_src)]:
    a = "act_hier" not in s
    b = "_open_hierarchy" not in s
    print(f"  [2E.{name}]   act_hier_removed={a}  _open_hierarchy_removed={b}")
    assert a and b

# Menu prompt updated in run_system
rs = Path("run_system.py").read_text(encoding="utf-8")
assert "[6] Administration" in rs
assert "elif choice == '6':" in rs
assert "run_admin_management()" in rs
assert "[1/2/3/4/5/6/Q]" in rs
print(f"  [2F] run_system menu/dispatch/prompt updated  OK")

# ============================ CHANGE 3 ============================
print()
print("=== CHANGE 3 ===")
from ui.qt_phase1_window import Phase1MainWindow
from ui.qt_combined_window import CombinedMainWindow
from ui.qt_main_window import MainWindow
from core.concentration_tracker import ConcentrationTracker

class _Recog:
    def identify_faces(self, _): return []
    def get_student_list(self): return ["Alice"]
class _Sm:
    def record_event(self, *a, **k): pass
    def finalize(self, x): pass
    def get_live_attendance(self, x): return {}
class _CDB:
    def get_attendance_statuses(self, sid): return {}
    def save_attention_snapshots(self, s): pass
    def save_attention_events(self, e): pass
    def save_engagement_summaries(self, s): pass
    def save_concentration_anomalies(self, a): pass
    def close(self): pass

w1 = Phase1MainWindow(db=db, recognizer=_Recog(), session_mgr=_Sm(),
                       session_id="X", students=["Alice"],
                       entry_source=99, exit_source=99)
print(f"  [3A] Phase1 stop_btn            text={w1.stop_btn.text()!r}")
assert "STOP" in w1.stop_btn.text() and "#7a1c1c" in w1.stop_btn.styleSheet()

tr = ConcentrationTracker("X", actual_fps=5.0)
w2 = CombinedMainWindow(db=db, conc_db=_CDB(), recognizer=_Recog(),
                          session_mgr=_Sm(), session_id="X",
                          students=["Alice"], conc_tracker=tr, exporter=None,
                          entry_source=99, exit_source=99, conc_source=99)
print(f"  [3B] Combined stop_btn          text={w2.stop_btn.text()!r}")
assert "STOP" in w2.stop_btn.text() and "#7a1c1c" in w2.stop_btn.styleSheet()

w3 = MainWindow(camera_source=99, session_id="X", tracker=tr,
                  recognizer=_Recog(), db=db)
print(f"  [3C] Phase2 stop_btn (ref)      text={w3.stop_btn.text()!r}")
assert "STOP" in w3.stop_btn.text()

print()
print("All structural-change smoke checks: PASS")
