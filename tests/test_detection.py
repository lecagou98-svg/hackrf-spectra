import numpy as np
import pytest

from hackrf_spectra.dsp.bandplan import FRENCH_BANDS, PRESETS, SCAN_PLANS, complement_windows, t6_windows
from hackrf_spectra.dsp.regions import REGIONS
from hackrf_spectra.dsp.detection import Persistence, SignalTracker, detect, noise_floor
from hackrf_spectra.dsp.sweep import SweepPlan


def spectrum(seed=0):
    rng = np.random.default_rng(seed)
    freqs = 2400e6 + (np.arange(2000) + 0.5) * 50e3
    db = -80 + rng.normal(0, 1.0, freqs.size)
    return freqs, db.astype(np.float32)


def test_noise_floor_ignores_wide_signal():
    freqs, db = spectrum()
    db[400:800] = -50  # "Wi-Fi" de 20 MHz
    floor = noise_floor(freqs, db)
    assert np.all(floor[400:800] < -75)


def test_detect_groups_adjacent_bins_and_reports_peak():
    freqs, db = spectrum()
    db[100:104] = [-60, -55, -50, -58]
    db[1500] = -40
    found = detect(freqs, db, threshold_db=10)
    assert len(found) == 2
    assert found[0].freq_hz == pytest.approx(freqs[102])
    assert found[0].level_db == pytest.approx(-50)
    assert found[0].width_hz == pytest.approx(4 * 50e3)
    assert found[1].freq_hz == pytest.approx(freqs[1500])
    assert found[1].snr_db > 30


def test_no_false_detection_on_noise():
    freqs, db = spectrum(3)
    assert detect(freqs, db, threshold_db=10) == []


def test_tracker_keeps_short_burst_and_counts_occupancy():
    t = [0.0]
    tr = SignalTracker(clock=lambda: t[0])
    freqs, db = spectrum()
    burst = db.copy()
    burst[700] = -30
    cont = db.copy()
    cont[100] = -40
    both = cont.copy()
    both[700] = -30
    for i in range(10):
        t[0] = i
        tr.update(detect(freqs, both if i == 2 else cont))
    sigs = {round(s.freq_hz): s for s in tr.signals}
    c = sigs[round(freqs[100])]
    b = sigs[round(freqs[700])]
    assert c.hits == 10 and c.occupancy == 1.0
    assert b.hits == 1 and b.first_seen == 2 and b.last_seen == 2
    assert b.occupancy == pytest.approx(1 / 8)
    assert b.max_db == pytest.approx(-30)


def test_persistence_decay():
    p = Persistence(decay_db_per_s=10)
    p.update(np.array([-20.0]), now=0)
    v = p.update(np.array([-80.0]), now=1)
    assert v[0] == pytest.approx(-30)
    inf = Persistence(0)
    inf.update(np.array([-20.0]), now=0)
    assert inf.update(np.array([-80.0]), now=100)[0] == -20


def test_band_plan_lookup():
    band_name = REGIONS["FR"].band_name
    assert band_name(433.92e6) == "ISM 433 MHz"
    assert band_name(897.4e6).startswith("GSM 900 montant")
    assert band_name(1890e6) == "DECT"
    assert band_name(2437e6).startswith("ISM 2,4 GHz")
    assert band_name(100e6) == "Radio FM"
    assert band_name(7e6) == ""
    for b in FRENCH_BANDS:
        assert b.low_mhz < b.high_mhz


def test_t6_plan_matches_the_form():
    w = t6_windows()
    # 1 + 2 + 5 + 1 + 2 + 4 + 1 + 5 fenêtres de 20 MHz, plus FPV en un bloc.
    assert len(w) == 22
    assert all(x.high_mhz - x.low_mhz == 20 for x in w[:-1])
    assert (w[-1].low_mhz, w[-1].high_mhz) == (5600, 5900)
    for x in w:
        SweepPlan.create([(x.low_mhz, x.high_mhz)], 25_000)


def test_complement_plan_covers_the_mobile_uplinks_missing_from_t6():
    w = complement_windows()
    assert len(w) == 14
    for x in w:
        SweepPlan.create([(x.low_mhz, x.high_mhz)], 250_000 if x.high_mhz - x.low_mhz > 20 else 25_000)

    def covered(lo, hi, windows):
        return all(any(x.low_mhz <= f < x.high_mhz for x in windows) for f in range(lo, hi))

    # Voies montantes attribuées en métropole (Arcep) : 700, 800, 2100, 2600 MHz, 5G 3,5 GHz.
    for lo, hi in ((703, 733), (832, 862), (1920, 1980), (2500, 2570), (3400, 3800),
                   (5150, 5350), (5470, 5725)):
        assert covered(lo, hi, w), (lo, hi)
        assert not covered(lo, hi, t6_windows()), (lo, hi)
    # Les voies montantes 900 et 1800 MHz sont déjà dans le plan T6.
    for lo, hi in ((880, 915), (1710, 1785)):
        assert covered(lo, hi, t6_windows())
    assert [p.key for p in SCAN_PLANS] == ["T6", "4G5G", "MONTANT"]
    up = SCAN_PLANS[2].windows
    assert len(up) == 17
    for lo, hi in ((703, 733), (832, 862), (876, 915), (1710, 1785), (1920, 1980), (2500, 2570)):
        assert covered(lo, hi, up), (lo, hi)


def test_presets_are_valid_plans():
    for p in PRESETS:
        SweepPlan.create([(p.low_mhz, p.high_mhz)], p.bin_hz)


def test_noise_guard_matches_gamma_statistics():
    from hackrf_spectra.dsp.detection import noise_guard_db
    # Une seule FFT (bruit exponentiel), 10 000 cases : ~13 dB au-dessus de la médiane.
    assert noise_guard_db(1, 10_000, 3) == pytest.approx(13.4, abs=0.3)
    # Plus on moyenne, plus le seuil nécessaire baisse.
    assert noise_guard_db(4, 10_000) < noise_guard_db(1, 10_000)
    assert noise_guard_db(400, 6000) < 2


def test_fine_bins_no_false_detection_on_real_sweep_noise():
    from hackrf_spectra.dsp.detection import noise_guard_db
    from hackrf_spectra.dsp.sweep import SweepAssembler, analysis_frames
    from hackrf_spectra.hw.source import SimulatedEmitter
    from hackrf_spectra.hw.sweep_source import SimulatedSweepSource
    src = SimulatedSweepSource(emitters=[SimulatedEmitter(2411.3e6, -30.0)], realtime=False)
    src.plan = SweepPlan.create([(2400, 2420)], 10_000)
    src.assembler = SweepAssembler(src.plan)
    freqs = src.assembler.freqs
    thr = max(10.0, noise_guard_db(analysis_frames(src.plan.fft_size), freqs.size, 3))
    for _ in range(10):
        src.generate(3)
        frame = src.assembler.take()
        found = detect(freqs, frame.peak, thr)
        assert len(found) == 1, [f.freq_hz for f in found]
        assert found[0].freq_hz == pytest.approx(2411.3e6, abs=10e3)
