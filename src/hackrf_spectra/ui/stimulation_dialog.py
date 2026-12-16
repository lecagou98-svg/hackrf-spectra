"""Fenêtre « Stimulation » : réveiller les objets dormants pendant une OSE.

Onglet 1, acoustique : le PC joue un son (parole simulée, tonalité, sirène, bruit,
fichier WAV) pendant que le balayage tourne, pour déclencher les micros VOX.

Onglet 2, séquence sonore : étapes programmables (son, durée, volume), par exemple un
volume croissant pour trouver le seuil de réveil d'un VOX.

Onglets 3 à 5, émission HackRF : porteuse de réveil, balayage de porteuses (plusieurs
fréquences enchaînées, avec une écoute après chacune) et signal de test d'antenne. Tout
reste dans les bandes libres (voir ``hw/wake_carrier.py``), visible et noté dans
``stimulations.csv``. Désactivé tant que la case d'avertissement n'est pas cochée, à chaque
ouverture du logiciel. Le HackRF ne sait pas recevoir et émettre en même temps : la
réception est arrêtée pendant l'émission puis relancée.
"""

from __future__ import annotations

import csv
import datetime as _dt
import queue
import time
from pathlib import Path
from typing import Callable, Optional

from PySide6 import QtCore, QtWidgets

from ..dsp.stimulus import (KIND_FILE, KIND_TONE, KINDS, SEQUENCE_HELP, SEQUENCE_PRESETS, SequenceGenerator,
                            StimulusGenerator, StimulusSettings, describe_sequence, parse_sequence,
                            sequence_duration_s)
from ..hw.audio import AudioUnavailable, StimulusOutput
from ..hw.wake_carrier import (BANDS, DEFAULT_BURST_S, DEFAULT_TXVGA_DB, KEYINGS, MAX_BURST_S, MAX_LISTEN_S,
                               TXVGA_LIMIT_DB, CarrierRefused, CarrierRequest, CarrierTransmitter, DutyLedger,
                               SimulatedCarrierDevice, SweepPlan, band, check_plan, check_request,
                               estimated_power_dbm, sweep_frequencies)

LOG_NAME = "stimulations.csv"
LEDGER_KEY = "stimulation/porteuse_journal"
SEQUENCE_KEY = "stimulation/sequence"

TAB_AUDIO, TAB_SEQUENCE, TAB_CARRIER, TAB_SWEEP, TAB_TEST = range(5)
TX_TABS = (TAB_CARRIER, TAB_SWEEP, TAB_TEST)
SWEEP_DEFAULT_BANDS = ("433", "868.0")

TEST_HELP = (
    "Le HackRF ne peut pas recevoir son propre signal (il n'émet et ne reçoit pas en même temps) : "
    "recevez-le avec un autre appareil. Flipper Zero : menu Matériel > Flipper Zero (panneau "
    "Sub-GHz), mode « Niveau (RSSI) », même fréquence (bandes 433 et 868 MHz). Usages : vérifier qu'une antenne et un "
    "récepteur voient bien un émetteur connu ; mesurer l'affaiblissement d'un mur ou d'une porte "
    "(niveau reçu de part et d'autre) ; s'entraîner à la localisation sur une source cachée par un "
    "collègue. Le signal haché se reconnaît au RSSI qui monte et descend au rythme choisi.")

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

        self.seq_output: Optional[StimulusOutput] = None
        self._tx_purpose = ""
        self._sweep: Optional[dict] = None

        self.tx_header = self._build_tx_header()
        self.tabs = QtWidgets.QTabWidget()
        self.tabs.addTab(self._build_audio_tab(), "Acoustique")
        self.tabs.addTab(self._build_sequence_tab(), "Séquence")
        self.tabs.addTab(self._build_carrier_tab(), "Porteuse")
        self.tabs.addTab(self._build_sweep_tab(), "Balayage")
        self.tabs.addTab(self._build_test_tab(), "Signal de test")
        self.tabs.currentChanged.connect(self._on_tab)
        lay = QtWidgets.QVBoxLayout(self)
        lay.addWidget(self.tx_header)
        lay.addWidget(self.tabs)
        self.resize(640, 760)
        self._tx_status = self.tx_status
        self._closing = False
        self._on_tab(self.tabs.currentIndex())
        self._update_carrier_buttons()

        self._timer = QtCore.QTimer(self)
        self._timer.setInterval(200)
        self._timer.timeout.connect(self.refresh)
        self._timer.start()
        self._on_kind()
        self._on_band()
        self._on_test_band()
        self._update_sweep_summary()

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

    def _build_tx_header(self) -> QtWidgets.QWidget:
        """Avertissement et accord, communs aux trois onglets d'émission, affichés au-dessus d'eux."""
        w = QtWidgets.QWidget()
        lay = QtWidgets.QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        warn = QtWidgets.QLabel(WARNING_TEXT)
        warn.setWordWrap(True)
        warn.setStyleSheet("QLabel { background: #fdecea; border: 1px solid #c62828; padding: 6px; }")
        lay.addWidget(warn)
        self.consent_check = QtWidgets.QCheckBox(
            "J'ai lu l'avertissement, le client est d'accord : autoriser l'émission\n"
            "(jusqu'à la fermeture du logiciel)")
        self.consent_check.setChecked(False)
        self.consent_check.toggled.connect(self._update_carrier_buttons)
        lay.addWidget(self.consent_check)
        self.tx_banner = QtWidgets.QLabel("")
        self.tx_banner.setStyleSheet("QLabel { background: #c62828; color: white; font-weight: bold; "
                                     "padding: 4px; }")
        self.tx_banner.setVisible(False)
        lay.addWidget(self.tx_banner)
        return w

    def _on_tab(self, index: int) -> None:
        self.tx_header.setVisible(index in TX_TABS or self._tx_busy())

    def _tx_busy(self) -> bool:
        return (self.transmitter is not None and self.transmitter.active) or self._sweep is not None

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
        if not hasattr(self, "test_button"):
            return  # fenêtre en cours de construction
        busy = self._tx_busy()
        ok = self.consent_check.isChecked() and not busy
        purpose = self._tx_purpose if busy else ""
        self.tx_button.setEnabled(ok)
        self.tx_stop_button.setEnabled(purpose == "carrier")
        self.sweep_button.setEnabled(ok)
        self.sweep_stop_button.setEnabled(self._sweep is not None)
        self.test_button.setEnabled(ok)
        self.test_stop_button.setEnabled(purpose == "test")
        for wdg in (self.band_box, self.freq_spin, self.tx_duration_spin, self.txvga_spin,
                    self.test_band_box, self.test_freq_spin, self.test_duration_spin, self.test_txvga_spin,
                    self.keying_box, self.sweep_settings):
            wdg.setEnabled(not busy)
        self.tx_banner.setVisible(busy)
        if busy:
            self.tx_header.setVisible(True)
        else:
            self._on_tab(self.tabs.currentIndex())

    def carrier_request(self) -> CarrierRequest:
        return CarrierRequest(freq_hz=round(self.freq_spin.value() * 1e6),
                              duration_s=float(self.tx_duration_spin.value()),
                              txvga_db=int(self.txvga_spin.value()))

    def _factory(self) -> tuple[Callable[[], object], bool]:
        """Fabrique du HackRF et vrai si rien n'est réellement émis (source « Simulé »)."""
        if self._device_factory is not None:
            return self._device_factory, False
        if self._is_simulated():
            return SimulatedCarrierDevice, True
        from ..hw.hackrf import HackRF
        return HackRF, False

    def transmit(self) -> str:
        """Arrête la réception si besoin, émet, puis la relance. Renvoie l'erreur éventuelle."""
        return self._transmit_single(self.carrier_request(), "carrier", self.tx_status,
                                     self.resume_check.isChecked())

    def _transmit_single(self, req: CarrierRequest, purpose: str, status: QtWidgets.QLabel,
                         resume: bool) -> str:
        def error(text: str) -> str:
            status.setText(text)
            return text

        if not self.consent_check.isChecked():
            return error("Cochez d'abord la case d'avertissement.")
        if self._tx_busy():
            return error("Une émission est déjà en cours.")
        factory, simulated = self._factory()
        tx = CarrierTransmitter(factory, self.ledger)
        try:
            check_request(req, self.ledger)  # refus avant de couper la réception
        except CarrierRefused as exc:
            return error(str(exc))
        was_running = self._is_running()
        if was_running:
            self._set_running(False)  # le HackRF ne reçoit pas et n'émet pas en même temps
        self._resume_after_tx = was_running and resume
        try:
            b = tx.start(req, on_done=self._tx_done.put)
        except CarrierRefused as exc:
            if self._resume_after_tx:
                self._set_running(True)
            return error(str(exc))
        self.transmitter = tx
        self._tx_purpose = purpose
        self._tx_status = status
        sim = " (simulation : rien n'est émis)" if simulated else ""
        keyed = ""
        if req.keying[0] > 0:
            keyed = f", hachée {req.keying[0]:g} s / {req.keying[1]:g} s"
        self._tx_detail = (f"{req.freq_hz / 1e6:.3f} MHz, gain {req.txvga_db} dB{keyed}, "
                           f"bande {b.low_hz / 1e6:.3f}–{b.high_hz / 1e6:.3f} MHz").replace(".", ",") + sim
        status.setText(f"Émission en cours : {self._tx_detail}…")
        self.tx_banner.setText(f"ÉMISSION EN COURS : {self._tx_detail}")
        self._update_carrier_buttons()
        return ""

    def _tx_error(self, text: str) -> str:
        self.tx_status.setText(text)
        return text

    def stop_carrier(self) -> None:
        if self.transmitter is not None:
            self.transmitter.stop()

    def _log_tx(self, kind: str, detail: str) -> None:
        tx = self.transmitter
        if tx is not None and tx.request is not None and tx.started_at:
            folder, zone = self._mission_info()
            duration = min(max(0.0, time.time() - tx.started_at), tx.request.duration_s + 1.0)
            append_log(folder, zone, kind, detail, duration)
        if self._settings is not None:
            self._settings.setValue(LEDGER_KEY, self.ledger.to_json())

    def _carrier_finished(self, message: str) -> None:
        if self._tx_purpose == "sweep":
            self._sweep_step_finished(message)
            return
        kind = "Signal de test HackRF" if self._tx_purpose == "test" else "Porteuse HackRF"
        self._log_tx(kind, self._tx_detail)
        text = message
        if self._resume_after_tx and not self._closing:
            self._resume_after_tx = False
            ok = self._set_running(True)
            text += " Réception relancée : regardez ce qui apparaît." if ok else " Relancez la réception."
        self._tx_status.setText(text)
        self._tx_purpose = ""
        self._update_carrier_buttons()
        self._update_power()
        self._update_test_info()
        self._update_sweep_summary()

    # -- onglet séquence sonore -----------------------------------------------
    def _build_sequence_tab(self) -> QtWidgets.QWidget:
        w = QtWidgets.QWidget()
        form = QtWidgets.QFormLayout(w)
        intro = QtWidgets.QLabel(
            "Enchaînez des sons, des volumes et des silences. Exemple : volume croissant pour "
            "trouver à partir de quel niveau un micro VOX se réveille. Lancez le balayage de "
            "contrôle avant.")
        intro.setWordWrap(True)
        form.addRow(intro)
        self.preset_box = QtWidgets.QComboBox()
        self.preset_box.addItem("Ma séquence")
        self.preset_box.addItems(list(SEQUENCE_PRESETS))
        self.preset_box.activated.connect(self._on_preset)
        form.addRow("Modèle", self.preset_box)
        self.seq_edit = QtWidgets.QPlainTextEdit()
        self.seq_edit.setPlaceholderText(SEQUENCE_HELP)
        self.seq_edit.setToolTip(SEQUENCE_HELP)
        saved = self._settings.value(SEQUENCE_KEY, "") if self._settings is not None else ""
        self.seq_edit.setPlainText(str(saved or next(iter(SEQUENCE_PRESETS.values()))))
        if not saved:
            self.preset_box.setCurrentIndex(1)
        self.seq_edit.textChanged.connect(self._update_sequence_info)
        form.addRow(self.seq_edit)
        syntax = QtWidgets.QLabel(SEQUENCE_HELP)
        syntax.setWordWrap(True)
        syntax.setStyleSheet("QLabel { color: #555; }")
        form.addRow(syntax)
        files = QtWidgets.QHBoxLayout()
        load = QtWidgets.QPushButton("Ouvrir…")
        load.clicked.connect(self._load_sequence)
        save = QtWidgets.QPushButton("Enregistrer sous…")
        save.clicked.connect(self._save_sequence)
        files.addWidget(load)
        files.addWidget(save)
        files.addStretch(1)
        form.addRow(files)
        self.repeat_spin = QtWidgets.QSpinBox()
        self.repeat_spin.setRange(1, 20)
        self.repeat_spin.setValue(1)
        self.repeat_spin.setSuffix(" fois")
        self.repeat_spin.valueChanged.connect(self._update_sequence_info)
        form.addRow("Répéter", self.repeat_spin)
        self.seq_info = QtWidgets.QLabel("")
        self.seq_info.setWordWrap(True)
        form.addRow(self.seq_info)
        buttons = QtWidgets.QHBoxLayout()
        self.seq_play_button = QtWidgets.QPushButton("Jouer la séquence")
        self.seq_play_button.clicked.connect(self.play_sequence)
        self.seq_stop_button = QtWidgets.QPushButton("Arrêter")
        self.seq_stop_button.clicked.connect(self.stop_sequence)
        self.seq_stop_button.setEnabled(False)
        buttons.addWidget(self.seq_play_button)
        buttons.addWidget(self.seq_stop_button)
        form.addRow(buttons)
        self.seq_status = QtWidgets.QLabel("")
        self.seq_status.setWordWrap(True)
        form.addRow(self.seq_status)
        self._update_sequence_info()
        return w

    def _on_preset(self) -> None:
        name = self.preset_box.currentText()
        if name in SEQUENCE_PRESETS:
            self.seq_edit.setPlainText(SEQUENCE_PRESETS[name])
            self.preset_box.setCurrentText(name)

    def _update_sequence_info(self) -> None:
        try:
            steps = parse_sequence(self.seq_edit.toPlainText())
        except ValueError as exc:
            self.seq_info.setText(str(exc))
            return
        total = sequence_duration_s(steps, self.repeat_spin.value())
        self.seq_info.setText(f"{len(steps)} étapes, {total:.0f} s en tout ({total / 60:.1f} min).")

    def _load_sequence(self) -> None:
        path, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Séquence", "", "Séquence (*.txt)")
        if path:
            self.seq_edit.setPlainText(Path(path).read_text(encoding="utf-8"))
            self.preset_box.setCurrentIndex(0)

    def _save_sequence(self) -> None:
        path, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Séquence", "sequence.txt", "Séquence (*.txt)")
        if path:
            Path(path).write_text(self.seq_edit.toPlainText(), encoding="utf-8")

    def play_sequence(self) -> str:
        self.stop_sequence(log=False)
        text = self.seq_edit.toPlainText()
        try:
            steps = parse_sequence(text)
            gen = SequenceGenerator(steps, self.repeat_spin.value())
        except (ValueError, OSError) as exc:
            self.seq_status.setText(str(exc))
            return str(exc)
        out = self._output_factory(gen)
        try:
            out.start()
        except AudioUnavailable as exc:
            self.seq_status.setText(str(exc))
            return str(exc)
        if self._settings is not None:
            self._settings.setValue(SEQUENCE_KEY, text)
        self.seq_output = out
        self._seq_detail = describe_sequence(self.preset_box.currentText(), steps, self.repeat_spin.value())
        self.seq_play_button.setEnabled(False)
        self.seq_stop_button.setEnabled(True)
        self.seq_status.setText("Séquence en cours…")
        return ""

    def stop_sequence(self, log: bool = True) -> None:
        if self.seq_output is None:
            return
        out, self.seq_output = self.seq_output, None
        elapsed = out.generator.elapsed_s
        out.stop()
        self.seq_play_button.setEnabled(True)
        self.seq_stop_button.setEnabled(False)
        if log:
            folder, zone = self._mission_info()
            append_log(folder, zone, "Séquence sonore", self._seq_detail, elapsed)
            where = " Noté dans stimulations.csv." if folder is not None else ""
            self.seq_status.setText(f"Séquence terminée après {elapsed:.0f} s.{where}")

    # -- onglet balayage de porteuses -----------------------------------------
    def _build_sweep_tab(self) -> QtWidgets.QWidget:
        w = QtWidgets.QWidget()
        outer = QtWidgets.QVBoxLayout(w)
        intro = QtWidgets.QLabel(
            "Enchaîne de courtes porteuses sur plusieurs fréquences des bandes libres. Après "
            "chacune, la réception est relancée quelques secondes pour voir si un objet s'est "
            "réveillé. Mettez le balayage de réception sur une plage qui couvre les bandes choisies.")
        intro.setWordWrap(True)
        outer.addWidget(intro)
        self.sweep_settings = QtWidgets.QWidget()
        form = QtWidgets.QFormLayout(self.sweep_settings)
        form.setContentsMargins(0, 0, 0, 0)
        self.sweep_band_checks: dict[str, QtWidgets.QCheckBox] = {}
        bands = QtWidgets.QVBoxLayout()
        for b in BANDS:
            c = QtWidgets.QCheckBox(b.label)
            c.setChecked(b.key in SWEEP_DEFAULT_BANDS)
            c.toggled.connect(self._update_sweep_summary)
            self.sweep_band_checks[b.key] = c
            bands.addWidget(c)
        form.addRow("Bandes", bands)
        self.sweep_points_spin = QtWidgets.QSpinBox()
        self.sweep_points_spin.setRange(1, 5)
        self.sweep_points_spin.setValue(1)
        self.sweep_points_spin.setToolTip("1 = fréquence la plus courante de la bande (433,920 MHz…)")
        form.addRow("Fréquences par bande", self.sweep_points_spin)
        self.sweep_dwell_spin = QtWidgets.QDoubleSpinBox()
        self.sweep_dwell_spin.setRange(1, MAX_BURST_S)
        self.sweep_dwell_spin.setDecimals(0)
        self.sweep_dwell_spin.setValue(3)
        self.sweep_dwell_spin.setSuffix(" s")
        form.addRow("Porteuse sur chaque fréquence", self.sweep_dwell_spin)
        self.sweep_listen_spin = QtWidgets.QDoubleSpinBox()
        self.sweep_listen_spin.setRange(0, MAX_LISTEN_S)
        self.sweep_listen_spin.setDecimals(0)
        self.sweep_listen_spin.setValue(10)
        self.sweep_listen_spin.setSuffix(" s")
        self.sweep_listen_spin.setToolTip("0 = enchaîner les porteuses sans écouter entre elles")
        form.addRow("Écoute après chaque porteuse", self.sweep_listen_spin)
        self.sweep_cycles_spin = QtWidgets.QSpinBox()
        self.sweep_cycles_spin.setRange(1, 5)
        self.sweep_cycles_spin.setValue(2)
        self.sweep_cycles_spin.setSuffix(" tour(s)")
        form.addRow("Répéter", self.sweep_cycles_spin)
        self.sweep_txvga_spin = QtWidgets.QSpinBox()
        self.sweep_txvga_spin.setRange(0, TXVGA_LIMIT_DB)
        self.sweep_txvga_spin.setValue(DEFAULT_TXVGA_DB)
        self.sweep_txvga_spin.setSuffix(" dB")
        form.addRow("Gain d'émission (ampli RF coupé)", self.sweep_txvga_spin)
        for spin in (self.sweep_points_spin, self.sweep_dwell_spin, self.sweep_listen_spin,
                     self.sweep_cycles_spin, self.sweep_txvga_spin):
            spin.valueChanged.connect(self._update_sweep_summary)
        outer.addWidget(self.sweep_settings)
        self.sweep_info = QtWidgets.QLabel("")
        self.sweep_info.setWordWrap(True)
        outer.addWidget(self.sweep_info)
        buttons = QtWidgets.QHBoxLayout()
        self.sweep_button = QtWidgets.QPushButton("Lancer le balayage de porteuses")
        self.sweep_button.clicked.connect(self.start_sweep)
        self.sweep_stop_button = QtWidgets.QPushButton("Arrêter")
        self.sweep_stop_button.clicked.connect(self.stop_sweep)
        buttons.addWidget(self.sweep_button)
        buttons.addWidget(self.sweep_stop_button)
        outer.addLayout(buttons)
        self.sweep_status = QtWidgets.QLabel("")
        self.sweep_status.setWordWrap(True)
        outer.addWidget(self.sweep_status)
        outer.addStretch(1)
        return w

    def sweep_plan(self) -> SweepPlan:
        keys = [k for k, c in self.sweep_band_checks.items() if c.isChecked()]
        return SweepPlan(freqs=tuple(sweep_frequencies(keys, self.sweep_points_spin.value())),
                         dwell_s=float(self.sweep_dwell_spin.value()),
                         listen_s=float(self.sweep_listen_spin.value()),
                         txvga_db=int(self.sweep_txvga_spin.value()),
                         cycles=int(self.sweep_cycles_spin.value()))

    def _update_sweep_summary(self) -> None:
        if not hasattr(self, "sweep_info") or self._sweep is not None:
            return
        plan = self.sweep_plan()
        try:
            usage = check_plan(plan, self.ledger)
        except CarrierRefused as exc:
            self.sweep_info.setText(f"<span style='color:#c62828'>{exc}</span>")
            return
        per_band = []
        for key, need in usage.items():
            b = band(key)
            left = self.ledger.remaining_s(b)
            room = "sans limite" if left == float("inf") else f"reste {left:.0f} s / heure"
            per_band.append(f"{b.low_hz / 1e6:.3f}–{b.high_hz / 1e6:.3f} MHz : {need:.0f} s ({room})"
                            .replace(".", ","))
        freqs = ", ".join(f"{f / 1e6:.3f}".replace(".", ",") for f in plan.freqs)
        self.sweep_info.setText(
            f"{len(plan.steps())} porteuses, environ {plan.total_s():.0f} s en tout. Fréquences (MHz) : "
            f"{freqs}.<br>Temps d'émission par bande : {' ; '.join(per_band)}.")

    def start_sweep(self) -> str:
        def error(text: str) -> str:
            self.sweep_status.setText(text)
            return text

        if not self.consent_check.isChecked():
            return error("Cochez d'abord la case d'avertissement.")
        if self._tx_busy():
            return error("Une émission est déjà en cours.")
        plan = self.sweep_plan()
        try:
            check_plan(plan, self.ledger)
        except CarrierRefused as exc:
            return error(str(exc))
        was_running = self._is_running()
        if was_running:
            self._set_running(False)
        self._sweep = {"plan": plan, "steps": plan.steps(), "i": 0, "phase": "tx", "until": 0.0,
                       "was_running": was_running, "stopped": False}
        self._sweep_launch()
        return ""

    def _sweep_launch(self) -> None:
        sw = self._sweep
        req = sw["steps"][sw["i"]]
        sw["phase"] = "tx"
        factory, simulated = self._factory()
        tx = CarrierTransmitter(factory, self.ledger)
        try:
            b = tx.start(req, on_done=self._tx_done.put)
        except CarrierRefused as exc:   # temps d'émission consommé entre-temps
            self._sweep_end(str(exc))
            return
        self.transmitter = tx
        self._tx_purpose = "sweep"
        n = len(sw["steps"])
        sim = " (simulation : rien n'est émis)" if simulated else ""
        self._tx_detail = (f"pas {sw['i'] + 1}/{n} : {req.freq_hz / 1e6:.3f} MHz, gain {req.txvga_db} dB, "
                           f"bande {b.low_hz / 1e6:.3f}–{b.high_hz / 1e6:.3f} MHz").replace(".", ",") + sim
        self.sweep_status.setText(f"Porteuse {self._tx_detail}…")
        self.tx_banner.setText(f"BALAYAGE DE PORTEUSES : {self._tx_detail}")
        self._update_carrier_buttons()

    def _sweep_step_finished(self, message: str) -> None:
        sw = self._sweep
        self._log_tx("Balayage de porteuses", self._tx_detail)
        self._tx_purpose = ""
        if sw is None:
            return
        if sw["stopped"] or message.startswith("Émission impossible"):
            self._sweep_end(message)
            return
        if sw["plan"].listen_s > 0:
            sw["phase"] = "listen"
            sw["until"] = time.monotonic() + sw["plan"].listen_s
            self._set_running(True)
            self.tx_banner.setText(f"BALAYAGE DE PORTEUSES : écoute après le {self._tx_detail.split(' :')[0]}")
            self.sweep_status.setText(f"Écoute ({sw['plan'].listen_s:.0f} s) : regardez ce qui apparaît.")
        else:
            self._sweep_next()

    def _sweep_next(self) -> None:
        sw = self._sweep
        sw["i"] += 1
        if sw["i"] >= len(sw["steps"]):
            self._sweep_end("Balayage de porteuses terminé.")
            return
        if self._is_running():
            self._set_running(False)
        self._sweep_launch()

    def _sweep_tick(self) -> None:
        sw = self._sweep
        if sw is None or sw["phase"] != "listen":
            return
        if sw["stopped"]:
            self._sweep_end("Balayage de porteuses arrêté.")
            return
        left = sw["until"] - time.monotonic()
        if left <= 0:
            self._sweep_next()
        else:
            self.sweep_status.setText(f"Écoute : encore {left:.0f} s. Regardez ce qui apparaît.")

    def stop_sweep(self) -> None:
        if self._sweep is None:
            return
        self._sweep["stopped"] = True
        if self.transmitter is not None and self.transmitter.active:
            self.transmitter.stop()
        else:
            self._sweep_end("Balayage de porteuses arrêté.")

    def _sweep_end(self, message: str) -> None:
        sw, self._sweep = self._sweep, None
        text = message
        if sw is not None and not self._closing and (sw["was_running"] or sw["plan"].listen_s > 0):
            ok = self._is_running() or self._set_running(True)
            text += " Réception en cours : regardez ce qui apparaît." if ok else " Relancez la réception."
        self.sweep_status.setText(text)
        self._update_carrier_buttons()
        self._update_power()
        self._update_test_info()
        self._update_sweep_summary()

    # -- onglet signal de test -------------------------------------------------
    def _build_test_tab(self) -> QtWidgets.QWidget:
        w = QtWidgets.QWidget()
        form = QtWidgets.QFormLayout(w)
        intro = QtWidgets.QLabel(TEST_HELP)
        intro.setWordWrap(True)
        form.addRow(intro)
        self.test_band_box = QtWidgets.QComboBox()
        for b in BANDS:
            self.test_band_box.addItem(b.label, b.key)
        self.test_band_box.currentIndexChanged.connect(self._on_test_band)
        form.addRow("Bande libre", self.test_band_box)
        self.test_freq_spin = QtWidgets.QDoubleSpinBox()
        self.test_freq_spin.setDecimals(3)
        self.test_freq_spin.setSuffix(" MHz")
        self.test_freq_spin.setSingleStep(0.025)
        self.test_freq_spin.valueChanged.connect(self._update_test_info)
        form.addRow("Fréquence", self.test_freq_spin)
        self.keying_box = QtWidgets.QComboBox()
        for label, keying in KEYINGS:
            self.keying_box.addItem(label, keying)
        self.keying_box.setCurrentIndex(1)
        form.addRow("Forme", self.keying_box)
        self.test_duration_spin = QtWidgets.QDoubleSpinBox()
        self.test_duration_spin.setRange(1, MAX_BURST_S)
        self.test_duration_spin.setDecimals(0)
        self.test_duration_spin.setValue(20)
        self.test_duration_spin.setSuffix(" s")
        form.addRow("Durée", self.test_duration_spin)
        self.test_txvga_spin = QtWidgets.QSpinBox()
        self.test_txvga_spin.setRange(0, TXVGA_LIMIT_DB)
        self.test_txvga_spin.setValue(DEFAULT_TXVGA_DB)
        self.test_txvga_spin.setSuffix(" dB")
        self.test_txvga_spin.valueChanged.connect(self._update_test_info)
        form.addRow("Gain d'émission (ampli RF coupé)", self.test_txvga_spin)
        self.test_info = QtWidgets.QLabel("")
        self.test_info.setWordWrap(True)
        form.addRow(self.test_info)
        buttons = QtWidgets.QHBoxLayout()
        self.test_button = QtWidgets.QPushButton("Émettre le signal de test")
        self.test_button.clicked.connect(self.transmit_test)
        self.test_stop_button = QtWidgets.QPushButton("Arrêter l'émission")
        self.test_stop_button.clicked.connect(self.stop_carrier)
        buttons.addWidget(self.test_button)
        buttons.addWidget(self.test_stop_button)
        form.addRow(buttons)
        self.test_status = QtWidgets.QLabel("")
        self.test_status.setWordWrap(True)
        form.addRow(self.test_status)
        return w

    def _on_test_band(self) -> None:
        key = self.test_band_box.currentData()
        b = band(key)
        lo, hi = b.allowed_range()
        self.test_freq_spin.blockSignals(True)
        self.test_freq_spin.setRange(lo / 1e6, hi / 1e6)
        self.test_freq_spin.setValue(b.default_hz / 1e6)
        self.test_freq_spin.blockSignals(False)
        self._update_test_info()

    def _update_test_info(self) -> None:
        if not hasattr(self, "test_info"):
            return
        b = band(self.test_band_box.currentData())
        f = self.test_freq_spin.value() * 1e6
        p = estimated_power_dbm(f, self.test_txvga_spin.value())
        left = self.ledger.remaining_s(b)
        budget = "sans limite de temps" if left == float("inf") else f"reste {left:.0f} s sur l'heure glissante"
        self.test_info.setText(
            f"Puissance estimée : au plus {p:.0f} dBm ({10 ** (p / 10):.4f} mW), à noter avec le niveau "
            f"reçu. Limite réglementaire {b.max_power}, {budget}. Le signal haché est compté comme "
            "une émission continue.")

    def test_request(self) -> CarrierRequest:
        return CarrierRequest(freq_hz=round(self.test_freq_spin.value() * 1e6),
                              duration_s=float(self.test_duration_spin.value()),
                              txvga_db=int(self.test_txvga_spin.value()),
                              keying=tuple(self.keying_box.currentData()))

    def transmit_test(self) -> str:
        return self._transmit_single(self.test_request(), "test", self.test_status, True)

    # -- commun ---------------------------------------------------------------
    def refresh(self) -> None:
        if self.output is not None:
            gen = self.output.generator
            if gen.finished:
                self.stop_audio()
            else:
                self.audio_status.setText(
                    f"Son en cours : {gen.elapsed_s:.0f} s sur {self._audio_settings.duration_s:.0f} s")
        if self.seq_output is not None:
            gen = self.seq_output.generator
            if gen.finished:
                self.stop_sequence()
            else:
                self.seq_status.setText(f"Séquence en cours : étape {gen.step_index + 1}/{len(gen.steps)}, "
                                        f"{gen.elapsed_s:.0f} s")
        try:
            while True:
                self._carrier_finished(self._tx_done.get_nowait())
        except queue.Empty:
            pass
        self._sweep_tick()
        tx = self.transmitter
        if (tx is not None and tx.active and tx.started_at and tx.request is not None
                and self._tx_purpose in ("carrier", "test")):
            left = max(0.0, tx.request.duration_s - (time.time() - tx.started_at))
            self._tx_status.setText(f"Émission en cours : {self._tx_detail}, encore {left:.0f} s")

    def shutdown(self) -> None:
        self._closing = True
        self.stop_audio()
        self.stop_sequence()
        if self._sweep is not None:
            self._sweep["stopped"] = True
        if self.transmitter is not None and self.transmitter.active:
            self.transmitter.stop()
            self.transmitter.wait(2.0)
            self.refresh()
        if self._sweep is not None:
            self._sweep_end("Balayage de porteuses arrêté.")
        self._timer.stop()
