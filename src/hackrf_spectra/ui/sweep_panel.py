"""Mode balayage large bande (façon Looking Glass) : réglages, vue et liste des signaux."""

from __future__ import annotations

import dataclasses
import datetime as _dt
import time
from pathlib import Path
from typing import Callable, Optional

import numpy as np
from PySide6 import QtCore, QtGui, QtWidgets

from ..dsp import regions
from ..dsp.bandplan import T6_REFERENCE_SECONDS, T6_SWEEP_SECONDS, ScanPlan
from ..dsp.signatures import best_label, describe, resemblances
from ..dsp.detection import Persistence, SignalTracker, detect, noise_floor, noise_guard_db
from ..dsp.sweep import (SWEEP_FREQ_MAX_MHZ, TUNE_STEP_MHZ, SweepFrame, SweepPlan, analysis_frames,
                         burst_intercept_probability, repeated_intercept_probability)
from ..hw.sweep_source import SweepSource
from ..io.sweep_csv import SweepCsvWriter, default_filename, read_sweep_csv
from ..mission.compare import DEFAULT_MARGIN_DB, LEGITIME, STATUS_LABELS, SUSPECT, WhitelistEntry, classify
from .spectrum_view import SpectrumView

BIN_WIDTHS_HZ = (10_000, 25_000, 50_000, 100_000, 250_000, 500_000, 1_000_000, 2_000_000, 5_000_000)
PERSISTENCE_CHOICES = (("Aucune", None), ("2 s", 15.0), ("10 s", 3.0), ("Infinie (crête)", 0.0))
DISPLAY_PEAK = "Crête des balayages (salves)"
DISPLAY_MEAN = "Moyenne des balayages"
CUSTOM_PRESET = "Plage libre"
TABLE_REFRESH_S = 0.5
NO_DATA_DB = -140.0
STEP_EDGE_NOTE = "⚠ début de pas : artefact possible"

COLUMNS = ("Fréquence (MHz)", "Crête (dB)", "Actuel (dB)", "Marge (dB)", "Largeur (kHz)",
           "Vu (fois)", "Activité", "Première", "Dernière", "Comparaison", "Ressemble à (indicatif)",
           "Bande (indicatif)")
STATUS_COL = COLUMNS.index("Comparaison")
SIGNATURE_COL = COLUMNS.index("Ressemble à (indicatif)")
BAND_COL = COLUMNS.index("Bande (indicatif)")
UPLINK_COLOR = QtGui.QColor(255, 152, 0, 120)
ROW_COLORS = {SUSPECT: QtGui.QColor(239, 83, 80, 90), LEGITIME: QtGui.QColor(102, 187, 106, 70)}


def _fmt_time(ts: float) -> str:
    return _dt.datetime.fromtimestamp(ts).strftime("%H:%M:%S")


def _fr(text: str) -> str:
    """Virgule décimale à la française."""
    return text.replace(".", ",")


def _int(n: int) -> str:
    return f"{n:,}".replace(",", "\u202f")


def _pct(p: float) -> str:
    return _fr(f"{p * 100:.1f}") + " %" if p < 0.1 else f"{p * 100:.0f} %"


def _fmt_duration(s: float) -> str:
    if s >= 1:
        return _fr(f"{s:.2f} s")
    if s >= 1e-3:
        return _fr(f"{s * 1e3:.1f} ms")
    return f"{s * 1e6:.0f} µs"


KIT_COLOR = QtGui.QColor(255, 0, 255, 110)   # objet test déclaré (magenta, comme la cascade)


class SweepPanel(QtCore.QObject):
    """Regroupe les réglages (``controls``) et l'affichage (``central``) du mode balayage."""

    tune_requested = QtCore.Signal(float)     # double-clic : ouvrir en zoom
    plan_changed = QtCore.Signal()
    reception_stopped = QtCore.Signal()

    def __init__(self, parent: Optional[QtWidgets.QWidget] = None):
        super().__init__(parent)
        self.source: Optional[SweepSource] = None
        self.tracker = SignalTracker()
        self.persistence = Persistence()
        self.writer: Optional[SweepCsvWriter] = None
        self.reference = None
        self.reference_raw = None   # référence telle que lue, avant correction d'antenne
        self.reference_name: Optional[str] = None
        # Renvoie vrai si la pièce en cours est déclarée sans téléphone actif (branché par le panneau Mission).
        self.phone_free: Callable[[], bool] = lambda: False
        # Liste blanche et marge de comparaison (fournies par le panneau Mission).
        self.whitelist: list[WhitelistEntry] = []
        self.margin_db = DEFAULT_MARGIN_DB
        # Objet test déclaré dont la plage recouvre un signal (branché par la fenêtre principale).
        self.kit_match: Callable[[float, float], Optional[str]] = lambda _f, _w: None
        # Destinataires des tranches de 5 MHz (fil de traitement) : enregistrement CSV, relevé de mission.
        self._sinks: tuple[Callable, ...] = ()
        # Vrai pendant un relevé de mission : la liste n'est pas vidée quand la plage change.
        self.keep_signals = False
        self._floor: Optional[np.ndarray] = None
        self._display: Optional[np.ndarray] = None
        self._table_t = 0.0
        self._stats_t = 0.0
        self._detections: list = []
        self.last_frame: Optional[SweepFrame] = None
        # Plan automatique choisi (fiche T6 ou complément 4G/5G) et fenêtres déjà balayées.
        self._scan_plan: ScanPlan = regions.active().scan_plans[0]
        self._t6 = list(self._scan_plan.windows)
        self._done: dict[str, set[int]] = {p.key: set() for p in regions.active().scan_plans}
        self._t6_index = -1
        self._t6_remaining = 0
        self._parent_widget = parent

        self.view = SpectrumView()
        self.view.set_unit("dB")
        self.view.set_center_visible(False)
        self.view.lock_vertical(-100, -10)
        self.view.tune_requested.connect(self.tune_requested)
        self.table = QtWidgets.QTableWidget(0, len(COLUMNS))
        self.table.setHorizontalHeaderLabels(COLUMNS)
        self.table.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.cellDoubleClicked.connect(self._on_table_double_click)
        self.table.setToolTip("Double-clic : écouter ce signal en mode zoom. Clic droit : liste blanche. "
                              "« Comparaison » : liste blanche "
                              "puis écart à la référence affichée (vert).")
        self.central = QtWidgets.QSplitter(QtCore.Qt.Vertical)
        self.central.addWidget(self.view)
        self.central.addWidget(self.table)
        self.central.setStretchFactor(0, 3)
        self.central.setStretchFactor(1, 1)

        self.controls = QtWidgets.QWidget()
        self._build_controls()
        self._t6_timer = QtCore.QTimer(self)
        self._t6_timer.setInterval(1000)
        self._t6_timer.timeout.connect(self._t6_tick)

    # -- réglages ----------------------------------------------------------------
    def _build_controls(self) -> None:
        form = QtWidgets.QFormLayout(self.controls)
        form.setContentsMargins(0, 0, 0, 0)
        form.addRow(_section("Plage balayée"))
        self.preset_box = QtWidgets.QComboBox()
        self._fill_presets()
        form.addRow("Préréglage", self.preset_box)
        self.start_spin = QtWidgets.QSpinBox()
        self.start_spin.setRange(0, SWEEP_FREQ_MAX_MHZ - TUNE_STEP_MHZ)
        self.start_spin.setSuffix(" MHz")
        self.start_spin.setKeyboardTracking(False)
        self.stop_spin = QtWidgets.QSpinBox()
        self.stop_spin.setRange(TUNE_STEP_MHZ, SWEEP_FREQ_MAX_MHZ)
        self.stop_spin.setSuffix(" MHz")
        self.stop_spin.setKeyboardTracking(False)
        form.addRow("Début", self.start_spin)
        form.addRow("Fin", self.stop_spin)
        self.bin_box = QtWidgets.QComboBox()
        for w in BIN_WIDTHS_HZ:
            self.bin_box.addItem(f"{w / 1e3:g} kHz" if w < 1e6 else f"{w / 1e6:g} MHz", w)
        form.addRow("Largeur de case", self.bin_box)
        self.plan_label = QtWidgets.QLabel()
        self.plan_label.setWordWrap(True)
        form.addRow(self.plan_label)

        form.addRow(_section("Affichage"))
        self.goto_spin = QtWidgets.QDoubleSpinBox()
        self.goto_spin.setDecimals(3)
        self.goto_spin.setRange(0, SWEEP_FREQ_MAX_MHZ)
        self.goto_spin.setSuffix(" MHz")
        self.goto_spin.setKeyboardTracking(False)
        self.goto_span = QtWidgets.QComboBox()
        for label, hz in (("± 0,5 MHz", 1e6), ("± 2,5 MHz", 5e6), ("± 10 MHz", 20e6)):
            self.goto_span.addItem(label, hz)
        self.goto_span.setCurrentIndex(1)
        self.goto_button = QtWidgets.QPushButton("Aller")
        row = QtWidgets.QHBoxLayout()
        row.addWidget(self.goto_spin, 2)
        row.addWidget(self.goto_span, 1)
        row.addWidget(self.goto_button)
        form.addRow("Voir autour de", row)
        self.full_view = QtWidgets.QPushButton("Vue complète")
        form.addRow(self.full_view)
        self.y_low = QtWidgets.QSpinBox()
        self.y_low.setRange(-160, 20)
        self.y_low.setValue(-100)
        self.y_low.setSuffix(" dB")
        self.y_high = QtWidgets.QSpinBox()
        self.y_high.setRange(-160, 20)
        self.y_high.setValue(-10)
        self.y_high.setSuffix(" dB")
        row = QtWidgets.QHBoxLayout()
        row.addWidget(self.y_low)
        row.addWidget(QtWidgets.QLabel("à"))
        row.addWidget(self.y_high)
        form.addRow("Échelle verticale", row)
        self.display_box = QtWidgets.QComboBox()
        self.display_box.addItems([DISPLAY_PEAK, DISPLAY_MEAN])
        self.display_box.setToolTip("Crête : garde le maximum de chaque balayage reçu depuis l'image "
                                    "précédente, pour ne pas perdre une salve courte.")
        form.addRow("Courbe", self.display_box)
        self.persist_box = QtWidgets.QComboBox()
        for label, decay in PERSISTENCE_CHOICES:
            self.persist_box.addItem(label, decay)
        self.persist_box.setCurrentIndex(2)
        self.persist_box.setToolTip("Courbe rouge : maintien de crête qui redescend lentement "
                                    "(Infinie = PEAK du Looking Glass).")
        self.persist_reset = QtWidgets.QPushButton("Effacer")
        row = QtWidgets.QHBoxLayout()
        row.addWidget(self.persist_box, 1)
        row.addWidget(self.persist_reset)
        form.addRow("Persistance", row)

        form.addRow(_section("Détection"))
        self.threshold_spin = QtWidgets.QDoubleSpinBox()
        self.threshold_spin.setRange(3, 40)
        self.threshold_spin.setValue(10)
        self.threshold_spin.setSuffix(" dB au-dessus du bruit")
        self.threshold_spin.setToolTip("Écart au niveau médian du bruit. Avec des cases fines, le logiciel "
                                       "relève ce seuil si nécessaire pour que le bruit seul ne déclenche pas.")
        form.addRow("Seuil", self.threshold_spin)
        self.markers_check = QtWidgets.QCheckBox("Repères sur le spectre")
        self.markers_check.setChecked(True)
        self.clear_list = QtWidgets.QPushButton("Vider la liste")
        row = QtWidgets.QHBoxLayout()
        row.addWidget(self.markers_check, 1)
        row.addWidget(self.clear_list)
        form.addRow(row)
        self.poi_label = QtWidgets.QLabel("Balayage arrêté")
        self.poi_label.setWordWrap(True)
        form.addRow(self.poi_label)

        form.addRow(_section("Plan de balayage automatique (fenêtres de 20 MHz)"))
        self.plan_box = QtWidgets.QComboBox()
        self._fill_plans()
        self.plan_box.setToolTip("Les fenêtres suivent la région choisie (menu Région).\n"
                                 "Fiche T6 : bandes du guide. Complément 4G/5G : voies montantes, 5G et Wi-Fi "
                                 "5 GHz absentes de T6.\n"
                                 "Pour une empreinte complète, faites les deux plans dans le même relevé.\n"
                                 "Voies montantes : seules bandes où n'émettent que les téléphones et modules "
                                 "cellulaires (micros GSM, traceurs), à surveiller pièce sans téléphone actif.")
        self.plan_box.currentIndexChanged.connect(self._on_plan_selected)
        form.addRow("Plan", self.plan_box)
        self.t6_list = QtWidgets.QListWidget()
        self._fill_plan_list()
        self.t6_list.setMaximumHeight(150)
        self.t6_list.itemDoubleClicked.connect(self._on_t6_double_click)
        self.t6_list.setToolTip("Double-clic : balayer cette fenêtre. Case cochée = fenêtre écoutée.")
        form.addRow(self.t6_list)
        self.t6_dwell = QtWidgets.QComboBox()
        self.t6_dwell.addItem(f"Référence ({T6_REFERENCE_SECONDS} s)", T6_REFERENCE_SECONDS)
        self.t6_dwell.addItem(f"Balayage ({T6_SWEEP_SECONDS // 60} min)", T6_SWEEP_SECONDS)
        form.addRow("Durée par fenêtre", self.t6_dwell)
        self.t6_button = QtWidgets.QPushButton(self._start_text())
        self.t6_button.setCheckable(True)
        self.t6_button.toggled.connect(self._on_t6_toggled)
        form.addRow(self.t6_button)
        self.t6_status = QtWidgets.QLabel()
        self.t6_status.setWordWrap(True)
        form.addRow(self.t6_status)

        form.addRow(_section("Fichiers (format hackrf_sweep)"))
        self.record_button = QtWidgets.QPushButton("Enregistrer en CSV…")
        self.record_button.setCheckable(True)
        self.record_button.toggled.connect(self._on_record_toggled)
        form.addRow(self.record_button)
        self.ref_button = QtWidgets.QPushButton("Afficher une référence…")
        self.ref_clear = QtWidgets.QPushButton("Retirer")
        row = QtWidgets.QHBoxLayout()
        row.addWidget(self.ref_button, 1)
        row.addWidget(self.ref_clear)
        form.addRow(row)
        self.file_label = QtWidgets.QLabel()
        self.file_label.setWordWrap(True)
        form.addRow(self.file_label)

        self.preset_box.currentIndexChanged.connect(self._on_preset)
        self.start_spin.valueChanged.connect(self._on_range_edited)
        self.stop_spin.valueChanged.connect(self._on_range_edited)
        self.bin_box.currentIndexChanged.connect(self._on_range_edited)
        self.persist_box.currentIndexChanged.connect(self._on_persistence)
        self.goto_button.clicked.connect(self._goto)
        self.goto_spin.valueChanged.connect(self._goto)
        self.goto_span.currentIndexChanged.connect(self._goto)
        self.full_view.clicked.connect(self.view.show_all)
        self.y_low.valueChanged.connect(self._apply_y)
        self.y_high.valueChanged.connect(self._apply_y)
        self.persist_reset.clicked.connect(self._reset_persistence)
        self.clear_list.clicked.connect(self.clear_signals)
        self.ref_button.clicked.connect(self._load_reference)
        self.ref_clear.clicked.connect(lambda: self.set_reference(None))
        self._on_persistence()

    # -- vue ---------------------------------------------------------------------
    def _goto(self) -> None:
        f = self.goto_spin.value() * 1e6
        if f <= 0:  # pas encore de fréquence choisie : ne pas envoyer la vue autour de 0 MHz
            return
        half = float(self.goto_span.currentData()) / 2
        self.view.show_range(f - half, f + half)

    def _apply_y(self) -> None:
        low, high = self.y_low.value(), self.y_high.value()
        if high <= low:
            high = low + 1
        self.view.lock_vertical(low, high)

    # -- région --------------------------------------------------------------------
    def _fill_presets(self) -> None:
        self.preset_box.clear()
        self.preset_box.addItem(CUSTOM_PRESET, None)
        for p in regions.active().presets:
            self.preset_box.addItem(p.name, p)

    def _fill_plans(self) -> None:
        self.plan_box.clear()
        for p in regions.active().scan_plans:
            self.plan_box.addItem(p.name, p.key)

    def region_changed(self) -> None:
        """Nouvelle région : préréglages, plans (cases décochées), bandes et ressemblances."""
        self.t6_button.setChecked(False)
        key = self._scan_plan.key
        for box, fill in ((self.preset_box, self._fill_presets), (self.plan_box, self._fill_plans)):
            box.blockSignals(True)
            fill()
            box.blockSignals(False)
        plans = regions.active().scan_plans
        self._done = {p.key: set() for p in plans}
        i = next(k for k, p in enumerate(plans) if p.key == key)
        self.plan_box.blockSignals(True)
        self.plan_box.setCurrentIndex(i)
        self.plan_box.blockSignals(False)
        self._show_plan(plans[i])
        self._update_table()

    # -- plan --------------------------------------------------------------------
    def set_range(self, low_mhz: int, high_mhz: int, bin_hz: Optional[int] = None) -> None:
        for w in (self.start_spin, self.stop_spin, self.bin_box):
            w.blockSignals(True)
        self.start_spin.setValue(int(low_mhz))
        self.stop_spin.setValue(int(high_mhz))
        if bin_hz is not None:
            i = self.bin_box.findData(int(bin_hz))
            if i >= 0:
                self.bin_box.setCurrentIndex(i)
        for w in (self.start_spin, self.stop_spin, self.bin_box):
            w.blockSignals(False)
        self._plan_updated()

    def _on_preset(self) -> None:
        p = self.preset_box.currentData()
        if p is not None:
            self._clear_for_new_range()
            self.set_range(p.low_mhz, p.high_mhz, p.bin_hz)

    def _on_range_edited(self) -> None:
        self.preset_box.blockSignals(True)
        self.preset_box.setCurrentIndex(0)
        self.preset_box.blockSignals(False)
        self._clear_for_new_range()
        self._plan_updated()

    def _clear_for_new_range(self) -> None:
        """Plage changée à la main : les signaux de l'ancienne plage ne restent pas dans la liste.

        Sauf pendant le plan T6 ou un relevé de mission, qui couvrent plusieurs plages.
        """
        if not self.keep_signals and not self._t6_timer.isActive():
            self.clear_signals()

    def plan(self) -> SweepPlan:
        lo, hi = self.start_spin.value(), self.stop_spin.value()
        if hi <= lo:
            hi = lo + TUNE_STEP_MHZ
        return SweepPlan.create([(lo, hi)], int(self.bin_box.currentData()))

    def _plan_updated(self) -> None:
        try:
            plan = self.plan()
        except ValueError as exc:
            self.plan_label.setText(f"<span style='color:#ef5350'>{exc}</span>")
            return
        lo, hi = plan.ranges_mhz[0]
        text = (f"{lo}–{hi} MHz, {plan.steps} pas de 20 MHz, {_int(plan.total_bins)} cases de "
                + _fr(f"{plan.bin_width / 1e3:.2f}") + " kHz")
        if hi != self.stop_spin.value():
            text += f" (fin portée à {hi} MHz, comme hackrf_sweep)"
        self.plan_label.setText(text)
        if self.source is not None and self.source.running:
            self._reconfigure(plan)
        else:
            self.plan_changed.emit()

    def _reconfigure(self, plan: SweepPlan) -> None:
        self.source.configure(plan)
        if self.writer is not None:
            self.writer.plan = plan
        self._reset_view()
        self.plan_changed.emit()

    # -- marche / arrêt ------------------------------------------------------------
    def attach(self, source: Optional[SweepSource]) -> None:
        """Associe une source démarrée (ou None à l'arrêt)."""
        self.source = source
        if source is None:
            self._stop_recording()
            self.t6_button.setChecked(False)
            self.poi_label.setText("Balayage arrêté")
            self.reception_stopped.emit()
            return
        source.on_segments = self._dispatch_segments
        self._reset_view()

    # -- destinataires des tranches ---------------------------------------------------
    def _dispatch_segments(self, ts, f, lo, hi) -> None:
        for sink in self._sinks:  # tuple : remplacé d'un bloc par l'interface, jamais modifié sur place
            sink(ts, f, lo, hi)

    def add_sink(self, sink: Callable) -> None:
        self._sinks = self._sinks + (sink,)

    def remove_sink(self, sink: Callable) -> None:
        self._sinks = tuple(x for x in self._sinks if x != sink)

    def _reset_view(self) -> None:
        self.persistence.reset()
        self._display = None
        self._floor = None
        self.last_frame = None
        if self.source is not None and self.source.plan is not None:
            self.tracker.tolerance_hz = max(50e3, 2 * self.source.plan.bin_width)
        if self.source is not None and self.source.assembler is not None:
            self.view.set_axis(self.source.assembler.freqs)
            self.view.clear_waterfall()

    # -- boucle d'affichage --------------------------------------------------------
    def refresh(self) -> Optional[SweepFrame]:
        if self.source is None:
            return None
        frame = self.source.take()
        if frame is None:
            return None
        freqs = self.source.assembler.freqs
        self.view.set_axis(freqs)
        now = time.monotonic()
        if frame.new_sweeps:
            self.last_frame = frame
            shown = frame.peak if self.display_box.currentText() == DISPLAY_PEAK else frame.mean
            self._display = shown
            held = None
            if self.persistence_enabled:
                held = self.persistence.update(frame.peak, now)
            self.view.update_spectrum(shown, held, waterfall_row=frame.peak)
            self._floor = noise_floor(freqs, frame.peak)
            self._detections = detect(freqs, frame.peak, self.effective_threshold(frame.new_sweeps),
                                      floor=self._floor)
            self.tracker.update(self._detections)
            self._update_markers()
        elif frame.sweeps_per_second < 2 and frame.total_sweeps == 0:
            # Premier balayage lent : on montre la progression.
            live = np.nan_to_num(frame.live, nan=NO_DATA_DB)
            self.view.update_spectrum(live, None, push_waterfall=False)
        if now - self._table_t >= TABLE_REFRESH_S:
            self._table_t = now
            self._update_table()
        if now - self._stats_t >= 1.0:
            self._stats_t = now
            self._update_stats(frame)
        return frame

    def effective_threshold(self, sweeps: int = 1) -> float:
        """Seuil choisi, relevé si besoin pour que le bruit seul ne déclenche pas."""
        plan = self.source.plan if self.source is not None else self.plan()
        guard = noise_guard_db(analysis_frames(plan.fft_size), plan.total_bins, sweeps)
        return max(self.threshold_spin.value(), guard)

    @property
    def persistence_enabled(self) -> bool:
        return self.persist_box.currentData() is not None

    def _on_persistence(self) -> None:
        decay = self.persist_box.currentData()
        self.persistence.decay = decay or 0.0
        self.persistence.reset()
        if decay is None:
            self.view.max_curve.setData([], [])

    def _reset_persistence(self) -> None:
        self.persistence.reset()
        self.view.max_curve.setData([], [])

    def _update_markers(self) -> None:
        if not self.markers_check.isChecked() or not self._detections:
            self.view.set_markers(np.empty(0), np.empty(0))
            return
        self.view.set_markers(np.array([d.freq_hz for d in self._detections]),
                              np.array([d.level_db for d in self._detections]))

    def _update_stats(self, frame: SweepFrame) -> None:
        plan = self.source.plan
        rate = frame.sweeps_per_second
        dropped = self.source.dropped_transfers
        if rate <= 0:
            self.poi_label.setText(f"{frame.total_sweeps} balayage(s) reçu(s), mesure de la durée en cours…")
            return
        period = 1.0 / rate
        obs = plan.observation_seconds()
        p_gsm = burst_intercept_probability(0.577e-3, period, obs)
        p_10 = burst_intercept_probability(10e-3, period, obs)
        text = (_fr(f"{rate:.1f}") + f" balayages/s, soit un passage toutes les {_fmt_duration(period)} sur "
                f"chaque fréquence (écoute {_fmt_duration(obs)} par passage). Une émission continue ou plus "
                f"longue que {_fmt_duration(period)} est toujours vue. Salve isolée de 10 ms : {_pct(p_10)} de "
                f"chances par salve ; salve GSM (0,58 ms, 217 par s) : {_pct(p_gsm)} par salve, "
                f"{_pct(repeated_intercept_probability(p_gsm, 217))} en 1 s.")
        eff = self.effective_threshold(max(1, round(rate / 30)))
        if eff > self.threshold_spin.value() + 0.05:
            text += _fr(f" Seuil de détection relevé à {eff:.1f} dB") + " (cases fines : bruit plus dispersé)."
        if dropped:
            text += f" {dropped} transferts USB perdus (PC trop chargé)."
        self.poi_label.setText(text)

    def _update_table(self) -> None:
        sigs = sorted(self.tracker.signals, key=lambda s: s.freq_hz)
        self.table.setRowCount(len(sigs))
        phone_free = self.phone_free()
        floor = self._floor
        freqs = self.source.assembler.freqs if self.source and self.source.assembler else None
        for r, s in enumerate(sigs):
            status, comment = self.signal_status(s.freq_hz, s.max_db, s.width_hz)
            compare = "" if (status == "INCONNU" and not comment) else f"{STATUS_LABELS[status]}" + (f" : {comment}" if comment else "")
            margin = ""
            if floor is not None and freqs is not None and freqs.size == floor.size:
                i = int(np.clip(np.searchsorted(freqs, s.freq_hz), 0, freqs.size - 1))
                margin = f"{s.max_db - floor[i]:.1f}"
            values = (f"{s.freq_hz / 1e6:.4f}", f"{s.max_db:.1f}",
                      f"{s.level_db:.1f}" if s.present else "—", margin, f"{s.width_hz / 1e3:.0f}",
                      str(s.hits), _pct(s.occupancy) if s.occupancy > 0.0005 else "< 0,1 %", _fmt_time(s.first_seen), _fmt_time(s.last_seen),
                      compare, "", self._band_text(s.freq_hz))
            found = self.signal_resemblances(s)
            values = values[:SIGNATURE_COL] + (best_label(found),) + values[SIGNATURE_COL + 1:]
            color = ROW_COLORS.get(status)
            kit = self.kit_match(s.freq_hz, s.width_hz)
            if kit:
                values = values[:SIGNATURE_COL] + (f"★ Objet test : {kit}"
                                                   + (f" · {values[SIGNATURE_COL]}" if values[SIGNATURE_COL] else ""),) \
                    + values[SIGNATURE_COL + 1:]
                color = KIT_COLOR
            if status != LEGITIME and phone_free and regions.active().uplink_band(s.freq_hz) is not None:
                values = values[:STATUS_COL] + ("⚠ TÉLÉPHONE en émission (pièce sans téléphone)"
                                                + (f" · {values[STATUS_COL]}" if values[STATUS_COL] else ""),) \
                    + values[STATUS_COL + 1:]
                color = UPLINK_COLOR
            for c, v in enumerate(values):
                item = self.table.item(r, c)
                if item is None:
                    item = QtWidgets.QTableWidgetItem()
                    self.table.setItem(r, c, item)
                item.setText(v)
                item.setData(QtCore.Qt.UserRole, s.freq_hz)
                item.setData(QtCore.Qt.UserRole + 1, s.width_hz)
                item.setBackground(color if color is not None else QtGui.QBrush())
                if c == SIGNATURE_COL:
                    item.setToolTip(describe(found))

    def signal_resemblances(self, s):
        """Signatures connues ressemblant à un signal suivi (aide au tri, jamais un statut)."""
        plan = self.source.plan if self.source is not None else None
        return resemblances(s.freq_hz, s.width_hz, s.occupancy, s.seen_since,
                            float(plan.bin_width) if plan is not None else 0.0,
                            library=regions.active().signatures)

    def signal_status(self, freq_hz: float, level_db: float, width_hz: float) -> tuple[str, str]:
        """Statut (LEGITIME / SUSPECT / INCONNU) d'après la liste blanche et la référence affichée."""
        ref = self.reference
        return classify(freq_hz, level_db, width_hz, self.whitelist,
                        ref.freqs if ref is not None else None, ref.max_db if ref is not None else None,
                        self.margin_db)

    def selected_signal(self) -> Optional[tuple[float, float]]:
        """Fréquence et largeur (Hz) du signal sélectionné dans la liste."""
        rows = self.table.selectionModel().selectedRows() if self.table.selectionModel() else []
        row = rows[0].row() if rows else self.table.currentRow()
        item = self.table.item(row, 0) if row >= 0 else None
        if item is None:
            return None
        return float(item.data(QtCore.Qt.UserRole)), float(item.data(QtCore.Qt.UserRole + 1) or 0.0)

    def _band_text(self, freq_hz: float) -> str:
        text = regions.active().band_name(freq_hz)
        plan = self.source.plan if self.source is not None else None
        if plan is not None and plan.near_step_start(freq_hz):
            text = STEP_EDGE_NOTE + (f" · {text}" if text else "")
        return text

    def clear_signals(self) -> None:
        self.tracker.reset()
        self._detections = []
        self.table.setRowCount(0)
        self._update_markers()

    def _on_table_double_click(self, row: int, _col: int) -> None:
        item = self.table.item(row, 0)
        if item is not None:
            self.tune_requested.emit(float(item.data(QtCore.Qt.UserRole)))

    # -- plans automatiques (T6, complément 4G/5G) ----------------------------------
    def _start_text(self) -> str:
        return f"Lancer le plan {self._scan_plan.short}"

    def _fill_plan_list(self) -> None:
        self.t6_list.clear()
        done = self._done[self._scan_plan.key]
        for i, w in enumerate(self._t6):
            item = QtWidgets.QListWidgetItem(f"{w.band} : {w.low_mhz}–{w.high_mhz} MHz")
            item.setFlags(item.flags() | QtCore.Qt.ItemIsUserCheckable)
            item.setCheckState(QtCore.Qt.Checked if i in done else QtCore.Qt.Unchecked)
            self.t6_list.addItem(item)

    def _save_checks(self) -> None:
        self._done[self._scan_plan.key] = {i for i in range(self.t6_list.count())
                                           if self.t6_list.item(i).checkState() == QtCore.Qt.Checked}

    def _on_plan_selected(self, index: int) -> None:
        plan = regions.active().scan_plans[index]
        if plan.key == self._scan_plan.key:
            return
        if self._t6_timer.isActive():
            self.t6_button.setChecked(False)
        self._save_checks()
        self._show_plan(plan)

    def _show_plan(self, plan: ScanPlan) -> None:
        self._scan_plan = plan
        self._t6 = list(plan.windows)
        self._t6_index = -1
        self._fill_plan_list()
        self.t6_button.setText(self._start_text())
        self.t6_status.clear()

    def select_plan(self, key: str) -> None:
        """Choisit un plan automatique par sa clé (« T6 » ou « 4G5G »)."""
        i = next(k for k, p in enumerate(regions.active().scan_plans) if p.key == key)
        self.plan_box.setCurrentIndex(i)

    def _select_t6(self, index: int) -> None:
        self._t6_index = index
        w = self._t6[index]
        self.t6_list.setCurrentRow(index)
        bin_hz = 25_000 if w.high_mhz - w.low_mhz <= 20 else 250_000
        self.set_range(w.low_mhz, w.high_mhz, bin_hz)
        self.preset_box.blockSignals(True)
        self.preset_box.setCurrentIndex(0)
        self.preset_box.blockSignals(False)

    def _on_t6_double_click(self, item: QtWidgets.QListWidgetItem) -> None:
        self._select_t6(self.t6_list.row(item))

    def _on_t6_toggled(self, on: bool) -> None:
        if on:
            if self.source is None:
                self.t6_status.setText("Démarrez d'abord la réception.")
                self.t6_button.blockSignals(True)
                self.t6_button.setChecked(False)
                self.t6_button.blockSignals(False)
                return
            start = next((i for i in range(len(self._t6))
                          if self.t6_list.item(i).checkState() != QtCore.Qt.Checked), 0)
            self._select_t6(start)
            self._t6_remaining = int(self.t6_dwell.currentData())
            self.t6_button.setText(f"Arrêter le plan {self._scan_plan.short}")
            self._t6_timer.start()
            self._t6_status_text()
        else:
            self._t6_timer.stop()
            self.t6_button.setText(self._start_text())
            if self._t6_index >= 0:
                self.t6_status.setText("Plan interrompu.")

    def _t6_status_text(self) -> None:
        w = self._t6[self._t6_index]
        m, s = divmod(self._t6_remaining, 60)
        self.t6_status.setText(f"Plan {self._scan_plan.short}, fenêtre {self._t6_index + 1}/{len(self._t6)} : {w.band} "
                               f"{w.low_mhz}–{w.high_mhz} MHz, reste {m} min {s:02d} s")

    def _t6_tick(self) -> None:
        self._t6_remaining -= 1
        if self._t6_remaining > 0:
            self._t6_status_text()
            return
        self.t6_list.item(self._t6_index).setCheckState(QtCore.Qt.Checked)
        nxt = next((i for i in range(self._t6_index + 1, len(self._t6))
                    if self.t6_list.item(i).checkState() != QtCore.Qt.Checked), None)
        if nxt is None:
            self._t6_timer.stop()
            self.t6_button.blockSignals(True)
            self.t6_button.setChecked(False)
            self.t6_button.blockSignals(False)
            self.t6_button.setText(self._start_text())
            self.t6_status.setText(f"Plan {self._scan_plan.short} terminé : toutes les fenêtres sont cochées.")
            return
        self._select_t6(nxt)
        self._t6_remaining = int(self.t6_dwell.currentData())
        self._t6_status_text()

    # -- fichiers ------------------------------------------------------------------
    def start_recording(self, path: str | Path) -> None:
        self._stop_recording()
        self.writer = SweepCsvWriter(path, self.source.plan if self.source else self.plan())
        self.add_sink(self.writer.write_segments)
        self.file_label.setText(f"Enregistrement : {Path(path).name}")

    def _stop_recording(self) -> None:
        if self.writer is not None:
            self.remove_sink(self.writer.write_segments)
            self.writer.close()
            self.file_label.setText(f"Enregistré : {self.writer.path.name} ({self.writer.lines} lignes)")
            self.writer = None
        self.record_button.blockSignals(True)
        self.record_button.setChecked(False)
        self.record_button.blockSignals(False)
        self.record_button.setText("Enregistrer en CSV…")

    def _on_record_toggled(self, on: bool) -> None:
        if not on:
            self._stop_recording()
            return
        gains = self.source.gains if self.source else None
        name = default_filename(lna=gains.lna_db if gains else 16, vga=gains.vga_db if gains else 20,
                                amp=gains.amp if gains else False)
        path, _ = QtWidgets.QFileDialog.getSaveFileName(self._parent_widget, "Enregistrer le balayage", name,
                                                        "CSV hackrf_sweep (*.csv)")
        if not path:
            self._stop_recording()
            return
        self.start_recording(path)
        self.record_button.setText("Arrêter l'enregistrement")

    def set_reference(self, path: Optional[str | Path]) -> None:
        if path is None:
            self.reference = None
            self.reference_raw = None
            self.reference_name = None
            self.view.set_reference(None, None)
            self.file_label.setText("")
            self._update_table()
            return
        rec = read_sweep_csv(path)
        self.reference = rec
        self.reference_raw = rec
        self.reference_name = Path(path).name
        self.view.set_reference(rec.freqs, rec.max_db)
        self._update_table()
        self.file_label.setText(f"Référence (vert) : {Path(path).name}, {rec.lines} lignes, crête par case")

    def set_reference_offsets(self, offsets_db: Optional[np.ndarray]) -> None:
        """Corrige les niveaux de la référence (écart de gain d'antenne, en dB par case ; None : aucun)."""
        raw = self.reference_raw
        if raw is None:
            return
        if offsets_db is None or not np.any(offsets_db):
            rec = raw
        else:
            rec = dataclasses.replace(raw, max_db=(raw.max_db + offsets_db).astype(np.float32),
                                      mean_db=(raw.mean_db + offsets_db).astype(np.float32))
        if rec is self.reference:
            return
        self.reference = rec
        self.view.set_reference(rec.freqs, rec.max_db)
        self._update_table()

    def _load_reference(self) -> None:
        path, _ = QtWidgets.QFileDialog.getOpenFileName(self._parent_widget, "Relevé de référence", "",
                                                        "CSV hackrf_sweep (*.csv);;Tous les fichiers (*)")
        if not path:
            return
        try:
            self.set_reference(path)
        except (OSError, ValueError) as exc:
            QtWidgets.QMessageBox.warning(self._parent_widget, "Référence", str(exc))

    # -- réglages persistants --------------------------------------------------------
    def load_settings(self, s: QtCore.QSettings) -> None:
        self.set_range(int(s.value("sweep/start_mhz", 2400)), int(s.value("sweep/stop_mhz", 2500)),
                       int(s.value("sweep/bin_hz", 100_000)))
        self.threshold_spin.setValue(float(s.value("sweep/threshold_db", 10.0)))
        self.persist_box.setCurrentIndex(int(s.value("sweep/persistence", 2)))
        self.display_box.setCurrentIndex(int(s.value("sweep/display", 0)))
        self.y_low.setValue(int(s.value("sweep/y_low", -100)))
        self.y_high.setValue(int(s.value("sweep/y_high", -10)))
        key = str(s.value("sweep/plan", "T6"))
        if any(p.key == key for p in regions.active().scan_plans):
            self.select_plan(key)

    def save_settings(self, s: QtCore.QSettings) -> None:
        s.setValue("sweep/start_mhz", self.start_spin.value())
        s.setValue("sweep/stop_mhz", self.stop_spin.value())
        s.setValue("sweep/bin_hz", self.bin_box.currentData())
        s.setValue("sweep/threshold_db", self.threshold_spin.value())
        s.setValue("sweep/persistence", self.persist_box.currentIndex())
        s.setValue("sweep/display", self.display_box.currentIndex())
        s.setValue("sweep/y_low", self.y_low.value())
        s.setValue("sweep/y_high", self.y_high.value())
        s.setValue("sweep/plan", self._scan_plan.key)

    def shutdown(self) -> None:
        self._t6_timer.stop()
        self._stop_recording()


def _section(title: str) -> QtWidgets.QLabel:
    label = QtWidgets.QLabel(f"<b>{title}</b>")
    label.setContentsMargins(0, 8, 0, 0)
    return label
