import datetime as dt

import numpy as np
import pytest

from hackrf_spectra.dsp.sweep import SweepAssembler, SweepPlan
from hackrf_spectra.hw.source import SimulatedEmitter
from hackrf_spectra.hw.sweep_source import SimulatedSweepSource
from hackrf_spectra.io.sweep_csv import SweepCsvWriter, default_filename, format_line, read_sweep_csv


def test_line_format_matches_hackrf_sweep():
    ts = dt.datetime(2026, 12, 14, 9, 5, 7, 42).timestamp()
    line = format_line(ts, 2400000000, 1000000.0, 20, [-70.123, -3.0])
    assert line == "2026-12-14, 09:05:07.000042, 2400000000, 2405000000, 1000000.00, 20, -70.12, -3.00\n"


# Lignes copiées du format de sortie de hackrf_sweep (champs et précisions de hackrf_sweep.c).
SAMPLE = """2026-12-14, 10:00:00.250000, 2400000000, 2405000000, 1000000.00, 20, -70.00, -71.00, -69.50, -72.00, -60.00
2026-12-14, 10:00:00.250000, 2410000000, 2415000000, 1000000.00, 20, -70.00, -70.00, -70.00, -70.00, -70.00
2026-12-14, 10:00:01.250000, 2400000000, 2405000000, 1000000.00, 20, -75.00, -71.00, -69.50, -72.00, -40.00
"""


def test_read_hackrf_sweep_file_keeps_max_per_bin(tmp_path):
    p = tmp_path / "ref.csv"
    p.write_text(SAMPLE)
    rec = read_sweep_csv(p)
    assert rec.lines == 3
    assert rec.freqs[0] == 2400500000
    assert rec.max_db[0] == -70
    i = int(np.flatnonzero(rec.freqs == 2404500000)[0])
    assert rec.max_db[i] == -40
    assert rec.bin_width == 1e6


def test_written_file_round_trips(tmp_path):
    src = SimulatedSweepSource(emitters=[SimulatedEmitter(433.92e6, -10.0)], realtime=False)
    src.plan = SweepPlan.create([(420, 440)], 25_000)
    src.assembler = SweepAssembler(src.plan)
    w = SweepCsvWriter(tmp_path / "x.csv", src.plan)
    src.assembler.on_segments = w.write_segments
    src.generate(2)
    w.close()
    rec = read_sweep_csv(tmp_path / "x.csv")
    assert rec.freqs.size == src.plan.total_bins
    assert rec.freqs[int(np.argmax(rec.max_db))] == pytest.approx(433.92e6, abs=25e3)
    np.testing.assert_allclose(rec.freqs, src.assembler.freqs, atol=1)


def test_default_filename():
    name = default_filename("bureau", "telescopique", 16, 20, False, dt.datetime(2026, 12, 14))
    assert name == "2026-12-14_bureau_telescopique_L16-G20-A0.csv"
