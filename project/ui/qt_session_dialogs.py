"""
Qt dialogs for session bootstrap — replace the CLI input() prompts in
phase1.py / phase2.py / phase1_2.py.

Two dialogs :
  * choose_session_type(parent)       → "Cours" | "Examen" | None (cancelled)
  * choose_module_link(db, parent)    → (module_id|None, seance_number|None)
  * prompt_existing_session_id(parent, default="") → "Session_..." | "" (new)

Each one is shown modally; the splash screen is hidden by the caller before
opening, then re-shown after.
"""

from __future__ import annotations

from typing import Optional, Tuple, TYPE_CHECKING

import re

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import (
    QComboBox, QCompleter, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout,
    QLabel, QLineEdit, QMessageBox, QPushButton, QSpinBox, QVBoxLayout, QWidget,
)

if TYPE_CHECKING:
    from data.database import Database


# ─────────────────────────── Session type ───────────────────────────

class SessionTypeDialog(QDialog):
    """Two big buttons: Cours / Examen, plus Quit."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Sélection du type de session")
        self.setFixedSize(540, 260)
        self.choice: Optional[str] = None

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 20, 20, 20)
        root.setSpacing(12)

        title = QLabel("Type de session")
        f = QFont()
        f.setPointSize(14)
        f.setBold(True)
        title.setFont(f)
        title.setStyleSheet("color:#e6e6e6;")
        root.addWidget(title)

        sub = QLabel("Choisis comment cette session doit être traitée.")
        sub.setStyleSheet("color:#9aa0a6; font-size:11px;")
        root.addWidget(sub)

        # Buttons row
        btns = QHBoxLayout()
        btns.setSpacing(12)

        self.btn_cours = self._big_button(
            "Cours", "1h30 + Pause 30min + 1h30", "#2c5fa8"
        )
        self.btn_cours.clicked.connect(lambda: self._choose("Cours"))
        btns.addWidget(self.btn_cours)

        self.btn_examen = self._big_button(
            "Examen", "90 min, sans pause", "#a86b2c"
        )
        self.btn_examen.clicked.connect(lambda: self._choose("Examen"))
        btns.addWidget(self.btn_examen)

        root.addLayout(btns, 1)

        # Quit button at the bottom
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        bb.rejected.connect(self.reject)
        bb.button(QDialogButtonBox.StandardButton.Cancel).setText("Annuler")
        root.addWidget(bb)

    @staticmethod
    def _big_button(title: str, subtitle: str, accent: str) -> QPushButton:
        btn = QPushButton()
        btn.setMinimumHeight(110)
        btn.setStyleSheet(
            f"QPushButton {{"
            f"  background-color:#1e1e23; border:2px solid {accent};"
            f"  border-radius:8px; padding:14px; text-align:left;"
            f"}}"
            f"QPushButton:hover {{ background-color:#25252c; }}"
            f"QPushButton:pressed {{ background-color:#16161a; }}"
        )
        # Use a layout inside the button so we can stack title + subtitle.
        layout = QVBoxLayout(btn)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(2)
        t = QLabel(title)
        t.setStyleSheet(f"color:{accent}; font-size:18px; font-weight:700; border:none; background:transparent;")
        s = QLabel(subtitle)
        s.setStyleSheet("color:#cccccc; font-size:11px; border:none; background:transparent;")
        layout.addWidget(t)
        layout.addWidget(s)
        return btn

    def _choose(self, value: str):
        self.choice = value
        self.accept()


def choose_session_type(parent=None) -> Optional[str]:
    dlg = SessionTypeDialog(parent)
    if dlg.exec() == QDialog.DialogCode.Accepted:
        return dlg.choice
    return None


# ─────────────────────────── Module link ───────────────────────────

class CreateModuleDialog(QDialog):
    """Inline 'Create a new module' form. Used as a fallback when the DB has none."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Créer un nouveau module")
        self.setMinimumWidth(420)
        self.module_id: Optional[str] = None
        self.module_name: Optional[str] = None
        self.total_seances: int = 7
        self.instructor: str = ""

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 20, 20, 20)
        root.setSpacing(10)

        title = QLabel("Nouveau module")
        f = QFont(); f.setPointSize(13); f.setBold(True)
        title.setFont(f); title.setStyleSheet("color:#e6e6e6;")
        root.addWidget(title)

        form = QFormLayout()
        form.setSpacing(8)
        self.id_edit = QLineEdit()
        self.id_edit.setPlaceholderText("ex. INFO101")
        self.name_edit = QLineEdit()
        self.name_edit.setPlaceholderText("ex. Algorithmique")
        self.instructor_edit = QLineEdit()
        self.instructor_edit.setPlaceholderText("ex. Mr. X (optionnel)")
        self.seances_spin = QSpinBox()
        self.seances_spin.setMinimum(1); self.seances_spin.setMaximum(50)
        self.seances_spin.setValue(7)
        form.addRow("Module ID :",   self.id_edit)
        form.addRow("Nom :",         self.name_edit)
        form.addRow("Instructeur :", self.instructor_edit)
        form.addRow("Séances :",     self.seances_spin)
        root.addLayout(form)

        bb = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        bb.accepted.connect(self._on_ok)
        bb.rejected.connect(self.reject)
        root.addWidget(bb)

    def _on_ok(self):
        mid = self.id_edit.text().strip()
        name = self.name_edit.text().strip()
        if not mid or not name:
            QMessageBox.warning(self, "Champs requis",
                                 "Module ID et Nom sont obligatoires.")
            return
        # Light sanitization — alphanumeric + underscore + hyphen
        import re
        if not re.match(r"^[A-Za-z0-9_\-]+$", mid):
            QMessageBox.warning(self, "Module ID invalide",
                                 "Module ID accepte lettres, chiffres, _ et - uniquement.")
            return
        self.module_id = mid
        self.module_name = name
        self.instructor = self.instructor_edit.text().strip()
        self.total_seances = int(self.seances_spin.value())
        self.accept()


class ModuleLinkDialog(QDialog):
    """
    Flow (Q3-b) :
      1. Filière       (combo)
      2. Sous-module   (combo, filtré aux sous-modules des modules de la filière)
      3. Séance n°     (spinbox, max = sous-module.seances_count) — caché si Examen
      4. Professeur    (read-only : auto-rempli depuis ENSEIGNEMENT(filière, sous-module))
      5. Mot de passe  (à taper)
    """

    def __init__(self, db: "Database", session_type: str = "Cours", parent=None):
        super().__init__(parent)
        self.setWindowTitle("Filière + Sous-module + Professeur")
        self.setMinimumWidth(540)
        self.db = db
        self.session_type = session_type
        # Outputs
        self.filiere_id: Optional[str] = None
        self.module_id: Optional[str] = None
        self.sous_module_id: Optional[str] = None
        self.seance_number: Optional[int] = None
        self.enseignant_id: Optional[str] = None
        self.enseignant_name: Optional[str] = None

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 20, 20, 20)
        root.setSpacing(10)

        title = QLabel("Filière → Sous-module → Professeur")
        f = QFont(); f.setPointSize(13); f.setBold(True)
        title.setFont(f); title.setStyleSheet("color:#e6e6e6;")
        root.addWidget(title)

        sub = QLabel(
            f"Type de session : <b>{session_type}</b>"
            + ("  (pas de numéro de séance)" if session_type == "Examen" else "")
            + "\nLe professeur est auto-rempli depuis le lien Filière↔Sous-module"
              " (Option 6 → Prof ↔ Module/Sous-module)."
        )
        sub.setStyleSheet("color:#9aa0a6; font-size:11px;")
        sub.setWordWrap(True)
        sub.setTextFormat(Qt.TextFormat.RichText)
        root.addWidget(sub)

        # 1. Filière combo
        form_top = QFormLayout()
        self.filiere_combo = QComboBox()
        self.filiere_combo.currentIndexChanged.connect(self._on_filiere_change)
        form_top.addRow("Filière :", self.filiere_combo)

        # 2. Sous-module combo
        self.combo = QComboBox()
        self.combo.currentIndexChanged.connect(self._on_combo_change)
        form_top.addRow("Sous-module :", self.combo)
        root.addLayout(form_top)

        # 3. Séance (caché si Examen)
        self.seance_form = QFormLayout()
        self.seance_spin = QSpinBox()
        self.seance_spin.setMinimum(1); self.seance_spin.setMaximum(99)
        self.seance_spin.setValue(1)
        self.seance_form.addRow("Séance n° :", self.seance_spin)
        seance_widget = QWidget()
        seance_widget.setLayout(self.seance_form)
        root.addWidget(seance_widget)
        seance_widget.setVisible(session_type != "Examen")
        self._seance_widget = seance_widget

        # ─── Professeur READ-ONLY + Mot de passe ───
        prof_form = QFormLayout()
        self.prof_label = QLabel("—")
        self.prof_label.setStyleSheet(
            "background:#1e1e23; border:1px solid #2a2a2f; "
            "padding:6px 10px; border-radius:4px; color:#e6e6e6;"
        )
        prof_form.addRow("Professeur :", self.prof_label)

        self.pw_edit = QLineEdit()
        self.pw_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.pw_edit.setPlaceholderText("Mot de passe du professeur affiché")
        prof_form.addRow("Mot de passe :", self.pw_edit)

        prof_widget = QWidget()
        prof_widget.setLayout(prof_form)
        root.addWidget(prof_widget)

        # Error label (validation feedback)
        self.error_lbl = QLabel("")
        self.error_lbl.setStyleSheet("color:#ff453a; font-size:11px;")
        root.addWidget(self.error_lbl)

        bb = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        bb.button(QDialogButtonBox.StandardButton.Ok).setText("OK")
        bb.button(QDialogButtonBox.StandardButton.Cancel).setText("Annuler")
        bb.accepted.connect(self._on_ok)
        bb.rejected.connect(self.reject)
        root.addWidget(bb)

        self._refresh_filieres()

    # ----- refresh chain -----

    def _refresh_filieres(self):
        self.filiere_combo.clear()
        for f in self.db.list_filieres() or []:
            self.filiere_combo.addItem(
                f"{f['name']} ({f['filiere_id']})", userData=f["filiere_id"]
            )
        if self.filiere_combo.count() == 0:
            self.filiere_combo.setEnabled(False)
            self.error_lbl.setText(
                "Aucune filière en base. Demande à l'admin (Option 6) d'en créer."
            )

    def _on_filiere_change(self, idx: int):
        """When filière changes, repopulate sous-modules with the modules of this filière."""
        self.combo.clear()
        self.prof_label.setText("—")
        fid = self.filiere_combo.currentData() if idx >= 0 else None
        if not fid:
            return
        # Sous-modules whose parent module belongs to this filière
        try:
            modules_of_filiere = {m["module_id"]
                                   for m in self.db.get_filiere_modules(fid)}
            all_sm = self.db.list_sous_modules_with_module() or []
            allowed = [sm for sm in all_sm
                       if sm.get("module_id") in modules_of_filiere]
        except Exception:
            allowed = []
        for sm in allowed:
            label = (
                f"{sm.get('module_name','?')} / "
                f"{sm.get('name','?')}  ({sm.get('sous_module_id','?')})"
            )
            self.combo.addItem(label, userData=sm)
        if not allowed:
            self.error_lbl.setText(
                "Aucun sous-module pour cette filière. Admin (Option 6) → "
                "lier des modules à la filière + créer des sous-modules."
            )
        else:
            self.error_lbl.setText("")
            self._on_combo_change(0)

    def _on_combo_change(self, idx: int):
        sm = self.combo.itemData(idx) if idx >= 0 else None
        if sm and self.session_type != "Examen":
            self.seance_spin.setMaximum(int(sm.get("seances_count", 7) or 7))
        # Auto-fill professeur from ENSEIGNEMENT(filière, sous-module)
        self._autofill_prof()

    def _autofill_prof(self):
        fid = self.filiere_combo.currentData()
        sm = self.combo.currentData() if self.combo.currentIndex() >= 0 else None
        if not fid or not sm:
            self.prof_label.setText("—")
            self._auto_prof_row = None
            return
        # Look up the enseignement row for (filière, sous-module)
        try:
            rows = self.db.list_enseignement(fid) or []
        except Exception:
            rows = []
        match = next(
            (r for r in rows
             if r.get("sous_module_id") == sm.get("sous_module_id")),
            None,
        )
        if match is None:
            self.prof_label.setText("⚠ Aucun prof affecté à ce sous-module dans cette filière")
            self.prof_label.setStyleSheet(
                "background:#7a3a00; color:#ffd9a8; padding:6px 10px; "
                "border-radius:4px;"
            )
            self._auto_prof_row = None
            return
        # Hydrate the full enseignant row
        ens_row = self.db.find_enseignant(match["enseignant_id"])
        if ens_row is None:
            self.prof_label.setText("⚠ Prof introuvable")
            self._auto_prof_row = None
            return
        self.prof_label.setText(
            f"{ens_row.get('name','?')}  ({ens_row.get('enseignant_id','?')})"
        )
        self.prof_label.setStyleSheet(
            "background:#1e1e23; border:1px solid #37c759; padding:6px 10px; "
            "border-radius:4px; color:#37c759; font-weight:600;"
        )
        self._auto_prof_row = ens_row

    def _on_ok(self):
        # Filière required
        fid = self.filiere_combo.currentData()
        if not fid:
            self.error_lbl.setText("Filière obligatoire.")
            return
        # Sous-module required (Q7) — module_id derives from it
        sm = self.combo.currentData()
        if not sm:
            self.error_lbl.setText("Sous-module obligatoire.")
            return
        self.filiere_id = fid
        self.sous_module_id = sm.get("sous_module_id")
        self.module_id = sm.get("module_id")
        if self.session_type == "Examen":
            self.seance_number = None
        else:
            self.seance_number = int(self.seance_spin.value())

        # Prof auto-filled — must be present (otherwise no enseignement assigned)
        db_row = getattr(self, "_auto_prof_row", None)
        if not db_row:
            self.error_lbl.setText(
                "Aucun prof affecté à ce sous-module dans cette filière. "
                "Admin (Option 6) doit affecter via Prof ↔ Module/Sous-module."
            )
            return

        # Mot de passe required
        pw = self.pw_edit.text()
        if not pw:
            self.error_lbl.setText("Mot de passe obligatoire.")
            return
        verified = self.db.verify_enseignant_password(db_row["enseignant_id"], pw)
        if verified is None:
            self.error_lbl.setText("Mot de passe incorrect.")
            return

        self.enseignant_id = db_row["enseignant_id"]
        self.enseignant_name = db_row["name"]
        self.accept()


def choose_module_required(db: "Database", session_type: str,
                            parent=None):
    """
    Filière → Sous-module → Professeur auto-rempli (Q3-b).

    Returns a 6-tuple :
        (module_id, seance_number_or_None,
         enseignant_id, enseignant_name, sous_module_id, filiere_id)
    Or (None, …) on cancel.
    """
    dlg = ModuleLinkDialog(db, session_type, parent)
    if dlg.exec() == QDialog.DialogCode.Accepted:
        return (dlg.module_id, dlg.seance_number,
                dlg.enseignant_id, dlg.enseignant_name,
                dlg.sous_module_id, dlg.filiere_id)
    return None, None, None, None, None, None


def choose_module_link(db: "Database", parent=None) -> Tuple[Optional[str], Optional[int]]:
    mid, seance, *_ = choose_module_required(db, "Cours", parent=parent)
    return mid, seance


# ─── Existing-session collision prompt ──────────────────────────────────

def compute_session_id(session_type: str, module_id: Optional[str],
                        seance_number: Optional[int],
                        sous_module_id: Optional[str] = None) -> str:
    """
    Mirror SessionManager's smart-id rules. When a sous_module_id is given,
    it takes precedence over module_id (Q1-a).
    """
    from datetime import datetime
    ts = datetime.now().strftime("%Y%m%d_%H%M")
    day = datetime.now().strftime("%Y%m%d")
    if sous_module_id:
        if session_type == "Examen":
            return f"Exam_{sous_module_id}_{ts}"
        if session_type == "Cours" and seance_number:
            return f"Cours_{sous_module_id}_S{seance_number}_{day}"
        return f"{session_type}_{sous_module_id}_{ts}"
    # Legacy fallback : module-only
    if module_id is None:
        return f"Session_{ts}"
    if session_type == "Examen":
        return f"Exam_{module_id}_{ts}"
    if session_type == "Cours" and seance_number:
        return f"Cours_{module_id}_S{seance_number}_{day}"
    return f"{session_type}_{module_id}_{ts}"


def resolve_session_id(db: "Database", session_type: str,
                        module_id: Optional[str],
                        seance_number: Optional[int],
                        sous_module_id: Optional[str] = None,
                        parent=None) -> Optional[str]:
    """
    Computes the session_id and handles a collision if it already exists in DB.

    Returns :
        - the chosen session_id (str)   →  caller passes this to start_session
                                            (`session_id_override=...`)
        - None                          →  user cancelled
    For overwrite, the existing rows are deleted from DB before returning.
    """
    sid = compute_session_id(session_type, module_id, seance_number, sous_module_id)
    try:
        exists = db.session_exists(sid)
    except Exception:
        exists = False

    if not exists:
        return sid

    action = prompt_existing_session_action(sid, parent=parent)
    if action == "cancel":
        return None
    if action == "overwrite":
        try:
            counts = db.delete_session_cascade(sid)
            print(f"  🗑  Overwrote session {sid}: deleted {counts}")
        except Exception as e:
            QMessageBox.critical(parent, "Erreur DB",
                                  f"Impossible de supprimer la session : {e}")
            return None
        return sid
    from datetime import datetime
    return f"{sid}_{datetime.now().strftime('%H%M%S')}"


def prompt_existing_session_action(session_id: str, parent=None) -> str:
    """
    Returns one of : "overwrite", "new", "cancel".
    Asked when the user's chosen module/séance combo already has a session.
    """
    box = QMessageBox(parent)
    box.setIcon(QMessageBox.Icon.Question)
    box.setWindowTitle("Session déjà existante")
    box.setText(
        f"<b>{session_id}</b> existe déjà dans la base.\n\n"
        "Que faire ?"
    )
    box.setInformativeText(
        "• Écraser : supprime l'ancienne session et toutes ses données "
        "(events, attendance, anomalies, snapshots concentration).\n\n"
        "• Nouvelle session : ajoute un suffixe horodaté pour créer une session distincte.\n\n"
        "• Annuler : revenir au menu."
    )
    btn_overwrite = box.addButton("Écraser", QMessageBox.ButtonRole.DestructiveRole)
    btn_new       = box.addButton("Nouvelle session", QMessageBox.ButtonRole.AcceptRole)
    btn_cancel    = box.addButton("Annuler", QMessageBox.ButtonRole.RejectRole)
    box.setDefaultButton(btn_new)
    box.exec()
    clicked = box.clickedButton()
    if clicked is btn_overwrite:
        return "overwrite"
    if clicked is btn_new:
        return "new"
    return "cancel"


# ─────────────────── Existing-session ID prompt (Phase 2) ────────────────

class ExistingSessionDialog(QDialog):
    """Phase 2 may join an existing Phase 1 session. Empty → create new."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Session ID")
        self.setMinimumWidth(420)
        self.session_id: str = ""

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 20, 20, 20)
        root.setSpacing(10)

        title = QLabel("Joindre une session existante ?")
        f = QFont()
        f.setPointSize(13)
        f.setBold(True)
        title.setFont(f)
        title.setStyleSheet("color:#e6e6e6;")
        root.addWidget(title)

        sub = QLabel(
            "Colle un Session_ID Phase 1 pour rattacher cette session de\n"
            "concentration à une session de présence existante.\n"
            "Laisse vide pour créer une nouvelle session « Cours »."
        )
        sub.setStyleSheet("color:#9aa0a6; font-size:11px;")
        sub.setWordWrap(True)
        root.addWidget(sub)

        self.edit = QLineEdit()
        self.edit.setPlaceholderText("Session_20260428_1430")
        root.addWidget(self.edit)

        bb = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok |
            QDialogButtonBox.StandardButton.Cancel
        )
        bb.button(QDialogButtonBox.StandardButton.Ok).setText("OK")
        bb.button(QDialogButtonBox.StandardButton.Cancel).setText("Annuler")
        bb.accepted.connect(self._on_ok)
        bb.rejected.connect(self.reject)
        root.addWidget(bb)

    def _on_ok(self):
        self.session_id = self.edit.text().strip()
        self.accept()


def prompt_existing_session_id(parent=None) -> Optional[str]:
    """
    Returns the typed session_id (possibly empty string), or None if cancelled.
    Empty string means "create a new session".
    """
    dlg = ExistingSessionDialog(parent)
    if dlg.exec() == QDialog.DialogCode.Accepted:
        return dlg.session_id
    return None


# ──────────────── Phase 2 : choose join existing OR create new ────────────────

class _Phase2EntryDialog(QDialog):
    """
    Phase 2 specific bootstrap. The user picks one of two paths :
      - JOIN  : paste a Phase 1 session_id (already running session)
      - NEW   : create a fresh session via the full module + prof + password flow
    """

    CHOICE_JOIN = "join"
    CHOICE_NEW = "new"

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Phase 2 — Démarrage")
        self.setFixedSize(540, 240)
        self.choice: Optional[str] = None

        from PyQt6.QtWidgets import QVBoxLayout, QHBoxLayout, QLabel, QPushButton
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 20, 20, 20)
        root.setSpacing(12)

        title = QLabel("Démarrage de la session de concentration")
        f = QFont(); f.setPointSize(14); f.setBold(True)
        title.setFont(f); title.setStyleSheet("color:#e6e6e6;")
        root.addWidget(title)

        sub = QLabel(
            "Phase 2 peut s'attacher à une session de présence déjà ouverte\n"
            "OU créer sa propre session indépendante."
        )
        sub.setStyleSheet("color:#9aa0a6; font-size:11px;")
        root.addWidget(sub)

        row = QHBoxLayout(); row.setSpacing(12)
        self.btn_join = self._big_button(
            "Joindre une session", "Coller un session_id Phase 1 existant", "#2c5fa8")
        self.btn_join.clicked.connect(lambda: self._pick(self.CHOICE_JOIN))
        self.btn_new = self._big_button(
            "Nouvelle session", "Module + Professeur + Mot de passe", "#37c759")
        self.btn_new.clicked.connect(lambda: self._pick(self.CHOICE_NEW))
        row.addWidget(self.btn_join)
        row.addWidget(self.btn_new)
        root.addLayout(row, 1)

        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        bb.button(QDialogButtonBox.StandardButton.Cancel).setText("Annuler")
        bb.rejected.connect(self.reject)
        root.addWidget(bb)

    @staticmethod
    def _big_button(title: str, subtitle: str, accent: str):
        from PyQt6.QtWidgets import QPushButton, QVBoxLayout, QLabel
        btn = QPushButton()
        btn.setMinimumHeight(110)
        btn.setStyleSheet(
            f"QPushButton {{"
            f"  background-color:#1e1e23; border:2px solid {accent};"
            f"  border-radius:8px; padding:14px; text-align:left;"
            f"}}"
            f"QPushButton:hover {{ background-color:#25252c; }}"
        )
        layout = QVBoxLayout(btn)
        layout.setContentsMargins(8, 8, 8, 8); layout.setSpacing(2)
        t = QLabel(title)
        t.setStyleSheet(f"color:{accent}; font-size:16px; font-weight:700;"
                         " border:none; background:transparent;")
        s = QLabel(subtitle)
        s.setStyleSheet("color:#cccccc; font-size:11px;"
                         " border:none; background:transparent;")
        layout.addWidget(t); layout.addWidget(s)
        return btn

    def _pick(self, c: str):
        self.choice = c
        self.accept()


def choose_phase2_entry(parent=None) -> Optional[str]:
    """Returns 'join', 'new', or None on cancel."""
    dlg = _Phase2EntryDialog(parent)
    if dlg.exec() == QDialog.DialogCode.Accepted:
        return dlg.choice
    return None


# ──────────────── Lightweight prof+password prompt (for join path) ────────────

class _ProfPasswordDialog(QDialog):
    """
    For the "join existing session" path of Phase 2 : we don't need a module
    (the existing session has its module already), but we still verify the prof
    + password before allowing concentration data to be added.
    """

    def __init__(self, db, parent=None):
        super().__init__(parent)
        self.db = db
        self.setWindowTitle("Authentification professeur")
        self.setFixedSize(440, 200)
        self.enseignant_id: Optional[str] = None
        self.enseignant_name: Optional[str] = None

        from PyQt6.QtWidgets import (
            QVBoxLayout, QFormLayout, QLabel, QLineEdit, QDialogButtonBox,
            QComboBox,
        )
        root = QVBoxLayout(self); root.setContentsMargins(20, 20, 20, 20)
        title = QLabel("Identification pour la session de concentration")
        f = QFont(); f.setPointSize(13); f.setBold(True)
        title.setFont(f); title.setStyleSheet("color:#e6e6e6;")
        root.addWidget(title)

        form = QFormLayout()
        self.prof_combo = QComboBox()
        self.prof_combo.setEditable(True)
        self.prof_combo.lineEdit().setPlaceholderText("Tape 2-3 lettres…")
        for r in (db.list_enseignants() or []):
            if (r.get("role") or "prof") == "admin":
                continue
            self.prof_combo.addItem(
                f"{r.get('name','?')}  ({r.get('enseignant_id','?')})", userData=r
            )
        completer = QCompleter(
            sorted({r.get("name", "") for r in (db.list_enseignants() or [])
                    if (r.get("role") or "prof") != "admin"} |
                   {r.get("enseignant_id", "") for r in (db.list_enseignants() or [])
                    if (r.get("role") or "prof") != "admin"}),
            self.prof_combo,
        )
        completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        completer.setFilterMode(Qt.MatchFlag.MatchContains)
        self.prof_combo.setCompleter(completer)
        self.prof_combo.setCurrentIndex(-1)
        self.prof_combo.lineEdit().clear()

        self.pw_edit = QLineEdit()
        self.pw_edit.setEchoMode(QLineEdit.EchoMode.Password)
        form.addRow("Professeur :",   self.prof_combo)
        form.addRow("Mot de passe :", self.pw_edit)
        root.addLayout(form)

        self.error_lbl = QLabel("")
        self.error_lbl.setStyleSheet("color:#ff453a; font-size:11px;")
        root.addWidget(self.error_lbl)

        bb = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        bb.accepted.connect(self._on_ok)
        bb.rejected.connect(self.reject)
        root.addWidget(bb)

    def _on_ok(self):
        # Same robust lookup as ModuleLinkDialog
        db_row = None
        data = self.prof_combo.currentData()
        if isinstance(data, dict) and data.get("enseignant_id"):
            db_row = data
        else:
            typed = (self.prof_combo.currentText() or "").strip()
            if not typed:
                self.error_lbl.setText("Nom du professeur requis.")
                return
            cleaned = re.sub(r"\s*\([^)]*\)\s*$", "", typed).strip()
            candidates = [typed, cleaned]
            m = re.search(r"\(([^)]+)\)\s*$", typed)
            if m:
                candidates.append(m.group(1).strip())
            for cand in candidates:
                if cand:
                    db_row = self.db.find_enseignant(cand)
                    if db_row:
                        break
            if db_row is None:
                self.error_lbl.setText(
                    f"« {typed} » n'existe pas. Voir l'admin."
                )
                return
        pw = self.pw_edit.text()
        if not pw:
            self.error_lbl.setText("Mot de passe requis.")
            return
        verified = self.db.verify_enseignant_password(db_row["enseignant_id"], pw)
        if verified is None:
            self.error_lbl.setText("Mot de passe incorrect.")
            return
        self.enseignant_id = db_row["enseignant_id"]
        self.enseignant_name = db_row["name"]
        self.accept()


def prompt_prof_password(db, parent=None):
    """Returns (enseignant_id, enseignant_name) or (None, None) on cancel."""
    dlg = _ProfPasswordDialog(db, parent)
    if dlg.exec() == QDialog.DialogCode.Accepted:
        return dlg.enseignant_id, dlg.enseignant_name
    return None, None
