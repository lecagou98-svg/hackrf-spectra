"""Stimulation : sons et séquences pour micros VOX ; porteuse, balayage de porteuses et signal
de test bornés aux bandes libres."""

import os
import time
from pathlib import Path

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
    from hackrf_spectra.ui.stimulation_dialog import TAB_AUDIO, TAB_CARRIER, TAB_SWEEP, TAB_TEST

    texts = [a.text() for a in win.stimulation_menu.actions()]
    for word in ("acoustique", "Séquence", "Porteuse", "Balayage de porteuses", "Signal de test"):
        assert any(word in t for t in texts), word
    dlg = win.show_stimulation(TAB_CARRIER)
    assert dlg.tabs.currentIndex() == TAB_CARRIER and not dlg.consent_check.isChecked()
    assert dlg.tx_header.isVisibleTo(dlg)
    for tab in (TAB_SWEEP, TAB_TEST):
        dlg.tabs.setCurrentIndex(tab)
        assert dlg.tx_header.isVisibleTo(dlg) and not dlg.sweep_button.isEnabled()
    dlg.tabs.setCurrentIndex(TAB_AUDIO)
    assert not dlg.tx_header.isVisibleTo(dlg)  # pas d'avertissement radio pour le son
    win.close()


# -- séquences sonores ---------------------------------------------------------
from hackrf_spectra.dsp.stimulus import (KIND_SILENCE, SEQUENCE_PRESETS, SequenceGenerator,  # noqa: E402
                                         describe_sequence, parse_sequence, sequence_duration_s)


def test_parse_sequence_and_errors(tmp_path):
    steps = parse_sequence("""
        # commentaire
        brouhaha 10 s 40 %
        tonalité 1000 Hz 2,5 s 60 %   # fin de ligne
        silence 20 s
        Sirène 4 s
        wav "C:\\sons\\ma voix.wav" 15 s 70 %
    """)
    assert [s.kind for s in steps] == [KIND_BABBLE, KIND_TONE, KIND_SILENCE, KIND_SIREN, KIND_FILE]
    assert steps[0].volume == pytest.approx(0.4) and steps[1].tone_hz == 1000 and steps[1].duration_s == 2.5
    assert steps[3].volume == pytest.approx(0.6)            # volume par défaut
    assert steps[4].wav_path == "C:\\sons\\ma voix.wav"
    assert sequence_duration_s(steps, 2) == pytest.approx(2 * 51.5)
    assert parse_sequence("\n".join(s.to_line() for s in steps[:4])) == steps[:4]   # aller-retour
    for bad, word in (("", "vide"), ("klaxon 5 s", "inconnu"), ("brouhaha 40 %", "durée"),
                      ("tonalité 20 Hz 5 s", "fréquence"), ("brouhaha 5 s 150 %", "volume"),
                      ("wav 5 s", "guillemets"), ("silence 0 s", "durée")):
        with pytest.raises(ValueError, match=word):
            parse_sequence(bad)
    for name, text in SEQUENCE_PRESETS.items():
        assert parse_sequence(text), name


def test_sequence_generator_chains_steps_and_volumes():
    steps = parse_sequence("tonalité 1000 Hz 1 s 20 %\nsilence 1 s\ntonalité 1000 Hz 1 s 100 %")
    g = SequenceGenerator(steps, repeat=2, seed=1)
    x = np.concatenate([g.pull(4000) for _ in range(-(-7 * RATE // 4000))])
    assert g.finished and g.elapsed_s == pytest.approx(6.0, abs=0.01)
    sec = lambda a, b: np.max(np.abs(x[int(a * RATE):int(b * RATE)]))  # noqa: E731
    assert 0.19 < sec(0.2, 0.8) <= 0.2          # palier 20 %
    assert sec(1.1, 1.9) == 0                   # silence
    assert sec(2.2, 2.8) > 0.95                 # palier 100 %
    assert 0.19 < sec(3.2, 3.8) <= 0.2          # deuxième tour
    assert sec(6.01, 7.0) == 0                  # fin
    assert "volume max 100 %" in describe_sequence("Essai", steps, 2)
    with pytest.raises(ValueError, match="trop longue"):
        SequenceGenerator(parse_sequence("brouhaha 600 s"), repeat=7)


def test_dialog_sequence_plays_and_logs(tmp_path):
    _app()
    from hackrf_spectra.ui.stimulation_dialog import LOG_NAME, StimulationDialog

    outs = []
    dlg = StimulationDialog(mission_info=lambda: (tmp_path, "Salle de réunion"),
                            output_factory=lambda g: outs.append(FakeOutput(g)) or outs[-1])
    dlg.seq_edit.setPlainText("klaxon 3 s")
    assert "inconnu" in dlg.play_sequence() and "inconnu" in dlg.seq_info.text()
    dlg.preset_box.setCurrentText("Tonalités 300 à 3400 Hz")
    dlg._on_preset()
    assert "tonalité 300 Hz" in dlg.seq_edit.toPlainText()
    assert dlg.play_sequence() == "" and outs[-1].started and not dlg.seq_play_button.isEnabled()
    gen = outs[-1].generator
    while not gen.finished:
        gen.pull(RATE)
    dlg.refresh()
    assert outs[-1].stopped and dlg.seq_play_button.isEnabled()
    log = (tmp_path / LOG_NAME).read_text(encoding="utf-8-sig")
    assert "Salle de réunion;Séquence sonore;Séquence « Tonalités 300 à 3400 Hz » : 10 étapes" in log
    _dispose(dlg)


# -- balayage de porteuses et signal de test -------------------------------------
from hackrf_spectra.hw.wake_carrier import (MAX_SWEEP_STEPS, SweepPlan, check_plan, keyed_payload,  # noqa: E402
                                            sweep_frequencies)


def test_sweep_frequencies_stay_inside_free_bands():
    assert sweep_frequencies(["433", "868.0", "2400"]) == [433.92e6, 868.3e6, 2441.75e6]
    for key in ("433", "434", "868.0", "869.4", "869.7", "2400"):
        for n in (2, 3, 5):
            fs = sweep_frequencies([key], n)
            assert len(fs) == n and fs == sorted(fs)
            for f in fs:
                assert band_for(f) is not None, (key, f)


def test_check_plan_counts_budget_per_band_before_emitting():
    now = [50_000.0]
    ledger = DutyLedger(clock=lambda: now[0])
    plan = SweepPlan(freqs=tuple(sweep_frequencies(["433", "868.0"])), dwell_s=10, listen_s=5,
                     txvga_db=15, cycles=3)
    usage = check_plan(plan, ledger)
    assert usage == {"433": 30, "868.0": 30} and plan.total_s() == 6 * 15
    ledger.record("868.0", now[0] - 60, 10)   # il ne reste que 26 s sur 36 en 868,0
    with pytest.raises(CarrierRefused, match="868,000|868.000"):
        check_plan(plan, ledger)
    with pytest.raises(CarrierRefused, match="bande libre"):
        check_plan(SweepPlan((433.92e6, 446.0e6), 3, 0, 15), DutyLedger())
    with pytest.raises(CarrierRefused, match="Trop de pas"):
        check_plan(SweepPlan((2441e6,) * (MAX_SWEEP_STEPS + 1), 1, 0, 15), DutyLedger())
    with pytest.raises(CarrierRefused, match="Gain"):
        check_plan(SweepPlan((2441e6,), 1, 0, wc.TXVGA_LIMIT_DB + 1), DutyLedger())
    with pytest.raises(CarrierRefused, match="Écoute"):
        check_plan(SweepPlan((2441e6,), 1, 999, 15), DutyLedger())
    with pytest.raises(CarrierRefused, match="au moins une bande"):
        check_plan(SweepPlan((), 1, 0, 15), DutyLedger())


def test_keyed_payload_and_limits():
    p = np.frombuffer(keyed_payload(0.1, 0.9), dtype=np.int8)
    assert p.size == 2 * wc.TX_SAMPLE_RATE
    i, q = p[0::2], p[1::2]
    assert not q.any()
    on = i[: int(0.1 * wc.TX_SAMPLE_RATE)]
    assert on.max() == wc.CARRIER_LEVEL and on[0] < 5          # montée adoucie
    assert not i[int(0.1 * wc.TX_SAMPLE_RATE):].any()          # éteinte 0,9 s
    assert wc.request_payload(CarrierRequest(433.92e6, 5, 10)) == wc.carrier_payload()
    with pytest.raises(CarrierRefused, match="Hachage"):
        check_request(CarrierRequest(433.92e6, 5, 10, keying=(0.01, 0.5)), DutyLedger())


def test_hackrf_start_tx_continues_long_patterns_across_buffers():
    import ctypes

    from hackrf_spectra.hw import hackrf as hr

    class Lib:
        def __init__(self):
            self.out = b""

        def hackrf_start_tx(self, dev, cb, ctx):
            for _ in range(3):
                buf = (ctypes.c_uint8 * 4)()
                t = hr._Transfer(None, ctypes.cast(buf, ctypes.POINTER(ctypes.c_uint8)), 4, 0, None, None)
                cb(ctypes.pointer(t))
                self.out += bytes(buf)
            return 0

    dev = hr.HackRF.__new__(hr.HackRF)
    dev._lib, dev._dev, dev._tx_callback_ref = Lib(), ctypes.c_void_p(), None
    dev.start_tx(bytes(range(6)))
    assert dev._lib.out == bytes([0, 1, 2, 3, 4, 5, 0, 1, 2, 3, 4, 5])


def _tx_dialog(tmp_path, state):
    from PySide6 import QtCore

    from hackrf_spectra.ui.stimulation_dialog import StimulationDialog

    def set_running(on):
        state["calls"].append(on)
        state["running"] = on
        return True

    state["dev"] = FakeDevice()
    settings = QtCore.QSettings(str(tmp_path / "r.ini"), QtCore.QSettings.IniFormat)
    return StimulationDialog(mission_info=lambda: (tmp_path, "Bureau"), is_running=lambda: state["running"],
                             set_running=set_running, is_simulated=lambda: False, settings=settings,
                             device_factory=lambda: state["dev"])


def _wait(dlg, cond, timeout=5.0):
    end = time.time() + timeout
    while time.time() < end:
        dlg.refresh()
        if cond():
            return
        time.sleep(0.02)
    raise AssertionError("délai dépassé")


def test_dialog_sweep_alternates_emission_and_listening(tmp_path):
    _app()
    from hackrf_spectra.ui.stimulation_dialog import LOG_NAME

    state = {"running": True, "calls": []}
    dlg = _tx_dialog(tmp_path, state)
    for key, c in dlg.sweep_band_checks.items():
        c.setChecked(key in ("433", "2400"))
    dlg.sweep_dwell_spin.setValue(1)
    dlg.sweep_listen_spin.setValue(1)
    dlg.sweep_cycles_spin.setValue(1)
    assert "2 porteuses" in dlg.sweep_info.text()
    assert "avertissement" in dlg.start_sweep() and not state["dev"].calls
    dlg.consent_check.setChecked(True)
    assert dlg.start_sweep() == ""
    assert state["calls"] == [False] and dlg.tx_banner.isVisibleTo(dlg) and not dlg.test_button.isEnabled()
    assert "déjà" in dlg.transmit_test()
    _wait(dlg, lambda: dlg._sweep is None)
    # émission, écoute, émission, écoute, puis réception laissée en marche
    assert state["calls"] == [False, True, False, True] and state["running"]
    freqs = [c[1] for c in state["dev"].calls if c[0] == "set_frequency"]
    assert freqs == [433.92e6, 2441.75e6]
    assert ("set_amp", False) in state["dev"].calls
    log = (tmp_path / LOG_NAME).read_text(encoding="utf-8-sig")
    assert log.count("Balayage de porteuses") == 2 and "pas 1/2 : 433,920 MHz" in log
    assert "terminé" in dlg.sweep_status.text() and dlg.sweep_button.isEnabled()
    _dispose(dlg)


def test_dialog_sweep_can_be_stopped_while_listening(tmp_path):
    _app()
    state = {"running": False, "calls": []}
    dlg = _tx_dialog(tmp_path, state)
    dlg.consent_check.setChecked(True)
    dlg.sweep_dwell_spin.setValue(1)
    dlg.sweep_listen_spin.setValue(30)
    assert dlg.start_sweep() == ""
    _wait(dlg, lambda: dlg._sweep is not None and dlg._sweep["phase"] == "listen")
    dlg.stop_sweep()
    assert dlg._sweep is None and "arrêté" in dlg.sweep_status.text()
    assert len([c for c in state["dev"].calls if c[0] == "start_tx"]) == 1
    _dispose(dlg)


def test_dialog_test_signal_is_keyed_and_logged(tmp_path):
    _app()
    from hackrf_spectra.ui.stimulation_dialog import LOG_NAME

    state = {"running": True, "calls": []}
    dlg = _tx_dialog(tmp_path, state)
    dlg.consent_check.setChecked(True)
    dlg.test_duration_spin.setValue(1)
    assert dlg.keying_box.currentData() in ((0.5, 0.5), [0.5, 0.5])
    assert dlg.transmit_test() == ""
    _wait(dlg, lambda: not dlg._tx_busy())
    payload = next(c[1] for c in state["dev"].calls if c[0] == "start_tx")
    assert payload == keyed_payload(0.5, 0.5)
    assert state["calls"] == [False, True]
    log = (tmp_path / LOG_NAME).read_text(encoding="utf-8-sig")
    assert "Bureau;Signal de test HackRF;433,920 MHz, gain 15 dB, hachée 0,5 s / 0,5 s" in log
    _dispose(dlg)


# -- Flipper Zero : porteuse de réveil pendant la réception HackRF ---------------
from hackrf_spectra.hw import flipper_wake as fw  # noqa: E402


class FakeFlipperPort:
    """Port série du Flipper : répond comme ``subghz_cli.c`` de Momentum mntm-009."""

    def __init__(self, answer="Transmitting at frequency 868300000 Hz\r\nPress CTRL+C to stop\r\n"):
        self.answer = answer
        self.written = []
        self.out = b""
        self.closed = False

    def write(self, data):
        self.written.append(data)
        if data.startswith(b"subghz"):
            self.out += self.answer.encode()

    def read(self, n):
        out, self.out = self.out[:n], self.out[n:]
        return out

    def close(self):
        self.closed = True


def test_flipper_bands_exclude_433_and_commands_are_locked():
    assert fw.FLIPPER_BANDS == ("868.0", "869.4", "869.7")
    for mhz in (433.92, 434.4, 446.0, 868.7, 915.0, 2441.0):
        with pytest.raises(CarrierRefused):
            fw.check_flipper_request(mhz * 1e6, 5, DutyLedger())
    assert fw.tx_command(868.3e6) == "subghz tx_carrier 868300000"
    with pytest.raises(CarrierRefused):
        fw.tx_command(433.92e6)
    with pytest.raises(CarrierRefused, match="Durée"):
        fw.check_flipper_request(868.3e6, 31, DutyLedger())
    assert fw.interpret("\x1b[0;32mTransmitting at frequency 868300000 Hz")[0] == "ok"
    assert fw.interpret("This frequency can only be used for RX in your settings/region")[0] == "refus"
    assert "Debug" in fw.interpret("Usage: ...\r\nCmd list:\r\n\tchat ...")[1]
    assert fw.interpret("subghz tx_carrier 868300000\r\n")[0] == "attente"


def test_flipper_carrier_confirms_stops_and_counts_budget():
    port = FakeFlipperPort()
    ledger = DutyLedger()
    done = []
    tx = fw.FlipperCarrier(lambda: port, ledger)
    tx.start(868.3e6, 0.3, on_done=done.append)
    tx.wait(5)
    assert done == ["Émission du Flipper terminée."] and port.closed
    assert b"subghz tx_carrier 868300000\r" in port.written
    assert port.written[-1] == fw.ETX                     # Ctrl+C à la fin
    assert 0.2 < ledger.used_s("868.0") < 1.5
    # Budget de 1 % propre au Flipper : 36 s par heure
    ledger.record("868.0", time.time() - 40, 35)
    with pytest.raises(CarrierRefused, match="épuisé"):
        tx.start(868.3e6, 5)


def test_flipper_refusals_emit_nothing_and_count_nothing():
    for answer, word in (("This frequency can only be used for RX in your settings/region\r\n", "région"),
                         ("Cmd list:\r\n\tchat <frequency>\r\n", "Debug")):
        port = FakeFlipperPort(answer)
        ledger = DutyLedger()
        done = []
        tx = fw.FlipperCarrier(lambda: port, ledger)
        tx.start(868.3e6, 5, on_done=done.append)
        tx.wait(5)
        assert word in done[0] and "Rien n'a été émis" in done[0]
        assert ledger.used_s("868.0") == 0 and not tx.started_at


def test_flipper_without_answer_is_cancelled_and_counted():
    port = FakeFlipperPort("")
    ledger = DutyLedger()
    done = []
    tx = fw.FlipperCarrier(lambda: port, ledger)
    fw_timeout, fw.START_TIMEOUT_S = fw.START_TIMEOUT_S, 0.2
    try:
        tx.start(869.525e6, 5, on_done=done.append)
        tx.wait(5)
    finally:
        fw.START_TIMEOUT_S = fw_timeout
    assert "pas confirmé" in done[0] and port.written[-1] == fw.ETX
    assert ledger.used_s("869.4") > 0.1     # compté par prudence


# -- M5StickC : balise de test -----------------------------------------------------
from hackrf_spectra.hw.m5stick_beacon import BeaconController, BeaconError, beacon_command  # noqa: E402

HELLO_B = (b'{"format":"hackrf-spectra-balise","version":1,"materiel":"M5StickC Plus","nom":"OSE-TEST-1A2B",'
           b'"wifi_mac":"24:0A:C4:00:1A:2B","ble_mac":"24:0A:C4:00:1A:2D"}\n')
ON_B = (b'{"type":"balise","etat":"on","mode":"tout","nom":"OSE-TEST-1A2B","canal":6,"duree_s":600,'
        b'"wifi_mac":"24:0A:C4:00:1A:2B","ble_mac":"24:0A:C4:00:1A:2D","wifi_dbm":2,"ble_dbm":0}\n')


class FakeBeaconPort:
    def __init__(self):
        self.written = []
        self.out = b""
        self.closed = False

    def write(self, data):
        self.written.append(data.decode())
        if data == b"INFO\n":
            self.out += HELLO_B
        elif data.startswith(b"BALISE"):
            self.out += ON_B
        elif data == b"STOP\n":
            self.out += b'{"type":"balise","etat":"off","raison":"stop"}\n'

    def read(self, n):
        out, self.out = self.out[:n], self.out[n:]
        return out

    def close(self):
        self.closed = True


def test_beacon_commands_are_locked():
    assert beacon_command("WIFI", 10) == "BALISE WIFI 10"
    for mode, minutes in (("WIFI", 0), ("WIFI", 31), ("DEAUTH", 5), ("BLE", -1)):
        with pytest.raises(BeaconError):
            beacon_command(mode, minutes)
    bc = BeaconController(FakeBeaconPort())
    with pytest.raises(BeaconError):
        bc.send("WIFI.mode(AP)")


def test_beacon_controller_reads_events():
    now = [100.0]
    bc = BeaconController(FakeBeaconPort(), clock=lambda: now[0])
    bc.feed(b"m5stick : ligne lisible\n" + HELLO_B)
    assert bc.hello["nom"] == "OSE-TEST-1A2B"
    bc.feed(ON_B[:30])
    assert not bc.active
    bc.feed(ON_B[30:] + b'{"type":"etat","reste_s":540}\n')
    assert bc.active and bc.remaining_s == 540
    now[0] = 160.0
    bc.feed(b'{"type":"balise","etat":"off","raison":"fin"}\n')
    assert not bc.active and bc.stopped_at - bc.started_at == 60
    d = bc.describe()
    assert "OSE-TEST-1A2B" in d and "24:0A:C4:00:1A:2B 2 dBm" in d and "arrêt : fin" in d
    other = BeaconController(FakeBeaconPort())
    other.feed(b'{"format":"hackrf-spectra-scanner","version":1}\n')
    assert "m5stick-balise" in other.error and "esp32-balise" in other.error
    assert bc.device_label() == "Balise M5StickC"


def test_esp32_beacon_speaks_the_same_protocol():
    bc = BeaconController(FakeBeaconPort())
    bc.feed(HELLO_B.replace(b"M5StickC Plus", b"ESP32 D1 Mini"))
    assert bc.hello["nom"] == "OSE-TEST-1A2B" and bc.device_label() == "Balise ESP32"
    root = Path(__file__).resolve().parents[1] / "firmware"
    esp = (root / "esp32-balise" / "esp32-balise.ino").read_text(encoding="utf-8")
    m5 = (root / "m5stick-balise" / "m5stick-balise.ino").read_text(encoding="utf-8")
    assert '\\"materiel\\":\\"ESP32 D1 Mini\\"' in esp
    # Mêmes garde-fous que la balise M5StickC : rien au démarrage, durée bornée, puissance réduite.
    for needle in ("MAX_MINUTES = 30", "WIFI_POWER_2dBm", "ESP_PWR_LVL_N0", "ADV_TYPE_NONCONN_IND",
                   "WiFi.mode(WIFI_OFF);\n  hello();", "esp_random()", "OSE-TEST-%02X%02X"):
        assert needle in esp and needle in m5, needle
    assert "WIFI_POWER_" not in esp.replace("WIFI_POWER_2dBm", "")


def test_esp32c5_beacon_adds_5ghz_and_other_boards_refuse_it():
    hello = HELLO_B.replace(b"M5StickC Plus", b"ESP32-C5").replace(b'"}\n', b'","wifi5_canal":36}\n')
    port = FakeBeaconPort()
    bc = BeaconController(port)
    bc.feed(hello)
    assert bc.device_label() == "Balise ESP32-C5"
    bc.start("WIFI5", 10)
    assert port.written == ["BALISE WIFI5 10\n"]
    bc.feed(ON_B.replace(b'"tout"', b'"tout5"').replace(b'"canal":6', b'"canal":36'))
    assert "Wi-Fi canal 36" in bc.describe() and "Bluetooth MAC" in bc.describe()
    # Les autres boîtiers n'ont pas de radio 5 GHz : rien n'est envoyé.
    other_port = FakeBeaconPort()
    other = BeaconController(other_port)
    other.feed(HELLO_B)
    for mode in ("WIFI5", "TOUT5"):
        with pytest.raises(BeaconError, match="ESP32-C5"):
            other.start(mode, 10)
    assert other_port.written == []


def test_esp32c5_beacon_firmware_limits():
    root = Path(__file__).resolve().parents[1] / "firmware"
    src = (root / "esp32c5-balise" / "esp32c5-balise.ino").read_text(encoding="utf-8")
    for needle in ("MAX_MINUTES = 30", "WIFI5_CHANNEL = 36;", "WIFI_CHANNEL = 6;", "ESP_PWR_LVL_N0",
                   "BLE_GAP_CONN_MODE_NON", "WiFi.mode(WIFI_OFF);\n  hello();", "esp_random()",
                   "OSE-TEST-%02X%02X", "primary == wanted", "WiFi.getTxPower() <= WIFI_POWER_2dBm"):
        assert needle in src, needle
    assert "WIFI_POWER_" not in src.replace("WIFI_POWER_2dBm", "")
    assert "softAPdisconnect(true)" not in src
    # Puissance réduite réglée avant que le point d'accès ne s'allume.
    assert src.index("WiFi.setTxPower(WIFI_POWER_2dBm)") < src.index("WiFi.softAP(name")


def test_dialog_flipper_and_beacon_are_visible_and_logged(tmp_path):
    _app()
    from PySide6 import QtCore

    from hackrf_spectra.ui.stimulation_dialog import (FLIPPER_LEDGER_KEY, LOG_NAME, TAB_BEACON, TAB_FLIPPER,
                                                      StimulationDialog)

    settings = QtCore.QSettings(str(tmp_path / "r.ini"), QtCore.QSettings.IniFormat)
    fport, bport = FakeFlipperPort(), FakeBeaconPort()
    state = {"calls": []}
    dlg = StimulationDialog(mission_info=lambda: (tmp_path, "Direction"), is_running=lambda: True,
                            set_running=lambda on: state["calls"].append(on) or True, settings=settings,
                            flipper_port_factory=lambda name: fport, beacon_port_factory=lambda name: bport,
                            port_lister=lambda: [("COM5", "Flipper"), ("COM6", "USB Serial")])
    dlg.tabs.setCurrentIndex(TAB_FLIPPER)
    assert dlg.tx_header.isVisibleTo(dlg) and not dlg.flipper_button.isEnabled()
    assert "avertissement" in dlg.transmit_flipper()
    dlg.consent_check.setChecked(True)
    assert dlg.flipper_freq_spin.minimum() > 868.0 and dlg.flipper_freq_spin.maximum() < 868.6
    dlg.flipper_duration_spin.setValue(1)
    assert dlg.transmit_flipper() == ""
    assert "FLIPPER" in dlg.tx_banner.text() and dlg.tx_banner.isVisibleTo(dlg)
    _wait(dlg, lambda: not dlg.flipper_tx.active)
    assert state["calls"] == []                          # la réception HackRF n'est jamais coupée
    assert "FLIPPER" not in dlg.tx_banner.text()
    assert "868.0" in settings.value(FLIPPER_LEDGER_KEY)
    # Balise
    dlg.tabs.setCurrentIndex(TAB_BEACON)
    dlg.beacon_port_box.setCurrentIndex(1)
    assert dlg.toggle_beacon_connection() == ""
    _wait(dlg, lambda: dlg.beacon.hello is not None)
    assert "Rien n'est émis" in dlg.beacon_status.text()
    dlg.beacon_mode_box.setCurrentIndex(2)
    assert dlg.start_beacon() == ""
    assert "BALISE TOUT 10\n" in bport.written
    _wait(dlg, lambda: dlg.beacon.active)
    dlg.refresh()
    assert "M5STICKC" in dlg.tx_banner.text()
    dlg.stop_beacon()
    _wait(dlg, lambda: "éteinte" in dlg.beacon_status.text())
    log = (tmp_path / LOG_NAME).read_text(encoding="utf-8-sig")
    assert "Direction;Porteuse Flipper;868,300 MHz" in log
    assert "Direction;Balise M5StickC;OSE-TEST-1A2B, mode tout" in log
    assert not dlg.tx_banner.isVisibleTo(dlg)
    _dispose(dlg)
    assert bport.closed
