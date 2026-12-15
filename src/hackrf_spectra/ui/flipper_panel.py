"""Panneau « Flipper Zero » : niveau Sub-GHz et décodage par USB, en réception seule.

Usage OSE : second récepteur, à déplacer dans la pièce pendant que le HackRF reste en
place, ou pour identifier une télécommande / un capteur (protocole et identifiant) sur
433 ou 868 MHz. Les décodages sont notés dans le dossier de mission (``flipper-subghz.csv``).
"""

from __future__ import annotations

import csv
import datetime as _dt
import time
from pathlib import Path
from typing import Callable, Optional

import pyqtgraph as pg
from PySide6 import QtCore, QtWidgets

from ..hw.flipper import PRESETS_MHZ, FlipperError, FlipperReceiver, frequency_ok, list_flipper_ports, open_serial

LOG_NAME = "flipper-subghz.csv"
MODES = (("Niveau (RSSI)", "rx_carrier"), ("Décodage télécommandes / capteurs", "rx"))
HISTORY_S = 60.0


class FlipperPanel(QtCore.QObject):
    def __init__(self, parent: Optional[QtWidgets.QWidget] = None,
                 mission_info: Callable[[], tuple[Optional[Path], str]] = lambda: (None, ""),
                 port_factory: Callable[[str], object] = open_serial,
                 list_ports: Callable[[], list] = list_flipper_ports):
        super().__init__(parent)
        self._parent = parent
        self._mission_info = mission_info
        self._port_factory = port_factory
        self._list_ports = list_ports
        self.receiver: Optional[FlipperReceiver] = None
        self._port = None
        self._t_rssi = 0.0
        self._t_pkt = 0.0
        self._t0 = time.monotonic()
        self._hist_t: list[float] = []
        self._hist_v: list[float] = []
        self.widget = QtWidgets.QWidget()
        self._build()
        self._timer = QtCore.QTimer(self)
        self._timer.setInterval(100)
        self._timer.timeout.connect(self.refresh)
        self.refresh_ports()

    def _build(self) -> None:
        form = QtWidgets.QFormLayout(self.widget)
        info = QtWidgets.QLabel("Réception seule : le logiciel n'envoie au Flipper que les commandes "
                                "« subghz rx_carrier » et « subghz rx ». Fermez qFlipper et l'appli Sub-GHz.")
        info.setWordWrap(True)
        form.addRow(info)
        self.port_box = QtWidgets.QComboBox()
        self.port_refresh = QtWidgets.QPushButton("Rechercher")
        row = QtWidgets.QHBoxLayout()
        row.addWidget(self.port_box, 1)
        row.addWidget(self.port_refresh)
        form.addRow("Port USB", row)
        self.mode_box = QtWidgets.QComboBox()
        for label, key in MODES:
            self.mode_box.addItem(label, key)
        form.addRow("Mode", self.mode_box)
        self.freq_box = QtWidgets.QComboBox()
        self.freq_box.setEditable(True)
        for mhz in PRESETS_MHZ:
            self.freq_box.addItem(f"{mhz:.3f}".replace(".", ","))
        self.freq_box.setCurrentIndex(1)
        form.addRow("Fréquence (MHz)", self.freq_box)
        self.start_button = QtWidgets.QPushButton("Démarrer la réception")
        self.start_button.setCheckable(True)
        form.addRow(self.start_button)
        self.status = QtWidgets.QLabel()
        self.status.setWordWrap(True)
        form.addRow(self.status)
        self.level_label = QtWidgets.QLabel("— dBm")
        self.level_label.setStyleSheet("font-size: 22px; font-weight: bold;")
        form.addRow("Niveau", self.level_label)
        self.plot = pg.PlotWidget()
        self.plot.setMinimumHeight(120)
        self.plot.setLabel("left", "dBm")
        self.plot.setLabel("bottom", "secondes")
        self.plot.setYRange(-110, -20)
        self.curve = self.plot.plot([], [], pen=pg.mkPen("#4fc3f7", width=2))
        form.addRow(self.plot)
        self.packet_list = QtWidgets.QListWidget()
        self.packet_list.setMinimumHeight(110)
        form.addRow(self.packet_list)
        self.port_refresh.clicked.connect(self.refresh_ports)
        self.start_button.toggled.connect(self._on_toggled)

    # -- ports ---------------------------------------------------------------------------
    def refresh_ports(self) -> None:
        self.port_box.clear()
        ports = self._list_ports()
        for dev, desc in ports:
            self.port_box.addItem(f"{dev} ({desc})", dev)
        if not ports:
            self.status.setText("Aucun Flipper trouvé : branchez-le par USB (et installez pyserial : "
                                "pip install pyserial).")
        else:
            self.status.setText("")

    def frequency_hz(self) -> float:
        text = self.freq_box.currentText().strip().replace(",", ".").replace(" ", "")
        try:
            return float(text) * 1e6
        except ValueError:
            return 0.0

    # -- réception -------------------------------------------------------------------------
    def start(self) -> str:
        """Démarre ; renvoie un message d'erreur (vide si tout va bien)."""
        if self.receiver is not None:
            return ""
        port = self.port_box.currentData()
        if not port:
            return "Aucun Flipper sélectionné."
        hz = self.frequency_hz()
        if not frequency_ok(hz):
            return "Fréquence hors des bandes du Flipper (300–348, 387–464, 779–928 MHz)."
        try:
            self._port = self._port_factory(port)
            self.receiver = FlipperReceiver(self._port, self.mode_box.currentData(), hz)
            self.receiver.start()
        except FlipperError as exc:
            self._close_port()
            self.receiver = None
            return str(exc)
        self._hist_t, self._hist_v = [], []
        self._t0 = time.monotonic()
        self._t_rssi = self._t_pkt = 0.0
        for w in (self.port_box, self.mode_box, self.freq_box, self.port_refresh):
            w.setEnabled(False)
        self.status.setText(f"Réception sur {hz / 1e6:.3f} MHz.".replace(".", ",", 1))
        self._timer.start()
        return ""

    def stop(self) -> None:
        self._timer.stop()
        if self.receiver is not None:
            self.refresh()
            self.receiver.stop()
            self.refresh()
            self.receiver = None
        self._close_port()
        for w in (self.port_box, self.mode_box, self.freq_box, self.port_refresh):
            w.setEnabled(True)
        self.start_button.blockSignals(True)
        self.start_button.setChecked(False)
        self.start_button.blockSignals(False)
        self.start_button.setText("Démarrer la réception")

    def _close_port(self) -> None:
        if self._port is not None:
            try:
                self._port.close()
            except Exception:  # noqa: BLE001
                pass
            self._port = None

    def _on_toggled(self, on: bool) -> None:
        if on:
            problem = self.start()
            if problem:
                self.stop()
                self.status.setText(problem)
                return
            self.start_button.setText("Arrêter")
        else:
            self.stop()

    def refresh(self) -> None:
        rec = self.receiver
        if rec is None:
            return
        items = rec.rssi_since(self._t_rssi)
        if items:
            self._t_rssi = items[-1][0]
            for t, v in items:
                self._hist_t.append(t - self._t0)
                self._hist_v.append(v)
            cut = self._hist_t[-1] - HISTORY_S
            while self._hist_t and self._hist_t[0] < cut:
                self._hist_t.pop(0)
                self._hist_v.pop(0)
            self.curve.setData(self._hist_t, self._hist_v)
            self.level_label.setText(f"{items[-1][1]:.1f} dBm".replace(".", ","))
        for pkt in rec.packets_since(self._t_pkt):
            self._t_pkt = pkt.t
            when = _dt.datetime.now().strftime("%H:%M:%S")
            item = QtWidgets.QListWidgetItem(f"{when} · {pkt.text.replace(chr(10), ' · ')}")
            self.packet_list.insertItem(0, item)
            self._log(pkt)
        if rec.error:
            self.status.setText(rec.error)

    def _log(self, pkt) -> None:
        folder, zone = self._mission_info()
        if folder is None:
            return
        path = Path(folder) / LOG_NAME
        new = not path.exists()
        with open(path, "a", newline="", encoding="utf-8-sig" if new else "utf-8") as f:
            w = csv.writer(f, delimiter=";")
            if new:
                w.writerow(["Date et heure", "Zone", "Fréquence (MHz)", "Protocole", "Détail"])
            w.writerow([_dt.datetime.now().astimezone().isoformat(timespec="seconds"), zone,
                        f"{pkt.frequency_hz / 1e6:.3f}".replace(".", ","), pkt.protocol,
                        " | ".join(pkt.text.splitlines()[1:])])

    def shutdown(self) -> None:
        self.stop()
