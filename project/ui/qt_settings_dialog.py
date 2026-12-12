"""
Settings dialog — live tuning of recognition / engagement / camera thresholds.

Reads the current value from `config.settings` and `config.concentration_settings`
(which themselves load from `.env`). On save :
  1. Writes the updated values back to the project's `.env` file
  2. Updates the in-process module attributes so changes apply immediately
     (without restarting the app — see APPLY_TO_RUNTIME table for which keys
     are picked up live and which need a restart)

Some values are picked up immediately by reading the settings module on every
update (e.g. by the Qt window when reading session timeouts). Others are
captured at thread start (FACE_SCALE, PROCESS_EVERY_N_FRAMES) — those will
take effect on the next session, the dialog flags them clearly.
"""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import List, Tuple

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import (
    QCheckBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout, QHBoxLayout,
    QLabel, QLineEdit, QMessageBox, QSpinBox, QTabWidget, QVBoxLayout, QWidget,
)


# ──────────────── Schema : key, label, type, range, group, restart? ────────────

class _Setting:
    __slots__ = ("key", "label", "kind", "vmin", "vmax", "step", "group", "restart")

    def __init__(self, key, label, kind, vmin=None, vmax=None,
                 step=None, group="General", restart=False):
        self.key = key
        self.label = label
        self.kind = kind            # "int" | "float" | "bool" | "str"
        self.vmin = vmin
        self.vmax = vmax
        self.step = step
        self.group = group
        self.restart = restart


_SCHEMA: List[_Setting] = [
    # Recognition
    _Setting("RECOGNITION_TOLERANCE_STRICT", "Tolérance — Strict", "float",
             0.1, 0.6, 0.01, "Recognition", restart=True),
    _Setting("RECOGNITION_TOLERANCE_NORMAL", "Tolérance — Normal", "float",
             0.1, 0.7, 0.01, "Recognition", restart=True),
    _Setting("RECOGNITION_TOLERANCE_LOOSE",  "Tolérance — Loose", "float",
             0.1, 0.8, 0.01, "Recognition", restart=True),
    _Setting("MIN_CONFIDENCE_FOR_TRACKING",  "Min confidence (tracking)", "float",
             0.0, 1.0, 0.01, "Recognition"),
    _Setting("MIN_FACE_SIZE",                "Min face size (px)", "int",
             20, 200, 1, "Recognition"),

    # Performance — split par module pour clarté
    _Setting("FACE_SCALE",                   "Face scale (Présence)", "float",
             0.1, 1.0, 0.05, "Présence", restart=True),
    _Setting("PROCESS_EVERY_N_FRAMES",       "Frame skip (Présence)", "int",
             1, 30, 1, "Présence", restart=True),
    _Setting("CONC_FACE_SCALE",              "Face scale (Concentration)", "float",
             0.2, 1.0, 0.05, "Concentration", restart=True),
    _Setting("CONC_PROCESS_EVERY_N_FRAMES",  "Frame skip (Concentration)", "int",
             1, 15, 1, "Concentration", restart=True),

    # Concentration thresholds
    _Setting("ENGAGEMENT_HIGH_THRESHOLD",    "Engagement HIGH ≥", "int",
             50, 90, 1, "Concentration"),
    _Setting("ENGAGEMENT_MEDIUM_THRESHOLD",  "Engagement MEDIUM ≥", "int",
             20, 60, 1, "Concentration"),
    _Setting("ENGAGEMENT_LOW_THRESHOLD",     "Engagement LOW ≥", "int",
             0, 30, 1, "Concentration"),
    _Setting("EAR_OPEN_THRESHOLD",           "EAR open >", "float",
             0.10, 0.35, 0.01, "Concentration"),
    _Setting("EAR_CLOSED_THRESHOLD",         "EAR closed <", "float",
             0.08, 0.30, 0.01, "Concentration"),
    _Setting("DROWSINESS_DURATION_THRESHOLD","Drowsiness threshold (s)", "int",
             5, 60, 1, "Concentration"),
    _Setting("DISTRACTION_DURATION_THRESHOLD","Distraction threshold (s)", "int",
             10, 120, 1, "Concentration"),
    _Setting("PHONE_DURATION_THRESHOLD",     "Phone threshold (s)", "int",
             5, 60, 1, "Concentration"),
    _Setting("SUSTAINED_FOCUS_THRESHOLD",    "Sustained focus (s)", "int",
             30, 600, 5, "Concentration"),
    _Setting("CAMERA_HORIZONTAL_FOV",        "Camera FOV (°)", "float",
             40.0, 120.0, 1.0, "Concentration", restart=True),

    # Session
    _Setting("COURSE_SESSION_DURATION_MINUTES",  "Cours session (min)", "int",
             1, 300, 1, "Session"),
    _Setting("COURSE_PAUSE_DURATION_MINUTES",    "Cours pause (min)", "float",
             0.0, 60.0, 0.5, "Session"),
    _Setting("COURSE_LATE_THRESHOLD_MINUTES",    "Cours seuil LATE (min)  *≤25%", "int",
             0, 60, 1, "Session"),
    _Setting("EXAM_SESSION_DURATION_MINUTES",    "Examen (min)", "int",
             1, 480, 5, "Session"),
    _Setting("EXAM_LATE_THRESHOLD_MINUTES",      "Examen seuil LATE (min)", "int",
             0, 480, 1, "Session"),

    # Retention
    _Setting("DATA_RETENTION_DAYS",          "Data retention (days)", "int",
             1, 365, 1, "Maintenance"),
    _Setting("AUTO_CLEANUP_ON_STARTUP",       "Auto-cleanup on startup", "bool",
             group="Maintenance"),
]


def _resolve_env_path() -> Path:
    """Project root .env file."""
    here = Path(__file__).resolve().parent.parent.parent
    return here / ".env"


def _read_env_file(p: Path) -> dict:
    if not p.exists():
        return {}
    out = {}
    for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if "=" not in line:
            continue
        k, _, v = line.partition("=")
        out[k.strip()] = v.strip()
    return out


def _write_env_file(p: Path, updates: dict):
    """Update the existing .env file in place; preserve comments + ordering."""
    if p.exists():
        original = p.read_text(encoding="utf-8", errors="replace").splitlines()
    else:
        original = []
    seen = set()
    out_lines = []
    for line in original:
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            out_lines.append(line)
            continue
        k, _, _v = stripped.partition("=")
        k = k.strip()
        if k in updates:
            out_lines.append(f"{k}={updates[k]}")
            seen.add(k)
        else:
            out_lines.append(line)
    # Append new keys at the end
    appended = [k for k in updates if k not in seen]
    if appended:
        out_lines.append("")
        out_lines.append("# Added by SettingsDialog")
        for k in appended:
            out_lines.append(f"{k}={updates[k]}")
    p.write_text("\n".join(out_lines) + "\n", encoding="utf-8")


def _current_value(setting: _Setting):
    """Read the current effective value from the loaded settings modules."""
    import config.settings as s1
    import config.concentration_settings as s2
    for mod in (s1, s2):
        if hasattr(mod, setting.key):
            return getattr(mod, setting.key)
    return None


def _apply_runtime(updates: dict):
    """Reflect changes on already-imported modules so subsequent code uses them."""
    import config.settings as s1
    import config.concentration_settings as s2
    for mod in (s1, s2):
        for k, v in updates.items():
            if not hasattr(mod, k):
                continue
            current = getattr(mod, k)
            try:
                if isinstance(current, bool):
                    setattr(mod, k, str(v).lower() in ("true", "1", "yes", "y"))
                elif isinstance(current, int):
                    setattr(mod, k, int(float(v)))
                elif isinstance(current, float):
                    setattr(mod, k, float(v))
                else:
                    setattr(mod, k, v)
            except Exception:
                pass


# ────────────────────────────── Dialog ─────────────────────────────

class SettingsDialog(QDialog):
    """
    Tabbed editor over the schema. OK = save to .env + apply to runtime.
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Paramètres")
        self.setMinimumSize(560, 520)
        self._widgets = {}            # key → editing widget
        self._build()

    def _build(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(8)

        title = QLabel("Paramètres")
        f = QFont()
        f.setPointSize(14)
        f.setBold(True)
        title.setFont(f)
        title.setStyleSheet("color:#e6e6e6;")
        root.addWidget(title)

        sub = QLabel(
            "Les valeurs marquées (restart) prennent effet à la prochaine session.\n"
            "Les autres sont appliquées immédiatement."
        )
        sub.setStyleSheet("color:#9aa0a6; font-size:11px;")
        sub.setWordWrap(True)
        root.addWidget(sub)

        self.tabs = QTabWidget()
        # Group settings by their `group` attribute, preserving _SCHEMA order
        groups: List[Tuple[str, List[_Setting]]] = []
        for s in _SCHEMA:
            if not groups or groups[-1][0] != s.group:
                groups.append((s.group, []))
            groups[-1][1].append(s)
        for name, items in groups:
            self.tabs.addTab(self._build_tab(items), name)
        root.addWidget(self.tabs, 1)

        bb = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok |
            QDialogButtonBox.StandardButton.Cancel |
            QDialogButtonBox.StandardButton.RestoreDefaults
        )
        bb.button(QDialogButtonBox.StandardButton.Ok).setText("Sauvegarder")
        bb.button(QDialogButtonBox.StandardButton.Cancel).setText("Annuler")
        bb.button(QDialogButtonBox.StandardButton.RestoreDefaults).setText("Lire .env")
        bb.accepted.connect(self._on_save)
        bb.rejected.connect(self.reject)
        bb.button(QDialogButtonBox.StandardButton.RestoreDefaults).clicked.connect(
            self._reload_from_env
        )
        root.addWidget(bb)

    def _build_tab(self, items: List[_Setting]) -> QWidget:
        page = QWidget()
        form = QFormLayout(page)
        form.setHorizontalSpacing(20)
        form.setVerticalSpacing(6)
        for s in items:
            label_widget = QLabel(s.label + (" *" if s.restart else ""))
            label_widget.setStyleSheet(
                "color:#e6e6e6;" + (" border-bottom: 1px dashed #ffcc33;"
                                    if s.restart else "")
            )
            label_widget.setToolTip(
                "Valeur appliquée à la prochaine session"
                if s.restart else "Appliqué immédiatement"
            )
            edit = self._make_editor(s)
            self._widgets[s.key] = edit
            form.addRow(label_widget, edit)
        return page

    def _make_editor(self, s: _Setting):
        cur = _current_value(s)
        if s.kind == "bool":
            w = QCheckBox()
            if cur is not None:
                w.setChecked(bool(cur))
            return w
        if s.kind == "int":
            w = QSpinBox()
            w.setMinimum(int(s.vmin or 0))
            w.setMaximum(int(s.vmax or 100000))
            if s.step:
                w.setSingleStep(int(s.step))
            if cur is not None:
                try:
                    w.setValue(int(cur))
                except Exception:
                    pass
            return w
        if s.kind == "float":
            w = QDoubleSpinBox()
            w.setMinimum(float(s.vmin or 0.0))
            w.setMaximum(float(s.vmax or 100.0))
            if s.step:
                w.setSingleStep(float(s.step))
            w.setDecimals(2)
            if cur is not None:
                try:
                    w.setValue(float(cur))
                except Exception:
                    pass
            return w
        # string fallback
        w = QLineEdit()
        if cur is not None:
            w.setText(str(cur))
        return w

    # ──────────── actions ────────────

    def _reload_from_env(self):
        path = _resolve_env_path()
        env = _read_env_file(path)
        for s in _SCHEMA:
            w = self._widgets.get(s.key)
            if w is None or s.key not in env:
                continue
            v = env[s.key]
            try:
                if s.kind == "bool":
                    w.setChecked(v.lower() in ("true", "1", "yes"))
                elif s.kind == "int":
                    w.setValue(int(float(v)))
                elif s.kind == "float":
                    w.setValue(float(v))
                else:
                    w.setText(v)
            except Exception:
                pass

    def _collect(self) -> dict:
        out = {}
        for s in _SCHEMA:
            w = self._widgets.get(s.key)
            if w is None:
                continue
            if s.kind == "bool":
                out[s.key] = "true" if w.isChecked() else "false"
            elif s.kind == "int":
                out[s.key] = str(w.value())
            elif s.kind == "float":
                out[s.key] = str(w.value())
            else:
                out[s.key] = w.text().strip()
        return out

    def _on_save(self):
        updates = self._collect()
        # ── Validation : COURSE_LATE_THRESHOLD ≤ 25% de COURSE_SESSION_DURATION ──
        try:
            cours_dur = int(updates.get("COURSE_SESSION_DURATION_MINUTES", "0"))
            cours_late = int(updates.get("COURSE_LATE_THRESHOLD_MINUTES", "0"))
            if cours_dur > 0 and cours_late > 0:
                max_allowed = max(1, int(cours_dur * 0.25))
                if cours_late > max_allowed:
                    QMessageBox.critical(
                        self, "Seuil LATE invalide",
                        f"Le seuil LATE Cours ({cours_late} min) ne peut pas "
                        f"dépasser 25% de la durée Cours ({cours_dur} min "
                        f"→ max = {max_allowed} min).",
                    )
                    return
        except Exception:
            pass

        path = _resolve_env_path()
        try:
            _write_env_file(path, updates)
        except Exception as e:
            QMessageBox.critical(self, "Erreur",
                                 f"Impossible d'écrire le fichier .env :\n{e}")
            return
        try:
            _apply_runtime(updates)
        except Exception:
            pass
        self.accept()


def open_settings_dialog(parent=None) -> bool:
    """One-shot helper. Returns True if the user saved."""
    dlg = SettingsDialog(parent)
    return dlg.exec() == QDialog.DialogCode.Accepted
