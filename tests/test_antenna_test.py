"""Test d'antennes : classement par bande à partir d'émetteurs ambiants simulés."""

import os

import numpy as np
import pytest

from hackrf_spectra.dsp.antenna_test import (ambient_bands, FAIR, GOOD, NO_GAIN, POOR, UNKNOWN, WITNESS_NAME,
                                             Accumulator, Measurement, analyse, band_level, relative_gains)

FREQS = np.arange(70e6, 6000e6, 1e6) + 0.5e6
GAINS = {"lna_db": 32, "vga_db": 20, "amp": False}


def _band(name_start):
    return next(b for b in ambient_bands() if b.name.startswith(name_start))


def _measure(name, gain_by_band, seed, gains=GAINS):
    """Bruit à −70 dB ; dans chaque bande ambiante, 30 % des cases portent un émetteur à −40 dB
    (vu sans antenne à −62 dB), plus le gain de l'antenne dans cette bande."""
    rng = np.random.default_rng(seed)
    db = -70 + rng.normal(0, 0.5, FREQS.size)
    f = FREQS / 1e6
    em = np.random.default_rng(99)
    for band in ambient_bands():
        sel = np.flatnonzero((f >= band.low_mhz) & (f <= band.high_mhz))
        on = sel[em.random(sel.size) < 0.3]
        if band.name.startswith("Wi-Fi 5 GHz (haut)"):
            continue                                   # aucun émetteur ambiant ici
        g = gain_by_band(band)
        db[on] = np.maximum(db[on], -40 + g + rng.normal(0, 0.5, on.size))
    return Measurement(name, FREQS, db, db - 3, 20, dict(gains))


def witness():
    return _measure(WITNESS_NAME, lambda b: -22, 1)


def wideband():
    return _measure("Télescopique", lambda b: 0, 2)


def blade():
    # Lame Wi-Fi : bonne à 2,4 et 5 GHz, sourde sous 800 MHz (presque comme sans antenne).
    return _measure("Lame 2,4/5", lambda b: 3 if b.low_mhz >= 2400 else (-26 if b.low_mhz < 800 else -10), 3)


def test_ambient_bands_are_downlinks_and_broadcast():
    names = [b.name for b in ambient_bands()]
    assert "Radio FM" in names and "TNT" in names and "DECT" in names
    assert not any("montant" in n for n in names)
    assert [b.low_mhz for b in ambient_bands()] == sorted(b.low_mhz for b in ambient_bands())


def test_band_level_finds_emitters_and_floor():
    lv = band_level(wideband(), _band("TNT"))
    assert lv.level_db == pytest.approx(-40, abs=1.5)
    assert lv.floor_db == pytest.approx(-70, abs=1.5)
    assert band_level(wideband(), type(_band("TNT"))(10, 20, "hors plage")) is None


def test_verdicts_per_band():
    r = analyse([witness(), wideband(), blade()])
    assert r.witness == WITNESS_NAME and r.antennas == ["Télescopique", "Lame 2,4/5"]
    assert r.cell("Télescopique", _band("Radio FM")).verdict == GOOD
    assert r.cell("Télescopique", _band("Radio FM")).over_witness_db == pytest.approx(22, abs=2)
    fm_blade = r.cell("Lame 2,4/5", _band("Radio FM"))
    assert fm_blade.verdict == NO_GAIN                 # moins fort que sans antenne
    assert r.cell("Lame 2,4/5", _band("GSM 900")).verdict == FAIR   # 10 dB sous la meilleure
    assert r.cell("Lame 2,4/5", _band("ISM 2,4")).verdict == GOOD
    assert r.cell("Lame 2,4/5", _band("ISM 2,4")).vs_best_db == pytest.approx(0, abs=1.5)
    assert r.cell("Télescopique", _band("Wi-Fi 5 GHz (haut)")).verdict == UNKNOWN
    assert not r.warnings
    s = r.summary("Lame 2,4/5")
    assert "reçoit bien" in s and "Wi-Fi 2,4 GHz" in s and "faible" in s


def test_poor_when_far_below_best():
    deaf = _measure("Sourde", lambda b: -20, 4)
    r = analyse([wideband(), deaf])
    assert r.cell("Sourde", _band("TNT")).verdict == POOR
    assert any("témoin" in w for w in r.warnings)


def test_warns_on_different_gains():
    other = _measure("Autre", lambda b: 0, 5, gains={**GAINS, "amp": True})
    r = analyse([wideband(), other])
    assert any("mêmes gains" in w for w in r.warnings)


def test_relative_gains_for_profiles():
    gains = dict((b.name, d) for b, d, _n in relative_gains(wideband(), blade()))
    assert gains["ISM 2,4 GHz (Wi-Fi, Bluetooth)"] == pytest.approx(3, abs=1)
    assert gains["GSM 900 descendant"] == pytest.approx(-10, abs=1)
    assert "Radio FM" not in gains                     # la lame n'y voit plus les émetteurs


def test_accumulator_max_hold_and_plan_change():
    acc = Accumulator("A", GAINS, 10, now=0.0)
    a = np.full(5, -80.0)
    b = a.copy()
    b[2] = -30
    acc.feed(np.arange(5) * 1e6 + 100e6, a, a)
    acc.feed(np.arange(5) * 1e6 + 100e6, b, a, sweeps=2)
    assert not acc.done(5.0) and acc.done(10.0)
    m = acc.result(10.0)
    assert m.max_db[2] == -30 and m.sweeps == 3
    with pytest.raises(ValueError):
        acc.feed(np.arange(6) * 1e6 + 100e6, np.zeros(6), None)
    with pytest.raises(ValueError):
        Accumulator("B", GAINS, 10, now=0.0).result(10.0)


# -- fenêtre ----------------------------------------------------------------------------------
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture(scope="module")
def app():
    QtWidgets = pytest.importorskip("PySide6.QtWidgets")
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def test_window_measures_exports_and_saves_profiles(app, tmp_path):
    from hackrf_spectra.mission.antennas import AntennaStore
    from hackrf_spectra.ui.antenna_test_window import AntennaTestWindow

    t = [0.0]
    store = AntennaStore(tmp_path / "profils-antennes.json")
    w = AntennaTestWindow(names=["Télescopique", "Lame 2,4/5"], store=store, gains_getter=lambda: dict(GAINS),
                          folder_getter=lambda: tmp_path, clock=lambda: t[0])
    for m in (witness(), wideband(), blade()):
        w.start_measure(m.antenna, duration_s=5)
        assert w.measuring
        for _ in range(4):
            w.feed(m.freqs_hz, m.max_db, m.mean_db)
            t[0] += 2
        w._on_tick()
        assert not w.measuring
    assert [m.antenna for m in w.measures] == [WITNESS_NAME, "Télescopique", "Lame 2,4/5"]
    assert w.table.columnCount() == 3 and w.table.rowCount() == len(ambient_bands())
    assert "reçoit bien" in w.summary.text()

    path = w.export()
    assert path.parent == tmp_path / "tests-antennes"
    text = path.read_text(encoding="utf-8-sig")
    assert "Lame 2,4/5" in text and "Bonne" in text
    assert len(list(path.parent.glob("*.csv"))) == 4 and list(path.parent.glob("*.png"))

    saved = w.save_profiles("Télescopique")
    assert [p.name for p in saved] == ["Lame 2,4/5"]
    assert store.get("Lame 2,4/5").gain_at(2440e6) == pytest.approx(3, abs=1)
    w.shutdown()


def test_window_aborts_when_gains_change(app):
    from hackrf_spectra.ui.antenna_test_window import AntennaTestWindow

    gains = dict(GAINS)
    w = AntennaTestWindow(gains_getter=lambda: dict(gains), clock=lambda: 0.0)
    w.start_measure("X", duration_s=5)
    gains["lna_db"] = 40
    m = wideband()
    w.feed(m.freqs_hz, m.max_db, m.mean_db)
    assert not w.measuring and "gains" in w.status.text()
    w.shutdown()
