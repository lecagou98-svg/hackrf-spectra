import numpy as np
import pytest

from hackrf_spectra.dsp.sweep import (BYTES_PER_BLOCK, SweepAssembler, SweepPlan,
                                      burst_intercept_probability, fft_size_for_bin_width, make_block,
                                      parse_header, repeated_intercept_probability, segment_columns)
from hackrf_spectra.hw.source import SimulatedEmitter
from hackrf_spectra.hw.sweep_source import SimulatedSweepSource


def test_fft_size_matches_hackrf_sweep():
    # hackrf_sweep : N = 20e6 / w puis multiple impair de 4 suivant.
    assert fft_size_for_bin_width(1_000_000) == 20
    assert fft_size_for_bin_width(100_000) == 204
    assert fft_size_for_bin_width(25_000) == 804
    assert fft_size_for_bin_width(2445) == 8180
    for w in (2445, 10_000, 50_000, 333_333, 5_000_000):
        n = fft_size_for_bin_width(w)
        assert (n + 4) % 8 == 0


def test_plan_rounds_up_to_20_mhz_steps_like_hackrf_sweep():
    plan = SweepPlan.create([(2400, 2490)], 100_000)
    assert plan.ranges_mhz == ((2400, 2500),)
    assert plan.steps == 5
    f = plan.frequencies()
    assert f.size == plan.total_bins == 100e6 / 5e6 * (204 // 4)
    assert f[0] == pytest.approx(2400e6 + plan.bin_width / 2)
    with pytest.raises(ValueError):
        SweepPlan.create([(100, 6100)], 1e6)
    with pytest.raises(ValueError):
        SweepPlan.create([(1, 6000)], 2445)  # trop de cases


def test_segment_columns_give_bin_centres_of_hackrf_sweep():
    # La case i de la tranche basse est centrée sur f + (i + 0,5) × largeur.
    for n in (20, 204, 804):
        bw = 20e6 / n
        low, high = segment_columns(n)
        rel = np.where(low > n / 2, low - n, low) * bw + 7.5e6
        assert rel == pytest.approx((np.arange(n // 4) + 0.5) * bw)
        rel_hi = high * bw + 7.5e6
        assert rel_hi == pytest.approx(10e6 + (np.arange(n // 4) + 0.5) * bw)


def test_header_round_trip():
    b = make_block(2_412_000_000, np.zeros(100, np.complex64))
    assert b.size == BYTES_PER_BLOCK
    assert parse_header(b) == 2_412_000_000


def _sim(emitters, lo, hi, bin_hz):
    src = SimulatedSweepSource(emitters=emitters, realtime=False)
    src.plan = SweepPlan.create([(lo, hi)], bin_hz)
    src.assembler = SweepAssembler(src.plan)
    return src


def test_assembled_sweep_places_carrier_at_right_frequency():
    src = _sim([SimulatedEmitter(433.92e6, -10.0)], 420, 460, 25_000)
    src.generate(2)
    frame = src.assembler.take()
    assert frame.new_sweeps == 2
    freqs = src.assembler.freqs
    i = int(np.argmax(frame.peak))
    assert freqs[i] == pytest.approx(433.92e6, abs=25e3)
    assert not np.isnan(frame.live).any()
    # Le niveau suit la convention hackrf_sweep : porteuse à -10 dBFS -> ~ -16 dB (Hann).
    assert frame.peak[i] == pytest.approx(-16.0, abs=1.5)
    assert np.median(frame.peak) < -40


def test_carrier_found_in_every_quarter_of_a_step():
    # Les 4 tranches de 5 MHz d'un pas (interleaved) doivent toutes être couvertes.
    for off in (1.3e6, 6.1e6, 11.7e6, 17.2e6):
        f = 880e6 + off
        src = _sim([SimulatedEmitter(f, -15.0)], 880, 900, 100_000)
        src.generate(1)
        frame = src.assembler.take()
        assert src.assembler.freqs[int(np.argmax(frame.peak))] == pytest.approx(f, abs=100e3)


def test_take_resets_accumulation():
    src = _sim([], 100, 120, 1_000_000)
    src.generate(3)
    assert src.assembler.take().new_sweeps == 3
    frame = src.assembler.take()
    assert frame.new_sweeps == 0 and frame.peak is None


def test_blocks_outside_plan_or_without_header_are_ignored():
    src = _sim([], 100, 120, 1_000_000)
    junk = np.zeros(BYTES_PER_BLOCK, np.uint8)
    other = make_block(900_000_000, np.zeros(10, np.complex64))
    src.assembler.feed(np.concatenate([junk, other]))
    assert src.assembler.take().new_sweeps == 0


def test_intercept_probability():
    # Balayage de 100 ms, observation 0,1 ms : salve de 10 ms vue 1 fois sur ~10.
    p = burst_intercept_probability(10e-3, 0.1, 1e-4)
    assert p == pytest.approx(0.101)
    assert burst_intercept_probability(0.2, 0.1, 1e-4) == 1.0
    assert repeated_intercept_probability(0.1, 10) == pytest.approx(1 - 0.9 ** 10)


def test_threaded_simulated_source_produces_sweeps():
    import time
    src = SimulatedSweepSource(realtime=False)
    src.configure(SweepPlan.create([(2400, 2500)], 1_000_000))
    src.start()
    try:
        t0 = time.monotonic()
        total = 0
        while total < 3 and time.monotonic() - t0 < 5:
            time.sleep(0.05)
            total += src.take().new_sweeps
        assert total >= 3
    finally:
        src.stop()
    assert not src.running


def test_step_start_flag():
    plan = SweepPlan.create([(2410, 2510)], 10_000)
    assert plan.near_step_start(2410.0349e6)
    assert plan.near_step_start(2430.005e6)
    assert not plan.near_step_start(2437e6)
    assert not plan.near_step_start(2600e6)
    wide = SweepPlan.create([(1, 6000)], 1_000_000)
    assert wide.near_step_start(1.5e6)
    assert not wide.near_step_start(100e6)
