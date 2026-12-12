# ui/qt_fraud_validation_ui.py
"""
Phase 3 — Fraud alert validation dialog.

Mirrors qt_validation_ui.py's auth + review pattern exactly (Q19):
  - Professor must authenticate with name + password before accessing the dialog.
  - All approve / reject / comment actions are stamped with the professor name.
  - Uses the same _ProfOnlyLoginDialog gating as Phase 1 anomaly validation.

Opened from FraudTab._on_review_clicked().
"""

from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path
from typing import Optional, TYPE_CHECKING

from PyQt6.QtCore  import Qt, pyqtSlot
from PyQt6.QtGui   import QColor, QFont
from PyQt6.QtWidgets import (
    QComboBox, QDialog, QHBoxLayout, QHeaderView, QInputDialog,
    QLabel, QMessageBox, QPushButton, QTableWidget, QTableWidgetItem,
    QVBoxLayout, QWidget,
)

project_root = Path(__file__).parent.parent
if str(project_root) not in sys.path:
    sys.path.insert(0, str(project_root))

from config.settings_phase3 import (
    FRAUD_VALIDATION_STATUS_PENDING,
    FRAUD_VALIDATION_STATUS_APPROVED,
    FRAUD_VALIDATION_STATUS_REJECTED,
)
# Reuse Phase 1's authentication helpers (Q19)
from ui.qt_validation_ui import authenticate_prof_only

if TYPE_CHECKING:
    from data.database import Database


# ── Status colours (same palette as qt_validation_ui.py) ─────────────────────
_STATUS_COLOR = {
    FRAUD_VALIDATION_STATUS_PENDING:  "#ffcc33",
    FRAUD_VALIDATION_STATUS_APPROVED: "#37c759",
    FRAUD_VALIDATION_STATUS_REJECTED: "#ff453a",
}
_LEVEL_COLOR = {
    "High":   "#e03030",
    "Medium": "#e07a20",
    "Low":    "#20a060",
}
_DARK_BG  = "#1a1a1f"
_PANEL_BG = "#16161a"
_BORDER   = "#2a2a2f"


# ── Fraud events review panel ─────────────────────────────────────────────────

class _FraudEventsPanel(QWidget):
    """
    Table of fraud_events for one session, with filter controls
    and Validate / Reject / Comment actions.
    Mirrored from AnomaliesPanel in qt_validation_ui.py.
    """

    COL_HEADERS = [
        "ID", "Heure", "Étudiant", "Type", "Niveau", "Confiance",
        "Statut", "Validateur", "Date validation",
    ]

    def __init__(
        self,
        db:             "Database",
        session_id:     str,
        validator_name: str,
        parent:         Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.db             = db
        self.session_id     = session_id
        self.validator_name = validator_name
        self._cached_rows:  list = []
        self._build()
        self.refresh()

    # ── Build ─────────────────────────────────────────────────────────────────

    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(8, 8, 8, 8)
        root.setSpacing(6)

        # Header row
        hdr = QHBoxLayout()
        title = QLabel("Incidents de fraude détectés")
        title.setStyleSheet("color:#e6e6e6; font-size:14px; font-weight:600;")
        self.lbl_count = QLabel("(0)")
        self.lbl_count.setStyleSheet("color:#9aa0a6;")
        hdr.addWidget(title)
        hdr.addWidget(self.lbl_count)
        hdr.addStretch()
        btn_refresh = QPushButton("⟳ Rafraîchir")
        btn_refresh.clicked.connect(self.refresh)
        hdr.addWidget(btn_refresh)
        root.addLayout(hdr)

        # Filter bar
        flt = QHBoxLayout(); flt.setSpacing(6)

        lbl_lvl = QLabel("Niveau :")
        lbl_lvl.setStyleSheet("color:#9aa0a6;")
        self.combo_level = QComboBox()
        self.combo_level.addItem("Tous niveaux", None)
        for lv in ("High", "Medium", "Low"):
            self.combo_level.addItem(lv, lv)
        self.combo_level.currentIndexChanged.connect(self._apply_filter)

        lbl_st = QLabel("Statut :")
        lbl_st.setStyleSheet("color:#9aa0a6;")
        self.combo_status = QComboBox()
        self.combo_status.addItem("Tous statuts", None)
        for st in (
            FRAUD_VALIDATION_STATUS_PENDING,
            FRAUD_VALIDATION_STATUS_APPROVED,
            FRAUD_VALIDATION_STATUS_REJECTED,
        ):
            self.combo_status.addItem(st, st)
        self.combo_status.currentIndexChanged.connect(self._apply_filter)

        for w in (lbl_lvl, self.combo_level, lbl_st, self.combo_status):
            flt.addWidget(w)
        flt.addStretch()
        root.addLayout(flt)

        # Table
        self.table = QTableWidget(0, len(self.COL_HEADERS))
        self.table.setHorizontalHeaderLabels(self.COL_HEADERS)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setAlternatingRowColors(True)
        self.table.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.Interactive
        )
        self.table.horizontalHeader().setSectionResizeMode(
            3, QHeaderView.ResizeMode.Stretch   # Type column stretches
        )
        self.table.verticalHeader().setVisible(False)
        self.table.setStyleSheet(
            f"QTableWidget{{background:{_DARK_BG};color:#cccccc;"
            f"gridline-color:{_BORDER};alternate-background-color:#1e1e23;}}"
            f"QHeaderView::section{{background:{_PANEL_BG};color:#9aa0a6;"
            f"padding:4px;border:1px solid {_BORDER};}}"
        )
        root.addWidget(self.table, 1)

        # Summary line
        self.lbl_summary = QLabel("")
        self.lbl_summary.setStyleSheet("color:#9aa0a6; font-size:11px;")
        root.addWidget(self.lbl_summary)

        # Action bar (mirrors AnomaliesPanel)
        actions = QHBoxLayout()

        self.btn_validate = QPushButton("✓ Valider")
        self.btn_validate.setStyleSheet(
            "QPushButton{background:#1a5c2e;color:#fff;border:none;"
            "border-radius:3px;padding:4px 12px;font-weight:700;}"
            "QPushButton:hover{background:#1f7a3a;}"
        )
        self.btn_validate.clicked.connect(
            lambda: self._set_status(FRAUD_VALIDATION_STATUS_APPROVED)
        )

        self.btn_reject = QPushButton("✗ Rejeter")
        self.btn_reject.setStyleSheet(
            "QPushButton{background:#5c1a1a;color:#fff;border:none;"
            "border-radius:3px;padding:4px 12px;font-weight:700;}"
            "QPushButton:hover{background:#7a1f1f;}"
        )
        self.btn_reject.clicked.connect(
            lambda: self._set_status(FRAUD_VALIDATION_STATUS_REJECTED)
        )

        self.btn_comment = QPushButton("💬 Commenter")
        self.btn_comment.setStyleSheet(
            "QPushButton{background:#2a2a3a;color:#ddd;border:1px solid #3a3a5a;"
            "border-radius:3px;padding:4px 12px;}"
            "QPushButton:hover{background:#3a3a5a;}"
        )
        self.btn_comment.clicked.connect(self._add_comment)

        for b in (self.btn_validate, self.btn_reject, self.btn_comment):
            actions.addWidget(b)
        actions.addStretch()
        root.addLayout(actions)

    # ── Data ──────────────────────────────────────────────────────────────────

    def refresh(self) -> None:
        try:
            rows = self.db.get_fraud_events(self.session_id) or []
        except Exception as exc:
            QMessageBox.warning(self, "DB", f"Erreur lecture fraude : {exc}")
            rows = []
        self._cached_rows = rows
        self._apply_filter()
        self._update_summary()

    def _apply_filter(self) -> None:
        level_f  = self.combo_level.currentData()
        status_f = self.combo_status.currentData()

        filtered = [
            r for r in self._cached_rows
            if (level_f  is None or r.get("risk_level")        == level_f)
            and (status_f is None or r.get("statut_validation") == status_f)
        ]
        self._render_rows(filtered)

    def _render_rows(self, rows: list) -> None:
        self.table.setRowCount(0)
        for r in rows:
            row_idx = self.table.rowCount()
            self.table.insertRow(row_idx)

            ts  = str(r.get("timestamp", ""))
            hms = ts[11:19] if len(ts) >= 19 else ts     # HH:MM:SS

            cells = [
                str(r.get("id",              "")),
                hms,
                str(r.get("nom",             "")),
                str(r.get("fraud_type",      "")),
                str(r.get("risk_level",      "")),
                f"{float(r.get('confidence', 0)):.0%}",
                str(r.get("statut_validation", "")),
                str(r.get("validateur",        "") or ""),
                str(r.get("date_validation",   "") or ""),
            ]
            for col, val in enumerate(cells):
                item = QTableWidgetItem(val)
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)

                # Level column colour
                if col == 4:
                    c = _LEVEL_COLOR.get(val, "#cccccc")
                    item.setForeground(QColor(c))
                    f = item.font(); f.setBold(True); item.setFont(f)

                # Status column colour
                if col == 6:
                    c = _STATUS_COLOR.get(val, "#cccccc")
                    item.setForeground(QColor(c))

                self.table.setItem(row_idx, col, item)

            # Stash full row on ID cell for actions
            self.table.item(row_idx, 0).setData(
                Qt.ItemDataRole.UserRole, r
            )

        self.lbl_count.setText(
            f"({self.table.rowCount()}/{len(self._cached_rows)})"
        )

    def _update_summary(self) -> None:
        total   = len(self._cached_rows)
        pending = sum(
            1 for r in self._cached_rows
            if r.get("statut_validation") == FRAUD_VALIDATION_STATUS_PENDING
        )
        high    = sum(1 for r in self._cached_rows if r.get("risk_level") == "High")
        self.lbl_summary.setText(
            f"Total : {total}   ·   "
            f"En attente : {pending}   ·   "
            f"High risk : {high}"
        )

    # ── Actions ───────────────────────────────────────────────────────────────

    def _selected_row(self) -> Optional[dict]:
        rows = self.table.selectionModel().selectedRows()
        if not rows:
            return None
        item = self.table.item(rows[0].row(), 0)
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    def _set_status(self, status: str) -> None:
        row = self._selected_row()
        if row is None:
            QMessageBox.information(
                self, "Sélection", "Sélectionnez d'abord un incident."
            )
            return
        comment, ok = QInputDialog.getText(
            self, "Commentaire", "Commentaire (optionnel) :"
        )
        if not ok:
            return
        try:
            self.db.update_fraud_event_status(
                event_id  = int(row["id"]),
                status    = status,
                comment   = comment.strip(),
                validator = self.validator_name,
            )
        except Exception as exc:
            QMessageBox.warning(self, "DB", f"Mise à jour échouée : {exc}")
            return
        self.refresh()

    def _add_comment(self) -> None:
        row = self._selected_row()
        if row is None:
            return
        comment, ok = QInputDialog.getMultiLineText(
            self, "Commentaire",
            f"Commentaire de {self.validator_name} :"
        )
        if not ok or not comment.strip():
            return
        try:
            self.db.update_fraud_event_status(
                event_id  = int(row["id"]),
                status    = str(row.get("statut_validation",
                                        FRAUD_VALIDATION_STATUS_PENDING)),
                comment   = f"[{self.validator_name}] {comment.strip()}",
                validator = self.validator_name,
            )
        except Exception as exc:
            QMessageBox.warning(self, "DB", f"Commentaire échoué : {exc}")
            return
        self.refresh()


# ── Public dialog (gated by professor auth) ───────────────────────────────────

class FraudValidationDialog(QDialog):
    """
    Top-level dialog that gates access via professor authentication
    (Q19 — same pattern as Phase 1's qt_validation_ui.py).

    Opens _FraudEventsPanel after successful auth.
    Called from FraudTab._on_review_clicked().
    """

    def __init__(
        self,
        db:         "Database",
        session_id: str,
        parent:     Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(
            f"Validation Fraude — Session {session_id}"
        )
        self.resize(1100, 660)
        self.setModal(True)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)

        # Auth gate: reuse Phase 1's authenticate_prof_only (Q19)
        validator_name = authenticate_prof_only(db, parent=self)
        if not validator_name:
            # Professor cancelled or auth failed — close immediately
            from PyQt6.QtCore import QTimer
            QTimer.singleShot(0, self.reject)
            return

        # Auth passed — build the review panel
        root.addWidget(
            _build_header(validator_name, session_id)
        )
        self._panel = _FraudEventsPanel(
            db, session_id, validator_name, parent=self
        )
        root.addWidget(self._panel, 1)

        # Close button
        close_row = QHBoxLayout()
        close_row.addStretch()
        btn_close = QPushButton("Fermer")
        btn_close.clicked.connect(self.accept)
        close_row.addWidget(btn_close)
        root.addLayout(close_row)

        # Status bar label
        sb = QLabel(
            f"Session : {session_id}   ·   Validateur : {validator_name}"
        )
        sb.setStyleSheet(
            "color:#9aa0a6; font-size:11px; "
            f"border-top:1px solid #2a2a2f; padding:4px 8px;"
        )
        root.addWidget(sb)


def _build_header(validator_name: str, session_id: str) -> QWidget:
    """Coloured header banner showing who is reviewing which session."""
    w = QWidget()
    w.setStyleSheet("background:#16161a; border-bottom:1px solid #2a2a2f;")
    layout = QHBoxLayout(w)
    layout.setContentsMargins(12, 6, 12, 6)

    icon  = QLabel("⚠")
    icon.setStyleSheet("color:#e07a20; font-size:18px;")
    title = QLabel(
        f"Validation des alertes de fraude  ·  Session {session_id}"
    )
    f = QFont(); f.setPointSize(13); f.setBold(True)
    title.setFont(f)
    title.setStyleSheet("color:#e6e6e6;")

    prof = QLabel(f"Validateur : {validator_name}")
    prof.setStyleSheet("color:#9aa0a6; font-size:11px;")

    layout.addWidget(icon)
    layout.addWidget(title)
    layout.addStretch()
    layout.addWidget(prof)
    return w
