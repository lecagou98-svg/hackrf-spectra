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
