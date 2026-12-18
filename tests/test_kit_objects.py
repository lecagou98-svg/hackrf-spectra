import os

import pytest

from hackrf_spectra.dsp.detection import Detection
from hackrf_spectra.inventory.readers import BLE, WIFI_AP, Observation
from hackrf_spectra.mission import kit_objects as ko
from hackrf_spectra.mission.kit_objects import KitObject

NOW = 1_800_000_000.0


def det(f_mhz, width_khz=20.0, level=-40.0):
    f = f_mhz * 1e6
    return Detection(f, level, -90.0, f - width_khz * 500, f + width_khz * 500)


def test_json_round_trip_and_bad_input():
    objs = [KitObject("Balise", "OSE-TEST"), KitObject("PMR", freq_mhz=446.1, width_khz=200, active=False)]
    back = ko.loads(ko.dumps(objs))
    assert back == objs
    assert ko.loads("pas du json") == []
    assert ko.loads('{"a": 1}') == []


def test_matching_by_mac_or_name():
    by_mac = KitObject("Tile", "aa-bb-cc-dd-ee-ff")
    assert by_mac.mac == "AA:BB:CC:DD:EE:FF"
    assert by_mac.matches_device("AA:BB:CC:DD:EE:FF", [])
    assert not by_mac.matches_device("AA:BB:CC:DD:EE:00", ["Tile"])
    by_name = KitObject("Balise", "ose-test")
    assert by_name.matches_device("11:22:33:44:55:66", ["OSE-TEST-1A2B"])
    assert not by_name.matches_device("11:22:33:44:55:66", ["Livebox-1234"])
    assert not KitObject("Vide").matches_device("11:22:33:44:55:66", ["x"])
    assert by_name.matches_text("Princeton OSE-TEST") and not by_mac.matches_text("AA:BB:CC:DD:EE:FF")


def test_rf_sighting_needs_overlap():
    pmr = KitObject("PMR", freq_mhz=446.1, width_khz=200)
    assert ko.rf_sightings([pmr], [det(446.05)], NOW)[0].label == "PMR"
    assert ko.rf_sightings([pmr], [det(447.0)], NOW) == []
    assert ko.rf_sightings([KitObject("PMR", freq_mhz=446.1, active=False)], [det(446.1)], NOW) == []


def test_device_sighting_wifi_channel_and_ble_fallback():
    objs = [KitObject("Balise", "OSE-TEST")]
    wifi = Observation("24:0A:C4:00:00:01", WIFI_AP, NOW - 30, -45, "OSE-TEST-1A2B", 2437, 6, source="Pineapple")
    s = ko.device_sightings(objs, [wifi], NOW)
    assert len(s) == 1 and s[0].spans == [(2427e6, 2447e6)]
    assert "Pineapple" in s[0].source and "OSE-TEST-1A2B" in s[0].text()
    ble = Observation("24:0A:C4:00:00:02", BLE, NOW - 5, -60, "OSE-TEST-1A2B")
    s = ko.device_sightings(objs, [ble], NOW)
    assert len(s[0].spans) == 3   # canaux d'annonce 37, 38, 39
    old = Observation("24:0A:C4:00:00:01", WIFI_AP, NOW - 3600, -45, "OSE-TEST-1A2B", 2437, 6)
    assert ko.device_sightings(objs, [old], NOW) == []


def test_flipper_log_and_merge(tmp_path):
    import datetime as dt
    when = dt.datetime.fromtimestamp(NOW - 20).astimezone().isoformat(timespec="seconds")
    path = tmp_path / "flipper-subghz.csv"
    path.write_text("Date et heure;Zone;Fréquence (MHz);Protocole;Détail\n"
                    f"{when};Bureau;433,920;Princeton;Key:0x123456 | Sn:0x1A2B\n", encoding="utf-8-sig")
    rows = ko.read_flipper_log(path)
    assert rows[0].freq_hz == pytest.approx(433.92e6)
    objs = [KitObject("Télécommande", "Sn:0x1A2B")]
    fs = ko.flipper_sightings(objs, rows, NOW)
    assert fs[0].source == ko.SRC_FLIPPER
    rf = ko.rf_sightings([KitObject("Télécommande", "Sn:0x1A2B", 433.92)], [det(433.92)], NOW)
    merged = ko.merge(fs + rf)
    assert len(merged) == 1 and "HackRF" in merged[0].source and "Flipper" in merged[0].source


# -- interface ------------------------------------------------------------------------------
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture
def window(tmp_path):
    QtWidgets = pytest.importorskip("PySide6.QtWidgets")
    from PySide6 import QtCore

    from hackrf_spectra.hw.source import SimulatedEmitter, SimulatedSource
    from hackrf_spectra.ui.main_window import SOURCE_SIMULATED, MainWindow

    QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    settings = QtCore.QSettings(str(tmp_path / "test.ini"), QtCore.QSettings.IniFormat)
    emitters = [SimulatedEmitter(435e6, -30.0)]
    w = MainWindow(source_factory=lambda kind: SimulatedSource(emitters=emitters), settings=settings)
    w.source_box.setCurrentText(SOURCE_SIMULATED)
    yield w
    w.close()


def test_declared_object_is_marked_on_waterfall(window):
    window.kit_objects.objects = [KitObject("Talkie test", freq_mhz=435.0, width_khz=200),
                                  KitObject("Absent", freq_mhz=900.0)]
    assert window.start()
    window.freq_spin.setValue(434.0)
    for _ in range(3):
        window.refresh()
    window.kit_objects.poll()
    view = window.view
    assert [s.label for s in window.kit_objects.sightings] == ["Talkie test"]
    assert view.kit_banner.isVisible() and "Talkie test" in view._kit_texts[0]
    assert view._kit_items   # bandes et traits sur le spectre et la cascade
    view._kit_tick()
    assert view._kit_items[0][1].opacity() < 1.0   # clignotement
    window.kit_objects.set_show(False)
    assert not view.kit_banner.isVisible() and not view._kit_items
    assert window._settings.value("objets_test/afficher") == "false"
    window.stop()


def test_live_m5stick_observation_and_signal_list(window):
    window.kit_objects.objects = [KitObject("Balise", "OSE-TEST"), KitObject("PMR", freq_mhz=446.1)]
    obs = Observation("24:0A:C4:00:00:01", WIFI_AP, __import__("time").time(), -50, "OSE-TEST-00FF", 2437, 6,
                      source="M5StickC en direct")
    window.mission.live_observations = lambda: [obs]
    window.kit_objects.poll()
    assert window.sweep.view._kit_texts and "OSE-TEST-00FF" in window.sweep.view._kit_texts[0]
    assert window.sweep.kit_match(446.12e6, 12.5e3) == "PMR"
    assert window.sweep.kit_match(2437e6, 20e6) is None   # canal Wi-Fi partagé : pas dans la liste


def test_dialog_round_trip_and_problems(window):
    dlg = window.kit_objects.dialog()
    dlg.add_object(KitObject("Sans rien"))
    r = dlg.add_object(KitObject("Objet test"))
    dlg.set_device(r, "AA:BB:CC:DD:EE:FF", "Tile")
    assert dlg.problems() == ["Sans rien"]
    dlg.accept()
    assert "jamais repérés" in dlg.status.text()
    dlg.table.removeRow(0)
    window.kit_objects.apply_dialog(dlg)
    assert window.kit_objects.objects == [KitObject("Tile", "AA:BB:CC:DD:EE:FF")]
    assert ko.loads(window._settings.value("objets_test/liste"))[0].label == "Tile"
