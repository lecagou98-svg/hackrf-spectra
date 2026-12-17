"""Panneau « Émetteurs intermittents » : maintien du maximum et taux d'occupation sur la durée.

Laisser tourner le balayage (ou le zoom) plusieurs minutes, voire une heure, pour
attraper les émetteurs qui ne parlent que de temps en temps (micros qui stockent puis
émettent par rafales, balises). Voir ``dsp/occupancy.py`` pour le classement.
"""

from __future__ import annotations

import csv
import datetime as _dt
import time
from pathlib import Path
from typing import Callable, Optional

import numpy as np
import pyqtgraph as pg
from PySide6 import QtCore, QtGui, QtWidgets

from ..dsp.occupancy import (CLASS_CONTINUOUS, CLASS_PERIODIC, CLASS_SINGLE, CLASS_INTERMITTENT,
                             DEFAULT_GAP_S, EmitterSummary, OccupancyMonitor)

COLUMNS = ("Fréquence (MHz)", "Classement", "Occupation", "Rafales", "Durée moy. rafale",
           "Intervalle moyen", "Crête", "Largeur (kHz)", "Première", "Dernière")
CLASS_COLORS = {CLASS_SINGLE: QtGui.QColor(239, 83, 80, 90), CLASS_INTERMITTENT: QtGui.QColor(255, 167, 38, 90),
                CLASS_PERIODIC: QtGui.QColor(255, 213, 79, 70), CLASS_CONTINUOUS: QtGui.QColor(120, 144, 156, 40)}
CSV_PREFIX = "intermittents"
TABLE_REFRESH_S = 1.0


def _fr(x: float, fmt: str = ".1f") -> str:
    return format(x, fmt).replace(".", ",").replace("-", "−")


def human_duration(s: float) -> str:
    if not np.isfinite(s):
        return "—"
    if s < 1:
        return "< 1 s"
    if s < 120:
        return f"{s:.0f} s"
    if s < 7200:
        return _fr(s / 60, ".1f") + " min"
    return _fr(s / 3600, ".1f") + " h"


def write_csv(path: Path, rows: list[EmitterSummary], unit: str, meta: dict) -> None:
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        for k, v in meta.items():
            w.writerow([f"# {k}", v])
        w.writerow(["Fréquence (MHz)", "Classement", "Occupation (%)", "Rafales", "Durée moyenne rafale (s)",
                    "Durée max rafale (s)", "Intervalle moyen (s)", f"Crête ({unit})", "Largeur (kHz)",
                    "Première", "Dernière"])
        for s in rows:
            w.writerow([_fr(s.freq_hz / 1e6, ".4f").replace("−", "-"), s.classification,
                        _fr(s.occupancy * 100, ".1f"), s.bursts, _fr(s.mean_burst_s, ".1f"),
                        _fr(s.max_burst_s, ".1f"),
                        "" if not np.isfinite(s.period_s) else _fr(s.period_s, ".1f"),
                        _fr(s.max_db, ".1f").replace("−", "-"), _fr(s.width_hz / 1e3, ".1f"),
                        _dt.datetime.fromtimestamp(s.first_seen).astimezone().isoformat(timespec="seconds"),
                        _dt.datetime.fromtimestamp(s.last_seen).astimezone().isoformat(timespec="seconds")])


class IntermittentPanel(QtCore.QObject):
    tune_requested = QtCore.Signal(float)

    def __init__(self, parent: Optional[QtWidgets.QWidget] = None,
                 mission_info: Callable[[], tuple] = lambda: (None, ""),
                 clock: Callable[[], float] = time.time):
        super().__init__(parent)
        self._parent_widget = parent
        self._mission_info = mission_info
        self._clock = clock
        self.monitor = OccupancyMonitor()
        self.unit = "dB"
        self._table_t = 0.0
        self._rows: list[EmitterSummary] = []
        self.widget = QtWidgets.QWidget()
        self._build()

    def _build(self) -> None:
        lay = QtWidgets.QVBoxLayout(self.widget)
        intro = QtWidgets.QLabel(
            "Laissez tourner le balayage (plan T6 ou plage ciblée) ou le zoom plusieurs minutes, "
            "PC et antenne immobiles. Le logiciel garde le maximum vu (courbe rouge) et la part du "
            "temps où chaque fréquence est occupée (courbe orange), puis classe les émetteurs : "
            "les intermittents (rafales) sont en tête. Classement indicatif : beaucoup d'objets "
            "légitimes émettent par rafales (capteurs, compteurs, télécommandes).")
        intro.setWordWrap(True)
        lay.addWidget(intro)
        row = QtWidgets.QHBoxLayout()
        self.observe_button = QtWidgets.QPushButton("Observer")
        self.observe_button.setCheckable(True)
        self.observe_button.setToolTip("Accumule le maximum et l'occupation tant que le bouton est enfoncé.")
        self.clear_button = QtWidgets.QPushButton("Effacer")
        self.clear_button.clicked.connect(self.clear)
        self.export_button = QtWidgets.QPushButton("Exporter CSV")
        self.export_button.clicked.connect(self.export)
        row.addWidget(self.observe_button)
        row.addWidget(self.clear_button)
        row.addWidget(self.export_button)
        lay.addLayout(row)
        form = QtWidgets.QFormLayout()
        self.threshold_spin = QtWidgets.QDoubleSpinBox()
        self.threshold_spin.setRange(3, 40)
        self.threshold_spin.setValue(10)
        self.threshold_spin.setSuffix(" dB au-dessus du bruit")
        self.threshold_spin.setToolTip("En balayage, le seuil de bruit du panneau de détection s'applique "
                                       "s'il est plus haut.")
        self.threshold_spin.valueChanged.connect(lambda v: setattr(self.monitor, "threshold_db", v))
        form.addRow("Seuil", self.threshold_spin)
        self.gap_spin = QtWidgets.QDoubleSpinBox()
        self.gap_spin.setRange(0.5, 60)
        self.gap_spin.setValue(DEFAULT_GAP_S)
        self.gap_spin.setSuffix(" s")
        self.gap_spin.setToolTip("Une absence plus courte ne coupe pas la rafale (balayage lent, images manquées). "
                                 "À augmenter avec un plan de balayage large.")
        self.gap_spin.valueChanged.connect(lambda v: setattr(self.monitor, "gap_s", v))
        form.addRow("Fusion des absences", self.gap_spin)
        lay.addLayout(form)
        self.summary_label = QtWidgets.QLabel("Observation arrêtée.")
        self.summary_label.setWordWrap(True)
        lay.addWidget(self.summary_label)
        self.max_plot = pg.PlotWidget()
        self.max_plot.setLabel("left", "Maximum")
        self.max_plot.setMinimumHeight(110)
        self.max_curve = self.max_plot.plot(pen=pg.mkPen("#ef5350", width=1))
        self.occ_plot = pg.PlotWidget()
        self.occ_plot.setLabel("left", "Occupation (%)")
        self.occ_plot.setLabel("bottom", "Fréquence (MHz)")
        self.occ_plot.setYRange(0, 100)
        self.occ_plot.setMinimumHeight(110)
        self.occ_plot.setXLink(self.max_plot)
        self.occ_curve = self.occ_plot.plot(pen=pg.mkPen("#ffa726", width=1))
        lay.addWidget(self.max_plot, 1)
        lay.addWidget(self.occ_plot, 1)
        self.table = QtWidgets.QTableWidget(0, len(COLUMNS))
        self.table.setHorizontalHeaderLabels(COLUMNS)
        self.table.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setToolTip("Double-clic : écouter ce signal en mode zoom.")
        self.table.cellDoubleClicked.connect(self._on_double_click)
        lay.addWidget(self.table, 2)

    # -- alimentation ------------------------------------------------------------
    @property
    def observing(self) -> bool:
        return self.observe_button.isChecked()

    def feed(self, freqs: np.ndarray, db: np.ndarray, unit: str = "dB", threshold_db: Optional[float] = None,
             floor: Optional[np.ndarray] = None) -> None:
        """Appelé à chaque image (balayage ou zoom) ; ne fait rien si l'observation est arrêtée."""
        if not self.observing or db is None or freqs.size != db.size:
            return
        if unit != self.unit:
            self.monitor.reset()
            self.unit = unit
            self.max_plot.setLabel("left", f"Maximum ({unit})")
        self.monitor.feed(freqs, db, self._clock(), threshold_db=threshold_db, floor=floor)
        now = time.monotonic()
        if now - self._table_t >= TABLE_REFRESH_S:
            self._table_t = now
            self.update_view()

    def clear(self) -> None:
        self.monitor.reset()
        self._rows = []
        self.max_curve.setData([], [])
        self.occ_curve.setData([], [])
        self.table.setRowCount(0)
        self.summary_label.setText("Observation remise à zéro." if self.observing else "Observation arrêtée.")

    def update_view(self) -> None:
        m = self.monitor
        if m.freqs is None:
            return
        mhz = m.freqs / 1e6
        self.max_curve.setData(mhz, m.max_hold)
        occ = m.occupancy_curve()
        if occ is not None:
            self.occ_curve.setData(mhz, occ * 100)
        self._rows = m.summaries()
        counts = {}
        for s in self._rows:
            counts[s.classification] = counts.get(s.classification, 0) + 1
        inter = sum(counts.get(c, 0) for c in (CLASS_SINGLE, CLASS_INTERMITTENT, CLASS_PERIODIC))
        self.summary_label.setText(
            f"Observé {human_duration(m.observed_s)}, {m.frames} images, "
            f"{len(self._rows)} émetteur(s) dont {inter} intermittent(s) "
            f"({counts.get(CLASS_SINGLE, 0)} salve(s) unique(s), {counts.get(CLASS_PERIODIC, 0)} périodique(s)).")
        self.table.setRowCount(len(self._rows))
        for i, s in enumerate(self._rows):
            values = (_fr(s.freq_hz / 1e6, ".4f"), s.classification, _fr(s.occupancy * 100, ".1f") + " %",
                      str(s.bursts), human_duration(s.mean_burst_s), human_duration(s.period_s),
                      _fr(s.max_db, ".1f"), _fr(s.width_hz / 1e3, ".1f"),
                      _dt.datetime.fromtimestamp(s.first_seen).strftime("%H:%M:%S"),
                      _dt.datetime.fromtimestamp(s.last_seen).strftime("%H:%M:%S"))
            color = CLASS_COLORS.get(s.classification)
            for j, v in enumerate(values):
                item = QtWidgets.QTableWidgetItem(v)
                if color is not None:
                    item.setBackground(color)
                self.table.setItem(i, j, item)

    def _on_double_click(self, row: int, _col: int) -> None:
        if 0 <= row < len(self._rows):
            self.tune_requested.emit(self._rows[row].freq_hz)

    # -- export --------------------------------------------------------------------
    def export(self, path: Optional[str | Path] = None) -> Optional[Path]:
        self.update_view()
        if not self._rows:
            self.summary_label.setText("Rien à exporter : lancez d'abord l'observation.")
            return None
        folder, zone = self._mission_info()
        stamp = _dt.datetime.now().strftime("%Y-%m-%d_%H%M%S")
        if path is None:
            if folder is not None:
                safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in zone) or "zone"
                path = Path(folder) / f"{CSV_PREFIX}_{safe}_{stamp}.csv"
            else:
                chosen, _ = QtWidgets.QFileDialog.getSaveFileName(
                    self._parent_widget, "Exporter les émetteurs intermittents",
                    f"{CSV_PREFIX}_{stamp}.csv", "CSV (*.csv)")
                if not chosen:
                    return None
                path = chosen
        path = Path(path)
        m = self.monitor
        meta = {"Zone": zone, "Durée observée (s)": f"{m.observed_s:.0f}", "Images": str(m.frames),
                "Seuil (dB au-dessus du bruit)": _fr(m.threshold_db, ".1f"),
                "Plage (MHz)": f"{m.freqs[0] / 1e6:.3f} - {m.freqs[-1] / 1e6:.3f}" if m.freqs is not None else ""}
        write_csv(path, self._rows, self.unit, meta)
        self.summary_label.setText(f"Exporté : {path.name}")
        return path

    def shutdown(self) -> None:
        self.observe_button.setChecked(False)
