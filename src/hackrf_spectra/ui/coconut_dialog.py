"""Fenêtre « Coconut en direct » : capture passive, appareils affichés en direct, import à l'arrêt."""

from __future__ import annotations

import datetime as _dt
from pathlib import Path
from typing import Callable, Optional

from PySide6 import QtCore, QtWidgets

from ..hw.coconut import CoconutCapture, CoconutError, find_executable
from ..inventory.readers import TECHNO_LABELS
from ..inventory.vendors import describe_address


class CoconutDialog(QtWidgets.QDialog):
    def __init__(self, parent: Optional[QtWidgets.QWidget], zones: list[str], zone: str, capture_dir: Path,
                 do_import: Callable[[str, str, float], str],
                 capture_factory: Callable[[str, Path], CoconutCapture] = CoconutCapture,
                 settings: Optional[QtCore.QSettings] = None):
        super().__init__(parent)
        self.setWindowTitle("WiFi Coconut en direct (écoute passive)")
        self.resize(560, 520)
        self._do_import = do_import
        self._factory = capture_factory
        self._settings = settings
        self._capture_dir = Path(capture_dir)
        self.capture: Optional[CoconutCapture] = None
        self.report = ""
        form = QtWidgets.QFormLayout(self)
        info = QtWidgets.QLabel("Le Coconut est branché en USB. Le logiciel lance « wifi_coconut » de Hak5, qui écoute "
                                "les canaux Wi-Fi 2,4 GHz sans rien émettre. La capture est importée dans la zone à "
                                "l'arrêt.")
        info.setWordWrap(True)
        form.addRow(info)
        self.exe = QtWidgets.QLineEdit(find_executable(self._recall("coconut/exe", "")) or "")
        self.exe.setPlaceholderText("C:\\...\\wifi_coconut.exe")
        browse = QtWidgets.QPushButton("Parcourir…")
        browse.clicked.connect(self._browse)
        row = QtWidgets.QHBoxLayout()
        row.addWidget(self.exe, 1)
        row.addWidget(browse)
        form.addRow("Programme", row)
        self.zone = QtWidgets.QComboBox()
        self.zone.setEditable(True)
        self.zone.addItems(zones)
        self.zone.setEditText(zone)
        form.addRow("Zone", self.zone)
        self.start_button = QtWidgets.QPushButton("Démarrer l'écoute")
        self.start_button.setCheckable(True)
        self.start_button.toggled.connect(self._on_toggled)
        form.addRow(self.start_button)
        self.status = QtWidgets.QLabel()
        self.status.setWordWrap(True)
        form.addRow(self.status)
        self.device_list = QtWidgets.QListWidget()
        self.device_list.setMinimumHeight(220)
        form.addRow(self.device_list)
        close = QtWidgets.QPushButton("Fermer")
        close.clicked.connect(self.reject)
        form.addRow(close)
        self._timer = QtCore.QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self.refresh)

    def _recall(self, key: str, default: str) -> str:
        return str(self._settings.value(key, default)) if self._settings is not None else default

    def _browse(self) -> None:
        path, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Programme wifi_coconut", self.exe.text(),
                                                        "wifi_coconut (wifi_coconut*);;Tous les fichiers (*)")
        if path:
            self.exe.setText(path)

    def start(self) -> str:
        zone = self.zone.currentText().strip()
        if not zone:
            return "Indiquez la zone (pièce) de l'écoute."
        exe = find_executable(self.exe.text().strip())
        if not exe:
            return "Programme wifi_coconut introuvable : cliquez sur « Parcourir… » et choisissez wifi_coconut.exe."
        stamp = _dt.datetime.now().strftime("%Y-%m-%d_%H%M%S")
        path = self._capture_dir / f"coconut_{stamp}.pcap"
        try:
            self.capture = self._factory(exe, path)
            self.capture.start()
        except CoconutError as exc:
            self.capture = None
            return str(exc)
        if self._settings is not None:
            self._settings.setValue("coconut/exe", exe)
        for w in (self.exe, self.zone):
            w.setEnabled(False)
        self.status.setText("Écoute en cours…")
        self._timer.start()
        return ""

    def refresh(self) -> None:
        cap = self.capture
        if cap is None:
            return
        try:
            cap.poll()
        except CoconutError as exc:
            self.status.setText(str(exc))
        devices = cap.devices()
        self.device_list.clear()
        for o in devices[:200]:
            vendor, kind = describe_address(o.mac, o.techno)
            text = f"{TECHNO_LABELS.get(o.techno, o.techno)} {o.mac}, {vendor or kind}"
            if o.nom:
                text += f", « {o.nom} »"
            if o.rssi is not None:
                text += f", {o.rssi} dBm"
            self.device_list.addItem(text)
        if cap.running:
            self.status.setText(f"Écoute en cours : {len(devices)} appareil(s), {cap.frames} trame(s).")
        else:
            msg = cap.exit_message()
            self.status.setText("wifi_coconut s'est arrêté" + (f" : {msg}" if msg else ".") +
                                " Vérifiez le branchement du Coconut et son pilote.")
            self._timer.stop()

    def stop(self) -> str:
        """Arrête l'écoute et importe la capture ; renvoie le compte rendu."""
        cap, self.capture = self.capture, None
        self._timer.stop()
        for w in (self.exe, self.zone):
            w.setEnabled(True)
        if cap is None:
            return ""
        self.capture = cap
        cap.stop()
        self.refresh()
        self.capture = None
        if cap.frames == 0:
            self.report = "Aucune trame reçue : rien à importer. " + (cap.exit_message() or "")
            self.status.setText(self.report.strip())
            return self.report
        try:
            self.report = self._do_import(str(cap.pcap_path), self.zone.currentText().strip(), 0.0)
        except (OSError, ValueError) as exc:
            self.report = f"Import impossible : {exc}"
        self.status.setText(self.report)
        return self.report

    def _on_toggled(self, on: bool) -> None:
        if on:
            problem = self.start()
            if problem:
                self.start_button.blockSignals(True)
                self.start_button.setChecked(False)
                self.start_button.blockSignals(False)
                self.status.setText(problem)
                return
            self.start_button.setText("Arrêter et importer")
        else:
            self.stop()
            self.start_button.setText("Démarrer l'écoute")

    def reject(self) -> None:
        if self.capture is not None:
            self.start_button.setChecked(False)
        super().reject()
