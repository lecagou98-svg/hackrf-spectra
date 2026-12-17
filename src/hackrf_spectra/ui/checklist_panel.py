"""Panneau « Liste de contrôle » : étapes par pièce et avancement de la mission (voir ``mission/checklist.py``)."""

from __future__ import annotations

import json
from typing import Optional

from PySide6 import QtCore, QtGui, QtWidgets

from ..mission import checklist as cl

POLL_MS = 3000
COLORS = {cl.FAIT: QtGui.QColor(102, 187, 106, 70), cl.SANS_OBJET: QtGui.QColor(120, 144, 156, 50)}
STEP_ROLE = QtCore.Qt.UserRole
ZONE_ROLE = QtCore.Qt.UserRole + 1


class ChecklistPanel(QtCore.QObject):
    progress_changed = QtCore.Signal(int, int)   # étapes faites, total

    def __init__(self, mission_panel, parent: Optional[QtWidgets.QWidget] = None):
        super().__init__(parent)
        self.mp = mission_panel
        self._parent_widget = parent
        self._fingerprint = None
        self.widget = QtWidgets.QWidget()
        lay = QtWidgets.QVBoxLayout(self.widget)
        self.summary = QtWidgets.QLabel()
        self.summary.setWordWrap(True)
        lay.addWidget(self.summary)
        self.bar = QtWidgets.QProgressBar()
        self.bar.setFormat("%v / %m étapes (%p %)")
        lay.addWidget(self.bar)
        self.tree = QtWidgets.QTreeWidget()
        self.tree.setColumnCount(3)
        self.tree.setHeaderLabels(("Étape", "État", "Preuve ou note"))
        self.tree.setToolTip("Double-clic sur une étape manuelle : la cocher ou la décocher. Les étapes marquées "
                             "« auto » se cochent d'après les fichiers de la mission.")
        self.tree.header().setStretchLastSection(True)
        lay.addWidget(self.tree, 1)
        row = QtWidgets.QHBoxLayout()
        self.done_button = QtWidgets.QPushButton("Fait")
        self.na_button = QtWidgets.QPushButton("Sans objet")
        self.todo_button = QtWidgets.QPushButton("À faire")
        self.note_button = QtWidgets.QPushButton("Note…")
        for b in (self.done_button, self.na_button, self.todo_button, self.note_button):
            row.addWidget(b)
        lay.addLayout(row)
        self.export_button = QtWidgets.QPushButton("Écrire liste-controle.csv dans le dossier de mission")
        lay.addWidget(self.export_button)
        self.done_button.clicked.connect(lambda: self._set_selected(cl.FAIT))
        self.na_button.clicked.connect(lambda: self._set_selected(cl.SANS_OBJET))
        self.todo_button.clicked.connect(lambda: self._set_selected(cl.A_FAIRE))
        self.note_button.clicked.connect(self._ask_note)
        self.export_button.clicked.connect(self._on_export)
        self.tree.itemDoubleClicked.connect(self._on_double_click)
        self._timer = QtCore.QTimer(self)
        self._timer.setInterval(POLL_MS)
        self._timer.timeout.connect(self.refresh)
        self._timer.start()
        self.refresh()

    # -- affichage ------------------------------------------------------------------------------
    def refresh(self, force: bool = False) -> None:
        m = self.mp.mission
        for w in (self.done_button, self.na_button, self.todo_button, self.note_button, self.export_button):
            w.setEnabled(m is not None)
        if m is None:
            if self._fingerprint is not None or force:
                self.tree.clear()
                self.bar.setRange(0, 1)
                self.bar.setValue(0)
            self.summary.setText("Aucune mission ouverte.")
            self._fingerprint = None
            return
        try:
            progress, zones = cl.mission_progress(m)
        except OSError:
            return
        fp = json.dumps([str(m.folder), [(z, [(s.step.id, s.state, s.evidence) for s in st]) for z, st in zones.items()]])
        if fp == self._fingerprint and not force:
            return
        self._fingerprint = fp
        selected = self._selected()
        expanded = {self.tree.topLevelItem(i).data(0, ZONE_ROLE)
                    for i in range(self.tree.topLevelItemCount()) if self.tree.topLevelItem(i).isExpanded()}
        first = not self.tree.topLevelItemCount()
        self.tree.clear()
        current_zone = self.mp.zone_box.currentText().strip().lower()
        for zone, states in zones.items():
            p = cl.zone_progress(states)
            top = QtWidgets.QTreeWidgetItem([zone, f"{p.done}/{p.total}", "terminée" if p.done == p.total else ""])
            top.setData(0, ZONE_ROLE, zone)
            font = top.font(0)
            font.setBold(True)
            top.setFont(0, font)
            if p.done == p.total:
                top.setBackground(1, COLORS[cl.FAIT])
            self.tree.addTopLevelItem(top)
            for st in states:
                label = st.step.label + ("  (auto)" if st.step.auto else "")
                state = cl.STATE_LABELS[st.state] + (" (auto)" if st.automatic else "")
                child = QtWidgets.QTreeWidgetItem([label, state, st.evidence])
                child.setData(0, STEP_ROLE, st.step.id)
                child.setData(0, ZONE_ROLE, zone)
                child.setToolTip(0, st.step.hint)
                child.setToolTip(2, st.evidence)
                if st.state in COLORS:
                    for c in range(3):
                        child.setBackground(c, COLORS[st.state])
                top.addChild(child)
                if selected == (zone, st.step.id):
                    self.tree.setCurrentItem(child)
            top.setExpanded(zone in expanded or (first and zone.lower() == current_zone) or
                            (first and len(zones) == 1))
        self.tree.resizeColumnToContents(0)
        self.tree.setColumnWidth(0, min(self.tree.columnWidth(0), 330))
        self.tree.resizeColumnToContents(1)
        self.bar.setRange(0, max(1, progress.total))
        self.bar.setValue(progress.done)
        done_zones = sum(1 for st in zones.values() if all(s.done for s in st))
        self.summary.setText(f"<b>{_html(m.name)}</b> : {done_zones}/{len(zones)} pièce(s) terminée(s), "
                             f"{progress.percent} % des étapes." if zones else
                             "Aucune pièce : ajoutez une zone dans le panneau Mission (fiche Intelliris ou "
                             "relevé), elle apparaîtra ici.")
        self.progress_changed.emit(progress.done, progress.total)

    def _selected(self) -> Optional[tuple[str, str]]:
        item = self.tree.currentItem()
        if item is None or item.data(0, STEP_ROLE) is None:
            return None
        return item.data(0, ZONE_ROLE), item.data(0, STEP_ROLE)

    # -- actions --------------------------------------------------------------------------------
    def set_state(self, zone: str, step_id: str, state: str, note: Optional[str] = None) -> None:
        cl.set_state(self.mp.mission, zone, step_id, state, note)
        self.refresh(force=True)

    def _set_selected(self, state: str) -> None:
        sel = self._selected()
        if sel is None or self.mp.mission is None:
            QtWidgets.QMessageBox.information(self._parent_widget, "Liste de contrôle",
                                              "Sélectionnez d'abord une étape dans la liste.")
            return
        self.set_state(sel[0], sel[1], state)

    def _ask_note(self) -> None:
        sel = self._selected()
        if sel is None or self.mp.mission is None:
            return
        entry = self.mp.mission.checklist.get(cl.slug(sel[0]), {}).get(sel[1], {})
        text, ok = QtWidgets.QInputDialog.getText(self._parent_widget, "Liste de contrôle",
                                                  "Note (ce qui a été fait, ou pourquoi c'est sans objet) :",
                                                  text=entry.get("note", ""))
        if ok:
            self.set_state(sel[0], sel[1], entry.get("etat", cl.A_FAIRE), text)

    def _on_double_click(self, item: QtWidgets.QTreeWidgetItem, _column: int) -> None:
        step_id, zone = item.data(0, STEP_ROLE), item.data(0, ZONE_ROLE)
        if step_id is None or self.mp.mission is None:
            return
        states = {s.step.id: s for s in cl.zone_states(self.mp.mission, zone)}
        st = states[step_id]
        if st.automatic:
            return
        self.set_state(zone, step_id, cl.A_FAIRE if st.done else cl.FAIT)

    def _on_export(self) -> None:
        if self.mp.mission is None:
            return
        try:
            path = cl.write_csv(self.mp.mission)
        except OSError as exc:
            self.summary.setText(f"Écriture impossible : {exc}")
            return
        self.summary.setText(self.summary.text() + f"<br>Écrit : {_html(path.name)}")


def _html(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
