"""Profils d'antenne, historique client (contrôle précédent) et liste de contrôle par pièce."""

import datetime as dt
import os

import numpy as np
import pytest

from hackrf_spectra.io.sweep_csv import format_line
from hackrf_spectra.mission import checklist as cl
from hackrf_spectra.mission import history
from hackrf_spectra.mission.antennas import (AntennaProfile, AntennaStore, GainBand, antenna_correction, calibrate,
                                             merge_bands, parse_bands)
from hackrf_spectra.mission.compare import WhitelistEntry
from hackrf_spectra.mission.model import Mission, Survey

SEG = 5e6
BW = 100e3


def _spectrum(start_mhz, stop_mhz, peaks, floor=-80.0, gain=None):
    """Niveaux par case (100 kHz) avec des raies {MHz: dB} ; ``gain(f_hz)`` ajouté partout."""
    freqs = np.arange(start_mhz * 1e6, stop_mhz * 1e6, BW) + BW / 2
    rng = np.random.default_rng(1)
    levels = floor + rng.normal(0, 0.5, freqs.size)
    for mhz, db in peaks.items():
        levels[np.argmin(abs(freqs - mhz * 1e6))] = db
    if gain is not None:
        levels = levels + np.array([gain(f) for f in freqs])
    return freqs, levels


def _write_csv(path, freqs, levels):
    n = int(SEG / BW)
    with open(path, "w", encoding="ascii") as f:
        for i in range(0, freqs.size, n):
            low = int(round(freqs[i] - BW / 2))
            f.write(format_line(1_765_000_000, low, BW, 4 * n, levels[i:i + n]))


def _add_survey(m, zone, type_, peaks, start=2400, stop=2500, antenna="Télescopique 40 MHz–6 GHz",
                gain=None, when="2026-06-12T10:00:00+02:00", profile=None, signals=None):
    name = f"{zone}_{type_}_{len(m.surveys)}"
    freqs, levels = _spectrum(start, stop, peaks, gain=gain)
    _write_csv(m.surveys_dir / f"{name}.csv", freqs, levels)
    g = gain or (lambda f: 0.0)
    sigs = signals if signals is not None else [
        {"frequenceHz": int(mhz * 1e6), "niveau": round(db + g(mhz * 1e6), 1), "statut": "INCONNU", "commentaire": ""}
        for mhz, db in peaks.items()]
    s = Survey(name=name, zone=zone, type=type_, debut=when, fin=when, frequenceMinHz=int(start * 1e6),
               frequenceMaxHz=int(stop * 1e6), resolutionHz=BW,
               reglages={"antenne": antenna, "gainLnaDb": 16, "gainVgaDb": 20, "ampliHackrf": False, "ampliExterneDb": 0},
               signaux=sigs, donnees=f"{name}.csv", profilAntenne=profile)
    m.add_survey(s)
    return s


# -- profils d'antenne ------------------------------------------------------------------------------
def test_parse_bands_and_gain():
    bands = parse_bands("# fiche constructeur\n2400-2500 3\n700–960 MHz : -2,5 dB\n\n1700-2200 +1")
    assert [(b.min_hz, b.max_hz, b.gain_db) for b in bands] == [(2400e6, 2500e6, 3.0), (700e6, 960e6, -2.5),
                                                                (1700e6, 2200e6, 1.0)]
    p = AntennaProfile("GSM", bands + [GainBand(2430e6, 2440e6, 5.0)])
    assert p.gain_at(2410e6) == 3.0
    assert p.gain_at(2435e6) == 5.0         # la bande la plus étroite l'emporte
    assert p.gain_at(5800e6) is None
    g = p.gains(np.array([2410e6, 2435e6, 5800e6]))
    assert g[0] == 3.0 and g[1] == 5.0 and np.isnan(g[2])
    with pytest.raises(ValueError, match="ligne 1"):
        parse_bands("2400 3")
    with pytest.raises(ValueError, match="invraisemblable"):
        parse_bands("2400-2500 90")


def test_store_roundtrip(tmp_path):
    store = AntennaStore(tmp_path / "p.json")
    store.put(AntennaProfile("Lame 2,4/5/5,8 GHz", [GainBand(2400e6, 2500e6, 4.0)], "fiche"))
    store.put(AntennaProfile("lame 2,4/5/5,8 ghz", [GainBand(2400e6, 2500e6, 5.0)]))   # même nom : remplacé
    again = AntennaStore(tmp_path / "p.json")
    assert len(again.profiles) == 1 and again.get("LAME 2,4/5/5,8 GHz").bands[0].gain_db == 5.0
    again.remove("Lame 2,4/5/5,8 GHz")
    assert AntennaStore(tmp_path / "p.json").profiles == []


def test_antenna_correction():
    freqs = np.array([2410e6, 5800e6])
    a = AntennaProfile("A", [GainBand(2400e6, 2500e6, 0.0)])
    b = AntennaProfile("B", [GainBand(2400e6, 2500e6, 8.0)])
    c = antenna_correction(freqs, "A", a, "B", b)
    assert c.offsets_db.tolist() == [8.0, 0.0] and c.corrected.tolist() == [True, False]
    assert "50 %" in c.note
    assert antenna_correction(freqs, "A", a, "a", None).note == ""          # même antenne
    missing = antenna_correction(freqs, "A", a, "B", None)
    assert not missing.corrected.any() and "pas de profil pour B" in missing.note


def test_calibrate_two_surveys():
    peaks = {2410: -30.0, 2420: -35.0, 2437: -25.0, 2462: -40.0, 2480: -32.0}
    f1, l1 = _spectrum(2400, 2600, {**peaks, 2550: -30, 2560: -28, 2570: -33})
    f2, l2 = _spectrum(2400, 2600, {**peaks, 2550: -30, 2560: -28, 2570: -33},
                       gain=lambda f: 6.0 if f < 2500e6 else -3.0)
    bands = calibrate(f1, l1, f2, l2)
    assert [(b.min_hz, b.max_hz) for b in bands] == [(2400e6, 2500e6), (2500e6, 2600e6)]
    # Le bruit est aussi décalé du gain : seules les raies comptent, l'écart médian donne le gain.
    assert bands[0].gain_db == pytest.approx(6.0, abs=0.5) and bands[1].gain_db == pytest.approx(-3.0, abs=0.5)
    # Référence avec profil connu : le gain de la référence s'ajoute.
    based = calibrate(f1, l1, f2, l2, lambda f: 2.0)
    assert based[0].gain_db == pytest.approx(8.0, abs=0.5)
    merged = merge_bands([GainBand(2400e6, 2500e6, 0.0), GainBand(700e6, 960e6, 1.0)], bands)
    assert [b.gain_db for b in merged][0] == 1.0 and len(merged) == 3


# -- historique client ------------------------------------------------------------------------------------
@pytest.fixture
def two_missions(tmp_path):
    prev = Mission.create(tmp_path, name="Société Dupont", today=dt.date(2026, 6, 12))
    prev.created = "2026-06-12T09:00:00+02:00"
    prev.whitelist.append(WhitelistEntry(2437e6, 2e6, "Box Wi-Fi du client"))
    prev.zones = ["Bureau", "Salle de réunion"]
    prev.save()
    _add_survey(prev, "Bureau", "REFERENCE", {2437: -30.0, 2460: -40.0, 2480: -35.0})
    _add_survey(prev, "Bureau", "FINAL", {2437: -30.0, 2460: -40.0, 2480: -35.0})
    other = Mission.create(tmp_path, name="Autre client", today=dt.date(2026, 9, 1))
    other.created = "2026-09-01T09:00:00+02:00"
    other.save()
    _add_survey(other, "Bureau", "REFERENCE", {2437: -30.0})
    cur = Mission.create(tmp_path, name="société dupont", today=dt.date(2026, 12, 16))
    return prev, cur


def test_find_previous_same_client(two_missions):
    prev, cur = two_missions
    assert cur.client == "société dupont"
    assert history.find_previous(cur) == prev.folder
    cur.client = "Inconnu"
    assert history.find_previous(cur) is None
    cur.previous = prev.folder.name                       # choisi à la main (même dossier « Missions »)
    assert history.resolve_previous(cur) == prev.folder
    cur.save()
    assert Mission.open(cur.folder).previous == prev.folder.name


def test_compare_missions_new_and_gone(two_missions):
    prev, cur = two_missions
    # Aujourd'hui : 2437 (liste blanche d'avant), 2460 inchangé, 2480 éteint, 2420 nouveau.
    _add_survey(cur, "Bureau", "REFERENCE", {2437: -30.0, 2460: -41.0, 2420: -45.0}, when="2026-12-16T10:00:00+01:00")
    report = history.compare_missions(cur, prev.folder)
    rows = {(r.category, r.status, r.item) for r in report.rows}
    assert (history.CAT_RF, history.NOUVEAU, "2420,000 MHz") in rows
    assert (history.CAT_RF, history.INCHANGE, "2460,000 MHz") in rows
    assert (history.CAT_RF, history.DISPARU, "2480,000 MHz") in rows
    assert not any(r.item.startswith("2437") and r.category == history.CAT_RF for r in report.rows)
    assert any(r.category == history.CAT_ZONE and r.zone == "Salle de réunion" for r in report.rows)
    assert any(r.category == history.CAT_WHITELIST and "Box" in r.before for r in report.rows)
    assert report.new_count("bureau") == 1
    assert "1 signal(aux) RF" in report.zone_summary("Bureau")
    path = history.write_report(cur, report)
    text = path.read_text(encoding="utf-8-sig")
    assert "Nouveau depuis le contrôle précédent" in text and "2420,000 MHz" in text


def test_compare_corrects_antenna_gain(two_missions):
    prev, cur = two_missions
    lame = {"nom": "Lame", "bandes": [{"minHz": 2400e6, "maxHz": 2500e6, "gainDb": 10.0}]}
    # Même pièce, mêmes émetteurs, mais antenne à +10 dB : sans profil, tout paraît nouveau.
    _add_survey(cur, "Bureau", "REFERENCE", {2460: -40.0, 2480: -35.0}, antenna="Lame",
                gain=lambda f: 10.0, when="2026-12-16T10:00:00+01:00")
    no_profile = history.compare_missions(cur, prev.folder, zones=["Bureau"])
    assert no_profile.new_count() == 2
    assert any(r.status == history.ATTENTION and "pas de profil" in r.comment for r in no_profile.rows)
    tele = AntennaProfile("Télescopique 40 MHz–6 GHz", [GainBand(40e6, 6000e6, 0.0)])
    profiles = {"lame": AntennaProfile.from_json(lame), tele.name.lower(): tele}
    fixed = history.compare_missions(cur, prev.folder, zones=["Bureau"], profile_for=lambda n: profiles.get(n.lower()))
    assert fixed.new_count() == 0
    assert any(r.item == "Antennes différentes" and r.status == history.INFO for r in fixed.rows)


def test_compare_warns_on_gain_change(two_missions):
    prev, cur = two_missions
    s = _add_survey(cur, "Bureau", "REFERENCE", {2460: -40.0}, when="2026-12-16T10:00:00+01:00")
    s.reglages["gainLnaDb"] = 32
    report = history.compare_missions(cur, prev.folder, zones=["Bureau"])
    assert any(r.category == history.CAT_SETTINGS and "LNA 16 avant, 32 maintenant" in r.comment for r in report.rows)


# -- liste de contrôle ------------------------------------------------------------------------------------
def test_checklist_auto_and_manual(tmp_path):
    m = Mission.create(tmp_path, name="Essai")
    m.add_zone("Bureau")
    m.add_zone("Salon")
    states = {s.step.id: s for s in cl.zone_states(m, "Bureau")}
    assert all(s.state == cl.A_FAIRE for s in states.values()) and len(states) == len(cl.STEPS)
    _add_survey(m, "Bureau", "REFERENCE", {2437: -30.0})
    s = _add_survey(m, "Bureau", "CONTROLE", {2437: -30.0})
    s.signaux[0]["statut"] = "SUSPECT"
    (m.folder / "stimulations.csv").write_text("Date et heure;Zone;Type;Détail;Durée (s)\n"
                                               "2026-12-16T10:00:00+01:00;bureau;Son;brouhaha;120\n",
                                               encoding="utf-8-sig")
    states = {s.step.id: s for s in cl.zone_states(m, "Bureau")}
    assert states["reference"].state == cl.FAIT and states["reference"].automatic
    assert states["controle"].done and states["stimulation"].done
    assert not states["suspects"].done and "1 signal" in states["suspects"].evidence
    assert not states["final"].done
    cl.set_state(m, "Bureau", "fouille", cl.FAIT, "NLJD et inspection des prises")
    cl.set_state(m, "Bureau", "subghz", cl.SANS_OBJET, "Flipper non emporté")
    cl.set_state(m, "Bureau", "reference", cl.A_FAIRE)              # étape prouvée : reste faite
    reopened = Mission.open(m.folder)
    states = {s.step.id: s for s in cl.zone_states(reopened, "Bureau")}
    assert states["fouille"].state == cl.FAIT and "NLJD" in states["fouille"].evidence
    assert states["subghz"].state == cl.SANS_OBJET
    assert states["reference"].state == cl.FAIT
    progress, zones = cl.mission_progress(reopened)
    assert list(zones) == ["Bureau", "Salon"] and progress.total == 2 * len(cl.STEPS) and progress.done == 5
    cl.set_state(reopened, "Bureau", "fouille", cl.A_FAIRE, "")
    assert "fouille" not in reopened.checklist["bureau"]
    text = cl.write_csv(reopened).read_text(encoding="utf-8-sig")
    assert "Empreinte de référence HackRF;Fait;oui" in text and "Sans objet" in text
    with pytest.raises(ValueError):
        cl.set_state(reopened, "Bureau", "inconnue", cl.FAIT)


def test_old_mission_files_still_open(tmp_path):
    m = Mission.create(tmp_path, name="Ancienne")
    data = (m.folder / "mission.json").read_text(encoding="utf-8")
    for key in ('"client"', '"controlePrecedent"', '"listeControle"'):
        assert key in data
    import json
    raw = json.loads(data)
    for key in ("client", "controlePrecedent", "listeControle"):
        raw.pop(key)
    raw["releves"] = [{"name": "x", "zone": "Bureau", "type": "REFERENCE", "debut": "2026-12-14T10:00:00+01:00",
                       "fin": "2026-12-14T10:05:00+01:00", "frequenceMinHz": 1, "frequenceMaxHz": 2, "resolutionHz": 1.0,
                       "champInconnu": 1}]
    (m.folder / "mission.json").write_text(json.dumps(raw), encoding="utf-8")
    again = Mission.open(m.folder)
    assert again.client == "Ancienne" and again.checklist == {} and again.surveys[0].profilAntenne is None


# -- interface ----------------------------------------------------------------------------------------------
QtWidgets = None


@pytest.fixture(scope="module")
def app():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    global QtWidgets
    QtWidgets = pytest.importorskip("PySide6.QtWidgets")
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


@pytest.fixture
def win(app, tmp_path):
    from PySide6 import QtCore
    from hackrf_spectra.hw.source import SimulatedSource
    from hackrf_spectra.hw.sweep_source import SimulatedSweepSource
    from hackrf_spectra.ui.main_window import MainWindow

    settings = QtCore.QSettings(str(tmp_path / "s.ini"), QtCore.QSettings.IniFormat)
    w = MainWindow(source_factory=lambda kind: SimulatedSource(emitters=[]), settings=settings,
                   sweep_source_factory=lambda kind: SimulatedSweepSource(emitters=[], realtime=False))
    yield w
    w.close()


def test_ui_previous_control_and_checklist(win, two_missions, tmp_path):
    prev, cur = two_missions
    mp = win.mission
    assert mp.antennas.path == tmp_path / "profils-antennes.json"
    mp.open_mission(cur.folder)
    assert mp.client_edit.text() == "société dupont"
    assert "trouvé automatiquement" in mp.previous_label.text()
    _add_survey(mp.mission, "Bureau", "REFERENCE", {2460: -40.0, 2420: -45.0}, when="2026-12-16T10:00:00+01:00")
    report = mp.compare_previous()
    assert report.new_count() == 1 and (cur.folder / history.REPORT_NAME).is_file()
    assert "1 signal(aux) RF" in mp._history_for_zone("Bureau")
    mp.zone_box.setEditText("Bureau")
    mp._on_previous_reference()
    assert win.sweep.reference_name == prev.surveys[-1].donnees      # balayage final d'avant
    # Changer le client : plus de contrôle précédent trouvé.
    mp.client_edit.setText("Autre chose")
    mp._on_client_edited()
    assert "Pas de contrôle précédent" in mp.previous_label.text()
    mp.set_previous(prev.folder / "mission.json")
    assert "choisi à la main" in mp.previous_label.text()

    panel = win.checklist
    panel.refresh(force=True)
    assert panel.tree.topLevelItemCount() == 1
    top = panel.tree.topLevelItem(0)
    assert top.text(0) == "Bureau" and top.text(1) == f"1/{len(cl.STEPS)}"
    fouille = next(top.child(i) for i in range(top.childCount()) if top.child(i).data(0, 0x0100) == "fouille")
    panel._on_double_click(fouille, 0)
    top = panel.tree.topLevelItem(0)
    assert top.text(1) == f"2/{len(cl.STEPS)}"
    assert mp.mission.checklist["bureau"]["fouille"]["etat"] == cl.FAIT
    assert "%" in win.checklist_dock.windowTitle()


def test_ui_antenna_profile_corrects_reference(win, tmp_path):
    mp = win.mission
    m = mp.new_plain("Essai antennes", tmp_path)
    ref = _add_survey(m, "Bureau", "REFERENCE", {2437: -30.0}, antenna="Télescopique 40 MHz–6 GHz")
    dlg = mp.show_antenna_profiles()
    dlg.save_profile("Télescopique 40 MHz–6 GHz", "40-6000 0")
    dlg.save_profile("Lame 2,4/5/5,8 GHz", "2400-2500 7,5", "fiche")
    assert mp.antennas.get("lame 2,4/5/5,8 ghz").bands[0].gain_db == 7.5
    mp.zone_box.setEditText("Bureau")
    mp._load_reference_file(m.path(ref.donnees), "Bureau")
    raw_peak = float(win.sweep.reference_raw.max_db.max())
    mp.antenna_box.setEditText("Lame 2,4/5/5,8 GHz")
    assert float(win.sweep.reference.max_db.max()) == pytest.approx(raw_peak + 7.5, abs=0.01)
    assert "corrigés" in mp.ref_label.text()
    mp.antenna_box.setEditText("Antenne inconnue")
    assert float(win.sweep.reference.max_db.max()) == pytest.approx(raw_peak, abs=0.01)
    assert "pas de profil" in mp.reference_warning()
    # Étalonnage : deux relevés au même endroit, antennes différentes.
    _add_survey(m, "Bureau", "CONTROLE", {2410: -30.0, 2420: -35.0, 2437: -25.0, 2462: -40.0},
                antenna="Télescopique 40 MHz–6 GHz")
    _add_survey(m, "Bureau", "CONTROLE", {2410: -30.0, 2420: -35.0, 2437: -25.0, 2462: -40.0},
                antenna="GSM/3G/4G", gain=lambda f: -4.0)
    names = [s.name for s in m.surveys]
    name, ref_name, known, bands = dlg.calibrate_surveys(names[1], names[2])
    assert name == "GSM/3G/4G" and known and bands[0].gain_db == pytest.approx(-4.0, abs=0.5)
    dlg.refresh()
    dlg.ref_survey.setCurrentIndex(1)
    dlg.other_survey.setCurrentIndex(2)
    dlg._on_calibrate()
    dlg._on_apply_calibration()
    assert mp.antennas.get("GSM/3G/4G").bands[0].gain_db == pytest.approx(-4.0, abs=0.5)
    assert mp.antenna_box.findText("GSM/3G/4G") >= 0
    dlg.close()
