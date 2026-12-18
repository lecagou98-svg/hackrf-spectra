"""Chronologie par pièce : HackRF, Wi-Fi / BLE (Pineapple, M5StickC), Flipper, et alertes."""

import csv
import os
import time

import pytest

from hackrf_spectra.inventory.model import DeviceWhitelistEntry
from hackrf_spectra.inventory.readers import BLE, WIFI_AP, WIFI_CLIENT, Observation
from hackrf_spectra.mission.compare import WhitelistEntry
from hackrf_spectra.mission.model import Mission, Survey, iso_now
from hackrf_spectra.mission.timeline import (LEGITIME, NON_COMPARE, NOUVEAU, REFERENCE, SRC_FLIPPER_RX,
                                             SRC_FLIPPER_SWEEP, SRC_HACKRF, SRC_HACKRF_LIVE, build_timeline,
                                             write_timeline_csv)

T0 = 1_797_000_000.0  # heure Unix fixe (décembre 2026)


def _survey(name, zone, typ, t0, t1, signals, reference=None):
    return Survey(name=name, zone=zone, type=typ, debut=iso_now(t0), fin=iso_now(t1), frequenceMinHz=1_000_000,
                  frequenceMaxHz=6_000_000_000, resolutionHz=100e3, signaux=signals, reference=reference)


def _sig(mhz, level, statut, comment=""):
    return {"frequenceHz": int(mhz * 1e6), "niveau": level, "statut": statut, "commentaire": comment}


def _obs(mission, mac, techno, t, zone, rssi=-60, nom="", source="Scanner M5StickC", **kw):
    mission.inventory.observations.append(Observation(mac=mac, techno=techno, t=t, rssi=rssi, nom=nom, zone=zone,
                                                      source=source, **kw))
    mission.inventory._devices = None


def _flipper_rx(mission, t, zone, mhz, proto, detail=""):
    path = mission.folder / "flipper-subghz.csv"
    new = not path.exists()
    with open(path, "a", newline="", encoding="utf-8-sig" if new else "utf-8") as f:
        w = csv.writer(f, delimiter=";")
        if new:
            w.writerow(["Date et heure", "Zone", "Fréquence (MHz)", "Protocole", "Détail"])
        w.writerow([iso_now(t), zone, f"{mhz:.3f}".replace(".", ","), proto, detail])


def _flipper_sweep(mission, t, zone, mhz, level):
    path = mission.folder / "flipper-balayage.csv"
    new = not path.exists()
    with open(path, "a", newline="", encoding="utf-8-sig" if new else "utf-8") as f:
        w = csv.writer(f, delimiter=";")
        if new:
            w.writerow(["Date et heure", "Zone", "Fréquence (MHz)", "Niveau max (dBm)", "Niveau moyen (dBm)",
                        "Mesures"])
        w.writerow([iso_now(t), zone, f"{mhz:.3f}".replace(".", ","), f"{level:.1f}".replace(".", ","),
                    f"{level - 5:.1f}".replace(".", ","), 10])


@pytest.fixture
def mission(tmp_path):
    m = Mission.create(tmp_path, name="Essai chronologie")
    m.add_zone("Bureau")
    # Empreinte de référence : 10 min, deux signaux (box Wi-Fi, émetteur inconnu à 868 MHz).
    m.add_survey(_survey("ref", "Bureau", "REFERENCE", T0, T0 + 600,
                         [_sig(2437, -20, "INCONNU"), _sig(868.3, -55, "INCONNU")]))
    return m


def _by(tl, source=None, label_part=None):
    return [e for e in tl.events if (source is None or e.source == source)
            and (label_part is None or label_part in e.label)]


def test_hackrf_surveys_reference_new_and_whitelist(mission):
    mission.whitelist.append(WhitelistEntry(2437e6, 5e6, "Box Wi-Fi du client"))
    mission.add_survey(_survey("ctrl1", "Bureau", "CONTROLE", T0 + 1800, T0 + 2400, [
        _sig(2437, -21, "INCONNU", "déjà présent dans la référence"),
        _sig(868.3, -54, "INCONNU", "déjà présent dans la référence"),
        _sig(433.92, -40, "SUSPECT", "nouveau : +30,0 dB par rapport à la référence")], reference="ref.csv"))
    mission.add_survey(_survey("ctrl2", "Bureau", "CONTROLE", T0 + 3600, T0 + 4200, [
        _sig(433.95, -41, "SUSPECT", "nouveau")], reference="ref.csv"))
    tl = build_timeline(mission, "Bureau")
    assert tl.reference_name == "ref" and tl.reference_end == pytest.approx(T0 + 600 + mission.window_s, abs=1)
    box = _by(tl, SRC_HACKRF, "2437")
    assert {e.status for e in box} == {LEGITIME}
    assert [e.status for e in _by(tl, SRC_HACKRF, "868")] == [REFERENCE, REFERENCE]
    new = _by(tl, SRC_HACKRF, "433,9")
    assert [e.status for e in new] == [NOUVEAU, NOUVEAU]
    # Le même émetteur revu au contrôle suivant (30 kHz plus loin) n'alerte qu'une fois.
    assert [e.first for e in new] == [True, False]
    assert [e.label for e in tl.alerts()] == ["433,920 MHz"]


def test_stronger_than_reference_is_a_separate_alert(mission):
    mission.add_survey(_survey("ctrl", "Bureau", "CONTROLE", T0 + 1800, T0 + 2400, [
        _sig(868.3, -30, "SUSPECT", "nouveau : +25,0 dB par rapport à la référence")], reference="ref.csv"))
    tl = build_timeline(mission, "Bureau")
    assert [e.label for e in tl.alerts()] == ["868,300 MHz"]


def test_no_reference_means_no_alert(tmp_path):
    m = Mission.create(tmp_path, name="Sans référence")
    m.add_survey(_survey("ctrl", "Cuisine", "CONTROLE", T0, T0 + 60, [_sig(433.92, -40, "INCONNU")]))
    _obs(m, "24:0A:C4:12:34:56", WIFI_AP, T0 + 30, "Cuisine", nom="cam-123")
    tl = build_timeline(m, "Cuisine")
    assert tl.reference_end is None and not tl.alerts()
    assert {e.status for e in tl.events} == {NON_COMPARE}


def test_devices_new_after_reference_and_rotating(mission):
    _obs(mission, "AA:BB:CC:00:00:01", WIFI_AP, T0 + 100, "Bureau", nom="Livebox-1234", source="Pineapple Recon")
    _obs(mission, "24:0A:C4:12:34:56", WIFI_AP, T0 + 3000, "Bureau", nom="cam-123", freq_mhz=2412)
    _obs(mission, "24:0A:C4:12:34:56", WIFI_AP, T0 + 3060, "Bureau", nom="cam-123", rssi=-48, freq_mhz=2412)
    # Revu une heure plus tard : seconde ligne, sans nouvelle alerte.
    _obs(mission, "24:0A:C4:12:34:56", WIFI_AP, T0 + 6900, "Bureau", nom="cam-123")
    _obs(mission, "5A:11:22:33:44:55", BLE, T0 + 3100, "Bureau", ble_aleatoire=True)       # privée changeante
    _obs(mission, "DA:11:22:33:44:55", BLE, T0 + 3100, "Bureau", ble_aleatoire=True)       # statique
    _obs(mission, "26:00:00:00:00:01", WIFI_CLIENT, T0 + 3100, "Bureau")                  # client MAC privée
    _obs(mission, "24:0A:C4:99:99:99", WIFI_AP, T0 + 3000, "Salon", nom="autre pièce")
    tl = build_timeline(mission, "Bureau")
    livebox = [e for e in tl.events if e.mac == "AA:BB:CC:00:00:01"]
    assert [e.status for e in livebox] == [REFERENCE]
    cam = [e for e in tl.events if e.mac == "24:0A:C4:12:34:56"]
    assert [(e.status, e.first) for e in cam] == [(NOUVEAU, True), (NOUVEAU, False)]
    assert cam[0].level == -48 and "2412 MHz" in cam[0].detail
    assert not any(e.mac == "24:0A:C4:99:99:99" for e in tl.events)
    alerts = {e.mac for e in tl.alerts()}
    assert alerts == {"24:0A:C4:12:34:56", "DA:11:22:33:44:55"}
    assert {e.mac for e in tl.alerts(include_rotating=True)} == alerts | {"5A:11:22:33:44:55", "26:00:00:00:00:01"}
    # Liste blanche par adresse : plus d'alerte.
    mission.device_whitelist.append(DeviceWhitelistEntry("24:0A:C4:12:34:56", None, "Caméra du client"))
    tl = build_timeline(mission, "Bureau")
    assert {e.status for e in tl.events if e.mac == "24:0A:C4:12:34:56"} == {LEGITIME}


def test_flipper_decodes_and_sweep(mission):
    _flipper_rx(mission, T0 + 200, "Bureau", 433.92, "Princeton 24bit Key:0x00000000001111", "Te:350us")
    _flipper_rx(mission, T0 + 3000, "Bureau", 433.92, "Princeton 24bit Key:0x00000000001111")
    _flipper_rx(mission, T0 + 3000, "Bureau", 868.35, "Nice FloR-S 52bit Key:0xABC")
    _flipper_rx(mission, T0 + 3010, "Bureau", 868.35, "Nice FloR-S 52bit Key:0xABC")
    _flipper_rx(mission, T0 + 3010, "Salon", 433.92, "Came 12bit Key:0x1")
    for k in range(3):
        _flipper_sweep(mission, T0 + 100 + 10 * k, "Bureau", 433.92, -95.0)
        _flipper_sweep(mission, T0 + 100 + 10 * k, "Bureau", 446.1, -97.0)
    _flipper_sweep(mission, T0 + 3000, "Bureau", 433.92, -93.0)   # niveau habituel
    _flipper_sweep(mission, T0 + 3000, "Bureau", 446.1, -60.0)    # PMR 446 nouveau : +37 dB
    _flipper_sweep(mission, T0 + 3000, "Bureau", 315.0, -50.0)    # pas mesuré à la référence
    tl = build_timeline(mission, "Bureau")
    rx = _by(tl, SRC_FLIPPER_RX)
    assert sorted((e.t, e.name, e.status) for e in rx) == [
        (T0 + 200, "Princeton 24bit Key:0x00000000001111", REFERENCE),
        (T0 + 3000, "Nice FloR-S 52bit Key:0xABC", NOUVEAU),
        (T0 + 3000, "Princeton 24bit Key:0x00000000001111", REFERENCE)]
    rx = sorted(rx, key=lambda e: e.name)
    assert "2 réception(s)" in rx[0].detail
    # Identification du type : FloR-S = code tournant, Princeton = code fixe.
    flor = next(e for e in rx if e.name.startswith("Nice FloR-S"))
    assert flor.kind == "Télécommande (code tournant)" and "code tournant" in flor.detail
    princ = next(e for e in rx if e.name.startswith("Princeton"))
    assert princ.kind == "Télécommande (code fixe)"
    sw = {e.label: e for e in _by(tl, SRC_FLIPPER_SWEEP) if e.t > T0 + 1000}
    assert sw["433,920 MHz"].status == REFERENCE
    assert sw["446,100 MHz"].status == NOUVEAU and "+37,0 dB" in sw["446,100 MHz"].detail
    assert sw["315,000 MHz"].status == NON_COMPARE
    assert {e.label for e in tl.alerts()} == {"Nice FloR-S 52bit Key:0xABC (868,350 MHz)", "446,100 MHz"}
    # Liste blanche par nom pour un décodage (portail du client).
    mission.device_whitelist.append(DeviceWhitelistEntry(None, "Nice FloR-S 52bit Key:0xABC", "Portail"))
    assert {e.status for e in _by(build_timeline(mission, "Bureau"), SRC_FLIPPER_RX, "Nice")} == {LEGITIME}


class _Live:
    def __init__(self, mhz, db, hits=5, t=T0 + 5000):
        self.freq_hz, self.max_db, self.width_hz, self.hits = mhz * 1e6, db, 100e3, hits
        self.first_seen = self.last_seen = t


def test_live_signals_of_current_survey(mission):
    def status(f, level, width):
        return ("SUSPECT", "nouveau") if abs(f - 315e6) < 1e6 else ("INCONNU", "déjà présent dans la référence")

    tl = build_timeline(mission, "Bureau", live_signals=[_Live(315, -40), _Live(868.3, -55), _Live(390, -40, hits=1)],
                        live_status=status)
    live = _by(tl, SRC_HACKRF_LIVE)
    assert [(e.label, e.status) for e in live] == [("315,000 MHz", NOUVEAU), ("868,300 MHz", REFERENCE)]
    assert [e.label for e in tl.alerts()] == ["315,000 MHz"]


def test_csv_export(mission, tmp_path):
    _obs(mission, "24:0A:C4:12:34:56", WIFI_AP, T0 + 3000, "Bureau", nom="cam-123")
    path = write_timeline_csv(build_timeline(mission, "Bureau"), tmp_path / "chrono.csv")
    rows = list(csv.reader(open(path, encoding="utf-8-sig"), delimiter=";"))
    assert rows[0][:3] == ["Zone", "Début", "Fin"]
    assert any(r[7] == "NOUVEAU" and r[8] == "oui" and "cam-123" in r[5] for r in rows[1:])


# -- panneau (interface) ------------------------------------------------------------------------
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture
def win(tmp_path):
    QtWidgets = pytest.importorskip("PySide6.QtWidgets")
    from PySide6 import QtCore

    from hackrf_spectra.hw.source import SimulatedSource
    from hackrf_spectra.ui.main_window import MainWindow

    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    settings = QtCore.QSettings(str(tmp_path / "s.ini"), QtCore.QSettings.IniFormat)
    w = MainWindow(source_factory=lambda kind: SimulatedSource(emitters=[]), settings=settings)
    yield w, app
    w.close()


def test_panel_alerts_only_on_new_emitters(win, mission, tmp_path):
    w, _app = win
    beeps = []
    panel = w.timeline
    panel._beep = lambda: beeps.append(1)
    # Un émetteur nouveau déjà enregistré avant l'ouverture : listé, sans bip.
    _obs(mission, "24:0A:C4:12:34:56", WIFI_AP, T0 + 3000, "Bureau", nom="cam-123")
    mission.inventory.save()
    w.mission.open_mission(mission.folder)
    w.mission.zone_box.setEditText("Bureau")
    panel.poll()
    assert not beeps and not panel.pending
    assert panel.zone_box.currentText() == "Bureau"
    assert any("cam-123" in panel.table.item(r, 3).text() for r in range(panel.table.rowCount()))
    messages = []
    panel.alert_raised.connect(messages.append)

    # Un appareil apparaît (import M5StickC) : alerte, bip, bandeau, titre du panneau.
    m = w.mission.mission
    _obs(m, "DA:11:22:33:44:55", BLE, time.time(), "Bureau", nom="Tag", ble_aleatoire=True)
    panel.poll()
    assert beeps == [1] and len(panel.pending) == 1 and not panel.banner_row.isHidden()
    assert "Bureau" in messages[0] and "Tag" in messages[0]
    assert "1 alerte" in w.timeline_dock.windowTitle()
    panel.poll()  # rien de neuf : pas de second bip
    assert beeps == [1]

    # Un décodage Flipper nouveau, puis acquittement.
    _flipper_rx(m, time.time(), "Bureau", 433.92, "Came 12bit Key:0x1")
    panel.poll()
    assert beeps == [1, 1] and len(panel.pending) == 2
    panel.acknowledge()
    assert panel.banner_row.isHidden() and w.timeline_dock.windowTitle() == "Chronologie par pièce"

    # Liste blanche depuis la chronologie : l'appareil devient légitime.
    ev = next(e for e in panel.timeline.events if e.mac == "DA:11:22:33:44:55")
    assert "ajouté" in panel.whitelist_event(ev, "Traceur du client")
    assert {e.status for e in panel.timeline.events if e.mac == "DA:11:22:33:44:55"} == {LEGITIME}
    ev = next(e for e in panel.timeline.events if e.name == "Came 12bit Key:0x1")
    panel.whitelist_event(ev, "Portail")
    assert {e.status for e in panel.timeline.events if e.name == "Came 12bit Key:0x1"} == {LEGITIME}

    # Filtre et export.
    panel.only_new.setChecked(True)
    assert all(e.status == NOUVEAU for e in panel.visible_events())
    path = panel.export()
    assert path.name == "chronologie_bureau.csv" and path.exists()


def test_panel_phone_free_raises_uplink_alert(win, mission):
    w, _app = win
    beeps = []
    panel = w.timeline
    panel._beep = lambda: beeps.append(1)
    w.mission.open_mission(mission.folder)
    w.mission.zone_box.setEditText("Bureau")
    panel.poll()
    assert panel.phone_free.isEnabled() and not panel.phone_free.isChecked()
    panel.phone_free.setChecked(True)
    m = w.mission.mission
    assert m.phone_free_since("Bureau") and "depuis" in panel.phone_free.text()
    assert w.sweep.phone_free()  # la liste du balayage colore les voies montantes
    # Un téléphone émet à 1747 MHz après la déclaration : alerte « téléphone ».
    m.add_survey(_survey("ctrl", "Bureau", "CONTROLE", time.time(), time.time() + 60,
                         [_sig(1747.4, -30, "INCONNU", "déjà présent dans la référence")]))
    panel.poll()
    assert beeps == [1] and "pièce sans téléphone actif" in panel.banner.text()
    assert any(r.startswith("ALERTE téléphone") for r in
               (panel.table.item(i, 1).text() for i in range(panel.table.rowCount())))
    panel.phone_free.setChecked(False)
    assert not m.phone_free_since("Bureau") and not w.sweep.phone_free()
