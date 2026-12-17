"""Panneau « Chronologie par pièce » : HackRF, Pineapple, M5StickC, Flipper sur un seul fil, avec alertes.

Le panneau relit la mission toutes les 2 secondes (relevés, inventaire Wi-Fi / Bluetooth,
journaux du Flipper, relevé HackRF en cours) et lève une alerte (bip, bandeau rouge, barre
d'état) à la première apparition d'un émetteur nouveau : hors liste blanche et absent de
la période de référence de la pièce (voir ``mission/timeline.py``).

À l'ouverture d'une mission, les émetteurs nouveaux déjà enregistrés sont listés sans bip :
seuls ceux qui apparaissent ensuite déclenchent l'alerte.
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import Callable, Optional

from PySide6 import QtCore, QtGui, QtWidgets

from ..inventory.model import DeviceWhitelistEntry
from ..mission.model import slug
from ..mission.timeline import (ALARM_UPLINK, FLIPPER_RX_LOG, FLIPPER_SWEEP_LOG, LEGITIME, NOUVEAU, REFERENCE, SRC_HACKRF_LIVE,
                                STATUS_LABELS, TIMELINE_CSV, Timeline, TimelineEvent, build_timeline, local_hms,
                                same_rf, write_timeline_csv)

COLUMNS = ("Heure", "Statut", "Source", "Émetteur", "Niveau", "Type", "Détail")
STATUS_COL = 1
LABEL_COL = 3
COLORS = {NOUVEAU: QtGui.QColor(239, 83, 80, 90), LEGITIME: QtGui.QColor(102, 187, 106, 60),
          REFERENCE: QtGui.QColor(120, 144, 156, 40)}
ALARM_COLOR = QtGui.QColor(255, 152, 0, 110)
POLL_MS = 2000
MAX_ROWS = 2000


class TimelinePanel(QtCore.QObject):
    alert_raised = QtCore.Signal(str)      # texte de l'alerte (barre d'état)
    alerts_changed = QtCore.Signal(int)    # nombre d'alertes non acquittées

    def __init__(self, mission_panel, parent: Optional[QtWidgets.QWidget] = None,
                 beep: Callable[[], None] = QtWidgets.QApplication.beep,
                 settings: Optional[QtCore.QSettings] = None):
        super().__init__(parent)
        self.mp = mission_panel
        self._parent_widget = parent
        self._beep = beep
        self._settings = settings
        self._mission_folder: Optional[Path] = None
        self._fingerprint = None
        self._known: list[tuple[str, str]] = []     # alertes déjà vues (zone, émetteur)
        self.pending: list[TimelineEvent] = []      # alertes non acquittées
        self.timelines: dict[str, Timeline] = {}
        self.widget = QtWidgets.QWidget()
        self._build()
        self._timer = QtCore.QTimer(self)
        self._timer.setInterval(POLL_MS)
        self._timer.timeout.connect(self.poll)
        self._timer.start()
        self.poll()

    # -- construction ------------------------------------------------------------------------
    def _build(self) -> None:
        lay = QtWidgets.QVBoxLayout(self.widget)
        info = QtWidgets.QLabel("Toutes les détections de la pièce (HackRF, Pineapple, M5StickC, Flipper) dans "
                                "l'ordre. Alerte à la première apparition d'un émetteur hors liste blanche et "
                                "absent de l'empreinte de référence de la pièce.")
        info.setWordWrap(True)
        lay.addWidget(info)
        self.banner = QtWidgets.QLabel()
        self.banner.setWordWrap(True)
        self.banner.setStyleSheet("background: #c62828; color: white; font-weight: bold; padding: 6px;")
        self.ack_button = QtWidgets.QPushButton("Alerte vue")
        row = QtWidgets.QHBoxLayout()
        row.addWidget(self.banner, 1)
        row.addWidget(self.ack_button)
        self.banner_row = QtWidgets.QWidget()
        self.banner_row.setLayout(row)
        self.banner_row.setVisible(False)
        lay.addWidget(self.banner_row)
        form = QtWidgets.QFormLayout()
        self.zone_box = QtWidgets.QComboBox()
        self.zone_box.setToolTip("Pièce affichée. Les alertes sont surveillées dans toutes les pièces de la mission.")
        form.addRow("Pièce", self.zone_box)
        lay.addLayout(form)
        self.ref_label = QtWidgets.QLabel()
        self.ref_label.setWordWrap(True)
        lay.addWidget(self.ref_label)
        self.phone_free = QtWidgets.QCheckBox("Pièce sans téléphone actif (sortis, éteints ou en mode avion)")
        self.phone_free.setToolTip(
            "Cochée, toute émission dans une voie montante (700, 800, 900, 1800, 2100, 2600 MHz : bandes où seuls "
            "les téléphones et modules cellulaires émettent) déclenche une alerte, même si elle existait à la "
            "référence. Un micro GSM ou un traceur qui se connecte au réseau émet dans ces bandes.\n"
            "Un téléphone voisin peut aussi être capté : comparer le niveau dans et hors de la pièce, puis localiser.")
        lay.addWidget(self.phone_free)
        self.only_new = QtWidgets.QCheckBox("Seulement les émetteurs nouveaux")
        self.include_rotating = QtWidgets.QCheckBox("Alerter aussi sur les adresses Wi-Fi / BLE changeantes")
        self.include_rotating.setToolTip(
            "Les téléphones changent d'adresse Wi-Fi / BLE régulièrement : chaque changement ressemble à un "
            "nouvel appareil. Décoché, ces adresses restent dans la chronologie (statut NOUVEAU) sans bip.")
        self.sound = QtWidgets.QCheckBox("Bip à chaque alerte")
        self.sound.setChecked(True)
        for w in (self.only_new, self.include_rotating, self.sound):
            lay.addWidget(w)
        self.table = QtWidgets.QTableWidget(0, len(COLUMNS))
        self.table.setHorizontalHeaderLabels(COLUMNS)
        self.table.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QtWidgets.QAbstractItemView.SingleSelection)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setMinimumHeight(220)
        lay.addWidget(self.table, 1)
        self.wl_button = QtWidgets.QPushButton("Liste blanche : émetteur sélectionné…")
        self.export_button = QtWidgets.QPushButton("Exporter (CSV)")
        row = QtWidgets.QHBoxLayout()
        row.addWidget(self.wl_button, 1)
        row.addWidget(self.export_button)
        lay.addLayout(row)
        self.status = QtWidgets.QLabel()
        self.status.setWordWrap(True)
        lay.addWidget(self.status)

        self.ack_button.clicked.connect(self.acknowledge)
        self.zone_box.currentTextChanged.connect(lambda _t: self._show())
        self.phone_free.toggled.connect(self._on_phone_free)
        self.only_new.toggled.connect(lambda _on: self._show())
        self.include_rotating.toggled.connect(lambda _on: self.poll(force=True))
        self.wl_button.clicked.connect(self._ask_whitelist)
        self.export_button.clicked.connect(self._on_export)
        if self._settings is not None:
            self.include_rotating.setChecked(self._settings.value("chronologie/changeantes", False, type=bool))
            self.sound.setChecked(self._settings.value("chronologie/bip", True, type=bool))
            self.include_rotating.toggled.connect(lambda on: self._settings.setValue("chronologie/changeantes", on))
            self.sound.toggled.connect(lambda on: self._settings.setValue("chronologie/bip", on))

    # -- données ---------------------------------------------------------------------------------
    def _zones(self) -> list[str]:
        m = self.mp.mission
        zones = list(m.zones) if m is not None else []
        current = self.mp.zone_box.currentText().strip()
        if current and current.lower() not in (z.lower() for z in zones):
            zones.append(current)
        return zones

    def _live(self):
        """Zone, signaux et fonction de classement du relevé HackRF en cours (ou None)."""
        start = getattr(self.mp, "_survey_start", None)
        if not self.mp.recording or not start:
            return None
        return start["zone"], list(self.mp.sweep.tracker.signals), self.mp.sweep.signal_status

    def _make_fingerprint(self, zones: list[str], live) -> tuple:
        m = self.mp.mission
        logs = []
        for name in (FLIPPER_RX_LOG, FLIPPER_SWEEP_LOG):
            try:
                st = (m.folder / name).stat()
                logs.append((st.st_size, st.st_mtime_ns))
            except OSError:
                logs.append(None)
        live_fp = None
        if live is not None:
            zone, signals, status = live
            live_fp = (zone, tuple((round(s.freq_hz), status(s.freq_hz, s.max_db, s.width_hz)[0])
                                   for s in signals if s.hits >= 2))
        return (str(m.folder), tuple(zones), len(m.surveys), len(m.inventory.observations), len(m.whitelist),
                tuple((e.mac, e.nom) for e in m.device_whitelist), tuple(e.freq_hz for e in m.whitelist),
                m.window_s, self.mp.margin_spin.value(), tuple(logs), live_fp, self.include_rotating.isChecked(),
                tuple(sorted(m.phone_free.items())))

    def poll(self, force: bool = False) -> None:
        m = self.mp.mission
        if m is None:
            if self._mission_folder is not None or force:
                self._mission_folder = None
                self._fingerprint = None
                self.timelines = {}
                self._known = []
                self.acknowledge()
            self._refresh_zone_box([])
            self._show()
            return
        new_mission = self._mission_folder != m.folder
        zones = self._zones()
        live = self._live()
        fp = self._make_fingerprint(zones, live)
        if fp == self._fingerprint and not force and not new_mission:
            return
        self._fingerprint = fp
        margin = self.mp.margin_spin.value()
        self.timelines = {}
        for z in zones:
            if live is not None and live[0].lower() == z.lower():
                self.timelines[z] = build_timeline(m, z, margin, live[1], live[2])
            else:
                self.timelines[z] = build_timeline(m, z, margin)
        alerts = [e for tl in self.timelines.values() for e in tl.alerts(self.include_rotating.isChecked())]
        if new_mission:
            self._mission_folder = m.folder
            self._known = [e.alert_key() for e in alerts]
            self.acknowledge()
        else:
            fresh = [e for e in alerts if not self._is_known(e)]
            if fresh:
                self._known += [e.alert_key() for e in fresh]
                self._raise(fresh)
        self._refresh_zone_box(zones)
        self._show()

    def _is_known(self, e: TimelineEvent) -> bool:
        zone, key = e.alert_key()
        return any(z == zone and (k == key or same_rf(k, key)) for z, k in self._known)

    # -- alertes -----------------------------------------------------------------------------------
    def _raise(self, events: list[TimelineEvent]) -> None:
        self.pending += events
        if self.sound.isChecked():
            self._beep()
        text = self.alert_text(events)
        self._update_banner()
        self.alert_raised.emit(text)
        self.alerts_changed.emit(len(self.pending))

    @staticmethod
    def alert_text(events: list[TimelineEvent]) -> str:
        parts = [f"{e.zone} : {e.label} ({e.source}, {local_hms(e.t)})" for e in events[:3]]
        more = f" et {len(events) - 3} autre(s)" if len(events) > 3 else ""
        reasons = {e.alert_reason() for e in events}
        head = reasons.pop() if len(reasons) == 1 else "Alertes"
        return f"{head} : " + " ; ".join(parts) + more

    def _update_banner(self) -> None:
        if not self.pending:
            self.banner_row.setVisible(False)
            return
        lines = [f"{_html(e.zone)} · {local_hms(e.t)} · {_html(e.source)} · {_html(e.label)}"
                 + (f" · {_html(e.alert_reason())}" if e.is_alarm else "") for e in self.pending[-5:]]
        head = f"{len(self.pending)} alerte(s) : émetteur nouveau, téléphone ou traceur"
        self.banner.setText(f"{head}<br>" + "<br>".join(lines))
        self.banner_row.setVisible(True)

    def acknowledge(self) -> None:
        had = bool(self.pending)
        self.pending = []
        self._update_banner()
        if had:
            self.alerts_changed.emit(0)

    # -- affichage -------------------------------------------------------------------------------
    def _refresh_zone_box(self, zones: list[str]) -> None:
        current = self.zone_box.currentText() or self.mp.zone_box.currentText().strip()
        if [self.zone_box.itemText(i) for i in range(self.zone_box.count())] == zones:
            return
        self.zone_box.blockSignals(True)
        self.zone_box.clear()
        self.zone_box.addItems(zones)
        idx = next((i for i, z in enumerate(zones) if z.lower() == current.lower()), 0 if zones else -1)
        self.zone_box.setCurrentIndex(idx)
        self.zone_box.blockSignals(False)

    @property
    def timeline(self) -> Optional[Timeline]:
        return self.timelines.get(self.zone_box.currentText())

    def visible_events(self) -> list[TimelineEvent]:
        tl = self.timeline
        if tl is None:
            return []
        events = tl.events
        if self.only_new.isChecked():
            events = [e for e in events if e.status == NOUVEAU]
        return events[-MAX_ROWS:]

    def _show(self) -> None:
        has = self.mp.mission is not None
        for w in (self.wl_button, self.export_button, self.zone_box):
            w.setEnabled(has)
        tl = self.timeline
        if not has:
            self.ref_label.setText("Aucune mission ouverte.")
        elif tl is None:
            self.ref_label.setText("Aucune pièce : indiquez la zone dans le panneau Mission OSE.")
        elif tl.reference_end is None:
            self.ref_label.setText("<b>Pas d'empreinte de référence pour cette pièce</b> : faites un relevé HackRF "
                                   "de type « Référence » pour activer la comparaison et les alertes.")
        else:
            c = tl.counts()
            self.ref_label.setText(
                f"Référence : {_html(tl.reference_name or '')}, période jusqu'à {local_hms(tl.reference_end)} "
                f"(marge comprise). {c.get(NOUVEAU, 0)} ligne(s) nouvelle(s), {c.get(REFERENCE, 0)} présente(s) à "
                f"la référence, {c.get(LEGITIME, 0)} légitime(s).")
        zone = self.zone_box.currentText().strip()
        since = self.mp.mission.phone_free_since(zone) if has and zone else None
        self.phone_free.blockSignals(True)
        self.phone_free.setChecked(bool(since))
        self.phone_free.setEnabled(has and bool(zone))
        self.phone_free.blockSignals(False)
        if since and tl is not None and tl.phone_free_since is not None:
            self.phone_free.setText("Pièce sans téléphone actif depuis " + local_hms(tl.phone_free_since) +
                                    " (voies montantes surveillées)")
        else:
            self.phone_free.setText("Pièce sans téléphone actif (sortis, éteints ou en mode avion)")
        events = self.visible_events()
        selected = self.selected_event()
        self.table.setRowCount(len(events))
        for r, e in enumerate(events):
            when = local_hms(e.t) + (f"–{local_hms(e.last)[:5]}" if e.last and e.last - e.t >= 60 else "")
            status = STATUS_LABELS[e.status] + (" (1re fois)" if e.is_new else "")
            if e.alarm:
                status = ("ALERTE " if e.is_alarm else "") + ("téléphone" if e.alarm == ALARM_UPLINK
                                                             else "traceur") + " · " + status
            values = (when, status, e.source, e.label, e.level_text(), e.kind, e.detail)
            tip = f"{e.label}\n{e.source} · {e.kind}\n{e.detail}"
            color = ALARM_COLOR if e.alarm else COLORS.get(e.status)
            for c, v in enumerate(values):
                item = QtWidgets.QTableWidgetItem(v)
                if c == 0:
                    item.setData(QtCore.Qt.UserRole, e)
                if color is not None:
                    item.setBackground(color)
                item.setToolTip(tip + ("\nSignal du relevé en cours : il sera enregistré à la fin du relevé."
                                       if e.source == SRC_HACKRF_LIVE else ""))
                self.table.setItem(r, c, item)
        self.table.resizeColumnsToContents()
        if self.table.columnWidth(LABEL_COL) > 380:
            self.table.setColumnWidth(LABEL_COL, 380)
        if selected is not None:
            for r, e in enumerate(events):
                if e.emitter == selected.emitter and e.t == selected.t:
                    self.table.selectRow(r)
                    break

    def _on_phone_free(self, on: bool) -> None:
        m = self.mp.mission
        zone = self.zone_box.currentText().strip()
        if m is None or not zone:
            return
        if bool(m.phone_free_since(zone)) == on:
            return
        m.set_phone_free(zone, on)
        self.status.setText(f"{zone} : " + ("déclarée sans téléphone actif à " + local_hms(time.time()) +
                                            ". Toute émission de téléphone ou de module cellulaire sera signalée."
                                            if on else "surveillance des voies montantes arrêtée."))
        self.poll(force=True)

    def selected_event(self) -> Optional[TimelineEvent]:
        rows = self.table.selectionModel().selectedRows() if self.table.selectionModel() else []
        if not rows:
            return None
        item = self.table.item(rows[0].row(), 0)
        return item.data(QtCore.Qt.UserRole) if item is not None else None

    # -- actions ------------------------------------------------------------------------------------
    def whitelist_event(self, event: TimelineEvent, label: str) -> str:
        """Ajoute l'émetteur à la liste blanche qui lui convient ; renvoie ce qui a été fait."""
        m = self.mp.mission
        if m is None:
            return ""
        if event.mac:
            self.mp.add_device_whitelist(event.mac, label)
            what = f"appareil {event.mac}"
        elif event.name:
            m.add_device_whitelist(DeviceWhitelistEntry(None, event.name, label.strip()))
            self.mp._refresh_devices()
            what = f"émetteur Flipper « {event.name} »"
        elif event.freq_hz is not None:
            self.mp.add_whitelist(event.freq_hz, 0.0, label)
            what = f"fréquence {event.label}"
        else:
            return ""
        self.poll(force=True)
        text = f"Liste blanche : {what} ajouté."
        self.status.setText(text)
        return text

    def _ask_whitelist(self) -> None:
        e = self.selected_event()
        if e is None:
            QtWidgets.QMessageBox.information(self._parent_widget, "Liste blanche",
                                              "Sélectionnez d'abord une ligne de la chronologie.")
            return
        label, ok = QtWidgets.QInputDialog.getText(self._parent_widget, "Liste blanche",
                                                   f"Émetteur légitime ({e.kind}, {e.label}) :")
        if ok:
            self.whitelist_event(e, label)

    def export(self) -> Optional[Path]:
        tl, m = self.timeline, self.mp.mission
        if tl is None or m is None:
            return None
        path = m.folder / TIMELINE_CSV.format(zone=slug(tl.zone))
        write_timeline_csv(tl, path)
        self.status.setText(f"Chronologie enregistrée : {path.name} (dossier de mission).")
        return path

    def _on_export(self) -> None:
        try:
            self.export()
        except OSError as exc:
            QtWidgets.QMessageBox.warning(self._parent_widget, "Chronologie", str(exc))

    def shutdown(self) -> None:
        self._timer.stop()


def _html(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

