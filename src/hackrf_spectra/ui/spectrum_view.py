"""Vue spectre + waterfall (pyqtgraph)."""

from __future__ import annotations

from typing import Optional

import numpy as np
import pyqtgraph as pg
from PySide6 import QtCore

WATERFALL_ROWS = 300
MAX_COLUMNS = 4096  # au-delà, la ligne du waterfall est réduite (max par groupe)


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

    def __init__(self, parent=None):
        super().__init__(parent)
        pg.setConfigOptions(antialias=False)
        self.setBackground("k")

        self.spectrum_plot = self.addPlot(row=0, col=0)
        self.spectrum_plot.showGrid(x=True, y=True, alpha=0.3)
        self.spectrum_plot.setLabel("left", "Niveau", units="dBFS")
        self.spectrum_plot.setLabel("bottom", "Fréquence", units="MHz")
        self.spectrum_plot.setYRange(-110, 0)
        self.spectrum_plot.setMouseEnabled(x=True, y=True)
        self.curve = self.spectrum_plot.plot(pen=pg.mkPen("#ffd54f", width=1))
        self.max_curve = self.spectrum_plot.plot(pen=pg.mkPen("#ef5350", width=1))
        self.center_line = pg.InfiniteLine(angle=90, pen=pg.mkPen("#4fc3f7", style=QtCore.Qt.DashLine))
        self.spectrum_plot.addItem(self.center_line)
        self.cursor_line = pg.InfiniteLine(angle=90, pen=pg.mkPen("#9e9e9e"))
        self.spectrum_plot.addItem(self.cursor_line)
        self.cursor_label = pg.TextItem(color="w", anchor=(0, 1))
        self.spectrum_plot.addItem(self.cursor_label, ignoreBounds=True)

        self.waterfall_plot = self.addPlot(row=1, col=0)
        self.waterfall_plot.setLabel("left", "Historique (lignes, récent en haut)")
        self.waterfall_plot.hideAxis("bottom")
        self.waterfall_plot.invertY(True)
        self.waterfall_plot.setMouseEnabled(x=True, y=False)
        self.waterfall_plot.setXLink(self.spectrum_plot)
        self.image = pg.ImageItem(axisOrder="row-major")
        self.image.setColorMap(pg.colormap.get("inferno"))
        self.waterfall_plot.addItem(self.image)
        self.ci.layout.setRowStretchFactor(0, 2)
        self.ci.layout.setRowStretchFactor(1, 3)

        self._freqs_mhz: Optional[np.ndarray] = None
        self._last_db: Optional[np.ndarray] = None
        self._waterfall: Optional[np.ndarray] = None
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
        cols = reduce_columns(np.zeros(freqs_mhz.size, dtype=np.float32)).size
        self._waterfall = np.full((WATERFALL_ROWS, cols), self.levels[0], dtype=np.float32)
        f0, f1 = float(freqs_mhz[0]), float(freqs_mhz[-1])
        self.image.setImage(self._waterfall, autoLevels=False, levels=self.levels)
        self.image.setRect(QtCore.QRectF(f0, 0, f1 - f0, WATERFALL_ROWS))
        self.center_line.setValue((f0 + f1) / 2)
        if recenter:
            self.spectrum_plot.setXRange(f0, f1, padding=0)
        self.waterfall_plot.setYRange(0, WATERFALL_ROWS, padding=0)

    def update_spectrum(self, db: np.ndarray, max_hold: Optional[np.ndarray] = None) -> None:
        if self._freqs_mhz is None or db.size != self._freqs_mhz.size:
            return
        self._last_db = db
        self.curve.setData(self._freqs_mhz, db)
        if max_hold is not None:
            self.max_curve.setData(self._freqs_mhz, max_hold)
        else:
            self.max_curve.setData([], [])
        if self._waterfall is not None:
            self._waterfall = np.roll(self._waterfall, 1, axis=0)
            self._waterfall[0] = reduce_columns(db)
            self.image.setImage(self._waterfall, autoLevels=False, levels=self.levels)

    def set_levels(self, low: float, high: float) -> None:
        if high <= low:
            high = low + 1
        self.levels = (low, high)
        self.image.setLevels(self.levels)

    def auto_levels(self) -> tuple[float, float]:
        """Règle les couleurs du waterfall sur le plancher de bruit et le signal le plus fort."""
        if self._last_db is None:
            return self.levels
        low = float(np.percentile(self._last_db, 10)) - 5
        high = float(np.max(self._last_db)) + 5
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
        self.cursor_label.setText(f"{x:.4f} MHz  {self._last_db[i]:.1f} dBFS")
        y_top = vb.viewRange()[1][1]
        self.cursor_label.setPos(x, y_top)

    def _on_mouse_clicked(self, event) -> None:
        if not event.double():
            return
        pos = event.scenePos()
        if self.spectrum_plot.sceneBoundingRect().contains(pos) or \
                self.waterfall_plot.sceneBoundingRect().contains(pos):
            x = self.spectrum_plot.vb.mapSceneToView(pos).x()
            self.tune_requested.emit(x * 1e6)
