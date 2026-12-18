"""Inventaire Wi-Fi / Bluetooth : lecture des fichiers des outils, fabricants, corrélation, export."""

import datetime as dt
import json
import struct

import pytest

from hackrf_spectra.inventory.model import (DeviceWhitelistEntry, Device, Inventory, band_relation)
from hackrf_spectra.inventory.readers import (BLE, BT, WIFI_AP, WIFI_CLIENT, InventoryFileError, Observation,
                                              read_file, read_pcap, read_pineapple_json, read_wigle_csv,
                                              wifi_channel_to_mhz)
from hackrf_spectra.inventory.vendors import (bt_company, describe_address, is_locally_administered,
                                              normalize_mac, oui_vendor)
from hackrf_spectra.mission.intelliris import validate_manifest
from hackrf_spectra.mission.model import Mission, Survey

T0 = dt.datetime(2026, 12, 14, 9, 30, tzinfo=dt.timezone.utc).timestamp()


# -- adresses et fabricants ------------------------------------------------------------------
@pytest.mark.parametrize("text, mac", [
    ("24:0a:c4:12:34:56", "24:0A:C4:12:34:56"),
    ("24-0A-C4-12-34-56", "24:0A:C4:12:34:56"),
    ("240a.c412.3456", "24:0A:C4:12:34:56"),
    ("240ac4123456", "24:0A:C4:12:34:56"),
    ("24:0A:C4:12:34", None),
    ("208_01_1234", None),
])
def test_normalize_mac(text, mac):
    assert normalize_mac(text) == mac


def test_offline_vendor_lists():
    assert oui_vendor("24:0A:C4:12:34:56") == "Espressif Inc."
    assert oui_vendor("02:00:00:00:00:01") is None
    assert bt_company(76) == "Apple, Inc." and bt_company("117").startswith("Samsung")
    assert bt_company(None) is None


def test_private_addresses_have_no_vendor():
    assert is_locally_administered("DA:A1:19:00:00:01") and not is_locally_administered("24:0A:C4:00:00:01")
    assert describe_address("DA:A1:19:00:00:01", WIFI_CLIENT) == (None, "privée (aléatoire)")
    assert describe_address("24:0A:C4:00:00:01", WIFI_CLIENT) == ("Espressif Inc.", "publique")
    vendor, kind = describe_address("C4:12:34:56:78:9A", BLE)  # bits de tête 11 : aléatoire statique
    assert "aléatoire statique" in kind or vendor
    assert describe_address("5A:12:34:56:78:9A", BLE)[1].startswith("privée aléatoire")


# -- Pineapple Mark VII (schéma de hak5/mk7-docs, docs/rest/recon/recon.md) ---------------------
PINEAPPLE = {
    "APResults": [
        {"ssid": "cam-4821", "bssid": "24:0a:c4:12:34:56", "encryption": 0, "hidden": 0, "wps": 0, "channel": 6,
         "signal": -41, "data": 10, "last_seen": int(T0 + 30), "probes": 0,
         "clients": [{"client_mac": "da:a1:19:00:00:01", "ap_mac": "24:0a:c4:12:34:56", "ap_channel": 6,
                      "data": 3, "broadcast_probes": 0, "direct_probes": 0, "last_seen": int(T0 + 40)}]},
        {"ssid": "", "bssid": "3c:5a:b4:00:00:01", "encryption": 2, "hidden": 1, "channel": 44, "signal": -70,
         "last_seen": int(T0 - 3600), "clients": None},
    ],
    "UnassociatedClientResults": [{"client_mac": "f4:f5:d8:00:00:02", "ap_mac": "FF:FF:FF:FF:FF:FF",
                                   "last_seen": str(int(T0 + 50))}],
    "OutOfRangeClientResults": [],
}


def test_pineapple_recon_json():
    r = read_pineapple_json(PINEAPPLE, clock_offset_s=10)
    by = {(o.mac, o.techno): o for o in r.observations}
    ap = by[("24:0A:C4:12:34:56", WIFI_AP)]
    assert (ap.nom, ap.rssi, ap.canal, ap.freq_mhz, ap.t) == ("cam-4821", -41, 6, 2437, T0 + 20)
    cl = by[("DA:A1:19:00:00:01", WIFI_CLIENT)]
    assert cl.ap == "24:0A:C4:12:34:56" and cl.freq_mhz == 2437
    assert by[("3C:5A:B4:00:00:01", WIFI_AP)].nom == "" and by[("3C:5A:B4:00:00:01", WIFI_AP)].freq_mhz == 5220
    un = by[("F4:F5:D8:00:00:02", WIFI_CLIENT)]
    assert un.ap is None and un.t == T0 + 40
    # Variante de l'outil de rapport.
    assert len(read_pineapple_json({"ReconResult": PINEAPPLE}).observations) == 4
    with pytest.raises(InventoryFileError):
        read_pineapple_json({"autre": 1})


# -- WiGLE (WigleWifi-1.6, FirstSeen en UTC) -------------------------------------------------------
WIGLE = (
    "WigleWifi-1.6,appRelease=2.80,model=Pixel 7,release=14,device=panther,display=x,board=x,brand=google,"
    "star=Sol,body=3,subBody=0\n"
    "MAC,SSID,AuthMode,FirstSeen,Channel,Frequency,RSSI,CurrentLatitude,CurrentLongitude,AltitudeMeters,"
    "AccuracyMeters,RCOIs,MfgrId,Type\n"
    "24:0a:c4:12:34:56,cam-4821,[WPA2-PSK-CCMP][ESS],2026-12-14 09:30:20,6,2437,-45,45.7,4.8,170,5,,,WIFI\n"
    "c4:12:34:56:78:9a,Tile,Misc [LE],2026-12-14 09:31:00,0,,-62,45.7,4.8,170,5,,76,BLE\n"
    "00:1a:7d:da:71:13,Casque,Headphones [BR/EDR],2026-12-14 09:31:10,0,,-70,45.7,4.8,170,5,,,BT\n"
    "208_01_12345678_123,Orange F,LTE;fr,2026-12-14 09:31:20,1300,1815,-95,45.7,4.8,170,5,,,LTE\n"
    "pas-une-mac,x,x,2026-12-14 09:31:20,0,,-95,0,0,0,0,,,BLE\n"
)


def test_wigle_csv():
    r = read_wigle_csv(WIGLE)
    by = {o.techno: o for o in r.observations}
    assert set(by) == {WIFI_AP, BLE, BT}
    assert by[WIFI_AP].t == T0 + 20 and by[WIFI_AP].freq_mhz == 2437
    assert by[BLE].nom == "Tile" and by[BLE].fabricant_id == 76 and by[BLE].rssi == -62
    assert r.ignored_cells == 1 and r.ignored_rows == 1
    assert "antennes de l'opérateur" in r.notes[0]
    with pytest.raises(InventoryFileError):
        read_wigle_csv("MAC,SSID\n")


# -- pcap du Coconut (radiotap) ---------------------------------------------------------------------
def _radiotap(freq, rssi):
    present = (1 << 1) | (1 << 3) | (1 << 5)  # flags, channel, antsignal
    body = struct.pack("<B", 0) + b"\x00" + struct.pack("<HH", freq, 0x00A0) + struct.pack("<b", rssi)
    return struct.pack("<BBHI", 0, 0, 8 + len(body), present) + body


def _mac(text):
    return bytes(int(x, 16) for x in text.split(":"))


def _beacon(bssid, ssid):
    hdr = struct.pack("<HH", 0x0080, 0) + b"\xff" * 6 + _mac(bssid) + _mac(bssid) + b"\x00\x00"
    fixed = b"\x00" * 8 + b"\x64\x00" + b"\x01\x04"
    return hdr + fixed + bytes([0, len(ssid)]) + ssid.encode()


def _probe_req(sta, ssid):
    hdr = struct.pack("<HH", 0x0040, 0) + b"\xff" * 6 + _mac(sta) + b"\xff" * 6 + b"\x00\x00"
    return hdr + bytes([0, len(ssid)]) + ssid.encode()


def _data_to_ap(sta, bssid):
    return struct.pack("<HH", 0x0108, 0) + _mac(bssid) + _mac(sta) + _mac(bssid) + b"\x00\x00" + b"\xaa" * 8


def _pcap(packets, linktype=127):
    out = struct.pack("<IHHiIII", 0xA1B2C3D4, 2, 4, 0, 0, 8192, linktype)
    for t, pkt in packets:
        out += struct.pack("<IIII", int(t), int((t % 1) * 1e6), len(pkt), len(pkt)) + pkt
    return out


def test_coconut_pcap(tmp_path):
    pkts = [
        (T0, _radiotap(2437, -50) + _beacon("24:0a:c4:12:34:56", "cam-4821")),
        (T0 + 1, _radiotap(2437, -44) + _beacon("24:0a:c4:12:34:56", "cam-4821")),
        (T0 + 2, _radiotap(2412, -60) + _probe_req("da:a1:19:00:00:01", "Maison")),
        (T0 + 3, _radiotap(2437, -55) + _data_to_ap("f4:f5:d8:00:00:02", "24:0a:c4:12:34:56")),
        (T0 + 4, b"\x00\x00"),  # trame tronquée
    ]
    r = read_pcap(_pcap(pkts), clock_offset_s=2)
    by = {(o.mac, o.techno): o for o in r.observations}
    ap = by[("24:0A:C4:12:34:56", WIFI_AP)]
    assert (ap.nom, ap.rssi, ap.nombre, ap.freq_mhz, ap.canal, ap.t) == ("cam-4821", -44, 2, 2437, 6, T0 - 2)
    assert by[("DA:A1:19:00:00:01", WIFI_CLIENT)].nom == "Maison"
    assert by[("F4:F5:D8:00:00:02", WIFI_CLIENT)].ap == "24:0A:C4:12:34:56"
    p = tmp_path / "coconut.pcap"
    p.write_bytes(_pcap(pkts))
    assert read_file(p).source == "WiFi Coconut"
    # Capture 802.11 sans radiotap (--plain-dot11).
    plain = read_pcap(_pcap([(T0, _beacon("24:0a:c4:12:34:56", "x"))], linktype=105))
    assert plain.observations[0].rssi is None and plain.observations[0].nom == "x"


def test_unsupported_files(tmp_path):
    p = tmp_path / "x.pcapng"
    p.write_bytes(b"\x0a\x0d\x0d\x0a" + b"\x00" * 40)
    with pytest.raises(InventoryFileError, match="pcapng"):
        read_file(p)
    q = tmp_path / "eth.pcap"
    q.write_bytes(_pcap([], linktype=1))
    with pytest.raises(InventoryFileError, match="802.11"):
        read_file(q)
    z = tmp_path / "x.csv"
    z.write_text("a;b\n1;2\n", encoding="utf-8")
    with pytest.raises(InventoryFileError, match="non reconnu"):
        read_file(z)


def test_wifi_channels():
    assert [wifi_channel_to_mhz(c) for c in (1, 6, 13, 14, 36, 149, 0, None)] == \
        [2412, 2437, 2472, 2484, 5180, 5745, None, None]


# -- corrélation -------------------------------------------------------------------------------------
def _dev(techno, freq=None, mac="24:0A:C4:12:34:56"):
    return Device(mac, techno, [Observation(mac, techno, T0, -50, "", freq)])


def test_band_relation():
    assert band_relation(2437.5e6, _dev(WIFI_AP, 2437)) == "même canal"
    assert band_relation(2412e6, _dev(WIFI_AP, 2437)) == "même bande"
    assert band_relation(5180e6, _dev(WIFI_AP, 2437)) == ""
    assert band_relation(2402e6, _dev(BLE)) == "même bande"
    assert band_relation(1747e6, _dev(BLE)) == ""
    assert band_relation(1747e6, _dev(WIFI_CLIENT)) == ""


def test_whitelist_entry_parse():
    assert DeviceWhitelistEntry.parse("24-0a-c4-12-34-56", "Box").mac == "24:0A:C4:12:34:56"
    e = DeviceWhitelistEntry.parse("Livebox-1234", "Box")
    assert e.mac is None and e.matches("AA:AA:AA:AA:AA:AA", ["livebox-1234"])
    with pytest.raises(ValueError):
        DeviceWhitelistEntry.parse("  ", "x")


def test_signal_comment_is_bounded():
    devices = [Device(f"24:0A:C4:00:00:{k:02X}", WIFI_AP,
                      [Observation(f"24:0A:C4:00:00:{k:02X}", WIFI_AP, T0, -40 - k, f"reseau-{k}", 2437)])
               for k in range(40)]
    text = Inventory.signal_comment(2437e6, devices)
    assert len(text) <= 500 and text.startswith("Présents (±2 min)") and "autre(s)" in text
    assert ("[même canal] Wi-Fi AP 24:0A:C4:00:00:00, Espressif Inc. (piste : module connecté), « reseau-0 », "
            "-40 dBm") in text
    assert Inventory.signal_comment(2437e6, []) == ""


def _survey(zone="Bureau", start=T0, minutes=5, signals=None):
    iso = lambda t: dt.datetime.fromtimestamp(t, dt.timezone.utc).isoformat(timespec="seconds")  # noqa: E731
    return Survey(name=f"releve-{zone}-{int(start)}", zone=zone, type="CONTROLE", debut=iso(start),
                  fin=iso(start + minutes * 60), frequenceMinHz=2_400_000_000, frequenceMaxHz=2_500_000_000,
                  resolutionHz=100000, signaux=signals or [], image=None, donnees=None)


def _write(tmp_path, name, text):
    p = tmp_path / name
    p.write_text(text, encoding="utf-8")
    return p


def test_mission_import_correlation_and_export(tmp_path):
    m = Mission.create(tmp_path, name="Essai inventaire")
    pine = _write(tmp_path, "recon.json", json.dumps(PINEAPPLE))
    wig = _write(tmp_path, "WigleWifi_20261214.csv", WIGLE)
    rec, res = m.import_devices(pine, "Bureau", clock_offset_s=0)
    assert rec.source == "Pineapple Recon" and rec.observations == 4
    assert (m.folder / "inventaire" / "recon.json").exists() and len(rec.sha256) == 64
    m.import_devices(wig, "Bureau")
    m.import_devices(wig, "Salle de réunion")
    with pytest.raises(ValueError, match="déjà été importé"):
        m.import_devices(wig, "bureau")
    assert "Salle de réunion" in m.zones

    signals = [{"frequenceHz": 2437.2e6, "niveau": -20.0, "statut": "SUSPECT", "commentaire": "nouveau : +12 dB"},
               {"frequenceHz": 1747.2e6, "niveau": -30.0, "statut": "SUSPECT", "commentaire": ""},
               {"frequenceHz": 2462e6, "niveau": -25.0, "statut": "LEGITIME", "commentaire": "Box"}]
    s = _survey(signals=signals)
    m.surveys.append(s)
    present = {d.mac for d in m.devices_for_survey(s)}
    # Le point d'accès vu une heure avant n'est pas « présent » ; la cellule LTE n'est pas un appareil.
    assert "3C:5A:B4:00:00:01" not in present
    assert {"24:0A:C4:12:34:56", "DA:A1:19:00:00:01", "C4:12:34:56:78:9A", "00:1A:7D:DA:71:13"} <= present
    entry = s.exchange_entry(m.devices_comment)
    by_f = {round(x["frequenceHz"] / 1e6): x for x in entry["signaux"]}
    assert by_f[2437]["commentaire"].startswith("nouveau : +12 dB | Présents (±2 min) : [même canal] Wi-Fi AP 24:0A:C4:12:34:56")
    assert "BLE C4:12:34:56:78:9A" in by_f[1747]["commentaire"] and "annonce Apple, Inc." in by_f[1747]["commentaire"]
    assert by_f[2462]["commentaire"] == "Box"  # légitime : rien ajouté
    assert all(len(x["commentaire"]) <= 500 for x in entry["signaux"])

    # Une autre zone ne voit pas les appareils du bureau importés par le Pineapple.
    other = _survey("Salle de réunion")
    assert "DA:A1:19:00:00:01" not in {d.mac for d in m.devices_for_survey(other)}

    # Liste blanche par MAC et par nom.
    m.add_device_whitelist(DeviceWhitelistEntry.parse("24:0A:C4:12:34:56", "Caméra du client"))
    m.add_device_whitelist(DeviceWhitelistEntry.parse("tile", "Tile de l'occupant"))
    present = {d.mac for d in m.devices_for_survey(s)}
    assert "24:0A:C4:12:34:56" not in present and "C4:12:34:56:78:9A" not in present

    # Fenêtre élargie : le point d'accès vu une heure avant devient présent.
    m.window_s = 2 * 3600
    assert "3C:5A:B4:00:00:01" in {d.mac for d in m.devices_for_survey(s)}
    m.window_s = 120
    m.save()

    # Fichiers produits et relecture.
    csv_text = (m.folder / "inventaire-appareils.csv").read_text(encoding="utf-8-sig")
    assert "Espressif Inc." in csv_text and "Caméra du client" in csv_text and "privée (aléatoire)" in csv_text
    summary = (m.folder / "synthese-signaux.csv").read_text(encoding="utf-8-sig")
    assert "Appareils Wi-Fi / Bluetooth présents" in summary.splitlines()[0]
    again = Mission.open(m.folder)
    assert len(again.device_whitelist) == 2 and len(again.inventory.imports) == 3
    assert len(again.inventory.observations) == len(m.inventory.observations)


def test_export_manifest_v2_with_detections(tmp_path):
    m = Mission.create(tmp_path, name="Export")
    m.import_devices(_write(tmp_path, "w.csv", WIGLE), "Bureau")
    s = _survey(signals=[{"frequenceHz": 2437e6, "niveau": -20.0, "statut": "SUSPECT", "commentaire": "x" * 480}])
    png = m.surveys_dir / "r.png"
    png.write_bytes(b"\x89PNG\r\n\x1a\n")
    s.image = "r.png"
    m.add_survey(s)
    folder = m.export()[0]
    manifest = json.loads((folder / "manifeste.json").read_text(encoding="utf-8"))
    assert validate_manifest(manifest) == [] and manifest["version"] == 2
    assert manifest["detections"] and all(d["zone"] == "Bureau" for d in manifest["detections"])
    comment = manifest["releves"][0]["signaux"][0]["commentaire"]
    assert len(comment) <= 500 and "Présents" in comment
    # Sans les détections (Intelliris ancien) : version 1, comme avant.
    folder = m.export(include_detections=False, when=dt.datetime(2030, 1, 1))[0]
    manifest = json.loads((folder / "manifeste.json").read_text(encoding="utf-8"))
    assert manifest["version"] == 1 and "detections" not in manifest and validate_manifest(manifest) == []


def test_detections_from_inventory_and_flipper(tmp_path):
    m = Mission.create(tmp_path, name="Détections")
    m.import_devices(_write(tmp_path, "recon.json", json.dumps(PINEAPPLE)), "Bureau")
    m.import_devices(_write(tmp_path, "w.csv", WIGLE), "Salle de réunion")
    m.add_device_whitelist(DeviceWhitelistEntry.parse("24:0A:C4:12:34:56", "Caméra du client"))
    (m.folder / "flipper-subghz.csv").write_text(
        "\ufeffDate et heure;Zone;Fréquence (MHz);Protocole;Détail\n"
        "2026-12-14T09:40:00+01:00;Bureau;433,920;Nice FloR-S 52bit;Key:0x287228A2A9571 | Sn:1DC6387 Cnt:19F9 Btn:02\n"
        "2026-12-14T09:41:00+01:00;Bureau;433,920;Nice FloR-S 52bit;Key:0x11111111 | Sn:1DC6387 Cnt:19FA Btn:02\n"
        "2026-12-14T09:42:00+01:00;Bureau;433,920;Princeton 24bit;Key:0x00ABCD | Te:350us\n"
        "2026-12-14T09:43:00+01:00;Couloir;868,350;Princeton 24bit;Key:0x00ABCD\n"
        "pas une date;Bureau;433,920;X;Y\n", encoding="utf-8")
    det = m.detections()
    assert validate_manifest({"format": "hackrf-spectra-releves", "version": 2, "releves": [], "detections": det}) == []
    by = {(d["zone"], d["identifiant"]): d for d in det}
    cam = by[("Bureau", "24:0A:C4:12:34:56")]
    assert cam["statut"] == "LEGITIME" and "Caméra du client" in cam["commentaire"]
    assert cam["technologie"] == "WIFI_AP" and cam["fabricant"].startswith("Espressif") and cam["nom"] == "cam-4821"
    assert cam["frequenceHz"] == 2_437_000_000 and cam["niveauDbm"] == -41 and cam["source"] == "Pineapple Recon"
    # Code tournant : un seul appareil grâce au numéro de série.
    nice = by[("Bureau", "Nice FloR-S 52bit Sn:1DC6387")]
    assert nice["observations"] == 2 and nice["technologie"] == "SUBGHZ" and nice["frequenceHz"] == 433_920_000
    assert nice["premierVu"] == "2026-12-14T09:40:00+01:00" and nice["dernierVu"] == "2026-12-14T09:41:00+01:00"
    assert "Cnt:19FA" in nice["commentaire"] and nice["statut"] == "INCONNU"
    assert "code tournant" in nice["commentaire"]   # identification du type (réception seule)
    assert ("Bureau", "Princeton 24bit Key:00ABCD") in by and ("Couloir", "Princeton 24bit Key:00ABCD") in by
    assert "code fixe" in by[("Bureau", "Princeton 24bit Key:00ABCD")]["commentaire"]
    # Liste blanche par nom de protocole : la télécommande du client devient LEGITIME.
    m.add_device_whitelist(DeviceWhitelistEntry(None, "Nice FloR-S 52bit", "Portail du client"))
    nice2 = {(d["zone"], d["identifiant"]): d for d in m.detections()}[("Bureau", "Nice FloR-S 52bit Sn:1DC6387")]
    assert nice2["statut"] == "LEGITIME" and "Portail du client" in nice2["commentaire"]
    # Le légitime passe après les inconnus de la même zone.
    bureau = [d for d in det if d["zone"] == "Bureau"]
    assert bureau[-1]["statut"] == "LEGITIME"
    # Filtre par zone (export d'une partie des relevés).
    assert {d["zone"] for d in m.detections({"salle de réunion"})} == {"Salle de réunion"}
    # Paquet sans relevé : détections seules.
    folder = m.export()[0]
    manifest = json.loads((folder / "manifeste.json").read_text(encoding="utf-8"))
    assert manifest["version"] == 2 and manifest["releves"] == [] and len(manifest["detections"]) == len(det)
    assert sorted(p.name for p in folder.iterdir()) == ["manifeste.json"]


def test_validator_detections():
    base = {"zone": "B", "source": "Flipper Zero", "technologie": "SUBGHZ", "identifiant": "X",
            "premierVu": "2026-12-14T09:00:00+01:00", "statut": "INCONNU"}
    ok = {"format": "hackrf-spectra-releves", "version": 2, "releves": [], "detections": [base]}
    assert validate_manifest(ok) == []
    assert validate_manifest({**ok, "version": 1}) != []  # détections refusées en v1
    assert validate_manifest({**ok, "detections": []}) != []  # ni relevé ni détection
    bad = {**base, "technologie": "LTE", "premierVu": "2026-12-14T09:00:00", "observations": 0}
    assert len(validate_manifest({**ok, "detections": [bad]})) == 3
    assert any("double" in e for e in validate_manifest({**ok, "detections": [base, dict(base, identifiant="x")]}))


def test_old_mission_without_inventory_opens(tmp_path):
    m = Mission.create(tmp_path, name="Ancienne")
    data = json.loads((m.folder / "mission.json").read_text(encoding="utf-8"))
    for k in ("listeBlancheAppareils", "fenetreAppareilsS"):
        data.pop(k)
    (m.folder / "mission.json").write_text(json.dumps(data), encoding="utf-8")
    again = Mission.open(m.folder)
    assert again.device_whitelist == [] and again.window_s == 120
    assert again.devices_for_survey(_survey()) == [] and again.write_inventory() is None


def test_new_mission_never_created_inside_another(tmp_path):
    first = Mission.create(tmp_path, name="Chambre")
    # Dossier de la mission précédente (ou un de ses sous-dossiers) choisi par erreur.
    second = Mission.create(first.folder / "releves", name="Salon")
    assert second.folder.parent == tmp_path
    third = Mission.create(first.folder, name="Salon")
    assert third.folder.parent == tmp_path and third.folder != second.folder
