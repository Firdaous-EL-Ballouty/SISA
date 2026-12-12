"""
Administration window (Option 6 of run_system).

Two tabs :
  1. 👥 Enseignants            — list profs + add + reset password
                                  (reuses `_AdminConsoleDialog` from
                                  qt_validation_ui as a tab widget)
  2. 🏫 Arborescence académique — full hierarchy editor
                                  (embeds `HierarchyManagerWindow.centralWidget()`)

Authentication :
  Before any UI is built, a modal admin login dialog is shown. Only accounts
  with role == "admin" pass. On failure or cancel, `auth_failed` is True and
  the window has no UI — open_admin_window() detects this and prints a polite
  cancel message instead of showing the empty window.
"""

from __future__ import annotations

from typing import Optional, TYPE_CHECKING

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import (
    QDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QMainWindow,
    QMessageBox, QPushButton, QStatusBar, QTabWidget, QVBoxLayout, QWidget,
)

import sys
from pathlib import Path
project_root = Path(__file__).parent.parent
if str(project_root) not in sys.path:
    sys.path.insert(0, str(project_root))

if TYPE_CHECKING:
    from data.database import Database


# ─────────────────────────── Admin login ────────────────────────────

class _AdminLoginDialog(QDialog):
    """
    Admin login dialog. Verifies (name, password) against the DB and the
    row's role must be 'admin'.
    """

    def __init__(self, db, parent=None):
        super().__init__(parent)
        self.db = db
        self.authenticated_row = None
        self.setWindowTitle("Console Administration — Connexion")
        self.setFixedSize(440, 220)

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 20, 20, 20)
        root.setSpacing(10)

        title = QLabel("Connexion administrateur")
        f = QFont(); f.setPointSize(13); f.setBold(True)
        title.setFont(f); title.setStyleSheet("color:#e6e6e6;")
        root.addWidget(title)

        sub = QLabel("Réservé aux comptes ayant le rôle administrateur.")
        sub.setStyleSheet("color:#9aa0a6; font-size:11px;")
        root.addWidget(sub)

        form = QFormLayout()
        self.name_edit = QLineEdit()
        self.name_edit.setPlaceholderText("admin")
        self.pw_edit = QLineEdit()
        self.pw_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.pw_edit.setPlaceholderText("Mot de passe")
        form.addRow("Nom :",          self.name_edit)
        form.addRow("Mot de passe :", self.pw_edit)
        root.addLayout(form)

        self.error_lbl = QLabel("")
        self.error_lbl.setStyleSheet("color:#ff453a; font-size:11px;")
        root.addWidget(self.error_lbl)

        btn_row = QHBoxLayout()
        cancel_btn = QPushButton("Annuler")
        cancel_btn.clicked.connect(self.reject)
        self.login_btn = QPushButton("Connexion")
        self.login_btn.setDefault(True)
        self.login_btn.clicked.connect(self._on_login)
        btn_row.addStretch()
        btn_row.addWidget(cancel_btn)
        btn_row.addWidget(self.login_btn)
        root.addLayout(btn_row)

        self.name_edit.returnPressed.connect(self._on_login)
        self.pw_edit.returnPressed.connect(self._on_login)

    def _on_login(self):
        name = self.name_edit.text().strip()
        pw = self.pw_edit.text()
        if not name:
            self.error_lbl.setText("Nom requis.")
            return
        if not self.db.find_enseignant(name):
            self.error_lbl.setText("Ce nom n'existe pas dans la base.")
            return
        row = self.db.verify_enseignant_password(name, pw)
        if not row:
            self.error_lbl.setText("Mot de passe incorrect.")
            return
        if row.get("role") != "admin":
            self.error_lbl.setText(
                "Ce compte n'a pas les droits administrateur."
            )
            return
        self.authenticated_row = row
        self.accept()


# ─────────────────────────── Tab widgets ────────────────────────────

class _EnseignantsTabWidget(QWidget):
    """
    Enseignants tab. Same behaviour as `_AdminConsoleDialog` from
    qt_validation_ui (list profs, ➕ Ajouter, 🔑 Réinitialiser mdp), but
    embedded inline as a QWidget instead of a popup dialog.
    """

    def __init__(self, db, parent=None):
        super().__init__(parent)
        self.db = db

        from PyQt6.QtWidgets import QListWidget
        from PyQt6.QtWidgets import QInputDialog

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(10)
        root.addWidget(QLabel("<b>Comptes enseignants</b>"))

        self.list = QListWidget()
        root.addWidget(self.list, 1)

        row = QHBoxLayout()
        self.add_btn = QPushButton("➕ Ajouter un prof…")
        self.add_btn.clicked.connect(self._on_add)
        self.reset_btn = QPushButton("🔑 Réinitialiser mdp (sélection)")
        self.reset_btn.clicked.connect(self._on_reset_pw)
        self.delete_btn = QPushButton("🗑 Supprimer (sélection)")
        self.delete_btn.setStyleSheet(
            "QPushButton { background:#7a1c1c; color:#fff; "
            "border:1px solid #a02525; padding:4px 12px; border-radius:4px; }"
            "QPushButton:hover { background:#922222; }"
        )
        self.delete_btn.clicked.connect(self._on_delete)
        self.refresh_btn = QPushButton("⟳ Rafraîchir")
        self.refresh_btn.clicked.connect(self.refresh)
        row.addWidget(self.add_btn)
        row.addWidget(self.reset_btn)
        row.addWidget(self.delete_btn)
        row.addWidget(self.refresh_btn)
        row.addStretch()
        root.addLayout(row)

        self.refresh()

    def refresh(self):
        self.list.clear()
        rows = self.db.list_enseignants() or []
        for r in rows:
            label = f"{r.get('name','?')}   ({r.get('enseignant_id','?')})"
            if r.get("role") == "admin":
                label += "   [admin]"
            self.list.addItem(label)
        for i, r in enumerate(rows):
            it = self.list.item(i)
            if it is not None:
                it.setData(Qt.ItemDataRole.UserRole, r)

    def _on_add(self):
        # Reuse the existing add-prof dialog from qt_validation_ui
        from ui.qt_validation_ui import _AdminAddProfDialog
        dlg = _AdminAddProfDialog(self.db, parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.refresh()

    def _on_reset_pw(self):
        from PyQt6.QtWidgets import QInputDialog, QLineEdit
        items = self.list.selectedItems()
        if not items:
            QMessageBox.information(self, "Sélection", "Sélectionne un compte.")
            return
        row = items[0].data(Qt.ItemDataRole.UserRole)
        if row is None:
            return

        # Special rule : changing an admin's password requires the CURRENT
        # admin password first (re-authentication safety).
        if (row.get("role") or "prof") == "admin":
            old_pw, ok = QInputDialog.getText(
                self, "Authentification requise",
                f"Mot de passe ACTUEL de l'administrateur "
                f"({row.get('name','admin')}) :",
                echo=QLineEdit.EchoMode.Password,
            )
            if not ok:
                return
            if not old_pw:
                QMessageBox.warning(self, "Mot de passe",
                                     "Mot de passe actuel requis.")
                return
            if self.db.verify_enseignant_password(row["enseignant_id"], old_pw) is None:
                QMessageBox.critical(self, "Refusé",
                                      "Mot de passe actuel incorrect.")
                return

        new_pw, ok = QInputDialog.getText(
            self, "Nouveau mot de passe",
            f"Nouveau mot de passe pour {row.get('name')} :",
            echo=QLineEdit.EchoMode.Password,
        )
        if not ok or not new_pw:
            return
        self.db.set_enseignant_password(row["enseignant_id"], new_pw)
        QMessageBox.information(self, "OK", "Mot de passe mis à jour.")

    def _on_delete(self):
        items = self.list.selectedItems()
        if not items:
            QMessageBox.information(self, "Sélection", "Sélectionne un compte.")
            return
        row = items[0].data(Qt.ItemDataRole.UserRole)
        if row is None:
            return

        # Safety : refuse to delete the admin account, period.
        if (row.get("role") or "prof") == "admin":
            QMessageBox.warning(
                self, "Suppression refusée",
                "Impossible de supprimer un compte administrateur."
            )
            return

        confirm = QMessageBox.question(
            self, "Confirmation",
            f"Supprimer définitivement « {row.get('name')} » "
            f"(ID : {row.get('enseignant_id')}) ?\n\n"
            "Toutes les lignes ENSEIGNEMENT liées seront aussi supprimées.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if confirm != QMessageBox.StandardButton.Yes:
            return
        ok = self.db.delete_enseignant(row["enseignant_id"])
        if not ok:
            QMessageBox.critical(self, "Erreur", "Suppression échouée.")
            return
        self.refresh()


# ─────────────────────────── Main window ────────────────────────────

class AdminManagementWindow(QMainWindow):
    """
    Administration console — only opens if the admin login succeeds.
    Two tabs : 👥 Enseignants, 🏫 Arborescence académique.
    """

    def __init__(self, db, parent=None):
        super().__init__(parent)
        self.db = db
        self.auth_failed = False

        # Authenticate FIRST. Don't build any UI until admin auth passes.
        login = _AdminLoginDialog(db, parent=parent)
        if login.exec() != QDialog.DialogCode.Accepted:
            self.auth_failed = True
            return
        if not login.authenticated_row or login.authenticated_row.get("role") != "admin":
            self.auth_failed = True
            return
        self.admin_name = (login.authenticated_row.get("name")
                            or login.authenticated_row.get("enseignant_id"))

        # ─── Build UI only on success ─────────────────────────────────
        self.setWindowTitle("Console Administration")
        self.resize(1100, 750)

        # Apply global stylesheet if present (matches the look of other windows)
        try:
            from config.concentration_settings import QT_STYLESHEET_PATH
            if QT_STYLESHEET_PATH.exists():
                self.setStyleSheet(
                    QT_STYLESHEET_PATH.read_text(encoding="utf-8")
                )
        except Exception:
            pass

        tabs = QTabWidget()

        # Tab 1 — Enseignants (embedded version of _AdminConsoleDialog)
        self.tab_enseignants = _EnseignantsTabWidget(db, parent=self)
        tabs.addTab(self.tab_enseignants, "👥 Enseignants")

        # Tab 2 — Hierarchy editor (embed central widget of HierarchyManagerWindow)
        from ui.qt_hierarchy_manager import HierarchyManagerWindow
        self._hier_win = HierarchyManagerWindow(db, parent=self)
        hier_central = self._hier_win.centralWidget()
        if hier_central is not None:
            hier_central.setParent(None)         # detach
            tabs.addTab(hier_central, "🏫 Arborescence académique")
        else:
            # Defensive : if extraction failed for some reason, fall back to
            # showing the manager as a placeholder QWidget.
            placeholder = QLabel("(Échec de chargement de l'arborescence)")
            placeholder.setAlignment(Qt.AlignmentFlag.AlignCenter)
            tabs.addTab(placeholder, "🏫 Arborescence académique")

        self.setCentralWidget(tabs)

        sb = QStatusBar()
        self.setStatusBar(sb)
        sb.showMessage(
            f"Connecté en tant que : {self.admin_name}   ·   "
            "Comptes enseignants + arborescence académique"
        )


# ─────────────────────────── Helper ────────────────────────────

def open_admin_window(db, parent=None) -> Optional[AdminManagementWindow]:
    """
    Instantiate the admin window. If admin login fails or is cancelled,
    returns None and prints a polite cancel message — caller does not need
    to deal with the failed-auth case.
    """
    win = AdminManagementWindow(db, parent=parent)
    if win.auth_failed:
        print("👋 Accès admin annulé.")
        return None
    win.show()
    return win
