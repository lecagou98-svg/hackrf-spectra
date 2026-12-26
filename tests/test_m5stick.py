"""Scanner passif M5StickC Plus : lecture du port (sans écriture), journal, import et fenêtre."""

import json
import os
import threading

import pytest

from hackrf_spectra.hw.m5stick import ScannerReceiver
from hackrf_spectra.inventory.readers import BLE, SOURCE_M5STICK, WIFI_AP, read_file, read_scanner_log
from hackrf_spectra.inventory.vendors import describe_address
from hackrf_spectra.mission.model import Mission

BOOT = b"ets Jul 29 2019 12:21:46\r\nrst:0x1 (POWERON_RESET)\r\n"
HELLO = b'{"format":"hackrf-spectra-scanner","version":1,"materiel":"M5StickC Plus"}\r\n'
LINES = (b'{"type":"wifi","mac":"24:0a:c4:12:34:56","ssid":"cam-4821","rssi":-48,"ch":6}\r\n'
         b'{"type":"ble","mac":"c4:12:34:56:78:9a","addr":"random","rssi":-61,"name":"","mfg":76}\r\n'
         b'{"type":"ble","mac":"00:1a:7d:da:71:13","addr":"public","rssi":-70,"name":"Balise","mfg":null}\r\n'
         b'{"type":"cycle","n":1}\r\n')


class FakePort:
    """Port série simulé : refuse toute écriture (le logiciel ne doit rien envoyer au boîtier)."""

    def __init__(self, chunks):
        self.chunks = list(chunks)
        self.closed = False
        self.done = threading.Event()

    def read(self, n):
        if self.chunks:
            return self.chunks.pop(0)
        self.done.set()
        return b""

    def write(self, data):  # pragma: no cover - doit rester inutilisé
        raise AssertionError("écriture interdite vers le M5StickC")

    def close(self):
        self.closed = True


def _receiver():
    rec = ScannerReceiver(FakePort([]), clock=lambda: 1_765_700_000.0)
    # Lignes coupées au milieu, comme sur un vrai port USB.
    data = BOOT + HELLO + LINES + LINES.replace(b"-48", b"-40")
    for i in range(0, len(data), 37):
        rec.feed(data[i:i + 37])
    return rec


def test_feed_parses_lines_and_ignores_boot_messages():
    rec = _receiver()
    assert rec.hello["materiel"] == "M5StickC Plus"
    assert rec.cycles == 2 and len(rec.lines) == 6
    devs = rec.devices()
    assert [d.mac for d in devs][0] == "24:0A:C4:12:34:56" and devs[0].rssi == -40
    by_mac = {d.mac: d for d in devs}
    assert by_mac["24:0A:C4:12:34:56"].techno == WIFI_AP and by_mac["24:0A:C4:12:34:56"].canal == 6
    assert by_mac["24:0A:C4:12:34:56"].freq_mhz == 2437
    ble = by_mac["C4:12:34:56:78:9A"]
    assert ble.techno == BLE and ble.ble_aleatoire is True and ble.fabricant_id == 76
    assert by_mac["00:1A:7D:DA:71:13"].ble_aleatoire is False and by_mac["00:1A:7D:DA:71:13"].nom == "Balise"


def test_thread_reads_port_and_never_writes():
    port = FakePort([HELLO, LINES])
    rec = ScannerReceiver(port)
    rec.start()
    assert port.done.wait(2)
    rec.stop()
    assert port.closed and len(rec.lines) == 3 and rec.error == ""


def test_ble_address_kind_is_exact_when_known():
    # Même adresse : sans le type, on devine ; avec le type donné par le scanner, c'est certain.
    assert describe_address("C4:12:34:56:78:9A", BLE)[0] is not None
    assert describe_address("C4:12:34:56:78:9A", BLE, True) == (None, "aléatoire statique")
    assert describe_address("5A:12:34:56:78:9A", BLE, True) == (None, "privée aléatoire (change souvent)")
    assert describe_address("00:1A:7D:DA:71:13", BLE, False)[1] == "publique"


def test_log_round_trip_and_mission_import(tmp_path):
    rec = _receiver()
    log = rec.write_log(tmp_path / "m5stick_2026-12-14_101500.jsonl")
    res = read_file(log)
    assert res.source == SOURCE_M5STICK and len(res.observations) == 6 and res.ignored_rows == 0
    assert all(o.t == 1_765_700_000.0 for o in res.observations)
    shifted = read_scanner_log(log.read_text(encoding="utf-8"), clock_offset_s=10)
    assert shifted.observations[0].t == 1_765_699_990.0
    with pytest.raises(Exception, match="hackrf-spectra-scanner"):
        read_scanner_log('{"type":"wifi"}\n')

    m = Mission.create(tmp_path / "missions", name="Scanner")
    record, _ = m.import_devices(log, "Bureau")
    assert record.source == SOURCE_M5STICK and record.observations == 6
    summaries = {d.mac: d.summary() for d in m.inventory.devices()}
    assert "Espressif" in summaries["24:0A:C4:12:34:56"]
    assert "MAC aléatoire statique" in summaries["C4:12:34:56:78:9A"]
    assert "annonce Apple" in summaries["C4:12:34:56:78:9A"]
    again = Mission.open(m.folder)
    obs = [o for o in again.inventory.observations if o.mac == "C4:12:34:56:78:9A"]
    assert obs and all(o.ble_aleatoire is True for o in obs)


os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def test_dialog_listens_then_imports(tmp_path):
    QtWidgets = pytest.importorskip("PySide6.QtWidgets")
    from PySide6 import QtCore

    from hackrf_spectra.ui.m5stick_dialog import M5StickDialog

    QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    settings = QtCore.QSettings(str(tmp_path / "s.ini"), QtCore.QSettings.IniFormat)
    ports = {}
    imported = []

    def factory(name):
        ports[name] = FakePort([HELLO, LINES])
        return ports[name]

    def do_import(path, zone, offset):
        imported.append((path, zone, offset))
        return f"import {zone}"

    dlg = M5StickDialog(None, ["Bureau", "Salon"], "Salon", tmp_path / "inventaire", do_import,
                        port_factory=factory, list_ports=lambda: [("COM5", "USB Serial")], settings=settings)
    assert dlg.port_box.currentData() == "COM5"
    dlg.zone.setEditText("")
    assert "zone" in dlg.start()
    dlg.zone.setEditText("Bureau")
    dlg.start_button.setChecked(True)
    assert ports["COM5"].done.wait(2)
    dlg.refresh()
    rows = [dlg.device_list.item(i).text() for i in range(dlg.device_list.count())]
    assert len(rows) == 3 and "cam-4821" in rows[0] and "aléatoire statique" in rows[1]
    assert "3 appareil(s)" in dlg.status.text()
    dlg.start_button.setChecked(False)
    assert imported and imported[0][1] == "Bureau" and dlg.report == "import Bureau"
    head = json.loads(open(imported[0][0], encoding="utf-8").readline())
    assert head["format"] == "hackrf-spectra-scanner"
    assert settings.value("m5stick/port") == "COM5"
    dlg.close()


def test_diagnostic_lines_are_read_and_reboots_counted():
    from hackrf_spectra.hw.m5stick import ScannerReceiver
    from hackrf_spectra.ui.m5stick_dialog import scanner_status

    rec = ScannerReceiver(port=None, clock=lambda: 0.0)
    boot = (b"m5stick-scanner : demarrage\r\n"
            b"m5stick-scanner : cause du dernier redemarrage = mise sous tension\r\n"
            b"m5stick-scanner : Wi-Fi pret (scan passif)\r\n")
    rec.feed(boot)
    assert rec.boots == 1 and rec.boot_cause == "mise sous tension"
    assert rec.lines == [] and rec.hello is None
    assert "Wi-Fi pret" in scanner_status(rec, 0)
    rec.feed(b"m5stick-scanner : demarrage\r\n"
             b"m5stick-scanner : cause du dernier redemarrage = PLANTAGE (exception)\r\n")
    text = scanner_status(rec, 0)
    assert "redémarré 2 fois" in text and "PLANTAGE" in text


def test_firmware_stays_passive_and_announces_itself():
    from pathlib import Path

    src = (Path(__file__).resolve().parents[1] / "firmware" / "m5stick-scanner" / "m5stick-scanner.ino").read_text(
        encoding="utf-8")
    assert "setActiveScan(false)" in src
    assert "WiFi.scanNetworks(false, true, true" in src
    for forbidden in ("softAP", "WiFi.begin(", "esp_wifi_80211_tx", "startAdvertising", "LED_PIN"):
        assert forbidden not in src
    assert 'diag("demarrage")' in src and "esp_reset_reason()" in src


# -- carte ESP32-C5 (2,4 et 5 GHz, même protocole) ----------------------------------------------
HELLO_C5 = b'{"format":"hackrf-spectra-scanner","version":2,"materiel":"ESP32-C5"}\r\n'
WIFI5 = b'{"type":"wifi","mac":"24:0a:c4:aa:bb:cc","ssid":"cam-5g","rssi":-52,"ch":36}\r\n'


def test_esp32c5_scanner_reports_5ghz_and_keeps_its_name(tmp_path):
    from hackrf_spectra.inventory.readers import SOURCE_ESP32C5

    rec = ScannerReceiver(FakePort([]), clock=lambda: 1_765_700_000.0)
    rec.feed(b"esp32c5-scanner : demarrage\r\n" + HELLO_C5 + WIFI5)
    assert rec.boots == 1 and rec.materiel == "ESP32-C5"
    assert (rec.observations()[0].canal, rec.observations()[0].freq_mhz) == (36, 5180)
    res = read_file(rec.write_log(tmp_path / "esp32c5.jsonl"))
    assert res.source == SOURCE_ESP32C5 and res.observations[0].freq_mhz == 5180


def test_dialog_names_the_esp32c5_log(tmp_path):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    QtWidgets = pytest.importorskip("PySide6.QtWidgets")
    from hackrf_spectra.ui.m5stick_dialog import M5StickDialog

    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    port = FakePort([HELLO_C5, WIFI5])
    imported = []
    dlg = M5StickDialog(None, ["Bureau"], "Bureau", tmp_path, lambda p, z, o: imported.append(p) or "ok",
                        port_factory=lambda n: port, list_ports=lambda: [("COM7", "UART")])
    dlg.start_button.setChecked(True)
    assert port.done.wait(2)
    dlg.start_button.setChecked(False)
    assert os.path.basename(imported[0]).startswith("esp32c5_")
    dlg.deleteLater()
    app.processEvents()


def test_esp32c5_scanner_firmware_stays_passive():
    from pathlib import Path

    src = (Path(__file__).resolve().parents[1] / "firmware" / "esp32c5-scanner" / "esp32c5-scanner.ino").read_text(
        encoding="utf-8")
    assert "setActiveScan(false)" in src and "WiFi.scanNetworks(false, true, true" in src
    assert "WIFI_BAND_MODE_AUTO" in src and 'set_country_code("FR", false)' in src
    for forbidden in ("softAP", "WiFi.begin(", "STA.begin()", "esp_wifi_80211_tx", "startAdvertising", "BLEAdvertising"):
        assert forbidden not in src
