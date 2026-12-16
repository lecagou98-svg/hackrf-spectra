"""Fenêtre « Stimulation » : réveiller les objets dormants pendant une OSE.

Onglet 1, acoustique : le PC joue un son (parole simulée, tonalité, sirène, bruit,
fichier WAV) pendant que le balayage tourne, pour déclencher les micros VOX.

Onglet 2, porteuse HackRF : courte porteuse non modulée, très faible, dans les bandes
libres seulement (voir ``hw/wake_carrier.py``). Désactivée tant que la case
d'avertissement n'est pas cochée, à chaque ouverture du logiciel. Le HackRF ne sait pas
recevoir et émettre en même temps : la réception est arrêtée pendant l'émission puis
relancée.
"""

from __future__ import annotations

import csv
import datetime as _dt
import queue
import time
from pathlib import Path
from typing import Callable, Optional

from PySide6 import QtCore, QtWidgets

from ..dsp.stimulus import KIND_FILE, KIND_TONE, KINDS, StimulusGenerator, StimulusSettings
from ..hw.audio import AudioUnavailable, StimulusOutput
from ..hw.wake_carrier import (BANDS, DEFAULT_BURST_S, DEFAULT_TXVGA_DB, MAX_BURST_S, TXVGA_LIMIT_DB,
                               CarrierRefused, CarrierRequest, CarrierTransmitter, DutyLedger,
                               SimulatedCarrierDevice, check_request, estimated_power_dbm)

LOG_NAME = "stimulations.csv"
LEDGER_KEY = "stimulation/porteuse_journal"

WARNING_TEXT = (
    "<b>Émission radio.</b> Le HackRF n'est pas certifié pour émettre : vous êtes responsable "
    "de son usage. Le logiciel n'émet que dans les bandes libres des appareils de faible portée "
    "(décision Arcep n° 2014-1263 modifiée, ERC/REC 70-03), ampli RF coupé, puissance estimée "
    "au plus −13 dBm, quelques secondes, en respectant le temps d'émission autorisé par heure. "
    "Ce n'est pas un brouilleur : une seule raie. Ne l'utilisez qu'avec l'accord écrit du client, "
    "jamais près d'un équipement médical ou d'une alarme en service, et arrêtez si un appareil "
    "du client réagit mal.<br><b>Efficacité limitée :</b> une porteuse ne réveille que les objets "
    "qui sortent de veille dès qu'ils captent de l'énergie radio sur leur fréquence. Un micro "
    "télécommandé par un code, ou un micro GSM/4G qui attend un appel, ne réagira pas."
)


def append_log(folder: Optional[str | Path], zone: str, kind: str, detail: str, duration_s: float) -> None:
    """Note la stimulation dans le dossier de mission (``stimulations.csv``), s'il y en a un."""
    if folder is None:
        return
    path = Path(folder) / LOG_NAME
    new = not path.exists()
    with open(path, "a", newline="", encoding="utf-8-sig" if new else "utf-8") as f:
        w = csv.writer(f, delimiter=";")
        if new:
            w.writerow(["Date et heure", "Zone", "Type", "Détail", "Durée (s)"])
        w.writerow([_dt.datetime.now().astimezone().isoformat(timespec="seconds"), zone, kind, detail,
                    f"{duration_s:.1f}".replace(".", ",")])


class StimulationDialog(QtWidgets.QDialog):
    def __init__(self, parent: Optional[QtWidgets.QWidget] = None,
                 mission_info: Callable[[], tuple] = lambda: (None, ""),
                 is_running: Callable[[], bool] = lambda: False,
                 set_running: Callable[[bool], bool] = lambda _on: True,
                 is_simulated: Callable[[], bool] = lambda: True,
                 settings: Optional[QtCore.QSettings] = None,
                 output_factory: Callable = StimulusOutput,
                 device_factory: Optional[Callable[[], object]] = None):
        super().__init__(parent)
        self.setWindowTitle("Stimulation : réveiller les objets dormants")
        self.setModal(False)
        self._mission_info = mission_info
        self._is_running = is_running
        self._set_running = set_running
        self._is_simulated = is_simulated
        self._settings = settings
        self._output_factory = output_factory
        self._device_factory = device_factory
        self.output: Optional[StimulusOutput] = None
        self._audio_started = 0.0
        ledger_json = settings.value(LEDGER_KEY, "[]") if settings is not None else "[]"
        self.ledger = DutyLedger.from_json(str(ledger_json))
        self.transmitter: Optional[CarrierTransmitter] = None
        self._tx_done: "queue.Queue[str]" = queue.Queue()
        self._resume_after_tx = False
        self._tx_detail = ""

        self.tabs = QtWidgets.QTabWidget()
        self.tabs.addTab(self._build_audio_tab(), "Acoustique (micros VOX)")
        self.tabs.addTab(self._build_carrier_tab(), "Porteuse HackRF (bandes libres)")
        lay = QtWidgets.QVBoxLayout(self)
        lay.addWidget(self.tabs)
        self.resize(560, 620)

        self._timer = QtCore.QTimer(self)
        self._timer.setInterval(200)
        self._timer.timeout.connect(self.refresh)
        self._timer.start()
        self._on_kind()
        self._on_band()

    # -- onglet acoustique ----------------------------------------------------
    def _build_audio_tab(self) -> QtWidgets.QWidget:
        w = QtWidgets.QWidget()
        form = QtWidgets.QFormLayout(w)
        intro = QtWidgets.QLabel(
            "Lancez le balayage de contrôle sur les fenêtres de la cible, puis jouez un son : "
            "un micro à déclenchement par la voix (VOX) qui se réveille apparaît en rouge. "
            "Haut-parleur du PC ou enceinte posée au centre de la pièce, volume d'une conversation "
            "ou plus.")
        intro.setWordWrap(True)
        form.addRow(intro)
        self.kind_box = QtWidgets.QComboBox()
        self.kind_box.addItems(KINDS)
        self.kind_box.currentIndexChanged.connect(self._on_kind)
        form.addRow("Son", self.kind_box)
        self.tone_spin = QtWidgets.QSpinBox()
        self.tone_spin.setRange(100, 8000)
        self.tone_spin.setSingleStep(100)
        self.tone_spin.setValue(1000)
        self.tone_spin.setSuffix(" Hz")
        form.addRow("Fréquence du son", self.tone_spin)
        file_row = QtWidgets.QHBoxLayout()
        self.wav_edit = QtWidgets.QLineEdit()
        self.wav_edit.setPlaceholderText("Fichier .wav")
        browse = QtWidgets.QPushButton("Choisir…")
        browse.clicked.connect(self._choose_wav)
        file_row.addWidget(self.wav_edit)
        file_row.addWidget(browse)
        self.wav_row = QtWidgets.QWidget()
        self.wav_row.setLayout(file_row)
        file_row.setContentsMargins(0, 0, 0, 0)
        form.addRow("Fichier", self.wav_row)
        self.volume_slider = QtWidgets.QSlider(QtCore.Qt.Horizontal)
        self.volume_slider.setRange(5, 100)
        self.volume_slider.setValue(60)
        self.volume_label = QtWidgets.QLabel("60 %")
        self.volume_slider.valueChanged.connect(lambda v: self.volume_label.setText(f"{v} %"))
        vol = QtWidgets.QHBoxLayout()
        vol.addWidget(self.volume_slider)
        vol.addWidget(self.volume_label)
        form.addRow("Volume", vol)
        self.duration_spin = QtWidgets.QSpinBox()
        self.duration_spin.setRange(5, 3600)
        self.duration_spin.setValue(120)
        self.duration_spin.setSuffix(" s")
        form.addRow("Durée totale", self.duration_spin)
        self.burst_check = QtWidgets.QCheckBox("Par salves (son, puis silence, et on recommence)")
        self.burst_check.setChecked(True)
        form.addRow(self.burst_check)
        self.on_spin = QtWidgets.QDoubleSpinBox()
        self.on_spin.setDecimals(1)
        self.on_spin.setRange(0.5, 120)
        self.on_spin.setValue(10)
        self.on_spin.setSuffix(" s de son")
        self.off_spin = QtWidgets.QDoubleSpinBox()
        self.off_spin.setDecimals(1)
        self.off_spin.setRange(0.5, 600)
        self.off_spin.setValue(20)
        self.off_spin.setSuffix(" s de silence")
        rhythm = QtWidgets.QHBoxLayout()
        rhythm.addWidget(self.on_spin)
        rhythm.addWidget(self.off_spin)
        form.addRow("Rythme", rhythm)
        self.burst_check.toggled.connect(self.on_spin.setEnabled)
        self.burst_check.toggled.connect(self.off_spin.setEnabled)
        tip = QtWidgets.QLabel(
            "Les salves laissent le micro se rendormir puis le réveillent à nouveau : "
            "le balayage voit alors apparaître et disparaître son émission.")
        tip.setWordWrap(True)
        form.addRow(tip)
        buttons = QtWidgets.QHBoxLayout()
        self.play_button = QtWidgets.QPushButton("Jouer")
        self.play_button.clicked.connect(self.play)
        self.stop_audio_button = QtWidgets.QPushButton("Arrêter le son")
        self.stop_audio_button.clicked.connect(self.stop_audio)
        self.stop_audio_button.setEnabled(False)
        buttons.addWidget(self.play_button)
        buttons.addWidget(self.stop_audio_button)
        form.addRow(buttons)
        self.audio_status = QtWidgets.QLabel("")
        self.audio_status.setWordWrap(True)
        form.addRow(self.audio_status)
        return w

    def _on_kind(self) -> None:
        kind = self.kind_box.currentText()
        self.tone_spin.setEnabled(kind == KIND_TONE)
        self.wav_row.setEnabled(kind == KIND_FILE)

    def _choose_wav(self) -> None:
        path, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Fichier son", "", "Son WAV (*.wav)")
        if path:
            self.wav_edit.setText(path)

    def audio_settings(self) -> StimulusSettings:
        burst = self.burst_check.isChecked()
        return StimulusSettings(
            kind=self.kind_box.currentText(), tone_hz=float(self.tone_spin.value()),
            volume=self.volume_slider.value() / 100.0, duration_s=float(self.duration_spin.value()),
            burst_on_s=self.on_spin.value() if burst else 0.0,
            burst_off_s=self.off_spin.value() if burst else 0.0,
            wav_path=self.wav_edit.text().strip())

    def play(self) -> str:
        """Lance le son ; renvoie le message d'erreur, vide si tout va bien."""
        self.stop_audio(log=False)
        s = self.audio_settings()
        if s.kind == KIND_FILE and not s.wav_path:
            return self._audio_error("Choisissez d'abord un fichier WAV.")
        try:
            gen = StimulusGenerator(s)
        except (ValueError, OSError) as exc:
            return self._audio_error(str(exc))
        out = self._output_factory(gen)
        try:
            out.start()
        except AudioUnavailable as exc:
            return self._audio_error(str(exc))
        self.output = out
        self._audio_settings = s
        self._audio_started = time.monotonic()
        self.play_button.setEnabled(False)
        self.stop_audio_button.setEnabled(True)
        self.audio_status.setText("Son en cours…")
        return ""

    def _audio_error(self, text: str) -> str:
        self.audio_status.setText(text)
        return text

    def stop_audio(self, log: bool = True) -> None:
        if self.output is None:
            return
        out, self.output = self.output, None
        elapsed = out.generator.elapsed_s
        out.stop()
        self.play_button.setEnabled(True)
        self.stop_audio_button.setEnabled(False)
        if log:
            folder, zone = self._mission_info()
            append_log(folder, zone, "Acoustique", self._audio_settings.describe(), elapsed)
            where = " Noté dans stimulations.csv." if folder is not None else ""
            self.audio_status.setText(f"Son terminé après {elapsed:.0f} s.{where}")

    # -- onglet porteuse ------------------------------------------------------
    def _build_carrier_tab(self) -> QtWidgets.QWidget:
        w = QtWidgets.QWidget()
        form = QtWidgets.QFormLayout(w)
        warn = QtWidgets.QLabel(WARNING_TEXT)
        warn.setWordWrap(True)
        warn.setStyleSheet("QLabel { background: #fdecea; border: 1px solid #c62828; padding: 6px; }")
        form.addRow(warn)
        self.consent_check = QtWidgets.QCheckBox(
            "J'ai lu l'avertissement, le client est d'accord : autoriser l'émission\n"
            "(jusqu'à la fermeture du logiciel)")
        self.consent_check.setChecked(False)
        self.consent_check.toggled.connect(self._update_carrier_buttons)
        form.addRow(self.consent_check)
        self.band_box = QtWidgets.QComboBox()
        for b in BANDS:
            self.band_box.addItem(b.label, b.key)
        self.band_box.currentIndexChanged.connect(self._on_band)
        form.addRow("Bande libre", self.band_box)
        self.freq_spin = QtWidgets.QDoubleSpinBox()
        self.freq_spin.setDecimals(3)
        self.freq_spin.setSuffix(" MHz")
        self.freq_spin.setSingleStep(0.025)
        self.freq_spin.valueChanged.connect(self._update_power)
        form.addRow("Fréquence", self.freq_spin)
        self.tx_duration_spin = QtWidgets.QDoubleSpinBox()
        self.tx_duration_spin.setRange(1, MAX_BURST_S)
        self.tx_duration_spin.setDecimals(0)
        self.tx_duration_spin.setValue(DEFAULT_BURST_S)
        self.tx_duration_spin.setSuffix(" s")
        form.addRow("Durée de l'émission", self.tx_duration_spin)
        self.txvga_spin = QtWidgets.QSpinBox()
        self.txvga_spin.setRange(0, TXVGA_LIMIT_DB)
        self.txvga_spin.setValue(DEFAULT_TXVGA_DB)
        self.txvga_spin.setSuffix(" dB")
        self.txvga_spin.valueChanged.connect(self._update_power)
        form.addRow("Gain d'émission (ampli RF toujours coupé)", self.txvga_spin)
        self.band_info = QtWidgets.QLabel("")
        self.band_info.setWordWrap(True)
        form.addRow(self.band_info)
        self.resume_check = QtWidgets.QCheckBox("Relancer la réception juste après l'émission")
        self.resume_check.setChecked(True)
        form.addRow(self.resume_check)
        buttons = QtWidgets.QHBoxLayout()
        self.tx_button = QtWidgets.QPushButton("Émettre la porteuse")
        self.tx_button.clicked.connect(self.transmit)
        self.tx_stop_button = QtWidgets.QPushButton("Arrêter l'émission")
        self.tx_stop_button.clicked.connect(self.stop_carrier)
        buttons.addWidget(self.tx_button)
        buttons.addWidget(self.tx_stop_button)
        form.addRow(buttons)
        self.tx_status = QtWidgets.QLabel("")
        self.tx_status.setWordWrap(True)
        form.addRow(self.tx_status)
        self._update_carrier_buttons()
        return w

    def current_band(self):
        key = self.band_box.currentData()
        return next(b for b in BANDS if b.key == key)

    def _on_band(self) -> None:
        b = self.current_band()
        lo, hi = b.allowed_range()
        self.freq_spin.blockSignals(True)
        self.freq_spin.setRange(lo / 1e6, hi / 1e6)
        self.freq_spin.setValue(b.default_hz / 1e6)
        self.freq_spin.blockSignals(False)
        self._update_power()

    def _update_power(self) -> None:
        b = self.current_band()
        p = estimated_power_dbm(self.freq_spin.value() * 1e6, self.txvga_spin.value())
        left = self.ledger.remaining_s(b)
        budget = ("sans limite de temps" if b.duty >= 1.0
                  else f"{b.duty * 100:g} % du temps, soit {b.budget_s():.0f} s par heure ; "
                       f"reste {left:.0f} s sur l'heure glissante")
        note = f" {b.note}" if b.note else ""
        self.band_info.setText(
            f"Limite réglementaire : {b.max_power}, {budget}.{note}\n"
            f"Puissance estimée du HackRF : au plus {p:.0f} dBm ({10 ** (p / 10):.4f} mW).")

    def _update_carrier_buttons(self) -> None:
        busy = self.transmitter is not None and self.transmitter.active
        self.tx_button.setEnabled(self.consent_check.isChecked() and not busy)
        self.tx_stop_button.setEnabled(busy)
        for wdg in (self.band_box, self.freq_spin, self.tx_duration_spin, self.txvga_spin):
            wdg.setEnabled(not busy)

    def carrier_request(self) -> CarrierRequest:
        return CarrierRequest(freq_hz=round(self.freq_spin.value() * 1e6),
                              duration_s=float(self.tx_duration_spin.value()),
                              txvga_db=int(self.txvga_spin.value()))

    def transmit(self) -> str:
        """Arrête la réception si besoin, émet, puis la relance. Renvoie l'erreur éventuelle."""
        if not self.consent_check.isChecked():
            return self._tx_error("Cochez d'abord la case d'avertissement.")
        if self.transmitter is not None and self.transmitter.active:
            return self._tx_error("Une émission est déjà en cours.")
        simulated = self._is_simulated()
        factory = self._device_factory
        if factory is None:
            if simulated:
                factory = SimulatedCarrierDevice
            else:
                from ..hw.hackrf import HackRF
                factory = HackRF
        tx = CarrierTransmitter(factory, self.ledger)
        req = self.carrier_request()
        try:
            check_request(req, self.ledger)  # refus avant de couper la réception
        except CarrierRefused as exc:
            return self._tx_error(str(exc))
        was_running = self._is_running()
        if was_running:
            self._set_running(False)  # le HackRF ne reçoit pas et n'émet pas en même temps
        self._resume_after_tx = was_running and self.resume_check.isChecked()
        try:
            b = tx.start(req, on_done=self._tx_done.put)
        except CarrierRefused as exc:
            if self._resume_after_tx:
                self._set_running(True)
            return self._tx_error(str(exc))
        self.transmitter = tx
        sim = " (simulation : rien n'est émis)" if simulated and self._device_factory is None else ""
        self._tx_detail = (f"{req.freq_hz / 1e6:.3f} MHz, gain {req.txvga_db} dB, "
                           f"bande {b.low_hz / 1e6:.3f}–{b.high_hz / 1e6:.3f} MHz").replace(".", ",") + sim
        self.tx_status.setText(f"Émission en cours : {self._tx_detail}…")
        self._update_carrier_buttons()
        return ""

    def _tx_error(self, text: str) -> str:
        self.tx_status.setText(text)
        return text

    def stop_carrier(self) -> None:
        if self.transmitter is not None:
            self.transmitter.stop()

    def _carrier_finished(self, message: str) -> None:
        tx = self.transmitter
        if tx is not None and tx.request is not None:
            folder, zone = self._mission_info()
            duration = max(0.0, time.time() - tx.started_at) if tx.started_at else 0.0
            duration = min(duration, tx.request.duration_s + 1.0)
            if tx.started_at:
                append_log(folder, zone, "Porteuse HackRF", self._tx_detail, duration)
        if self._settings is not None:
            self._settings.setValue(LEDGER_KEY, self.ledger.to_json())
        text = message
        if self._resume_after_tx:
            self._resume_after_tx = False
            ok = self._set_running(True)
            text += " Réception relancée : regardez ce qui apparaît." if ok else " Relancez la réception."
        self.tx_status.setText(text)
        self._update_carrier_buttons()
        self._update_power()

    # -- commun ---------------------------------------------------------------
    def refresh(self) -> None:
        if self.output is not None:
            gen = self.output.generator
            if gen.finished:
                self.stop_audio()
            else:
                self.audio_status.setText(
                    f"Son en cours : {gen.elapsed_s:.0f} s sur {self._audio_settings.duration_s:.0f} s")
        try:
            while True:
                self._carrier_finished(self._tx_done.get_nowait())
        except queue.Empty:
            pass
        tx = self.transmitter
        if tx is not None and tx.active and tx.started_at and tx.request is not None:
            left = max(0.0, tx.request.duration_s - (time.time() - tx.started_at))
            self.tx_status.setText(f"Émission en cours : {self._tx_detail}, encore {left:.0f} s")

    def shutdown(self) -> None:
        self.stop_audio()
        if self.transmitter is not None and self.transmitter.active:
            self.transmitter.stop()
            self.transmitter.wait(2.0)
            self.refresh()
        self._timer.stop()
