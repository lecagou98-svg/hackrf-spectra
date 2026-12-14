"""Vue spectre + waterfall (pyqtgraph)."""

from __future__ import annotations

from typing import Optional

import numpy as np
import pyqtgraph as pg
from PySide6 import QtCore

WATERFALL_ROWS = 300
MAX_COLUMNS = 2048  # au-delà, la ligne du waterfall est réduite (max par groupe) ; ~ largeur d'écran


def reduce_columns(row: np.ndarray, max_columns: int = MAX_COLUMNS) -> np.ndarray:
    """Réduit une ligne de spectre en gardant le maximum de chaque groupe de cases.

    Garder le maximum (et non la moyenne) évite de faire disparaître un signal étroit.
    """
    if row.size <= max_columns:
        return row
    factor = int(np.ceil(row.size / max_columns))
    pad = (-row.size) % factor
    if pad:
        row = np.concatenate((row, np.full(pad, row[-1], dtype=row.dtype)))
    return row.reshape(-1, factor).max(axis=1)


class SpectrumView(pg.GraphicsLayoutWidget):
    """Spectre (en haut) et waterfall (en bas) partageant le même axe des fréquences."""

    tune_requested = QtCore.Signal(float)  # fréquence en Hz, sur double-clic
    listen_requested = QtCore.Signal(float)  # fréquence en Hz, sur clic simple ou glisser du repère

    max_columns = MAX_COLUMNS
    unit = "dBFS"

    def set_unit(self, unit: str) -> None:
        self.unit = unit
        self.spectrum_plot.setLabel("left", "Niveau", units=unit)

    def __init__(self, parent=None):
        super().__init__(parent)
        pg.setConfigOptions(antialias=False)
        self.setBackground("k")

        self.spectrum_plot = self.addPlot(row=0, col=0)
        self.spectrum_plot.showGrid(x=True, y=True, alpha=0.3)
        self.spectrum_plot.setLabel("left", "Niveau", units="dBFS")
        self.spectrum_plot.setLabel("bottom", "Fréquence", units="MHz")
        # Pas de préfixe automatique : sinon 2400 MHz s'affiche « 2,4 kMHz ».
        self.spectrum_plot.getAxis("bottom").enableAutoSIPrefix(False)
        self.spectrum_plot.getAxis("left").enableAutoSIPrefix(False)
        self.spectrum_plot.setYRange(-110, 0)
        self.spectrum_plot.setMouseEnabled(x=True, y=True)
        self.curve = self.spectrum_plot.plot(pen=pg.mkPen("#ffd54f", width=1))
        self.max_curve = self.spectrum_plot.plot(pen=pg.mkPen("#ef5350", width=1))
        self.ref_curve = self.spectrum_plot.plot(pen=pg.mkPen("#81c784", width=1))
        self.curve.setZValue(3)       # courbe principale au-dessus de la persistance
        self.max_curve.setZValue(2)
        self.ref_curve.setZValue(1)
        for c in (self.curve, self.max_curve, self.ref_curve):
            # Au-delà de la largeur de l'écran, on ne trace que les crêtes visibles.
            c.setDownsampling(auto=True, method="peak")
            c.setClipToView(True)
            c.setSkipFiniteCheck(True)
        self.markers = pg.ScatterPlotItem(size=9, symbol="t", pen=pg.mkPen("#4fc3f7"), brush=pg.mkBrush("#4fc3f7"))
        self.spectrum_plot.addItem(self.markers)
        self.center_line = pg.InfiniteLine(angle=90, pen=pg.mkPen("#4fc3f7", style=QtCore.Qt.DashLine))
        self.spectrum_plot.addItem(self.center_line)
        self.cursor_line = pg.InfiniteLine(angle=90, pen=pg.mkPen("#9e9e9e"))
        self.spectrum_plot.addItem(self.cursor_line)
        self.cursor_label = pg.TextItem(color="w", anchor=(0, 1))
        self.spectrum_plot.addItem(self.cursor_label, ignoreBounds=True)
        # Canal écouté : zone de la bande passante et repère déplaçable.
        self.channel_region = pg.LinearRegionItem(movable=False, brush=pg.mkBrush(102, 187, 106, 50),
                                                  pen=pg.mkPen(102, 187, 106, 120))
        self.channel_region.setZValue(-1)
        self.channel_region.setVisible(False)
        self.spectrum_plot.addItem(self.channel_region, ignoreBounds=True)
        self.listen_line = pg.InfiniteLine(angle=90, movable=True, pen=pg.mkPen("#66bb6a", width=2),
                                           hoverPen=pg.mkPen("#a5d6a7", width=3))
        self.listen_line.setVisible(False)
        self.listen_line.sigPositionChangeFinished.connect(self._on_listen_line_moved)
        self.spectrum_plot.addItem(self.listen_line, ignoreBounds=True)

        self.waterfall_plot = self.addPlot(row=1, col=0)
        self.waterfall_plot.setLabel("left", "Historique (lignes, récent en haut)")
        self.waterfall_plot.hideAxis("bottom")
        self.waterfall_plot.invertY(True)
        self.waterfall_plot.setMouseEnabled(x=True, y=False)
        self.waterfall_plot.setXLink(self.spectrum_plot)
        self.image = pg.ImageItem(axisOrder="row-major")
        # Le waterfall est gardé en indices de couleur (uint8) : Qt l'affiche tel quel
        # (QImage indexée), sans recalculer toute l'image à chaque rafraîchissement.
        self._lut = pg.colormap.get("inferno").getLookupTable(nPts=256, alpha=False)
        self.image.setLookupTable(self._lut)
        self.waterfall_plot.addItem(self.image)
        self.ci.layout.setRowStretchFactor(0, 2)
        self.ci.layout.setRowStretchFactor(1, 3)

        self._freqs_mhz: Optional[np.ndarray] = None
        self._last_db: Optional[np.ndarray] = None
        self._history: Optional[np.ndarray] = None   # niveaux (dB), anneau
        self._rgb_rows: Optional[np.ndarray] = None   # indices uint8, deux copies de l'anneau
        self._head = 0                                 # ligne la plus récente
        self._wf_cols = 0
        self.levels = (-100.0, -20.0)

        self.scene().sigMouseMoved.connect(self._on_mouse_moved)
        self.scene().sigMouseClicked.connect(self._on_mouse_clicked)

    # -- données -------------------------------------------------------------
    def set_axis(self, freqs_hz: np.ndarray) -> None:
        """Change l'axe des fréquences ; remet le waterfall à zéro si la plage change."""
        freqs_mhz = freqs_hz / 1e6
        same = (
            self._freqs_mhz is not None
            and self._freqs_mhz.size == freqs_mhz.size
            and np.isclose(self._freqs_mhz[0], freqs_mhz[0])
            and np.isclose(self._freqs_mhz[-1], freqs_mhz[-1])
        )
        if same:
            return
        recenter = self._freqs_mhz is None or not np.isclose(
            (self._freqs_mhz[0] + self._freqs_mhz[-1]) / 2, (freqs_mhz[0] + freqs_mhz[-1]) / 2
        ) or self._freqs_mhz.size != freqs_mhz.size
        self._freqs_mhz = freqs_mhz
        cols = reduce_columns(np.zeros(freqs_mhz.size, dtype=np.float32), self.max_columns).size
        self._wf_cols = cols
        self._history = np.full((WATERFALL_ROWS, cols), -np.inf, dtype=np.float32)
        self._rgb_rows = np.zeros((2 * WATERFALL_ROWS, cols), dtype=np.uint8)
        self._head = 0
        f0, f1 = float(freqs_mhz[0]), float(freqs_mhz[-1])
        self._show_waterfall()
        self.image.setRect(QtCore.QRectF(f0, 0, f1 - f0, WATERFALL_ROWS))
        self.center_line.setValue((f0 + f1) / 2)
        if recenter:
            self.spectrum_plot.setXRange(f0, f1, padding=0)
        self.waterfall_plot.setYRange(0, WATERFALL_ROWS, padding=0)

    def update_spectrum(self, db: np.ndarray, max_hold: Optional[np.ndarray] = None,
                        waterfall_row: Optional[np.ndarray] = None, push_waterfall: bool = True) -> None:
        """Met à jour la courbe ; ajoute une ligne au waterfall (``db`` par défaut)."""
        if self._freqs_mhz is None or db.size != self._freqs_mhz.size:
            return
        self._last_db = db
        self.curve.setData(self._freqs_mhz, db)
        if max_hold is not None:
            self.max_curve.setData(self._freqs_mhz, max_hold)
        else:
            self.max_curve.setData([], [])
        if push_waterfall:
            self.push_waterfall(db if waterfall_row is None else waterfall_row)

    def push_waterfall(self, row: np.ndarray) -> None:
        if self._history is None or row.size != self._freqs_mhz.size:
            return
        reduced = reduce_columns(row, self.max_columns)
        self._head = (self._head - 1) % WATERFALL_ROWS
        self._history[self._head] = reduced
        idx = self._to_index(reduced)
        # Deux copies : la fenêtre [head, head + lignes) est toujours contiguë.
        self._rgb_rows[self._head] = idx
        self._rgb_rows[self._head + WATERFALL_ROWS] = idx
        self._show_waterfall()

    def _to_index(self, values: np.ndarray) -> np.ndarray:
        low, high = self.levels
        scaled = (np.nan_to_num(values, nan=low, neginf=low) - low) * (255.0 / (high - low))
        return np.clip(scaled, 0, 255).astype(np.uint8)

    def _show_waterfall(self) -> None:
        view = self._rgb_rows[self._head:self._head + WATERFALL_ROWS]
        self.image.setImage(view, autoLevels=False, levels=None)

    def clear_waterfall(self) -> None:
        if self._history is not None:
            self._history.fill(-np.inf)
            self._rgb_rows.fill(0)
            self._show_waterfall()

    def set_reference(self, freqs_hz: Optional[np.ndarray], db: Optional[np.ndarray]) -> None:
        if freqs_hz is None or db is None:
            self.ref_curve.setData([], [])
        else:
            self.ref_curve.setData(freqs_hz / 1e6, db)

    def set_markers(self, freqs_hz: np.ndarray, levels_db: np.ndarray) -> None:
        self.markers.setData(np.asarray(freqs_hz) / 1e6, np.asarray(levels_db) + 2)

    def lock_vertical(self, low: float, high: float) -> None:
        """Échelle verticale fixe : la molette et le glisser ne zooment qu'en fréquence."""
        self.spectrum_plot.setMouseEnabled(x=True, y=False)
        self.spectrum_plot.setYRange(low, high, padding=0)

    def show_range(self, f0_hz: float, f1_hz: float) -> None:
        self.spectrum_plot.setXRange(f0_hz / 1e6, f1_hz / 1e6, padding=0)

    def show_all(self) -> None:
        if self._freqs_mhz is not None:
            self.spectrum_plot.setXRange(float(self._freqs_mhz[0]), float(self._freqs_mhz[-1]), padding=0)

    def set_channel(self, listen_hz: Optional[float], low_hz: float = 0.0, high_hz: float = 0.0) -> None:
        """Affiche le canal écouté (None pour le masquer)."""
        visible = listen_hz is not None
        self.channel_region.setVisible(visible)
        self.listen_line.setVisible(visible)
        if visible:
            self.channel_region.setRegion((low_hz / 1e6, high_hz / 1e6))
            if not self.listen_line.moving:
                self.listen_line.setValue(listen_hz / 1e6)

    def _on_listen_line_moved(self, line) -> None:
        # Méthode et non lambda : une lambda capturant self dans cette connexion faisait
        # planter Python à la fermeture (tests).
        self.listen_requested.emit(line.value() * 1e6)

    def set_center_visible(self, visible: bool) -> None:
        self.center_line.setVisible(visible)

    def set_levels(self, low: float, high: float) -> None:
        if high <= low:
            high = low + 1
        self.levels = (low, high)
        if self._history is not None:
            # Recalcule les couleurs de tout l'historique (rare : changement de réglage).
            idx = self._to_index(self._history)
            self._rgb_rows[:WATERFALL_ROWS] = idx
            self._rgb_rows[WATERFALL_ROWS:] = idx
            self._show_waterfall()

    def auto_levels(self) -> tuple[float, float]:
        """Règle les couleurs du waterfall sur le plancher de bruit et le signal le plus fort."""
        if self._last_db is None:
            return self.levels
        low = float(np.nanpercentile(self._last_db, 10)) - 5
        high = float(np.nanmax(self._last_db)) + 5
        self.set_levels(low, high)
        return self.levels

    # -- souris --------------------------------------------------------------
    def _on_mouse_moved(self, pos) -> None:
        if self._freqs_mhz is None or self._last_db is None:
            return
        vb = self.spectrum_plot.vb
        if not self.spectrum_plot.sceneBoundingRect().contains(pos) and \
                not self.waterfall_plot.sceneBoundingRect().contains(pos):
            return
        x = vb.mapSceneToView(pos).x()
        i = int(np.clip(np.searchsorted(self._freqs_mhz, x), 0, self._freqs_mhz.size - 1))
        self.cursor_line.setValue(x)
        self.cursor_label.setText(f"{x:.4f} MHz  {self._last_db[i]:.1f} {self.unit}")
        y_top = vb.viewRange()[1][1]
        self.cursor_label.setPos(x, y_top)

    def _on_mouse_clicked(self, event) -> None:
        if event.button() != QtCore.Qt.LeftButton:
            return
        pos = event.scenePos()
        if self.spectrum_plot.sceneBoundingRect().contains(pos) or \
                self.waterfall_plot.sceneBoundingRect().contains(pos):
            x = self.spectrum_plot.vb.mapSceneToView(pos).x()
            if event.double():
                self.tune_requested.emit(x * 1e6)
            else:
                self.listen_requested.emit(x * 1e6)
