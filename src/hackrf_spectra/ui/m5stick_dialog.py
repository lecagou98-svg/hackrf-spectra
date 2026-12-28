"""Fenêtre « Scanner M5StickC / ESP32-C5 » : appareils Wi-Fi / BLE en direct, import du journal à l'arrêt."""

from __future__ import annotations

import datetime as _dt
from pathlib import Path
from typing import Callable, Optional

from PySide6 import QtCore, QtGui, QtWidgets

from ..hw.m5stick import ScannerError, ScannerReceiver, list_serial_ports, open_port
from ..inventory.pistes import KIND_ORDER, TRACEUR, Piste, ble_piste, name_piste, vendor_piste
from ..inventory.readers import BLE, SOURCE_ESP32C5, TECHNO_LABELS, scanner_source
from ..inventory.vendors import bt_company, describe_address


class M5StickDialog(QtWidgets.QDialog):
    def __init__(self, parent: Optional[QtWidgets.QWidget], zones: list[str], zone: str, log_dir: Path,
                 do_import: Callable[[str, str, float], str],
                 port_factory: Callable[[str], object] = open_port,
                 list_ports: Callable[[], list] = list_serial_ports,
                 settings: Optional[QtCore.QSettings] = None):
        super().__init__(parent)
        self.setWindowTitle("Scanner M5StickC Plus ou ESP32-C5 (Wi-Fi et BLE passifs)")
        self.resize(560, 520)
        self._do_import = do_import
        self._port_factory = port_factory
        self._list_ports = list_ports
        self._settings = settings
        self._log_dir = Path(log_dir)
        self.receiver: Optional[ScannerReceiver] = None
        self.report = ""
        form = QtWidgets.QFormLayout(self)
        info = QtWidgets.QLabel("Le M5StickC Plus (firmware « m5stick-scanner », Wi-Fi 2,4 GHz) ou une carte ESP32-C5 "
                                "(firmware « esp32c5-scanner », Wi-Fi 2,4 et 5 GHz, port USB marqué UART) "
                                "écoute le Wi-Fi et le Bluetooth basse consommation sans rien émettre. "
                                "Le logiciel lit seulement son port USB.")
        info.setWordWrap(True)
        form.addRow(info)
        self.port_box = QtWidgets.QComboBox()
        refresh = QtWidgets.QPushButton("Rechercher")
        refresh.clicked.connect(self.refresh_ports)
        row = QtWidgets.QHBoxLayout()
        row.addWidget(self.port_box, 1)
        row.addWidget(refresh)
        form.addRow("Port USB", row)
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
        self.refresh_ports()

    def refresh_ports(self) -> None:
        self.port_box.clear()
        last = str(self._settings.value("m5stick/port", "")) if self._settings is not None else ""
        for dev, desc in self._list_ports():
            self.port_box.addItem(f"{dev} ({desc})", dev)
        idx = self.port_box.findData(last)
        if idx >= 0:
            self.port_box.setCurrentIndex(idx)
        if self.port_box.count() == 0:
            self.status.setText("Aucun port USB trouvé : branchez le M5StickC Plus (et installez pyserial : "
                                "pip install pyserial).")

    def start(self) -> str:
        zone = self.zone.currentText().strip()
        if not zone:
            return "Indiquez la zone (pièce) de l'écoute."
        name = self.port_box.currentData()
        if not name:
            return "Aucun port sélectionné."
        try:
            port = self._port_factory(name)
        except ScannerError as exc:
            return str(exc)
        if self._settings is not None:
            self._settings.setValue("m5stick/port", name)
        self.receiver = ScannerReceiver(port)
        self.receiver.start()
        for w in (self.port_box, self.zone):
            w.setEnabled(False)
        self.status.setText("Écoute en cours… (premier résultat après environ 10 s)")
        self._timer.start()
        return ""

    def refresh(self) -> None:
        rec = self.receiver
        if rec is None:
            return
        devices = rec.devices()
        self.device_list.clear()
        rows = [(observation_piste(o), o) for o in devices[:200]]
        # Traceurs et caméras d'abord : ce sont eux qu'on cherche (contrôle d'un véhicule, d'une pièce).
        rows.sort(key=lambda r: (KIND_ORDER.get(r[0].kind, 9) if r[0] else 9, not (r[0] and r[0].strong),
                                 -(r[1].rssi if r[1].rssi is not None else -999)))
        trackers = 0
        for piste, o in rows:
            vendor, kind = describe_address(o.mac, o.techno, o.ble_aleatoire)
            text = f"{TECHNO_LABELS.get(o.techno, o.techno)} {o.mac}, {vendor or kind}"
            company = bt_company(o.fabricant_id) if o.fabricant_id is not None else None
            if company:
                text += f", annonce {company}"
            if o.nom:
                text += f", « {o.nom} »"
            if o.rssi is not None:
                text += f", {o.rssi} dBm"
            item = QtWidgets.QListWidgetItem(text)
            if piste is not None:
                item.setText(("⚠ " if piste.strong else "") + piste.text() + " · " + text)
                item.setToolTip(piste.detail + "\nPiste indicative : jamais une preuve, ni de danger ni de légitimité.")
                if piste.kind == TRACEUR:
                    trackers += 1
                if piste.strong:
                    item.setForeground(QtGui.QColor("#ef5350"))
            self.device_list.addItem(item)
        status = scanner_status(rec, len(devices))
        if trackers:
            status += f" {trackers} traceur(s) possible(s) en tête de liste."
        self.status.setText(status)

    def stop(self) -> str:
        rec, self.receiver = self.receiver, None
        self._timer.stop()
        for w in (self.port_box, self.zone):
            w.setEnabled(True)
        if rec is None:
            return ""
        rec.stop()
        if not rec.lines:
            self.report = "Aucun appareil reçu : rien à importer."
            self.status.setText(self.report)
            return self.report
        stamp = _dt.datetime.now().strftime("%Y-%m-%d_%H%M%S")
        prefix = "esp32c5" if scanner_source(rec.materiel) == SOURCE_ESP32C5 else "m5stick"
        path = rec.write_log(self._log_dir / f"{prefix}_{stamp}.jsonl")
        try:
            self.report = self._do_import(str(path), self.zone.currentText().strip(), 0.0)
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
        if self.receiver is not None:
            self.start_button.setChecked(False)
        super().reject()


def scanner_status(rec, n_devices: int) -> str:
    """Texte d'état de l'écoute, avec le diagnostic du firmware s'il redémarre."""
    if rec.error:
        return rec.error
    reboot = ""
    if rec.boots > 1:
        reboot = (f" Attention : le boîtier a redémarré {rec.boots} fois pendant l'écoute "
                  f"(cause : {rec.boot_cause or 'inconnue'} ; dernière étape : {rec.last_diag}).")
    if rec.hello is None and rec.cycles == 0 and n_devices == 0:
        if rec.last_diag:
            return f"Boîtier détecté, démarrage en cours : {rec.last_diag}.{reboot}"
        return ("Écoute en cours… Si rien n'arrive après 15 s, vérifiez le port et que le "
                "firmware m5stick-scanner ou esp32c5-scanner est bien installé (ESP32-C5 : port USB marqué UART).")
    return f"Écoute en cours : {n_devices} appareil(s), {rec.cycles} cycle(s) de scan.{reboot}"


def observation_piste(o) -> Optional[Piste]:
    """Piste indicative d'une observation du scanner (traceur BLE, caméra ou module Wi-Fi)."""
    if o.techno == BLE:
        return ble_piste(o.adv)
    vendor, _kind = describe_address(o.mac, o.techno, o.ble_aleatoire)
    return vendor_piste(vendor) or name_piste([o.nom])
