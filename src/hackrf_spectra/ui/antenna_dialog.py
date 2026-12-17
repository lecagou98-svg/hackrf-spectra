"""Fenêtre « Profils d'antenne » : gain de chaque antenne par bande, saisie à la main ou par étalonnage."""

from __future__ import annotations

from typing import Callable, Optional

from PySide6 import QtCore, QtWidgets

from ..io.sweep_csv import read_sweep_csv
from ..mission.antennas import AntennaProfile, AntennaStore, bands_text, calibrate, merge_bands, parse_bands, survey_profile
from ..mission.intelliris import SURVEY_TYPES

HELP = (
    "Une bande par ligne, en MHz : « début-fin gain », par exemple « 2400-2500 3 ». "
    "Gains en dBi du constructeur, ou relatifs à une antenne de référence qui vaut 0 dB : "
    "une seule convention pour tous les profils, car seule la différence entre deux antennes sert."
)
CALIB_HELP = (
    "Étalonnage : faites deux relevés l'un après l'autre, au même endroit, avec les mêmes réglages, "
    "l'un avec l'antenne de référence, l'autre avec l'antenne à étalonner (balayage large, émetteurs "
    "stables : FM, TV, relais GSM, box). Le logiciel calcule l'écart médian par bande de 100 MHz, sur les "
    "cases nettement au-dessus du bruit. Précision : quelques dB."
)


class AntennaDialog(QtWidgets.QDialog):
    profiles_changed = QtCore.Signal()

    def __init__(self, store: AntennaStore, names: list[str], mission_getter: Callable[[], object] = lambda: None,
                 parent: Optional[QtWidgets.QWidget] = None):
        super().__init__(parent)
        self.setWindowTitle("Profils d'antenne")
        self.resize(760, 560)
        self.store = store
        self._names = names
        self._mission = mission_getter
        self._calibration = []

        lay = QtWidgets.QHBoxLayout(self)
        left = QtWidgets.QVBoxLayout()
        self.list = QtWidgets.QListWidget()
        left.addWidget(QtWidgets.QLabel("Profils enregistrés"))
        left.addWidget(self.list, 1)
        self.delete_button = QtWidgets.QPushButton("Supprimer")
        left.addWidget(self.delete_button)
        lay.addLayout(left, 1)

        right = QtWidgets.QFormLayout()
        self.name_box = QtWidgets.QComboBox()
        self.name_box.setEditable(True)
        self.name_box.addItems(names)
        right.addRow("Antenne", self.name_box)
        help_label = QtWidgets.QLabel(HELP)
        help_label.setWordWrap(True)
        right.addRow(help_label)
        self.bands_edit = QtWidgets.QPlainTextEdit()
        self.bands_edit.setPlaceholderText("700-960 2\n1700-2200 3\n2400-2500 2")
        right.addRow("Bandes", self.bands_edit)
        self.note_edit = QtWidgets.QLineEdit()
        self.note_edit.setPlaceholderText("Source des gains (fiche constructeur, étalonnage du …)")
        right.addRow("Note", self.note_edit)
        self.save_button = QtWidgets.QPushButton("Enregistrer le profil")
        right.addRow(self.save_button)

        calib_label = QtWidgets.QLabel(CALIB_HELP)
        calib_label.setWordWrap(True)
        right.addRow(_section("Étalonnage à partir de deux relevés de la mission"))
        right.addRow(calib_label)
        self.ref_survey = QtWidgets.QComboBox()
        self.other_survey = QtWidgets.QComboBox()
        right.addRow("Antenne de référence", self.ref_survey)
        right.addRow("Antenne à étalonner", self.other_survey)
        self.calib_button = QtWidgets.QPushButton("Calculer les gains")
        right.addRow(self.calib_button)
        self.calib_result = QtWidgets.QLabel()
        self.calib_result.setWordWrap(True)
        self.calib_result.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
        right.addRow(self.calib_result)
        self.calib_apply = QtWidgets.QPushButton("Ajouter ces bandes au profil affiché")
        self.calib_apply.setEnabled(False)
        right.addRow(self.calib_apply)
        self.status = QtWidgets.QLabel()
        self.status.setWordWrap(True)
        right.addRow(self.status)
        lay.addLayout(right, 2)

        self.list.currentItemChanged.connect(lambda *_: self._show_selected())
        self.delete_button.clicked.connect(self._on_delete)
        self.save_button.clicked.connect(self._on_save)
        self.calib_button.clicked.connect(self._on_calibrate)
        self.calib_apply.clicked.connect(self._on_apply_calibration)
        self.refresh()

    # -- liste --------------------------------------------------------------------------------
    def refresh(self) -> None:
        current = self.name_box.currentText()
        self.list.clear()
        for p in self.store.profiles:
            item = QtWidgets.QListWidgetItem(p.name)
            item.setToolTip(p.describe())
            self.list.addItem(item)
        self.ref_survey.clear()
        self.other_survey.clear()
        mission = self._mission()
        for s in (mission.surveys if mission is not None else []):
            if not s.donnees:
                continue
            text = f"{s.debut[11:16]} · {s.zone} · {SURVEY_TYPES.get(s.type, s.type)} · {s.reglages.get('antenne', '?')}"
            self.ref_survey.addItem(text, s.name)
            self.other_survey.addItem(text, s.name)
        if self.other_survey.count() > 1:
            self.other_survey.setCurrentIndex(self.other_survey.count() - 1)
            self.ref_survey.setCurrentIndex(self.ref_survey.count() - 2)
        self.calib_button.setEnabled(self.ref_survey.count() >= 2)
        if current:
            self.name_box.setEditText(current)

    def select(self, name: str) -> None:
        self.name_box.setEditText(name)
        p = self.store.get(name)
        self.bands_edit.setPlainText(bands_text(p) if p else "")
        self.note_edit.setText(p.note if p else "")
        items = self.list.findItems(p.name, QtCore.Qt.MatchExactly) if p else []
        if items:
            self.list.blockSignals(True)
            self.list.setCurrentItem(items[0])
            self.list.blockSignals(False)

    def _show_selected(self) -> None:
        item = self.list.currentItem()
        if item is not None:
            self.select(item.text())

    def save_profile(self, name: str, text: str, note: str = "") -> AntennaProfile:
        name = name.strip()
        if not name:
            raise ValueError("donnez le nom de l'antenne (le même que dans la liste « Antenne »)")
        profile = AntennaProfile(name, parse_bands(text), note.strip())
        self.store.put(profile)
        self.refresh()
        self.select(name)
        self.profiles_changed.emit()
        return profile

    def _on_save(self) -> None:
        try:
            p = self.save_profile(self.name_box.currentText(), self.bands_edit.toPlainText(), self.note_edit.text())
        except (ValueError, OSError) as exc:
            self.status.setText(f"Profil non enregistré : {exc}")
            return
        self.status.setText(f"Profil « {p.name} » enregistré : {p.describe()}.")

    def _on_delete(self) -> None:
        item = self.list.currentItem()
        if item is None:
            return
        self.store.remove(item.text())
        self.refresh()
        self.profiles_changed.emit()
        self.status.setText(f"Profil « {item.text()} » supprimé.")

    # -- étalonnage --------------------------------------------------------------------------
    def calibrate_surveys(self, ref_name: str, other_name: str):
        mission = self._mission()
        if mission is None:
            raise ValueError("ouvrez d'abord la mission qui contient les deux relevés")
        by_name = {s.name: s for s in mission.surveys}
        ref, other = by_name.get(ref_name), by_name.get(other_name)
        if ref is None or other is None or ref is other:
            raise ValueError("choisissez deux relevés différents")
        a_ref = ref.reglages.get("antenne", "")
        a_other = other.reglages.get("antenne", "")
        if a_ref.strip().lower() == a_other.strip().lower():
            raise ValueError(f"les deux relevés ont la même antenne (« {a_ref} »)")
        keys = ("gainLnaDb", "gainVgaDb", "ampliHackrf", "ampliExterneDb")
        if any(ref.reglages.get(k) != other.reglages.get(k) for k in keys):
            raise ValueError("les deux relevés n'ont pas les mêmes gains : refaites-les avec les mêmes réglages")
        r = read_sweep_csv(mission.path(ref.donnees))
        o = read_sweep_csv(mission.path(other.donnees))
        ref_profile = survey_profile(ref) or self.store.get(a_ref)
        gain = (lambda f: 0.0) if ref_profile is None else ref_profile.gain_at
        bands = calibrate(r.freqs, r.max_db, o.freqs, o.max_db, gain)
        return a_other, a_ref, ref_profile is not None, bands

    def _on_calibrate(self) -> None:
        try:
            name, ref_name, ref_known, bands = self.calibrate_surveys(self.ref_survey.currentData(),
                                                                      self.other_survey.currentData())
        except (ValueError, OSError) as exc:
            self.calib_result.setText(f"Étalonnage impossible : {exc}")
            self.calib_apply.setEnabled(False)
            return
        self._calibration = bands
        self.select(name)
        if not bands:
            self.calib_result.setText("Aucune bande exploitable : pas assez d'émetteurs nettement au-dessus du bruit "
                                      "dans les deux relevés. Balayez une plage plus large ou plus longtemps.")
            self.calib_apply.setEnabled(False)
            return
        base = (f"gains du profil « {ref_name} » + écart mesuré" if ref_known
                else f"relatifs à « {ref_name} » = 0 dB (pas de profil pour elle)")
        lines = [f"{b.min_hz / 1e6:.0f}–{b.max_hz / 1e6:.0f} MHz : {b.gain_db:+.1f} dB "
                 f"({b.bins} cases, dispersion {b.spread_db:.1f} dB)".replace(".", ",") for b in bands]
        self.calib_result.setText(f"« {name} », {base} :<br>" + "<br>".join(lines))
        self.calib_apply.setEnabled(True)

    def _on_apply_calibration(self) -> None:
        name = self.name_box.currentText().strip()
        existing = self.store.get(name)
        bands = merge_bands(existing.bands if existing else [], self._calibration)
        note = self.note_edit.text().strip() or "étalonnage par deux relevés"
        self.store.put(AntennaProfile(name, bands, note))
        self.refresh()
        self.select(name)
        self.profiles_changed.emit()
        self.calib_apply.setEnabled(False)
        self.status.setText(f"Profil « {name} » mis à jour avec {len(self._calibration)} bande(s) étalonnée(s).")


def _section(title: str) -> QtWidgets.QLabel:
    label = QtWidgets.QLabel(f"<b>{title}</b>")
    label.setContentsMargins(0, 8, 0, 0)
    return label
