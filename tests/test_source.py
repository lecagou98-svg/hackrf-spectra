import numpy as np
import pytest

from hackrf_spectra.dsp.spectrum import SpectrumConfig, SpectrumProcessor, frequency_axis, peak
from hackrf_spectra.hw.source import RingBuffer, SimulatedEmitter, SimulatedSource, TunerSettings


def test_ring_buffer_returns_latest_in_order():
    rb = RingBuffer(10)
    assert rb.read_latest(1) is None
    rb.write(np.arange(7).astype(np.complex64))
    rb.write(np.arange(7, 13).astype(np.complex64))  # déborde : 13 > 10
    out = rb.read_latest(5)
    assert np.array_equal(out.real, [8, 9, 10, 11, 12])
    assert rb.read_latest(11) is None
    assert rb.total_written == 13


def test_ring_buffer_large_write():
    rb = RingBuffer(4)
    rb.write(np.arange(10).astype(np.complex64))
    assert np.array_equal(rb.read_latest(4).real, [6, 7, 8, 9])


def test_ring_buffer_clear():
    rb = RingBuffer(4)
    rb.write(np.ones(4, np.complex64))
    rb.clear()
    assert rb.read_latest(1) is None


def test_simulated_source_places_emitter_at_right_frequency():
    src = SimulatedSource(emitters=[SimulatedEmitter(101e6, -30.0)], noise_dbfs=-80)
    src.apply(TunerSettings(center_hz=100e6, sample_rate=10e6))
    src.start()
    proc = SpectrumProcessor(SpectrumConfig(fft_size=4096, smoothing=0))
    iq = src.read_latest(proc.samples_needed)
    db = proc.process(iq)
    f, level = peak(frequency_axis(100e6, 10e6, db.size), db)
    assert f == pytest.approx(101e6, abs=10e6 / 4096 * 2)
    assert level == pytest.approx(-30, abs=2)


def test_simulated_source_ignores_out_of_band_emitters():
    src = SimulatedSource(emitters=[SimulatedEmitter(433.92e6, -10.0)], noise_dbfs=-80)
    src.apply(TunerSettings(center_hz=100e6, sample_rate=10e6))
    src.start()
    iq = src.read_latest(8192)
    assert np.max(np.abs(iq)) < 0.01


def test_simulated_source_needs_start():
    src = SimulatedSource()
    assert src.read_latest(1024) is None


def test_simulated_burst_is_intermittent():
    e = SimulatedEmitter(100e6, -10.0, burst_period_s=1.0, burst_length_s=0.1)
    src = SimulatedSource(emitters=[e], noise_dbfs=-90)
    src.apply(TunerSettings(center_hz=100e6, sample_rate=2e6))
    on = src.synthesize(1000, t_start=0.05)
    off = src.synthesize(1000, t_start=0.5)
    assert np.mean(np.abs(on)) > 0.2
    assert np.mean(np.abs(off)) < 0.01
