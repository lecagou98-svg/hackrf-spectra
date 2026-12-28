"""Traceurs BLE, caméras / modules Wi-Fi et voies montantes : pistes et alertes."""

import json

import pytest

from hackrf_spectra.dsp.regions import REGIONS
from hackrf_spectra.dsp.uplink import UPLINK_BANDS
from hackrf_spectra.inventory.model import Device, DeviceWhitelistEntry
from hackrf_spectra.inventory.pistes import (CAMERA, MODULE_CELL, MODULE_IOT, TRACEUR, ble_piste, is_separated_tracker,
                                             name_piste, parse_adv, service_owner, vendor_piste)
from hackrf_spectra.inventory.readers import BLE, WIFI_CLIENT, Observation, scanner_line_to_observation
from hackrf_spectra.inventory.vendors import oui_vendor
from hackrf_spectra.mission.compare import WhitelistEntry
from hackrf_spectra.mission.detections import device_detections
from hackrf_spectra.mission.model import Mission, Survey, iso_now
from hackrf_spectra.mission.timeline import ALARM_TRACKER, ALARM_UPLINK, build_timeline

T0 = 1_797_000_000.0

# Annonce Localiser d'Apple, état séparé : 1E FF 4C00 12 19 <état> <22 octets de clé> <bits> <indice>
KEY = "AA" * 22


def apple_separated(status: int) -> str:
    return f"1EFF4C001219{status:02X}{KEY}0300"


AIRTAG = apple_separated(0x10)
APPLE_NEARBY = "07FF4C0012022501"  # annonce courte (près du propriétaire)
SMARTTAG = "0303" + "5AFD" + "0816" + "5AFD" + "1122334455"
TILE = "0201060303EDFE"
GOOGLE_UTP = "0303AAFE" + "0816AAFE41" + "AABBCCDD"
GOOGLE_NORMAL = "0303AAFE" + "0816AAFE40" + "AABBCCDD"
EDDYSTONE_URL = "0303AAFE" + "0816AAFE10" + "AABBCCDD"
DULT_SEP = "0716B2FC0100" + "AABB"
DULT_NEAR = "0716B2FC0101" + "AABB"


def test_parse_adv_structures():
    info = parse_adv(SMARTTAG)
    assert info.uuids16 == (0xFD5A,) and info.data_for(0xFD5A) == bytes.fromhex("1122334455")
    info = parse_adv(AIRTAG)
    assert info.company == 0x004C and info.mfg[:2] == b"\x12\x19"
    assert parse_adv("zz") is None and parse_adv("") is None
    # Longueur qui dépasse : structure ignorée sans planter.
    assert parse_adv("05FF4C").company is None


@pytest.mark.parametrize("status,what,strong", [
    (0x10, "AirTag probable", True), (0x20, "autre marque", True), (0x30, "écouteurs", False),
    (0x00, "appareil Apple", False)])
def test_apple_findmy_separated_types(status, what, strong):
    p = ble_piste(apple_separated(status))
    assert p.kind == TRACEUR and what in p.label and "SÉPARÉ" in p.label and p.strong is strong
    assert is_separated_tracker(p) is strong


def test_other_trackers():
    near = ble_piste(APPLE_NEARBY)
    assert near.kind == TRACEUR and "près de son propriétaire" in near.label and not is_separated_tracker(near)
    assert "SmartTag (enregistré)" in ble_piste(SMARTTAG).label
    assert "Tile (activé)" in ble_piste(TILE).label and not is_separated_tracker(ble_piste(TILE))
    assert is_separated_tracker(ble_piste(GOOGLE_UTP))
    assert "Google" in ble_piste(GOOGLE_NORMAL).label and not is_separated_tracker(ble_piste(GOOGLE_NORMAL))
    assert ble_piste(EDDYSTONE_URL) is None  # balise Eddystone : pas un traceur
    assert is_separated_tracker(ble_piste(DULT_SEP)) and not is_separated_tracker(ble_piste(DULT_NEAR))
    assert ble_piste("0201060AFF4C0010050118") is None  # autre annonce Apple (pas Localiser)
    assert ble_piste("") is None


def test_member_uuids_from_bluetooth_sig():
    assert service_owner(0xFEED) == "Tile, Inc."
    assert service_owner(0xFD5A).startswith("Samsung Electronics")
    assert service_owner(0xFCB2) == "Apple Inc."


def test_vendor_and_name_pistes_use_real_ieee_names():
    for mac, kind in (("C0:56:E3:00:00:01", CAMERA),    # Hikvision
                      ("24:0A:C4:00:00:01", MODULE_IOT),  # Espressif
                      ("D8:1F:12:00:00:01", MODULE_IOT)):  # Tuya
        vendor = oui_vendor(mac)
        assert vendor, mac
        assert vendor_piste(vendor).kind == kind, (mac, vendor)
    assert vendor_piste("Quectel Wireless Solutions Co.,Ltd.").kind == MODULE_CELL
    assert vendor_piste("Apple, Inc.") is None and vendor_piste(None) is None
    assert name_piste(["EZVIZ_C6N"]).kind == CAMERA and name_piste(["Livebox-1234"]) is None
    assert name_piste(["IPC-salon"]) is not None and name_piste(["Freebox-camembert"]) is None


def test_scanner_line_keeps_raw_advertisement():
    o = scanner_line_to_observation({"type": "ble", "mac": "c4:12:34:56:78:9a", "addr": "random", "rssi": -50,
                                     "adv": AIRTAG.lower()}, T0)
    assert o.adv == AIRTAG
    assert Observation.from_json(json.loads(json.dumps(o.to_json()))).adv == AIRTAG
    bad = scanner_line_to_observation({"type": "ble", "mac": "c4:12:34:56:78:9a", "adv": "XYZ"}, T0)
    assert bad.adv == ""


def _tracker_device(adv=AIRTAG, zone="Véhicule"):
    return Device("F1:22:33:44:55:66", BLE, [Observation("F1:22:33:44:55:66", BLE, T0, -55, zone=zone,
                                                         source="Scanner M5StickC", ble_aleatoire=True, adv=adv)])


def test_device_summary_and_csv_show_pistes(tmp_path):
    d = _tracker_device()
    assert d.summary().startswith("BLE F1:22:33:44:55:66, ⚠ Traceur : réseau Localiser d'Apple, AirTag probable")
    cam = Device("C0:56:E3:00:00:01", WIFI_CLIENT, [Observation("C0:56:E3:00:00:01", WIFI_CLIENT, T0, -40)])
    assert "(⚠ piste : caméra)" in cam.summary()
    m = Mission.create(tmp_path, name="Pistes")
    m.inventory.observations += d.observations + cam.observations
    m.inventory._devices = None
    text = m.inventory.write_csv().read_text(encoding="utf-8-sig")
    assert "Piste (indicatif)" in text and "Caméra : Hikvision (préfixe MAC)" in text and "AirTag probable" in text


def test_separated_tracker_is_suspect_unless_whitelisted(tmp_path):
    m = Mission.create(tmp_path, name="Véhicule")
    m.inventory.observations += _tracker_device().observations
    m.inventory._devices = None
    det = device_detections(m.inventory)
    assert det[0]["statut"] == "SUSPECT" and "AirTag probable" in det[0]["commentaire"]
    wl = [DeviceWhitelistEntry("F1:22:33:44:55:66", None, "AirTag du client")]
    assert device_detections(m.inventory, wl)[0]["statut"] == "LEGITIME"


def test_tracker_alarm_without_reference(tmp_path):
    m = Mission.create(tmp_path, name="Véhicule")
    m.add_zone("Véhicule")
    m.inventory.observations += _tracker_device().observations
    m.inventory.observations.append(Observation("F1:22:33:44:55:66", BLE, T0 + 30, -50, zone="Véhicule",
                                                source="Scanner M5StickC", ble_aleatoire=True, adv=AIRTAG))
    m.inventory._devices = None
    tl = build_timeline(m, "Véhicule")
    alerts = tl.alerts()
    assert len(alerts) == 1 and alerts[0].alarm == ALARM_TRACKER and tl.reference_end is None
    assert "séparé" in alerts[0].alert_reason()


# -- voies montantes -----------------------------------------------------------------------------
def test_uplink_bands_are_terminal_only():
    uplink_band = REGIONS["FR"].uplink_band
    assert uplink_band(850e6).name.startswith("800") and uplink_band(1750e6).name.startswith("1800")
    assert uplink_band(878e6).techno == "GSM-R"
    for down in (770e6, 806e6, 940e6, 1840e6, 2140e6, 2650e6, 3600e6):
        assert uplink_band(down) is None, down
    assert {b.name.split()[0] for b in UPLINK_BANDS} >= {"700", "800", "900", "1800", "2,1", "2,6"}


def _survey(name, typ, t0, signals):
    return Survey(name=name, zone="Salle", type=typ, debut=iso_now(t0), fin=iso_now(t0 + 300),
                  frequenceMinHz=700_000_000, frequenceMaxHz=2_700_000_000, resolutionHz=100e3, signaux=signals)


def _sig(mhz, statut="INCONNU", comment=""):
    return {"frequenceHz": int(mhz * 1e6), "niveau": -40.0, "statut": statut, "commentaire": comment}


def test_uplink_alarm_only_after_phone_free_declaration(tmp_path):
    m = Mission.create(tmp_path, name="Montantes")
    m.add_zone("Salle")
    m.add_survey(_survey("ref", "REFERENCE", T0, [_sig(1747.4), _sig(2440)]))
    tl = build_timeline(m, "Salle")
    assert not [e for e in tl.events if e.alarm]  # pas de déclaration : rien de plus que d'habitude
    m.set_phone_free("salle", True, iso_now(T0 + 900))
    assert Mission.open(m.folder).phone_free_since("Salle") == iso_now(T0 + 900)
    m.add_survey(_survey("ctrl", "CONTROLE", T0 + 1200,
                         [_sig(1747.5, comment="déjà présent dans la référence"), _sig(2440), _sig(1840)]))
    tl = build_timeline(m, "Salle")
    alarms = [e for e in tl.alerts() if e.alarm == ALARM_UPLINK]
    # Le téléphone vu à la référence (avant la déclaration) n'alerte pas ; au contrôle, si.
    assert len(alarms) == 1 and abs(alarms[0].freq_hz - 1747.5e6) < 1e3
    assert "pièce est déclarée sans téléphone actif" in alarms[0].detail
    # 2,4 GHz et voie descendante 1840 MHz : pas de voie montante.
    assert all(abs(e.freq_hz - 1747.5e6) < 1e6 for e in tl.events if e.alarm)
    # Liste blanche (ex. passerelle 4G du client déclarée) : plus d'alerte.
    m.whitelist.append(WhitelistEntry(1747.5e6, 1e6, "Routeur 4G du client"))
    assert not [e for e in build_timeline(m, "Salle").alerts() if e.alarm]
    m.set_phone_free("Salle", False)
    assert m.phone_free_since("Salle") is None


def test_scanner_dialog_puts_trackers_first(tmp_path):
    import os
    import threading

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    QtWidgets = pytest.importorskip("PySide6.QtWidgets")
    from hackrf_spectra.ui.m5stick_dialog import M5StickDialog

    QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    lines = (b'{"type":"wifi","mac":"24:0a:c4:12:34:56","ssid":"box","rssi":-30,"ch":6}\n'
             b'{"type":"ble","mac":"f1:22:33:44:55:66","addr":"random","rssi":-80,"mfg":76,"adv":"'
             + AIRTAG.encode() + b'"}\n')

    class Port:
        def __init__(self):
            self.chunks, self.done = [lines], threading.Event()

        def read(self, n):
            if self.chunks:
                return self.chunks.pop(0)
            self.done.set()
            return b""

        def close(self):
            pass

    port = Port()
    dlg = M5StickDialog(None, ["Véhicule"], "Véhicule", tmp_path, lambda *a: "ok", port_factory=lambda n: port,
                        list_ports=lambda: [("COM6", "USB")])
    dlg.start_button.setChecked(True)
    assert port.done.wait(2)
    dlg.refresh()
    first = dlg.device_list.item(0).text()
    assert first.startswith("⚠ Traceur : réseau Localiser d'Apple, AirTag probable") and "1 traceur(s)" in dlg.status.text()
    dlg.receiver.stop()
    dlg.receiver = None
    dlg.close()
