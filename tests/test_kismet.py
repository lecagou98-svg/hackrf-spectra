"""Kismet : journal .kismet, JSON des appareils, lecture en direct par l'API, import dans la mission.

``data/kismet-appareils.json`` vient d'un vrai serveur Kismet 2026-10-R1 alimenté par des captures
simulées (adresses et noms inventés), réduit aux champs utiles.
"""

import io
import json
import os
import sqlite3
import struct
import time
import urllib.error
from pathlib import Path

import pytest

from hackrf_spectra.hw.kismet import FIELDS, KismetClient, KismetError, allowed, run_listen
from hackrf_spectra.inventory.model import Device
from hackrf_spectra.inventory.pistes import is_separated_tracker
from hackrf_spectra.inventory.readers import InventoryFileError, read_file

SAMPLE = Path(__file__).parent / "data" / "kismet-appareils.json"
CAM, CLIENT, WIRED = "24:0A:C4:12:34:56", "44:65:0D:AA:BB:CC", "B8:27:EB:01:02:03"
B = "kismet.device.base."


def devices():
    return json.loads(SAMPLE.read_text(encoding="utf-8"))


def by_mac(result):
    out = {}
    for o in result.observations:
        out.setdefault(o.mac, Device(o.mac, o.techno)).observations.append(o)
    return out


# -- JSON ----------------------------------------------------------------------------------------
def test_json_devices():
    res = read_file(SAMPLE)
    assert res.source == "Kismet"
    found = by_mac(res)
    cam = found[CAM]
    assert cam.techno == "WIFI_AP" and cam.names == ["cam-salon"] and cam.freqs_mhz == [2437]
    assert cam.best_rssi == -42 and cam.observations[0].canal == 6 and cam.piste is not None
    assert cam.last - cam.first == 19
    client = found[CLIENT]
    assert client.techno == "WIFI_CLIENT" and client.observations[0].ap == CAM
    assert found["F4:CA:E5:00:99:22"].freqs_mhz == [5955]      # 6 GHz : fréquence donnée par Kismet
    assert found["F4:CA:E5:00:11:33"].names == []               # SSID masqué : pas l'adresse en guise de nom
    headset = found["00:1A:7D:DA:71:13"]
    assert headset.techno == "BLE" and headset.names == ["Casque Lea"] and headset.company == "Apple, Inc."


def test_json_skips_what_was_never_received_by_radio():
    res = read_file(SAMPLE)
    found = by_mac(res)
    assert WIRED not in found and "DA:A1:19:01:02:03" not in found
    assert any("1 appareil(s) filaire(s)" in n for n in res.notes)
    assert any("1 adresse(s) citée(s)" in n for n in res.notes)


def test_trackers_recognised_by_kismet_are_flagged():
    found = by_mac(read_file(SAMPLE))
    labels = {m: d.piste.label for m, d in found.items() if d.techno == "BLE" and d.piste}
    assert "AirTag" in labels["D4:11:22:33:44:55"] and is_separated_tracker(found["D4:11:22:33:44:55"].piste)
    assert "SmartTag" in labels["C1:11:22:33:44:01"]
    assert "Tile" in labels["E1:11:22:33:44:02"]
    assert "Google" in labels["E2:11:22:33:44:03"] and is_separated_tracker(found["E2:11:22:33:44:03"].piste)
    assert "DULT" in labels["E3:11:22:33:44:04"] and is_separated_tracker(found["E3:11:22:33:44:04"].piste)
    assert labels["E4:11:22:33:44:05"] == "Chipolo"


def test_ekjson_clock_offset_and_other_radios(tmp_path):
    devs = devices() + [{B + "macaddr": "01:00:00:00:00:07", B + "phyname": "RTL433", B + "last_time": 5}]
    p = tmp_path / "k.ekjson"
    p.write_text("\n".join(json.dumps(d) for d in devs), encoding="utf-8")
    res, ref = read_file(p, clock_offset_s=100), read_file(SAMPLE)
    assert [o.t for o in res.observations] == [o.t - 100 for o in ref.observations]
    assert any("RTL433 (1)" in n for n in res.notes)


def test_clients_kept_when_the_source_gives_no_signal(tmp_path):
    devs = [d for d in devices() if d[B + "phyname"] == "IEEE802.11"]
    for d in devs:
        d.pop(B + "signal", None)
    p = tmp_path / "k.json"
    p.write_text(json.dumps(devs), encoding="utf-8")
    found = by_mac(read_file(p))
    assert CLIENT in found and found[CLIENT].best_rssi is None and WIRED not in found


# -- journal .kismet -----------------------------------------------------------------------------
def _mac(text):
    return bytes.fromhex(text.replace(":", ""))


def _radiotap(freq, dbm):
    fields = bytes([0, 2]) + struct.pack("<HHb", freq, 0x00A0, dbm) + b"\0"
    return struct.pack("<BBHI", 0, 0, 8 + len(fields), 0b101110) + fields


def _beacon(ap, ssid):
    return (struct.pack("<HH", 0x0080, 0) + b"\xff" * 6 + _mac(ap) * 2 + b"\0\0" + bytes(12) +
            bytes([0, len(ssid)]) + ssid)


def _from_ap(ap, source, dest):
    """Trame relayée par la box : l'émetteur radio est la box, pas ``source``."""
    return struct.pack("<HH", 0x0208, 0) + _mac(dest) + _mac(ap) + _mac(source) + bytes(60)


def _to_ap(ap, source):
    return struct.pack("<HH", 0x0108, 0) + _mac(ap) + _mac(source) + _mac(ap) + bytes(60)


def write_kismetdb(path, packets=True):
    devs = devices()
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE KISMET (kismet_version TEXT, db_version INT, db_module TEXT)")
    con.execute("CREATE TABLE devices (first_time INT, last_time INT, phyname TEXT, devmac TEXT, device BLOB)")
    con.execute("CREATE TABLE packets (ts_sec INT, ts_usec INT, phyname TEXT, sourcemac TEXT, signal INT, dlt INT, "
                "packet BLOB, error INT)")
    con.execute("CREATE TABLE data (ts_sec INT, ts_usec INT, phyname TEXT, devmac TEXT, json BLOB, signal INT)")
    con.executemany("INSERT INTO devices VALUES (0, 0, ?, ?, ?)",
                    [(d[B + "phyname"], d[B + "macaddr"], json.dumps(d).encode()) for d in devs])
    t0 = 1_798_870_000
    if packets:
        rows = []
        for k in range(4):        # une balise toutes les minutes
            rows.append((t0 + 60 * k, CAM, -40 - k, _radiotap(2437, -40 - k) + _beacon(CAM, b"cam-salon")))
        rows.append((t0 + 1, CLIENT, -52, _radiotap(2437, -52) + _to_ap(CAM, CLIENT)))
        rows.append((t0 + 170, CLIENT, -42, _radiotap(2437, -42) + _from_ap(CAM, CLIENT, WIRED)))
        rows.append((t0 + 2, WIRED, -42, _radiotap(2437, -42) + _from_ap(CAM, WIRED, CLIENT)))
        con.executemany("INSERT INTO packets VALUES (?, 0, 'IEEE802.11', ?, ?, 127, ?, 0)", rows)
        for t, level in ((5, -70), (6, -61), (100, -66)):
            con.execute("INSERT INTO data VALUES (?, 0, 'BTLE', 'D4:11:22:33:44:55', '{}', ?)", (t0 + t, level))
    con.commit()
    con.close()
    return t0


def test_kismetdb_dates_each_reception(tmp_path):
    p = tmp_path / "Salle réunion #1.kismet"      # accent, espace et « # » dans le nom
    t0 = write_kismetdb(p)
    res = read_file(p, clock_offset_s=10)
    found = by_mac(res)
    assert [round(o.t - t0 + 10) for o in found[CAM].observations] == [0, 60, 120, 170, 180]
    # La trame relayée à t0 + 170 est émise par la box : elle ne prouve pas que le client émettait encore.
    assert [round(o.t - t0 + 10) for o in found[CLIENT].observations] == [1]
    assert found[CLIENT].best_rssi == -52 and WIRED not in found
    tag = found["D4:11:22:33:44:55"]
    assert [(o.rssi, o.nombre) for o in tag.observations] == [(-61, 2), (-66, 1)]
    assert is_separated_tracker(tag.piste)


def test_kismetdb_without_packets_falls_back_to_first_and_last_time(tmp_path):
    p = tmp_path / "k.kismet"
    write_kismetdb(p, packets=False)
    res = read_file(p)
    assert len(by_mac(res)[CAM].observations) == 2
    assert any("première et dernière heure seulement" in n for n in res.notes)


def test_other_or_damaged_databases_are_refused(tmp_path):
    other = tmp_path / "autre.kismet"
    con = sqlite3.connect(other)
    con.execute("CREATE TABLE x (a INT)")
    con.commit()
    con.close()
    with pytest.raises(InventoryFileError, match="pas un journal Kismet"):
        read_file(other)
    bad = tmp_path / "abime.kismet"
    bad.write_bytes(b"SQLite format 3\x00" + b"\xff" * 5000)
    with pytest.raises(InventoryFileError, match="illisible"):
        read_file(bad)


# -- API en direct ---------------------------------------------------------------------------------
class FakeKismet:
    """Imite l'API : la caméra est réentendue à chaque relevé, le casque seulement avant l'écoute."""

    def __init__(self, ahead=0.0, fail=()):
        self.calls, self.now, self.ahead, self.fail = [], 1_798_880_000.0, ahead, set(fail)
        self.polls = 0

    def sleep(self, s):
        self.now += s

    def clock(self):
        return self.now

    def __call__(self, req, timeout=None):
        path = req.full_url.split(":2501", 1)[1]
        headers = dict(req.header_items())
        self.calls.append((req.get_method(), path, headers))
        if headers.get("Cookie") != "KISMET=ABC123" and headers.get("Authorization") != "Basic dTpw":
            raise urllib.error.HTTPError(req.full_url, 401, "Unauthorized", {}, None)
        server = self.now + self.ahead
        if path == "/system/timestamp.json":
            return io.BytesIO(json.dumps({"kismet.system.timestamp.sec": int(server),
                                          "kismet.system.timestamp.usec": int(server % 1 * 1e6)}).encode())
        self.polls += 1
        if self.polls in self.fail:
            raise urllib.error.URLError("coupure")
        assert json.loads(req.data)["fields"] == FIELDS
        out = []
        for d in devices():
            if d[B + "macaddr"] not in (CAM, "00:1A:7D:DA:71:13"):
                continue
            d[B + "last_time"] = int(server) if d[B + "macaddr"] == CAM else int(server) - 500
            # Forme simplifiée : le sous-champ demandé remonte au premier niveau, 0 s'il manque.
            d.update(d.pop("dot11.device", {"dot11.device.last_bssid": 0, "dot11.device.advertised_ssid_map": 0}))
            out.append(d)
        return io.BytesIO(json.dumps(out).encode())


def test_only_two_read_endpoints_are_allowed():
    assert allowed("GET", "/system/timestamp.json") and allowed("POST", "/devices/last-time/12/devices.json")
    for method, path in [("POST", "/session/set_password"), ("POST", "/auth/apikey/generate.cmd"),
                         ("POST", "/datasource/add_source.cmd"), ("POST", "/devices/by-key/X/set_name.cmd"),
                         ("GET", "/devices/last-time/12/devices.json"), ("GET", "/system/timestamp.json\n"),
                         ("POST", "/devices/last-time/1/../../x/devices.json")]:
        assert not allowed(method, path)
    fake = FakeKismet()
    with pytest.raises(KismetError, match="refusé"):
        KismetClient(opener=fake).request("POST", "/datasource/add_source.cmd", {})
    assert fake.calls == []
    with pytest.raises(KismetError, match="invalide"):
        KismetClient(host="kismet.local/../x")
    with pytest.raises(KismetError, match="invalide"):
        KismetClient().use_api_key("ABC\r\nX: y")


def listen(fake, seconds=20, **kw):
    c = KismetClient(opener=fake)
    c.use_api_key("ABC123")
    return run_listen(c, seconds, sleep=fake.sleep, clock=fake.clock, **kw)


def test_listen_keeps_only_devices_heard_meanwhile(tmp_path):
    fake = FakeKismet(ahead=3600)
    data, offset = listen(fake)
    assert offset == pytest.approx(3600)
    assert {c[:1] + (c[1].split("/")[1],) for c in fake.calls} == {("GET", "system"), ("POST", "devices")}
    p = tmp_path / "direct.json"
    p.write_text(json.dumps(data), encoding="utf-8")
    res = read_file(p, offset)
    found = by_mac(res)
    assert list(found) == [CAM] and found[CAM].names == ["cam-salon"]
    assert [o.t - 1_798_880_000 for o in res.observations] == [5, 10, 15, 20]   # à l'heure du PC


def test_listen_survives_a_short_cut_but_not_a_long_one():
    data, _ = listen(FakeKismet(fail={2}))
    assert len(data["releves"]) == 3
    with pytest.raises(KismetError, match="injoignable"):
        listen(FakeKismet(fail={1, 2, 3}))
    with pytest.raises(KismetError, match="interrompue"):
        listen(FakeKismet(), cancelled=lambda: True)


def test_dialog_imports_into_mission(tmp_path):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    QtWidgets = pytest.importorskip("PySide6.QtWidgets")
    from PySide6 import QtCore

    from hackrf_spectra.mission.model import Mission
    from hackrf_spectra.ui.kismet_dialog import KismetDialog

    QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    m = Mission.create(tmp_path, name="Kismet")
    ini = tmp_path / "s.ini"
    settings = QtCore.QSettings(str(ini), QtCore.QSettings.IniFormat)
    fake = FakeKismet(ahead=-90)
    fake.now = time.time()

    def do_import(path, zone, offset):
        rec, res = m.import_devices(path, zone, offset)
        return f"{rec.fichier} importé ({len(res.observations)} observations)."

    dlg = KismetDialog(None, ["Bureau"], "Bureau", do_import, settings=settings,
                       client_factory=lambda h, p: KismetClient(h, p, opener=fake),
                       listen=lambda c, s, **kw: run_listen(c, s, sleep=fake.sleep, clock=fake.clock, **kw))
    dlg.user.setText("u")
    dlg.password.setText("faux-mdp")
    assert dlg.start_listen() == ""
    dlg.wait()
    assert dlg.report.startswith("Échec") and "mot de passe" in dlg.report
    dlg.password.setText("p")
    dlg.duration.setValue(20)
    assert dlg.start_listen() == ""
    dlg.wait()
    assert "importé (4 observations)" in dlg.report and "retardait de 90 s" in dlg.report
    rec = m.inventory.imports[0]
    assert rec.source == "Kismet" and rec.zone == "Bureau" and rec.fichier.startswith("kismet-direct_")
    assert all(abs(o.t - fake.now) < 30 for o in m.inventory.observations)
    settings.sync()
    assert "faux-mdp" not in ini.read_text(encoding="utf-8")
