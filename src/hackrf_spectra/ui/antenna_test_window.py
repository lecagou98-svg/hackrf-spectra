"""Fenêtre « Test d'antennes » : quelles bandes chaque antenne reçoit, mesuré sur les émetteurs ambiants.

Réception seule. Le balayage de la fenêtre principale alimente la mesure (``feed``) ; chaque
antenne est mesurée à son tour, au même endroit et avec les mêmes gains, plus une mesure
témoin sans antenne. Voir ``dsp/antenna_test.py`` pour la méthode et ses limites.
"""

from __future__ import annotations

import csv
import datetime as _dt
import time
from pathlib import Path
from typing import Callable, Optional, Sequence

import numpy as np
import pyqtgraph as pg
from PySide6 import QtCore, QtGui, QtWidgets

from ..dsp.antenna_test import (ambient_bands, FAIR, GOOD, NO_GAIN, NOT_MEASURED, POOR, UNKNOWN, WITNESS_NAME,
                                Accumulator, Measurement, Result, analyse, relative_gains, smoothed)
from ..mission.antennas import AntennaProfile, AntennaStore, GainBand

DEFAULT_DURATION_S = 30
SWEEP_LOW_MHZ, SWEEP_HIGH_MHZ, SWEEP_BIN_HZ = 70, 6000, 1_000_000
FOLDER_NAME = "tests-antennes"
VERDICT_COLORS = {GOOD: QtGui.QColor(102, 187, 106, 110), FAIR: QtGui.QColor(255, 213, 79, 110),
                  POOR: QtGui.QColor(239, 83, 80, 100), NO_GAIN: QtGui.QColor(239, 83, 80, 100),
                  UNKNOWN: QtGui.QColor(120, 144, 156, 60), NOT_MEASURED: QtGui.QColor(120, 144, 156, 30)}
CURVE_COLORS = ("#42a5f5", "#ffa726", "#ab47bc", "#26a69a", "#ef5350", "#d4e157", "#8d6e63")
HELP = (
    "Réception seule, sur les émetteurs déjà présents (FM, DAB+, TNT, relais 4G/5G, DECT, Wi-Fi). "
    "1. « Préparer le balayage » (70–6000 MHz, cases de 1 MHz), gains fixes, ampli coupé conseillé. "
    "2. Mesurez d'abord « Sans antenne (témoin) » (connecteur nu ou bouchon 50 Ω). "
    "3. Mesurez chaque antenne au même endroit, sans bouger le HackRF ni changer les gains. "
    "Le tableau dit où chaque antenne reçoit bien ; ce n'est pas un gain absolu (quelques dB de précision)."
)


def _fr(x: float, fmt: str = "+.1f") -> str:
    return format(x, fmt).replace(".", ",").replace("-", "−")


def _safe(name: str) -> str:
    return "".join(c if c.isalnum() or c in "-_" else "_" for c in name).strip("_") or "antenne"


def write_results_csv(path: Path, result: Result, measures: Sequence[Measurement]) -> None:
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["# Test d'antennes HackRF Spectra", _dt.datetime.now().astimezone().isoformat(timespec="seconds")])
        for m in measures:
            g = m.gains
            w.writerow([f"# Mesure « {m.antenna} »", m.started, f"{m.sweeps} balayages", f"{m.duration_s:.0f} s",
                        f"LNA {g.get('lna_db', '?')} dB, VGA {g.get('vga_db', '?')} dB, "
                        f"ampli {'oui' if g.get('amp') else 'non'}"])
        for text in result.warnings:
            w.writerow(["# Attention", text])
        w.writerow(["Bande", "Début (MHz)", "Fin (MHz)", "Antenne", "Verdict", "Niveau (dB)", "Bruit (dB)",
                    "Au-dessus du bruit (dB)", "Apport / témoin (dB)", "Écart à la meilleure (dB)"])
        for band in result.bands:
            for a in result.antennas:
                c = result.cell(a, band)
                lv = c.level
                w.writerow([band.name, f"{band.low_mhz:g}".replace(".", ","), f"{band.high_mhz:g}".replace(".", ","),
                            a, c.verdict,
                            "" if lv is None else f"{lv.level_db:.1f}".replace(".", ","),
                            "" if lv is None else f"{lv.floor_db:.1f}".replace(".", ","),
                            "" if lv is None else f"{lv.snr_db:.1f}".replace(".", ","),
                            "" if c.over_witness_db is None else f"{c.over_witness_db:.1f}".replace(".", ","),
                            "" if c.vs_best_db is None else f"{c.vs_best_db:.1f}".replace(".", ",")])


def write_measurement_csv(path: Path, m: Measurement) -> None:
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["# Antenne", m.antenna])
        w.writerow(["# Début", m.started])
        w.writerow(["# Balayages", m.sweeps])
        w.writerow(["# Gains", repr(m.gains)])
        w.writerow(["Fréquence (MHz)", "Maximum (dB)", "Moyenne (dB)"])
        for fr, mx, mean in zip(m.freqs_hz, m.max_db, m.mean_db):
            w.writerow([f"{fr / 1e6:.3f}".replace(".", ","), "" if not np.isfinite(mx) else f"{mx:.1f}".replace(".", ","),
                        f"{mean:.1f}".replace(".", ",")])


class AntennaTestWindow(QtWidgets.QDialog):
    profiles_changed = QtCore.Signal()

    def __init__(self, parent: Optional[QtWidgets.QWidget] = None, *, names: Sequence[str] = (),
                 store: Optional[AntennaStore] = None,
                 gains_getter: Callable[[], dict] = lambda: {},
                 prepare_sweep: Callable[[], str] = lambda: "",
                 folder_getter: Callable[[], Optional[Path]] = lambda: None,
                 clock: Callable[[], float] = time.monotonic):
        super().__init__(parent)
        self.setWindowTitle("Test d'antennes (bandes couvertes)")
        self.resize(1000, 760)
        self.store = store
        self._gains = gains_getter
        self._prepare = prepare_sweep
        self._folder = folder_getter
        self._clock = clock
        self.measures: list[Measurement] = []
        self.result: Optional[Result] = None
        self._acc: Optional[Accumulator] = None
        self._build(names)
        self._tick = QtCore.QTimer(self)
        self._tick.timeout.connect(self._on_tick)
        self._tick.start(250)

    # -- interface ----------------------------------------------------------------------------
    def _build(self, names: Sequence[str]) -> None:
        lay = QtWidgets.QVBoxLayout(self)
        help_label = QtWidgets.QLabel(HELP)
        help_label.setWordWrap(True)
        lay.addWidget(help_label)

        row = QtWidgets.QHBoxLayout()
        self.prepare_button = QtWidgets.QPushButton("Préparer le balayage 70–6000 MHz")
        row.addWidget(self.prepare_button)
        row.addWidget(QtWidgets.QLabel("Antenne"))
        self.antenna_box = QtWidgets.QComboBox()
        self.antenna_box.setEditable(True)
        self.antenna_box.addItems([WITNESS_NAME] + [n for n in names if n != WITNESS_NAME])
        self.antenna_box.setMinimumWidth(220)
        row.addWidget(self.antenna_box, 1)
        row.addWidget(QtWidgets.QLabel("Durée"))
        self.duration_spin = QtWidgets.QSpinBox()
        self.duration_spin.setRange(10, 600)
        self.duration_spin.setValue(DEFAULT_DURATION_S)
        self.duration_spin.setSuffix(" s")
        row.addWidget(self.duration_spin)
        self.measure_button = QtWidgets.QPushButton("Mesurer cette antenne")
        self.measure_button.setCheckable(True)
        row.addWidget(self.measure_button)
        lay.addLayout(row)

        self.progress = QtWidgets.QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.status = QtWidgets.QLabel("Aucune mesure.")
        self.status.setWordWrap(True)
        lay.addWidget(self.progress)
        lay.addWidget(self.status)

        split = QtWidgets.QSplitter(QtCore.Qt.Vertical)
        self.plot = pg.PlotWidget()
        self.plot.setLabel("bottom", "Fréquence (MHz)")
        self.plot.setLabel("left", "Niveau maximum (dB)")
        self.plot.showGrid(x=True, y=True, alpha=0.3)
        self.plot.addLegend(offset=(10, 10))
        self._band_items: list = []
        self._draw_bands()
        split.addWidget(self.plot)
        self.table = QtWidgets.QTableWidget()
        self.table.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        self.table.verticalHeader().setDefaultSectionSize(36)
        split.addWidget(self.table)
        split.setSizes([300, 360])
        lay.addWidget(split, 1)

        self.summary = QtWidgets.QLabel()
        self.summary.setWordWrap(True)
        self.summary.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
        lay.addWidget(self.summary)

        bottom = QtWidgets.QHBoxLayout()
        self.clear_button = QtWidgets.QPushButton("Tout effacer")
        self.export_button = QtWidgets.QPushButton("Exporter (CSV + image)")
        bottom.addWidget(self.clear_button)
        bottom.addWidget(self.export_button)
        bottom.addStretch(1)
        bottom.addWidget(QtWidgets.QLabel("Référence pour les profils"))
        self.reference_box = QtWidgets.QComboBox()
        bottom.addWidget(self.reference_box)
        self.profiles_button = QtWidgets.QPushButton("Enregistrer dans les profils d'antenne")
        self.profiles_button.setToolTip("Gain de chaque antenne par bande, relatif à la référence (ou au profil "
                                        "de la référence s'il existe) : corrige les comparaisons de relevés.")
        bottom.addWidget(self.profiles_button)
        lay.addLayout(bottom)

        self.prepare_button.clicked.connect(self._on_prepare)
        self.measure_button.toggled.connect(self._on_measure_toggled)
        self.clear_button.clicked.connect(self.clear)
        self.export_button.clicked.connect(lambda: self.export())
        self.profiles_button.clicked.connect(self._on_save_profiles)
        self._refresh()

    # -- mesure -------------------------------------------------------------------------------
    def _draw_bands(self) -> None:
        for item in self._band_items:
            self.plot.removeItem(item)
        self._band_items = []
        for b in ambient_bands():
            item = pg.LinearRegionItem((b.low_mhz, b.high_mhz), movable=False,
                                       brush=pg.mkBrush(255, 255, 255, 18), pen=pg.mkPen(None))
            item.setZValue(-10)
            self.plot.addItem(item)
            self._band_items.append(item)

    def region_changed(self) -> None:
        """Mêmes mesures, reclassées avec les bandes de la nouvelle région."""
        self._draw_bands()
        self._refresh()

    def _on_prepare(self) -> None:
        self.status.setText(self._prepare() or "Balayage préparé.")

    def _on_measure_toggled(self, on: bool) -> None:
        if on:
            self.start_measure(self.antenna_box.currentText())
        elif self._acc is not None:
            self._acc = None
            self.progress.setValue(0)
            self.measure_button.setText("Mesurer cette antenne")
            self.status.setText("Mesure annulée.")

    def start_measure(self, antenna: str, duration_s: Optional[float] = None) -> None:
        antenna = antenna.strip()
        if not antenna:
            self.status.setText("Donnez le nom de l'antenne.")
            self._set_button(False)
            return
        self._acc = Accumulator(antenna, self._gains(), duration_s or self.duration_spin.value(), self._clock())
        self._set_button(True)
        self.measure_button.setText("Annuler la mesure")
        self.status.setText(f"Mesure de « {antenna} » : ne touchez ni au HackRF ni aux gains. "
                            "Le balayage doit tourner (bouton Démarrer).")

    def _set_button(self, on: bool) -> None:
        self.measure_button.blockSignals(True)
        self.measure_button.setChecked(on)
        self.measure_button.blockSignals(False)
        if not on:
            self.measure_button.setText("Mesurer cette antenne")

    @property
    def measuring(self) -> bool:
        return self._acc is not None

    def feed(self, freqs: np.ndarray, peak_db: np.ndarray, mean_db: Optional[np.ndarray], sweeps: int = 1) -> None:
        """Balayages reçus par la fenêtre principale (appelé à chaque rafraîchissement)."""
        if self._acc is None:
            return
        if self._gains() != self._acc.gains:
            self._fail("les gains ont changé pendant la mesure")
            return
        try:
            self._acc.feed(freqs, peak_db, mean_db, sweeps)
        except ValueError as exc:
            self._fail(str(exc))
            return
        self._on_tick()

    def _fail(self, why: str) -> None:
        self._acc = None
        self._set_button(False)
        self.progress.setValue(0)
        self.status.setText(f"Mesure abandonnée : {why}. Recommencez.")

    def _on_tick(self) -> None:
        acc = self._acc
        if acc is None:
            return
        now = self._clock()
        self.progress.setValue(int(100 * acc.progress(now)))
        if acc.done(now):
            self._finish(acc.result(now))
        elif acc.sweeps == 0 and now - acc.t0 > 5:
            self.status.setText(f"Mesure de « {acc.antenna} » : aucun balayage reçu. Passez en mode balayage "
                                "et cliquez sur Démarrer (ou « Préparer le balayage »).")

    def _finish(self, m: Measurement) -> None:
        self._acc = None
        self._set_button(False)
        self.progress.setValue(100)
        self.add_measurement(m)
        self.status.setText(f"« {m.antenna} » mesurée : {m.sweeps} balayages en {m.duration_s:.0f} s."
                            + (" Branchez l'antenne suivante." if m.antenna != WITNESS_NAME else
                               " Branchez maintenant la première antenne."))

    def add_measurement(self, m: Measurement) -> None:
        self.measures = [x for x in self.measures if x.antenna != m.antenna] + [m]
        self._refresh()

    def clear(self) -> None:
        self.measures = []
        self._refresh()
        self.status.setText("Mesures effacées.")

    # -- affichage ----------------------------------------------------------------------------
    def _refresh(self) -> None:
        self.result = analyse(self.measures) if self.measures else None
        self._draw_curves()
        self._fill_table()
        current = self.reference_box.currentText()
        self.reference_box.clear()
        self.reference_box.addItems([m.antenna for m in self.measures if not m.is_witness])
        if current:
            self.reference_box.setCurrentText(current)
        r = self.result
        tested = r.antennas if r is not None else []
        self.profiles_button.setEnabled(len(tested) >= 2 and self.store is not None)
        self.export_button.setEnabled(bool(self.measures))
        if r is None:
            self.summary.setText("")
            return
        lines = [r.summary(a) for a in r.antennas]
        lines += [f"<span style='color:#ffa726'>{w}</span>" for w in r.warnings]
        self.summary.setText("<br>".join(lines))

    def _draw_curves(self) -> None:
        for item in list(self.plot.listDataItems()):
            self.plot.removeItem(item)
        legend = self.plot.plotItem.legend
        if legend is not None:
            legend.clear()
        k = 0
        for m in self.measures:
            x, y = smoothed(m)
            if m.is_witness:
                pen = pg.mkPen("#9e9e9e", width=2, style=QtCore.Qt.DashLine)
            else:
                pen = pg.mkPen(CURVE_COLORS[k % len(CURVE_COLORS)], width=2)
                k += 1
            self.plot.plot(x, y, pen=pen, name=m.antenna)

    def _fill_table(self) -> None:
        r = self.result
        antennas = r.antennas if r is not None else []
        self.table.clear()
        self.table.setColumnCount(1 + len(antennas))
        bands = ambient_bands()
        self.table.setRowCount(len(bands))
        self.table.setHorizontalHeaderLabels(["Bande (émetteurs ambiants)"] + antennas)
        for i, band in enumerate(bands):
            label = f"{band.name}\n{band.low_mhz:g}–{band.high_mhz:g} MHz".replace(".", ",")
            self.table.setItem(i, 0, QtWidgets.QTableWidgetItem(label))
            for j, a in enumerate(antennas, 1):
                c = r.cell(a, band)
                text = c.verdict
                details = []
                if c.over_witness_db is not None and c.verdict not in (NOT_MEASURED,):
                    details.append(f"{_fr(c.over_witness_db)} dB / témoin")
                if c.vs_best_db is not None and c.verdict not in (UNKNOWN, NOT_MEASURED) and len(antennas) > 1:
                    details.append(f"{_fr(c.vs_best_db)} dB / meilleure")
                if details:
                    text += "\n" + ", ".join(details)
                item = QtWidgets.QTableWidgetItem(text)
                item.setBackground(VERDICT_COLORS.get(c.verdict, QtGui.QColor(0, 0, 0, 0)))
                if c.level is not None:
                    item.setToolTip(f"Niveau {c.level.level_db:.1f} dB, bruit {c.level.floor_db:.1f} dB, "
                                    f"{c.level.bins} cases".replace(".", ","))
                self.table.setItem(i, j, item)
        self.table.resizeColumnsToContents()

    # -- export et profils --------------------------------------------------------------------
    def export(self, folder: Optional[str | Path] = None) -> Optional[Path]:
        if not self.measures or self.result is None:
            self.status.setText("Rien à exporter : mesurez d'abord au moins une antenne.")
            return None
        if folder is None:
            base = self._folder()
            if base is not None:
                folder = Path(base) / FOLDER_NAME
            else:
                chosen = QtWidgets.QFileDialog.getExistingDirectory(self, "Dossier où ranger le test d'antennes")
                if not chosen:
                    return None
                folder = chosen
        folder = Path(folder)
        folder.mkdir(parents=True, exist_ok=True)
        stamp = _dt.datetime.now().strftime("%Y-%m-%d_%H%M%S")
        path = folder / f"test-antennes_{stamp}.csv"
        write_results_csv(path, self.result, self.measures)
        for m in self.measures:
            write_measurement_csv(folder / f"test-antennes_{stamp}_{_safe(m.antenna)}.csv", m)
        self.grab().save(str(folder / f"test-antennes_{stamp}.png"))
        self.status.setText(f"Exporté dans {folder} : {path.name} (+ une courbe CSV par antenne et l'image).")
        return path

    def save_profiles(self, reference: str) -> list[AntennaProfile]:
        """Ajoute aux profils d'antenne le gain relatif de chaque antenne mesurée, par bande ambiante."""
        if self.store is None:
            raise ValueError("profils d'antenne indisponibles")
        by_name = {m.antenna: m for m in self.measures if not m.is_witness}
        ref = by_name.get(reference)
        if ref is None:
            raise ValueError("choisissez l'antenne de référence parmi les antennes mesurées")
        if len({tuple(sorted(m.gains.items())) for m in by_name.values()}) > 1:
            raise ValueError("les mesures n'ont pas les mêmes gains")
        ref_profile = self.store.get(reference)
        saved = []
        for name, m in by_name.items():
            if name == reference:
                continue
            gains = relative_gains(ref, m)
            bands = []
            for band, diff, _n in gains:
                base = ref_profile.gain_at((band.low_mhz + band.high_mhz) / 2 * 1e6) if ref_profile else 0.0
                if base is None:
                    continue
                bands.append(GainBand(band.low_mhz * 1e6, band.high_mhz * 1e6, base + diff))
            if not bands:
                continue
            existing = self.store.get(name)
            keys = {(round(b.min_hz), round(b.max_hz)) for b in bands}
            kept = [b for b in (existing.bands if existing else []) if (round(b.min_hz), round(b.max_hz)) not in keys]
            note = (f"test d'antennes du {m.started[:10]}, "
                    + (f"profil « {reference} » + écart mesuré" if ref_profile else f"relatif à « {reference} » = 0 dB"))
            profile = AntennaProfile(name, sorted(kept + bands, key=lambda b: b.min_hz), note)
            self.store.put(profile)
            saved.append(profile)
        if saved:
            self.profiles_changed.emit()
        return saved

    def _on_save_profiles(self) -> None:
        try:
            saved = self.save_profiles(self.reference_box.currentText())
        except (ValueError, OSError) as exc:
            self.status.setText(f"Profils non enregistrés : {exc}")
            return
        if not saved:
            self.status.setText("Aucun profil enregistré : pas de bande où la référence et l'autre antenne voient "
                                "toutes deux des émetteurs nettement au-dessus du bruit.")
            return
        self.status.setText("Profils mis à jour : " + " ; ".join(f"{p.name} ({len(p.bands)} bandes)" for p in saved))

    def shutdown(self) -> None:
        self._tick.stop()
        self._acc = None
