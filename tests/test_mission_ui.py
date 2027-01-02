"""Panneau Mission OSE avec la source de balayage simulée : relevés, liste blanche, comparaison, export."""

import hashlib
import json
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
QtWidgets = pytest.importorskip("PySide6.QtWidgets")
from PySide6 import QtCore  # noqa: E402

from hackrf_spectra.hw.source import SimulatedEmitter, SimulatedSource  # noqa: E402
from hackrf_spectra.hw.sweep_source import SimulatedSweepSource  # noqa: E402
from hackrf_spectra.mission.intelliris import validate_manifest  # noqa: E402
from hackrf_spectra.mission.model import Mission  # noqa: E402
from hackrf_spectra.ui.main_window import MODE_SWEEP, SOURCE_SIMULATED, MainWindow  # noqa: E402
from hackrf_spectra.ui.sweep_panel import STATUS_COL  # noqa: E402

SHEET = {"format": "intelliris-fiche-mission-rf", "version": 1, "creeLe": "2026-12-14T08:00:00.000Z",
         "dossier": "2026-0007", "fiche": "cmabc123", "bien": "Bureaux", "lieu": None,
         "zones": ["Bureau de direction", "Salle de réunion"]}


@pytest.fixture(scope="module")
def app():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


@pytest.fixture
def win(app, tmp_path):
    settings = QtCore.QSettings(str(tmp_path / "s.ini"), QtCore.QSettings.IniFormat)
    emitters = [SimulatedEmitter(2437e6, -15.0)]
    w = MainWindow(source_factory=lambda kind: SimulatedSource(emitters=[]), settings=settings,
                   sweep_source_factory=lambda kind: SimulatedSweepSource(emitters=emitters, realtime=False))
    w.source_box.setCurrentText(SOURCE_SIMULATED)
    w.mode_box.setCurrentText(MODE_SWEEP)
    w.sweep.set_range(2400, 2500, 100_000)
    w.emitters = emitters
    yield w
    w.close()


def _pump(w, frames=3, timeout=5.0):
    import time
    t0, got = time.monotonic(), 0
    while got < frames and time.monotonic() - t0 < timeout:
        time.sleep(0.02)
        f = w.sweep.refresh()
        if f is not None and f.new_sweeps:
            got += 1
    return got


def _row(w, mhz):
    w.sweep._update_table()
    t = w.sweep.table
    for r in range(t.rowCount()):
        if abs(float(t.item(r, 0).text()) - mhz) < 0.3:
            return r
    raise AssertionError(f"{mhz} MHz absent de la liste")


def test_full_mission_workflow(win, tmp_path):
    p = win.mission
    sheet = tmp_path / "fiche-mission-2026-0007.json"
    sheet.write_text(json.dumps(SHEET), encoding="utf-8")
    m = p.new_from_sheet(sheet, tmp_path / "missions")
    assert p.zone_box.currentText() == "Bureau de direction"
    assert "Démarrez" in p.start_survey()  # pas de réception

    # 1. Empreinte de référence de la pièce.
    assert win.start()
    _pump(win, 1)
    p.type_box.setCurrentIndex(p.type_box.findData("REFERENCE"))
    p.ext_amp_check.setChecked(True)  # mode LNA externe : gain IF interne baissé de 16 dB
    assert win.lna_spin.value() == 0
    assert p.start_survey() == ""
    assert p.record_button.isChecked() and not p.zone_box.isEnabled()
    assert _pump(win, 3) == 3
    ref = p.finish_survey()
    assert ref is not None and ref.type == "REFERENCE" and ref.balayages >= 3
    assert "_L0-G20-A0-E20_REF_" in ref.name and ref.reglages["ampliExterneDb"] == 20
    assert ref.reglages["lnaExterneGainDb"] == 20 and ref.reglages["niveauxRamenesAntenne"]
    assert (m.surveys_dir / ref.image).read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
    assert (m.surveys_dir / ref.donnees).stat().st_size > 0 and (m.surveys_dir / ref.brut).stat().st_size > 0
    assert any(abs(s["frequenceHz"] - 2437e6) < 0.3e6 for s in ref.signaux)
    assert ref.debut[-6] in "+-"

    # 2. La box est déclarée légitime (ligne sélectionnée dans la liste du balayage).
    win.sweep.table.selectRow(_row(win, 2437))
    f, width = win.sweep.selected_signal()
    p.add_whitelist(f, width, "Box Wi-Fi du client")
    assert win.sweep.table.item(_row(win, 2437), STATUS_COL).text().startswith("Légitime")

    # 3. Contrôle : un nouvel émetteur apparaît ; la référence de la zone est chargée d'office.
    win.emitters.append(SimulatedEmitter(2420e6, -30.0))
    p.type_box.setCurrentIndex(p.type_box.findData("CONTROLE"))
    assert p.start_survey() == ""
    assert win.sweep.reference_name == ref.donnees
    _pump(win, 3)
    assert "NOUVEAU" in win.sweep.table.item(_row(win, 2420), STATUS_COL).text()
    ctrl = p.finish_survey()
    statuses = {round(s["frequenceHz"] / 1e6): s["statut"] for s in ctrl.signaux}
    assert statuses.get(2420) == "SUSPECT" and statuses.get(2437) == "LEGITIME"
    assert ctrl.reference == ref.donnees and ctrl.suspects >= 1

    # 4. Balayage final, terminé par l'arrêt de la réception.
    p.type_box.setCurrentIndex(p.type_box.findData("FINAL"))
    assert p.start_survey() == ""
    _pump(win, 2)
    win.stop()
    assert not p.recording and len(m.surveys) == 3 and m.surveys[-1].type == "FINAL"

    # 5. Export pour Intelliris.
    folders = p.export()
    manifest = json.loads((folders[0] / "manifeste.json").read_text(encoding="utf-8"))
    assert validate_manifest(manifest) == []
    assert manifest["mission"] == {"dossier": "2026-0007", "fiche": "cmabc123"}
    assert manifest["materiel"]["modele"] == "Source simulée"
    assert [r["type"] for r in manifest["releves"]] == ["REFERENCE", "CONTROLE", "FINAL"]
    for r in manifest["releves"]:
        for fi in r["fichiers"]:
            assert hashlib.sha256((folders[0] / fi["nom"]).read_bytes()).hexdigest() == fi["sha256"]

    # 6. Rouverte plus tard : tout est relu (liste blanche comprise).
    again = Mission.open(m.folder)
    assert len(again.surveys) == 3 and again.whitelist[0].label == "Box Wi-Fi du client"
    p.open_mission(m.folder)
    assert p.survey_list.count() == 3 and p.whitelist_list.count() == 1


def test_range_change_clears_list_except_during_survey(win, tmp_path):
    assert win.start()
    _pump(win, 2)
    w = win.sweep
    w._update_table()
    assert w.table.rowCount() > 0
    w.start_spin.setValue(880)
    w.stop_spin.setValue(920)
    assert w.table.rowCount() == 0 and not w.tracker.signals
    w.set_range(2400, 2500, 100_000)
    _pump(win, 2)
    p = win.mission
    p.new_plain("Essai", tmp_path)
    p.zone_box.setEditText("Bureau")
    assert p.start_survey() == ""
    _pump(win, 2)
    n = len(w.tracker.signals)
    w.start_spin.setValue(2300)  # pendant un relevé : la liste est gardée
    assert n > 0 and len(w.tracker.signals) == n
    p.finish_survey()
    assert not w.keep_signals


def test_control_uses_reference_of_its_own_zone(win, tmp_path):
    p = win.mission
    p.new_plain("Maison", tmp_path)
    assert win.start()
    _pump(win, 1)
    refs = {}
    for zone in ("Cuisine", "Salon"):
        p.zone_box.setEditText(zone)
        p.type_box.setCurrentIndex(p.type_box.findData("REFERENCE"))
        assert p.start_survey() == ""
        _pump(win, 2)
        refs[zone] = p.finish_survey().donnees
    p.zone_box.setEditText("Cuisine")
    p.type_box.setCurrentIndex(p.type_box.findData("CONTROLE"))
    assert p.start_survey() == ""
    assert win.sweep.reference_name == refs["Cuisine"]
    p.finish_survey()
    p.zone_box.setEditText("Salon")  # la référence de la cuisine ne doit pas servir au salon
    assert p.start_survey() == ""
    assert win.sweep.reference_name == refs["Salon"]
    p.finish_survey()
    p.zone_box.setEditText("Garage")  # pas d'empreinte : pas de comparaison trompeuse
    assert p.start_survey() == ""
    assert win.sweep.reference is None
    p.finish_survey()


def test_wheel_does_not_change_unfocused_settings(win, app):
    from PySide6 import QtGui
    box = win.sweep.goto_span
    before = box.currentIndex()
    pos = QtCore.QPointF(5, 5)
    ev = QtGui.QWheelEvent(pos, box.mapToGlobal(pos), QtCore.QPoint(0, 0), QtCore.QPoint(0, -120),
                           QtCore.Qt.NoButton, QtCore.Qt.NoModifier, QtCore.Qt.NoScrollPhase, False)
    app.sendEvent(box, ev)
    assert box.currentIndex() == before
    win.sweep.goto_spin.setValue(0)
    win.sweep._goto()  # 0 MHz : la vue ne bouge pas


def test_warning_when_reference_settings_differ(win, tmp_path):
    p = win.mission
    p.new_plain("Maison", tmp_path)
    assert win.start()
    _pump(win, 1)
    p.zone_box.setEditText("Salon")
    assert p.start_survey() == ""
    _pump(win, 2)
    p.finish_survey()
    p.type_box.setCurrentIndex(p.type_box.findData("CONTROLE"))
    assert p.start_survey() == ""
    assert p.reference_warning() == ""
    p.finish_survey()
    win.sweep.set_range(2400, 2500, 25_000)
    win.lna_spin.setValue(32)
    _pump(win, 1)
    assert p.start_survey() == ""
    w = p.reference_warning()
    assert "cases de 98 kHz" in w and "25 kHz" in w and "LNA 16" in w
    assert "Comparaison faussée" in p.ref_label.text()
    _pump(win, 1)
    assert "Comparaison faussée" in p.finish_survey().note


def test_mission_dock_can_be_reopened(win):
    win.mission_dock.close()
    action = win.mission_dock.toggleViewAction()
    assert action.text() == "Panneau Mission OSE"
    action.trigger()
    assert not win.mission_dock.isHidden()


def test_survey_refused_outside_sweep_mode(win, tmp_path):
    p = win.mission
    p.new_plain("Essai", tmp_path)
    win.mode_box.setCurrentIndex(0)
    assert "Balayage" in p.start_survey()
    assert p.start_survey() and not p.recording


def test_whitelist_import_from_previous_mission(win, tmp_path):
    p = win.mission
    old = p.new_plain("Mission de juin", tmp_path / "a")
    p.add_whitelist(2437e6, 20e6, "Box")
    p.new_plain("Mission de décembre", tmp_path / "b")
    assert p.import_whitelist(old.folder) == 1
    assert p.import_whitelist(old.folder) == 0  # pas de doublon
    assert win.sweep.whitelist[0].label == "Box"


def test_devices_seen_during_survey(win, tmp_path):
    import datetime as dt
    p = win.mission
    m = p.new_plain("Inventaire", tmp_path / "missions")
    p.zone_box.setEditText("Bureau")
    assert win.start()
    _pump(win, 1)
    p.type_box.setCurrentIndex(p.type_box.findData("CONTROLE"))
    assert p.start_survey() == ""
    _pump(win, 2)
    survey = p.finish_survey()
    win.stop()
    now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    wigle = tmp_path / "WigleWifi_test.csv"
    wigle.write_text(
        "WigleWifi-1.6,appRelease=2.80,model=x,release=14,device=x,display=x,board=x,brand=x,star=Sol,body=3,subBody=0\n"
        "MAC,SSID,AuthMode,FirstSeen,Channel,Frequency,RSSI,CurrentLatitude,CurrentLongitude,AltitudeMeters,"
        "AccuracyMeters,RCOIs,MfgrId,Type\n"
        f"24:0a:c4:12:34:56,cam-4821,[ESS],{now},6,2437,-45,0,0,0,0,,,WIFI\n"
        f"5a:12:34:56:78:9a,Tile,Misc [LE],{now},0,,-62,0,0,0,0,,76,BLE\n"
        f"208_01_1,Orange,LTE;fr,{now},1300,1815,-95,0,0,0,0,,,LTE\n", encoding="utf-8")
    text = p.import_devices(wigle, "Bureau")
    assert "2 appareil(s)" in text and "antennes de l'opérateur" in text
    assert "Inventaire : 2 appareil(s)" in p.dev_summary.text()
    p.survey_list.setCurrentRow(0)
    rows = [p.dev_list.item(i).text() for i in range(p.dev_list.count())]
    assert any("24:0A:C4:12:34:56" in r and "Espressif" in r and "[même canal]" in r for r in rows), rows
    assert any("5A:12:34:56:78:9A" in r and "privée aléatoire" in r for r in rows), rows
    p.add_device_whitelist("cam-4821", "Caméra de l'accueil")
    rows = [p.dev_list.item(i).text() for i in range(p.dev_list.count())]
    assert not any("24:0A:C4:12:34:56" in r for r in rows) and p.dev_wl_list.count() == 1
    p.window_spin.setValue(5)
    assert Mission.open(m.folder).window_s == 300
    folders = p.export()
    manifest = json.loads((folders[0] / "manifeste.json").read_text(encoding="utf-8"))
    assert validate_manifest(manifest) == []
    assert survey is not None and (m.folder / "inventaire-appareils.csv").exists()
    assert p.dev_m5stick.isEnabled()


def test_view_menu_lists_both_panels(win):
    texts = [a.text() for a in win.view_menu.actions()]
    assert texts[:2] == ["Panneau Mission OSE", "Panneau Flipper Zero"]
    assert "Chronologie par pièce (alertes)" in texts


def test_hardware_menu_needs_a_mission_then_opens_tools(win, tmp_path, monkeypatch):
    shown = []
    monkeypatch.setattr(QtWidgets.QMessageBox, "information", lambda *a, **k: shown.append(a[2]))
    texts = [a.text() for a in win.hardware_menu.actions() if a.text()]
    assert texts[0].startswith("WiFi Pineapple") and any("M5StickC" in t for t in texts)
    assert any("Flipper" in t for t in texts) and any("Capture IQ" in t for t in texts)
    assert win.mission.open_hardware("pineapple") is False and "mission" in shown[0]
    win.mission.new_plain("Menu", tmp_path / "missions")
    opened = []
    monkeypatch.setattr(win.mission, "_open_coconut", lambda: opened.append("coconut"))
    win.hardware_menu.actions()[1].trigger()
    assert opened == ["coconut"] and not win.mission_dock.isHidden()
    monkeypatch.setattr(win.mission, "_open_kismet", lambda: opened.append("kismet"))
    next(a for a in win.hardware_menu.actions() if a.text().startswith("Kismet")).trigger()
    assert opened == ["coconut", "kismet"] and win.mission.dev_kismet.isEnabled()


def test_autonomous_edition_has_no_intelliris(app, tmp_path, monkeypatch):
    """Édition autonome (sous-traitance) : ni bouton, ni texte, ni fichier exporté ne parle d'Intelliris."""
    monkeypatch.setenv("HACKRF_SPECTRA_EDITION", "autonome")
    settings = QtCore.QSettings(str(tmp_path / "s.ini"), QtCore.QSettings.IniFormat)
    emitters = [SimulatedEmitter(2437e6, -15.0)]
    w = MainWindow(source_factory=lambda kind: SimulatedSource(emitters=[]), settings=settings,
                   sweep_source_factory=lambda kind: SimulatedSweepSource(emitters=emitters, realtime=False))
    try:
        w.source_box.setCurrentText(SOURCE_SIMULATED)
        w.mode_box.setCurrentText(MODE_SWEEP)
        w.sweep.set_range(2400, 2500, 100_000)
        p = w.mission
        texts = [b.text() for b in w.findChildren(QtWidgets.QAbstractButton) if b.isVisibleTo(w)]
        texts += [lab.text() for lab in w.findChildren(QtWidgets.QLabel)]
        assert not [t for t in texts if "intelliris" in t.lower()]
        assert not w.fiche_action.isVisible()
        m = p.new_plain("Mission confrère", tmp_path / "missions")
        p.zone_box.setEditText("Bureau")
        assert w.start()
        _pump(w, 1)
        p.type_box.setCurrentIndex(p.type_box.findData("REFERENCE"))
        assert p.start_survey() == ""
        _pump(w, 3)
        assert p.finish_survey() is not None
        w.stop()
        folders = p.export()
        assert folders[0].name.startswith("export-resultats_") and folders[0].parent == m.folder
        names = sorted(f.name for f in folders[0].iterdir())
        assert "synthese-signaux.csv" in names and "manifeste.json" in names
        assert any(n.endswith(".png") for n in names) and any(n.endswith(".csv") for n in names)
        for f in folders[0].iterdir():
            assert b"intelliris" not in f.read_bytes().lower(), f.name
        assert "intelliris" not in p.export_label.text().lower()
    finally:
        w.close()
