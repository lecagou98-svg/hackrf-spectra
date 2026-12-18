"""Mode amplificateur faible bruit : LNA externe en amont du HackRF."""

import json
import os
import time

import numpy as np
import pytest

from hackrf_spectra.dsp.sweep import SweepAssembler, SweepPlan
from hackrf_spectra.hw.external_lna import (HACKRF_MAX_INPUT_DBM, TX_BLOCKED, ExternalLna,
                                            internal_gains_with_lna)
from hackrf_spectra.hw.source import SimulatedEmitter
from hackrf_spectra.hw.sweep_source import SimulatedSweepSource


def test_gain_flat_by_band_and_off():
    lna = ExternalLna()
    f = np.array([100e6, 900e6, 2400e6, 5800e6])
    assert not lna.gains(f).any() and lna.offsets(f) is None  # coupé : rien à déduire
    lna.enabled = True
    assert np.allclose(lna.gains(f), 20.0)
    lna.set_bands_text("50-1000 23,5\n2000-3000 17")
    assert np.allclose(lna.gains(f), [23.5, 23.5, 17.0, 20.0])  # hors bandes : gain unique
    assert lna.offsets(f).dtype == np.float32
    assert lna.max_antenna_dbm(2400e6) == pytest.approx(HACKRF_MAX_INPUT_DBM - 17)
    assert "23,5" in lna.bands_text()
    with pytest.raises(ValueError):
        lna.set_bands_text("50-1000 80")
    assert lna.to_settings()["lnaExterneGainDb"] == 20.0 and lna.to_settings()["lnaExterneBandes"].count(";") == 1


def test_internal_gains_lowered_and_amp_off():
    new_if, amp, msg = internal_gains_with_lna(24, True)
    assert (new_if, amp) == (8, False) and "coupé" in msg and "24 → 8" in msg
    assert internal_gains_with_lna(8, False)[:2] == (0, False)
    assert internal_gains_with_lna(0, False) == (0, False, "")


def _sim(offset=None):
    src = SimulatedSweepSource(emitters=[SimulatedEmitter(433.92e6, -20.0)], realtime=False, seed=7)
    src.plan = SweepPlan.create([(420, 440)], 100_000)
    src.assembler = SweepAssembler(src.plan)
    got = []
    src.assembler.on_segments = lambda ts, f, lo, hi: got.append((f, lo.copy(), hi.copy()))
    if offset is not None:
        src.assembler.set_level_offset(offset)
    src.generate(1)
    return src.assembler.take(), got


def test_assembler_subtracts_lna_gain_everywhere():
    plain, seg_plain = _sim()
    n = plain.peak.size
    corrected, seg_corr = _sim(np.full(n, 20.0))
    assert np.allclose(corrected.peak, plain.peak - 20.0, atol=1e-4)
    assert np.allclose(corrected.live, plain.live - 20.0, atol=1e-4)
    # Les tranches transmises à l'enregistrement (CSV, relevés) sont corrigées aussi.
    assert np.allclose(seg_corr[0][1], seg_plain[0][1] - 20.0, atol=1e-4)
    with pytest.raises(ValueError):
        SweepAssembler(SweepPlan.create([(420, 440)], 100_000)).set_level_offset(np.zeros(3))


def test_sweep_source_applies_lna_on_start_and_live():
    src = SimulatedSweepSource(emitters=[], realtime=False)
    src.plan = SweepPlan.create([(420, 440)], 100_000)
    lna = ExternalLna(enabled=True, gain_db=18.0)
    src.external_lna = lna
    src.assembler = None
    src.start()
    try:
        assert np.allclose(src.level_offset(), 18.0)
        lna.enabled = False
        src.set_external_lna(lna)
        assert src.level_offset() is None
    finally:
        src.close()


# -- interface -----------------------------------------------------------------
@pytest.fixture
def win(tmp_path):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6 import QtCore, QtWidgets

    QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    from hackrf_spectra.hw.source import SimulatedSource
    from hackrf_spectra.ui.main_window import MODE_SWEEP, SOURCE_SIMULATED, MainWindow

    settings = QtCore.QSettings(str(tmp_path / "s.ini"), QtCore.QSettings.IniFormat)
    emitters = [SimulatedEmitter(2437e6, -30.0)]
    w = MainWindow(source_factory=lambda kind: SimulatedSource(emitters=[]), settings=settings,
                   sweep_source_factory=lambda kind: SimulatedSweepSource(emitters=emitters, realtime=False))
    w.source_box.setCurrentText(SOURCE_SIMULATED)
    w.mode_box.setCurrentText(MODE_SWEEP)
    w.sweep.set_range(2400, 2500, 100_000)
    yield w
    w.close()


def _pump(w, frames=2, timeout=5.0):
    t0, got = time.monotonic(), 0
    while got < frames and time.monotonic() - t0 < timeout:
        time.sleep(0.02)
        f = w.sweep.refresh()
        if f is not None and f.new_sweeps:
            got += 1
    return got


def test_main_window_lna_mode(win):
    win.lna_spin.setValue(32)
    win.amp_check.setChecked(True)
    win.mission.ext_amp_check.setChecked(True)  # la case du panneau Mission active le même mode
    assert win.ext_lna_check.isChecked() and win.ext_lna.enabled
    assert not win.amp_check.isChecked() and win.lna_spin.value() == 16
    assert "LNA déduit" in win.sweep.view.unit and "−25 dBm" in win.ext_lna_label.text()
    assert win.hackrf_tx_problem() == TX_BLOCKED
    win.ext_lna_gain.setValue(22)
    assert "22 dB" in win.mission.ext_amp_check.text()

    assert win.start()
    assert np.allclose(win.sweep_source.level_offset(), 22.0)
    assert _pump(win) >= 1
    win.ext_lna_check.setChecked(False)
    assert not win.mission.ext_amp_check.isChecked() and win.sweep_source.level_offset() is None
    assert win.lna_spin.value() == 32 and not win.amp_check.isChecked()  # IF rétabli, ampli RF non
    assert win.hackrf_tx_problem() == ""
    win.stop()


def test_lna_recorded_in_survey_and_not_restored_at_startup(win, tmp_path):
    from PySide6 import QtCore

    p = win.mission
    p.new_plain("Essai LNA", tmp_path / "missions")
    win.ext_lna_check.setChecked(True)
    assert win.start()
    _pump(win, 1)
    p.zone_box.setEditText("Bureau")
    assert p.start_survey() == ""
    win.ext_lna_check.setChecked(False)  # refusé pendant un relevé
    assert win.ext_lna.enabled and win.ext_lna_check.isChecked()
    _pump(win, 2)
    survey = p.finish_survey()
    assert survey.reglages["ampliExterneDb"] == 20
    assert survey.reglages["niveauxRamenesAntenne"] is True and survey.reglages["lnaExterneGainDb"] == 20
    assert "-E20" in survey.name
    data = json.loads((p.mission.folder / "mission.json").read_text(encoding="utf-8"))
    assert any("lnaExterneGainDb" in s["reglages"] for s in data["releves"])
    win.stop()
    win._save_settings()
    s = QtCore.QSettings(str(tmp_path / "s.ini"), QtCore.QSettings.IniFormat)
    lna = ExternalLna(enabled=True)
    lna.load(s)
    assert not lna.enabled and lna.gain_db == 20.0


def test_stimulation_refuses_hackrf_tx_in_lna_mode(win):
    from hackrf_spectra.ui.stimulation_dialog import TAB_CARRIER

    win.ext_lna_check.setChecked(True)
    dlg = win.show_stimulation(TAB_CARRIER)
    dlg.consent_check.setChecked(True)
    assert dlg.transmit() == TX_BLOCKED
    assert dlg.start_sweep() == TX_BLOCKED
    dlg.shutdown()
