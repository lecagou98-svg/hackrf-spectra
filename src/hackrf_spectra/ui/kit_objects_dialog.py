"""Objets test du kit : déclaration (fenêtre) et mise en évidence sur la cascade (contrôleur)."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Callable, Optional, Sequence

import numpy as np
from PySide6 import QtCore, QtGui, QtWidgets

from ..dsp.detection import detect
from ..mission import kit_objects as ko
from ..mission.kit_objects import KIT_PRESETS, KitObject, Sighting

SETTINGS_LIST = "objets_test/liste"
SETTINGS_SHOW = "objets_test/afficher"
SETTINGS_BLINK = "objets_test/clignoter"
POLL_MS = 1000
ZOOM_THRESHOLD_DB = 10.0
COLS = ("Actif", "Nom", "Identifiant (MAC, nom, protocole)", "Fréquence (MHz)", "Largeur (kHz)")
ROW_COLOR = QtGui.QColor(255, 0, 255, 110)


def _fr(x: float) -> str:
    return (f"{x:.4f}".rstrip("0").rstrip(".")).replace(".", ",")


def _float(text: str) -> Optional[float]:
    text = (text or "").strip().replace(",", ".").replace(" ", "")
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        return None


class KitObjectsDialog(QtWidgets.QDialog):
    """Liste des objets test, déclarés avant le balayage."""

    def __init__(self, parent: Optional[QtWidgets.QWidget], objects: Sequence[KitObject], show: bool, blink: bool,
                 devices: Callable[[], list] = lambda: [],
                 selected_signal: Callable[[], Optional[tuple[float, float]]] = lambda: None):
        super().__init__(parent)
        self.setWindowTitle("Objets test du kit")
        self.resize(820, 440)
        self._devices = devices
        self._selected_signal = selected_signal
        lay = QtWidgets.QVBoxLayout(self)
        info = QtWidgets.QLabel(
            "Déclarez <b>avant le balayage</b> les émetteurs que vous avez apportés pour vos essais. "
            "Quand l'un d'eux est repéré (signal HackRF dans sa plage, adresse ou nom vu par le M5StickC, "
            "le Pineapple ou un import, protocole décodé par le Flipper), il ressort en <b>magenta</b> sur "
            "le spectre et la cascade, avec un bandeau sous la cascade. Marquage visuel seulement : la "
            "comparaison, la liste blanche et les alertes ne changent pas. Retirez les objets test avant le "
            "contrôle réel.<br>Identifiant : adresse MAC (repérage exact) ou morceau de nom, insensible à la "
            "casse (« OSE-TEST », « Princeton », « Sn:0x1A2B »). Fréquence : objets sans identifiant radio "
            "(talkies, télécommandes) ou plage à surveiller au HackRF.")
        info.setWordWrap(True)
        lay.addWidget(info)
        self.table = QtWidgets.QTableWidget(0, len(COLS))
        self.table.setHorizontalHeaderLabels(COLS)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setSectionResizeMode(1, QtWidgets.QHeaderView.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(2, QtWidgets.QHeaderView.Stretch)
        lay.addWidget(self.table, 1)
        for o in objects:
            self.add_object(o)

        buttons = QtWidgets.QHBoxLayout()
        add = QtWidgets.QPushButton("Ajouter")
        add.clicked.connect(lambda: self.add_object(KitObject("Objet test")))
        preset = QtWidgets.QPushButton("Modèle du kit")
        menu = QtWidgets.QMenu(preset)
        for p in KIT_PRESETS:
            act = menu.addAction(p.label)
            act.triggered.connect(lambda _c=False, p=p: self.add_object(KitObject(**vars(p))))
        preset.setMenu(menu)
        self.from_inventory = QtWidgets.QPushButton("Depuis l'inventaire…")
        self.from_inventory.setToolTip("Allumez l'objet, faites un scan (M5StickC, Pineapple), puis choisissez-le ici "
                                       "pour retenir son adresse MAC.")
        self.from_inventory.clicked.connect(self._pick_device)
        self.from_signal = QtWidgets.QPushButton("Signal sélectionné (HackRF)")
        self.from_signal.setToolTip("Reprend la fréquence et la largeur du signal sélectionné dans la liste "
                                    "du mode balayage.")
        self.from_signal.clicked.connect(self._add_selected_signal)
        remove = QtWidgets.QPushButton("Supprimer")
        remove.clicked.connect(self._remove_selected)
        for b in (add, preset, self.from_inventory, self.from_signal, remove):
            buttons.addWidget(b)
        buttons.addStretch(1)
        lay.addLayout(buttons)

        self.show_check = QtWidgets.QCheckBox("Faire ressortir les objets test repérés sur le spectre et la cascade")
        self.show_check.setChecked(show)
        self.blink_check = QtWidgets.QCheckBox("Clignoter (sinon couleur vive fixe)")
        self.blink_check.setChecked(blink)
        lay.addWidget(self.show_check)
        lay.addWidget(self.blink_check)
        self.status = QtWidgets.QLabel("")
        self.status.setWordWrap(True)
        lay.addWidget(self.status)
        box = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        box.accepted.connect(self.accept)
        box.rejected.connect(self.reject)
        lay.addWidget(box)

    def add_object(self, o: KitObject) -> int:
        r = self.table.rowCount()
        self.table.insertRow(r)
        check = QtWidgets.QTableWidgetItem()
        check.setFlags(QtCore.Qt.ItemIsUserCheckable | QtCore.Qt.ItemIsEnabled | QtCore.Qt.ItemIsSelectable)
        check.setCheckState(QtCore.Qt.Checked if o.active else QtCore.Qt.Unchecked)
        self.table.setItem(r, 0, check)
        for c, text in ((1, o.label), (2, o.ident), (3, _fr(o.freq_mhz) if o.freq_mhz is not None else ""),
                        (4, _fr(o.width_khz) if o.width_khz else "")):
            self.table.setItem(r, c, QtWidgets.QTableWidgetItem(text))
        return r

    def objects(self) -> list[KitObject]:
        out = []
        for r in range(self.table.rowCount()):
            def text(c):
                item = self.table.item(r, c)
                return item.text().strip() if item is not None else ""
            label = text(1)
            ident, freq, width = text(2), _float(text(3)), _float(text(4))
            if not label and not ident and freq is None:
                continue
            active = self.table.item(r, 0) is not None and self.table.item(r, 0).checkState() == QtCore.Qt.Checked
            out.append(KitObject(label or ident or f"{text(3)} MHz", ident, freq, width or 0.0, active))
        return out

    def problems(self) -> list[str]:
        """Objets qui ne pourront jamais être repérés (ni identifiant ni fréquence)."""
        return [o.label for o in self.objects() if o.active and not o.ident.strip() and o.freq_mhz is None]

    def accept(self) -> None:
        bad = self.problems()
        if bad:
            self.status.setText("Sans identifiant ni fréquence, ces objets ne seront jamais repérés : "
                                + ", ".join(bad) + ". Choisissez leur adresse (« Depuis l'inventaire… ») "
                                "ou indiquez une fréquence.")
            return
        super().accept()

    def _remove_selected(self) -> None:
        rows = sorted({i.row() for i in self.table.selectedIndexes()}, reverse=True)
        for r in rows:
            self.table.removeRow(r)

    def _target_row(self) -> int:
        """Ligne sélectionnée si elle n'a pas encore d'identifiant ni de fréquence, sinon nouvelle ligne."""
        r = self.table.currentRow()
        if r >= 0:
            ident = self.table.item(r, 2)
            freq = self.table.item(r, 3)
            if not (ident and ident.text().strip()) and not (freq and freq.text().strip()):
                return r
        return self.add_object(KitObject("Objet test"))

    def set_device(self, row: int, mac: str, name: str) -> None:
        self.table.item(row, 2).setText(mac)
        label = self.table.item(row, 1)
        if name and (not label.text().strip() or label.text() == "Objet test"):
            label.setText(name)

    def _pick_device(self) -> None:
        devices = self._devices()
        if not devices:
            self.status.setText("Aucun appareil dans l'inventaire de la mission : allumez l'objet, faites un scan "
                                "(Matériel > Scanner M5StickC ou Pineapple), puis revenez ici.")
            return
        devices = sorted(devices, key=lambda d: -d.last)
        texts = [d.summary() for d in devices]
        text, ok = QtWidgets.QInputDialog.getItem(self, "Objet test", "Appareil (le plus récent en haut) :",
                                                  texts, 0, False)
        if not ok:
            return
        d = devices[texts.index(text)]
        self.set_device(self._target_row(), d.mac, d.names[0] if d.names else "")

    def _add_selected_signal(self) -> None:
        sel = self._selected_signal()
        if sel is None:
            self.status.setText("Sélectionnez d'abord un signal dans la liste du mode balayage.")
            return
        freq_hz, width_hz = sel
        r = self._target_row()
        self.table.item(r, 3).setText(_fr(freq_hz / 1e6))
        self.table.item(r, 4).setText(_fr(max(ko.RF_DEFAULT_KHZ, width_hz / 1e3)))


class KitObjectsController(QtCore.QObject):
    """Cherche chaque seconde les objets test repérés et les met en évidence."""

    sightings_changed = QtCore.Signal(int)

    def __init__(self, window, settings: QtCore.QSettings):
        super().__init__(window)
        self.w = window
        self._settings = settings
        self.objects: list[KitObject] = ko.loads(str(settings.value(SETTINGS_LIST, "") or ""))
        self.show_marks = str(settings.value(SETTINGS_SHOW, "true")).lower() == "true"
        self.blink = str(settings.value(SETTINGS_BLINK, "true")).lower() == "true"
        self.sightings: list[Sighting] = []
        self._rf_seen: dict[str, tuple[float, Sighting]] = {}
        self._flipper_cache: tuple = (None, None, [])
        self._timer = QtCore.QTimer(self)
        self._timer.setInterval(POLL_MS)
        self._timer.timeout.connect(self.poll)
        self._timer.start()
        self._apply_blink()

    # -- réglages ------------------------------------------------------------------
    def save(self) -> None:
        self._settings.setValue(SETTINGS_LIST, ko.dumps(self.objects))
        self._settings.setValue(SETTINGS_SHOW, "true" if self.show_marks else "false")
        self._settings.setValue(SETTINGS_BLINK, "true" if self.blink else "false")

    def set_show(self, on: bool) -> None:
        self.show_marks = on
        self.save()
        self.poll()

    def _apply_blink(self) -> None:
        for view in self._views():
            view.set_kit_blink(self.blink)

    def _views(self):
        return (self.w.view, self.w.sweep.view)

    def dialog(self) -> KitObjectsDialog:
        m = self.w.mission.mission
        return KitObjectsDialog(self.w, self.objects, self.show_marks, self.blink,
                                devices=(lambda: m.inventory.devices()) if m is not None else (lambda: []),
                                selected_signal=self.w.sweep.selected_signal)

    def edit(self) -> bool:
        dlg = self.dialog()
        if dlg.exec() != QtWidgets.QDialog.Accepted:
            return False
        self.apply_dialog(dlg)
        return True

    def apply_dialog(self, dlg: KitObjectsDialog) -> None:
        self.objects = dlg.objects()
        self.show_marks = dlg.show_check.isChecked()
        self.blink = dlg.blink_check.isChecked()
        self._rf_seen.clear()
        self.save()
        self._apply_blink()
        if hasattr(self.w, "kit_show_action"):
            self.w.kit_show_action.setChecked(self.show_marks)
        self.poll()

    def shutdown(self) -> None:
        self._timer.stop()

    # -- repérage ---------------------------------------------------------------------
    def _rf_detections(self) -> list:
        w = self.w
        if w.sweep_source is not None:
            return list(w.sweep._detections)
        view = w.view
        if w.source is None or view._last_db is None or view._freqs_mhz is None:
            return []
        freqs = view._freqs_mhz * 1e6
        return detect(freqs, np.asarray(view._last_db), ZOOM_THRESHOLD_DB)

    def _observations(self) -> list:
        m = self.w.mission.mission
        obs = list(m.inventory.observations) if m is not None else []
        live = getattr(self.w.mission, "live_observations", None)
        if callable(live):
            try:
                obs += list(live())
            except Exception:   # un scanner débranché ne doit pas casser l'affichage
                pass
        return obs

    def _flipper_rows(self) -> list:
        m = self.w.mission.mission
        if m is None:
            return []
        path = Path(m.folder) / "flipper-subghz.csv"
        try:
            st = path.stat()
            stamp = (st.st_size, st.st_mtime_ns)
        except OSError:
            return []
        if self._flipper_cache[:2] != (str(path), stamp):
            self._flipper_cache = (str(path), stamp, ko.read_flipper_log(path))
        return self._flipper_cache[2]

    def compute(self, now: Optional[float] = None) -> list[Sighting]:
        now = time.time() if now is None else now
        active = [o for o in self.objects if o.active]
        if not active:
            self._rf_seen.clear()
            return []
        for s in ko.rf_sightings(active, self._rf_detections(), now):
            self._rf_seen[s.label] = (now, s)
        self._rf_seen = {k: v for k, v in self._rf_seen.items() if now - v[0] <= ko.RF_HOLD_S}
        found = [s for _t, s in self._rf_seen.values()]
        found += ko.device_sightings(active, self._observations(), now)
        found += ko.flipper_sightings(active, self._flipper_rows(), now)
        return ko.merge(found)

    def poll(self) -> None:
        self.sightings = self.compute() if self.show_marks else []
        for view in self._views():
            view.set_kit_marks(self.sightings)
        self.sightings_changed.emit(len(self.sightings))

    def match_signal(self, freq_hz: float, width_hz: float) -> Optional[str]:
        """Nom de l'objet test déclaré dont la plage recouvre ce signal HackRF (liste du balayage)."""
        if not self.show_marks:
            return None
        half = width_hz / 2
        for o in self.objects:
            span = o.rf_span()
            if o.active and span is not None and freq_hz + half >= span[0] and freq_hz - half <= span[1]:
                return o.label
        # Les objets reconnus par leur adresse (Wi-Fi, BLE) ne sont pas reportés ici : sur le
        # spectre, leur canal est partagé avec les autres appareils de la pièce.
        return None
