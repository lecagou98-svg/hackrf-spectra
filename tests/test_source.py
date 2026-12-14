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


def test_ring_read_since_is_continuous_and_detects_gaps():
    from hackrf_spectra.hw.source import RingBuffer
    ring = RingBuffer(1000)
    data, pos, gap = ring.read_since(None, 500)
    assert gap and data.size == 0
    ring.write(np.arange(300, dtype=np.complex64))
    data, pos, gap = ring.read_since(pos, 500)
    assert not gap and np.array_equal(data.real, np.arange(300))
    ring.write(np.arange(300, 400, dtype=np.complex64))
    data, pos, gap = ring.read_since(pos, 500)
    assert not gap and np.array_equal(data.real, np.arange(300, 400))
    # Retard trop grand : saut vers les plus récents, signalé.
    ring.write(np.arange(400, 1100, dtype=np.complex64))
    data, pos, gap = ring.read_since(pos, 500)
    assert gap and data.size == 500 and data.real[-1] == 1099
    ring.clear()
    ring.write(np.ones(10, np.complex64))
    data, pos, gap = ring.read_since(pos, 500)
    assert gap


def test_simulated_stream_is_continuous():
    from hackrf_spectra.hw.source import SimulatedEmitter, SimulatedSource, TunerSettings
    now = [10.0]
    src = SimulatedSource(emitters=[SimulatedEmitter(100.1e6, -10.0)], noise_dbfs=-200)
    src.clock = lambda: now[0]
    src._t0 = 0.0
    src.apply(TunerSettings(center_hz=100e6, sample_rate=1e6))
    src.start()
    _, pos, gap = src.read_stream(None)
    assert gap
    chunks = []
    for _ in range(3):
        now[0] += 0.01
        x, pos, gap = src.read_stream(pos)
        assert not gap
        chunks.append(x)
    x = np.concatenate(chunks)
    assert x.size == pytest.approx(30_000, abs=2)
    dphi = np.angle(x[1:] * np.conj(x[:-1]))
    assert np.allclose(dphi, 2 * np.pi * 0.1, atol=1e-3)   # aucun saut de phase entre blocs
    src.apply(TunerSettings(center_hz=101e6, sample_rate=1e6))
    now[0] += 0.01
    _, _, gap = src.read_stream(pos)
    assert gap
