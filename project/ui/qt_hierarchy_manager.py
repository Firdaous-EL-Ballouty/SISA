"""
Qt CRUD dialog for the academic hierarchy.

Tabs :
  1. Années / Semestres
  2. Filières
  3. Modules            (existing — also lets you set semestre_id)
  4. Sous-modules
  5. Filière ↔ Module
  6. Enseignants
  7. Enseignement       (filière + sous-module → enseignant)

Open from the menu : "Édition → Gérer l'arborescence académique…"
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import TYPE_CHECKING, Optional

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import (
    QComboBox, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout,
    QHeaderView, QLabel, QLineEdit, QListWidget, QListWidgetItem,
    QMainWindow, QMessageBox, QPushButton, QSpinBox, QTableWidget,
    QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget,
)

project_root = Path(__file__).parent.parent
if str(project_root) not in sys.path:
    sys.path.insert(0, str(project_root))

if TYPE_CHECKING:
    from data.database import Database


# ─────────────────────────── shared helpers ───────────────────────────

def _build_table(headers: list, parent=None) -> QTableWidget:
    t = QTableWidget(0, len(headers), parent)
    t.setHorizontalHeaderLabels(headers)
    t.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
    t.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
    t.setAlternatingRowColors(True)
    t.setStyleSheet(
        "QTableWidget { background:#1a1a1f; gridline-color:#2a2a2f; "
        " color:#cccccc; alternate-background-color:#1e1e23; }"
        "QHeaderView::section { background:#16161a; color:#9aa0a6; "
        " padding:4px; border:1px solid #2a2a2f; }"
    )
    t.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
    return t


def _fill_table(t: QTableWidget, rows: list, fields: list):
    t.setRowCount(0)
    for r in rows:
        idx = t.rowCount()
        t.insertRow(idx)
        for c, fld in enumerate(fields):
            val = r.get(fld) if isinstance(r, dict) else getattr(r, fld, "")
            t.setItem(idx, c, QTableWidgetItem(str(val) if val is not None else ""))


# ─────────────────────────── Tabs ───────────────────────────

class _AnneesSemestresTab(QWidget):
    def __init__(self, db: "Database", parent=None):
        super().__init__(parent)
        self.db = db
        root = QHBoxLayout(self)
        root.setSpacing(12)

        # Années
        annees_box = QVBoxLayout()
        annees_box.addWidget(QLabel("Années"))
        self.tbl_annees = _build_table(["ID", "Label", "Début", "Fin"])
        self.tbl_annees.itemSelectionChanged.connect(self._reload_semestres)
        annees_box.addWidget(self.tbl_annees, 1)
        # Form
        form_a = QFormLayout()
        self.a_id = QLineEdit(); self.a_id.setPlaceholderText("2025-2026")
        self.a_label = QLineEdit(); self.a_label.setPlaceholderText("Année 2025-2026")
        self.a_start = QLineEdit(); self.a_start.setPlaceholderText("YYYY-MM-DD (optionnel)")
        self.a_end = QLineEdit();   self.a_end.setPlaceholderText("YYYY-MM-DD (optionnel)")
        form_a.addRow("ID :",     self.a_id)
        form_a.addRow("Label :",  self.a_label)
        form_a.addRow("Début :",  self.a_start)
        form_a.addRow("Fin :",    self.a_end)
        annees_box.addLayout(form_a)
        btn_add_a = QPushButton("➕ Ajouter / Mettre à jour")
        btn_add_a.clicked.connect(self._on_add_annee)
        annees_box.addWidget(btn_add_a)

        # Semestres
        semestres_box = QVBoxLayout()
        semestres_box.addWidget(QLabel("Semestres (de l'année sélectionnée)"))
        self.tbl_semestres = _build_table(["ID", "Année", "Label", "Num"])
        semestres_box.addWidget(self.tbl_semestres, 1)
        form_s = QFormLayout()
        self.s_id = QLineEdit(); self.s_id.setPlaceholderText("2025-S1")
        self.s_label = QLineEdit(); self.s_label.setPlaceholderText("Semestre 1")
        self.s_num = QSpinBox(); self.s_num.setMinimum(1); self.s_num.setMaximum(2)
        form_s.addRow("ID :",     self.s_id)
        form_s.addRow("Label :",  self.s_label)
        form_s.addRow("Num (1/2) :", self.s_num)
        semestres_box.addLayout(form_s)
        btn_add_s = QPushButton("➕ Ajouter sous l'année sélectionnée")
        btn_add_s.clicked.connect(self._on_add_semestre)
        semestres_box.addWidget(btn_add_s)

        root.addLayout(annees_box, 1)
        root.addLayout(semestres_box, 1)
        self.refresh()

    def refresh(self):
        rows = self.db.list_annees()
        _fill_table(self.tbl_annees, rows, ["annee_id", "label", "start_date", "end_date"])
        self._reload_semestres()

    def _selected_annee_id(self) -> Optional[str]:
        items = self.tbl_annees.selectedItems()
        if not items:
            return None
        return self.tbl_annees.item(items[0].row(), 0).text()

    def _reload_semestres(self):
        aid = self._selected_annee_id()
        rows = self.db.list_semestres(aid) if aid else []
        _fill_table(self.tbl_semestres, rows,
                    ["semestre_id", "annee_id", "label", "semestre_num"])

    def _on_add_annee(self):
        aid = self.a_id.text().strip()
        lbl = self.a_label.text().strip()
        if not aid or not lbl:
            return QMessageBox.warning(self, "Champs requis", "ID et Label requis.")
        self.db.add_annee(aid, lbl,
                           self.a_start.text().strip() or None,
                           self.a_end.text().strip() or None)
        self.refresh()

    def _on_add_semestre(self):
        aid = self._selected_annee_id()
        if not aid:
            return QMessageBox.warning(self, "Sélection",
                                        "Sélectionne une année d'abord.")
        sid = self.s_id.text().strip()
        lbl = self.s_label.text().strip()
        if not sid or not lbl:
            return QMessageBox.warning(self, "Champs requis", "ID et Label requis.")
        try:
            self.db.add_semestre(sid, aid, lbl, int(self.s_num.value()))
        except ValueError as e:
            return QMessageBox.warning(self, "Validation", str(e))
        self._reload_semestres()


class _SimpleListTab(QWidget):
    """Generic list + CRUD form (used for filieres / enseignants)."""

    def __init__(self, db: "Database", title: str, headers: list,
                 fields: list, list_fn, add_fn, parent=None):
        super().__init__(parent)
        self.db = db
        self._list_fn = list_fn
        self._add_fn = add_fn
        self._fields = fields

        root = QVBoxLayout(self)
        root.addWidget(QLabel(title))
        self.tbl = _build_table(headers)
        root.addWidget(self.tbl, 1)

        form = QFormLayout()
        self.edits = {}
        for f, lbl in zip(fields, headers):
            e = QLineEdit()
            self.edits[f] = e
            form.addRow(lbl + " :", e)
        root.addLayout(form)
        btn = QPushButton("➕ Ajouter / Mettre à jour")
        btn.clicked.connect(self._on_add)
        root.addWidget(btn)
        self.refresh()

    def refresh(self):
        rows = self._list_fn()
        _fill_table(self.tbl, rows, self._fields)

    def _on_add(self):
        kwargs = {f: self.edits[f].text().strip() for f in self._fields}
        primary = kwargs.get(self._fields[0])
        secondary = kwargs.get(self._fields[1]) if len(self._fields) > 1 else None
        if not primary or not secondary:
            return QMessageBox.warning(self, "Champs requis",
                                        f"{self._fields[0]} et {self._fields[1]} requis.")
        try:
            self._add_fn(*[kwargs[f] or None for f in self._fields])
        except Exception as e:
            return QMessageBox.warning(self, "Erreur", str(e))
        self.refresh()


class _ModulesTab(QWidget):
    """
    CRUD for modules. Lets the admin create / update / delete modules
    that will then be filled with sous-modules in the next tab.
    """

    def __init__(self, db: "Database", parent=None):
        super().__init__(parent)
        self.db = db
        root = QVBoxLayout(self)
        root.addWidget(QLabel("Modules"))

        self.tbl = _build_table([
            "ID", "Nom", "Responsable module", "Semestre", "Total séances", "Description",
        ])
        self.tbl.itemSelectionChanged.connect(self._on_select)
        root.addWidget(self.tbl, 1)

        form = QFormLayout()
        self.f_id = QLineEdit(); self.f_id.setPlaceholderText("ACG (Achat & Contrôle)")
        self.f_name = QLineEdit(); self.f_name.setPlaceholderText("Achat et contrôle de gestion")
        # "Responsable module" — free text for now (kept for backward compat with
        # modules.instructor column). The DEDICATED relation is in the new
        # "Prof ↔ Module / Sous-module" tab.
        self.f_instructor = QLineEdit(); self.f_instructor.setPlaceholderText("nom du responsable (optionnel)")
        self.f_semestre = QComboBox()
        self.f_seances = QSpinBox(); self.f_seances.setMinimum(1); self.f_seances.setMaximum(99); self.f_seances.setValue(7)
        self.f_desc = QLineEdit(); self.f_desc.setPlaceholderText("optionnel")
        form.addRow("ID :",                  self.f_id)
        form.addRow("Nom :",                 self.f_name)
        form.addRow("Responsable module :",  self.f_instructor)
        form.addRow("Semestre :",            self.f_semestre)
        form.addRow("Total séances :",       self.f_seances)
        form.addRow("Description :",         self.f_desc)
        root.addLayout(form)

        btns = QHBoxLayout()
        b_add = QPushButton("➕ Ajouter / Mettre à jour")
        b_add.clicked.connect(self._on_add_or_update)
        b_del = QPushButton("🗑 Supprimer (sélection)")
        b_del.setStyleSheet(
            "QPushButton { background:#7a1c1c; color:#fff; "
            "border:1px solid #a02525; padding:4px 12px; border-radius:4px; }"
            "QPushButton:hover { background:#922222; }"
        )
        b_del.clicked.connect(self._on_delete)
        b_refresh = QPushButton("⟳ Rafraîchir")
        b_refresh.clicked.connect(self.refresh)
        btns.addWidget(b_add); btns.addWidget(b_del); btns.addWidget(b_refresh)
        btns.addStretch()
        root.addLayout(btns)
        self.refresh()

    def refresh(self):
        # Refresh semestre combo
        self.f_semestre.clear()
        self.f_semestre.addItem("(aucun)", userData=None)
        for s in self.db.list_semestres() or []:
            self.f_semestre.addItem(
                f"{s['label']} ({s['semestre_id']})",
                userData=s["semestre_id"],
            )
        # Refresh table
        rows = self.db.get_all_modules() or []
        _fill_table(self.tbl, rows, [
            "module_id", "module_name", "instructor",
            "semestre_id" if all("semestre_id" in r for r in rows) else "semester",
            "total_seances", "description",
        ])

    def _on_select(self):
        items = self.tbl.selectedItems()
        if not items:
            return
        row_idx = items[0].row()
        mid = self.tbl.item(row_idx, 0).text()
        m = self.db.get_module(mid) or {}
        self.f_id.setText(m.get("module_id", "") or "")
        self.f_name.setText(m.get("module_name", "") or "")
        self.f_instructor.setText(m.get("instructor", "") or "")
        # Find semestre_id directly via query (get_module doesn't expose it)
        try:
            conn = self.db._get_conn()
            row = conn.execute(
                "SELECT semestre_id FROM modules WHERE module_id=?", (mid,)
            ).fetchone()
            conn.close()
            sid = row[0] if row else None
        except Exception:
            sid = None
        for i in range(self.f_semestre.count()):
            if self.f_semestre.itemData(i) == sid:
                self.f_semestre.setCurrentIndex(i); break
        self.f_seances.setValue(int(m.get("total_seances", 7) or 7))
        self.f_desc.setText(m.get("description", "") or "")

    def _on_add_or_update(self):
        mid = self.f_id.text().strip()
        name = self.f_name.text().strip()
        if not mid or not name:
            return QMessageBox.warning(self, "Champs requis",
                                        "ID et Nom sont obligatoires.")
        if not __import__("re").match(r"^[A-Za-z0-9_\-]+$", mid):
            return QMessageBox.warning(
                self, "ID invalide",
                "Module ID accepte lettres, chiffres, _ et - uniquement.",
            )
        existing = self.db.get_module(mid)
        if existing:
            self.db.update_module(
                mid,
                module_name=name,
                instructor=self.f_instructor.text().strip() or None,
                semestre_id=self.f_semestre.currentData(),
                total_seances=int(self.f_seances.value()),
                description=self.f_desc.text().strip() or None,
            )
        else:
            self.db.add_module(
                module_id=mid,
                module_name=name,
                instructor=self.f_instructor.text().strip() or None,
                total_seances=int(self.f_seances.value()),
            )
            # add_module doesn't accept semestre/description in current sig
            self.db.update_module(
                mid,
                semestre_id=self.f_semestre.currentData(),
                description=self.f_desc.text().strip() or None,
            )
        self.refresh()

    def _on_delete(self):
        items = self.tbl.selectedItems()
        if not items:
            return
        mid = self.tbl.item(items[0].row(), 0).text()
        m = self.db.get_module(mid)
        if m is None:
            return
        n_sm = len(self.db.list_sous_modules(mid))
        confirm = QMessageBox.question(
            self, "Confirmation",
            f"Supprimer le module « {m['module_name']} » ({mid}) ?\n\n"
            f"{n_sm} sous-module(s) seront aussi supprimés.\n"
            "Les sessions historiques seront détachées (non supprimées).",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if confirm != QMessageBox.StandardButton.Yes:
            return
        self.db.delete_module(mid)
        self.refresh()


class _ModuleSousModuleTab(QWidget):
    """
    Module-centric sous-module manager (Q5).

    Pattern : pick a Module → see its sous-modules → add / delete.
    Replaces the old generic "Sous-modules" tab.
    """

    def __init__(self, db: "Database", parent=None):
        super().__init__(parent)
        self.db = db
        root = QVBoxLayout(self)

        # Header row : module picker
        head = QHBoxLayout()
        head.addWidget(QLabel("Module :"))
        self.combo = QComboBox()
        self.combo.currentIndexChanged.connect(self._reload_list)
        head.addWidget(self.combo, 1)
        self.refresh_btn = QPushButton("⟳ Rafraîchir")
        self.refresh_btn.clicked.connect(self.refresh)
        head.addWidget(self.refresh_btn)
        root.addLayout(head)

        # List of sous-modules in selected module
        root.addWidget(QLabel("Sous-modules de ce module :"))
        self.tbl = _build_table(["ID", "Nom", "# Séances", "Instructeur"])
        self.tbl.itemSelectionChanged.connect(self._on_select)
        root.addWidget(self.tbl, 1)

        # Add form
        root.addWidget(QLabel("➕ Ajouter / Mettre à jour un sous-module :"))
        form = QFormLayout()
        self.f_id = QLineEdit(); self.f_id.setPlaceholderText("CG-2026")
        self.f_name = QLineEdit(); self.f_name.setPlaceholderText("Contrôle de gestion 2026")
        self.f_seances = QSpinBox(); self.f_seances.setMinimum(1); self.f_seances.setMaximum(99); self.f_seances.setValue(7)
        self.f_instructeur = QComboBox()
        form.addRow("ID :",          self.f_id)
        form.addRow("Nom :",         self.f_name)
        form.addRow("Séances :",     self.f_seances)
        form.addRow("Instructeur :", self.f_instructeur)
        root.addLayout(form)

        btns = QHBoxLayout()
        b_add = QPushButton("➕ Ajouter / Mettre à jour")
        b_add.clicked.connect(self._on_add)
        b_del = QPushButton("🗑 Supprimer (sélection)")
        b_del.setStyleSheet(
            "QPushButton { background:#7a1c1c; color:#fff; "
            "border:1px solid #a02525; padding:4px 12px; border-radius:4px; }"
            "QPushButton:hover { background:#922222; }"
        )
        b_del.clicked.connect(self._on_delete)
        btns.addWidget(b_add); btns.addWidget(b_del)
        btns.addStretch()
        root.addLayout(btns)

        self.refresh()

    def refresh(self):
        self.combo.clear()
        for m in self.db.get_all_modules() or []:
            self.combo.addItem(
                f"{m['module_name']} ({m['module_id']})",
                userData=m["module_id"],
            )
        # Instructeur dropdown : all profs (no admin)
        self.f_instructeur.clear()
        self.f_instructeur.addItem("(aucun)", userData=None)
        for e in self.db.list_enseignants() or []:
            if (e.get("role") or "prof") == "admin":
                continue
            self.f_instructeur.addItem(
                f"{e.get('name','?')} ({e.get('enseignant_id','?')})",
                userData=e.get("enseignant_id"),
            )
        self._reload_list()
        # Adjust seances spinbox max to parent module's total_seances
        mid = self.combo.currentData()
        if mid:
            m = self.db.get_module(mid)
            if m and m.get("total_seances"):
                self.f_seances.setMaximum(int(m["total_seances"]))

    def _reload_list(self):
        mid = self.combo.currentData()
        rows = []
        if mid:
            sm_rows = self.db.list_sous_modules(mid) or []
            # join with instructeur name
            ens_by_id = {e["enseignant_id"]: e["name"]
                         for e in (self.db.list_enseignants() or [])}
            for sm in sm_rows:
                rows.append({
                    "sous_module_id": sm.get("sous_module_id"),
                    "name": sm.get("name"),
                    "seances_count": sm.get("seances_count"),
                    "instructeur": ens_by_id.get(sm.get("instructeur_id"), "—"),
                })
        _fill_table(self.tbl, rows,
                    ["sous_module_id", "name", "seances_count", "instructeur"])

    def _on_select(self):
        items = self.tbl.selectedItems()
        if not items:
            return
        sid = self.tbl.item(items[0].row(), 0).text()
        sm = self.db.get_sous_module(sid)
        if sm is None:
            return
        self.f_id.setText(sm.get("sous_module_id", "") or "")
        self.f_name.setText(sm.get("name", "") or "")
        self.f_seances.setValue(int(sm.get("seances_count", 1) or 1))
        # Select instructeur in combo
        target = sm.get("instructeur_id")
        for i in range(self.f_instructeur.count()):
            if self.f_instructeur.itemData(i) == target:
                self.f_instructeur.setCurrentIndex(i); break

    def _on_add(self):
        mid = self.combo.currentData()
        if not mid:
            return QMessageBox.warning(self, "Module",
                                        "Sélectionne un module d'abord.")
        sid = self.f_id.text().strip()
        name = self.f_name.text().strip()
        if not sid or not name:
            return QMessageBox.warning(self, "Champs requis",
                                        "ID et Nom sont obligatoires.")
        try:
            self.db.add_sous_module(
                sid, mid, name, int(self.f_seances.value()),
                instructeur_id=self.f_instructeur.currentData(),
            )
        except ValueError as e:
            # seances_count > parent module total_seances
            return QMessageBox.warning(self, "Contrainte séances", str(e))
        self._reload_list()

    def _on_delete(self):
        items = self.tbl.selectedItems()
        if not items:
            return
        sid = self.tbl.item(items[0].row(), 0).text()
        sm = self.db.get_sous_module(sid)
        if sm is None:
            return
        confirm = QMessageBox.question(
            self, "Confirmation",
            f"Supprimer le sous-module « {sm['name']} » ({sid}) ?\n\n"
            "Les sessions liées seront détachées (non supprimées).",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if confirm != QMessageBox.StandardButton.Yes:
            return
        self.db.delete_sous_module(sid)
        self._reload_list()


class _FiliereModuleTab(QWidget):
    def __init__(self, db: "Database", parent=None):
        super().__init__(parent)
        self.db = db
        root = QVBoxLayout(self)
        row = QHBoxLayout()
        row.addWidget(QLabel("Filière :"))
        self.combo = QComboBox()
        self.combo.currentIndexChanged.connect(self._refresh_modules)
        row.addWidget(self.combo, 1)
        self.refresh_btn = QPushButton("⟳ Rafraîchir")
        self.refresh_btn.clicked.connect(self.refresh)
        row.addWidget(self.refresh_btn)
        root.addLayout(row)

        # Two side-by-side lists : modules in filière | all modules (to add)
        body = QHBoxLayout()
        col1 = QVBoxLayout(); col1.addWidget(QLabel("Modules dans la filière"))
        self.lst_in = QListWidget(); col1.addWidget(self.lst_in, 1)
        col2 = QVBoxLayout(); col2.addWidget(QLabel("Modules disponibles"))
        self.lst_all = QListWidget(); col2.addWidget(self.lst_all, 1)
        body.addLayout(col1, 1); body.addLayout(col2, 1)
        root.addLayout(body, 1)

        btns = QHBoxLayout()
        b_add = QPushButton("◀ Ajouter à la filière")
        b_add.clicked.connect(self._on_add)
        b_rem = QPushButton("Retirer de la filière ▶")
        b_rem.clicked.connect(self._on_remove)
        btns.addWidget(b_add); btns.addWidget(b_rem)
        root.addLayout(btns)
        self.refresh()

    def refresh(self):
        self.combo.clear()
        for f in self.db.list_filieres() or []:
            self.combo.addItem(f"{f['name']} ({f['filiere_id']})", userData=f["filiere_id"])
        self._refresh_modules()

    def _refresh_modules(self):
        self.lst_in.clear(); self.lst_all.clear()
        fid = self.combo.currentData()
        if not fid:
            return
        in_modules = {m["module_id"] for m in self.db.get_filiere_modules(fid)}
        all_modules = self.db.get_all_modules() or []
        for m in all_modules:
            it = QListWidgetItem(f"{m['module_name']} ({m['module_id']})")
            it.setData(Qt.ItemDataRole.UserRole, m["module_id"])
            (self.lst_in if m["module_id"] in in_modules else self.lst_all).addItem(it)

    def _on_add(self):
        fid = self.combo.currentData()
        items = self.lst_all.selectedItems()
        if not fid or not items:
            return
        for it in items:
            self.db.link_filiere_module(fid, it.data(Qt.ItemDataRole.UserRole))
        self._refresh_modules()

    def _on_remove(self):
        fid = self.combo.currentData()
        items = self.lst_in.selectedItems()
        if not fid or not items:
            return
        for it in items:
            self.db.unlink_filiere_module(fid, it.data(Qt.ItemDataRole.UserRole))
        self._refresh_modules()


class _StudentsFiliereTab(QWidget):
    """
    Assign students to filières.

    Two side-by-side lists :
      LEFT  — students already in the selected filière
      RIGHT — students not yet assigned (or in another filière)

    Plus a "Set filière for selected" combo so you can move multiple students
    in one click.
    """

    def __init__(self, db: "Database", parent=None):
        super().__init__(parent)
        self.db = db
        root = QVBoxLayout(self)

        row = QHBoxLayout()
        row.addWidget(QLabel("Filière :"))
        self.combo = QComboBox()
        self.combo.currentIndexChanged.connect(self._refresh_lists)
        row.addWidget(self.combo, 1)
        self.refresh_btn = QPushButton("⟳ Rafraîchir")
        self.refresh_btn.clicked.connect(self.refresh)
        row.addWidget(self.refresh_btn)
        root.addLayout(row)

        body = QHBoxLayout()
        col_in = QVBoxLayout()
        col_in.addWidget(QLabel("Étudiants dans la filière sélectionnée"))
        self.lst_in = QListWidget()
        self.lst_in.setSelectionMode(QListWidget.SelectionMode.ExtendedSelection)
        col_in.addWidget(self.lst_in, 1)

        col_out = QVBoxLayout()
        col_out.addWidget(QLabel("Étudiants disponibles (autres / sans filière)"))
        self.lst_out = QListWidget()
        self.lst_out.setSelectionMode(QListWidget.SelectionMode.ExtendedSelection)
        col_out.addWidget(self.lst_out, 1)

        body.addLayout(col_in, 1)
        body.addLayout(col_out, 1)
        root.addLayout(body, 1)

        # Action buttons
        btns = QHBoxLayout()
        b_assign = QPushButton("◀ Assigner à la filière")
        b_assign.clicked.connect(self._on_assign)
        b_remove = QPushButton("Retirer de la filière ▶")
        b_remove.clicked.connect(self._on_remove)
        btns.addWidget(b_assign); btns.addWidget(b_remove)
        btns.addStretch()
        root.addLayout(btns)

        self.refresh()

    def refresh(self):
        self.combo.clear()
        for f in self.db.list_filieres() or []:
            self.combo.addItem(
                f"{f['name']} ({f['filiere_id']})", userData=f["filiere_id"]
            )
        self._refresh_lists()

    def _refresh_lists(self):
        self.lst_in.clear(); self.lst_out.clear()
        fid = self.combo.currentData()
        # Pull all students once
        try:
            conn = self.db._get_conn()
            try:
                rows = conn.execute(
                    "SELECT nom, filiere_id FROM students ORDER BY nom"
                ).fetchall()
            finally:
                conn.close()
        except Exception:
            rows = []
        for r in rows:
            name = r[0] if not isinstance(r, dict) else r["nom"]
            cur_fid = r[1] if not isinstance(r, dict) else r.get("filiere_id")
            label = f"{name}"
            if cur_fid and cur_fid != fid:
                label += f"   (dans {cur_fid})"
            elif not cur_fid:
                label += "   (—)"
            it = QListWidgetItem(label)
            it.setData(Qt.ItemDataRole.UserRole, name)
            (self.lst_in if cur_fid == fid else self.lst_out).addItem(it)

    def _on_assign(self):
        fid = self.combo.currentData()
        if not fid:
            return QMessageBox.warning(self, "Filière", "Sélectionne une filière d'abord.")
        items = self.lst_out.selectedItems()
        if not items:
            return
        for it in items:
            name = it.data(Qt.ItemDataRole.UserRole)
            self.db.set_student_filiere(name, fid)
        self._refresh_lists()

    def _on_remove(self):
        items = self.lst_in.selectedItems()
        if not items:
            return
        for it in items:
            name = it.data(Qt.ItemDataRole.UserRole)
            self.db.set_student_filiere(name, None)
        self._refresh_lists()


class _EnseignementTab(QWidget):
    def __init__(self, db: "Database", parent=None):
        super().__init__(parent)
        self.db = db
        root = QVBoxLayout(self)
        row = QHBoxLayout()
        row.addWidget(QLabel("Filière :"))
        self.combo_filiere = QComboBox()
        self.combo_filiere.currentIndexChanged.connect(self._refresh_table)
        row.addWidget(self.combo_filiere, 1)
        self.refresh_btn = QPushButton("⟳ Rafraîchir")
        self.refresh_btn.clicked.connect(self.refresh)
        row.addWidget(self.refresh_btn)
        root.addLayout(row)

        self.tbl = _build_table(
            ["ID", "Enseignant", "Sous-module", "Module"]
        )
        root.addWidget(self.tbl, 1)

        # Form
        form = QFormLayout()
        self.combo_sm = QComboBox()
        self.combo_ens = QComboBox()
        form.addRow("Sous-module :", self.combo_sm)
        form.addRow("Enseignant :",  self.combo_ens)
        root.addLayout(form)

        btns = QHBoxLayout()
        b_assign = QPushButton("➕ Affecter")
        b_assign.clicked.connect(self._on_assign)
        b_un = QPushButton("✗ Retirer (sélection)")
        b_un.clicked.connect(self._on_unassign)
        btns.addWidget(b_assign); btns.addWidget(b_un)
        root.addLayout(btns)
        self.refresh()

    def refresh(self):
        self.combo_filiere.clear()
        for f in self.db.list_filieres() or []:
            self.combo_filiere.addItem(
                f"{f['name']} ({f['filiere_id']})", userData=f["filiere_id"]
            )
        self.combo_sm.clear()
        for sm in self.db.list_sous_modules() or []:
            self.combo_sm.addItem(
                f"{sm['name']}  [{sm['module_id']}]",
                userData=sm["sous_module_id"],
            )
        self.combo_ens.clear()
        for e in self.db.list_enseignants() or []:
            self.combo_ens.addItem(
                f"{e['name']} ({e['enseignant_id']})",
                userData=e["enseignant_id"],
            )
        self._refresh_table()

    def _refresh_table(self):
        fid = self.combo_filiere.currentData()
        rows = self.db.list_enseignement(fid) if fid else []
        # Map keys to nicely named cells
        nice = []
        for r in rows:
            nice.append({
                "id":            r.get("id"),
                "enseignant":    f"{r.get('enseignant_name')} ({r.get('enseignant_id')})",
                "sous_module":   f"{r.get('sous_module_name')} [{r.get('sous_module_id')}]",
                "module":        r.get("module_id"),
            })
        _fill_table(self.tbl, nice,
                    ["id", "enseignant", "sous_module", "module"])

    def _on_assign(self):
        fid = self.combo_filiere.currentData()
        smid = self.combo_sm.currentData()
        eid = self.combo_ens.currentData()
        if not fid or not smid or not eid:
            return QMessageBox.warning(self, "Sélection",
                                        "Filière, sous-module et enseignant requis.")
        self.db.assign_enseignement(eid, fid, smid)
        self._refresh_table()

    def _on_unassign(self):
        items = self.tbl.selectedItems()
        if not items:
            return
        # We need filiere_id + sous_module_id; pull them from underlying data.
        # Easiest : delete by id via raw query.
        row_idx = items[0].row()
        # The id is in column 0
        row_id = self.tbl.item(row_idx, 0).text()
        if not row_id:
            return
        try:
            conn = self.db._get_conn()
            conn.execute("DELETE FROM enseignement WHERE id=?", (row_id,))
            conn.commit()
            conn.close()
        except Exception as e:
            return QMessageBox.warning(self, "DB", f"Delete failed: {e}")
        self._refresh_table()


class _ProfRelationsTab(QWidget):
    """
    Prof ↔ Module / Sous-module : tableau unifié de 2 relations distinctes
    (un même prof peut apparaître dans les deux) :
      • Responsables de modules   : (prof, module)
      • Enseignants de sous-modules : (prof, filière, sous-module)
    """

    def __init__(self, db: "Database", parent=None):
        super().__init__(parent)
        self.db = db
        root = QVBoxLayout(self)
        title = QLabel(
            "<b>Prof ↔ Module / Sous-module</b> — un prof peut être responsable d'un "
            "module ET enseignant d'un sous-module (du même module ou d'un autre)."
        )
        title.setTextFormat(Qt.TextFormat.RichText)
        title.setWordWrap(True)
        title.setStyleSheet("color:#9aa0a6; font-size:11px; padding:4px 0;")
        root.addWidget(title)

        # ── Section 1 : Responsables de modules ──
        h1 = QHBoxLayout()
        h1.addWidget(QLabel("<b>Responsables de modules</b>"))
        h1.addStretch()
        self.refresh1_btn = QPushButton("⟳ Rafraîchir")
        self.refresh1_btn.clicked.connect(self.refresh)
        h1.addWidget(self.refresh1_btn)
        root.addLayout(h1)

        self.tbl_resp = _build_table(["Module", "Enseignant"])
        root.addWidget(self.tbl_resp, 1)

        form1 = QFormLayout()
        self.combo_mod = QComboBox()
        self.combo_ens_resp = QComboBox()
        form1.addRow("Module :",     self.combo_mod)
        form1.addRow("Enseignant :", self.combo_ens_resp)
        root.addLayout(form1)

        actions1 = QHBoxLayout()
        b_assign_resp = QPushButton("➕ Désigner responsable")
        b_assign_resp.clicked.connect(self._on_assign_resp)
        b_un_resp = QPushButton("✗ Retirer (sélection)")
        b_un_resp.clicked.connect(self._on_unassign_resp)
        actions1.addWidget(b_assign_resp); actions1.addWidget(b_un_resp); actions1.addStretch()
        root.addLayout(actions1)

        # ── Section 2 : Enseignants de sous-modules ──
        h2 = QHBoxLayout()
        h2.addWidget(QLabel("<b>Enseignants de sous-modules</b>"))
        h2.addStretch()
        root.addLayout(h2)
        sub = QLabel(
            "Affectation par <i>filière</i> + sous-module. "
            "Un prof peut enseigner le même sous-module dans plusieurs filières."
        )
        sub.setTextFormat(Qt.TextFormat.RichText)
        sub.setStyleSheet("color:#9aa0a6; font-size:11px;")
        root.addWidget(sub)

        self.tbl_ens = _build_table(["Filière", "Module", "Sous-module", "Enseignant"])
        root.addWidget(self.tbl_ens, 1)

        form2 = QFormLayout()
        self.combo_fil = QComboBox()
        self.combo_sm = QComboBox()
        self.combo_ens = QComboBox()
        form2.addRow("Filière :",     self.combo_fil)
        form2.addRow("Sous-module :", self.combo_sm)
        form2.addRow("Enseignant :",  self.combo_ens)
        root.addLayout(form2)

        actions2 = QHBoxLayout()
        b_assign_ens = QPushButton("➕ Affecter enseignant")
        b_assign_ens.clicked.connect(self._on_assign_ens)
        b_un_ens = QPushButton("✗ Retirer (sélection)")
        b_un_ens.clicked.connect(self._on_unassign_ens)
        actions2.addWidget(b_assign_ens); actions2.addWidget(b_un_ens); actions2.addStretch()
        root.addLayout(actions2)

        self.refresh()

    def refresh(self):
        # Combos
        self.combo_mod.clear()
        for m in self.db.get_all_modules() or []:
            self.combo_mod.addItem(
                f"{m['module_name']} ({m['module_id']})", userData=m["module_id"]
            )
        self.combo_fil.clear()
        for f in self.db.list_filieres() or []:
            self.combo_fil.addItem(
                f"{f['name']} ({f['filiere_id']})", userData=f["filiere_id"]
            )
        self.combo_sm.clear()
        for sm in self.db.list_sous_modules() or []:
            self.combo_sm.addItem(
                f"{sm.get('name')} [{sm.get('module_id')}]",
                userData=sm.get("sous_module_id"),
            )
        self.combo_ens_resp.clear()
        self.combo_ens.clear()
        for e in self.db.list_enseignants() or []:
            if (e.get("role") or "prof") == "admin":
                continue
            label = f"{e.get('name')} ({e.get('enseignant_id')})"
            self.combo_ens_resp.addItem(label, userData=e["enseignant_id"])
            self.combo_ens.addItem(label, userData=e["enseignant_id"])

        # Tables
        resp_rows = []
        for r in (self.db.list_responsable_module() or []):
            resp_rows.append({
                "module": f"{r.get('module_name','?')} ({r.get('module_id','?')})",
                "enseignant": f"{r.get('enseignant_name','?')} ({r.get('enseignant_id','?')})",
                "_eid": r.get("enseignant_id"),
                "_mid": r.get("module_id"),
            })
        _fill_table(self.tbl_resp, resp_rows, ["module", "enseignant"])
        # Stash IDs on the table items for delete
        for i, r in enumerate(resp_rows):
            it = self.tbl_resp.item(i, 0)
            if it is not None:
                it.setData(Qt.ItemDataRole.UserRole, (r["_eid"], r["_mid"]))

        ens_rows = []
        for e in (self.db.list_enseignement() or []):
            ens_rows.append({
                "filiere":     e.get("filiere_id"),
                "module":      e.get("module_id"),
                "sous_module": f"{e.get('sous_module_name','?')} ({e.get('sous_module_id','?')})",
                "enseignant":  f"{e.get('enseignant_name','?')} ({e.get('enseignant_id','?')})",
                "_eid":        e.get("enseignant_id"),
                "_fid":        e.get("filiere_id"),
                "_smid":       e.get("sous_module_id"),
            })
        _fill_table(self.tbl_ens, ens_rows,
                    ["filiere", "module", "sous_module", "enseignant"])
        for i, r in enumerate(ens_rows):
            it = self.tbl_ens.item(i, 0)
            if it is not None:
                it.setData(Qt.ItemDataRole.UserRole, (r["_eid"], r["_fid"], r["_smid"]))

    # ── Responsables actions ──
    def _on_assign_resp(self):
        mid = self.combo_mod.currentData()
        eid = self.combo_ens_resp.currentData()
        if not mid or not eid:
            return QMessageBox.warning(self, "Sélection",
                                        "Module + Enseignant requis.")
        self.db.assign_responsable_module(eid, mid)
        self.refresh()

    def _on_unassign_resp(self):
        items = self.tbl_resp.selectedItems()
        if not items:
            return
        data = self.tbl_resp.item(items[0].row(), 0).data(Qt.ItemDataRole.UserRole)
        if not data:
            return
        eid, mid = data
        self.db.unassign_responsable_module(eid, mid)
        self.refresh()

    # ── Enseignants actions ──
    def _on_assign_ens(self):
        fid = self.combo_fil.currentData()
        smid = self.combo_sm.currentData()
        eid = self.combo_ens.currentData()
        if not fid or not smid or not eid:
            return QMessageBox.warning(self, "Sélection",
                                        "Filière + Sous-module + Enseignant requis.")
        self.db.assign_enseignement(eid, fid, smid)
        self.refresh()

    def _on_unassign_ens(self):
        items = self.tbl_ens.selectedItems()
        if not items:
            return
        data = self.tbl_ens.item(items[0].row(), 0).data(Qt.ItemDataRole.UserRole)
        if not data:
            return
        eid, fid, smid = data
        self.db.unassign_enseignement(fid, smid)
        self.refresh()


# ─────────────────────────── Window ───────────────────────────

class HierarchyManagerWindow(QMainWindow):
    """Standalone manager — open from any window's Édition menu."""

    def __init__(self, db: "Database", parent=None):
        super().__init__(parent)
        self.setWindowTitle("Gestion de l'arborescence académique")
        self.resize(1100, 720)

        tabs = QTabWidget()
        tabs.addTab(_AnneesSemestresTab(db), "Années / Semestres")
        tabs.addTab(_SimpleListTab(
            db,
            "Filières",
            ["ID", "Nom", "Description"],
            ["filiere_id", "name", "description"],
            db.list_filieres, db.add_filiere,
        ), "Filières")
        tabs.addTab(_ModulesTab(db), "Modules")
        tabs.addTab(_ModuleSousModuleTab(db), "Module ↔ Sous-modules")
        tabs.addTab(_FiliereModuleTab(db), "Filière ↔ Module")
        tabs.addTab(_StudentsFiliereTab(db), "Étudiants ↔ Filière")
        tabs.addTab(_SimpleListTab(
            db,
            "Enseignants",
            ["ID", "Nom", "Email"],
            ["enseignant_id", "name", "email"],
            db.list_enseignants, db.add_enseignant,
        ), "Enseignants")
        tabs.addTab(_ProfRelationsTab(db), "Prof ↔ Module / Sous-module")

        self.setCentralWidget(tabs)
        self.statusBar().showMessage(
            "ANNÉE → SEMESTRE → MODULE → SOUS_MODULE   ·   "
            "FILIÈRE ↔ MODULE   ·   ENSEIGNEMENT(filière, sous-module, enseignant)"
        )


def open_hierarchy_manager(db: "Database", parent=None) -> HierarchyManagerWindow:
    win = HierarchyManagerWindow(db, parent=parent)
    win.show()
    return win
