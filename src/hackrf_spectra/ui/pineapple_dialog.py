"""Fenêtre « Pineapple en direct » : lance un scan Recon et importe ses résultats dans la mission."""

from __future__ import annotations

import datetime as _dt
import json
import tempfile
import threading
import time
from pathlib import Path
from typing import Callable, Optional

from PySide6 import QtCore, QtWidgets

from ..hw.pineapple import BANDS, DEFAULT_HOST, DEFAULT_PORT, PineappleClient, PineappleError, \
    estimate_clock_offset, run_recon


class PineappleDialog(QtWidgets.QDialog):
    """Le scan tourne dans un fil séparé ; l'import se fait dans le fil de l'interface."""

    def __init__(self, parent: Optional[QtWidgets.QWidget], zones: list[str], zone: str,
                 do_import: Callable[[str, str, float], str],
                 client_factory: Callable[[str, int], PineappleClient] = lambda h, p: PineappleClient(h, p),
                 settings: Optional[QtCore.QSettings] = None):
        super().__init__(parent)
        self.setWindowTitle("WiFi Pineapple Mark VII en direct (Recon, réception seule)")
        self._do_import = do_import
        self._client_factory = client_factory
        self._settings = settings
        self._thread: Optional[threading.Thread] = None
        self._cancel = threading.Event()
        self._progress = ""
        self._result: Optional[tuple] = None
        self.report = ""
        form = QtWidgets.QFormLayout(self)
        info = QtWidgets.QLabel("Le Pineapple est branché au PC par son câble USB-C. Le logiciel lance seulement "
                                "un scan Recon (écoute des réseaux et appareils Wi-Fi) et lit ses résultats : "
                                "aucune fonction PineAP ni désauthentification.")
        info.setWordWrap(True)
        form.addRow(info)
        self.host = QtWidgets.QLineEdit(self._recall("pineapple/host", DEFAULT_HOST))
        self.port = QtWidgets.QSpinBox()
        self.port.setRange(1, 65535)
        self.port.setValue(int(self._recall("pineapple/port", str(DEFAULT_PORT))))
        row = QtWidgets.QHBoxLayout()
        row.addWidget(self.host, 1)
        row.addWidget(QtWidgets.QLabel("port"))
        row.addWidget(self.port)
        form.addRow("Adresse", row)
        self.user = QtWidgets.QLineEdit(self._recall("pineapple/user", "root"))
        form.addRow("Identifiant", self.user)
        self.password = QtWidgets.QLineEdit()
        self.password.setEchoMode(QtWidgets.QLineEdit.Password)
        self.password.setToolTip("Le mot de passe de l'interface du Pineapple. Il n'est pas enregistré.")
        form.addRow("Mot de passe", self.password)
        self.zone = QtWidgets.QComboBox()
        self.zone.setEditable(True)
        self.zone.addItems(zones)
        self.zone.setEditText(zone)
        form.addRow("Zone", self.zone)
        self.duration = QtWidgets.QSpinBox()
        self.duration.setRange(15, 600)
        self.duration.setValue(int(self._recall("pineapple/duration", "60")))
        self.duration.setSuffix(" s")
        form.addRow("Durée du scan", self.duration)
        self.band = QtWidgets.QComboBox()
        for label, value in BANDS.items():
            self.band.addItem(label, value)
        self.band.setCurrentIndex(2)
        form.addRow("Bandes", self.band)
        self.status = QtWidgets.QLabel()
        self.status.setWordWrap(True)
        form.addRow(self.status)
        self.buttons = QtWidgets.QDialogButtonBox()
        self.start_button = self.buttons.addButton("Lancer le scan", QtWidgets.QDialogButtonBox.AcceptRole)
        self.close_button = self.buttons.addButton("Fermer", QtWidgets.QDialogButtonBox.RejectRole)
        self.buttons.accepted.connect(self.start_scan)
        self.buttons.rejected.connect(self._on_close)
        form.addRow(self.buttons)
        self._timer = QtCore.QTimer(self)
        self._timer.setInterval(200)
        self._timer.timeout.connect(self._poll)

    def _recall(self, key: str, default: str) -> str:
        return str(self._settings.value(key, default)) if self._settings is not None else default

    def _remember(self) -> None:
        if self._settings is None:
            return
        self._settings.setValue("pineapple/host", self.host.text().strip())
        self._settings.setValue("pineapple/port", self.port.value())
        self._settings.setValue("pineapple/user", self.user.text().strip())
        self._settings.setValue("pineapple/duration", self.duration.value())

    @property
    def running(self) -> bool:
        return self._thread is not None

    def start_scan(self) -> str:
        """Lance le scan ; renvoie un message d'erreur (vide si le scan démarre)."""
        if self.running:
            return ""
        zone = self.zone.currentText().strip()
        if not zone:
            self.status.setText("Indiquez la zone (pièce) du scan.")
            return self.status.text()
        try:
            client = self._client_factory(self.host.text(), self.port.value())
        except PineappleError as exc:
            self.status.setText(str(exc))
            return str(exc)
        self._remember()
        user, password = self.user.text().strip(), self.password.text()
        seconds, band = self.duration.value(), self.band.currentData()
        self._cancel.clear()
        self._result = None
        self._progress = "Connexion au Pineapple…"

        def work():
            try:
                client.login(user, password)
                scan_id, data = run_recon(client, seconds, band, progress=self._set_progress,
                                          cancelled=self._cancel.is_set)
                self._result = ("ok", scan_id, data, time.time())
            except PineappleError as exc:
                self._result = ("error", str(exc))

        self._thread = threading.Thread(target=work, name="pineapple", daemon=True)
        self._thread.start()
        for w in (self.host, self.port, self.user, self.password, self.zone, self.duration, self.band):
            w.setEnabled(False)
        self.start_button.setEnabled(False)
        self.close_button.setText("Interrompre")
        self._timer.start()
        self._poll()
        return ""

    def _set_progress(self, text: str) -> None:
        self._progress = text

    def _poll(self) -> None:
        self.status.setText(self._progress)
        if self._thread is None or self._thread.is_alive():
            return
        self._thread = None
        self._timer.stop()
        for w in (self.host, self.port, self.user, self.password, self.zone, self.duration, self.band):
            w.setEnabled(True)
        self.start_button.setEnabled(True)
        self.close_button.setText("Fermer")
        result = self._result
        if result is None or result[0] == "error":
            self.report = f"Échec : {result[1] if result else 'erreur inconnue'}"
            self.status.setText(self.report)
            return
        _, scan_id, data, now = result
        offset = estimate_clock_offset(data, now) or 0.0
        stamp = _dt.datetime.now().strftime("%Y-%m-%d_%H%M%S")
        tmp = Path(tempfile.mkdtemp(prefix="pineapple-"))
        path = tmp / f"pineapple-recon_{stamp}_scan{scan_id}.json"
        path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        try:
            text = self._do_import(str(path), self.zone.currentText().strip(), offset)
        except (OSError, ValueError) as exc:
            self.report = f"Scan terminé mais import impossible : {exc}"
            self.status.setText(self.report)
            return
        finally:
            path.unlink(missing_ok=True)
            tmp.rmdir()
        if offset:
            text += (f" L'horloge du Pineapple avançait de {offset:.0f} s : corrigé." if offset > 0 else
                     f" L'horloge du Pineapple retardait de {-offset:.0f} s : corrigé.")
        self.report = text
        self.status.setText(text)

    def wait(self, timeout: float = 10.0) -> None:
        """Pour les tests : attend la fin du scan et traite le résultat."""
        end = time.monotonic() + timeout
        while self._thread is not None and time.monotonic() < end:
            time.sleep(0.02)
            self._poll()

    def _on_close(self) -> None:
        if self.running:
            self._cancel.set()
            self._progress = "Interruption du scan…"
            return
        self.reject()
