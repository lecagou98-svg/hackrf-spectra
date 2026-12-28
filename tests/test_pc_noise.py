"""Test de bruit du PC : raies et remontée du plancher par rapport à la référence."""

import os
import time

import numpy as np
import pytest

from hackrf_spectra.dsp.pc_noise import (BAD, CLEAN, CONDITION_NAMES, CPU_LOADED, HACKRF_NEAR, LIGHT, LOW_BAND,
                                         ON_MAINS, REFERENCE, REFERENCE_CHECK, watched_bands, CpuLoad, Measurement,
                                         analyse, difference_curve, power_source)

FREQS = np.arange(1e6, 6000e6, 1e6) + 0.5e6
GAINS = {"lna_db": 24, "vga_db": 30, "amp": False}


def _measure(name, seed, lines=(), rise=None, gains=GAINS, jitter=0.3):
    """Bruit à −70 dB, relais 4G à −45 dB (791–821 MHz). ``lines`` : (MHz, dB au-dessus) ;
    ``rise`` : (début MHz, fin MHz, dB) remontée large du plancher."""
    rng = np.random.default_rng(seed)
    db = -70 + rng.normal(0, jitter, FREQS.size)
    f = FREQS / 1e6
    db[(f >= 791) & (f <= 821)] = -45 + rng.normal(0, jitter, int(((f >= 791) & (f <= 821)).sum()))
    if rise is not None:
        lo, hi, d = rise
        db[(f >= lo) & (f <= hi)] += d
    for mhz, d in lines:
        i = int(np.argmin(np.abs(f - mhz)))
        db[i] = max(db[i], -70 + d)
    return Measurement(name, FREQS, db + 3, db, 30, dict(gains))


def _band(name):
    return next(b for b in watched_bands() if b.name == name)


def test_clean_pc():
    r = analyse([_measure(REFERENCE, 1), _measure(ON_MAINS, 2), _measure(REFERENCE_CHECK, 3)])
    assert r.verdicts[ON_MAINS] == CLEAN
    assert r.lines == []
    assert "propre" in r.verdict_text()
    assert r.variation_known and not r.warnings


def test_lines_and_floor_rise_from_charger():
    ref = _measure(REFERENCE, 1)
    mains = _measure(ON_MAINS, 2, lines=[(48.5, 18), (96.5, 8), (433.5, 8.5)], rise=(1, 60, 4))
    near = _measure(HACKRF_NEAR, 4, lines=[(48.5, 25), (2400.5, 9)])
    r = analyse([ref, mains, near, _measure(REFERENCE_CHECK, 3)])
    assert r.verdicts[ON_MAINS] == BAD                       # raie de 18 dB > 10 dB
    freqs = sorted(round(ln.freq_hz / 1e6, 1) for ln in r.lines_of(ON_MAINS))
    assert freqs == [48.5, 96.5, 433.5]
    line48 = next(ln for ln in r.lines_of(ON_MAINS) if round(ln.freq_hz / 1e6) == 48)
    assert line48.excess_db == pytest.approx(18, abs=1)
    assert line48.also_in == [HACKRF_NEAR]
    assert line48.band == "HF et VHF basse"
    cell = r.cell(ON_MAINS, LOW_BAND)
    assert cell.rise_db == pytest.approx(4, abs=0.5) and cell.verdict == BAD
    assert r.cell(ON_MAINS, _band("ISM 433 MHz")).verdict == LIGHT
    assert r.cell(ON_MAINS, _band("TNT")).verdict == CLEAN
    assert r.cell(HACKRF_NEAR, _band("ISM 2,4 GHz (Wi-Fi, Bluetooth)")).lines == 1
    assert "secteur" in r.verdict_text() and "batterie" in r.summary(ON_MAINS)


def test_site_variation_raises_threshold():
    """Le relais 4G a varié de 8 dB entre les deux références : un écart de 8 dB à cet endroit n'est pas une raie."""
    ref = _measure(REFERENCE, 1)
    check = _measure(REFERENCE_CHECK, 3)
    f = FREQS / 1e6
    relay = (f >= 791) & (f <= 821)
    check.mean_db[relay] += 8
    cond = _measure(CPU_LOADED, 2)
    cond.mean_db[relay] += 8
    r = analyse([ref, check, cond])
    assert r.lines_of(CPU_LOADED) == []
    r2 = analyse([ref, cond])                                 # sans contrôle : faux positif possible, signalé
    assert r2.lines_of(CPU_LOADED) and any("variation naturelle" in w for w in r2.warnings)


def test_needs_reference_and_same_gains():
    r = analyse([_measure(ON_MAINS, 2)])
    assert r.reference is None and any("Mesurez d'abord" in w for w in r.warnings)
    r = analyse([_measure(REFERENCE, 1), _measure(ON_MAINS, 2, gains={"lna_db": 16, "vga_db": 30, "amp": False})])
    assert any("mêmes gains" in w for w in r.warnings)


def test_difference_curve_keeps_narrow_lines():
    ref, m = _measure(REFERENCE, 1), _measure(ON_MAINS, 2, lines=[(48.5, 18)])
    x, y = difference_curve(ref, m)
    assert y[np.argmin(np.abs(x - 47.5))] == pytest.approx(18, abs=1)


def test_conditions_and_helpers():
    assert CONDITION_NAMES[0] == REFERENCE and CONDITION_NAMES[-1] == REFERENCE_CHECK
    assert power_source() in ("secteur", "batterie", "inconnue")
    load = CpuLoad(threads=1, size=64)
    load.start()
    t0 = time.monotonic()
    while load.iterations == 0 and time.monotonic() - t0 < 5:
        time.sleep(0.01)
    load.stop()
    assert load.iterations > 0 and not load.running


# -- fenêtre ------------------------------------------------------------------------------------
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture
def app():
    QtWidgets = pytest.importorskip("PySide6.QtWidgets")
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


class _Clock:
    t = 0.0

    def __call__(self):
        return self.t


def test_window_measures_with_cpu_load_and_exports(app, tmp_path):
    from hackrf_spectra.ui.pc_noise_window import PcNoiseWindow

    clock = _Clock()
    w = PcNoiseWindow(gains_getter=lambda: dict(GAINS), power_getter=lambda: "batterie",
                      cpu_load=CpuLoad(threads=1, size=32), clock=clock)
    try:
        ref = _measure(REFERENCE, 1)
        w.start_measure(REFERENCE, 10)
        for _ in range(3):
            w.feed(ref.freqs_hz, ref.max_db, ref.mean_db, 1)
        clock.t = 11
        w._on_tick()
        assert not w.measuring and w.condition_box.currentText() == ON_MAINS

        w.condition_box.setCurrentText(CPU_LOADED)
        assert w.cpu_check.isChecked()
        cpu = _measure(CPU_LOADED, 2, lines=[(48.5, 15)])
        w.start_measure(CPU_LOADED, 10)
        assert w.cpu.running
        for _ in range(3):
            w.feed(cpu.freqs_hz, cpu.max_db, cpu.mean_db, 1)
        clock.t = 30
        w._on_tick()
        assert not w.cpu.running
        assert w.notes[CPU_LOADED] == {"power": "batterie", "cpu_load": True}
        assert w.result.verdicts[CPU_LOADED] == BAD
        assert w.lines_table.rowCount() == 1
        assert "Raies du PC (1)" == w.tabs.tabText(1)

        tuned = []
        w.tune_requested.connect(tuned.append)
        w._on_line_double_clicked(0, 0)
        assert tuned == [pytest.approx(48.5e6)]

        path = w.export(tmp_path)
        text = path.read_text(encoding="utf-8-sig")
        assert "Verdict" in text and "48,500" in text and "processeur chargé" in text
        assert len(list(tmp_path.glob("*.csv"))) == 3          # synthèse + une courbe par condition
        assert list(tmp_path.glob("*.png"))
    finally:
        w.shutdown()


def test_window_aborts_when_gains_change(app):
    from hackrf_spectra.ui.pc_noise_window import PcNoiseWindow

    gains = dict(GAINS)
    w = PcNoiseWindow(gains_getter=lambda: dict(gains), power_getter=lambda: "secteur", clock=_Clock())
    try:
        w.start_measure(REFERENCE, 10)
        assert "batterie" in w.status.text()
        gains["lna_db"] = 32
        m = _measure(REFERENCE, 1)
        w.feed(m.freqs_hz, m.max_db, m.mean_db, 1)
        assert not w.measuring and "gains" in w.status.text()
    finally:
        w.shutdown()


def test_main_window_menu_and_feed(app, tmp_path):
    from PySide6 import QtCore

    from hackrf_spectra.ui.main_window import MainWindow

    settings = QtCore.QSettings(str(tmp_path / "t.ini"), QtCore.QSettings.IniFormat)
    mw = MainWindow(settings=settings)
    try:
        texts = [a.text() for a in mw.hardware_menu.actions()]
        assert "Test de bruit du PC (réception seule)…" in texts
        win = mw.open_pc_noise()
        assert win is mw.open_pc_noise()
    finally:
        mw.close()
