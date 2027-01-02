"""Panneau « Mission OSE » : relevés par zone, liste blanche, comparaison, export Intelliris.

Déroulé conseillé (méthode OSE) : ouvrir la fiche de mission, puis pour chaque
pièce une empreinte de référence, les balayages de contrôle comparés à cette
référence, et un balayage final ; enfin, exporter le paquet pour Intelliris.

Les relevés se font en mode balayage. Arrêter la réception termine le relevé en
cours (ce qui a été reçu est enregistré).
"""

from __future__ import annotations

import datetime as _dt
import json
import shutil
import time
from pathlib import Path
from typing import Callable, Optional

from PySide6 import QtCore, QtGui, QtWidgets

from .. import __version__, edition, portable
from ..dsp import regions
from ..inventory.model import DeviceWhitelistEntry, local_time
from ..inventory.readers import TECHNO_LABELS, InventoryFileError, scanner_source
from ..mission import history
from ..mission.antennas import STORE_NAME as ANTENNA_STORE_NAME, AntennaStore, antenna_correction, survey_profile
from ..mission.compare import WhitelistEntry, whitelist_tolerance
from ..mission.intelliris import MANIFEST_NAME, MAX_SIGNALS, SURVEY_TYPES, MissionFileError, read_mission_sheet
from ..mission.model import STATE_NAME, SURVEYS_DIR, Mission, Survey, gains_text, iso_now
from ..mission.recorder import SurveyRecorder
from ..mission.report import render_survey_png
from .sweep_panel import SweepPanel

# Antennes du matériel OSE (guide TSCM H4M) ; la liste reste modifiable.
ANTENNAS = ("Télescopique 40 MHz–6 GHz", "Lame 2,4/5/5,8 GHz", "700–2700 MHz", "GSM/3G/4G", "Autre")
EXTERNAL_AMP_DB = 20


def antenna_store_path(settings: Optional[QtCore.QSettings]) -> Path:
    """Fichier des profils d'antenne : à côté du fichier de réglages (sur la clé en mode portable),
    sinon dans le dossier de données de l'utilisateur."""
    if settings is not None and settings.format() == QtCore.QSettings.IniFormat and settings.fileName():
        return Path(settings.fileName()).parent / ANTENNA_STORE_NAME
    base = QtCore.QStandardPaths.writableLocation(QtCore.QStandardPaths.AppDataLocation)
    return Path(base or Path.home()) / ANTENNA_STORE_NAME


class MissionPanel(QtCore.QObject):
    survey_finished = QtCore.Signal(object)

    def __init__(self, sweep: SweepPanel, parent: Optional[QtWidgets.QWidget] = None,
                 can_record: Callable[[], str] = lambda: "",
                 device_info: Callable[[], Optional[dict]] = lambda: None,
                 settings: Optional[QtCore.QSettings] = None, antenna_store: Optional[AntennaStore] = None):
        super().__init__(parent)
        self.sweep = sweep
        sweep.phone_free = self._current_zone_phone_free
        self.antennas = antenna_store if antenna_store is not None else AntennaStore(antenna_store_path(settings))
        # Relevé d'où vient la référence affichée (pour son antenne), s'il est connu.
        self._reference_survey: Optional[Survey] = None
        self._antenna_note = ""
        self.history_report: Optional[history.HistoryReport] = None
        self._parent_widget = parent
        self._can_record = can_record
        self._device_info = device_info
        self._settings = settings
        self.mission: Optional[Mission] = None
        self.recorder: Optional[SurveyRecorder] = None
        self._survey_start: Optional[dict] = None
        # Zone pour laquelle la référence affichée a été choisie (None : aucune / inconnue).
        self._reference_zone: Optional[str] = None
        self._import_note = ""
        self.widget = QtWidgets.QWidget()
        self._build()
        self._timer = QtCore.QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self._update_survey_status)
        sweep.plan_changed.connect(self._on_plan_changed)
        sweep.reception_stopped.connect(self._on_reception_stopped)
        self._refresh_mission()

    # -- construction ------------------------------------------------------------
    def _build(self) -> None:
        form = QtWidgets.QFormLayout(self.widget)
        form.addRow(_section("Mission"))
        self.mission_label = QtWidgets.QLabel()
        self.mission_label.setWordWrap(True)
        self.mission_label.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
        form.addRow(self.mission_label)
        self.new_sheet_button = QtWidgets.QPushButton("Nouvelle mission depuis une fiche Intelliris…")
        self.new_plain_button = QtWidgets.QPushButton("Nouvelle mission sans fiche…")
        self.open_button = QtWidgets.QPushButton("Ouvrir une mission…")
        self.folder_button = QtWidgets.QPushButton("Ouvrir le dossier")
        self.new_sheet_button.setVisible(edition.with_intelliris())
        if not edition.with_intelliris():
            self.new_plain_button.setText("Nouvelle mission…")
        for b in (self.new_sheet_button, self.new_plain_button):
            if edition.with_intelliris() or b is not self.new_sheet_button:
                form.addRow(b)
        row = QtWidgets.QHBoxLayout()
        row.addWidget(self.open_button, 1)
        row.addWidget(self.folder_button)
        form.addRow(row)

        form.addRow(_section("Relevé"))
        self.zone_box = QtWidgets.QComboBox()
        self.zone_box.setEditable(True)
        self.zone_box.setInsertPolicy(QtWidgets.QComboBox.NoInsert)
        self.zone_box.lineEdit().setPlaceholderText("Pièce (choisir ou taper)")
        form.addRow("Zone", self.zone_box)
        self.type_box = QtWidgets.QComboBox()
        for key, label in SURVEY_TYPES.items():
            self.type_box.addItem(label, key)
        form.addRow("Type", self.type_box)
        self.antenna_box = QtWidgets.QComboBox()
        self.antenna_box.setEditable(True)
        self._fill_antennas()
        self.antenna_profiles_button = QtWidgets.QPushButton("Profils…")
        self.antenna_profiles_button.setToolTip("Gain de chaque antenne par bande : les relevés faits avec des antennes "
                                                "différentes restent comparables (référence, contrôle précédent).")
        row = QtWidgets.QHBoxLayout()
        row.addWidget(self.antenna_box, 1)
        row.addWidget(self.antenna_profiles_button)
        form.addRow("Antenne", row)
        self.ext_amp_check = QtWidgets.QCheckBox(f"Ampli externe (LNA) {EXTERNAL_AMP_DB} dB branché")
        self.ext_amp_check.setToolTip("Même case que « LNA externe en amont » dans « Gains » : le gain du LNA est "
                                      "déduit des niveaux, et noté dans le relevé et le nom des fichiers (-E20). "
                                      "L'ampli interne du HackRF se règle dans « Gains ».")
        # LNA externe (fourni par la fenêtre principale) : gain réglable, gain par bande.
        self.external_lna = None
        form.addRow(self.ext_amp_check)
        self.note_edit = QtWidgets.QLineEdit()
        self.note_edit.setPlaceholderText("Remarque (facultatif)")
        form.addRow("Note", self.note_edit)
        self.record_button = QtWidgets.QPushButton("Démarrer le relevé")
        self.record_button.setCheckable(True)
        form.addRow(self.record_button)
        self.survey_status = QtWidgets.QLabel()
        self.survey_status.setWordWrap(True)
        form.addRow(self.survey_status)

        form.addRow(_section("Comparaison"))
        self.margin_spin = QtWidgets.QDoubleSpinBox()
        self.margin_spin.setRange(1, 40)
        self.margin_spin.setValue(self.sweep.margin_db)
        self.margin_spin.setSuffix(" dB au-dessus de la référence")
        self.margin_spin.setToolTip("Un signal absent de la référence, ou plus fort qu'elle de cette marge, "
                                    "est signalé « NOUVEAU / suspect » (en rouge dans la liste).")
        form.addRow("Nouveau si", self.margin_spin)
        self.zone_ref_button = QtWidgets.QPushButton("Comparer à la référence de cette zone")
        self.other_ref_button = QtWidgets.QPushButton("Autre référence (hors site, mission précédente)…")
        form.addRow(self.zone_ref_button)
        form.addRow(self.other_ref_button)
        self.ref_label = QtWidgets.QLabel()
        self.ref_label.setWordWrap(True)
        form.addRow(self.ref_label)

        form.addRow(_section("Contrôle précédent chez ce client"))
        self.client_edit = QtWidgets.QLineEdit()
        self.client_edit.setPlaceholderText("Nom du client ou du site")
        self.client_edit.setToolTip("Sert à retrouver le contrôle précédent : mission du même client rangée dans le "
                                    "même dossier « Missions », la plus récente avant celle-ci.")
        form.addRow("Client / site", self.client_edit)
        self.previous_label = QtWidgets.QLabel()
        self.previous_label.setWordWrap(True)
        form.addRow(self.previous_label)
        self.history_button = QtWidgets.QPushButton("Comparer au contrôle précédent")
        self.history_choose = QtWidgets.QPushButton("Choisir…")
        self.history_choose.setToolTip("Choisir à la main le dossier du contrôle précédent (mission.json).")
        row = QtWidgets.QHBoxLayout()
        row.addWidget(self.history_button, 1)
        row.addWidget(self.history_choose)
        form.addRow(row)
        self.history_ref_button = QtWidgets.QPushButton("Référence : relevé du contrôle précédent pour cette zone")
        self.history_ref_button.setToolTip("Affiche en vert le relevé de la même pièce lors du contrôle précédent "
                                           "(balayage final de préférence) et compare le balayage en cours à lui.")
        form.addRow(self.history_ref_button)

        form.addRow(_section("Liste blanche (émetteurs légitimes)"))
        self.whitelist_list = QtWidgets.QListWidget()
        self.whitelist_list.setMaximumHeight(130)
        form.addRow(self.whitelist_list)
        self.wl_add = QtWidgets.QPushButton("Ajouter le signal sélectionné…")
        self.wl_add.setToolTip("Sélectionnez d'abord une ligne dans la liste des signaux du balayage.")
        self.wl_remove = QtWidgets.QPushButton("Retirer")
        row = QtWidgets.QHBoxLayout()
        row.addWidget(self.wl_add, 1)
        row.addWidget(self.wl_remove)
        form.addRow(row)
        self.wl_import = QtWidgets.QPushButton("Reprendre la liste d'une autre mission…")
        form.addRow(self.wl_import)

        form.addRow(_section("Relevés de la mission"))
        self.survey_list = QtWidgets.QListWidget()
        self.survey_list.setMinimumHeight(120)
        self.survey_list.setToolTip("Double-clic : ouvrir l'image du relevé")
        form.addRow(self.survey_list)
        self.use_as_ref = QtWidgets.QPushButton("Utiliser comme référence")
        self.open_image = QtWidgets.QPushButton("Voir l'image")
        row = QtWidgets.QHBoxLayout()
        row.addWidget(self.use_as_ref, 1)
        row.addWidget(self.open_image)
        form.addRow(row)

        form.addRow(_section("Appareils Wi-Fi / Bluetooth (fichiers de vos outils, réception seule)"))
        self.dev_import = QtWidgets.QPushButton("Importer un fichier (Pineapple, Coconut, WiGLE, Kismet)…")
        self.dev_import.setToolTip("JSON Recon du Pineapple, pcap du WiFi Coconut, CSV de l'appli WiGLE ou journal .kismet. "
                                   "Le fichier est lu et copié dans le dossier de mission ; rien n'est émis.")
        self.dev_pineapple = QtWidgets.QPushButton("Pineapple en direct (scan Recon)…")
        self.dev_pineapple.setToolTip("Lance un scan Recon sur le WiFi Pineapple Mark VII branché en USB-C "
                                      "et importe ses résultats pour la zone choisie.")
        self.dev_kismet = QtWidgets.QPushButton("Kismet en direct (Raspberry Pi ou PC Linux)…")
        self.dev_kismet.setToolTip("Lit les appareils vus par un serveur Kismet pendant la durée choisie et les "
                                   "importe pour la zone choisie. Kismet n'est pas modifié.")
        self.dev_coconut = QtWidgets.QPushButton("Coconut en direct (écoute passive)…")
        self.dev_coconut.setToolTip("Lance wifi_coconut (Hak5) sur le WiFi Coconut branché en USB, affiche les "
                                    "appareils en direct et importe la capture à l'arrêt.")
        self.dev_m5stick = QtWidgets.QPushButton("Scanner M5StickC / ESP32-C5 en direct (Wi-Fi + BLE passifs)…")
        self.dev_m5stick.setToolTip("Lit le M5StickC Plus (firmware m5stick-scanner) ou l'ESP32-C5 (esp32c5-scanner) et importe "
                                    "ses résultats à l'arrêt.")
        form.addRow(self.dev_import)
        form.addRow(self.dev_pineapple)
        form.addRow(self.dev_coconut)
        form.addRow(self.dev_m5stick)
        form.addRow(self.dev_kismet)
        self.window_spin = QtWidgets.QDoubleSpinBox()
        self.window_spin.setRange(0.5, 30)
        self.window_spin.setSingleStep(0.5)
        self.window_spin.setDecimals(1)
        self.window_spin.setValue(2)
        self.window_spin.setSuffix(" min avant et après le relevé")
        self.window_spin.setToolTip("Un appareil est « présent » s'il a été vu dans la même zone pendant le relevé, "
                                    "à cette marge près.")
        form.addRow("Présent si vu", self.window_spin)
        self.dev_summary = QtWidgets.QLabel()
        self.dev_summary.setWordWrap(True)
        form.addRow(self.dev_summary)
        self.dev_list = QtWidgets.QListWidget()
        self.dev_list.setMinimumHeight(110)
        self.dev_list.setToolTip("Appareils vus dans la zone pendant le relevé sélectionné ci-dessus, "
                                 "les plus proches en fréquence et les plus forts d'abord. "
                                 "Être présent ne prouve pas être la source du signal.")
        form.addRow(self.dev_list)
        self.dev_wl_add = QtWidgets.QPushButton("Liste blanche : appareil sélectionné…")
        self.dev_wl_manual = QtWidgets.QPushButton("MAC ou nom…")
        row = QtWidgets.QHBoxLayout()
        row.addWidget(self.dev_wl_add, 1)
        row.addWidget(self.dev_wl_manual)
        form.addRow(row)
        self.dev_wl_list = QtWidgets.QListWidget()
        self.dev_wl_list.setMaximumHeight(90)
        form.addRow(self.dev_wl_list)
        self.dev_wl_remove = QtWidgets.QPushButton("Retirer de la liste blanche")
        self.dev_open_csv = QtWidgets.QPushButton("Voir l'inventaire complet")
        row = QtWidgets.QHBoxLayout()
        row.addWidget(self.dev_wl_remove, 1)
        row.addWidget(self.dev_open_csv)
        form.addRow(row)

        self.export_detections = QtWidgets.QCheckBox("Inclure les détections Wi-Fi, Bluetooth et Sub-GHz")
        self.export_detections.setChecked(True)
        if edition.with_intelliris():
            self.export_detections.setToolTip(
                "Appareils de l'inventaire (Pineapple, M5StickC, Coconut, WiGLE) et télécommandes décodées par le Flipper, "
                "par zone. Le paquet passe alors en version 2 du format : il faut un Intelliris à jour. "
                "Décochez pour un Intelliris ancien (relevés spectraux seulement).")
        else:
            self.export_detections.setToolTip(
                "Appareils de l'inventaire (Pineapple, M5StickC, Coconut, WiGLE) et télécommandes décodées par le "
                "Flipper, par zone, ajoutés au manifeste (champ « detections »).")
        form.addRow(self.export_detections)
        self.export_button = QtWidgets.QPushButton(
            "Exporter le paquet pour Intelliris" if edition.with_intelliris()
            else "Exporter les résultats (PNG, CSV, synthèse)")
        form.addRow(self.export_button)
        self.export_label = QtWidgets.QLabel()
        self.export_label.setWordWrap(True)
        self.export_label.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
        form.addRow(self.export_label)

        self.new_sheet_button.clicked.connect(self._ask_new_from_sheet)
        self.new_plain_button.clicked.connect(self._ask_new_plain)
        self.open_button.clicked.connect(self._ask_open)
        self.folder_button.clicked.connect(lambda: self._open_path(self.mission.folder if self.mission else None))
        self.record_button.toggled.connect(self._on_record_toggled)
        self.margin_spin.valueChanged.connect(self._on_margin)
        self.zone_ref_button.clicked.connect(self._on_zone_reference)
        self.other_ref_button.clicked.connect(self._on_other_reference)
        self.wl_add.clicked.connect(self._ask_whitelist_add)
        self.wl_remove.clicked.connect(self._on_whitelist_remove)
        self.wl_import.clicked.connect(self._ask_whitelist_import)
        self.use_as_ref.clicked.connect(self._on_use_as_reference)
        self.open_image.clicked.connect(self._on_open_image)
        self.survey_list.itemDoubleClicked.connect(lambda _item: self._on_open_image())
        self.export_button.clicked.connect(self._on_export)
        self.antenna_profiles_button.clicked.connect(lambda: self.show_antenna_profiles())
        self.antenna_box.currentTextChanged.connect(lambda _t: self._apply_antenna_correction())
        self.client_edit.editingFinished.connect(self._on_client_edited)
        self.history_button.clicked.connect(self._on_history)
        self.history_choose.clicked.connect(self._ask_previous)
        self.history_ref_button.clicked.connect(self._on_previous_reference)
        self.dev_import.clicked.connect(self._ask_import_devices)
        self.dev_pineapple.clicked.connect(self._open_pineapple)
        self.dev_kismet.clicked.connect(self._open_kismet)
        self.dev_coconut.clicked.connect(self._open_coconut)
        self.dev_m5stick.clicked.connect(self._open_m5stick)
        self.window_spin.valueChanged.connect(self._on_window)
        self.survey_list.currentItemChanged.connect(lambda *_: self._refresh_devices())
        self.dev_wl_add.clicked.connect(self._ask_device_whitelist_selected)
        self.dev_wl_manual.clicked.connect(self._ask_device_whitelist_manual)
        self.dev_wl_remove.clicked.connect(self._on_device_whitelist_remove)
        self.dev_open_csv.clicked.connect(self._on_open_inventory)

    # -- mission -------------------------------------------------------------------
    def new_from_sheet(self, sheet_path: str | Path, parent_dir: str | Path) -> Mission:
        sheet = read_mission_sheet(sheet_path)
        return self._set_mission(Mission.create(parent_dir, sheet=sheet))

    def new_plain(self, name: str, parent_dir: str | Path) -> Mission:
        return self._set_mission(Mission.create(parent_dir, name=name))

    def open_mission(self, folder: str | Path) -> Mission:
        return self._set_mission(Mission.open(folder))

    def _set_mission(self, mission: Mission) -> Mission:
        if self.recorder is not None:
            self.finish_survey()
        self.mission = mission
        self._import_note = ""
        self.sweep.whitelist = mission.whitelist
        self._remember("mission/last_dir", str(mission.folder.parent))
        self._refresh_mission()
        self.sweep._update_table()
        return mission

    def region_changed(self, apply_to_mission: bool) -> None:
        """Nouvelle région du logiciel, reportée ou non sur la mission ouverte."""
        if self.mission is not None and apply_to_mission:
            self.mission.region = regions.active().key
            self.mission.save()
        self._refresh_mission()

    def _refresh_mission(self) -> None:
        m = self.mission
        has = m is not None
        for w in (self.client_edit, self.history_button, self.history_choose, self.history_ref_button,
                  self.folder_button, self.wl_add, self.wl_remove, self.wl_import, self.use_as_ref,
                  self.open_image, self.export_button, self.zone_ref_button, self.dev_import, self.dev_pineapple,
                  self.dev_kismet, self.dev_coconut, self.dev_m5stick, self.window_spin,
                  self.dev_wl_add, self.dev_wl_manual, self.dev_wl_remove, self.dev_open_csv):
            w.setEnabled(has)
        if not has:
            self.mission_label.setText("Aucune mission ouverte. Les relevés sont rangés dans le dossier de la mission.")
            self.whitelist_list.clear()
            self.survey_list.clear()
            self.dev_list.clear()
            self.dev_wl_list.clear()
            self.dev_summary.setText("")
            self.client_edit.clear()
            self.previous_label.setText("")
            return
        self.client_edit.setText(m.client)
        self._refresh_previous()
        self.window_spin.blockSignals(True)
        self.window_spin.setValue(m.window_s / 60)
        self.window_spin.blockSignals(False)
        lines = [f"<b>{_html(m.name)}</b>"]
        if m.sheet is not None and edition.with_intelliris():
            lines.append(f"Dossier Intelliris {_html(m.sheet.dossier)}" + (f", {_html(m.sheet.lieu)}" if m.sheet.lieu else ""))
        region, active = regions.get(m.region), regions.active()
        lines.append(f"Région : {_html(region.name)}")
        if region.key != active.key:
            lines.append(f"<span style='color:#ffb74d'>⚠ Le logiciel est réglé sur « {_html(active.name)} » : "
                         "bandes et plans ne sont pas ceux de cette mission (menu Région).</span>")
        lines.append(f"<small>{_html(str(m.folder))}</small>")
        self.mission_label.setText("<br>".join(lines))
        current = self.zone_box.currentText()
        self.zone_box.blockSignals(True)
        self.zone_box.clear()
        self.zone_box.addItems(m.zones)
        self.zone_box.setEditText(current if current else (m.zones[0] if m.zones else ""))
        self.zone_box.blockSignals(False)
        self._refresh_whitelist()
        self._refresh_surveys()
        self._refresh_devices()

    def _refresh_whitelist(self) -> None:
        self.whitelist_list.clear()
        if self.mission is None:
            return
        for e in sorted(self.mission.whitelist, key=lambda e: e.freq_hz):
            item = QtWidgets.QListWidgetItem(
                _fr(f"{e.freq_hz / 1e6:.3f} MHz ± {e.tolerance_hz / 1e3:.0f} kHz") + f" : {e.label}")
            item.setData(QtCore.Qt.UserRole, e)
            self.whitelist_list.addItem(item)

    def _refresh_surveys(self) -> None:
        self.survey_list.clear()
        if self.mission is None:
            return
        for s in self.mission.surveys:
            when = s.debut[11:16]
            text = f"{s.debut[:10]} {when} · {s.zone} · {SURVEY_TYPES[s.type]}"
            if s.suspects:
                text += f" · {s.suspects} nouveau(x)"
            item = QtWidgets.QListWidgetItem(text)
            item.setData(QtCore.Qt.UserRole, s.name)
            if s.suspects:
                item.setForeground(QtGui.QColor("#ef5350"))
            self.survey_list.addItem(item)

    # -- relevé ------------------------------------------------------------------------
    @property
    def recording(self) -> bool:
        return self.recorder is not None

    def start_survey(self) -> str:
        """Démarre un relevé ; renvoie un message d'erreur (vide si tout va bien)."""
        if self.recording:
            return ""
        if self.mission is None:
            return "Créez ou ouvrez d'abord une mission."
        problem = self._can_record()
        if problem:
            return problem
        zone = self.zone_box.currentText().strip()
        if not zone:
            return "Indiquez la zone (pièce) du relevé."
        src = self.sweep.source
        if src is None or src.plan is None:
            return "Démarrez la réception en mode balayage."
        zone = self.mission.add_zone(zone)
        survey_type = self.type_box.currentData()
        gains = src.gains
        lna = self.external_lna
        lna_on = self.ext_amp_check.isChecked()
        ext = (int(round(lna.gain_db)) if lna is not None else EXTERNAL_AMP_DB) if lna_on else 0
        antenna = self.antenna_box.currentText().strip() or "antenne"
        now = _dt.datetime.now()
        name = self.mission.base_name(zone, antenna, gains_text(gains.lna_db, gains.vga_db, gains.amp, ext),
                                      survey_type, now)
        if survey_type != "REFERENCE":
            self._reference_for_zone(zone)
        self._apply_antenna_correction()
        self._show_reference_warning()
        self.sweep.clear_signals()
        self.sweep.keep_signals = True
        self.recorder = SurveyRecorder(self.mission.surveys_dir / f"{name}_brut.csv", src.plan)
        self.sweep.add_sink(self.recorder.write_segments)
        profile = self.antennas.get(antenna)
        self._survey_start = {"profile": profile.to_json() if profile else None,
                              "name": name, "zone": zone, "type": survey_type, "antenna": antenna,
                              "ext": ext, "lna": lna.to_settings() if lna_on and lna is not None else None,
                              "gains": gains, "t0": time.time(), "note": self.note_edit.text().strip()}
        for w in (self.zone_box, self.type_box, self.antenna_box, self.ext_amp_check, self.new_sheet_button,
                  self.new_plain_button, self.open_button):
            w.setEnabled(False)
        self._set_record_button(True)
        self._refresh_mission()
        self.zone_box.setEditText(zone)
        self._timer.start()
        self._update_survey_status()
        return ""

    def finish_survey(self) -> Optional[Survey]:
        """Termine le relevé : crête CSV, image PNG, signaux classés, ajout à la mission."""
        rec, start = self.recorder, self._survey_start
        if rec is None or start is None or self.mission is None:
            return None
        self.sweep.remove_sink(rec.write_segments)
        self.sweep.keep_signals = False
        rec.close()
        self.recorder = None
        self._survey_start = None
        self._timer.stop()
        for w in (self.zone_box, self.type_box, self.antenna_box, self.ext_amp_check, self.new_sheet_button,
                  self.new_plain_button, self.open_button):
            w.setEnabled(True)
        self._set_record_button(False)
        if rec.empty:
            if rec.raw_path is not None:
                rec.raw_path.unlink(missing_ok=True)
            self.survey_status.setText("Relevé annulé : aucun balayage reçu.")
            return None

        end = time.time()
        freqs, peak, _mean = rec.spectrum()
        fmin, fmax = rec.frequency_range()
        signals = self._survey_signals(fmin, fmax)
        name = start["name"]
        csv_name, png_name = f"{name}.csv", f"{name}.png"
        rec.write_peak_csv(self.mission.surveys_dir / csv_name, end)
        gains, now_gains = start["gains"], (self.sweep.source.gains if self.sweep.source is not None else start["gains"])
        settings = {"antenne": start["antenna"], "gainLnaDb": gains.lna_db, "gainVgaDb": gains.vga_db,
                    "ampliHackrf": bool(gains.amp), "ampliExterneDb": start["ext"],
                    "largeurCaseHz": round(rec.resolution(), 2), "balayages": rec.passes,
                    "seuilDetectionDb": round(self.sweep.threshold_spin.value(), 1)}
        if start.get("lna"):
            # Niveaux enregistrés = niveaux mesurés moins le gain du LNA (ramenés à l'antenne).
            settings.update(start["lna"])
        note = start["note"]
        warning = self.reference_warning()
        if warning and start["type"] != "REFERENCE":
            note = (note + " " if note else "") + warning
        if (now_gains.lna_db, now_gains.vga_db, now_gains.amp) != (gains.lna_db, gains.vga_db, gains.amp):
            note = (note + " " if note else "") + "Attention : gains modifiés pendant le relevé."
        survey = Survey(name=name, zone=start["zone"], type=start["type"], debut=iso_now(start["t0"]),
                        fin=iso_now(end), frequenceMinHz=fmin, frequenceMaxHz=fmax, resolutionHz=rec.resolution(),
                        reglages=settings, note=note, signaux=signals, image=png_name, donnees=csv_name,
                        brut=rec.raw_path.name if rec.raw_path else None, balayages=rec.passes,
                        reference=self.sweep.reference_name, profilAntenne=start.get("profile"))
        ref = self.sweep.reference
        ext_txt = f", LNA externe {start['ext']} dB (déduit des niveaux)" if start["ext"] else ""
        title = (f"{survey.zone} · {SURVEY_TYPES[survey.type]} · "
                 f"{_dt.datetime.fromtimestamp(start['t0']):%d/%m/%Y %H:%M}–{_dt.datetime.fromtimestamp(end):%H:%M}")
        subtitle = (f"{start['antenna']}, LNA {gains.lna_db} dB, VGA {gains.vga_db} dB, ampli HackRF "
                    f"{'oui' if gains.amp else 'non'}{ext_txt} · crête de {rec.passes} balayage(s) · "
                    f"{sum(1 for s in signals if s['statut'] == 'SUSPECT')} nouveau(x) signal(aux)")
        if ref is not None:
            subtitle += f"<br>Référence (vert) : {self.sweep.reference_name}"
        render_survey_png(self.mission.surveys_dir / png_name, freqs, peak, title, signals,
                          (ref.freqs, ref.max_db) if ref is not None else None,
                          "Référence", subtitle)
        self.mission.add_survey(survey)
        self._refresh_surveys()
        status = (f"Relevé enregistré : {png_name}, {len(signals)} signal(aux), "
                  f"dont {survey.suspects} nouveau(x).")
        summary = self._history_for_zone(survey.zone)
        if summary:
            status += "\n" + summary
        self.survey_status.setText(status)
        self.survey_finished.emit(survey)
        return survey

    def _survey_signals(self, fmin: float, fmax: float) -> list[dict]:
        out = []
        for s in self.sweep.tracker.signals:
            if not fmin <= s.freq_hz <= fmax:
                continue
            status, comment = self.sweep.signal_status(s.freq_hz, s.max_db, s.width_hz)
            extra = f"vu {s.hits} fois, largeur {s.width_hz / 1e3:.0f} kHz"
            found = self.sweep.signal_resemblances(s)
            if found:
                extra += f" ; ressemble à : {found[0].label}"
            plan = self.sweep.source.plan if self.sweep.source is not None else None
            if plan is not None and plan.near_step_start(s.freq_hz):
                extra += " ; début de pas de 20 MHz : artefact possible, à vérifier en décalant la plage"
            out.append({"frequenceHz": int(round(s.freq_hz)), "niveau": round(float(s.max_db), 1), "statut": status,
                        "commentaire": _fr(f"{comment} ; {extra}" if comment else extra)[:500]})
        order = {"SUSPECT": 0, "INCONNU": 1, "LEGITIME": 2}
        out.sort(key=lambda d: (order[d["statut"]], -d["niveau"]))
        return out[:MAX_SIGNALS]

    def _on_plan_changed(self) -> None:
        if self.recorder is not None and self.sweep.source is not None and self.sweep.source.plan is not None:
            self.recorder.set_plan(self.sweep.source.plan)
        self._show_reference_warning()

    def _on_reception_stopped(self) -> None:
        if self.recording:
            self.finish_survey()

    def _update_survey_status(self) -> None:
        if self.recorder is None or self._survey_start is None:
            return
        m, s = divmod(int(time.time() - self._survey_start["t0"]), 60)
        lo, hi = self.recorder.frequency_range()
        span = f", {lo / 1e6:.0f}–{hi / 1e6:.0f} MHz couverts" if hi > lo else ""
        self.survey_status.setText(f"Relevé en cours : {self._survey_start['zone']}, {m} min {s:02d} s, "
                                   f"{self.recorder.passes} balayage(s){span}.")

    def _set_record_button(self, on: bool) -> None:
        self.record_button.blockSignals(True)
        self.record_button.setChecked(on)
        self.record_button.blockSignals(False)
        self.record_button.setText("Terminer le relevé" if on else "Démarrer le relevé")

    def _on_record_toggled(self, on: bool) -> None:
        if on:
            problem = self.start_survey()
            if problem:
                self._set_record_button(False)
                QtWidgets.QMessageBox.information(self._parent_widget, "Relevé", problem)
        else:
            try:
                self.finish_survey()
            except OSError as exc:
                QtWidgets.QMessageBox.warning(self._parent_widget, "Relevé", f"Enregistrement impossible : {exc}")

    # -- comparaison ---------------------------------------------------------------------
    def _on_margin(self, value: float) -> None:
        self.sweep.margin_db = value
        self.sweep._update_table()

    def reference_warning(self) -> str:
        """Écart de réglages entre la référence affichée et le balayage en cours (texte vide si aucun).

        Le bruit d'une case est proportionnel à sa largeur : une référence en cases de 100 kHz
        a un plancher 6 dB plus haut qu'un relevé en 25 kHz, ce qui masque les nouveaux signaux.
        Les gains changent aussi tous les niveaux.
        """
        ref, src = self.sweep.reference, self.sweep.source
        if ref is None:
            return ""
        problems = []
        corr = self._antenna_corr()
        if corr is not None and corr.note and not corr.corrected.any():
            problems.append(corr.note.rstrip("."))
        if src is None or src.plan is None:
            return ("Comparaison faussée : " + " ; ".join(problems) + ".") if problems else ""
        ref_bw, bw = float(ref.bin_width), float(src.plan.bin_width)
        if ref_bw > 0 and abs(ref_bw / bw - 1) > 0.1:
            problems.append(_fr(f"cases de {ref_bw / 1e3:.0f} kHz dans la référence, {bw / 1e3:.0f} kHz maintenant"))
        known = next((s for s in (self.mission.surveys if self.mission else [])
                      if s.donnees == self.sweep.reference_name), None)
        if known is not None:
            r = known.reglages
            g = src.gains
            if (r.get("gainLnaDb"), r.get("gainVgaDb"), bool(r.get("ampliHackrf"))) != (g.lna_db, g.vga_db, bool(g.amp)):
                problems.append(f"gains de la référence LNA {r.get('gainLnaDb')} / VGA {r.get('gainVgaDb')}, "
                                f"maintenant LNA {g.lna_db} / VGA {g.vga_db}")
            ext_ref = int(r.get("ampliExterneDb") or 0)
            lna = self.external_lna
            ext_now = ((int(round(lna.gain_db)) if lna is not None else EXTERNAL_AMP_DB)
                       if self.ext_amp_check.isChecked() else 0)
            if ext_ref != ext_now:
                problems.append(f"LNA externe {ext_ref} dB dans la référence, {ext_now} dB maintenant "
                                "(gain déduit, mais bruit de fond différent : signaux faibles en plus ou en moins)")
        if not problems:
            return ""
        return "Comparaison faussée : " + " ; ".join(problems) + ". Reprenez les mêmes réglages que la référence."

    def _show_reference_warning(self) -> None:
        warning = self.reference_warning()
        base = self.ref_label.text().split("<br>")[0]
        corr = self._antenna_corr()
        info = f"<br><small>{_html(corr.note)}</small>" if corr is not None and corr.note and corr.corrected.any() else ""
        self.ref_label.setText(base + info
                               + (f"<br><span style='color:#ef5350'>{_html(warning)}</span>" if warning else ""))

    def _reference_for_zone(self, zone: str) -> None:
        """Avant un contrôle : comparer à l'empreinte de CETTE zone.

        Une référence choisie à la main pour cette zone (hors site, mission précédente) est
        gardée ; une référence choisie pour une autre zone est remplacée par l'empreinte de
        la zone, ou retirée si la zone n'en a pas encore.
        """
        key = zone.strip().lower()
        if self.sweep.reference is not None and self._reference_zone == key:
            return
        ref = self.mission.reference_for(zone) if self.mission is not None else None
        if ref is not None:
            self._load_reference_file(self.mission.path(ref.donnees), zone)
        elif self.sweep.reference is not None:
            self.sweep.set_reference(None)
            self._reference_survey = None
            self._reference_zone = None
            self.ref_label.setText(f"Pas d'empreinte de référence pour « {zone} » : comparaison retirée. "
                                   "Faites d'abord une empreinte de référence de cette zone.")

    def _load_reference_file(self, path: Optional[Path], zone: Optional[str] = None) -> bool:
        if path is None:
            return False
        try:
            self.sweep.set_reference(path)
        except (OSError, ValueError) as exc:
            self.ref_label.setText(f"Référence illisible : {exc}")
            return False
        zone = zone if zone is not None else self.zone_box.currentText()
        self._reference_zone = zone.strip().lower() or None
        self._reference_survey = self._survey_of_file(Path(path))
        self.ref_label.setText(f"Comparaison ({_html(zone)}) avec : {_html(path.name)}")
        self._apply_antenna_correction()
        self._show_reference_warning()
        return True

    # -- profils d'antenne -------------------------------------------------------------------
    def _fill_antennas(self) -> None:
        current = self.antenna_box.currentText()
        names = list(ANTENNAS)
        for p in self.antennas.profiles:
            if p.name.strip().lower() not in (n.lower() for n in names):
                names.insert(len(names) - 1, p.name)
        self.antenna_box.blockSignals(True)
        self.antenna_box.clear()
        self.antenna_box.addItems(names)
        if current:
            self.antenna_box.setEditText(current)
        self.antenna_box.blockSignals(False)

    def show_antenna_profiles(self):
        from .antenna_dialog import AntennaDialog

        names = [self.antenna_box.itemText(i) for i in range(self.antenna_box.count())]
        dlg = AntennaDialog(self.antennas, names, lambda: self.mission, self._parent_widget)
        dlg.select(self.antenna_box.currentText())
        dlg.profiles_changed.connect(self._on_profiles_changed)
        dlg.setAttribute(QtCore.Qt.WA_DeleteOnClose)
        dlg.show()
        self._antenna_dialog = dlg
        return dlg

    def _on_profiles_changed(self) -> None:
        self._fill_antennas()
        self._apply_antenna_correction()
        self._show_reference_warning()

    def _survey_of_file(self, path: Path) -> Optional[Survey]:
        """Relevé (de cette mission ou d'une autre) dont ``path`` est le CSV de crête."""
        if path.parent.name != SURVEYS_DIR or not (path.parent.parent / STATE_NAME).is_file():
            return None
        folder = path.parent.parent
        try:
            same = self.mission is not None and folder.resolve() == self.mission.folder.resolve()
            mission = self.mission if same else Mission.open(folder)
        except (OSError, ValueError):
            return None
        return next((s for s in mission.surveys if s.donnees == path.name), None)

    def _antenna_corr(self):
        ref, s = self.sweep.reference_raw, self._reference_survey
        if ref is None or s is None or self.sweep.reference_name != s.donnees:
            return None
        a_ref = s.reglages.get("antenne", "")
        a_now = self._survey_start["antenna"] if self._survey_start else self.antenna_box.currentText().strip()
        return antenna_correction(ref.freqs, a_ref, survey_profile(s) or self.antennas.get(a_ref),
                                  a_now, self.antennas.get(a_now))

    def _apply_antenna_correction(self) -> None:
        corr = self._antenna_corr()
        self.sweep.set_reference_offsets(corr.offsets_db if corr is not None else None)
        if self.sweep.reference is not None:
            self._show_reference_warning()

    # -- contrôle précédent ------------------------------------------------------------------
    def previous_folder(self) -> Optional[Path]:
        return history.resolve_previous(self.mission) if self.mission is not None else None

    def _refresh_previous(self) -> None:
        folder = self.previous_folder()
        if folder is None:
            self.previous_label.setText("Pas de contrôle précédent trouvé pour ce client dans le même dossier "
                                        "« Missions ». « Choisir… » pour l'indiquer à la main.")
            return
        info = next((m for m in history.scan_missions(folder.parent) if m.folder == folder), None)
        label = info.label() if info is not None else folder.name
        how = "choisi à la main" if self.mission.previous else "trouvé automatiquement"
        self.previous_label.setText(f"Contrôle précédent ({how}) : {_html(label)}")

    def _on_client_edited(self) -> None:
        if self.mission is None:
            return
        text = self.client_edit.text().strip()
        if text != self.mission.client:
            self.mission.client = text
            self.mission.save()
            self._refresh_previous()

    def set_previous(self, folder: Optional[str | Path]) -> None:
        if folder is None:
            self.mission.previous = None
        else:
            folder = Path(folder)
            if folder.name == STATE_NAME:
                folder = folder.parent
            Mission.open(folder)  # vérifie que c'est bien une mission
            if folder.resolve() == self.mission.folder.resolve():
                raise ValueError("c'est la mission ouverte")
            same_root = folder.parent.resolve() == self.mission.folder.parent.resolve()
            self.mission.previous = folder.name if same_root else str(folder)
        self.mission.save()
        self._refresh_previous()

    def _ask_previous(self) -> None:
        if self.mission is None:
            return
        path, _ = QtWidgets.QFileDialog.getOpenFileName(self._parent_widget, "Contrôle précédent (mission.json)",
                                                        str(self.mission.folder.parent), "Mission (mission.json)")
        if not path:
            return
        try:
            self.set_previous(path)
        except ValueError as exc:
            QtWidgets.QMessageBox.warning(self._parent_widget, "Contrôle précédent", str(exc))

    def compare_previous(self, zones=None) -> Optional[history.HistoryReport]:
        folder = self.previous_folder()
        if folder is None:
            return None
        report = history.compare_missions(self.mission, folder, self.sweep.margin_db, self.antennas.get, zones)
        if zones is None:
            history.write_report(self.mission, report)
            self.history_report = report
        return report

    def _history_for_zone(self, zone: str) -> str:
        """Après un relevé : résumé de la comparaison de la pièce avec le contrôle précédent."""
        if self.mission is None or self.previous_folder() is None:
            return ""
        try:
            report = self.compare_previous([zone])
        except (OSError, ValueError) as exc:
            return f"Comparaison avec le contrôle précédent impossible : {exc}"
        return report.zone_summary(zone) if report is not None else ""

    def _on_history(self) -> None:
        if self.mission is None:
            return
        try:
            report = self.compare_previous()
        except (OSError, ValueError) as exc:
            QtWidgets.QMessageBox.warning(self._parent_widget, "Contrôle précédent", f"Comparaison impossible : {exc}")
            return
        if report is None:
            QtWidgets.QMessageBox.information(self._parent_widget, "Contrôle précédent",
                                              "Aucun contrôle précédent trouvé pour ce client. Vérifiez « Client / site » "
                                              "ou indiquez le dossier avec « Choisir… ».")
            return
        from .history_dialog import HistoryDialog

        dlg = HistoryDialog(report, self.mission.folder / history.REPORT_NAME, self._parent_widget)
        dlg.setAttribute(QtCore.Qt.WA_DeleteOnClose)
        dlg.show()
        self._history_dialog = dlg

    def _on_previous_reference(self) -> None:
        folder = self.previous_folder()
        zone = self.zone_box.currentText().strip()
        if folder is None or not zone:
            self.ref_label.setText("Pas de contrôle précédent, ou pas de zone choisie.")
            return
        try:
            path = history.previous_reference(self.mission, folder, zone)
        except (OSError, ValueError) as exc:
            self.ref_label.setText(f"Contrôle précédent illisible : {_html(str(exc))}")
            return
        if path is None:
            self.ref_label.setText(f"Pas de relevé de « {_html(zone)} » dans le contrôle précédent.")
            return
        self._load_reference_file(path, zone)

    def _on_zone_reference(self) -> None:
        if self.mission is None:
            return
        zone = self.zone_box.currentText().strip()
        ref = self.mission.reference_for(zone)
        if ref is None:
            self.ref_label.setText(f"Pas encore d'empreinte de référence pour « {zone} » dans cette mission. "
                                   "Faites d'abord un relevé de type « Empreinte de référence » dans cette zone "
                                   "(Démarrer le relevé, puis Terminer).")
            return
        self._load_reference_file(self.mission.path(ref.donnees))

    def _on_other_reference(self) -> None:
        start = str(self.mission.folder.parent) if self.mission else ""
        path, _ = QtWidgets.QFileDialog.getOpenFileName(self._parent_widget, "Relevé de référence", start,
                                                        "CSV hackrf_sweep (*.csv);;Tous les fichiers (*)")
        if path:
            self._load_reference_file(Path(path))

    def _on_use_as_reference(self) -> None:
        s = self._selected_survey()
        if s is not None and s.donnees:
            self._load_reference_file(self.mission.path(s.donnees))

    # -- liste blanche ---------------------------------------------------------------------
    def add_whitelist(self, freq_hz: float, width_hz: float, label: str) -> WhitelistEntry:
        bw = self.sweep.source.plan.bin_width if self.sweep.source is not None and self.sweep.source.plan else 0.0
        entry = WhitelistEntry(freq_hz, whitelist_tolerance(width_hz, bw), label.strip())
        self.mission.whitelist.append(entry)
        self.mission.save()
        self._refresh_whitelist()
        self.sweep._update_table()
        return entry

    def _ask_whitelist_add(self) -> None:
        sel = self.sweep.selected_signal()
        if sel is None:
            QtWidgets.QMessageBox.information(self._parent_widget, "Liste blanche",
                                              "Sélectionnez d'abord un signal dans la liste du balayage.")
            return
        label, ok = QtWidgets.QInputDialog.getText(
            self._parent_widget, "Liste blanche", _fr(f"Émetteur légitime à {sel[0] / 1e6:.3f} MHz :"),
            text="Box Wi-Fi du client")
        if ok:
            self.add_whitelist(sel[0], sel[1], label)

    def _on_whitelist_remove(self) -> None:
        item = self.whitelist_list.currentItem()
        if item is None or self.mission is None:
            return
        entry = item.data(QtCore.Qt.UserRole)
        self.mission.whitelist[:] = [e for e in self.mission.whitelist if e is not entry]
        self.mission.save()
        self._refresh_whitelist()
        self.sweep._update_table()

    def import_whitelist(self, other_folder: str | Path) -> int:
        other = Mission.open(other_folder)
        known = {(round(e.freq_hz), round(e.tolerance_hz)) for e in self.mission.whitelist}
        added = [e for e in other.whitelist if (round(e.freq_hz), round(e.tolerance_hz)) not in known]
        self.mission.whitelist.extend(added)
        self.mission.save()
        self._refresh_whitelist()
        self.sweep._update_table()
        return len(added)

    def _ask_whitelist_import(self) -> None:
        path, _ = QtWidgets.QFileDialog.getOpenFileName(self._parent_widget, "Mission précédente (mission.json)",
                                                        str(self.mission.folder.parent), "Mission (mission.json)")
        if not path:
            return
        try:
            n = self.import_whitelist(Path(path).parent)
        except ValueError as exc:
            QtWidgets.QMessageBox.warning(self._parent_widget, "Liste blanche", str(exc))
            return
        self.ref_label.setText(f"{n} émetteur(s) ajouté(s) à la liste blanche.")

    # -- appareils Wi-Fi / Bluetooth ------------------------------------------------------------
    def import_devices(self, path: str | Path, zone: str, clock_offset_s: float = 0.0) -> str:
        """Importe un fichier de vos outils ; renvoie le compte rendu affiché."""
        record, result = self.mission.import_devices(path, zone, clock_offset_s)
        self._refresh_mission()
        n = len({(o.mac, o.techno) for o in result.observations})
        text = (f"{record.fichier} ({record.source}) importé pour « {record.zone} » : "
                f"{n} appareil(s), {len(result.observations)} observation(s).")
        if result.notes:
            text += " " + " ".join(result.notes)
        self._import_note = text
        self._refresh_devices()
        return text

    def _current_zone_phone_free(self) -> bool:
        m = self.mission
        zone = self.zone_box.currentText().strip() if hasattr(self, "zone_box") else ""
        return bool(m is not None and zone and m.phone_free_since(zone))

    def _inventory_text(self) -> str:
        inv = self.mission.inventory if self.mission is not None else None
        if inv is None or not inv.observations:
            return ("Aucun fichier importé. Importez le JSON Recon du Pineapple, le pcap du Coconut, le CSV "
                    "WiGLE ou le journal Kismet de chaque zone, puis sélectionnez un relevé pour voir les appareils présents.")
        devices = inv.devices()
        counts: dict[str, int] = {}
        private = 0
        for d in devices:
            counts[d.techno] = counts.get(d.techno, 0) + 1
            _vendor, kind = d.vendor_and_kind
            private += "aléatoire" in kind or "privée" in kind
        parts = ", ".join(f"{v} {TECHNO_LABELS[k]}" for k, v in sorted(counts.items()))
        text = (f"Inventaire : {len(devices)} appareil(s) ({_html(parts)}), dont {private} à adresse privée "
                f"ou aléatoire probable, {len(inv.imports)} fichier(s) importé(s).")
        pistes: dict[str, int] = {}
        for d in devices:
            p = d.piste
            if p is not None:
                pistes[p.kind] = pistes.get(p.kind, 0) + 1
        if pistes:
            text += (" <b>Pistes (indicatif) : " + ", ".join(f"{n} {k}(s)" for k, n in sorted(pistes.items())) +
                     "</b>, voir la colonne « Piste » de l'inventaire complet.")
        return text

    def _refresh_devices(self) -> None:
        self.dev_list.clear()
        self.dev_wl_list.clear()
        m = self.mission
        if m is None:
            return
        for e in m.device_whitelist:
            item = QtWidgets.QListWidgetItem(e.describe())
            item.setData(QtCore.Qt.UserRole, e)
            self.dev_wl_list.addItem(item)
        summary = self._inventory_text()
        if self._import_note:
            summary += "<br>" + _html(self._import_note)
        self.dev_summary.setText(summary)
        survey = self._selected_survey()
        if survey is None:
            return
        devices = m.devices_for_survey(survey)
        def strongest(status: str) -> Optional[dict]:
            sigs = [s for s in survey.signaux if s["statut"] == status]
            return max(sigs, key=lambda s: s.get("niveau") if s.get("niveau") is not None else -999) if sigs else None

        ref = strongest("SUSPECT")
        what = "nouveau"
        if ref is None:
            ref, what = strongest("INCONNU"), "non identifié"
        ref_hz = ref["frequenceHz"] if ref else None
        ranked = m.inventory.ranked(ref_hz, devices) if ref_hz else [("", d) for d in devices]
        if ref_hz and ranked:
            head = QtWidgets.QListWidgetItem(_fr(f"Comparés au signal {what} le plus fort : {ref_hz / 1e6:.3f} MHz"))
            head.setFlags(QtCore.Qt.NoItemFlags)
            self.dev_list.addItem(head)
        if not ranked:
            item = QtWidgets.QListWidgetItem("Aucun appareil importé pour cette zone pendant ce relevé.")
            item.setFlags(QtCore.Qt.NoItemFlags)
            self.dev_list.addItem(item)
            return
        for rel, d in ranked:
            text = d.summary()
            if d.best_rssi is not None:
                text += f", {d.best_rssi} dBm"
            text += f" · vu {local_time(d.last)[11:]}"
            if rel:
                text = f"[{rel}] {text}"
            item = QtWidgets.QListWidgetItem(text)
            item.setData(QtCore.Qt.UserRole, d)
            if rel:
                item.setForeground(QtGui.QColor("#ef5350"))
            self.dev_list.addItem(item)

    def _on_window(self, minutes: float) -> None:
        if self.mission is None:
            return
        self.mission.window_s = minutes * 60
        self.mission.save()
        self.mission.write_summary()
        self._refresh_devices()

    def add_device_whitelist(self, text: str, label: str) -> DeviceWhitelistEntry:
        entry = DeviceWhitelistEntry.parse(text, label)
        self.mission.add_device_whitelist(entry)
        self._refresh_devices()
        return entry

    def _ask_device_whitelist_selected(self) -> None:
        item = self.dev_list.currentItem()
        device = item.data(QtCore.Qt.UserRole) if item is not None else None
        if device is None:
            QtWidgets.QMessageBox.information(self._parent_widget, "Liste blanche",
                                              "Sélectionnez d'abord un appareil dans la liste.")
            return
        _vendor, kind = device.vendor_and_kind
        hint = ""
        if ("aléatoire" in kind or "privée" in kind) and device.names:
            hint = ("\n\nCette adresse change souvent : mieux vaut retenir le nom "
                    f"« {device.names[0]} » (bouton « MAC ou nom… »).")
        label, ok = QtWidgets.QInputDialog.getText(self._parent_widget, "Liste blanche",
                                                   f"Appareil légitime {device.mac} :{hint}", text="Box du client")
        if ok:
            self.add_device_whitelist(device.mac, label)

    def _ask_device_whitelist_manual(self) -> None:
        text, ok = QtWidgets.QInputDialog.getText(self._parent_widget, "Liste blanche",
                                                  "Adresse MAC (AA:BB:CC:DD:EE:FF) ou nom exact (SSID, nom BLE) :")
        if not ok or not text.strip():
            return
        label, ok = QtWidgets.QInputDialog.getText(self._parent_widget, "Liste blanche", "Libellé :",
                                                   text="Appareil du client")
        if ok:
            try:
                self.add_device_whitelist(text, label)
            except ValueError as exc:
                QtWidgets.QMessageBox.warning(self._parent_widget, "Liste blanche", str(exc))

    def _on_device_whitelist_remove(self) -> None:
        item = self.dev_wl_list.currentItem()
        if item is None or self.mission is None:
            return
        self.mission.remove_device_whitelist(item.data(QtCore.Qt.UserRole))
        self._refresh_devices()

    def _on_open_inventory(self) -> None:
        if self.mission is None:
            return
        path = self.mission.write_inventory()
        if path is None:
            QtWidgets.QMessageBox.information(self._parent_widget, "Inventaire", "Aucun fichier importé pour l'instant.")
            return
        self._open_path(path)

    def pineapple_dialog(self, client_factory=None):
        from .pineapple_dialog import PineappleDialog

        kwargs = {"client_factory": client_factory} if client_factory is not None else {}
        return PineappleDialog(self._parent_widget, self.mission.zones, self.zone_box.currentText(),
                               self.import_devices, settings=self._settings, **kwargs)

    def _open_pineapple(self) -> None:
        if self.mission is None:
            return
        self.pineapple_dialog().exec()

    def kismet_dialog(self, client_factory=None):
        from .kismet_dialog import KismetDialog

        kwargs = {"client_factory": client_factory} if client_factory is not None else {}
        return KismetDialog(self._parent_widget, self.mission.zones, self.zone_box.currentText(),
                            self.import_devices, settings=self._settings, **kwargs)

    def _open_kismet(self) -> None:
        if self.mission is None:
            return
        self.kismet_dialog().exec()

    def coconut_dialog(self, capture_factory=None):
        from .coconut_dialog import CoconutDialog

        kwargs = {"capture_factory": capture_factory} if capture_factory is not None else {}
        return CoconutDialog(self._parent_widget, self.mission.zones, self.zone_box.currentText(),
                             self.mission.inventory.folder, self.import_devices, settings=self._settings, **kwargs)

    def _open_coconut(self) -> None:
        if self.mission is None:
            return
        self.coconut_dialog().exec()

    def m5stick_dialog(self, **kwargs):
        from .m5stick_dialog import M5StickDialog

        return M5StickDialog(self._parent_widget, self.mission.zones, self.zone_box.currentText(),
                             self.mission.inventory.folder, self.import_devices, settings=self._settings, **kwargs)

    def _open_m5stick(self) -> None:
        if self.mission is None:
            return
        dialog = self.m5stick_dialog()
        self._m5stick_live = dialog
        try:
            dialog.exec()
        finally:
            self._m5stick_live = None

    def live_observations(self) -> list:
        """Appareils vus en direct par le scanner M5StickC ou ESP32-C5 (avant leur import à l'arrêt)."""
        dialog = getattr(self, "_m5stick_live", None)
        rec = getattr(dialog, "receiver", None) if dialog is not None else None
        if rec is None:
            return []
        out = rec.observations()
        live = scanner_source(rec.materiel).removeprefix("Scanner ") + " en direct"
        for o in out:
            o.source = o.source or live
        return out

    NO_MISSION_TEXT = ("Ouvrez ou créez d'abord une mission : panneau « Mission OSE » à droite, boutons "
                       "« Nouvelle mission… » ou « Ouvrir une mission… ».")

    def open_hardware(self, kind: str) -> bool:
        """Menu « Matériel » : ouvre l'outil demandé, ou explique qu'il faut une mission ouverte."""
        if self.mission is None:
            QtWidgets.QMessageBox.information(self._parent_widget, "Matériel", self.NO_MISSION_TEXT)
            return False
        {"pineapple": self._open_pineapple, "kismet": self._open_kismet, "coconut": self._open_coconut,
         "m5stick": self._open_m5stick, "fichier": self._ask_import_devices}[kind]()
        return True

    def _ask_import_devices(self) -> None:
        if self.mission is None:
            return
        path, _ = QtWidgets.QFileDialog.getOpenFileName(
            self._parent_widget, "Fichier de vos outils (Pineapple, Coconut, WiGLE, M5StickC, ESP32-C5, Kismet)",
            portable.start_dir(self._recall("mission/last_devices_dir", "")),
            "Fichiers Wi-Fi / Bluetooth (*.json *.pcap *.cap *.csv *.jsonl *.kismet *.ekjson);;Tous les fichiers (*)")
        if not path:
            return
        self._remember("mission/last_devices_dir", str(Path(path).parent))
        dialog = QtWidgets.QDialog(self._parent_widget)
        dialog.setWindowTitle("Importer des appareils")
        form = QtWidgets.QFormLayout(dialog)
        info = QtWidgets.QLabel(f"<b>{_html(Path(path).name)}</b><br>Indiquez la pièce où ce fichier a été "
                                "enregistré, et l'écart d'horloge de l'outil s'il n'est pas à l'heure du PC.")
        info.setWordWrap(True)
        form.addRow(info)
        zone = QtWidgets.QComboBox()
        zone.setEditable(True)
        zone.addItems(self.mission.zones)
        zone.setEditText(self.zone_box.currentText())
        form.addRow("Zone", zone)
        offset = QtWidgets.QSpinBox()
        offset.setRange(-86400, 86400)
        offset.setSuffix(" s")
        offset.setValue(int(float(self._recall("mission/last_devices_offset", "0"))))
        offset.setToolTip("Positif si l'horloge de l'outil AVANCE sur celle du PC (ex. 3600 pour une heure d'avance).")
        form.addRow("L'outil avance de", offset)
        buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        form.addRow(buttons)
        if dialog.exec() != QtWidgets.QDialog.Accepted:
            return
        self._remember("mission/last_devices_offset", str(offset.value()))
        try:
            self.import_devices(path, zone.currentText(), offset.value())
        except (InventoryFileError, OSError, ValueError) as exc:
            QtWidgets.QMessageBox.warning(self._parent_widget, "Import", f"Import impossible : {exc}")

    # -- relevés et export --------------------------------------------------------------------
    def _selected_survey(self) -> Optional[Survey]:
        item = self.survey_list.currentItem()
        if item is None or self.mission is None:
            return None
        name = item.data(QtCore.Qt.UserRole)
        return next((s for s in self.mission.surveys if s.name == name), None)

    def _on_open_image(self) -> None:
        s = self._selected_survey()
        if s is not None:
            self._open_path(self.mission.path(s.image))

    def export(self) -> list[Path]:
        if self.mission is None:
            raise ValueError("aucune mission ouverte")
        include = self.export_detections.isChecked()
        if edition.with_intelliris():
            return self.mission.export(software_version=__version__, device=self._device_info(),
                                       include_detections=include)
        folders = self.mission.export(software_version=__version__, device=self._device_info(),
                                      include_detections=include, prefix="export-resultats")
        summary = self.mission.write_summary()
        for folder in folders:
            shutil.copy2(summary, folder / summary.name)
        return folders

    def _on_export(self) -> None:
        if self.recording:
            QtWidgets.QMessageBox.information(self._parent_widget, "Export", "Terminez d'abord le relevé en cours.")
            return
        try:
            folders = self.export()
        except (OSError, ValueError) as exc:
            QtWidgets.QMessageBox.warning(self._parent_widget, "Export", f"Export impossible : {exc}")
            return
        names = ", ".join(f.name for f in folders)
        try:
            manifest = json.loads((folders[0] / MANIFEST_NAME).read_text(encoding="utf-8"))
            count = len(manifest.get("detections", []))
        except (OSError, ValueError):
            count = 0
        if edition.with_intelliris():
            extra = f" Il contient {count} détection(s) Wi-Fi, Bluetooth ou Sub-GHz (format v2)." if count else ""
            self.export_label.setText(f"Paquet prêt : {names}.{extra} Dans Intelliris, « Importer des relevés », puis "
                                      "sélectionnez tous les fichiers de ce dossier.")
        else:
            extra = f", {count} détection(s) Wi-Fi, Bluetooth ou Sub-GHz" if count else ""
            self.export_label.setText(f"Résultats exportés : {names} (images PNG, CSV des relevés, "
                                      f"synthese-signaux.csv, manifeste avec empreintes SHA-256{extra}).")
        self._open_path(folders[0])

    # -- dialogues ------------------------------------------------------------------------------
    def _parent_dir(self, title: str) -> str:
        start = portable.start_dir(self._recall("mission/last_dir", ""))
        return QtWidgets.QFileDialog.getExistingDirectory(self._parent_widget, title, start)

    def _ask_new_from_sheet(self) -> None:
        sheet, _ = QtWidgets.QFileDialog.getOpenFileName(self._parent_widget, "Fiche de mission Intelliris",
                                                         portable.start_dir(self._recall("mission/last_sheet_dir", "")),
                                                         "Fiche de mission (*.json)")
        if not sheet:
            return
        self._remember("mission/last_sheet_dir", str(Path(sheet).parent))
        parent = self._parent_dir("Où créer le dossier de la mission (clé chiffrée) ?")
        if not parent:
            return
        try:
            self.new_from_sheet(sheet, parent)
        except (MissionFileError, OSError, ValueError) as exc:
            QtWidgets.QMessageBox.warning(self._parent_widget, "Mission", str(exc))

    def _ask_new_plain(self) -> None:
        name, ok = QtWidgets.QInputDialog.getText(self._parent_widget, "Nouvelle mission", "Nom de la mission :")
        if not ok or not name.strip():
            return
        parent = self._parent_dir("Où créer le dossier de la mission (clé chiffrée) ?")
        if not parent:
            return
        try:
            self.new_plain(name, parent)
        except (OSError, ValueError) as exc:
            QtWidgets.QMessageBox.warning(self._parent_widget, "Mission", str(exc))

    def _ask_open(self) -> None:
        path, _ = QtWidgets.QFileDialog.getOpenFileName(self._parent_widget, "Ouvrir une mission (mission.json)",
                                                        portable.start_dir(self._recall("mission/last_dir", "")),
                                                        "Mission (mission.json)")
        if not path:
            return
        try:
            self.open_mission(Path(path).parent)
        except (OSError, ValueError) as exc:
            QtWidgets.QMessageBox.warning(self._parent_widget, "Mission", str(exc))

    @staticmethod
    def _open_path(path: Optional[Path]) -> None:
        if path is not None:
            QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(str(path)))

    def _remember(self, key: str, value: str) -> None:
        if self._settings is not None:
            self._settings.setValue(key, value)

    def _recall(self, key: str, default: str) -> str:
        return str(self._settings.value(key, default)) if self._settings is not None else default

    # -- réglages persistants -------------------------------------------------------------------
    def load_settings(self, s: QtCore.QSettings) -> None:
        antenna = s.value("mission/antenna", "")
        if antenna:
            self.antenna_box.setCurrentText(str(antenna))
        self.margin_spin.setValue(float(s.value("mission/margin_db", self.sweep.margin_db)))

    def save_settings(self, s: QtCore.QSettings) -> None:
        s.setValue("mission/antenna", self.antenna_box.currentText())
        s.setValue("mission/margin_db", self.margin_spin.value())

    def shutdown(self) -> None:
        if self.recording:
            self.finish_survey()


def _section(title: str) -> QtWidgets.QLabel:
    label = QtWidgets.QLabel(f"<b>{title}</b>")
    label.setContentsMargins(0, 8, 0, 0)
    return label


def _fr(text: str) -> str:
    return text.replace(".", ",")


def _html(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

