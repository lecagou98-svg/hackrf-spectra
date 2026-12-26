"""Fenêtre « Test de bruit du PC » : le portable pollue-t-il les bandes surveillées ?

Réception seule. Le balayage de la fenêtre principale alimente la mesure (``feed``) ; chaque
condition (référence, secteur, processeur chargé, HackRF près du PC, accessoires, témoin sans
antenne) est mesurée à son tour avec les mêmes gains. Méthode et limites : ``dsp/pc_noise.py``.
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

from ..dsp.pc_noise import (BAD, CLEAN, CONDITION_NAMES, CPU_LOADED, LIGHT, NOT_MEASURED, REFERENCE,
                            Accumulator, CpuLoad, Measurement, Result, analyse, difference_curve,
                            fmt_db, fmt_mhz, instructions, is_reference, power_source, watched_bands)

DEFAULT_DURATION_S = 30
SWEEP_LOW_MHZ, SWEEP_HIGH_MHZ, SWEEP_BIN_HZ = 1, 6000, 1_000_000
FOLDER_NAME = "tests-bruit-pc"
VERDICT_COLORS = {CLEAN: QtGui.QColor(102, 187, 106, 110), LIGHT: QtGui.QColor(255, 213, 79, 110),
                  BAD: QtGui.QColor(239, 83, 80, 110), NOT_MEASURED: QtGui.QColor(120, 144, 156, 30)}
CURVE_COLORS = ("#ffa726", "#ef5350", "#ab47bc", "#42a5f5", "#26a69a", "#d4e157", "#8d6e63")
HELP = (
    "Réception seule : rien n'est émis. Mesure le bruit que le PC ajoute dans les bandes surveillées. "
    "1. Mode avion sur le PC (Wi-Fi et Bluetooth coupés), « Préparer le balayage » (1–6000 MHz, cases de "
    "1 MHz), gains de mission, mêmes gains pour tout l'essai. "
    "2. Mesurez la référence (HackRF à 1–2 m, PC sur batterie, au repos). "
    "3. Mesurez chaque condition à son tour (consigne affichée sous la liste). "
    "4. Refaites la référence à la fin (« Référence (contrôle) ») : elle mesure la variation naturelle du site."
)


def _num(x: Optional[float], fmt: str = ".1f") -> str:
    return "" if x is None or not np.isfinite(x) else format(x, fmt).replace(".", ",")


def _safe(name: str) -> str:
    return "".join(c if c.isalnum() or c in "-_" else "_" for c in name).strip("_")[:60] or "condition"


def write_results_csv(path: Path, result: Result, measures: Sequence[Measurement], notes: dict[str, dict]) -> None:
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["# Test de bruit du PC, HackRF Spectra",
                    _dt.datetime.now().astimezone().isoformat(timespec="seconds")])
        for m in measures:
            g, extra = m.gains, notes.get(m.antenna, {})
            w.writerow([f"# Mesure « {m.antenna} »", m.started, f"{m.sweeps} balayages", f"{m.duration_s:.0f} s",
                        f"LNA {g.get('lna_db', '?')} dB, VGA {g.get('vga_db', '?')} dB, "
                        f"ampli {'oui' if g.get('amp') else 'non'}",
                        f"alimentation {extra.get('power', 'inconnue')}",
                        f"processeur {'chargé' if extra.get('cpu_load') else 'au repos'}"])
        for text in result.warnings:
            w.writerow(["# Attention", text])
        w.writerow(["# Verdict", result.verdict_text()])
        w.writerow([])
        w.writerow(["Condition", "Verdict"])
        for c in result.conditions:
            w.writerow([c, result.verdicts[c]])
        w.writerow([])
        w.writerow(["Bande", "Début (MHz)", "Fin (MHz)", "Condition", "Verdict", "Remontée du plancher (dB)",
                    "Raies", "Raie la plus forte (dB)"])
        for band in result.bands:
            for c in result.conditions:
                cell = result.cell(c, band)
                w.writerow([band.name, _num(band.low_mhz, "g"), _num(band.high_mhz, "g"), c, cell.verdict,
                            _num(cell.rise_db), cell.lines or "", _num(cell.max_excess_db)])
        w.writerow([])
        w.writerow(["Raie (MHz)", "Début (MHz)", "Fin (MHz)", "Condition", "Au-dessus de la référence (dB)",
                    "Niveau (dB)", "Bande", "Vue aussi dans"])
        for ln in result.lines:
            w.writerow([_num(ln.freq_hz / 1e6, ".3f"), _num(ln.low_hz / 1e6, ".3f"), _num(ln.high_hz / 1e6, ".3f"),
                        ln.condition, _num(ln.excess_db), _num(ln.level_db), ln.band, ", ".join(ln.also_in)])


def write_measurement_csv(path: Path, m: Measurement) -> None:
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["# Condition", m.antenna])
        w.writerow(["# Début", m.started])
        w.writerow(["# Balayages", m.sweeps])
        w.writerow(["# Gains", repr(m.gains)])
        w.writerow(["Fréquence (MHz)", "Maximum (dB)", "Moyenne (dB)"])
        for fr, mx, mean in zip(m.freqs_hz, m.max_db, m.mean_db):
            w.writerow([_num(fr / 1e6, ".3f"), _num(mx), _num(mean)])


class PcNoiseWindow(QtWidgets.QDialog):
    tune_requested = QtCore.Signal(float)     # double-clic sur une raie : l'ouvrir en mode zoom

    def __init__(self, parent: Optional[QtWidgets.QWidget] = None, *,
                 gains_getter: Callable[[], dict] = lambda: {},
                 prepare_sweep: Callable[[], str] = lambda: "",
                 folder_getter: Callable[[], Optional[Path]] = lambda: None,
                 power_getter: Callable[[], str] = power_source,
                 cpu_load: Optional[CpuLoad] = None,
                 clock: Callable[[], float] = time.monotonic):
        super().__init__(parent)
        self.setWindowTitle("Test de bruit du PC (réception seule)")
        self.resize(1060, 820)
        self._gains = gains_getter
        self._prepare = prepare_sweep
        self._folder = folder_getter
        self._power = power_getter
        self._clock = clock
        self.cpu = cpu_load or CpuLoad()
        self.measures: list[Measurement] = []
        self.notes: dict[str, dict] = {}       # condition -> alimentation, charge processeur
        self.result: Optional[Result] = None
        self._acc: Optional[Accumulator] = None
        self._acc_cpu = False
        self._build()
        self._tick = QtCore.QTimer(self)
        self._tick.timeout.connect(self._on_tick)
        self._tick.start(250)

    # -- interface ----------------------------------------------------------------------------
    def _build(self) -> None:
        lay = QtWidgets.QVBoxLayout(self)
        help_label = QtWidgets.QLabel(HELP)
        help_label.setWordWrap(True)
        lay.addWidget(help_label)

        row = QtWidgets.QHBoxLayout()
        self.prepare_button = QtWidgets.QPushButton("Préparer le balayage 1–6000 MHz")
        row.addWidget(self.prepare_button)
        row.addWidget(QtWidgets.QLabel("Condition"))
        self.condition_box = QtWidgets.QComboBox()
        self.condition_box.setEditable(True)
        self.condition_box.addItems(CONDITION_NAMES)
        self.condition_box.setMinimumWidth(280)
        row.addWidget(self.condition_box, 1)
        row.addWidget(QtWidgets.QLabel("Durée"))
        self.duration_spin = QtWidgets.QSpinBox()
        self.duration_spin.setRange(10, 600)
        self.duration_spin.setValue(DEFAULT_DURATION_S)
        self.duration_spin.setSuffix(" s")
        row.addWidget(self.duration_spin)
        self.measure_button = QtWidgets.QPushButton("Mesurer cette condition")
        self.measure_button.setCheckable(True)
        row.addWidget(self.measure_button)
        lay.addLayout(row)

        row2 = QtWidgets.QHBoxLayout()
        self.instructions = QtWidgets.QLabel()
        self.instructions.setWordWrap(True)
        self.instructions.setStyleSheet("color:#90caf9")
        row2.addWidget(self.instructions, 1)
        self.cpu_check = QtWidgets.QCheckBox("Charger le processeur pendant la mesure")
        self.cpu_check.setToolTip(f"{self.cpu.threads} fil(s) de calcul, arrêtés à la fin de la mesure. "
                                  "Le balayage peut ralentir un peu.")
        row2.addWidget(self.cpu_check)
        self.power_label = QtWidgets.QLabel()
        row2.addWidget(self.power_label)
        lay.addLayout(row2)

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
        self.plot.setLabel("left", "Écart à la référence (dB, moyenne)")
        self.plot.showGrid(x=True, y=True, alpha=0.3)
        self.plot.addLegend(offset=(10, 10))
        self.plot.addItem(pg.InfiniteLine(pos=6, angle=0, movable=False,
                                          pen=pg.mkPen("#ef5350", width=1, style=QtCore.Qt.DotLine)))
        split.addWidget(self.plot)
        tabs = QtWidgets.QTabWidget()
        self.table = QtWidgets.QTableWidget()
        self.table.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        self.table.verticalHeader().setDefaultSectionSize(34)
        tabs.addTab(self.table, "Par bande")
        self.lines_table = QtWidgets.QTableWidget()
        self.lines_table.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        self.lines_table.setToolTip("Double-clic : ouvrir la raie en mode zoom pour préciser sa fréquence.")
        self.lines_table.cellDoubleClicked.connect(self._on_line_double_clicked)
        tabs.addTab(self.lines_table, "Raies du PC")
        self.tabs = tabs
        split.addWidget(tabs)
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
        lay.addLayout(bottom)

        self.prepare_button.clicked.connect(self._on_prepare)
        self.measure_button.toggled.connect(self._on_measure_toggled)
        self.condition_box.currentTextChanged.connect(self._on_condition_changed)
        self.clear_button.clicked.connect(self.clear)
        self.export_button.clicked.connect(lambda: self.export())
        self._on_condition_changed(self.condition_box.currentText())
        self._refresh()

    def _on_condition_changed(self, name: str) -> None:
        self.instructions.setText(instructions(name.strip()))
        if not self.measuring:
            self.cpu_check.setChecked(name.strip() == CPU_LOADED)
        self._show_power()

    def _show_power(self) -> str:
        p = self._power()
        self.power_label.setText(f"Alimentation : {p}")
        return p

    # -- mesure -------------------------------------------------------------------------------
    def region_changed(self) -> None:
        """Mêmes mesures, reclassées avec les bandes de la nouvelle région."""
        self._refresh()

    def _on_prepare(self) -> None:
        self.status.setText(self._prepare() or "Balayage préparé.")

    def _on_measure_toggled(self, on: bool) -> None:
        if on:
            self.start_measure(self.condition_box.currentText())
        elif self._acc is not None:
            self._stop_measure()
            self.status.setText("Mesure annulée.")

    def start_measure(self, condition: str, duration_s: Optional[float] = None) -> None:
        condition = condition.strip()
        if not condition:
            self.status.setText("Donnez un nom à la condition.")
            self._set_button(False)
            return
        if not is_reference(condition) and not any(is_reference(m.antenna) for m in self.measures):
            self.status.setText(f"Mesurez d'abord « {REFERENCE} » : chaque condition lui est comparée.")
        power = self._show_power()
        self._acc = Accumulator(condition, self._gains(), duration_s or self.duration_spin.value(), self._clock())
        self._acc_cpu = self.cpu_check.isChecked()
        self.notes[condition] = {"power": power, "cpu_load": self._acc_cpu}
        if self._acc_cpu:
            self.cpu.start()
        self._set_button(True)
        self.measure_button.setText("Annuler la mesure")
        warn = ""
        if is_reference(condition) and power == "secteur":
            warn = " Attention : le PC est sur secteur, la référence doit être prise sur batterie."
        self.status.setText(f"Mesure « {condition} » : ne touchez ni au HackRF ni aux gains. Le balayage doit "
                            "tourner (bouton Démarrer)." + warn)

    def _stop_measure(self) -> None:
        self._acc = None
        if self.cpu.running:
            self.cpu.stop()
        self._set_button(False)
        self.progress.setValue(0)

    def _set_button(self, on: bool) -> None:
        self.measure_button.blockSignals(True)
        self.measure_button.setChecked(on)
        self.measure_button.blockSignals(False)
        if not on:
            self.measure_button.setText("Mesurer cette condition")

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
        self._stop_measure()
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
            self.status.setText(f"Mesure « {acc.antenna} » : aucun balayage reçu. Passez en mode balayage "
                                "et cliquez sur Démarrer (ou « Préparer le balayage »).")

    def _finish(self, m: Measurement) -> None:
        self._stop_measure()
        self.progress.setValue(100)
        self.add_measurement(m)
        nxt = self._next_condition(m.antenna)
        self.status.setText(f"« {m.antenna} » mesurée : {m.sweeps} balayages en {m.duration_s:.0f} s."
                            + (f" Condition suivante : « {nxt} »." if nxt else ""))
        if nxt:
            self.condition_box.setCurrentText(nxt)

    def _next_condition(self, done: str) -> str:
        measured = {m.antenna for m in self.measures}
        names = list(CONDITION_NAMES)
        start = names.index(done) + 1 if done in names else 0
        return next((n for n in names[start:] if n not in measured), "")

    def add_measurement(self, m: Measurement, power: Optional[str] = None, cpu_load: Optional[bool] = None) -> None:
        self.measures = [x for x in self.measures if x.antenna != m.antenna] + [m]
        if power is not None or cpu_load is not None:
            self.notes[m.antenna] = {"power": power or "inconnue", "cpu_load": bool(cpu_load)}
        self._refresh()

    def clear(self) -> None:
        self.measures = []
        self.notes = {}
        self._refresh()
        self.status.setText("Mesures effacées.")

    # -- affichage ----------------------------------------------------------------------------
    def _refresh(self) -> None:
        self.result = analyse(self.measures) if self.measures else None
        self._draw_curves()
        self._fill_table()
        self._fill_lines()
        self.export_button.setEnabled(bool(self.measures))
        r = self.result
        if r is None:
            self.summary.setText("")
            return
        lines = [r.summary(c) for c in r.conditions]
        if r.conditions and r.reference:
            color = {CLEAN: "#66bb6a", LIGHT: "#ffd54f", BAD: "#ef5350"}.get(r.overall, "#e0e0e0")
            lines.append(f"<b style='color:{color}'>{r.verdict_text()}</b>")
        for n, extra in self.notes.items():
            if n in r.conditions and n != REFERENCE and extra.get("power") == "secteur" and "secteur" not in n.lower():
                lines.append(f"<span style='color:#ffa726'>« {n} » a été mesurée sur secteur : l'écart peut venir "
                             "du chargeur.</span>")
        lines += [f"<span style='color:#ffa726'>{w}</span>" for w in r.warnings]
        self.summary.setText("<br>".join(lines))

    def _draw_curves(self) -> None:
        for item in list(self.plot.listDataItems()):
            self.plot.removeItem(item)
        legend = self.plot.plotItem.legend
        if legend is not None:
            legend.clear()
        ref = next((m for m in self.measures if is_reference(m.antenna)), None)
        if ref is None:
            return
        k = 0
        for m in self.measures:
            if m is ref or m.freqs_hz.shape != ref.freqs_hz.shape:
                continue
            x, y = difference_curve(ref, m)
            pen = pg.mkPen(CURVE_COLORS[k % len(CURVE_COLORS)], width=2)
            k += 1
            self.plot.plot(x, y, pen=pen, name=m.antenna)

    def _fill_table(self) -> None:
        r = self.result
        conds = r.conditions if r is not None and r.reference else []
        self.table.clear()
        self.table.setColumnCount(1 + len(conds))
        bands = watched_bands()
        self.table.setRowCount(len(bands))
        self.table.setHorizontalHeaderLabels(["Bande surveillée"] + conds)
        for i, band in enumerate(bands):
            label = f"{band.name}\n{band.low_mhz:g}–{band.high_mhz:g} MHz".replace(".", ",")
            self.table.setItem(i, 0, QtWidgets.QTableWidgetItem(label))
            for j, c in enumerate(conds, 1):
                cell = r.cell(c, band)
                text = cell.verdict
                if cell.rise_db is not None:
                    text += f"\nplancher {fmt_db(cell.rise_db)} dB"
                    if cell.lines:
                        text += f", {cell.lines} raie(s) jusqu'à {fmt_db(cell.max_excess_db)} dB"
                item = QtWidgets.QTableWidgetItem(text)
                item.setBackground(VERDICT_COLORS.get(cell.verdict, QtGui.QColor(0, 0, 0, 0)))
                self.table.setItem(i, j, item)
        self.table.resizeColumnsToContents()

    def _fill_lines(self) -> None:
        r = self.result
        lines = r.lines if r is not None else []
        headers = ["Fréquence", "Largeur (MHz)", "Condition", "Au-dessus de la réf. (dB)", "Bande", "Vue aussi dans"]
        self.lines_table.clear()
        self.lines_table.setColumnCount(len(headers))
        self.lines_table.setRowCount(len(lines))
        self.lines_table.setHorizontalHeaderLabels(headers)
        for i, ln in enumerate(lines):
            values = (fmt_mhz(ln.freq_hz), _num(ln.width_mhz, ".0f"), ln.condition, fmt_db(ln.excess_db), ln.band,
                      ", ".join(ln.also_in))
            for j, v in enumerate(values):
                item = QtWidgets.QTableWidgetItem(v)
                if j == 0:
                    item.setData(QtCore.Qt.UserRole, ln.freq_hz)
                if j == 3:
                    item.setBackground(VERDICT_COLORS[BAD if ln.strong else LIGHT])
                self.lines_table.setItem(i, j, item)
        self.lines_table.resizeColumnsToContents()
        self.tabs.setTabText(1, f"Raies du PC ({len(lines)})")

    def _on_line_double_clicked(self, row: int, _col: int) -> None:
        item = self.lines_table.item(row, 0)
        if item is not None and not self.measuring:
            self.tune_requested.emit(float(item.data(QtCore.Qt.UserRole)))

    # -- export -------------------------------------------------------------------------------
    def export(self, folder: Optional[str | Path] = None) -> Optional[Path]:
        if not self.measures or self.result is None:
            self.status.setText("Rien à exporter : mesurez d'abord la référence et au moins une condition.")
            return None
        if folder is None:
            base = self._folder()
            if base is not None:
                folder = Path(base) / FOLDER_NAME
            else:
                chosen = QtWidgets.QFileDialog.getExistingDirectory(self, "Dossier où ranger le test de bruit du PC")
                if not chosen:
                    return None
                folder = chosen
        folder = Path(folder)
        folder.mkdir(parents=True, exist_ok=True)
        stamp = _dt.datetime.now().strftime("%Y-%m-%d_%H%M%S")
        path = folder / f"test-bruit-pc_{stamp}.csv"
        write_results_csv(path, self.result, self.measures, self.notes)
        for m in self.measures:
            write_measurement_csv(folder / f"test-bruit-pc_{stamp}_{_safe(m.antenna)}.csv", m)
        self.grab().save(str(folder / f"test-bruit-pc_{stamp}.png"))
        self.status.setText(f"Exporté dans {folder} : {path.name} (+ une courbe CSV par condition et l'image).")
        return path

    def shutdown(self) -> None:
        self._tick.stop()
        self._acc = None
        self.cpu.stop()

    def closeEvent(self, event: QtGui.QCloseEvent) -> None:
        if self.cpu.running:
            self.cpu.stop()
            self._acc = None
            self._set_button(False)
        super().closeEvent(event)
