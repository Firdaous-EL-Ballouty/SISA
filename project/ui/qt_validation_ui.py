"""
Qt Validation UI — gated by professor identity.

Two tabs (visages inconnus + anomalies). Every assign/validate/reject/comment
action is recorded with the professor's name (from `validator_name` passed in
or prompted at open time) so the audit trail is accurate.

Open from CLI / menu :
    python -m ui.qt_validation_ui                # prompts for prof name
    open_validation_window(db, session_id, prof_name="M.Chater")
"""

from __future__ import annotations

import sqlite3
from datetime import datetime
from pathlib import Path
from typing import List, Optional, TYPE_CHECKING

from PyQt6.QtCore import Qt, QSize
from PyQt6.QtGui import QFont, QIcon, QPixmap
from PyQt6.QtWidgets import (
    QDialog, QHBoxLayout, QHeaderView, QInputDialog, QLabel, QListWidget,
    QListWidgetItem, QMainWindow, QMessageBox, QPushButton, QTableWidget,
    QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget,
)

import sys
project_root = Path(__file__).parent.parent
if str(project_root) not in sys.path:
    sys.path.insert(0, str(project_root))

if TYPE_CHECKING:
    from data.database import Database


_STATUS_COLOR = {
    "Validée":         "#37c759",
    "Validated":       "#37c759",
    "Rejetée":         "#ff453a",
    "Rejected":        "#ff453a",
    "En attente":      "#ffcc33",
    "Pending":         "#ffcc33",
    "Présent confirmé": "#37c759",
    "Absence confirmée": "#ff453a",
}


# ─────────────────────────── Unknown faces tab ───────────────────────────

class UnknownFacesPanel(QWidget):
    """Thumbnail grid of unknown face crops + action toolbar.

    Visibility (Q5) — restricted to sessions whose `sous_module_id` is in the
    list returned by `db.get_sous_modules_taught_by(validator_id)` when
    `restrict_to_taught=True`.
    """

    def __init__(self, db: "Database", validator_name: str = "Qt UI",
                 validator_id: Optional[str] = None,
                 restrict_to_taught: bool = False,
                 parent=None):
        super().__init__(parent)
        self.db = db
        self.validator_name = validator_name
        self.validator_id = validator_id
        self.restrict_to_taught = restrict_to_taught
        self._build()
        self.refresh()

    def _build(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(8, 8, 8, 8)
        root.setSpacing(6)

        header = QHBoxLayout()
        title = QLabel("Visages inconnus détectés")
        title.setStyleSheet("color:#e6e6e6; font-size:14px; font-weight:600;")
        self.count_lbl = QLabel("(0)")
        self.count_lbl.setStyleSheet("color:#9aa0a6;")
        header.addWidget(title)
        header.addWidget(self.count_lbl)
        header.addStretch()
        self.refresh_btn = QPushButton("⟳ Rafraîchir")
        self.refresh_btn.clicked.connect(self.refresh)
        header.addWidget(self.refresh_btn)
        root.addLayout(header)

        # List with icon mode for thumbnail grid
        self.list = QListWidget()
        self.list.setViewMode(QListWidget.ViewMode.IconMode)
        self.list.setIconSize(QSize(160, 160))
        self.list.setGridSize(QSize(180, 220))
        self.list.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.list.setMovement(QListWidget.Movement.Static)
        self.list.setStyleSheet(
            "QListWidget { background:#1a1a1f; border:1px solid #2a2a2f; }"
            "QListWidget::item { color:#cccccc; }"
            "QListWidget::item:selected { background:#2c5fa8; }"
        )
        root.addWidget(self.list, 1)

        # Action bar
        actions = QHBoxLayout()
        self.assign_btn = QPushButton("👤 Assigner à un étudiant")
        self.assign_btn.clicked.connect(self._assign)
        self.dismiss_btn = QPushButton("✗ Rejeter")
        self.dismiss_btn.clicked.connect(self._dismiss)
        self.show_path_btn = QPushButton("📂 Chemin")
        self.show_path_btn.clicked.connect(self._show_path)
        actions.addWidget(self.assign_btn)
        actions.addWidget(self.dismiss_btn)
        actions.addStretch()
        actions.addWidget(self.show_path_btn)
        root.addLayout(actions)

    # ---------------- data ----------------

    def refresh(self):
        try:
            faces = self.db.get_unknown_faces(pending_only=True) or []
        except Exception as e:
            QMessageBox.warning(self, "DB", f"Could not list unknown faces: {e}")
            faces = []

        # Visibility (Q5)
        if self.restrict_to_taught and self.validator_id:
            try:
                taught = set(self.db.get_sous_modules_taught_by(self.validator_id))
                allowed_sids = set()
                conn = self.db._get_conn()
                try:
                    for sid in {f.get("session_id") for f in faces if f.get("session_id")}:
                        row = conn.execute(
                            "SELECT sous_module_id FROM sessions WHERE session_id=?",
                            (sid,)
                        ).fetchone()
                        if row and row[0] in taught:
                            allowed_sids.add(sid)
                finally:
                    conn.close()
                faces = [f for f in faces if f.get("session_id") in allowed_sids]
            except Exception:
                pass

        self.list.clear()
        for f in faces:
            label = (
                f"#{f.get('id', '?')}\n"
                f"{f.get('detection_time', '')}\n"
                f"conf={float(f.get('confidence', 0)):.2f}"
            )
            item = QListWidgetItem(label)
            path = f.get("image_path", "")
            if path and Path(path).exists():
                pix = QPixmap(str(path)).scaled(
                    160, 160,
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
                item.setIcon(QIcon(pix))
            item.setData(Qt.ItemDataRole.UserRole, f)
            self.list.addItem(item)

        self.count_lbl.setText(f"({len(faces)})")

    # ---------------- actions ----------------

    def _selected_face(self) -> Optional[dict]:
        items = self.list.selectedItems()
        if not items:
            return None
        return items[0].data(Qt.ItemDataRole.UserRole)

    def _assign(self):
        face = self._selected_face()
        if face is None:
            return QMessageBox.information(self, "Sélection", "Sélectionne d'abord un visage.")
        # Get student list
        try:
            conn = self.db._get_conn()
            students = [r[0] for r in conn.execute(
                "SELECT nom FROM students ORDER BY nom").fetchall()]
            conn.close()
        except Exception as e:
            return QMessageBox.warning(self, "DB", f"Could not list students: {e}")

        if not students:
            return QMessageBox.warning(
                self, "Étudiants",
                "Aucun étudiant en base. Ajoute d'abord les étudiants dans data/known_faces/."
            )

        name, ok = QInputDialog.getItem(
            self, "Assigner", "Étudiant :", students, 0, editable=False
        )
        if not ok or not name:
            return
        try:
            self.db.validate_unknown_face(
                face_id=int(face.get("id")),
                action="Assigned",
                comment=f"Assigned to {name}",
                validator=self.validator_name,
            )
        except Exception as e:
            return QMessageBox.warning(self, "DB", f"Validation failed: {e}")
        self.refresh()

    def _dismiss(self):
        face = self._selected_face()
        if face is None:
            return
        try:
            self.db.validate_unknown_face(
                face_id=int(face.get("id")),
                action="Dismissed",
                comment=f"Dismissed by {self.validator_name}",
                validator=self.validator_name,
            )
        except Exception as e:
            return QMessageBox.warning(self, "DB", f"Dismiss failed: {e}")
        self.refresh()

    def _show_path(self):
        face = self._selected_face()
        if face is None:
            return
        QMessageBox.information(self, "Chemin de l'image",
                                face.get("image_path", "(inconnu)"))


# ─────────────────────────── Anomalies tab ────────────────────────────

class AnomaliesPanel(QWidget):
    """
    Anomalies — table + search bar + 5 filters + per-row actions.

    Visibility (Q5) : restricted to sessions whose `sous_module_id` is in the
    list returned by `db.get_sous_modules_taught_by(validator_id)`. Set
    `restrict_to_taught=True` to enable.
    """

    COL_HEADERS = [
        "ID", "Session", "Étudiant", "Type", "Description",
        "Statut", "Action recommandée", "Validateur", "Date validation",
    ]

    def __init__(self, db: "Database", session_id: Optional[str] = None,
                 validator_name: str = "Qt UI",
                 validator_id: Optional[str] = None,
                 restrict_to_taught: bool = False,
                 parent=None):
        super().__init__(parent)
        self.db = db
        self.session_id = session_id
        self.validator_name = validator_name
        self.validator_id = validator_id
        self.restrict_to_taught = restrict_to_taught
        self._cached_rows: list = []
        self._build()
        self.refresh()

    def _build(self):
        from PyQt6.QtWidgets import QComboBox, QDateEdit, QLineEdit
        from PyQt6.QtCore import QDate

        root = QVBoxLayout(self)
        root.setContentsMargins(8, 8, 8, 8)
        root.setSpacing(6)

        header = QHBoxLayout()
        title = QLabel("Anomalies de session")
        title.setStyleSheet("color:#e6e6e6; font-size:14px; font-weight:600;")
        self.count_lbl = QLabel("(0)")
        self.count_lbl.setStyleSheet("color:#9aa0a6;")
        header.addWidget(title)
        header.addWidget(self.count_lbl)
        header.addStretch()
        self.refresh_btn = QPushButton("⟳ Rafraîchir")
        self.refresh_btn.clicked.connect(self.refresh)
        header.addWidget(self.refresh_btn)
        root.addLayout(header)

        # ── Filter bar (Q4) ──
        filter_row = QHBoxLayout()
        filter_row.setSpacing(6)

        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("🔍 Rechercher (nom, description, sous-module)…")
        self.search_edit.textChanged.connect(self._apply_filters)
        filter_row.addWidget(self.search_edit, 2)

        self.type_combo = QComboBox()
        self.type_combo.addItem("Tous types", userData=None)
        self.type_combo.currentIndexChanged.connect(self._apply_filters)
        filter_row.addWidget(self.type_combo, 1)

        self.status_combo = QComboBox()
        self.status_combo.addItem("Tous statuts", userData=None)
        for st in ("En attente", "Validée", "Rejetée"):
            self.status_combo.addItem(st, userData=st)
        self.status_combo.currentIndexChanged.connect(self._apply_filters)
        filter_row.addWidget(self.status_combo, 1)

        self.session_combo = QComboBox()
        self.session_combo.addItem("Toutes sessions", userData=None)
        self.session_combo.currentIndexChanged.connect(self._apply_filters)
        filter_row.addWidget(self.session_combo, 1)

        self.date_from = QDateEdit()
        self.date_from.setCalendarPopup(True)
        self.date_from.setSpecialValueText("(début)")
        self.date_from.setMinimumDate(QDate(2024, 1, 1))
        self.date_from.setDate(self.date_from.minimumDate())
        self.date_from.dateChanged.connect(self._apply_filters)
        filter_row.addWidget(self.date_from)

        self.date_to = QDateEdit()
        self.date_to.setCalendarPopup(True)
        self.date_to.setSpecialValueText("(fin)")
        self.date_to.setMinimumDate(QDate(2024, 1, 1))
        self.date_to.setDate(QDate.currentDate())
        self.date_to.dateChanged.connect(self._apply_filters)
        filter_row.addWidget(self.date_to)

        self.clear_btn = QPushButton("✗ Effacer filtres")
        self.clear_btn.clicked.connect(self._clear_filters)
        filter_row.addWidget(self.clear_btn)

        root.addLayout(filter_row)

        self.table = QTableWidget(0, len(self.COL_HEADERS))
        self.table.setHorizontalHeaderLabels(self.COL_HEADERS)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setAlternatingRowColors(True)
        self.table.setStyleSheet(
            "QTableWidget { background:#1a1a1f; gridline-color:#2a2a2f; "
            " color:#cccccc; alternate-background-color:#1e1e23; }"
            "QHeaderView::section { background:#16161a; color:#9aa0a6; "
            " padding:4px; border:1px solid #2a2a2f; }"
        )
        h = self.table.horizontalHeader()
        h.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        h.setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)   # description
        root.addWidget(self.table, 1)

    def _clear_filters(self):
        self.search_edit.clear()
        self.type_combo.setCurrentIndex(0)
        self.status_combo.setCurrentIndex(0)
        self.session_combo.setCurrentIndex(0)
        from PyQt6.QtCore import QDate
        self.date_from.setDate(self.date_from.minimumDate())
        self.date_to.setDate(QDate.currentDate())

        # Action bar
        actions = QHBoxLayout()
        self.validate_btn = QPushButton("✓ Valider")
        self.validate_btn.clicked.connect(lambda: self._set_status("Validée"))
        self.reject_btn = QPushButton("✗ Rejeter")
        self.reject_btn.clicked.connect(lambda: self._set_status("Rejetée"))
        self.comment_btn = QPushButton("💬 Commenter")
        self.comment_btn.clicked.connect(self._add_comment)
        actions.addWidget(self.validate_btn)
        actions.addWidget(self.reject_btn)
        actions.addWidget(self.comment_btn)
        actions.addStretch()
        root.addLayout(actions)

    # ---------------- data ----------------

    def refresh(self):
        try:
            rows = self.db.get_anomalies(session_id=self.session_id) or []
        except Exception as e:
            QMessageBox.warning(self, "DB", f"Could not list anomalies: {e}")
            rows = []

        # Visibility (Q5) — prof voit seulement les anomalies des sessions
        # dont sous_module_id est dans ses enseignements.
        if self.restrict_to_taught and self.validator_id:
            try:
                taught = set(self.db.get_sous_modules_taught_by(self.validator_id))
                # Sessions whose sous_module_id ∈ taught
                allowed_sids = set()
                conn = self.db._get_conn()
                try:
                    for sid in (r.get("session_id") for r in rows):
                        if sid is None:
                            continue
                        row = conn.execute(
                            "SELECT sous_module_id FROM sessions WHERE session_id=?",
                            (sid,)
                        ).fetchone()
                        if row and row[0] in taught:
                            allowed_sids.add(sid)
                finally:
                    conn.close()
                rows = [r for r in rows if r.get("session_id") in allowed_sids]
            except Exception:
                pass

        self._cached_rows = rows

        # Populate filter combos based on the loaded rows
        cur_type = self.type_combo.currentData()
        cur_sess = self.session_combo.currentData()
        self.type_combo.blockSignals(True); self.session_combo.blockSignals(True)
        self.type_combo.clear(); self.type_combo.addItem("Tous types", userData=None)
        self.session_combo.clear(); self.session_combo.addItem("Toutes sessions", userData=None)
        for t in sorted({r.get("type_anomalie") for r in rows if r.get("type_anomalie")}):
            self.type_combo.addItem(t, userData=t)
        for s in sorted({r.get("session_id") for r in rows if r.get("session_id")}):
            self.session_combo.addItem(s, userData=s)
        if cur_type:
            for i in range(self.type_combo.count()):
                if self.type_combo.itemData(i) == cur_type:
                    self.type_combo.setCurrentIndex(i); break
        if cur_sess:
            for i in range(self.session_combo.count()):
                if self.session_combo.itemData(i) == cur_sess:
                    self.session_combo.setCurrentIndex(i); break
        self.type_combo.blockSignals(False); self.session_combo.blockSignals(False)

        self._apply_filters()

    def _apply_filters(self):
        """Filter the cached rows according to search + 4 combos + date range."""
        q = (self.search_edit.text() or "").lower().strip()
        type_f = self.type_combo.currentData()
        status_f = self.status_combo.currentData()
        session_f = self.session_combo.currentData()
        d_from = self.date_from.date().toString("yyyy-MM-dd")
        d_to = self.date_to.date().toString("yyyy-MM-dd")

        filtered = []
        for r in self._cached_rows:
            # Text search
            if q:
                hay = " ".join(str(r.get(k, "")) for k in (
                    "nom", "description", "session_id", "type_anomalie",
                )).lower()
                if q not in hay:
                    continue
            # Type
            if type_f and r.get("type_anomalie") != type_f:
                continue
            # Status
            if status_f and r.get("statut_validation") != status_f:
                continue
            # Session
            if session_f and r.get("session_id") != session_f:
                continue
            # Date range (date_detection format YYYY-MM-DD)
            d = r.get("date_detection") or ""
            if d:
                if d < d_from or d > d_to:
                    continue
            filtered.append(r)

        self._render_rows(filtered)

    def _render_rows(self, rows):
        self.table.setRowCount(0)
        for r in rows:
            row_idx = self.table.rowCount()
            self.table.insertRow(row_idx)
            cells = [
                r.get("id", ""),
                r.get("session_id", ""),
                r.get("nom", r.get("nom_etudiant", r.get("student_name", ""))),
                r.get("type_anomalie", r.get("anomaly_type", "")),
                r.get("description", ""),
                r.get("statut_validation", r.get("validation_status", "")),
                r.get("action_recommandee", r.get("recommended_action", "")),
                r.get("validateur", r.get("validator", "")),
                r.get("date_validation", r.get("validation_date", "")),
            ]
            for col_idx, val in enumerate(cells):
                item = QTableWidgetItem(str(val) if val is not None else "")
                if col_idx == 5:
                    color = _STATUS_COLOR.get(str(val), "#cccccc")
                    item.setText(str(val) if val else "—")
                    item.setData(Qt.ItemDataRole.UserRole, color)
                self.table.setItem(row_idx, col_idx, item)
            self.table.item(row_idx, 0).setData(Qt.ItemDataRole.UserRole, r)
        self.count_lbl.setText(
            f"({self.table.rowCount()}/{len(self._cached_rows)})"
        )
        self.table.resizeColumnToContents(0)

    # ---------------- actions ----------------

    def _selected_id(self) -> Optional[int]:
        rows = self.table.selectionModel().selectedRows()
        if not rows:
            return None
        first = rows[0].row()
        item = self.table.item(first, 0)
        if item is None:
            return None
        try:
            return int(item.text())
        except Exception:
            return None

    def _set_status(self, status: str):
        anomaly_id = self._selected_id()
        if anomaly_id is None:
            return QMessageBox.information(self, "Sélection",
                                           "Sélectionne d'abord une ligne.")
        comment, ok = QInputDialog.getText(
            self, "Commentaire", "Commentaire (optionnel) :",
        )
        if not ok:
            return
        try:
            conn = self.db._get_conn()
            conn.execute(
                "UPDATE anomalies SET statut_validation = ?, "
                "commentaire_validation = ?, validateur = ?, "
                "date_validation = ? WHERE id = ?",
                (status, comment.strip(), self.validator_name,
                 datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                 anomaly_id),
            )
            conn.commit()
            conn.close()
        except Exception as e:
            return QMessageBox.warning(self, "DB", f"Update failed: {e}")
        self.refresh()

    def _add_comment(self):
        anomaly_id = self._selected_id()
        if anomaly_id is None:
            return
        comment, ok = QInputDialog.getMultiLineText(
            self, "Commentaire", f"Commentaire de {self.validator_name} :",
        )
        if not ok or not comment.strip():
            return
        try:
            conn = self.db._get_conn()
            stamped = f"[{self.validator_name}] {comment.strip()}"
            conn.execute(
                "UPDATE anomalies SET commentaire_validation = ?, "
                "validateur = ?, date_validation = ? WHERE id = ?",
                (stamped, self.validator_name,
                 datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                 anomaly_id),
            )
            conn.commit()
            conn.close()
        except Exception as e:
            return QMessageBox.warning(self, "DB", f"Update failed: {e}")
        self.refresh()


# ───────────────────────── Validation Window ─────────────────────────

class _LoginDialog(QDialog):
    """
    Login form for the validation center.

    - User must enter a name that EXISTS in `enseignants` table.
    - Password is verified against `enseignants.password_hash`.
    - Special case : `admin` / `admin` (default) opens admin-mode and shows
      an extra button that lets the admin add new profs + passwords.
    """

    def __init__(self, db, parent=None):
        super().__init__(parent)
        self.db = db
        self.authenticated_row = None    # set on successful login
        self.setWindowTitle("Authentification")
        self.setFixedSize(440, 240)

        from PyQt6.QtWidgets import (
            QFormLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton,
            QVBoxLayout,
        )
        from PyQt6.QtGui import QFont
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 20, 20, 20)
        root.setSpacing(10)

        title = QLabel("Authentification professeur")
        f = QFont(); f.setPointSize(13); f.setBold(True)
        title.setFont(f); title.setStyleSheet("color:#e6e6e6;")
        root.addWidget(title)

        sub = QLabel(
            "Le nom doit exister dans la base.\n"
            "Admin : utiliser <b>admin</b> / <b>admin</b> pour gérer les comptes."
        )
        sub.setStyleSheet("color:#9aa0a6; font-size:11px;")
        sub.setWordWrap(True)
        sub.setTextFormat(Qt.TextFormat.RichText)
        root.addWidget(sub)

        form = QFormLayout()
        self.name_edit = QLineEdit()
        self.name_edit.setPlaceholderText("M.Chater  ou  admin")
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
        self.login_btn = QPushButton("Connexion")
        self.login_btn.setDefault(True)
        self.login_btn.clicked.connect(self._on_login)
        cancel_btn = QPushButton("Annuler")
        cancel_btn.clicked.connect(self.reject)
        btn_row.addStretch()
        btn_row.addWidget(cancel_btn)
        btn_row.addWidget(self.login_btn)
        root.addLayout(btn_row)

        # Pressing Enter in either field triggers login
        self.name_edit.returnPressed.connect(self._on_login)
        self.pw_edit.returnPressed.connect(self._on_login)

    def _on_login(self):
        name = self.name_edit.text().strip()
        pw = self.pw_edit.text()
        if not name:
            self.error_lbl.setText("Nom requis.")
            return
        if not self.db.find_enseignant(name):
            self.error_lbl.setText(
                "Ce nom n'existe pas dans la base. "
                "Demande à l'admin d'ajouter ton compte."
            )
            return
        row = self.db.verify_enseignant_password(name, pw)
        if not row:
            self.error_lbl.setText("Mot de passe incorrect.")
            return
        self.authenticated_row = row
        self.accept()


class _AdminAddProfDialog(QDialog):
    """Admin-only : add a new professor + set their password."""

    def __init__(self, db, parent=None):
        super().__init__(parent)
        self.db = db
        self.setWindowTitle("Admin — Ajouter un professeur")
        self.setMinimumWidth(440)

        from PyQt6.QtWidgets import (
            QDialogButtonBox, QFormLayout, QLabel, QLineEdit, QVBoxLayout,
        )
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 20, 20, 20)
        root.setSpacing(10)
        root.addWidget(QLabel("<b>Mode admin</b> — création de compte enseignant"))

        form = QFormLayout()
        self.id_edit = QLineEdit(); self.id_edit.setPlaceholderText("M.Chater")
        self.name_edit = QLineEdit(); self.name_edit.setPlaceholderText("M. Chater")
        self.email_edit = QLineEdit(); self.email_edit.setPlaceholderText("optionnel")
        self.pw_edit = QLineEdit()
        self.pw_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.pw_edit.setPlaceholderText("mot de passe")
        self.pw2_edit = QLineEdit()
        self.pw2_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.pw2_edit.setPlaceholderText("confirmer")
        form.addRow("ID (login) :",    self.id_edit)
        form.addRow("Nom complet :",   self.name_edit)
        form.addRow("Email :",         self.email_edit)
        form.addRow("Mot de passe :",  self.pw_edit)
        form.addRow("Confirmation :",  self.pw2_edit)
        root.addLayout(form)

        self.error_lbl = QLabel("")
        self.error_lbl.setStyleSheet("color:#ff453a; font-size:11px;")
        root.addWidget(self.error_lbl)

        bb = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok |
            QDialogButtonBox.StandardButton.Cancel
        )
        bb.button(QDialogButtonBox.StandardButton.Ok).setText("Créer")
        bb.button(QDialogButtonBox.StandardButton.Cancel).setText("Annuler")
        bb.accepted.connect(self._on_ok)
        bb.rejected.connect(self.reject)
        root.addWidget(bb)

    def _on_ok(self):
        eid = self.id_edit.text().strip()
        nm  = self.name_edit.text().strip()
        em  = self.email_edit.text().strip() or None
        pw  = self.pw_edit.text()
        pw2 = self.pw2_edit.text()
        if not eid or not nm:
            self.error_lbl.setText("ID et Nom obligatoires.")
            return
        if not pw or pw != pw2:
            self.error_lbl.setText("Mots de passe vides ou différents.")
            return
        from security.passwords import hash_password
        ok = self.db.add_enseignant(
            enseignant_id=eid, name=nm, email=em,
            password_hash=hash_password(pw), role="prof",
        )
        if not ok:
            self.error_lbl.setText("Échec de la création (DB).")
            return
        self.accept()


class _AdminConsoleDialog(QDialog):
    """Admin landing page after admin login. Lists profs + add button."""

    def __init__(self, db, parent=None):
        super().__init__(parent)
        self.db = db
        self.setWindowTitle("Admin Console")
        self.resize(520, 420)

        from PyQt6.QtWidgets import (
            QHBoxLayout, QLabel, QListWidget, QPushButton, QVBoxLayout,
        )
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
        close_btn = QPushButton("Fermer")
        close_btn.clicked.connect(self.accept)
        row.addWidget(self.add_btn)
        row.addWidget(self.reset_btn)
        row.addStretch()
        row.addWidget(close_btn)
        root.addLayout(row)

        self.refresh()

    def refresh(self):
        self.list.clear()
        for r in self.db.list_enseignants() or []:
            label = f"{r.get('name','?')}   ({r.get('enseignant_id','?')})"
            if r.get("role") == "admin":
                label += "   [admin]"
            self.list.addItem(label)
        # Stash full row data on each item
        for i, r in enumerate(self.db.list_enseignants() or []):
            it = self.list.item(i)
            if it is not None:
                it.setData(Qt.ItemDataRole.UserRole, r)

    def _on_add(self):
        dlg = _AdminAddProfDialog(self.db, parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.refresh()

    def _on_reset_pw(self):
        items = self.list.selectedItems()
        if not items:
            return
        row = items[0].data(Qt.ItemDataRole.UserRole)
        if row is None:
            return
        new_pw, ok = QInputDialog.getText(
            self, "Nouveau mot de passe",
            f"Nouveau mot de passe pour {row.get('name')} :",
        )
        if not ok or not new_pw:
            return
        self.db.set_enseignant_password(row["enseignant_id"], new_pw)
        QMessageBox.information(self, "OK", "Mot de passe mis à jour.")


def authenticate_validator(db, parent=None) -> Optional[str]:
    """
    Show the login dialog used by in-app windows (Edit menu).

    Returns the validator name on success of a *prof* login, or None.
    If the authenticated row is an admin, the user is informed that admins
    must use Option 6 of the main menu (no admin console here any more).
    """
    dlg = _LoginDialog(db, parent=parent)
    if dlg.exec() != QDialog.DialogCode.Accepted:
        return None
    row = dlg.authenticated_row
    if row.get("role") == "admin":
        QMessageBox.information(
            parent, "Accès",
            "Les administrateurs doivent utiliser l'Option 6 du menu principal."
        )
        return None
    return row.get("name") or row.get("enseignant_id")


# ─────────────────── Prof-only auth (Option 4) ────────────────────────

class _ProfOnlyLoginDialog(QDialog):
    """
    Validation login dialog used by `authenticate_prof_only`.

    No admin language anywhere. If the user authenticates with admin
    credentials, the dialog stays open and shows a polite redirect message.
    """

    def __init__(self, db, parent=None):
        super().__init__(parent)
        self.db = db
        self.authenticated_row = None
        self.setWindowTitle("Authentification — Validation")
        self.setFixedSize(420, 200)

        from PyQt6.QtWidgets import (
            QFormLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton,
            QVBoxLayout,
        )
        from PyQt6.QtGui import QFont
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 20, 20, 20)
        root.setSpacing(10)

        title = QLabel("Authentification — Validation")
        f = QFont(); f.setPointSize(13); f.setBold(True)
        title.setFont(f); title.setStyleSheet("color:#e6e6e6;")
        root.addWidget(title)

        form = QFormLayout()
        self.name_edit = QLineEdit()
        self.name_edit.setPlaceholderText("Nom du compte")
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
        if row.get("role") == "admin":
            # Stay open, redirect message. Do NOT accept or reject.
            self.error_lbl.setText(
                "Accès non autorisé. Utilisez l'option 6 du menu principal."
            )
            return
        self.authenticated_row = row
        self.accept()


def authenticate_prof_only(db, parent=None) -> Optional[str]:
    """
    Modal prof-only login (Option 4). Returns the prof name on success,
    None on cancel.
    """
    dlg = _ProfOnlyLoginDialog(db, parent=parent)
    if dlg.exec() != QDialog.DialogCode.Accepted:
        return None
    row = dlg.authenticated_row
    return row.get("name") or row.get("enseignant_id")


def open_prof_validation_window(db, session_id: Optional[str] = None,
                                  validator_name: Optional[str] = None,
                                  parent=None) -> Optional["ValidationWindow"]:
    """
    Helper for Option 4 (prof-only). Opens the standard ValidationWindow
    (anomalies + visages inconnus) gated by `authenticate_prof_only`.
    """
    if not validator_name:
        validator_name = authenticate_prof_only(db, parent=parent)
        if not validator_name:
            return None
    win = ValidationWindow(db, session_id,
                            validator_name=validator_name, parent=parent)
    win.show()
    return win


# Backwards-compat alias used elsewhere
def prompt_professor_name(parent=None) -> Optional[str]:
    """Legacy helper — kept for code paths that don't have a `db` handle."""
    name, ok = QInputDialog.getText(
        parent,
        "Authentification — Validation",
        "Nom du professeur (ex. M.Chater) :",
    )
    if not ok:
        return None
    return (name or "").strip() or None


class ValidationWindow(QMainWindow):
    """
    Standalone Qt window with both panels in tabs. The professor name is
    written to every audit row (validator / commentateur).
    """

    def __init__(self, db: "Database", session_id: Optional[str] = None,
                 validator_name: str = "Qt UI",
                 validator_id: Optional[str] = None,
                 restrict_to_taught: bool = True,
                 parent=None):
        super().__init__(parent)
        self.validator_name = validator_name
        self.setWindowTitle(
            f"Validation Center — {validator_name}"
            + (f"  ·  Session {session_id}" if session_id else "")
        )
        self.resize(1200, 700)

        # Resolve validator_id from name if not given
        if validator_id is None and validator_name:
            row = db.find_enseignant(validator_name)
            if row:
                validator_id = row["enseignant_id"]

        # If the prof teaches NO sous-modules → empty UI + explanation banner
        no_taught = False
        if restrict_to_taught and validator_id:
            try:
                if not db.get_sous_modules_taught_by(validator_id):
                    no_taught = True
            except Exception:
                pass

        tabs = QTabWidget()
        tabs.addTab(UnknownFacesPanel(db, validator_name=validator_name,
                                       validator_id=validator_id,
                                       restrict_to_taught=restrict_to_taught),
                    "Visages inconnus")
        tabs.addTab(AnomaliesPanel(db, session_id,
                                     validator_name=validator_name,
                                     validator_id=validator_id,
                                     restrict_to_taught=restrict_to_taught),
                    "Anomalies")
        self.setCentralWidget(tabs)

        sb = self.statusBar()
        msg = f"Validation Center · {validator_name} · "
        if restrict_to_taught:
            msg += "Visibilité limitée aux sous-modules enseignés"
        else:
            msg += "Tout afficher (admin)"
        if no_taught:
            msg += "  ⚠ Aucun sous-module enseigné — la liste sera vide"
        sb.showMessage(msg)


def open_validation_window(db: "Database", session_id: Optional[str] = None,
                            validator_name: Optional[str] = None,
                            parent=None) -> Optional["ValidationWindow"]:
    """
    Helper. Always goes through the auth dialog when validator_name is None.

    The login dialog requires the prof name to EXIST in `enseignants` AND the
    correct password. If the admin logs in (admin/admin) the admin console
    opens for account management; the validation window itself is NOT shown
    in that case (admins manage, profs validate).
    """
    if not validator_name:
        validator_name = authenticate_validator(db, parent=parent)
        if not validator_name:
            return None
    win = ValidationWindow(db, session_id,
                            validator_name=validator_name, parent=parent)
    win.show()
    return win
