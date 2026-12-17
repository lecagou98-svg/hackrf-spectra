import os

import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
QtWidgets = pytest.importorskip("PySide6.QtWidgets")
from PySide6 import QtCore  # noqa: E402

from hackrf_spectra.hw.source import SimulatedEmitter, SimulatedSource  # noqa: E402
from hackrf_spectra.ui.main_window import MainWindow, SOURCE_SIMULATED, saturation_ratio  # noqa: E402
from hackrf_spectra.ui.spectrum_view import reduce_columns  # noqa: E402


def peak_mhz(window):
    return float(window.peak_status.text().split(":")[1].split("MHz")[0])


@pytest.fixture(scope="module")
def app():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


@pytest.fixture
def window(app, tmp_path):
    settings = QtCore.QSettings(str(tmp_path / "test.ini"), QtCore.QSettings.IniFormat)
    emitters = [SimulatedEmitter(101e6, -20.0), SimulatedEmitter(435e6, -30.0)]
    w = MainWindow(source_factory=lambda kind: SimulatedSource(emitters=emitters), settings=settings)
    w.source_box.setCurrentText(SOURCE_SIMULATED)
    yield w
    w.close()


def test_start_refresh_and_tune(window):
    assert window.start()
    window.freq_spin.setValue(100.0)
    for _ in range(3):
        window.refresh()
    assert peak_mhz(window) == pytest.approx(101.0, abs=0.01)
    window._on_tune_requested(433.92e6)
    assert window.source.settings.center_hz == pytest.approx(433.92e6)
    window.refresh()
    assert peak_mhz(window) == pytest.approx(435.0, abs=0.01)
    window.stop()
    assert window.source is None


def test_changing_fft_size_updates_resolution(window):
    window.fft_box.setCurrentIndex(window.fft_box.findData(1024))
    window.rate_box.setCurrentIndex(window.rate_box.findData(2e6))
    assert window.resolution_label.text().startswith("1.95")
    assert window.processor.config.fft_size == 1024


def test_settings_are_saved(window, tmp_path):
    window.freq_spin.setValue(868.0)
    window.close()
    assert float(window._settings.value("center_mhz")) == pytest.approx(868.0)


def test_saturation_ratio():
    x = np.zeros(1000, np.complex64)
    assert saturation_ratio(x) == 0
    x[:10] = 127 / 128
    assert saturation_ratio(x) == pytest.approx(0.01)


def test_reduce_columns_keeps_peaks():
    row = np.full(10000, -100.0, np.float32)
    row[1234] = -10
    out = reduce_columns(row, 4096)
    assert out.size <= 4096
    assert out.max() == -10


def test_start_button_shows_state_and_device(window):
    window.start_button.setChecked(True)
    assert window.start_button.text() == "Arrêter"
    assert window.start_button.isEnabled()
    assert "Source simulée" in window.device_label.text()
    assert "Firmware" in window.device_label.text()
    assert not window.source_box.isEnabled()
    window.start_button.setChecked(False)
    assert window.start_button.text() == "Démarrer"
    assert window.device_label.text() == "Aucun appareil"
    assert window.rate_status.text() == "Réception arrêtée"


def test_device_info_failure_does_not_block_start(app, tmp_path):
    from hackrf_spectra.hw.hackrf import HackRFError

    class NoInfoSource(SimulatedSource):
        name = "HackRF"

        def device_info(self):
            raise HackRFError("lecture firmware a échoué")

    settings = QtCore.QSettings(str(tmp_path / "t.ini"), QtCore.QSettings.IniFormat)
    w = MainWindow(source_factory=lambda kind: NoInfoSource(), settings=settings)
    w.start_button.setChecked(True)
    assert w.start_button.text() == "Arrêter"
    assert "informations indisponibles" in w.device_label.text()
    w.close()


# -- mode balayage ---------------------------------------------------------------
from hackrf_spectra.hw.source import SimulatedEmitter as _Em  # noqa: E402
from hackrf_spectra.hw.sweep_source import SimulatedSweepSource  # noqa: E402
from hackrf_spectra.ui.main_window import MODE_SWEEP, MODE_ZOOM  # noqa: E402
from hackrf_spectra.ui.sweep_panel import BAND_COL, SIGNATURE_COL  # noqa: E402


@pytest.fixture
def sweep_window(app, tmp_path):
    settings = QtCore.QSettings(str(tmp_path / "s.ini"), QtCore.QSettings.IniFormat)
    emitters = [_Em(2437e6, -15.0), _Em(2462e6, -20.0, burst_period_s=1e9, burst_length_s=0.0)]
    sources = []

    def factory(kind):
        src = SimulatedSweepSource(emitters=emitters, realtime=False)
        sources.append(src)
        return src

    w = MainWindow(source_factory=lambda kind: SimulatedSource(emitters=[]), settings=settings,
                   sweep_source_factory=factory)
    w.source_box.setCurrentText(SOURCE_SIMULATED)
    w.mode_box.setCurrentText(MODE_SWEEP)
    w.sweep.set_range(2400, 2500, 100_000)
    w.sources = sources
    yield w
    w.close()


def _pump(window, frames=1, timeout=5.0):
    import time
    t0 = time.monotonic()
    got = 0
    while got < frames and time.monotonic() - t0 < timeout:
        time.sleep(0.02)
        f = window.sweep.refresh()
        if f is not None and f.new_sweeps:
            got += 1
    return got


def test_sweep_mode_detects_and_lists_signal(sweep_window):
    w = sweep_window
    assert w.start()
    assert w.sweep_source is not None and w.source is None
    assert _pump(w, 3) == 3
    w.sweep._update_table()
    freqs = [float(w.sweep.table.item(r, 0).text()) for r in range(w.sweep.table.rowCount())]
    assert any(abs(f - 2437.0) < 0.2 for f in freqs)
    bands = [w.sweep.table.item(r, BAND_COL).text() for r in range(w.sweep.table.rowCount())]
    assert any("2,4 GHz" in b for b in bands)
    sigs = [w.sweep.table.item(r, SIGNATURE_COL) for r in range(w.sweep.table.rowCount())]
    assert all(i.text() for i in sigs)
    assert all("jamais une preuve" in i.toolTip() for i in sigs)
    assert w.sweep.view.unit == "dB"
    w.stop()
    assert w.sweep_source is None


def test_changing_range_while_sweeping_restarts(sweep_window):
    w = sweep_window
    assert w.start()
    _pump(w, 1)
    w.sweep.set_range(880, 915, 100_000)
    assert w.sweep_source.plan.ranges_mhz == ((880, 920),)
    assert "fin portée à 920 MHz" in w.sweep.plan_label.text()
    assert _pump(w, 1) == 1
    assert w.sweep.view._freqs_mhz[0] > 879


def test_mode_switch_and_jump_to_zoom(sweep_window):
    w = sweep_window
    w.start_button.setChecked(True)
    assert w.sweep_source is not None
    w.sweep.tune_requested.emit(2437e6)
    assert w.mode_box.currentText() == MODE_ZOOM
    assert w.sweep_source is None and w.source is not None
    assert w.source.settings.center_hz == pytest.approx(2437e6)
    w.start_button.setChecked(False)


def test_csv_recording_and_reference(sweep_window, tmp_path):
    from hackrf_spectra.io.sweep_csv import read_sweep_csv
    w = sweep_window
    assert w.start()
    path = tmp_path / "rec.csv"
    w.sweep.start_recording(path)
    _pump(w, 2)
    w.stop()
    rec = read_sweep_csv(path)
    assert rec.lines > 0
    w.sweep.set_reference(path)
    assert w.sweep.view.ref_curve.getData()[0].size == rec.freqs.size


def test_t6_plan_selects_windows(sweep_window):
    w = sweep_window
    assert w.start()
    w.sweep.t6_button.setChecked(True)
    assert (w.sweep.start_spin.value(), w.sweep.stop_spin.value()) == (88, 108)
    w.sweep._t6_remaining = 1
    w.sweep._t6_tick()
    assert w.sweep.t6_list.item(0).checkState() == QtCore.Qt.Checked
    assert (w.sweep.start_spin.value(), w.sweep.stop_spin.value()) == (138, 158)
    assert w.sweep_source.plan.ranges_mhz == ((138, 158),)
    w.sweep.t6_button.setChecked(False)


def test_complement_plan_runs_and_keeps_t6_checks(sweep_window):
    w = sweep_window
    assert w.start()
    w.sweep.t6_list.item(0).setCheckState(QtCore.Qt.Checked)
    w.sweep.select_plan("4G5G")
    assert w.sweep.t6_list.count() == 14
    assert w.sweep.t6_button.text() == "Lancer le plan 4G/5G"
    w.sweep.t6_button.setChecked(True)
    assert w.sweep_source.plan.ranges_mhz == ((700, 720),)
    w.sweep._t6_remaining = 1
    w.sweep._t6_tick()
    assert w.sweep.t6_list.item(0).checkState() == QtCore.Qt.Checked
    assert w.sweep_source.plan.ranges_mhz == ((720, 740),)
    # Changer de plan arrête le plan en cours et retrouve les cases cochées de chaque plan.
    w.sweep.select_plan("T6")
    assert not w.sweep._t6_timer.isActive()
    assert w.sweep.t6_list.count() == 22
    assert w.sweep.t6_list.item(0).checkState() == QtCore.Qt.Checked
    w.sweep.select_plan("4G5G")
    assert w.sweep.t6_list.item(0).checkState() == QtCore.Qt.Checked
    assert w.sweep.t6_list.item(1).checkState() == QtCore.Qt.Unchecked


def test_sweep_settings_saved(sweep_window):
    w = sweep_window
    w.sweep.set_range(863, 870, 25_000)
    w.close()
    assert int(w._settings.value("sweep/start_mhz")) == 863
    assert w._settings.value("mode") == MODE_SWEEP


def test_timer_is_precise(window):
    assert window.timer.timerType() == QtCore.Qt.PreciseTimer


def test_waterfall_ring_keeps_newest_on_top(app):
    from hackrf_spectra.ui.spectrum_view import WATERFALL_ROWS, SpectrumView
    v = SpectrumView()
    v.set_axis(np.linspace(100e6, 110e6, 64))
    v.set_levels(-100, 0)
    for level in (-100, -50, 0):
        v.push_waterfall(np.full(64, level, np.float32))
    img = v.image.image
    assert img.shape == (WATERFALL_ROWS, 64) and img.dtype == np.uint8
    assert img[0, 0] == 255 and img[1, 0] == 127 and img[2, 0] == 0
    v.set_levels(-50, 0)  # recalcul de l'historique
    assert v.image.image[1, 0] == 0 and v.image.image[0, 0] == 255


def test_sweep_view_navigation(sweep_window):
    w = sweep_window
    assert w.start()
    _pump(w, 1)
    p = w.sweep
    p.goto_spin.setValue(2410.0)
    x0, x1 = p.view.spectrum_plot.viewRange()[0]
    assert (x0, x1) == pytest.approx((2407.5, 2412.5))
    p.full_view.click()
    x0, x1 = p.view.spectrum_plot.viewRange()[0]
    assert x0 == pytest.approx(2400, abs=0.1) and x1 == pytest.approx(2500, abs=0.1)
    p.y_low.setValue(-90)
    p.y_high.setValue(-30)
    assert p.view.spectrum_plot.viewRange()[1] == pytest.approx([-90, -30])
    assert not p.view.spectrum_plot.vb.state["mouseEnabled"][1]


def test_antenna_test_window_is_fed_by_sweep(sweep_window):
    w = sweep_window
    texts = [a.text() for a in w.hardware_menu.actions()]
    assert "Test d'antennes (bandes couvertes)…" in texts
    win = w.open_antenna_test()
    assert win is w.open_antenna_test()
    assert w.start()
    win.start_measure("Télescopique 40 MHz–6 GHz", duration_s=0.01)
    import time
    t0 = time.monotonic()
    while win.measuring and time.monotonic() - t0 < 5:
        time.sleep(0.02)
        w.refresh()
        win._on_tick()
    assert [m.antenna for m in win.measures] == ["Télescopique 40 MHz–6 GHz"]
    assert win.measures[0].gains == vars(w.sweep_gains())
    w.stop()
    msg = w._prepare_antenna_sweep()
    assert w.sweep.plan().ranges_mhz[0][0] == 70 and "70–6000" in msg
    w.stop()
