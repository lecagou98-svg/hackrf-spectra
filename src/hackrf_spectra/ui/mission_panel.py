"""Panneau « Mission OSE » : relevés par zone, liste blanche, comparaison, export Intelliris.

Déroulé conseillé (méthode OSE) : ouvrir la fiche de mission, puis pour chaque
pièce une empreinte de référence, les balayages de contrôle comparés à cette
référence, et un balayage final ; enfin, exporter le paquet pour Intelliris.

Les relevés se font en mode balayage. Arrêter la réception termine le relevé en
cours (ce qui a été reçu est enregistré).
"""

from __future__ import annotations

import datetime as _dt
import time
from pathlib import Path
from typing import Callable, Optional

from PySide6 import QtCore, QtGui, QtWidgets

from .. import __version__
from ..mission.compare import WhitelistEntry, whitelist_tolerance
from ..mission.intelliris import MAX_SIGNALS, SURVEY_TYPES, MissionFileError, read_mission_sheet
from ..mission.model import Mission, Survey, gains_text, iso_now
from ..mission.recorder import SurveyRecorder
from ..mission.report import render_survey_png
from .sweep_panel import SweepPanel

# Antennes du matériel OSE (guide TSCM H4M) ; la liste reste modifiable.
ANTENNAS = ("Télescopique 40 MHz–6 GHz", "Lame 2,4/5/5,8 GHz", "700–2700 MHz", "GSM/3G/4G", "Autre")
EXTERNAL_AMP_DB = 20


class MissionPanel(QtCore.QObject):
    survey_finished = QtCore.Signal(object)

    def __init__(self, sweep: SweepPanel, parent: Optional[QtWidgets.QWidget] = None,
                 can_record: Callable[[], str] = lambda: "",
                 device_info: Callable[[], Optional[dict]] = lambda: None,
                 settings: Optional[QtCore.QSettings] = None):
        super().__init__(parent)
        self.sweep = sweep
        self._parent_widget = parent
        self._can_record = can_record
        self._device_info = device_info
        self._settings = settings
        self.mission: Optional[Mission] = None
        self.recorder: Optional[SurveyRecorder] = None
        self._survey_start: Optional[dict] = None
        # Zone pour laquelle la référence affichée a été choisie (None : aucune / inconnue).
        self._reference_zone: Optional[str] = None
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
        for b in (self.new_sheet_button, self.new_plain_button):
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
        self.antenna_box.addItems(ANTENNAS)
        form.addRow("Antenne", self.antenna_box)
        self.ext_amp_check = QtWidgets.QCheckBox(f"Ampli externe {EXTERNAL_AMP_DB} dB branché")
        self.ext_amp_check.setToolTip("Noté dans le relevé et dans le nom des fichiers (-E20). "
                                      "L'ampli interne du HackRF se règle dans « Gains ».")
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
        self.export_button = QtWidgets.QPushButton("Exporter le paquet pour Intelliris")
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
        self.sweep.whitelist = mission.whitelist
        self._remember("mission/last_dir", str(mission.folder.parent))
        self._refresh_mission()
        self.sweep._update_table()
        return mission

    def _refresh_mission(self) -> None:
        m = self.mission
        has = m is not None
        for w in (self.folder_button, self.wl_add, self.wl_remove, self.wl_import, self.use_as_ref,
                  self.open_image, self.export_button, self.zone_ref_button):
            w.setEnabled(has)
        if not has:
            self.mission_label.setText("Aucune mission ouverte. Les relevés sont rangés dans le dossier de la mission.")
            self.whitelist_list.clear()
            self.survey_list.clear()
            return
        lines = [f"<b>{_html(m.name)}</b>"]
        if m.sheet is not None:
            lines.append(f"Dossier Intelliris {_html(m.sheet.dossier)}" + (f", {_html(m.sheet.lieu)}" if m.sheet.lieu else ""))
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
        ext = EXTERNAL_AMP_DB if self.ext_amp_check.isChecked() else 0
        antenna = self.antenna_box.currentText().strip() or "antenne"
        now = _dt.datetime.now()
        name = self.mission.base_name(zone, antenna, gains_text(gains.lna_db, gains.vga_db, gains.amp, ext),
                                      survey_type, now)
        if survey_type != "REFERENCE":
            self._reference_for_zone(zone)
        self._show_reference_warning()
        self.sweep.clear_signals()
        self.sweep.keep_signals = True
        self.recorder = SurveyRecorder(self.mission.surveys_dir / f"{name}_brut.csv", src.plan)
        self.sweep.add_sink(self.recorder.write_segments)
        self._survey_start = {"name": name, "zone": zone, "type": survey_type, "antenna": antenna,
                              "ext": ext, "gains": gains, "t0": time.time(), "note": self.note_edit.text().strip()}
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
                        reference=self.sweep.reference_name)
        ref = self.sweep.reference
        ext_txt = f", ampli externe {start['ext']} dB" if start["ext"] else ""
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
        self.survey_status.setText(f"Relevé enregistré : {png_name}, {len(signals)} signal(aux), "
                                   f"dont {survey.suspects} nouveau(x).")
        self.survey_finished.emit(survey)
        return survey

    def _survey_signals(self, fmin: float, fmax: float) -> list[dict]:
        out = []
        for s in self.sweep.tracker.signals:
            if not fmin <= s.freq_hz <= fmax:
                continue
            status, comment = self.sweep.signal_status(s.freq_hz, s.max_db, s.width_hz)
            extra = f"vu {s.hits} fois, largeur {s.width_hz / 1e3:.0f} kHz"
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
        if ref is None or src is None or src.plan is None:
            return ""
        problems = []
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
        if not problems:
            return ""
        return "Comparaison faussée : " + " ; ".join(problems) + ". Reprenez les mêmes réglages que la référence."

    def _show_reference_warning(self) -> None:
        warning = self.reference_warning()
        base = self.ref_label.text().split("<br>")[0]
        self.ref_label.setText(base + (f"<br><span style='color:#ef5350'>{_html(warning)}</span>" if warning else ""))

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
        self.ref_label.setText(f"Comparaison ({_html(zone)}) avec : {_html(path.name)}")
        self._show_reference_warning()
        return True

    def _on_zone_reference(self) -> None:
        if self.mission is None:
            return
        zone = self.zone_box.currentText().strip()
        ref = self.mission.reference_for(zone)
        if ref is None:
            self.ref_label.setText(f"Pas encore d'empreinte de référence pour « {zone} ».")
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
        return self.mission.export(software_version=__version__, device=self._device_info())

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
        self.export_label.setText(f"Paquet prêt : {names}. Dans Intelliris, « Importer des relevés », puis "
                                  "sélectionnez tous les fichiers de ce dossier.")
        self._open_path(folders[0])

    # -- dialogues ------------------------------------------------------------------------------
    def _parent_dir(self, title: str) -> str:
        start = self._recall("mission/last_dir", str(Path.home()))
        return QtWidgets.QFileDialog.getExistingDirectory(self._parent_widget, title, start)

    def _ask_new_from_sheet(self) -> None:
        sheet, _ = QtWidgets.QFileDialog.getOpenFileName(self._parent_widget, "Fiche de mission Intelliris",
                                                         self._recall("mission/last_sheet_dir", str(Path.home())),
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
                                                        self._recall("mission/last_dir", str(Path.home())),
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

