import numpy as np
import pytest

from hackrf_spectra.dsp.spectrum import (
    SpectrumConfig, SpectrumProcessor, frequency_axis, make_window, peak, WINDOWS,
)

FS = 10e6
FC = 100e6


def tone(offset_hz, n, amp=1.0, fs=FS):
    t = np.arange(n) / fs
    return (amp * np.exp(2j * np.pi * offset_hz * t)).astype(np.complex64)


@pytest.mark.parametrize("window", WINDOWS)
def test_full_scale_tone_reads_0_dbfs(window):
    size = 4096
    proc = SpectrumProcessor(SpectrumConfig(fft_size=size, window=window, frames_per_update=4,
                                            smoothing=0, remove_dc=False))
    # fréquence au centre d'une case pour éviter la perte de « scalloping »
    offset = 1000 * FS / size
    db = proc.process(tone(offset, size * 4))
    freqs = frequency_axis(FC, FS, size)
    f, level = peak(freqs, db)
    assert f == pytest.approx(FC + offset, abs=FS / size)
    assert level == pytest.approx(0.0, abs=0.1)


def test_level_scales_with_amplitude():
    size = 2048
    proc = SpectrumProcessor(SpectrumConfig(fft_size=size, smoothing=0, remove_dc=False))
    offset = 300 * FS / size
    db = proc.process(tone(offset, size * 8, amp=0.01))
    assert db.max() == pytest.approx(-40.0, abs=0.2)


def test_negative_offset_is_left_of_center():
    size = 1024
    proc = SpectrumProcessor(SpectrumConfig(fft_size=size, smoothing=0))
    db = proc.process(tone(-2e6, size * 4))
    freqs = frequency_axis(FC, FS, size)
    f, _ = peak(freqs, db)
    assert f == pytest.approx(FC - 2e6, abs=2 * FS / size)


def test_frequency_axis_bounds():
    freqs = frequency_axis(FC, FS, 8)
    assert freqs[0] == pytest.approx(FC - FS / 2)
    assert freqs[-1] < FC + FS / 2
    assert np.all(np.diff(freqs) > 0)


def test_max_hold_keeps_burst():
    size = 1024
    proc = SpectrumProcessor(SpectrumConfig(fft_size=size, smoothing=0.5))
    proc.max_hold_enabled = True
    offset = 100 * FS / size
    rng = np.random.default_rng(0)
    noise = lambda: (rng.standard_normal(size * 4) * 1e-3).astype(np.complex64)
    proc.process(noise())
    proc.process(noise() + tone(offset, size * 4, amp=0.1))
    for _ in range(20):
        db = proc.process(noise())
    i = size // 2 + 100
    assert proc.max_hold[i] > db[i] + 20  # le max-hold garde la salve, le spectre l'a oubliée


def test_dc_removal():
    size = 1024
    proc = SpectrumProcessor(SpectrumConfig(fft_size=size, smoothing=0, remove_dc=True))
    rng = np.random.default_rng(1)
    x = (rng.standard_normal(size * 4) * 1e-3 + 0.2).astype(np.complex64)
    db = proc.process(x)
    assert db[size // 2] < -40


def test_window_rejects_unknown_size():
    assert make_window("Hann", 16).shape == (16,)
    with pytest.raises(ValueError):
        SpectrumProcessor(SpectrumConfig(fft_size=64)).process(np.zeros(10, np.complex64))
