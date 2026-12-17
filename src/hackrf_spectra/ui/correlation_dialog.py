"""Fenêtre « Test de corrélation acoustique » : ce signal retransmet-il le son de la pièce ?

Mode zoom, écoute activée sur le signal suspect (FM étroite, FM large, AM ou BLU). Le PC
joue un son haché selon un motif pseudo-aléatoire ; le logiciel compare l'énergie du son
démodulé, et le niveau du canal radio, à ce motif (voir ``dsp/correlation.py``).

Réception seule. Pendant le test, le son démodulé n'est pas envoyé au haut-parleur (il
fausserait le test par effet Larsen) ; seule son énergie, par tranches de 20 ms, est
gardée le temps du calcul. Rien n'est enregistré.
"""

from __future__ import annotations

import csv
import datetime as _dt
import threading
import time
from pathlib import Path
from typing import Callable, Optional

import numpy as np
import pyqtgraph as pg
from PySide6 import QtCore, QtWidgets

from ..dsp.correlation import (DEFAULT_MAX_LAG_S, FRAME_S, CorrelationResult, EnvelopeMeter, GatedStimulus,
                               Pattern, correlate, mls, resample_series, VERDICT_NO, VERDICT_WEAK, VERDICT_YES)
from ..dsp.demod import AUDIO_RATE, MODE_BY_KEY
from ..dsp.stimulus import KIND_BABBLE, KIND_FILE, KIND_PINK, KIND_SIREN, KIND_TONE, StimulusGenerator, StimulusSettings
from ..hw.audio import AudioUnavailable, StimulusOutput

LOG_NAME = "correlations.csv"
SOUNDS = (KIND_BABBLE, KIND_PINK, KIND_TONE, KIND_SIREN, KIND_FILE)
LENGTHS = ((31, "31 éléments"), (63, "63 éléments (plus sûr, deux fois plus long)"))
SILENT_AUDIO_DB = -90.0     # énergie du son démodulé en dessous : rien à comparer
VERDICT_COLORS = {VERDICT_YES: "#c62828", VERDICT_WEAK: "#ef6c00", VERDICT_NO: "#2e7d32"}

INTRO = (
    "Prouve qu'un émetteur est un micro : le PC joue un son haché (allumé, éteint) selon un "
    "motif tiré au hasard, et le logiciel cherche ce motif dans le signal reçu.<br>"
    "1. Mode zoom, <b>Écoute activée</b> sur le signal suspect, en FM étroite (micros, babyphones "
    "analogiques), FM large, AM ou BLU selon le signal.<br>"
    "2. Haut-parleur du PC ou enceinte dans la pièce, volume d'une conversation.<br>"
    "3. Lancer le test et ne pas parler. Le son démodulé est coupé pendant le test et n'est pas "
    "enregistré.<br>"
    "En « Niveau seul », seul le niveau radio est comparé : utile pour un émetteur numérique qui "
    "ne s'allume qu'au son (VOX).")


def append_log(folder: Optional[str | Path], zone: str, freq_hz: float, mode: str, detail: str,
               audio: Optional[CorrelationResult], level: Optional[CorrelationResult]) -> None:
    """Note le test dans le dossier de mission (``correlations.csv``), s'il y en a un."""
    if folder is None:
        return
    path = Path(folder) / LOG_NAME
    new = not path.exists()

    def num(x: float, fmt: str) -> str:
        return "" if x is None or not np.isfinite(x) else format(x, fmt).replace(".", ",")

    with open(path, "a", newline="", encoding="utf-8-sig" if new else "utf-8") as f:
        w = csv.writer(f, delimiter=";")
        if new:
            w.writerow(["Date et heure", "Zone", "Fréquence (MHz)", "Mode", "Son joué",
                        "Son : verdict", "Son : corrélation", "Son : retard (s)", "Son : p",
                        "Niveau : verdict", "Niveau : corrélation", "Niveau : retard (s)", "Niveau : p"])
        row = [_dt.datetime.now().astimezone().isoformat(timespec="seconds"), zone,
               num(freq_hz / 1e6, ".4f"), mode, detail]
        for res in (audio, level):
            if res is None:
                row += ["", "", "", ""]
            else:
                row += [res.verdict, num(res.r, ".2f"), num(res.lag_s, ".2f"), num(res.p_value, ".3f")]
        w.writerow(row)


class _Collector:
    """Reçoit les blocs de l'écoute (fil de traitement) : énergie du son et niveau du canal."""

    def __init__(self):
        self.meter = EnvelopeMeter(AUDIO_RATE)
        self.levels_t: list[float] = []
        self.levels_db: list[float] = []
        self._lock = threading.Lock()

    def __call__(self, t: float, audio: np.ndarray, level_db: float) -> None:
        with self._lock:
            if audio.size:
                self.meter.push(t, audio)
            if np.isfinite(level_db):
                self.levels_t.append(t)
                self.levels_db.append(level_db)

    def snapshot(self):
        with self._lock:
            t, v = self.meter.series()
            return t.copy(), v.copy(), list(self.levels_t), list(self.levels_db)


class CorrelationDialog(QtWidgets.QDialog):
    def __init__(self, parent: Optional[QtWidgets.QWidget] = None,
                 get_listener: Callable[[], object] = lambda: None,
                 mission_info: Callable[[], tuple] = lambda: (None, ""),
                 output_factory: Callable = StimulusOutput,
                 clock: Callable[[], float] = time.monotonic,
                 surrogates: int = 300):
        super().__init__(parent)
        self.setWindowTitle("Test de corrélation acoustique (preuve d'un micro)")
        self.setModal(False)
        self._get_listener = get_listener
        self._mission_info = mission_info
        self._output_factory = output_factory
        self._clock = clock
        self._surrogates = surrogates
        self.output = None
        self.listener = None
        self.collector: Optional[_Collector] = None
        self.pattern: Optional[Pattern] = None
        self.t_play = 0.0
        self._t_end = 0.0
        self._target: tuple[float, str] = (0.0, "")
        self.audio_result: Optional[CorrelationResult] = None
        self.level_result: Optional[CorrelationResult] = None

        lay = QtWidgets.QVBoxLayout(self)
        intro = QtWidgets.QLabel(INTRO)
        intro.setWordWrap(True)
        lay.addWidget(intro)
        form = QtWidgets.QFormLayout()
        lay.addLayout(form)
        self.target_label = QtWidgets.QLabel("")
        form.addRow("Signal testé", self.target_label)
        self.sound_box = QtWidgets.QComboBox()
        self.sound_box.addItems(SOUNDS)
        self.sound_box.currentIndexChanged.connect(self._on_sound)
        form.addRow("Son", self.sound_box)
        self.tone_spin = QtWidgets.QSpinBox()
        self.tone_spin.setRange(200, 4000)
        self.tone_spin.setSingleStep(100)
        self.tone_spin.setValue(1000)
        self.tone_spin.setSuffix(" Hz")
        form.addRow("Fréquence du son", self.tone_spin)
        wav_row = QtWidgets.QHBoxLayout()
        wav_row.setContentsMargins(0, 0, 0, 0)
        self.wav_edit = QtWidgets.QLineEdit()
        self.wav_edit.setPlaceholderText("Fichier .wav")
        browse = QtWidgets.QPushButton("Choisir…")
        browse.clicked.connect(self._choose_wav)
        wav_row.addWidget(self.wav_edit)
        wav_row.addWidget(browse)
        self.wav_widget = QtWidgets.QWidget()
        self.wav_widget.setLayout(wav_row)
        form.addRow("Fichier", self.wav_widget)
        self.volume_slider = QtWidgets.QSlider(QtCore.Qt.Horizontal)
        self.volume_slider.setRange(5, 100)
        self.volume_slider.setValue(60)
        form.addRow("Volume", self.volume_slider)
        self.chip_spin = QtWidgets.QDoubleSpinBox()
        self.chip_spin.setRange(0.2, 2.0)
        self.chip_spin.setSingleStep(0.1)
        self.chip_spin.setDecimals(1)
        self.chip_spin.setValue(0.5)
        self.chip_spin.setSuffix(" s")
        self.chip_spin.setToolTip("Durée d'un élément du motif. Plus long si le micro met du temps à "
                                  "réagir (VOX lent, compression).")
        form.addRow("Durée d'un élément", self.chip_spin)
        self.length_box = QtWidgets.QComboBox()
        for n, label in LENGTHS:
            self.length_box.addItem(label, n)
        form.addRow("Longueur du motif", self.length_box)
        self.lag_spin = QtWidgets.QDoubleSpinBox()
        self.lag_spin.setRange(0.5, 10.0)
        self.lag_spin.setDecimals(1)
        self.lag_spin.setValue(DEFAULT_MAX_LAG_S)
        self.lag_spin.setSuffix(" s")
        self.lag_spin.setToolTip("Retard maximal cherché entre le son joué et le son reçu. "
                                 "Micro analogique : quelques ms ; numérique : jusqu'à quelques secondes.")
        form.addRow("Retard maximal", self.lag_spin)
        self.duration_label = QtWidgets.QLabel("")
        form.addRow("Durée du test", self.duration_label)
        for w in (self.chip_spin, self.lag_spin):
            w.valueChanged.connect(self._update_duration)
        self.length_box.currentIndexChanged.connect(self._update_duration)

        buttons = QtWidgets.QHBoxLayout()
        self.start_button = QtWidgets.QPushButton("Lancer le test")
        self.start_button.clicked.connect(self.start_test)
        self.stop_button = QtWidgets.QPushButton("Interrompre")
        self.stop_button.setEnabled(False)
        self.stop_button.clicked.connect(lambda: self.stop_test("Test interrompu."))
        buttons.addWidget(self.start_button)
        buttons.addWidget(self.stop_button)
        lay.addLayout(buttons)
        self.progress = QtWidgets.QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        lay.addWidget(self.progress)
        self.status = QtWidgets.QLabel("")
        self.status.setWordWrap(True)
        self.status.setTextFormat(QtCore.Qt.RichText)
        lay.addWidget(self.status)
        self.plot = pg.PlotWidget()
        self.plot.setMinimumHeight(160)
        self.plot.setLabel("bottom", "Temps depuis le début du son (s)")
        self.plot.setLabel("left", "Énergie du son reçu (dB)")
        self.plot.addLegend(offset=(5, 5))
        self.received_curve = self.plot.plot(pen=pg.mkPen("#42a5f5", width=1), name="Reçu (démodulé)")
        self.expected_curve = self.plot.plot(pen=pg.mkPen("#ef5350", width=2), name="Motif joué (recalé)")
        lay.addWidget(self.plot, 1)
        self.resize(620, 760)

        self._timer = QtCore.QTimer(self)
        self._timer.setInterval(200)
        self._timer.timeout.connect(self.tick)
        self._timer.start()
        self._on_sound()
        self._update_duration()
        self.refresh_target()

    # -- réglages ----------------------------------------------------------------
    def _on_sound(self) -> None:
        kind = self.sound_box.currentText()
        self.tone_spin.setEnabled(kind == KIND_TONE)
        self.wav_widget.setEnabled(kind == KIND_FILE)

    def _choose_wav(self) -> None:
        path, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Fichier son", "", "Son WAV (*.wav)")
        if path:
            self.wav_edit.setText(path)

    def test_duration_s(self) -> float:
        n = int(self.length_box.currentData())
        return n * self.chip_spin.value() + self.lag_spin.value() + 0.5

    def _update_duration(self) -> None:
        self.duration_label.setText(f"{self.test_duration_s():.0f} s environ".replace(".", ","))

    def _sound_settings(self, duration_s: float) -> StimulusSettings:
        return StimulusSettings(kind=self.sound_box.currentText(), tone_hz=float(self.tone_spin.value()),
                                volume=self.volume_slider.value() / 100.0, duration_s=duration_s,
                                wav_path=self.wav_edit.text().strip())

    def refresh_target(self) -> str:
        """Met à jour la ligne « Signal testé » ; renvoie le problème qui empêche le test, s'il y en a."""
        listener = self._get_listener()
        if listener is None:
            self.target_label.setText("aucun : passez en mode zoom, démarrez et cochez « Écoute : Activer »")
            return "Activez d'abord l'écoute du signal suspect (mode zoom, Écoute : Activer)."
        s = listener.settings
        mode = MODE_BY_KEY.get(s.mode)
        label = mode.label if mode else s.mode
        text = f"{s.listen_hz / 1e6:.4f} MHz, {label}".replace(".", ",")
        if mode is not None and not mode.audio:
            text += " : niveau radio seulement (choisissez FM/AM/BLU pour comparer le son)"
        self.target_label.setText(text)
        return ""

    # -- déroulement -------------------------------------------------------------
    @property
    def running(self) -> bool:
        return self.collector is not None

    def start_test(self) -> str:
        """Lance le test ; renvoie le message d'erreur, vide si tout va bien."""
        if self.running:
            return ""
        problem = self.refresh_target()
        if problem:
            self.status.setText(problem)
            return problem
        n = int(self.length_box.currentData())
        seed = int(np.random.default_rng().integers(1, 1 << 16))
        self.pattern = Pattern(mls(n, seed), self.chip_spin.value())
        settings = self._sound_settings(self.pattern.duration_s + 1.0)
        if settings.kind == KIND_FILE and not settings.wav_path:
            self.status.setText("Choisissez d'abord un fichier WAV.")
            return self.status.text()
        try:
            gen = GatedStimulus(StimulusGenerator(settings), self.pattern, AUDIO_RATE)
        except (ValueError, OSError) as exc:
            self.status.setText(str(exc))
            return str(exc)
        self.listener = self._get_listener()
        s = self.listener.settings
        self._target = (s.listen_hz, MODE_BY_KEY[s.mode].label if s.mode in MODE_BY_KEY else s.mode)
        self._detail = settings.describe().split(", volume")[0] + f", {n} × {self.pattern.chip_s:g} s"
        self.collector = _Collector()
        self.listener.muted = True
        self.listener.tap = self.collector
        out = self._output_factory(gen)
        try:
            out.start()
        except AudioUnavailable as exc:
            self._detach()
            self.status.setText(str(exc))
            return str(exc)
        self.output = out
        self.t_play = self._clock() + float(getattr(out, "latency_s", 0.0) or 0.0)
        self._t_end = self.t_play + self.pattern.duration_s + self.lag_spin.value() + 0.5
        self.audio_result = self.level_result = None
        self.received_curve.setData([], [])
        self.expected_curve.setData([], [])
        self.start_button.setEnabled(False)
        self.stop_button.setEnabled(True)
        self.progress.setValue(0)
        self.status.setText("Test en cours : ne parlez pas, ne bougez pas l'antenne…")
        return ""

    def _detach(self) -> None:
        if self.listener is not None:
            self.listener.tap = None
            self.listener.muted = False
        if self.output is not None:
            self.output.stop()
            self.output = None

    def stop_test(self, message: str = "") -> None:
        if not self.running:
            return
        self._detach()
        self.collector = None
        self.listener = None
        self.start_button.setEnabled(True)
        self.stop_button.setEnabled(False)
        self.progress.setValue(0)
        if message:
            self.status.setText(message)

    def tick(self) -> None:
        if not self.running:
            if self.isVisible():
                self.refresh_target()
            return
        if self._get_listener() is not self.listener:
            self.stop_test("Test interrompu : l'écoute a été arrêtée ou relancée (fréquence, mode).")
            return
        now = self._clock()
        total = max(1e-6, self._t_end - self.t_play)
        self.progress.setValue(int(np.clip((now - self.t_play) / total * 100, 0, 100)))
        if now >= self._t_end:
            self.finish()

    def finish(self) -> None:
        """Arrête le son, calcule les deux corrélations, affiche et note le résultat."""
        collector, pattern = self.collector, self.pattern
        self._detach()
        self.collector = None
        self.listener = None
        self.start_button.setEnabled(True)
        self.stop_button.setEnabled(False)
        self.progress.setValue(100)
        if collector is None or pattern is None:
            return
        t_audio, e_audio, t_lvl, v_lvl = collector.snapshot()
        max_lag = self.lag_spin.value()
        audio_res = None
        if t_audio.size:
            audio_res = correlate(t_audio, e_audio, pattern, self.t_play, max_lag_s=max_lag,
                                  surrogates=self._surrogates, silent_db=SILENT_AUDIO_DB)
        level_res = None
        if t_lvl:
            grid, lv = resample_series(t_lvl, v_lvl, self.t_play - 1.0, self._t_end)
            level_res = correlate(grid, lv, pattern, self.t_play, max_lag_s=max_lag,
                                  surrogates=self._surrogates)
        self.audio_result, self.level_result = audio_res, level_res
        self._show(t_audio, e_audio, audio_res, pattern)
        folder, zone = self._mission_info()
        append_log(folder, zone, self._target[0], self._target[1], self._detail, audio_res, level_res)
        if folder is not None:
            self.status.setText(self.status.text() + "<br><i>Noté dans correlations.csv.</i>")

    def _show(self, t: np.ndarray, e: np.ndarray, res: Optional[CorrelationResult], pattern: Pattern) -> None:
        lines = []
        for title, r in (("Son démodulé", res), ("Niveau radio", self.level_result)):
            if r is None:
                lines.append(f"<b>{title}</b> : non mesuré")
                continue
            color = VERDICT_COLORS.get(r.verdict, "#555")
            detail = ""
            if np.isfinite(r.r):
                detail = (f" (corrélation {r.r:.2f}, retard {r.lag_s:.2f} s, "
                          f"probabilité de hasard {r.p_value * 100:.1f} %)").replace(".", ",")
            lines.append(f"<b>{title}</b> : <span style='color:{color}'><b>{r.verdict}</b></span>{detail}")
        lines.append("<i>Témoin conseillé : refaire le test sur une radio FM ou un signal connu, "
                     "qui doit sortir « Non corrélé ».</i>")
        self.status.setText("<br>".join(lines))
        if t.size and res is not None and np.isfinite(res.lag_s):
            rel = t - self.t_play
            expected = pattern.value_at(rel - res.lag_s)
            lo, hi = np.nanpercentile(e, 5), np.nanpercentile(e, 95)
            self.received_curve.setData(rel, e)
            self.expected_curve.setData(rel, np.where(np.isfinite(expected), lo + expected * (hi - lo), np.nan),
                                        connect="finite")

    def shutdown(self) -> None:
        self._timer.stop()
        self.stop_test()

    def closeEvent(self, event) -> None:
        self.stop_test("Test interrompu.")
        super().closeEvent(event)
