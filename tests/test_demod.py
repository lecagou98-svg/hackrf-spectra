import numpy as np
import pytest

from hackrf_spectra.dsp.demod import (AUDIO_RATE, MODE_BY_KEY, Channelizer, Demodulator, ListenSettings,
                                      Resampler, StreamFir, beep_frequency, lowpass_taps, smooth_decimation)

FS = 10e6
FC = 100e6


def carrier(n0, n, f_abs, level=0.3, am=0.0, am_rate=1000.0, fm_dev=0.0, fm_rate=1000.0, fs=FS, fc=FC):
    t = (n0 + np.arange(n)) / fs
    phase = 2 * np.pi * (f_abs - fc) * t
    if fm_dev:
        phase += fm_dev / fm_rate * np.sin(2 * np.pi * fm_rate * t)
    amp = level * (1 + am * np.sin(2 * np.pi * am_rate * t))
    return (amp * np.exp(1j * phase)).astype(np.complex64)


def run(settings, make, blocks=20, block=250_000, fs=FS, noise=0.0):
    d = Demodulator(fs, FC, settings)
    rng = np.random.default_rng(0)
    audio, levels = [], []
    for b in range(blocks):
        x = make(b * block, block)
        if noise:
            x = x + (noise * (rng.standard_normal(block) + 1j * rng.standard_normal(block)) / np.sqrt(2)).astype(np.complex64)
        out = d.process(x)
        audio.append(out.audio)
        levels.append(out.level_db)
    return np.concatenate(audio), levels, d


def dominant(a, rate=AUDIO_RATE):
    a = a[a.size // 2:]
    spec = np.abs(np.fft.rfft(a * np.hanning(a.size)))
    spec[:5] = 0
    return np.fft.rfftfreq(a.size, 1 / rate)[np.argmax(spec)]


def settings(mode, f=101.3e6, **kw):
    kw.setdefault("bandwidth_hz", MODE_BY_KEY[mode].bandwidth_hz)
    kw.setdefault("volume", 1.0)
    return ListenSettings(mode=mode, listen_hz=f, **kw)


def test_smooth_decimation():
    assert smooth_decimation(208) == 200
    assert smooth_decimation(41) == 40
    assert smooth_decimation(1) == 1


def test_stream_fir_matches_convolution_across_blocks():
    rng = np.random.default_rng(1)
    taps = lowpass_taps(101, 5_000, 48_000)
    x = rng.standard_normal(10_000).astype(np.float32)
    f = StreamFir(taps)
    y = np.concatenate([f.process(x[i:i + 777]) for i in range(0, x.size, 777)])
    ref = np.convolve(x, taps)[: x.size]
    assert np.max(np.abs(y - ref)) < 1e-4


def test_channelizer_is_continuous_and_rejects_neighbour():
    ch = Channelizer(FS, 200, offset_hz=1.3e6 + 37.0)   # décalage non multiple d'une case
    wanted = lambda n0, n: carrier(n0, n, FC + 1.3e6 + 1037.0)
    out = np.concatenate([ch.process(wanted(i * 123_457, 123_457)) for i in range(20)])
    assert ch.out_rate == pytest.approx(50_000)
    steady = out[out.size // 4:]
    # Tonalité pure à +1000 Hz : amplitude constante, phase qui tourne régulièrement.
    assert np.std(np.abs(steady)) / np.mean(np.abs(steady)) < 1e-2
    dphi = np.angle(steady[1:] * np.conj(steady[:-1]))
    assert np.allclose(dphi, 2 * np.pi * 1000.0 / ch.out_rate, atol=2e-3)
    # Un voisin à 60 kHz est fortement atténué.
    ch2 = Channelizer(FS, 200, offset_hz=1.3e6)
    near = np.concatenate([ch2.process(carrier(i * 100_000, 100_000, FC + 1.36e6)) for i in range(20)])
    assert 20 * np.log10(np.std(near[near.size // 2:]) / 0.3) < -60


def test_resampler_keeps_tone_and_rate():
    rate_in = 50_000
    r = Resampler(rate_in, AUDIO_RATE)
    t = np.arange(rate_in) / rate_in
    x = np.sin(2 * np.pi * 1000 * t).astype(np.float32)
    y = np.concatenate([r.process(x[i:i + 999]) for i in range(0, x.size, 999)])
    assert abs(y.size - AUDIO_RATE) < 60
    assert dominant(y) == pytest.approx(1000, abs=3)
    assert np.std(y[y.size // 4:]) == pytest.approx(1 / np.sqrt(2), rel=0.02)


@pytest.mark.parametrize("mode,kw,expected_hz", [
    ("AM", dict(am=0.5, am_rate=1000.0), 1000),
    ("NFM", dict(fm_dev=3000.0, fm_rate=800.0), 800),
    ("WFM", dict(fm_dev=50_000.0, fm_rate=1200.0), 1200),
])
def test_demodulated_tone(mode, kw, expected_hz):
    audio, levels, _ = run(settings(mode), lambda n0, n: carrier(n0, n, 101.3e6, **kw))
    assert audio.size == pytest.approx(20 * 250_000 / FS * AUDIO_RATE, rel=0.02)
    assert dominant(audio) == pytest.approx(expected_hz, abs=5)
    assert np.std(audio[audio.size // 2:]) > 0.05


@pytest.mark.parametrize("mode,offset,expected", [("USB", 1000.0, 1000), ("LSB", -1500.0, 1500)])
def test_ssb_tone_and_opposite_sideband_rejected(mode, offset, expected):
    audio, _, _ = run(settings(mode), lambda n0, n: carrier(n0, n, 101.3e6 + offset))
    assert dominant(audio) == pytest.approx(expected, abs=5)
    # Le même signal de l'autre côté de la porteuse est rejeté : niveau du canal très bas.
    _, levels, _ = run(settings(mode), lambda n0, n: carrier(n0, n, 101.3e6 - offset), noise=1e-4)
    assert levels[-1] < -60


def test_level_is_dbfs_of_channel():
    _, levels, _ = run(settings("SPEC"), lambda n0, n: carrier(n0, n, 101.3e6, level=0.1), noise=1e-4)
    assert levels[-1] == pytest.approx(-20.0, abs=0.3)
    # Un émetteur hors du canal ne compte pas.
    _, levels, _ = run(settings("SPEC"), lambda n0, n: carrier(n0, n, 101.5e6, level=0.1), noise=1e-4)
    assert levels[-1] < -60


def test_spec_mode_is_silent():
    audio, _, _ = run(settings("SPEC"), lambda n0, n: carrier(n0, n, 101.3e6, am=0.5))
    assert audio.size > 0 and not audio.any()


def test_squelch_mutes_weak_signal():
    weak = lambda n0, n: carrier(n0, n, 101.3e6, level=0.001, am=0.5)   # -60 dBFS
    audio, _, d = run(settings("AM", squelch_db=-40.0), weak)
    assert not audio.any() and not d._sq_open
    audio, _, d = run(settings("AM", squelch_db=-80.0), weak)
    assert np.std(audio) > 0.01 and d._sq_open


def test_out_of_band_gives_silence_and_no_level():
    audio, levels, d = run(settings("NFM", f=106e6), lambda n0, n: carrier(n0, n, 106e6), blocks=2)
    assert not d.in_band and np.isnan(levels[-1]) and not audio.any()


def test_beep_pitch_follows_level():
    assert beep_frequency(-80, -70) is None
    assert beep_frequency(-70, -70) == pytest.approx(400)
    assert beep_frequency(-50, -70) == pytest.approx(1500)
    assert beep_frequency(0, -70) == pytest.approx(2600)
    st = settings("NFM", beep=True, beep_threshold_db=-40.0)
    audio, _, _ = run(st, lambda n0, n: carrier(n0, n, 101.3e6, level=0.1, fm_dev=3000.0))   # -20 dBFS
    assert dominant(audio) == pytest.approx(1500, abs=10)


def test_retune_keeps_working():
    d = Demodulator(FS, FC, settings("NFM"))
    d.process(carrier(0, 200_000, 101.3e6, fm_dev=3000.0))
    d.configure(FS, FC, settings("NFM", f=102.0e6))
    out = None
    for b in range(10):
        out = d.process(carrier(b * 200_000, 200_000, 102.0e6, level=0.1))
    assert out.level_db == pytest.approx(-20.0, abs=0.3)
    d.configure(4e6, 101e6, settings("WFM", f=101.5e6))
    assert d.if_rate >= 240_000
    for b in range(10):
        out = d.process(carrier(b * 100_000, 100_000, 101.5e6, level=0.1, fs=4e6, fc=101e6))
    assert out.level_db == pytest.approx(-20.0, abs=0.3)
