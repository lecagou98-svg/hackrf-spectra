"""Test de corrélation acoustique : motif, mesure d'énergie, corrélation, fenêtre."""

import os
import time

import numpy as np
import pytest

from hackrf_spectra.dsp.correlation import (VERDICT_NO, VERDICT_SHORT, VERDICT_SILENT, VERDICT_YES,
                                            EnvelopeMeter, GatedStimulus, Pattern, PatternGate, correlate, mls,
                                            resample_series)
from hackrf_spectra.dsp.demod import AUDIO_RATE, Demodulator, ListenSettings
from hackrf_spectra.dsp.stimulus import KIND_BABBLE, StimulusGenerator, StimulusSettings

RATE = AUDIO_RATE


@pytest.mark.parametrize("n", [15, 31, 63, 127])
def test_mls_is_balanced_and_has_flat_autocorrelation(n):
    m = mls(n, seed=5)
    assert m.size == n and m.sum() == (n + 1) // 2
    x = 2.0 * m - 1.0
    for shift in range(1, n):
        assert np.dot(x, np.roll(x, shift)) == -1     # propriété des suites de longueur maximale


def _meter_from(audio: np.ndarray, t0: float, block: int = 2400) -> tuple[np.ndarray, np.ndarray]:
    m = EnvelopeMeter(RATE)
    for i in range(0, audio.size, block):
        chunk = audio[i:i + block]
        m.push(t0 + (i + chunk.size) / RATE, chunk)
    return m.series()


def _bug_audio(pattern: Pattern, delay_s: float, gain: float, noise: float, seed: int = 1) -> np.ndarray:
    """Ce qu'un micro espion retransmet : le son joué, retardé, plus le bruit de la pièce."""
    rng = np.random.default_rng(seed)
    n = int((pattern.duration_s + 3.0) * RATE)
    gate = PatternGate(pattern, RATE)
    src = rng.standard_normal(n) * 0.3
    played = np.zeros(n)
    played[:len(gate)] = src[:len(gate)] * gate.envelope
    d = int(delay_s * RATE)
    out = np.zeros(n)
    out[d:] = played[:n - d]
    return out * gain + rng.standard_normal(n) * noise


def test_meter_timestamps_follow_sample_count():
    t, v = _meter_from(np.zeros(RATE), t0=10.0)
    assert t.size == 50
    assert t[0] == pytest.approx(10.0 + 0.01, abs=1e-6) and t[-1] == pytest.approx(10.99, abs=1e-6)


@pytest.mark.parametrize("delay_s", [0.0, 0.8, 1.9])
def test_delayed_bug_is_detected_with_its_delay(delay_s):
    p = Pattern(mls(31, seed=3), 0.5)
    t, v = _meter_from(_bug_audio(p, delay_s, gain=0.3, noise=0.05), t0=100.0)
    res = correlate(t, v, p, t_play=100.0, surrogates=200)
    assert res.verdict == VERDICT_YES and res.detected
    assert res.lag_s == pytest.approx(delay_s, abs=0.05)
    assert res.p_value < 0.01 and res.r > 0.7 and res.contrast_db > 3


def test_unrelated_signal_is_not_correlated():
    p = Pattern(mls(31, seed=3), 0.5)
    # Autre motif (une radio, une conversation) : tiré au hasard. Une autre graine de ``mls``
    # donnerait la même suite décalée, que la recherche de retard retrouverait.
    other = Pattern(np.random.default_rng(17).permutation(p.chips), 0.5)
    t, v = _meter_from(_bug_audio(other, 0.3, gain=0.3, noise=0.05), t0=0.0)
    res = correlate(t, v, p, t_play=0.0, surrogates=200)
    assert res.verdict != VERDICT_YES
    t, v = _meter_from(np.random.default_rng(2).standard_normal(int(20 * RATE)) * 0.1, t0=0.0)
    assert correlate(t, v, p, t_play=0.0, surrogates=200).verdict == VERDICT_NO


def test_silent_and_short_inputs():
    p = Pattern(mls(31), 0.5)
    t, v = _meter_from(np.zeros(int(18 * RATE)), t0=0.0)
    assert correlate(t, v, p, 0.0, silent_db=-90).verdict == VERDICT_SILENT
    t, v = _meter_from(np.ones(RATE // 2), t0=0.0)
    assert correlate(t, v, p, 0.0).verdict == VERDICT_SHORT


def test_level_series_of_vox_transmitter():
    """Émetteur numérique qui ne s'allume qu'au son : son niveau radio suit le motif."""
    p = Pattern(mls(31, seed=9), 0.5)
    rng = np.random.default_rng(4)
    t = np.sort(rng.uniform(0, p.duration_s + 2, 900))       # ~50 mesures/s, irrégulières
    on = np.nan_to_num(p.value_at(t - 0.4), nan=0.0)          # 0,4 s de réaction (VOX)
    level = -95 + 40 * on + rng.normal(0, 2, t.size)
    grid, lv = resample_series(t, level, -1.0, p.duration_s + 2)
    assert np.isfinite(lv[60:]).all()
    res = correlate(grid, lv, p, t_play=0.0, surrogates=200)
    assert res.detected and res.lag_s == pytest.approx(0.4, abs=0.06)


def test_gated_stimulus_follows_pattern():
    p = Pattern(np.array([1, 0, 1, 1, 0], np.int8), 0.2)
    gen = GatedStimulus(StimulusGenerator(StimulusSettings(kind=KIND_BABBLE, volume=1.0, duration_s=2.0), seed=1),
                        p, RATE)
    out = gen.pull(int(1.2 * RATE))
    chip = int(0.2 * RATE)
    rms = [np.sqrt(np.mean(out[i * chip + 1000:(i + 1) * chip - 1000] ** 2)) for i in range(5)]
    assert rms[1] < 1e-6 and rms[4] < 1e-6 and min(rms[0], rms[2], rms[3]) > 0.01
    assert not gen.finished
    gen.pull(int(0.3 * RATE))                   # 0,5 s de silence après le motif
    assert gen.finished and gen.elapsed_s == pytest.approx(1.5, abs=0.01)


def test_fm_bug_through_demodulator():
    """Chaîne complète : micro FM étroite sur 2 Msps, démodulé, énergie, corrélation."""
    p = Pattern(mls(15, seed=2), 0.5)
    fs = 2e6
    audio = _bug_audio(p, 0.1, gain=1.0, noise=0.01)
    audio = np.clip(audio / np.max(np.abs(audio)), -1, 1)
    dur = audio.size / RATE
    n = int(dur * fs)
    # Son ramené à fs (interpolation linéaire suffisante ici), modulation FM ±3 kHz à +200 kHz.
    a = np.interp(np.arange(n) / fs, np.arange(audio.size) / RATE, audio)
    phase = 2 * np.pi * np.cumsum(200e3 + 3e3 * a) / fs
    rng = np.random.default_rng(0)
    iq = (0.3 * np.exp(1j * phase) + 0.003 * (rng.standard_normal(n) + 1j * rng.standard_normal(n))) \
        .astype(np.complex64)
    dem = Demodulator(fs, 100e6, ListenSettings(mode="NFM", listen_hz=100.2e6, bandwidth_hz=12_500, volume=0.0))
    meter = EnvelopeMeter(RATE)
    block = 200_000
    for i in range(0, n, block):
        out = dem.process(iq[i:i + block])
        assert out.raw is not None and not out.audio.any()      # volume nul : rien au haut-parleur
        meter.push((i + block) / fs, out.raw)
    t, v = meter.series()
    res = correlate(t, v, p, t_play=0.0, surrogates=200)
    assert res.detected and res.lag_s == pytest.approx(0.1, abs=0.08)


def test_listener_tap_and_mute():
    from hackrf_spectra.hw.audio import AudioFifo
    from hackrf_spectra.hw.listener import Listener
    from hackrf_spectra.hw.source import SimulatedEmitter, SimulatedSource, TunerSettings

    src = SimulatedSource(emitters=[SimulatedEmitter(101e6, -20.0)], noise_dbfs=-90)
    src.apply(TunerSettings(center_hz=100e6, sample_rate=4e6))
    src.start()
    fifo = AudioFifo()
    lis = Listener(src, ListenSettings(mode="NFM", listen_hz=101e6, volume=1.0), fifo)
    got = []
    lis.tap = lambda t, audio, level: got.append((t, audio.size, level))
    lis.muted = True
    lis.step()
    time.sleep(0.05)
    lis.step()
    assert got and got[-1][1] > 0 and got[-1][2] == pytest.approx(-20, abs=1)
    assert len(fifo) == 0
    lis.muted = False
    time.sleep(0.05)
    lis.step()
    assert len(fifo) > 0


# -- fenêtre ---------------------------------------------------------------------

def _app():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    QtWidgets = pytest.importorskip("PySide6.QtWidgets")
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


class FakeListener:
    def __init__(self, mode="NFM"):
        self.settings = ListenSettings(mode=mode, listen_hz=433.92e6)
        self.tap = None
        self.muted = False


class FakeOutput:
    latency_s = 0.0

    def __init__(self, generator):
        self.generator = generator
        self.started = self.stopped = False

    def start(self):
        self.started = True

    def stop(self):
        self.stopped = True


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def test_dialog_detects_room_sound_and_logs(tmp_path):
    _app()
    import shiboken6

    from hackrf_spectra.ui.correlation_dialog import LOG_NAME, CorrelationDialog

    listener = FakeListener()
    outs = []
    clock = Clock()
    dlg = CorrelationDialog(get_listener=lambda: listener, mission_info=lambda: (tmp_path, "Bureau"),
                            output_factory=lambda g: outs.append(FakeOutput(g)) or outs[-1], clock=clock,
                            surrogates=100)
    assert "433,9200 MHz" in dlg.target_label.text()
    dlg.length_box.setCurrentIndex(0)
    dlg.chip_spin.setValue(0.3)
    dlg.lag_spin.setValue(1.0)
    assert dlg.start_test() == ""
    assert listener.muted and listener.tap is not None and outs[-1].started
    # Le « micro » renvoie ce que le haut-parleur joue, avec 0,2 s de retard et du bruit.
    rng = np.random.default_rng(1)
    block = 960
    played = []
    total = int((dlg._t_end - dlg.t_play) * RATE)
    for i in range(0, total, block):
        played.append(outs[-1].generator.pull(block))
        sig = np.concatenate(played)
        d = int(0.2 * RATE)
        chunk = sig[i - d:i - d + block] if i >= d else np.zeros(block, np.float32)
        chunk = chunk + rng.standard_normal(block).astype(np.float32) * 0.01
        listener.tap(dlg.t_play + (i + block) / RATE, chunk.astype(np.float32), -40.0)
    clock.t = dlg._t_end + 0.1
    dlg.tick()
    assert not dlg.running and not listener.muted and listener.tap is None and outs[-1].stopped
    assert dlg.audio_result.detected and dlg.audio_result.lag_s == pytest.approx(0.2, abs=0.05)
    assert "Corrélé" in dlg.status.text()
    log = (tmp_path / LOG_NAME).read_text(encoding="utf-8-sig")
    assert "Bureau;433,9200;FM étroite;" in log and VERDICT_YES in log
    dlg.shutdown()
    shiboken6.delete(dlg)


def test_dialog_needs_listener_and_stops_if_listener_changes(tmp_path):
    _app()
    import shiboken6

    from hackrf_spectra.ui.correlation_dialog import CorrelationDialog

    state = {"listener": None}
    clock = Clock()
    dlg = CorrelationDialog(get_listener=lambda: state["listener"], clock=clock,
                            output_factory=FakeOutput, surrogates=50)
    assert "Activez" in dlg.start_test()
    state["listener"] = FakeListener(mode="SPEC")
    assert dlg.start_test() == "" and "niveau radio seulement" in dlg.target_label.text()
    first = state["listener"]
    state["listener"] = FakeListener()
    dlg.tick()
    assert not dlg.running and "interrompu" in dlg.status.text()
    assert not first.muted and first.tap is None
    dlg.shutdown()
    shiboken6.delete(dlg)


def test_main_window_has_correlation_and_intermittent_tools(tmp_path):
    _app()
    from PySide6 import QtCore

    from hackrf_spectra.ui.main_window import MainWindow

    settings = QtCore.QSettings(str(tmp_path / "w.ini"), QtCore.QSettings.IniFormat)
    win = MainWindow(settings=settings)
    texts = [a.text() for a in win.stimulation_menu.actions()]
    assert any("corrélation" in t for t in texts)
    assert any("intermittents" in a.text() for a in win.view_menu.actions())
    dlg = win.show_correlation()
    assert "Activez" in dlg.start_test()
    win.close()
