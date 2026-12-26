"""Fenêtre « Mode localisation » : grande jauge et bip qui accélère quand le niveau monte.

Sert à repérer un émetteur à l'antenne en se déplaçant (fiche T8, localisation par
approche), sur l'une de ces sources, toutes en réception seule :

- **HackRF** : niveau du canal à la fréquence d'écoute du mode zoom (dBFS). Le bip est
  celui de l'écoute (réglages synchronisés), produit au rythme des échantillons ;
- **M5StickC Plus ou ESP32-C5** : RSSI (dBm) d'un point d'accès Wi-Fi ou d'un appareil BLE choisi,
  une mesure par cycle de scan (environ 8 s) ;
- **WiFi Pineapple** : signal (dBm) d'un point d'accès choisi, relu toutes les 2 s
  pendant un scan Recon.
"""

from __future__ import annotations

import time
from typing import Callable, Optional

import numpy as np
import pyqtgraph as pg
from PySide6 import QtCore, QtWidgets

from ..dsp.beep import BeepPulser
from ..dsp.locator import LevelTrack, trend_text
from ..hw.audio import AudioOutput, AudioUnavailable
from ..hw.m5stick import ScannerError, ScannerReceiver, list_serial_ports, open_port
from ..hw.pineapple import BANDS, DEFAULT_HOST, DEFAULT_PORT, PineappleClient, PineappleError, ReconTracker
from ..inventory.readers import TECHNO_LABELS, normalize_mac, scanner_line_to_observation
from ..inventory.vendors import describe_address

SOURCE_HACKRF = "hackrf"
SOURCE_M5 = "m5stick"
SOURCE_PINEAPPLE = "pineapple"
SOURCES = ((SOURCE_HACKRF, "HackRF : fréquence d'écoute du mode zoom"),
           (SOURCE_M5, "M5StickC Plus ou ESP32-C5 : appareil Wi-Fi ou BLE"),
           (SOURCE_PINEAPPLE, "WiFi Pineapple : point d'accès Wi-Fi"))
TICK_MS = 100
AUDIO_LEAD_S = 0.15                       # son préparé d'avance pour les sources RSSI
RANGES = {"dBFS": (-130.0, 0.0), "dBm": (-100.0, -20.0)}
TRACKS = {SOURCE_HACKRF: dict(smooth_s=0.3, stale_s=1.5),
          SOURCE_M5: dict(smooth_s=0.0, stale_s=20.0),       # un cycle de scan dure 8 à 10 s
          SOURCE_PINEAPPLE: dict(smooth_s=0.0, stale_s=12.0)}
SEUIL_MARGE_DB = 3.0


def _fr(x: float, fmt: str = ".0f") -> str:
    return format(x, fmt).replace(".", ",").replace("-", "−")


class LocatorWindow(QtWidgets.QDialog):
    def __init__(self, parent: Optional[QtWidgets.QWidget], listen, hackrf_hint: Callable[[], str] = lambda: "",
                 enable_hackrf: Callable[[], None] = lambda: None,
                 settings: Optional[QtCore.QSettings] = None,
                 audio_factory: Callable[[], AudioOutput] = AudioOutput,
                 port_factory: Callable[[str], object] = open_port,
                 list_ports: Callable[[], list] = list_serial_ports,
                 client_factory: Callable[[str, int], PineappleClient] = lambda h, p: PineappleClient(h, p),
                 wall_clock: Callable[[], float] = time.time):
        super().__init__(parent)
        self.setWindowTitle("Mode localisation (jauge et bip, réception seule)")
        self.setModal(False)
        self.resize(760, 640)
        self.listen = listen
        self._hackrf_hint = hackrf_hint
        self._enable_hackrf = enable_hackrf
        self._settings = settings
        self._audio_factory = audio_factory
        self._port_factory = port_factory
        self._list_ports = list_ports
        self._client_factory = client_factory
        self._wall = wall_clock
        self.receiver: Optional[ScannerReceiver] = None
        self.tracker: Optional[ReconTracker] = None
        self.audio: Optional[AudioOutput] = None
        self._audio_error = ""
        self._beeper = BeepPulser()
        self._lines_done = 0
        self._drove_listen_beep = False
        self._thresholds = {"dBFS": float(listen.beep_spin.value()),
                            "dBm": float(self._recall("locator/threshold_dbm", -70.0))}
        self.track = LevelTrack(**TRACKS[SOURCE_HACKRF])
        self._build()
        self._timer = QtCore.QTimer(self)
        self._timer.setInterval(TICK_MS)
        self._timer.timeout.connect(self.tick)
        idx = self.source_box.findData(self._recall("locator/source", SOURCE_HACKRF))
        self.source_box.setCurrentIndex(max(0, idx))
        self._on_source_changed()

    # -- construction ---------------------------------------------------------------
    def _build(self) -> None:
        lay = QtWidgets.QVBoxLayout(self)
        form = QtWidgets.QFormLayout()
        self.source_box = QtWidgets.QComboBox()
        for key, label in SOURCES:
            self.source_box.addItem(label, key)
        form.addRow("Source", self.source_box)
        lay.addLayout(form)

        self.pages = QtWidgets.QStackedWidget()
        lay.addWidget(self.pages)
        # HackRF
        page = QtWidgets.QWidget()
        pl = QtWidgets.QHBoxLayout(page)
        pl.setContentsMargins(0, 0, 0, 0)
        self.hackrf_label = QtWidgets.QLabel()
        self.hackrf_label.setWordWrap(True)
        self.hackrf_button = QtWidgets.QPushButton("Passer en zoom et activer l'écoute")
        self.hackrf_button.clicked.connect(self._on_enable_hackrf)
        pl.addWidget(self.hackrf_label, 1)
        pl.addWidget(self.hackrf_button)
        self.pages.addWidget(page)
        # M5StickC
        page = QtWidgets.QWidget()
        pl = QtWidgets.QHBoxLayout(page)
        pl.setContentsMargins(0, 0, 0, 0)
        self.port_box = QtWidgets.QComboBox()
        refresh = QtWidgets.QPushButton("Rechercher")
        refresh.clicked.connect(self.refresh_ports)
        self.m5_button = QtWidgets.QPushButton("Démarrer")
        self.m5_button.setCheckable(True)
        self.m5_button.toggled.connect(self._on_m5_toggled)
        pl.addWidget(QtWidgets.QLabel("Port USB"))
        pl.addWidget(self.port_box, 1)
        pl.addWidget(refresh)
        pl.addWidget(self.m5_button)
        self.pages.addWidget(page)
        # Pineapple
        page = QtWidgets.QWidget()
        pl = QtWidgets.QHBoxLayout(page)
        pl.setContentsMargins(0, 0, 0, 0)
        self.pine_host = QtWidgets.QLineEdit(str(self._recall("pineapple/host", DEFAULT_HOST)))
        self.pine_port = QtWidgets.QSpinBox()
        self.pine_port.setRange(1, 65535)
        self.pine_port.setValue(int(self._recall("pineapple/port", DEFAULT_PORT)))
        self.pine_user = QtWidgets.QLineEdit(str(self._recall("pineapple/user", "root")))
        self.pine_user.setMaximumWidth(90)
        self.pine_password = QtWidgets.QLineEdit()
        self.pine_password.setEchoMode(QtWidgets.QLineEdit.Password)
        self.pine_password.setPlaceholderText("mot de passe")
        self.pine_password.setToolTip("Le mot de passe de l'interface du Pineapple. Il n'est pas enregistré.")
        self.pine_band = QtWidgets.QComboBox()
        for label, value in BANDS.items():
            self.pine_band.addItem(label, value)
        self.pine_band.setCurrentIndex(2)
        self.pine_button = QtWidgets.QPushButton("Démarrer")
        self.pine_button.setCheckable(True)
        self.pine_button.toggled.connect(self._on_pine_toggled)
        for w in (self.pine_host, self.pine_port, self.pine_user, self.pine_password, self.pine_band,
                  self.pine_button):
            pl.addWidget(w)
        self.pages.addWidget(page)

        target_row = QtWidgets.QHBoxLayout()
        self.target_label = QtWidgets.QLabel("Appareil suivi")
        self.target_box = QtWidgets.QComboBox()
        self.target_box.setSizeAdjustPolicy(QtWidgets.QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.target_box.setToolTip("Liste triée du plus fort au plus faible ; le choix est gardé quand elle se met à jour.")
        self.filter_edit = QtWidgets.QLineEdit()
        self.filter_edit.setPlaceholderText("filtrer (MAC, nom, fabricant)")
        self.filter_edit.setMaximumWidth(200)
        target_row.addWidget(self.target_label)
        target_row.addWidget(self.target_box, 1)
        target_row.addWidget(self.filter_edit)
        lay.addLayout(target_row)

        big = QtWidgets.QHBoxLayout()
        col = QtWidgets.QVBoxLayout()
        self.level_label = QtWidgets.QLabel("—")
        self.level_label.setStyleSheet("font-size: 40pt; font-weight: bold;")
        self.level_label.setMinimumWidth(300)
        col.addWidget(self.level_label)
        self.trend_label = QtWidgets.QLabel()
        self.trend_label.setStyleSheet("font-size: 16pt;")
        col.addWidget(self.trend_label)
        big.addLayout(col)
        col = QtWidgets.QVBoxLayout()
        self.peak_label = QtWidgets.QLabel()
        self.peak_label.setStyleSheet("font-size: 14pt;")
        self.peak_button = QtWidgets.QPushButton("Remise à zéro du max")
        self.peak_button.clicked.connect(self._on_reset_peak)
        self.age_label = QtWidgets.QLabel()
        col.addWidget(self.peak_label)
        col.addWidget(self.peak_button)
        col.addWidget(self.age_label)
        col.addStretch(1)
        big.addLayout(col)
        lay.addLayout(big)
        self.gauge = QtWidgets.QProgressBar()
        self.gauge.setTextVisible(False)
        self.gauge.setMinimumHeight(42)
        lay.addWidget(self.gauge)

        beep = QtWidgets.QHBoxLayout()
        self.beep_check = QtWidgets.QCheckBox("Bip")
        self.beep_check.setToolTip("Au seuil : un bip grave par seconde. 40 dB au-dessus : bips aigus presque\n"
                                   "continus. Sous le seuil ou sans mesure récente : silence.")
        self.threshold_spin = QtWidgets.QDoubleSpinBox()
        self.threshold_spin.setRange(-140, 0)
        self.threshold_spin.setDecimals(0)
        self.threshold_spin.setKeyboardTracking(False)
        self.auto_button = QtWidgets.QPushButton("Seuil sous le niveau actuel")
        self.auto_button.setToolTip(f"Place le seuil {_fr(SEUIL_MARGE_DB)} dB sous le niveau mesuré : "
                                    "le bip ralentit dès qu'on s'éloigne.")
        self.auto_button.clicked.connect(self.threshold_from_level)
        self.volume_slider = QtWidgets.QSlider(QtCore.Qt.Horizontal)
        self.volume_slider.setRange(0, 100)
        self.volume_slider.setValue(int(self._recall("locator/volume", 40)))
        beep.addWidget(self.beep_check)
        beep.addWidget(QtWidgets.QLabel("seuil"))
        beep.addWidget(self.threshold_spin)
        beep.addWidget(self.auto_button)
        beep.addWidget(QtWidgets.QLabel("volume"))
        beep.addWidget(self.volume_slider, 1)
        lay.addLayout(beep)

        self.history = pg.PlotWidget(background="k")
        self.history.setLabel("bottom", "Temps (s)")
        self.history.getAxis("left").enableAutoSIPrefix(False)
        self.history.showGrid(x=True, y=True, alpha=0.3)
        self.history.setXRange(-60, 0, padding=0)
        self.history.setMouseEnabled(x=False, y=True)
        self.history_curve = self.history.plot(pen=pg.mkPen("#ffd54f", width=2), symbol="o", symbolSize=4,
                                               symbolBrush="#ffd54f", symbolPen=None)
        self.threshold_line = pg.InfiniteLine(angle=0, pen=pg.mkPen("#ef5350", style=QtCore.Qt.DashLine))
        self.history.addItem(self.threshold_line)
        lay.addWidget(self.history, 1)

        self.status_label = QtWidgets.QLabel()
        self.status_label.setWordWrap(True)
        self.status_label.setStyleSheet("color: #ffb74d;")
        lay.addWidget(self.status_label)

        self.source_box.currentIndexChanged.connect(self._on_source_changed)
        self.target_box.currentIndexChanged.connect(self._on_target_changed)
        self.filter_edit.textChanged.connect(self._refresh_targets)
        self.beep_check.toggled.connect(self._on_beep_settings)
        self.threshold_spin.valueChanged.connect(self._on_beep_settings)
        self.volume_slider.valueChanged.connect(self._on_beep_settings)

    def _recall(self, key: str, default):
        return self._settings.value(key, default) if self._settings is not None else default

    # -- état -----------------------------------------------------------------------
    @property
    def source(self) -> str:
        return self.source_box.currentData()

    @property
    def unit(self) -> str:
        return "dBFS" if self.source == SOURCE_HACKRF else "dBm"

    def target(self) -> Optional[str]:
        return self.target_box.currentData()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._on_beep_settings()
        self._timer.start()

    # -- choix de la source ---------------------------------------------------------
    def _on_source_changed(self, *_args) -> None:
        src = self.source
        self._stop_devices()
        self._release_listen_beep()
        self.pages.setCurrentIndex([k for k, _ in SOURCES].index(src))
        self.target_label.setVisible(src != SOURCE_HACKRF)
        self.target_box.setVisible(src != SOURCE_HACKRF)
        self.filter_edit.setVisible(src != SOURCE_HACKRF)
        self.target_box.clear()
        self.track = LevelTrack(**TRACKS[src])
        lo, hi = RANGES[self.unit]
        self.gauge.setRange(int(lo * 10), int(hi * 10))
        self.history.setLabel("left", "Niveau", units=self.unit)
        self.threshold_spin.blockSignals(True)
        self.threshold_spin.setSuffix(" " + self.unit)
        self.threshold_spin.setValue(float(self.listen.beep_spin.value()) if src == SOURCE_HACKRF
                                     else self._thresholds["dBm"])
        self.threshold_spin.blockSignals(False)
        if src == SOURCE_HACKRF:
            self.volume_slider.blockSignals(True)
            self.volume_slider.setValue(self.listen.volume_slider.value())
            self.volume_slider.blockSignals(False)
        elif src == SOURCE_M5:
            self.refresh_ports()
        self._on_beep_settings()
        self.status_label.setText("")
        self._update_display()

    def _on_enable_hackrf(self) -> None:
        self._enable_hackrf()
        self.tick()

    # -- bip ------------------------------------------------------------------------
    def _on_beep_settings(self, *_args) -> None:
        thr = self.threshold_spin.value()
        self._thresholds[self.unit] = thr
        self.threshold_line.setValue(thr)
        if self.source == SOURCE_HACKRF:
            self._stop_audio()
            self.listen.beep_spin.setValue(thr)
            self.listen.volume_slider.setValue(self.volume_slider.value())
            if self.beep_check.isChecked() or self._drove_listen_beep:
                self.listen.beep_check.setChecked(self.beep_check.isChecked())
                self._drove_listen_beep = self.beep_check.isChecked()
        elif self.beep_check.isChecked():
            self._start_audio()
        else:
            self._stop_audio()

    def _release_listen_beep(self) -> None:
        if self._drove_listen_beep:
            self.listen.beep_check.setChecked(False)
            self._drove_listen_beep = False

    def threshold_from_level(self) -> None:
        cur = self.track.current()
        if cur is not None:
            self.threshold_spin.setValue(float(np.floor(cur - SEUIL_MARGE_DB)))

    def _start_audio(self) -> None:
        if self.audio is not None:
            return
        self._audio_error = ""
        try:
            self.audio = self._audio_factory()
            self.audio.start()
        except AudioUnavailable as exc:
            self.audio = None
            self._audio_error = str(exc)

    def _stop_audio(self) -> None:
        if self.audio is not None:
            self.audio.stop()
            self.audio = None

    def _feed_audio(self) -> None:
        if self.audio is None:
            return
        fifo = self.audio.fifo
        n = int(AUDIO_LEAD_S * fifo.rate) - len(fifo)
        if n <= 0:
            return
        cur = self.track.current() if self.track.fresh(self._wall()) else float("nan")
        level = float("nan") if cur is None else cur
        a = self._beeper.render(n, level, self.threshold_spin.value())
        fifo.push(a * (self.volume_slider.value() / 100.0))

    def _on_reset_peak(self) -> None:
        self.track.reset_peak()
        self._update_display()

    # -- HackRF ---------------------------------------------------------------------
    def feed_hackrf(self, items: list[tuple[float, float]]) -> None:
        """Mesures (heure monotone, dBFS) du canal d'écoute, appelé par la fenêtre principale."""
        if self.source != SOURCE_HACKRF:
            return
        for t, v in items:
            self.track.add(t, v)

    # -- M5StickC -------------------------------------------------------------------
    def refresh_ports(self) -> None:
        self.port_box.clear()
        last = str(self._recall("m5stick/port", ""))
        for dev, desc in self._list_ports():
            self.port_box.addItem(f"{dev} ({desc})", dev)
        idx = self.port_box.findData(last)
        if idx >= 0:
            self.port_box.setCurrentIndex(idx)
        if self.port_box.count() == 0:
            self.status_label.setText("Aucun port USB trouvé : branchez le M5StickC Plus ou l'ESP32-C5 (firmware scanner).")

    def _on_m5_toggled(self, on: bool) -> None:
        if not on:
            self._stop_devices()
            return
        problem = ""
        name = self.port_box.currentData()
        if not name:
            problem = "Aucun port sélectionné."
        else:
            try:
                port = self._port_factory(name)
            except ScannerError as exc:
                problem = str(exc)
        if problem:
            self._set_checked(self.m5_button, False)
            self.status_label.setText(problem)
            return
        if self._settings is not None:
            self._settings.setValue("m5stick/port", name)
        self.receiver = ScannerReceiver(port, clock=self._wall)
        self.receiver.start()
        self._lines_done = 0
        self.m5_button.setText("Arrêter")
        self.port_box.setEnabled(False)
        self.status_label.setText("Écoute en cours… (premier résultat après environ 10 s)")

    # -- Pineapple ------------------------------------------------------------------
    def _on_pine_toggled(self, on: bool) -> None:
        if not on:
            self._stop_devices()
            return
        try:
            client = self._client_factory(self.pine_host.text(), self.pine_port.value())
        except PineappleError as exc:
            self._set_checked(self.pine_button, False)
            self.status_label.setText(str(exc))
            return
        if self._settings is not None:
            self._settings.setValue("pineapple/host", self.pine_host.text().strip())
            self._settings.setValue("pineapple/port", self.pine_port.value())
            self._settings.setValue("pineapple/user", self.pine_user.text().strip())
        self.tracker = ReconTracker(client, self.pine_band.currentData(), clock=self._wall)
        self.tracker.start(self.pine_user.text().strip(), self.pine_password.text())
        self._lines_done = 0
        self.pine_button.setText("Arrêter")
        for w in (self.pine_host, self.pine_port, self.pine_user, self.pine_password, self.pine_band):
            w.setEnabled(False)

    # -- arrêt ----------------------------------------------------------------------
    @staticmethod
    def _set_checked(button: QtWidgets.QPushButton, on: bool) -> None:
        button.blockSignals(True)
        button.setChecked(on)
        button.blockSignals(False)

    def _stop_devices(self) -> None:
        rec, self.receiver = self.receiver, None
        if rec is not None:
            rec.stop()
        tr, self.tracker = self.tracker, None
        if tr is not None:
            tr.stop()
        self._set_checked(self.m5_button, False)
        self._set_checked(self.pine_button, False)
        self.m5_button.setText("Démarrer")
        self.pine_button.setText("Démarrer")
        self.port_box.setEnabled(True)
        for w in (self.pine_host, self.pine_port, self.pine_user, self.pine_password, self.pine_band):
            w.setEnabled(True)

    def shutdown(self) -> None:
        self._timer.stop()
        self._stop_devices()
        self._stop_audio()
        self._release_listen_beep()
        if self._settings is not None:
            self._settings.setValue("locator/source", self.source)
            self._settings.setValue("locator/threshold_dbm", self._thresholds["dBm"])
            self._settings.setValue("locator/volume", self.volume_slider.value())

    def done(self, result: int) -> None:   # touche Échap
        self.shutdown()
        super().done(result)

    def closeEvent(self, event) -> None:   # croix de la fenêtre
        self.shutdown()
        super().closeEvent(event)

    # -- appareils et mesures -------------------------------------------------------
    def _device_rows(self) -> list[tuple[str, str, Optional[float]]]:
        """(clé, libellé, dernier niveau) des appareils vus, du plus fort au plus faible."""
        rows: list[tuple[str, str, Optional[float]]] = []
        if self.receiver is not None:
            for o in self.receiver.devices():
                vendor, kind = describe_address(o.mac, o.techno, o.ble_aleatoire)
                label = f"{TECHNO_LABELS.get(o.techno, o.techno)} {o.mac}, {vendor or kind}"
                if o.nom:
                    label += f", « {o.nom} »"
                rows.append((f"{o.techno}|{o.mac}", label, o.rssi))
        elif self.tracker is not None:
            aps, _ = self.tracker.snapshot()
            for bssid, ap in sorted(aps.items(), key=lambda kv: -kv[1]["signal"]):
                vendor, kind = describe_address(normalize_mac(bssid) or bssid, "WIFI_AP", None)
                label = f"Wi-Fi {bssid}, {vendor or kind}"
                if ap["ssid"]:
                    label += f", « {ap['ssid']} »"
                if ap.get("channel"):
                    label += f", canal {ap['channel']}"
                rows.append((bssid, label, ap["signal"]))
        return rows

    def _refresh_targets(self, *_args) -> None:
        current = self.target()
        flt = self.filter_edit.text().strip().lower()
        rows = [r for r in self._device_rows() if not flt or flt in r[1].lower()]
        keys = [r[0] for r in rows]
        texts = [r[1] + ("" if r[2] is None else f" ({_fr(r[2])} dBm)") for r in rows]
        if keys == [self.target_box.itemData(i) for i in range(self.target_box.count())]:
            for i, text in enumerate(texts):
                self.target_box.setItemText(i, text)
            return
        self.target_box.blockSignals(True)
        self.target_box.clear()
        for key, text in zip(keys, texts):
            self.target_box.addItem(text, key)
        idx = self.target_box.findData(current) if current is not None else -1
        self.target_box.setCurrentIndex(idx if idx >= 0 else (0 if keys else -1))
        self.target_box.blockSignals(False)
        if self.target() != current:
            self._on_target_changed()

    def _on_target_changed(self, *_args) -> None:
        self.track.clear()
        self._lines_done = 0     # relit l'historique de l'appareil choisi
        self._pull_measurements()
        self._update_display()

    def _pull_measurements(self) -> None:
        key = self.target()
        if key is None:
            return
        if self.receiver is not None:
            techno, mac = key.split("|", 1)
            lines = self.receiver.lines_since(self._lines_done)
            self._lines_done += len(lines)
            for d in lines:
                o = scanner_line_to_observation(d, d["t"])
                if o is not None and o.mac == mac and o.techno == techno and o.rssi is not None:
                    self.track.add(o.t, float(o.rssi))
        elif self.tracker is not None:
            _, lines = self.tracker.snapshot()
            for t, bssid, sig in lines[self._lines_done:]:
                if bssid == key:
                    self.track.add(t, sig)
            self._lines_done = len(lines)

    def tick(self) -> None:
        src = self.source
        if src == SOURCE_HACKRF:
            hint = self._hackrf_hint()
            self.hackrf_button.setVisible(bool(hint))
            freq = self.listen.freq_spin.value()
            self.hackrf_label.setText(hint or f"Niveau du canal à {_fr(freq, '.4f')} MHz "
                                              f"({self.listen.mode_box.currentText()}, bande "
                                              f"{_fr(self.listen.bw_spin.value(), '.1f')} kHz).")
            status = ""
        else:
            self._refresh_targets()
            self._pull_measurements()
            status = ""
            if self.receiver is not None:
                if self.receiver.error:
                    status = self.receiver.error
                elif self.target_box.count() == 0:
                    status = "Écoute en cours… (premier résultat après environ 8 s)"
            elif self.tracker is not None:
                status = self.tracker.error or (self.tracker.status if self.target_box.count() == 0
                                                or "illisibles" in self.tracker.status else "")
            elif src == SOURCE_M5:
                status = "Choisissez le port puis « Démarrer »."
            else:
                status = "Saisissez le mot de passe du Pineapple puis « Démarrer »."
            self._feed_audio()
        problems = [p for p in (status, self._audio_error) if p]
        self.status_label.setText("\n".join(problems))
        self._update_display()

    def _now(self) -> float:
        return time.monotonic() if self.source == SOURCE_HACKRF else self._wall()

    def _update_display(self) -> None:
        unit = self.unit
        now = self._now()
        cur = self.track.current()
        fresh = self.track.fresh(now)
        lo, hi = RANGES[unit]
        if cur is None:
            self.level_label.setText(f"— {unit}")
            self.gauge.setValue(int(lo * 10))
        else:
            self.level_label.setText(f"{_fr(cur, '.1f' if unit == 'dBFS' else '.0f')} {unit}")
            self.gauge.setValue(int(np.clip(cur, lo, hi) * 10))
        above = cur is not None and cur >= self.threshold_spin.value()
        color = "#616161" if not fresh else ("#ff7043" if above else "#4fc3f7")
        self.gauge.setStyleSheet(f"QProgressBar::chunk {{ background-color: {color}; }}")
        self.level_label.setStyleSheet("font-size: 40pt; font-weight: bold;" + ("" if fresh else " color: #9e9e9e;"))
        self.trend_label.setText(trend_text(self.track.trend()) if fresh else "")
        peak = self.track.peak
        self.peak_label.setText("" if peak is None else f"max {_fr(peak, '.1f' if unit == 'dBFS' else '.0f')} {unit}")
        age = self.track.age(now)
        if age is None:
            self.age_label.setText("aucune mesure")
        elif fresh:
            self.age_label.setText(f"dernière mesure il y a {_fr(age)} s" if age >= 1.5 else "mesure en direct")
        else:
            self.age_label.setText(f"plus de mesure depuis {_fr(age)} s : bip coupé")
        if self.track.points:
            t = np.fromiter((p[0] for p in self.track.points), float) - now
            v = np.fromiter((p[1] for p in self.track.points), float)
            self.history_curve.setData(t, v)
        else:
            self.history_curve.setData([], [])
