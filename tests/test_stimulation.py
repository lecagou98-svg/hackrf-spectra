"""Stimulation : sons pour micros VOX, porteuse de réveil bornée aux bandes libres."""

import os
import time

import numpy as np
import pytest

from hackrf_spectra.dsp.stimulus import (KIND_BABBLE, KIND_FILE, KIND_PINK, KIND_SIREN, KIND_TONE, RATE,
                                         StimulusGenerator, StimulusSettings, read_wav)
from hackrf_spectra.hw import wake_carrier as wc
from hackrf_spectra.hw.wake_carrier import (BANDS, CarrierRefused, CarrierRequest, CarrierTransmitter,
                                            DutyLedger, band, band_for, check_request, estimated_power_dbm)


def _play(settings, seconds=None, block=1024, **kw):
    g = StimulusGenerator(settings, seed=1, **kw)
    n = int((seconds or settings.duration_s) * RATE)
    return np.concatenate([g.pull(block) for _ in range(-(-n // block))])[:n], g


# -- sons ----------------------------------------------------------------------
def test_tone_frequency_and_volume():
    x, _ = _play(StimulusSettings(kind=KIND_TONE, tone_hz=1000, volume=0.5, duration_s=1.0))
    spec = np.abs(np.fft.rfft(x[1000:41000]))
    peak_hz = np.argmax(spec) * RATE / 40000
    assert abs(peak_hz - 1000) < 5
    assert 0.49 < np.max(np.abs(x)) <= 0.5


def test_every_kind_is_in_voice_band_and_bounded():
    for kind in (KIND_BABBLE, KIND_SIREN, KIND_PINK):
        x, _ = _play(StimulusSettings(kind=kind, volume=1.0, duration_s=4.0))
        assert np.max(np.abs(x)) <= 1.0 and np.sqrt(np.mean(x ** 2)) > 0.1, kind
        if kind == KIND_PINK:
            continue  # large bande par nature
        spec = np.abs(np.fft.rfft(x)) ** 2
        f = np.fft.rfftfreq(x.size, 1 / RATE)
        voice = spec[(f > 300) & (f < 3400)].sum() / spec.sum()
        assert voice > 0.5, kind


def test_duration_and_bursts():
    s = StimulusSettings(kind=KIND_TONE, duration_s=3.0, burst_on_s=1.0, burst_off_s=1.0, volume=1.0)
    x, g = _play(s, seconds=3.5)
    assert g.finished and g.elapsed_s == pytest.approx(3.0)
    assert np.max(np.abs(x[int(1.2 * RATE):int(1.8 * RATE)])) == 0       # silence de la salve
    assert np.max(np.abs(x[int(0.2 * RATE):int(0.8 * RATE)])) > 0.9      # son
    assert np.max(np.abs(x[int(3.0 * RATE) + 10:])) == 0                 # fin de séance
    assert abs(x[0]) < 0.01                                              # fondu, pas de clic


def test_wav_file_is_read_resampled_and_looped(tmp_path):
    from scipy.io import wavfile

    t = np.arange(8000) / 8000
    stereo = (np.stack([np.sin(2 * np.pi * 440 * t)] * 2, axis=1) * 12000).astype(np.int16)
    path = tmp_path / "voix.wav"
    wavfile.write(str(path), 8000, stereo)
    w = read_wav(path)
    assert w.size == RATE and np.max(np.abs(w)) == pytest.approx(1.0)
    x, _ = _play(StimulusSettings(kind=KIND_FILE, wav_path=str(path), duration_s=2.5, volume=1.0))
    assert np.max(np.abs(x[int(2.1 * RATE):int(2.3 * RATE)])) > 0.9      # relu en boucle
    bad = tmp_path / "pas-un-wav.wav"
    bad.write_bytes(b"ceci n'est pas un wav")
    with pytest.raises(ValueError, match="WAV"):
        read_wav(bad)


# -- porteuse : bandes et garde-fous -------------------------------------------
def test_bands_match_arcep_decision():
    assert band("433").duty == 0.10 and band("433").max_power == "10 mW PAR"
    assert band("868.0").duty == 0.01 and band("868.0").budget_s() == pytest.approx(36)
    assert band("869.4").duty == 0.10
    assert band("2400").high_hz == 2483.5e6 and band("2400").duty == 1.0
    for b in BANDS:
        lo, hi = b.allowed_range()
        assert b.low_hz < lo < b.default_hz < hi < b.high_hz


def test_frequencies_outside_free_bands_are_refused():
    ledger = DutyLedger()
    for mhz in (100.0, 446.0, 433.05, 434.79, 868.6, 868.65, 900.0, 1800.0, 2483.5, 5800.0):
        assert band_for(mhz * 1e6) is None, mhz
        with pytest.raises(CarrierRefused, match="bande libre"):
            check_request(CarrierRequest(mhz * 1e6, 5, 10), ledger)
    assert band_for(433.92e6).key == "433"
    assert band_for(434.4e6).key == "434"  # la moins contrainte
    assert band_for(2441e6).key == "2400"


def test_duration_gain_and_power_limits():
    ledger = DutyLedger()
    with pytest.raises(CarrierRefused, match="Durée"):
        check_request(CarrierRequest(433.92e6, wc.MAX_BURST_S + 1, 10), ledger)
    with pytest.raises(CarrierRefused, match="Gain"):
        check_request(CarrierRequest(433.92e6, 5, wc.TXVGA_LIMIT_DB + 1), ledger)
    for b in BANDS:
        assert estimated_power_dbm(b.high_hz, wc.TXVGA_LIMIT_DB) <= -13  # 0,05 mW au plus


def test_duty_cycle_budget_over_sliding_hour():
    now = [10_000.0]
    ledger = DutyLedger(clock=lambda: now[0])
    b = band("868.0")  # 1 % : 36 s par heure
    ledger.record("868.0", now[0] - 100, 30)
    assert ledger.remaining_s(b) == pytest.approx(6)
    with pytest.raises(CarrierRefused, match="épuisé"):
        check_request(CarrierRequest(868.3e6, 10, 10), ledger)
    check_request(CarrierRequest(868.3e6, 5, 10), ledger)
    now[0] += 3600  # une heure plus tard : budget rendu
    assert ledger.remaining_s(b) == pytest.approx(36)
    again = DutyLedger.from_json(ledger.to_json(), clock=lambda: now[0])
    assert again.remaining_s(b) == pytest.approx(36)
    assert DutyLedger.from_json("n'importe quoi").remaining_s(b) == pytest.approx(36)


class FakeDevice:
    def __init__(self):
        self.calls = []

    def __getattr__(self, name):
        return lambda *a: self.calls.append((name,) + a)


def test_transmitter_sets_safe_parameters_and_stops_by_itself():
    dev = FakeDevice()
    ledger = DutyLedger()
    done = []
    tx = CarrierTransmitter(lambda: dev, ledger)
    tx.start(CarrierRequest(433.92e6, 0.2, 12), on_done=done.append)
    tx.wait(3)
    names = [c[0] for c in dev.calls]
    assert ("set_amp", False) in dev.calls and ("set_txvga_gain", 12) in dev.calls
    assert ("set_frequency", 433.92e6) in dev.calls
    assert names.index("start_tx") < names.index("stop_tx") < names.index("close")
    payload = next(c[1] for c in dev.calls if c[0] == "start_tx")
    assert payload[:4] == bytes([wc.CARRIER_LEVEL, 0, wc.CARRIER_LEVEL, 0])
    assert done == ["Émission terminée."] and not tx.active
    assert 0.15 < ledger.used_s("433") < 1.0


def test_transmitter_stop_and_device_error():
    dev = FakeDevice()
    tx = CarrierTransmitter(lambda: dev, DutyLedger())
    done = []
    tx.start(CarrierRequest(2441e6, 20, 5), on_done=done.append)
    time.sleep(0.1)
    tx.stop()
    tx.wait(3)
    assert done == ["Émission arrêtée."] and ("stop_tx",) in dev.calls

    def broken():
        raise OSError("HackRF absent")

    done.clear()
    tx = CarrierTransmitter(broken, DutyLedger())
    tx.start(CarrierRequest(2441e6, 1, 5), on_done=done.append)
    tx.wait(3)
    assert done and "HackRF absent" in done[0]


def test_hackrf_start_tx_fills_whole_buffer():
    import ctypes

    from hackrf_spectra.hw import hackrf as hr

    class Lib:
        def hackrf_start_tx(self, dev, cb, ctx):
            buf = (ctypes.c_uint8 * 10)()
            t = hr._Transfer(None, ctypes.cast(buf, ctypes.POINTER(ctypes.c_uint8)), 10, 0, None, None)
            assert cb(ctypes.pointer(t)) == 0
            self.out, self.valid = bytes(buf), t.valid_length
            return 0

        def hackrf_stop_tx(self, dev):
            self.stopped = True
            return 0

    dev = hr.HackRF.__new__(hr.HackRF)
    dev._lib, dev._dev, dev._tx_callback_ref = Lib(), ctypes.c_void_p(), None
    dev.start_tx(bytes([96, 0, 95, 1]))
    assert dev._lib.out == bytes([96, 0, 95, 1] * 2 + [96, 0]) and dev._lib.valid == 10
    dev.stop_tx()
    assert dev._lib.stopped and dev._tx_callback_ref is None


# -- fenêtre ---------------------------------------------------------------------
class FakeOutput:
    def __init__(self, gen):
        self.generator = gen
        self.started = self.stopped = False

    def start(self):
        self.started = True

    def stop(self):
        self.stopped = True


def _app():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    QtWidgets = pytest.importorskip("PySide6.QtWidgets")
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def _dispose(dlg):
    """Détruit la fenêtre tout de suite : laissée au ramasse-miettes, elle survivrait à
    QApplication et ferait planter Python à la sortie."""
    import shiboken6

    dlg.shutdown()
    shiboken6.delete(dlg)


def test_dialog_audio_logs_to_mission(tmp_path):
    _app()
    from hackrf_spectra.ui.stimulation_dialog import LOG_NAME, StimulationDialog

    outs = []
    dlg = StimulationDialog(mission_info=lambda: (tmp_path, "Salon"),
                            output_factory=lambda g: outs.append(FakeOutput(g)) or outs[-1])
    dlg.kind_box.setCurrentText(KIND_FILE)
    assert "WAV" in dlg.play()
    dlg.kind_box.setCurrentText(KIND_TONE)
    assert dlg.play() == "" and outs[-1].started and not dlg.play_button.isEnabled()
    outs[-1].generator.pull(RATE)  # une seconde jouée
    dlg.stop_audio()
    assert outs[-1].stopped and dlg.play_button.isEnabled()
    log = (tmp_path / LOG_NAME).read_text(encoding="utf-8-sig")
    assert "Salon;Acoustique;Tonalité fixe 1000 Hz" in log and ";1,0" in log
    _dispose(dlg)


def test_dialog_carrier_needs_consent_and_resumes_reception(tmp_path):
    _app()
    from PySide6 import QtCore

    from hackrf_spectra.ui.stimulation_dialog import LEDGER_KEY, LOG_NAME, StimulationDialog

    settings = QtCore.QSettings(str(tmp_path / "r.ini"), QtCore.QSettings.IniFormat)
    state = {"running": True, "calls": []}

    def set_running(on):
        state["calls"].append(on)
        state["running"] = on
        return True

    dev = FakeDevice()
    dlg = StimulationDialog(mission_info=lambda: (tmp_path, "Bureau"), is_running=lambda: state["running"],
                            set_running=set_running, is_simulated=lambda: False, settings=settings,
                            device_factory=lambda: dev)
    assert not dlg.tx_button.isEnabled()
    assert "avertissement" in dlg.transmit() and not dev.calls
    dlg.consent_check.setChecked(True)
    assert dlg.freq_spin.maximum() < 434.79 and dlg.freq_spin.minimum() > 433.05
    dlg.band_box.setCurrentIndex([b.key for b in BANDS].index("868.0"))
    dlg.tx_duration_spin.setValue(1)
    assert dlg.transmit() == ""
    assert state["calls"] == [False] and not dlg.band_box.isEnabled()
    dlg.transmitter.wait(3)
    dlg.refresh()
    assert state["calls"] == [False, True] and "relancée" in dlg.tx_status.text()
    assert dlg.band_box.isEnabled()
    log = (tmp_path / LOG_NAME).read_text(encoding="utf-8-sig")
    assert "Bureau;Porteuse HackRF;868,300 MHz" in log
    assert "868.0" in settings.value(LEDGER_KEY)
    # Budget 1 % : 36 s par heure. Une demande de 30 s après ~1 s d'émission passe, pas deux.
    dlg.tx_duration_spin.setValue(30)
    dlg.ledger.record("868.0", time.time() - 31, 30)
    assert "épuisé" in dlg.transmit() and state["calls"] == [False, True]  # réception non coupée
    _dispose(dlg)


def test_main_window_has_stimulation_menu(tmp_path):
    _app()
    from PySide6 import QtCore

    from hackrf_spectra.ui.main_window import MainWindow

    settings = QtCore.QSettings(str(tmp_path / "w.ini"), QtCore.QSettings.IniFormat)
    win = MainWindow(settings=settings)
    texts = [a.text() for a in win.stimulation_menu.actions()]
    assert any("acoustique" in t for t in texts) and any("Porteuse" in t for t in texts)
    dlg = win.show_stimulation(1)
    assert dlg.tabs.currentIndex() == 1 and not dlg.consent_check.isChecked()
    win.close()
