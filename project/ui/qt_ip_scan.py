"""
LAN scanner for IP Webcam streams.

Probes 192.168.1.X (or whatever subnet the host machine is on) for the
"IP Webcam" Android app's signature endpoint :  http://<ip>:8080/

Returns a list of (ip, friendly_label) tuples for every host that responded
within `timeout`. Concurrent — uses ThreadPoolExecutor so the whole /24
finishes in ~3-5 s on a typical home network.

Usage :
  from ui.qt_ip_scan import scan_lan_for_ip_webcam, IPScanDialog

  found = scan_lan_for_ip_webcam(timeout=2.0)        # plain function call
  dlg = IPScanDialog(parent); dlg.exec()             # Qt UI for picking one
"""

from __future__ import annotations

import socket
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import List, Optional, Tuple

from PyQt6.QtCore import Qt, QThread, pyqtSignal
from PyQt6.QtWidgets import (
    QDialog, QDialogButtonBox, QHBoxLayout, QLabel, QListWidget, QListWidgetItem,
    QProgressBar, QPushButton, QVBoxLayout,
)


def _local_subnet() -> Optional[str]:
    """Return e.g. '192.168.1' from this host's primary IPv4. None on failure."""
    try:
        # Trick to find the outgoing interface IP without actually sending.
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.connect(("8.8.8.8", 80))
            ip = s.getsockname()[0]
        finally:
            s.close()
        parts = ip.split(".")
        if len(parts) == 4:
            return ".".join(parts[:3])
    except Exception:
        pass
    return None


def _probe(ip: str, port: int = 8080, timeout: float = 0.7) -> Optional[Tuple[str, str]]:
    """
    Hit http://<ip>:<port>/ ; if it responds and looks like IP Webcam, return
    (ip, friendly_label). Otherwise None.
    """
    url = f"http://{ip}:{port}/"
    try:
        req = urllib.request.Request(url, method="GET")
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            ctype = resp.headers.get("Content-Type", "")
            body = resp.read(2048).decode("utf-8", errors="replace")
            # IP Webcam landing page contains "IP Webcam" title or "videofeed" link
            looks_like = (
                "IP Webcam" in body
                or "video" in body.lower()
                or "html" in ctype.lower()
            )
            if looks_like:
                # Look for an explicit name in the page
                if "<title>" in body:
                    title = body.split("<title>", 1)[1].split("</title>", 1)[0].strip()
                    title = title[:60]
                else:
                    title = "MJPEG server"
                return ip, title
    except (urllib.error.URLError, socket.timeout, ConnectionError, OSError):
        return None
    except Exception:
        return None
    return None


def scan_lan_for_ip_webcam(
    subnet: Optional[str] = None,
    port: int = 8080,
    timeout: float = 1.0,
    max_workers: int = 64,
) -> List[Tuple[str, str]]:
    """
    Synchronous scan of subnet.X (1..254). Returns the list of responders.
    """
    base = subnet or _local_subnet()
    if not base:
        return []

    found: List[Tuple[str, str]] = []
    targets = [f"{base}.{i}" for i in range(1, 255)]
    with ThreadPoolExecutor(max_workers=max_workers) as ex:
        futs = [ex.submit(_probe, ip, port, timeout) for ip in targets]
        for f in as_completed(futs):
            r = f.result()
            if r:
                found.append(r)
    found.sort()
    return found


# ────────────────────── Qt async + dialog ──────────────────────

class IPScanThread(QThread):
    """Run the scan in a thread so the dialog stays responsive."""

    progress = pyqtSignal(int, int)            # (done, total)
    found = pyqtSignal(str, str)               # (ip, label)
    finished_ok = pyqtSignal(int)              # total_found

    def __init__(self, subnet: Optional[str] = None, port: int = 8080,
                 timeout: float = 1.0, parent=None):
        super().__init__(parent)
        self.subnet = subnet
        self.port = port
        self.timeout = timeout

    def run(self):
        base = self.subnet or _local_subnet()
        if not base:
            self.finished_ok.emit(0)
            return
        targets = [f"{base}.{i}" for i in range(1, 255)]
        total = len(targets)
        done = 0
        n_found = 0
        with ThreadPoolExecutor(max_workers=64) as ex:
            futs = {ex.submit(_probe, ip, self.port, self.timeout): ip
                    for ip in targets}
            for f in as_completed(futs):
                done += 1
                self.progress.emit(done, total)
                r = f.result()
                if r:
                    self.found.emit(r[0], r[1])
                    n_found += 1
        self.finished_ok.emit(n_found)


class IPScanDialog(QDialog):
    """Qt dialog : 'Scan' → live list of found cameras → user picks one."""

    def __init__(self, port: int = 8080, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Scanner le réseau pour caméras IP Webcam")
        self.setMinimumSize(520, 380)
        self.port = port
        self.picked_url: Optional[str] = None

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 20, 20, 20)
        root.setSpacing(10)

        title = QLabel("Caméras IP détectées sur le réseau local")
        title.setStyleSheet("color:#e6e6e6; font-size:14px; font-weight:600;")
        root.addWidget(title)

        sub = QLabel(
            "Cliquer sur Démarrer pour scanner 192.168.x.1 → 192.168.x.254 "
            f"sur le port {port} (~5 s).\nDouble-clic sur une entrée pour la copier "
            "dans le presse-papier."
        )
        sub.setStyleSheet("color:#9aa0a6; font-size:11px;")
        sub.setWordWrap(True)
        root.addWidget(sub)

        self.btn_scan = QPushButton("▶ Démarrer le scan")
        self.btn_scan.clicked.connect(self.start_scan)
        root.addWidget(self.btn_scan)

        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 254)
        self.progress_bar.setValue(0)
        root.addWidget(self.progress_bar)

        self.list = QListWidget()
        self.list.itemDoubleClicked.connect(self._pick)
        root.addWidget(self.list, 1)

        self.status = QLabel("")
        self.status.setStyleSheet("color:#9aa0a6; font-size:11px;")
        root.addWidget(self.status)

        bb = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok |
            QDialogButtonBox.StandardButton.Cancel
        )
        bb.button(QDialogButtonBox.StandardButton.Ok).setText("Utiliser sélection")
        bb.button(QDialogButtonBox.StandardButton.Cancel).setText("Annuler")
        bb.accepted.connect(self._on_ok)
        bb.rejected.connect(self.reject)
        root.addWidget(bb)

        self._scan_thread: Optional[IPScanThread] = None

    def start_scan(self):
        self.list.clear()
        self.btn_scan.setEnabled(False)
        self.btn_scan.setText("Scan en cours…")
        self.status.setText("Recherche…")
        self._scan_thread = IPScanThread(port=self.port)
        self._scan_thread.progress.connect(self._on_progress)
        self._scan_thread.found.connect(self._on_found)
        self._scan_thread.finished_ok.connect(self._on_done)
        self._scan_thread.start()

    def _on_progress(self, done: int, total: int):
        self.progress_bar.setMaximum(total)
        self.progress_bar.setValue(done)

    def _on_found(self, ip: str, label: str):
        url = f"http://{ip}:{self.port}/video"
        item = QListWidgetItem(f"  ●  {ip}      {label}")
        item.setData(Qt.ItemDataRole.UserRole, url)
        self.list.addItem(item)

    def _on_done(self, n_found: int):
        self.btn_scan.setEnabled(True)
        self.btn_scan.setText("▶ Re-scanner")
        if n_found == 0:
            self.status.setText(
                "Aucune caméra trouvée. Vérifie que l'app IP Webcam est bien démarrée et "
                "que le PC est sur le même Wi-Fi."
            )
        else:
            self.status.setText(f"{n_found} caméra(s) trouvée(s).")

    def _pick(self, item: QListWidgetItem):
        self.picked_url = item.data(Qt.ItemDataRole.UserRole)
        self.accept()

    def _on_ok(self):
        items = self.list.selectedItems()
        if items:
            self.picked_url = items[0].data(Qt.ItemDataRole.UserRole)
        self.accept()

    def closeEvent(self, ev):
        if self._scan_thread is not None and self._scan_thread.isRunning():
            self._scan_thread.requestInterruption()
            self._scan_thread.quit()
            self._scan_thread.wait(2000)
        super().closeEvent(ev)


def pick_camera_from_lan(parent=None) -> Optional[str]:
    """One-shot helper : open the dialog, return picked URL or None."""
    dlg = IPScanDialog(parent=parent)
    if dlg.exec() == QDialog.DialogCode.Accepted:
        return dlg.picked_url
    return None
