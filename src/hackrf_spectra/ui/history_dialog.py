"""Fenêtre « Comparaison avec le contrôle précédent » (voir ``mission/history.py``)."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from PySide6 import QtCore, QtGui, QtWidgets

from ..mission.history import ATTENTION, DISPARU, NOUVEAU, STATUS_LABELS, HistoryReport

COLUMNS = ("Pièce", "Statut", "Catégorie", "Élément", "Avant", "Maintenant", "Écart", "Commentaire")
COLORS = {NOUVEAU: QtGui.QColor(239, 83, 80, 90), ATTENTION: QtGui.QColor(255, 167, 38, 80),
          DISPARU: QtGui.QColor(120, 144, 156, 50)}


class HistoryDialog(QtWidgets.QDialog):
    def __init__(self, report: HistoryReport, csv_path: Optional[Path] = None,
                 parent: Optional[QtWidgets.QWidget] = None):
        super().__init__(parent)
        self.setWindowTitle("Comparaison avec le contrôle précédent")
        self.resize(1000, 560)
        self.report = report
        self.csv_path = csv_path
        lay = QtWidgets.QVBoxLayout(self)
        new = report.new_count()
        head = QtWidgets.QLabel(
            f"Contrôle précédent : <b>{_html(report.previous_name)}</b> ({report.previous_date}). "
            f"<b>{new}</b> élément(s) nouveau(x) depuis ce contrôle (en rouge). "
            "Un signal est nouveau s'il dépasse le relevé d'avant de la marge « Nouveau si » ; "
            "les niveaux sont corrigés de l'écart entre antennes quand les profils existent. "
            "Présent ne veut pas dire suspect, nouveau ne veut pas dire micro : c'est une piste à vérifier.")
        head.setWordWrap(True)
        lay.addWidget(head)
        self.table = QtWidgets.QTableWidget(len(report.rows), len(COLUMNS))
        self.table.setHorizontalHeaderLabels(COLUMNS)
        self.table.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        self.table.verticalHeader().setVisible(False)
        for r, row in enumerate(report.rows):
            values = (row.zone, STATUS_LABELS.get(row.status, row.status), row.category, row.item, row.before,
                      row.now, row.delta, row.comment)
            for c, v in enumerate(values):
                item = QtWidgets.QTableWidgetItem(v)
                if row.status in COLORS:
                    item.setBackground(COLORS[row.status])
                if c == len(values) - 1:
                    item.setToolTip(v)
                self.table.setItem(r, c, item)
        self.table.resizeColumnsToContents()
        self.table.horizontalHeader().setStretchLastSection(True)
        lay.addWidget(self.table, 1)
        buttons = QtWidgets.QHBoxLayout()
        self.open_csv = QtWidgets.QPushButton("Ouvrir le fichier CSV")
        self.open_csv.setEnabled(csv_path is not None and csv_path.is_file())
        self.open_csv.clicked.connect(lambda: QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(str(csv_path))))
        close = QtWidgets.QPushButton("Fermer")
        close.clicked.connect(self.close)
        buttons.addWidget(self.open_csv)
        buttons.addStretch(1)
        buttons.addWidget(close)
        lay.addLayout(buttons)


def _html(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
