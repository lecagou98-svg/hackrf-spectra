"""Plans de bandes par région, émission bloquée hors de France, région des missions."""

import json
import os

import pytest

from hackrf_spectra.dsp import regions
from hackrf_spectra.dsp.bandplan import SCAN_PLANS
from hackrf_spectra.dsp.regions import REGIONS
from hackrf_spectra.dsp.signatures import resemblances
from hackrf_spectra.dsp.sweep import SweepPlan
from hackrf_spectra.hw.flipper_wake import check_flipper_request
from hackrf_spectra.hw.m5stick_beacon import BeaconController, BeaconError
from hackrf_spectra.hw.wake_carrier import CarrierRefused, CarrierRequest, DutyLedger, check_plan, check_request
from hackrf_spectra.mission.model import Mission, Survey, iso_now
from hackrf_spectra.mission.surveillance import plan_labels, plan_windows
from hackrf_spectra.mission.timeline import ALARM_UPLINK, build_timeline

T0 = 1_797_000_000.0
FOREIGN = [k for k in REGIONS if k != "FR"]


@pytest.fixture(autouse=True)
def france_after():
    regions.set_active("FR")
    yield
    regions.set_active("FR")


def test_unknown_or_missing_region_is_france():
    assert regions.get(None).key == regions.get("").key == regions.get("XX").key == "FR"
    assert REGIONS["FR"].scan_plans is SCAN_PLANS
    assert set(REGIONS) == {"FR", "EU", "US", "JP", "CN", "KR", "SG"}


@pytest.mark.parametrize("key", list(REGIONS))
def test_region_data_is_consistent(key):
    r = REGIONS[key]
    names = [b.name for b in r.bands]
    assert len(names) == len(set(names))
    assert all(b.low_mhz < b.high_mhz for b in r.bands)
    assert set(r.ambient) <= set(names) and len(r.ambient_bands) == len(r.ambient)
    ups = sorted(r.uplinks, key=lambda b: b.low_mhz)
    assert all(a.high_mhz <= b.low_mhz for a, b in zip(ups, ups[1:]))
    for u in r.uplinks:
        if u.techno != "GSM-R":   # pas de bande nommée pour le GSM-R
            assert "montant" in r.band_name((u.low_mhz + u.high_mhz) / 2 * 1e6), u.name
    keys = [s.key for s in r.signatures]
    assert len(keys) == len(set(keys))
    for s in r.signatures:
        assert s.source and s.vigilance and "légitime" not in s.name.lower()
        assert all(1 <= lo < hi <= 6000 for lo, hi in s.ranges_mhz), s.key
        if key != "FR":
            for word in ("ANFR", "Arcep", "Cartoradio", "INPT"):
                assert key == "EU" or word not in s.source + s.vigilance + s.name, (s.key, word)
    for p in r.presets:
        SweepPlan.create([(p.low_mhz, p.high_mhz)], p.bin_hz)


@pytest.mark.parametrize("key", list(REGIONS))
def test_plans_cover_uplinks_and_never_mix_relays_into_uplinks(key):
    r = REGIONS[key]
    assert [p.key for p in r.scan_plans] == ["T6", "4G5G", "MONTANT"]

    def covered(mhz, windows):
        return any(w.low_mhz <= mhz <= w.high_mhz for w in windows)

    everything = r.plan("T6").windows + r.plan("4G5G").windows
    for u in r.uplinks:
        for i in range(21):
            f = u.low_mhz + (u.high_mhz - u.low_mhz) * i / 20
            assert covered(f, r.plan("MONTANT").windows), (u.name, f)
            assert u.techno == "GSM-R" or covered(f, everything), (u.name, f)
    for p in r.scan_plans:
        if key != "FR":
            assert f"({len(p.windows)} fenêtres)" in p.name
        for w in p.windows:
            SweepPlan.create([(w.low_mhz, w.high_mhz)], 25_000 if w.high_mhz - w.low_mhz <= 20 else 250_000)
    # Une bande de relais ou partagée (TDD) ne doit jamais déclencher « téléphone en émission ».
    for b in r.bands:
        if "descendant" in b.name or b.note.startswith("relais"):
            for f in (b.low_mhz + 0.05, (b.low_mhz + b.high_mhz) / 2, b.high_mhz - 0.05):
                assert r.uplink_band(f * 1e6) is None, (b.name, f)


def test_same_frequency_means_something_else_abroad():
    us, fr, jp, cn, kr = (REGIONS[k] for k in ("US", "FR", "JP", "CN", "KR"))
    # 1890 MHz : DECT en France, téléphone en émission aux États-Unis, 4G/5G en Chine.
    assert fr.band_name(1890e6) == "DECT" and us.uplink_band(1890e6).name.startswith("PCS")
    assert cn.band_name(1890e6).startswith("4G/5G") and "DECT" in us.band_name(1925e6)
    # 940 MHz : relais en France ; 850 MHz montant : Europe et États-Unis ne se recouvrent qu'en partie.
    assert fr.uplink_band(840e6) and us.uplink_band(840e6) and not us.uplink_band(860e6)
    # Le relais américain 869–894 MHz tombe dans la voie montante 900 européenne.
    assert fr.uplink_band(885e6) and us.uplink_band(885e6) is None
    assert "915" in us.band_name(915e6) and jp.band_name(100e6) == "" and "sans fil" in kr.band_name(1789e6)
    found = resemblances(1925e6, 1.6e6, 0.9, 50, 100e3, library=us.signatures)
    assert found[0].signature.key == "dect" and "15.319" in found[0].signature.source


def test_surveillance_plans_follow_the_region():
    assert len(plan_windows("TOUT")) == 36 and "36 fenêtres" in plan_labels()["TOUT"]
    assert plan_labels()["T6"] == "Fiche T6 seule (22 fenêtres)"
    regions.set_active("US")
    n = len(plan_windows("TOUT"))
    assert f"({n} fenêtres)" in plan_labels()["TOUT"] and "États-Unis" in plan_labels()["T6"]
    assert any(w.low_mhz <= 1925 <= w.high_mhz for w in plan_windows("T6"))


@pytest.mark.parametrize("key", FOREIGN)
def test_every_transmitter_refuses_outside_france(key):
    ledger = DutyLedger()
    req = CarrierRequest(433.92e6, 1, 5)
    check_request(req, ledger)
    check_flipper_request(868.3e6, 1, ledger)

    class Port:
        written = b""

        def write(self, data):
            self.written += data

    regions.set_active(key)
    for call in (lambda: check_request(req, ledger), lambda: check_flipper_request(868.3e6, 1, ledger),
                 lambda: check_plan(None, ledger)):
        with pytest.raises(CarrierRefused, match="ne valent qu'en France"):
            call()
    port = Port()
    beacon = BeaconController(port)
    with pytest.raises(BeaconError, match="ne valent qu'en France"):
        beacon.start("WIFI", 5)
    assert port.written == b""
    beacon.stop()   # l'arrêt reste toujours possible
    assert b"STOP" in port.written


def _mission_with_phone(tmp_path, mhz):
    m = Mission.create(tmp_path, name=f"Bureau {mhz}")
    m.add_zone("Salle")
    m.set_phone_free("Salle", True, iso_now(T0))
    m.add_survey(Survey(name="ctrl", zone="Salle", type="CONTROLE", debut=iso_now(T0 + 60), fin=iso_now(T0 + 300),
                        frequenceMinHz=700_000_000, frequenceMaxHz=2_700_000_000, resolutionHz=100e3,
                        signaux=[{"frequenceHz": int(mhz * 1e6), "niveau": -40.0, "statut": "INCONNU",
                                  "commentaire": ""}]))
    return m


def _uplink_alarms(m):
    return [e for e in build_timeline(m, "Salle").events if e.alarm == ALARM_UPLINK]


def test_mission_keeps_its_region_for_phone_alarms(tmp_path):
    regions.set_active("US")
    m = _mission_with_phone(tmp_path, 1870.0)   # PCS montant ; en France, voie descendante 1800
    assert m.region == "US" and len(_uplink_alarms(m)) == 1
    regions.set_active("FR")
    again = Mission.open(m.folder)
    assert again.region == "US" and len(_uplink_alarms(again)) == 1
    again.region = "FR"
    assert not _uplink_alarms(again)


def test_old_mission_without_region_is_french(tmp_path):
    m = _mission_with_phone(tmp_path, 1747.0)
    path = next(p for p in m.folder.glob("*.json") if "releves" in json.loads(p.read_text(encoding="utf-8")))
    data = json.loads(path.read_text(encoding="utf-8"))
    del data["region"]
    path.write_text(json.dumps(data), encoding="utf-8")
    regions.set_active("JP")
    assert Mission.open(m.folder).region == "FR"


# -- interface --------------------------------------------------------------------------------------
@pytest.fixture
def window(tmp_path):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    QtCore = pytest.importorskip("PySide6.QtCore")
    QtWidgets = pytest.importorskip("PySide6.QtWidgets")
    from hackrf_spectra.ui.main_window import MainWindow

    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    settings = QtCore.QSettings(str(tmp_path / "s.ini"), QtCore.QSettings.IniFormat)
    w = MainWindow(settings=settings)
    yield w
    w.close()
    app.processEvents()


def test_menu_switches_plans_presets_and_blocks_emission(window, tmp_path):
    w = window
    assert w.region_actions["FR"].isChecked() and w.region_status.text() == "Région : France"
    stim = w.show_stimulation(2)
    stim.consent_check.setChecked(True)
    antennas, noise = w.open_antenna_test(), w.open_pc_noise()
    surv = w.show_surveillance()
    surv.plan_box.setCurrentIndex(surv.plan_box.findData("MONTANT"))
    w.sweep.select_plan("4G5G")
    w.region_actions["US"].trigger()
    assert regions.active().key == "US" and "émission radio bloquée" in w.region_status.text()
    assert w.sweep._scan_plan is REGIONS["US"].plan("4G5G") and w.sweep.t6_list.count() == len(w.sweep._t6)
    assert "ISM 915 MHz (902–928)" in [w.sweep.preset_box.itemText(i) for i in range(w.sweep.preset_box.count())]
    assert surv.plan_box.currentData() == "MONTANT" and "18 fenêtres" in surv.plan_box.currentText()
    assert antennas.table.rowCount() == len(REGIONS["US"].ambient_bands)
    assert noise.table.rowCount() == len(REGIONS["US"].bands) + 1
    # Consentement retiré et non cochable, tous les boutons d'émission grisés.
    assert not stim.consent_check.isChecked() and not stim.consent_check.isEnabled()
    assert not stim.tx_button.isEnabled() and "États-Unis" in stim.region_label.text()
    assert "France" in w.hackrf_tx_problem()
    assert w._settings.value("region") == "US"
    assert w.set_region("FR") == "" and stim.consent_check.isEnabled() and not stim.consent_check.isChecked()


def test_region_is_kept_with_the_mission(window, tmp_path):
    w = window
    m = w.mission.new_plain("Mission", tmp_path)
    assert m.region == "FR"
    w.set_region("KR")   # mission sans relevé : elle suit
    assert Mission.open(m.folder).region == "KR" and "⚠" not in w.mission.mission_label.text()
    w.set_region("SG", apply_to_mission=False)
    assert m.region == "KR" and "réglé sur « Singapour »" in w.mission.mission_label.text()


def test_region_cannot_change_during_a_survey(window, monkeypatch):
    monkeypatch.setattr(type(window.mission), "recording", property(lambda self: True))
    assert "relevé" in window.set_region("US")
    assert regions.active().key == "FR" and window.region_actions["FR"].isChecked()


def test_documentation_matches_the_data():
    import importlib.util
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    spec = importlib.util.spec_from_file_location("make_regions_doc", root / "tools" / "make_regions_doc.py")
    tool = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tool)
    assert (root / "docs" / "regions.md").read_text(encoding="utf-8") == tool.render(), \
        "lancez : python tools/make_regions_doc.py"
