"""Écoute façon « RX Audio » et niveau du canal façon « Level » (mode zoom).

``controls`` va dans le panneau de réglages ; ``meter`` s'affiche sous le spectre.
Réception seule : rien n'est enregistré, le son est coupé au démarrage.
"""

from __future__ import annotations

import datetime as _dt
import time
from typing import Optional

import numpy as np
import pyqtgraph as pg
from PySide6 import QtCore, QtWidgets

from ..dsp.demod import MODE_BY_KEY, MODES, SQUELCH_OFF_DB, ListenSettings
from ..hw.hackrf import FREQ_MAX_HZ, FREQ_MIN_HZ

STEPS_HZ = (100, 1_000, 5_000, 6_250, 8_330, 10_000, 12_500, 25_000, 100_000)
HISTORY_S = 60.0
METER_MIN_DB = -130.0
METER_MAX_DB = 0.0
POINT_AVERAGE_S = 1.0
LEGAL_NOTE = ("Écouter un signal, c'est de l'écoute : n'y recourir que si c'est indispensable, "
              "avec l'accord écrit du client, quelques secondes, sans enregistrer. "
              "Le mode « Niveau seul » et le bip mesurent sans produire le son du signal.")


def snap(hz: float, step_hz: float) -> float:
    return round(hz / step_hz) * step_hz


def _fr(x: float, fmt: str = ".1f") -> str:
    return format(x, fmt).replace(".", ",").replace("-", "−")


class ListenPanel(QtCore.QObject):
    changed = QtCore.Signal()               # un réglage d'écoute a changé
    enabled_changed = QtCore.Signal(bool)

    def __init__(self, parent: Optional[QtWidgets.QWidget] = None):
        super().__init__(parent)
        self._bw_by_mode = {m.key: m.bandwidth_hz for m in MODES}
        self._levels: list[tuple[float, float]] = []   # (t, dBFS), fenêtre d'historique
        self._stats: list[float] = []                    # depuis la dernière remise à zéro
        self._points: list[tuple[float, float]] = []     # points notés (t, niveau)
        self.controls = QtWidgets.QWidget()
        self.meter = QtWidgets.QWidget()
        self._build_controls()
        self._build_meter()
        self._on_mode_changed()

    # -- construction -------------------------------------------------------------
    def _build_controls(self) -> None:
        form = QtWidgets.QFormLayout(self.controls)
        form.setContentsMargins(0, 0, 0, 0)
        title = QtWidgets.QLabel("<b>Écoute et niveau (réception seule)</b>")
        title.setContentsMargins(0, 8, 0, 0)
        title.setToolTip(LEGAL_NOTE)
        form.addRow(title)
        self.enable_check = QtWidgets.QCheckBox("Activer")
        self.enable_check.setToolTip("Mesure le niveau du canal et, selon le mode, produit le son.\n" + LEGAL_NOTE)
        form.addRow(self.enable_check)
        self.freq_spin = QtWidgets.QDoubleSpinBox()
        self.freq_spin.setDecimals(4)
        self.freq_spin.setRange(FREQ_MIN_HZ / 1e6, FREQ_MAX_HZ / 1e6)
        self.freq_spin.setSuffix(" MHz")
        self.freq_spin.setKeyboardTracking(False)
        self.freq_spin.setValue(100.0)
        self.freq_spin.setToolTip("Clic sur le spectre : choisir la fréquence d'écoute.\n"
                                  "Double-clic sur une ligne de la liste du balayage : y aller.")
        form.addRow("Fréquence d'écoute", self.freq_spin)
        self.step_box = QtWidgets.QComboBox()
        for s in STEPS_HZ:
            self.step_box.addItem(_fr(s / 1e3, "g") + " kHz", s)
        form.addRow("Pas", self.step_box)
        self.mode_box = QtWidgets.QComboBox()
        for m in MODES:
            self.mode_box.addItem(m.label, m.key)
        self.mode_box.setToolTip(LEGAL_NOTE)
        form.addRow("Mode", self.mode_box)
        self.bw_spin = QtWidgets.QDoubleSpinBox()
        self.bw_spin.setDecimals(1)
        self.bw_spin.setSuffix(" kHz")
        self.bw_spin.setKeyboardTracking(False)
        form.addRow("Bande passante", self.bw_spin)
        self.squelch_spin = QtWidgets.QDoubleSpinBox()
        self.squelch_spin.setRange(SQUELCH_OFF_DB, 0)
        self.squelch_spin.setSingleStep(1)
        self.squelch_spin.setDecimals(0)
        self.squelch_spin.setSuffix(" dBFS")
        self.squelch_spin.setSpecialValueText("désactivé")
        self.squelch_spin.setValue(SQUELCH_OFF_DB)
        self.squelch_spin.setToolTip("Coupe le son tant que le niveau du canal reste sous ce seuil.")
        form.addRow("Squelch", self.squelch_spin)
        self.volume_slider = QtWidgets.QSlider(QtCore.Qt.Horizontal)
        self.volume_slider.setRange(0, 100)
        self.volume_slider.setValue(30)
        form.addRow("Volume", self.volume_slider)
        self.beep_check = QtWidgets.QCheckBox("Bip de niveau")
        self.beep_check.setToolTip("Remplace le son par des bips dont la hauteur (400 à 2600 Hz) et la cadence\n"
                                   "montent avec le niveau au-dessus du seuil : localiser sans regarder l'écran\n"
                                   "et sans écouter le signal (comme l'application Level).")
        self.beep_spin = QtWidgets.QDoubleSpinBox()
        self.beep_spin.setRange(-140, 0)
        self.beep_spin.setDecimals(0)
        self.beep_spin.setSuffix(" dBFS")
        self.beep_spin.setValue(-70)
        self.beep_spin.setToolTip("Réglez-le juste sous le niveau du signal suivi.")
        row = QtWidgets.QHBoxLayout()
        row.addWidget(self.beep_check)
        row.addWidget(QtWidgets.QLabel("seuil"))
        row.addWidget(self.beep_spin)
        form.addRow(row)
        self.status_label = QtWidgets.QLabel()
        self.status_label.setWordWrap(True)
        self.status_label.setStyleSheet("color: #ffb74d;")
        form.addRow(self.status_label)

        self.step_box.currentIndexChanged.connect(self._on_step_changed)
        self.enable_check.toggled.connect(self.enabled_changed)
        self.enable_check.toggled.connect(self._emit_changed)
        self.mode_box.currentIndexChanged.connect(self._on_mode_changed)
        self.freq_spin.valueChanged.connect(self._emit_changed)
        self.bw_spin.valueChanged.connect(self._on_bw_changed)
        self.squelch_spin.valueChanged.connect(self._emit_changed)
        self.volume_slider.valueChanged.connect(self._emit_changed)
        self.beep_check.toggled.connect(self._emit_changed)
        self.beep_spin.valueChanged.connect(self._emit_changed)

    def _build_meter(self) -> None:
        lay = QtWidgets.QHBoxLayout(self.meter)
        lay.setContentsMargins(4, 4, 4, 4)
        left = QtWidgets.QVBoxLayout()
        self.level_label = QtWidgets.QLabel("— dBFS")
        self.level_label.setStyleSheet("font-size: 22pt; font-weight: bold;")
        self.level_label.setMinimumWidth(190)
        left.addWidget(self.level_label)
        self.level_bar = QtWidgets.QProgressBar()
        self.level_bar.setRange(int(METER_MIN_DB * 10), int(METER_MAX_DB * 10))
        self.level_bar.setTextVisible(False)
        left.addWidget(self.level_bar)
        self.stats_label = QtWidgets.QLabel()
        left.addWidget(self.stats_label)
        self.squelch_label = QtWidgets.QLabel()
        left.addWidget(self.squelch_label)
        buttons = QtWidgets.QHBoxLayout()
        self.reset_button = QtWidgets.QPushButton("Remise à zéro")
        self.reset_button.setToolTip("Efface le minimum, la moyenne et le maximum.")
        self.point_button = QtWidgets.QPushButton("Noter le point")
        self.point_button.setToolTip("Fiche T8 : note le niveau moyen de la dernière seconde\n"
                                     "et l'écart avec le point précédent.")
        buttons.addWidget(self.reset_button)
        buttons.addWidget(self.point_button)
        left.addLayout(buttons)
        left.addStretch(1)
        lay.addLayout(left)

        self.history = pg.PlotWidget(background="k")
        self.history.setLabel("left", "Niveau", units="dBFS")
        self.history.setLabel("bottom", "Temps (s)")
        self.history.getAxis("left").enableAutoSIPrefix(False)
        self.history.showGrid(x=True, y=True, alpha=0.3)
        self.history.setXRange(-HISTORY_S, 0, padding=0)
        self.history.setMouseEnabled(x=False, y=True)
        self.history_curve = self.history.plot(pen=pg.mkPen("#ffd54f", width=1))
        self.squelch_line = pg.InfiniteLine(angle=0, pen=pg.mkPen("#ef5350", style=QtCore.Qt.DashLine))
        self.history.addItem(self.squelch_line)
        lay.addWidget(self.history, 3)

        self.points_table = QtWidgets.QTableWidget(0, 3)
        self.points_table.setHorizontalHeaderLabels(("Heure", "Niveau (dBFS)", "Écart (dB)"))
        self.points_table.verticalHeader().setVisible(False)
        self.points_table.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        self.points_table.horizontalHeader().setSectionResizeMode(QtWidgets.QHeaderView.ResizeToContents)
        self.points_table.horizontalHeader().setStretchLastSection(True)
        self.points_table.setMinimumWidth(300)
        self.points_table.setMaximumWidth(380)
        self.points_table.setToolTip("Points notés pour la localisation par approche (fiche T8).\n"
                                     "Le niveau monte d'environ 6 dB à chaque division par deux de la distance.")
        lay.addWidget(self.points_table, 1)

        self.reset_button.clicked.connect(self.reset_stats)
        self.point_button.clicked.connect(self.note_point)

    # -- réglages -------------------------------------------------------------------
    @property
    def enabled(self) -> bool:
        return self.enable_check.isChecked()

    @property
    def mode_key(self) -> str:
        return self.mode_box.currentData()

    @property
    def step_hz(self) -> float:
        return float(self.step_box.currentData())

    def settings(self) -> ListenSettings:
        return ListenSettings(
            mode=self.mode_key,
            listen_hz=self.freq_spin.value() * 1e6,
            bandwidth_hz=self.bw_spin.value() * 1e3,
            squelch_db=self.squelch_spin.value(),
            volume=self.volume_slider.value() / 100.0,
            beep=self.beep_check.isChecked(),
            beep_threshold_db=self.beep_spin.value(),
        )

    def set_frequency(self, hz: float, snap_to_step: bool = True) -> None:
        if snap_to_step:
            hz = snap(hz, self.step_hz)
        self.freq_spin.setValue(hz / 1e6)

    # Méthodes plutôt que lambdas : une lambda qui capture ``self`` dans une connexion Qt
    # peut faire planter Python à la fermeture (ordre de destruction des objets).
    def _emit_changed(self, *_args) -> None:
        self.changed.emit()

    def _on_step_changed(self, *_args) -> None:
        self.freq_spin.setSingleStep(self.step_hz / 1e6)

    def _on_mode_changed(self) -> None:
        m = MODE_BY_KEY[self.mode_key]
        self.bw_spin.blockSignals(True)
        self.bw_spin.setRange(m.min_bw_hz / 1e3, m.max_bw_hz / 1e3)
        self.bw_spin.setSingleStep(0.1 if m.max_bw_hz <= 5_000 else (1.0 if m.max_bw_hz <= 30_000 else 10.0))
        self.bw_spin.setValue(self._bw_by_mode[m.key] / 1e3)
        self.bw_spin.blockSignals(False)
        idx = self.step_box.findData(int(m.step_hz))
        if idx >= 0:
            self.step_box.setCurrentIndex(idx)
        self.changed.emit()

    def _on_bw_changed(self, value_khz: float) -> None:
        self._bw_by_mode[self.mode_key] = value_khz * 1e3
        self.changed.emit()

    def set_status(self, text: str) -> None:
        self.status_label.setText(text)

    def load_settings(self, s: QtCore.QSettings) -> None:
        for m in MODES:
            self._bw_by_mode[m.key] = float(s.value(f"listen/bw_{m.key}", m.bandwidth_hz))
        idx = self.mode_box.findData(s.value("listen/mode", "SPEC"))
        if idx >= 0:
            self.mode_box.setCurrentIndex(idx)
        self._on_mode_changed()
        idx = self.step_box.findData(int(s.value("listen/step_hz", self.step_box.currentData())))
        if idx >= 0:
            self.step_box.setCurrentIndex(idx)
        self.freq_spin.setValue(float(s.value("listen/freq_mhz", 100.0)))
        self.squelch_spin.setValue(float(s.value("listen/squelch_db", SQUELCH_OFF_DB)))
        self.volume_slider.setValue(int(s.value("listen/volume", 30)))
        self.beep_spin.setValue(float(s.value("listen/beep_threshold_db", -70.0)))
        # L'écoute et le bip ne sont jamais réactivés automatiquement.

    def save_settings(self, s: QtCore.QSettings) -> None:
        for key, bw in self._bw_by_mode.items():
            s.setValue(f"listen/bw_{key}", bw)
        s.setValue("listen/mode", self.mode_key)
        s.setValue("listen/step_hz", self.step_box.currentData())
        s.setValue("listen/freq_mhz", self.freq_spin.value())
        s.setValue("listen/squelch_db", self.squelch_spin.value())
        s.setValue("listen/volume", self.volume_slider.value())
        s.setValue("listen/beep_threshold_db", self.beep_spin.value())

    # -- niveau ---------------------------------------------------------------------
    def add_levels(self, items: list[tuple[float, float]], squelch_open: bool) -> None:
        now = time.monotonic()
        self._levels.extend(items)
        self._stats.extend(v for _, v in items)
        cut = now - HISTORY_S
        if self._levels and self._levels[0][0] < cut:
            self._levels = [it for it in self._levels if it[0] >= cut]
        if self._levels:
            t = np.fromiter((it[0] for it in self._levels), float) - now
            v = np.fromiter((it[1] for it in self._levels), float)
            self.history_curve.setData(t, v)
        if items:
            cur = items[-1][1]
            self.level_label.setText(f"{_fr(cur)} dBFS")
            self.level_bar.setValue(int(np.clip(cur, METER_MIN_DB, METER_MAX_DB) * 10))
        if self._stats:
            a = np.asarray(self._stats)
            mean = 10 * np.log10(np.mean(10 ** (a / 10)))
            self.stats_label.setText(f"min {_fr(a.min())}   moy {_fr(mean)}   max {_fr(a.max())} dBFS")
        sq = self.squelch_spin.value()
        self.squelch_line.setVisible(sq > SQUELCH_OFF_DB)
        self.squelch_line.setValue(sq)
        if sq > SQUELCH_OFF_DB:
            self.squelch_label.setText("Squelch ouvert" if squelch_open else "Squelch fermé")
        else:
            self.squelch_label.setText("")

    def clear_levels(self) -> None:
        self._levels.clear()
        self.history_curve.setData([], [])
        self.level_label.setText("— dBFS")
        self.level_bar.setValue(int(METER_MIN_DB * 10))

    def reset_stats(self) -> None:
        self._stats.clear()
        self.stats_label.setText("")

    def recent_level(self, seconds: float = POINT_AVERAGE_S) -> Optional[float]:
        """Moyenne en puissance des mesures des dernières ``seconds`` secondes."""
        if not self._levels:
            return None
        t_end = self._levels[-1][0]
        vals = [v for t, v in self._levels if t >= t_end - seconds]
        return float(10 * np.log10(np.mean(10 ** (np.asarray(vals) / 10))))

    def note_point(self) -> Optional[float]:
        level = self.recent_level()
        if level is None:
            return None
        diff = level - self._points[-1][1] if self._points else None
        self._points.append((time.time(), level))
        row = self.points_table.rowCount()
        self.points_table.insertRow(row)
        cells = (_dt.datetime.now().strftime("%H:%M:%S"), _fr(level),
                 "" if diff is None else ("+" if diff >= 0 else "") + _fr(diff))
        for col, text in enumerate(cells):
            self.points_table.setItem(row, col, QtWidgets.QTableWidgetItem(text))
        self.points_table.scrollToBottom()
        return level
