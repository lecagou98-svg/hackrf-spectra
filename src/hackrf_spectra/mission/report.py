"""Image PNG d'un relevé pour le rapport : crête, référence et signaux classés.

Fond blanc pour l'impression. Rouge : nouveaux / suspects ; vert : légitimes ;
gris : non identifiés. Nécessite une QApplication (l'interface en a une).
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional, Sequence

import numpy as np
import pyqtgraph as pg
from PySide6 import QtCore, QtGui

STATUS_COLORS = {"SUSPECT": "#d32f2f", "LEGITIME": "#2e7d32", "INCONNU": "#757575"}
IMAGE_SIZE = (1600, 900)
MAX_POINTS = 8000
MAX_LABELS = 15


def _reduce(freqs: np.ndarray, db: np.ndarray, max_points: int = MAX_POINTS) -> tuple[np.ndarray, np.ndarray]:
    """Réduit le nombre de points en gardant le maximum de chaque groupe (les pics restent visibles)."""
    n = db.size
    if n <= max_points:
        return freqs, db
    k = int(np.ceil(n / max_points))
    m = (n // k) * k
    f = freqs[:m].reshape(-1, k).mean(axis=1)
    d = db[:m].reshape(-1, k).max(axis=1)
    return f, d


def render_survey_png(path: str | Path, freqs_hz: np.ndarray, peak_db: np.ndarray, title: str,
                      signals: Sequence[dict] = (), ref: Optional[tuple[np.ndarray, np.ndarray]] = None,
                      ref_label: str = "Référence", subtitle: str = "") -> Path:
    path = Path(path)
    widget = pg.GraphicsLayoutWidget()
    widget.setBackground("w")
    widget.resize(*IMAGE_SIZE)
    widget.ci.setContentsMargins(10, 18, 20, 10)
    plot = widget.addPlot()
    plot.setTitle(f"<span style='color:#000;font-size:14pt'>{title}</span>"
                  + (f"<br><span style='color:#444;font-size:10pt'>{subtitle}</span>" if subtitle else ""))
    plot.showGrid(x=True, y=True, alpha=0.25)
    for axis in ("left", "bottom"):
        ax = plot.getAxis(axis)
        ax.setPen(pg.mkPen("#000"))
        ax.setTextPen(pg.mkPen("#000"))
    plot.getAxis("bottom").enableAutoSIPrefix(False)
    plot.getAxis("left").enableAutoSIPrefix(False)
    plot.setLabel("bottom", "Fréquence (MHz)", **{"color": "#000"})
    plot.setLabel("left", "Niveau (dB, échelle hackrf_sweep, non étalonné)", **{"color": "#000"})
    plot.addLegend(offset=(10, 10), labelTextColor="#000", brush=pg.mkBrush(255, 255, 255, 170))
    if ref is not None and ref[0].size:
        rf, rd = _reduce(np.asarray(ref[0]), np.asarray(ref[1]))
        plot.plot(rf / 1e6, rd, pen=pg.mkPen("#43a047", width=1), name=ref_label)
    f, d = _reduce(np.asarray(freqs_hz), np.asarray(peak_db))
    plot.plot(f / 1e6, d, pen=pg.mkPen("#1565c0", width=1), name="Crête du relevé")
    for status, label in (("SUSPECT", "Nouveau / suspect"), ("LEGITIME", "Légitime (liste blanche)"),
                          ("INCONNU", "Non identifié")):
        pts = [s for s in signals if s["statut"] == status]
        if not pts:
            continue
        sp = pg.ScatterPlotItem([s["frequenceHz"] / 1e6 for s in pts], [s.get("niveau") or 0 for s in pts],
                                size=11, symbol="t", pen=pg.mkPen(STATUS_COLORS[status]),
                                brush=pg.mkBrush(STATUS_COLORS[status]), name=label)
        plot.addItem(sp)
    suspects = sorted((s for s in signals if s["statut"] == "SUSPECT"), key=lambda s: -(s.get("niveau") or -999))
    for s in suspects[:MAX_LABELS]:
        t = pg.TextItem(f"{s['frequenceHz'] / 1e6:.3f}".replace(".", ","), color=STATUS_COLORS["SUSPECT"], anchor=(0.5, 1.4))
        t.setPos(s["frequenceHz"] / 1e6, s.get("niveau") or 0)
        plot.addItem(t)
    if f.size:
        plot.setXRange(f[0] / 1e6, f[-1] / 1e6, padding=0.01)
        finite = d[np.isfinite(d)]
        if finite.size:
            plot.setYRange(float(finite.min()) - 5, max(float(finite.max()) + 8, float(finite.min()) + 20), padding=0)
    # Mise en page à la taille de l'image sans afficher la fenêtre.
    widget.ci.setGeometry(QtCore.QRectF(0, 0, *IMAGE_SIZE))
    widget.setSceneRect(QtCore.QRectF(0, 0, *IMAGE_SIZE))
    image = QtGui.QImage(IMAGE_SIZE[0], IMAGE_SIZE[1], QtGui.QImage.Format_RGB32)
    image.fill(QtCore.Qt.white)
    painter = QtGui.QPainter(image)
    try:
        painter.setRenderHint(QtGui.QPainter.Antialiasing)
        widget.scene().render(painter, QtCore.QRectF(0, 0, *IMAGE_SIZE), QtCore.QRectF(0, 0, *IMAGE_SIZE))
    finally:
        painter.end()
    widget.deleteLater()
    if not image.save(str(path), "PNG"):
        raise OSError(f"impossible d'écrire {path}")
    return path
