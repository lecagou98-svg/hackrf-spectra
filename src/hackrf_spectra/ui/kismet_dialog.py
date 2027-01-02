"""Fenêtre « Kismet en direct » : relève les appareils vus par Kismet et les importe dans la mission."""

from __future__ import annotations

import datetime as _dt
import json
import tempfile
import threading
import time
from pathlib import Path
from typing import Callable, Optional

from PySide6 import QtCore, QtWidgets

from ..hw.kismet import DEFAULT_HOST, DEFAULT_PORT, KismetClient, KismetError, run_listen


class KismetDialog(QtWidgets.QDialog):
    """L'écoute tourne dans un fil séparé ; l'import se fait dans le fil de l'interface."""

    def __init__(self, parent: Optional[QtWidgets.QWidget], zones: list[str], zone: str,
                 do_import: Callable[[str, str, float], str],
                 client_factory: Callable[[str, int], KismetClient] = lambda h, p: KismetClient(h, p),
                 settings: Optional[QtCore.QSettings] = None, listen: Callable = run_listen):
        super().__init__(parent)
        self.setWindowTitle("Kismet en direct (lecture seule)")
        self._do_import = do_import
        self._client_factory = client_factory
        self._settings = settings
        self._listen = listen
        self._thread: Optional[threading.Thread] = None
        self._cancel = threading.Event()
        self._progress = ""
        self._result: Optional[tuple] = None
        self.report = ""
        form = QtWidgets.QFormLayout(self)
        info = QtWidgets.QLabel("Kismet tourne sur un Raspberry Pi ou un PC Linux placé dans la pièce. Le logiciel "
                                "lit seulement les appareils qu'il entend pendant la durée choisie ; il ne change "
                                "rien à ses réglages. La liaison n'est pas chiffrée : câble Ethernet direct "
                                "conseillé, jamais le réseau du client.")
        info.setWordWrap(True)
        form.addRow(info)
        self.host = QtWidgets.QLineEdit(self._recall("kismet/host", DEFAULT_HOST))
        self.port = QtWidgets.QSpinBox()
        self.port.setRange(1, 65535)
        self.port.setValue(int(self._recall("kismet/port", str(DEFAULT_PORT))))
        row = QtWidgets.QHBoxLayout()
        row.addWidget(self.host, 1)
        row.addWidget(QtWidgets.QLabel("port"))
        row.addWidget(self.port)
        form.addRow("Adresse", row)
        self.user = QtWidgets.QLineEdit(self._recall("kismet/user", ""))
        form.addRow("Identifiant", self.user)
        self.password = QtWidgets.QLineEdit()
        self.password.setEchoMode(QtWidgets.QLineEdit.Password)
        self.password.setToolTip("Le mot de passe choisi au premier lancement de Kismet. Il n'est pas enregistré.")
        form.addRow("Mot de passe", self.password)
        self.api_key = QtWidgets.QLineEdit()
        self.api_key.setEchoMode(QtWidgets.QLineEdit.Password)
        self.api_key.setPlaceholderText("facultatif, remplace le mot de passe")
        self.api_key.setToolTip("Clé d'API Kismet de rôle « readonly » : elle ne permet que la lecture. "
                                "Elle n'est pas enregistrée.")
        form.addRow("Clé d'API", self.api_key)
        self.zone = QtWidgets.QComboBox()
        self.zone.setEditable(True)
        self.zone.addItems(zones)
        self.zone.setEditText(zone)
        form.addRow("Zone", self.zone)
        self.duration = QtWidgets.QSpinBox()
        self.duration.setRange(15, 3600)
        self.duration.setValue(int(self._recall("kismet/duration", "120")))
        self.duration.setSuffix(" s")
        form.addRow("Durée de l'écoute", self.duration)
        self.status = QtWidgets.QLabel()
        self.status.setWordWrap(True)
        form.addRow(self.status)
        self.buttons = QtWidgets.QDialogButtonBox()
        self.start_button = self.buttons.addButton("Lancer l'écoute", QtWidgets.QDialogButtonBox.AcceptRole)
        self.close_button = self.buttons.addButton("Fermer", QtWidgets.QDialogButtonBox.RejectRole)
        self.buttons.accepted.connect(self.start_listen)
        self.buttons.rejected.connect(self.reject)
        form.addRow(self.buttons)
        self._inputs = (self.host, self.port, self.user, self.password, self.api_key, self.zone, self.duration,
                        self.start_button)
        self._timer = QtCore.QTimer(self)
        self._timer.setInterval(200)
        self._timer.timeout.connect(self._poll)

    def _recall(self, key: str, default: str) -> str:
        return str(self._settings.value(key, default)) if self._settings is not None else default

    def _remember(self) -> None:
        if self._settings is None:
            return
        self._settings.setValue("kismet/host", self.host.text().strip())
        self._settings.setValue("kismet/port", self.port.value())
        self._settings.setValue("kismet/user", self.user.text().strip())
        self._settings.setValue("kismet/duration", self.duration.value())

    @property
    def running(self) -> bool:
        return self._thread is not None

    def start_listen(self) -> str:
        """Lance l'écoute ; renvoie un message d'erreur (vide si elle démarre)."""
        if self.running:
            return ""
        if not self.zone.currentText().strip():
            self.status.setText("Indiquez la zone (pièce) de l'écoute.")
            return self.status.text()
        try:
            client = self._client_factory(self.host.text(), self.port.value())
            if self.api_key.text().strip():
                client.use_api_key(self.api_key.text())
            else:
                client.use_password(self.user.text().strip(), self.password.text())
        except KismetError as exc:
            self.status.setText(str(exc))
            return str(exc)
        self._remember()
        seconds = self.duration.value()
        self._cancel.clear()
        self._result = None
        self._progress = "Connexion à Kismet…"

        def work():
            try:
                self._result = ("ok", *self._listen(client, seconds, progress=self._set_progress,
                                                    cancelled=self._cancel.is_set))
            except Exception as exc:     # le fil ne doit jamais finir sans compte rendu
                self._result = ("error", str(exc) or type(exc).__name__)

        self._thread = threading.Thread(target=work, name="kismet", daemon=True)
        self._thread.start()
        for w in self._inputs:
            w.setEnabled(False)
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
        for w in self._inputs:
            w.setEnabled(True)
        self.close_button.setText("Fermer")
        result = self._result
        if result is None or result[0] == "error":
            self.report = f"Échec : {result[1] if result else 'erreur inconnue'}"
        else:
            self.report = self._import(result[1], result[2])
        self.status.setText(self.report)

    def _import(self, data: dict, offset: float) -> str:
        if not any(p["devices"] for p in data["releves"]):
            return ("Kismet n'a entendu aucun appareil pendant l'écoute. Vérifiez dans son interface web qu'une "
                    "source (adaptateur Wi-Fi) est active.")
        stamp = _dt.datetime.now().strftime("%Y-%m-%d_%H%M%S")
        with tempfile.TemporaryDirectory(prefix="kismet-") as tmp:
            path = Path(tmp) / f"kismet-direct_{stamp}.json"
            path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
            try:
                text = self._do_import(str(path), self.zone.currentText().strip(), offset)
            except (OSError, ValueError) as exc:
                return f"Écoute terminée mais import impossible : {exc}"
        if abs(offset) >= 2:
            text += (f" L'horloge de Kismet {'avançait' if offset > 0 else 'retardait'} de {abs(offset):.0f} s : "
                     "corrigé.")
        return text

    def wait(self, timeout: float = 10.0) -> None:
        """Pour les tests : attend la fin de l'écoute et traite le résultat."""
        end = time.monotonic() + timeout
        while self._thread is not None and time.monotonic() < end:
            time.sleep(0.02)
            self._poll()

    def reject(self) -> None:
        """Bouton, touche Échap ou croix : pendant l'écoute, interrompt sans fermer."""
        if self.running:
            self._cancel.set()
            self._progress = "Interruption de l'écoute…"
            return
        super().reject()
