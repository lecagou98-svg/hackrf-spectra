"""Mode localisation : bip (hauteur et cadence), suivi du niveau, sources HackRF, M5StickC, Pineapple."""

import io
import json
import os
import time

import numpy as np
import pytest

from hackrf_spectra.dsp.beep import BEEP_FAST_S, BEEP_SLOW_S, BeepPulser, beep_frequency, beep_interval
from hackrf_spectra.dsp.locator import LevelTrack, trend_text
from hackrf_spectra.hw.pineapple import PineappleClient, ReconTracker

RATE = 48_000


def count_beeps(a: np.ndarray) -> int:
    on = np.abs(a) > 1e-3
    # Début d'un bip : passage à « son » après au moins 10 ms de silence.
    starts = 0
    quiet = 10_000
    for x in on:
        if x:
            if quiet >= int(0.01 * RATE):
                starts += 1
            quiet = 0
        else:
            quiet += 1
    return starts


def test_interval_and_pitch_rise_with_level():
    assert beep_interval(-80, -70) is None and beep_frequency(-80, -70) is None
    assert beep_interval(-70, -70) == pytest.approx(BEEP_SLOW_S)
    assert beep_interval(-30, -70) == pytest.approx(BEEP_FAST_S)
    assert beep_interval(0, -70) == pytest.approx(BEEP_FAST_S)
    mid = beep_interval(-50, -70)
    assert BEEP_FAST_S < mid < BEEP_SLOW_S
    assert beep_frequency(-50, -70) == pytest.approx(1500)


def test_pulser_rate_follows_level_and_is_continuous_across_blocks():
    slow = np.concatenate([BeepPulser(RATE).render(RATE * 3, -70, -70)])
    p = BeepPulser(RATE)
    fast = np.concatenate([p.render(480, -30, -70) for _ in range(300)])   # 3 s en blocs de 10 ms
    assert count_beeps(slow) == 3
    assert count_beeps(fast) == pytest.approx(3 / BEEP_FAST_S, abs=1)
    assert np.max(np.abs(np.diff(fast))) < 0.25      # pas de claquement (montée et descente douces)


def test_pulser_silent_below_threshold_then_beeps_at_once():
    p = BeepPulser(RATE)
    assert not p.render(RATE, -90, -70).any()
    a = p.render(int(0.02 * RATE), -60, -70)
    assert np.abs(a).max() > 0.3                        # bip immédiat au passage du seuil
    assert not p.render(1000, float("nan"), -70).any()


def test_level_track_trend_peak_and_staleness():
    tr = LevelTrack(smooth_s=0.0, stale_s=20.0)
    assert tr.current() is None and tr.trend() is None and trend_text(None) == ""
    tr.add(100.0, -70)
    tr.add(108.0, -62)           # une mesure par cycle de 8 s (M5StickC)
    assert tr.current() == -62 and tr.peak == -62
    assert tr.trend() == pytest.approx(8)
    assert trend_text(tr.trend()).startswith("▲ +8 dB")
    tr.add(116.0, -75)
    assert trend_text(tr.trend()).startswith("▼ −13 dB")
    assert tr.peak == -62
    tr.reset_peak()
    assert tr.peak == -75
    assert tr.fresh(130.0) and not tr.fresh(137.0)
    tr.add(110.0, -10)           # mesure plus ancienne : ignorée
    assert tr.current() == -75


def test_level_track_smoothing_in_power():
    tr = LevelTrack(smooth_s=0.3)
    for i in range(10):
        tr.add(i * 0.1, -20.0 if i % 2 else -30.0)
    assert -25 < tr.current() < -20


class TrackFake:
    def __init__(self, scans):
        self.scans = list(scans)
        self.calls = []

    def __call__(self, req, timeout=None):
        path = req.full_url.split(":1471", 1)[1]
        self.calls.append((req.get_method(), path))
        if path == "/api/login":
            return io.BytesIO(b'{"token":"abc="}')
        if path == "/api/recon/start":
            return io.BytesIO(b'{"scanRunning":true,"scanID":3}')
        if path == "/api/recon/status":
            return io.BytesIO(json.dumps({"scanRunning": len(self.scans) > 1, "scanID": 3}).encode())
        if path == "/api/recon/scans/3":
            data = self.scans.pop(0) if len(self.scans) > 1 else self.scans[0]
            return io.BytesIO(json.dumps(data).encode())
        if path == "/api/recon/stop":
            return io.BytesIO(b'{"success":true}')
        raise AssertionError(path)


def ap(signal, seen, bssid="24:0a:c4:12:34:56"):
    return {"APResults": [{"ssid": "cam", "bssid": bssid, "channel": 6, "signal": signal, "last_seen": seen}],
            "OutOfRangeClientResults": [], "UnassociatedClientResults": []}


def test_recon_tracker_keeps_only_new_receptions():
    clock = iter(range(1000, 2000))
    tr = ReconTracker(PineappleClient(opener=TrackFake([])), clock=lambda: float(next(clock)))
    tr.ingest(ap(-60, 10))
    tr.ingest(ap(-60, 10))       # même « vu à » : relecture, pas une nouvelle mesure
    tr.ingest(ap(-52, 14))
    aps, lines = tr.snapshot()
    assert [(b, s) for _, b, s in lines] == [("24:0A:C4:12:34:56", -60.0), ("24:0A:C4:12:34:56", -52.0)]
    assert aps["24:0A:C4:12:34:56"]["signal"] == -52.0


def test_recon_tracker_polls_during_scan_and_uses_only_recon_calls():
    fake = TrackFake([ap(-70, 1), ap(-65, 2), ap(-60, 3)])
    tr = ReconTracker(PineappleClient(opener=fake), sleep=lambda s: None)
    tr.start("root", "secret")
    deadline = time.monotonic() + 5
    while len(tr.snapshot()[1]) < 3 and time.monotonic() < deadline:
        time.sleep(0.01)
    tr.stop()
    assert [s for _, _, s in tr.snapshot()[1]][:3] == [-70.0, -65.0, -60.0]
    assert {m for m, _ in fake.calls} <= {"GET", "POST"}
    assert all(p.startswith("/api/recon/") or p == "/api/login" for _, p in fake.calls)
    assert ("POST", "/api/recon/stop") in fake.calls


# -- fenêtre --------------------------------------------------------------------------
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture(scope="module")
def app():
    QtWidgets = pytest.importorskip("PySide6.QtWidgets")
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def make_main(tmp_path):
    from PySide6 import QtCore
    from test_listen_ui import FakeAudio
    from hackrf_spectra.hw.source import SimulatedEmitter, SimulatedSource
    from hackrf_spectra.ui.main_window import MainWindow, SOURCE_SIMULATED

    settings = QtCore.QSettings(str(tmp_path / "test.ini"), QtCore.QSettings.IniFormat)
    w = MainWindow(source_factory=lambda kind: SimulatedSource(emitters=[SimulatedEmitter(101e6, -20.0)],
                                                               noise_dbfs=-90),
                   settings=settings, audio_factory=FakeAudio)
    w.source_box.setCurrentText(SOURCE_SIMULATED)
    w.rate_box.setCurrentIndex(w.rate_box.findData(4e6))
    w.freq_spin.setValue(100.0)
    return w


def test_hackrf_source_follows_listen_level_and_drives_its_beep(app, tmp_path):
    from PySide6 import QtWidgets
    from hackrf_spectra.ui.locator_window import SOURCE_HACKRF

    w = make_main(tmp_path)
    try:
        loc = w.open_locator()
        loc.source_box.setCurrentIndex(loc.source_box.findData(SOURCE_HACKRF))
        loc.tick()
        assert loc.hackrf_button.isVisible()          # écoute pas encore active
        w.listen.set_frequency(101e6)
        assert w.start()
        loc.hackrf_button.click()
        assert w.listen.enabled
        t0 = time.monotonic()
        while len(loc.track.points) < 3 and time.monotonic() - t0 < 5:
            w.refresh()
            QtWidgets.QApplication.processEvents()
            time.sleep(0.03)
        assert loc.track.current() == pytest.approx(-20, abs=2)
        loc.tick()
        assert "dBFS" in loc.level_label.text() and not loc.hackrf_button.isVisible()
        loc.threshold_from_level()
        assert w.listen.beep_spin.value() == pytest.approx(np.floor(loc.track.current() - 3))
        loc.beep_check.setChecked(True)
        assert w.listen.beep_check.isChecked() and w.listen.settings().beep
        assert loc.audio is None                      # le son vient de l'écoute HackRF
        loc.close()
        assert not w.listen.beep_check.isChecked()    # le bip piloté par la fenêtre est rendu
    finally:
        w.close()


def test_m5stick_source_tracks_chosen_device_and_beeps(app, tmp_path):
    from PySide6 import QtWidgets
    from test_listen_ui import FakeAudio
    from test_m5stick import HELLO, FakePort
    from hackrf_spectra.ui.locator_window import LocatorWindow, SOURCE_M5

    w = make_main(tmp_path)
    clock = [1_765_700_000.0]
    lines = (b'{"type":"wifi","mac":"24:0a:c4:12:34:56","ssid":"cam-4821","rssi":-68,"ch":6}\r\n'
             b'{"type":"ble","mac":"00:1a:7d:da:71:13","addr":"public","rssi":-50,"name":"Balise","mfg":null}\r\n')
    port = FakePort([HELLO, lines])
    try:
        loc = LocatorWindow(w, w.listen, audio_factory=FakeAudio, port_factory=lambda name: port,
                            list_ports=lambda: [("COM6", "USB Serial")], wall_clock=lambda: clock[0])
        loc.source_box.setCurrentIndex(loc.source_box.findData(SOURCE_M5))
        loc.m5_button.setChecked(True)
        assert port.done.wait(2)
        loc.tick()
        assert loc.target_box.count() == 2
        assert "Balise" in loc.target_box.itemText(0)            # le plus fort en tête
        loc.filter_edit.setText("cam-4821")
        assert loc.target_box.count() == 1 and loc.target() == "WIFI_AP|24:0A:C4:12:34:56"
        assert loc.track.current() == -68
        loc.threshold_spin.setValue(-75)
        loc.beep_check.setChecked(True)
        loc.tick()
        assert np.abs(loc.audio.fifo._buf).max() > 0.05         # bips produits
        clock[0] += 30                                          # plus de mesure depuis 30 s
        loc.audio.fifo.clear()
        loc.tick()
        assert not loc.audio.fifo._buf.any() and "bip coupé" in loc.age_label.text()
        loc.close()
        assert loc.receiver is None and port.closed and loc.audio is None
        QtWidgets.QApplication.processEvents()
    finally:
        w.close()


def test_pineapple_source_lists_access_points(app, tmp_path):
    from hackrf_spectra.ui.locator_window import LocatorWindow, SOURCE_PINEAPPLE

    w = make_main(tmp_path)
    fake = TrackFake([ap(-70, 1), ap(-58, 2)])
    try:
        loc = LocatorWindow(w, w.listen, client_factory=lambda h, p: PineappleClient(h, p, opener=fake))
        loc.source_box.setCurrentIndex(loc.source_box.findData(SOURCE_PINEAPPLE))
        loc.pine_password.setText("secret")
        loc.pine_button.setChecked(True)
        loc.tracker.poll_s = 0.01
        deadline = time.monotonic() + 5
        while len(loc.track.points) < 2 and time.monotonic() < deadline:
            loc.tick()
            time.sleep(0.02)
        assert loc.target() == "24:0A:C4:12:34:56" and loc.track.current() == -58
        assert "cam" in loc.target_box.currentText()
        loc.close()
        assert loc.tracker is None
    finally:
        w.close()
