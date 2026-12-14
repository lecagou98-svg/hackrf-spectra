import os
import time

import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
QtWidgets = pytest.importorskip("PySide6.QtWidgets")
from PySide6 import QtCore  # noqa: E402

from hackrf_spectra.hw.audio import AudioFifo, AudioUnavailable  # noqa: E402
from hackrf_spectra.hw.listener import Listener  # noqa: E402
from hackrf_spectra.hw.source import SimulatedEmitter, SimulatedSource, TunerSettings  # noqa: E402
from hackrf_spectra.dsp.demod import ListenSettings  # noqa: E402
from hackrf_spectra.ui.main_window import LISTEN_OFFSET_HZ, MODE_SWEEP, MODE_ZOOM, MainWindow, SOURCE_SIMULATED  # noqa: E402


class FakeAudio:
    def __init__(self):
        self.fifo = AudioFifo()
        self.started = False

    def start(self):
        self.started = True

    def stop(self):
        self.started = False


class NoAudio(FakeAudio):
    def start(self):
        raise AudioUnavailable("Son indisponible : test")


@pytest.fixture(scope="module")
def app():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def make_window(tmp_path, audio=FakeAudio):
    settings = QtCore.QSettings(str(tmp_path / "test.ini"), QtCore.QSettings.IniFormat)
    emitters = [SimulatedEmitter(101e6, -20.0, fm_dev_hz=3000.0), SimulatedEmitter(98.2e6, -30.0)]
    w = MainWindow(source_factory=lambda kind: SimulatedSource(emitters=emitters, noise_dbfs=-90),
                   settings=settings, audio_factory=audio)
    w.source_box.setCurrentText(SOURCE_SIMULATED)
    w.rate_box.setCurrentIndex(w.rate_box.findData(4e6))
    w.freq_spin.setValue(100.0)
    return w


@pytest.fixture
def window(app, tmp_path):
    w = make_window(tmp_path)
    yield w
    w.close()


def wait_levels(window, n=3, timeout=5.0):
    t0 = time.monotonic()
    while time.monotonic() - t0 < timeout:
        window.refresh()
        QtWidgets.QApplication.processEvents()
        if len(window.listen._levels) >= n:
            return
        time.sleep(0.03)
    raise AssertionError("aucun niveau mesuré")


def test_listen_off_by_default_and_click_sets_frequency(window):
    assert not window.listen.enabled
    assert window.listen.mode_key == "SPEC"
    window.view.listen_requested.emit(100.5004e6)
    assert window.listen.settings().listen_hz == pytest.approx(100.5e6)   # pas de 12,5 kHz


def test_enable_listening_measures_channel_level(window):
    window.listen.set_frequency(101e6)
    assert window.start()
    window.listen.enable_check.setChecked(True)
    # 101 MHz est à 1 MHz du centre : pas de recentrage nécessaire.
    assert window.freq_spin.value() == pytest.approx(100.0)
    assert window.listener is not None and window.audio.started
    assert window.listen.meter.isVisible() or not window.isVisible()
    wait_levels(window)
    level = window.listen.recent_level()
    assert level == pytest.approx(-20.0, abs=1.0)
    assert window.listen.note_point() is not None
    assert window.listen.points_table.rowCount() == 1
    window.listen.enable_check.setChecked(False)
    assert window.listener is None and window.audio is None


def test_audio_goes_to_fifo_in_fm(window):
    window.listen.mode_box.setCurrentIndex(window.listen.mode_box.findData("NFM"))
    window.listen.set_frequency(101e6)
    window.start()
    window.listen.enable_check.setChecked(True)
    fifo = window.audio.fifo
    wait_levels(window, n=5)
    assert len(fifo) > 0


def test_double_click_while_listening_offsets_center(window):
    window.listen.enable_check.setChecked(True)
    window.view.tune_requested.emit(433.92e6)
    assert window.listen.settings().listen_hz == pytest.approx(433.925e6)   # pas de 12,5 kHz
    assert window.freq_spin.value() * 1e6 == pytest.approx(433.925e6 - LISTEN_OFFSET_HZ)


def test_listen_frequency_outside_window_recenters(window):
    window.listen.enable_check.setChecked(True)
    window.listen.set_frequency(150e6)
    assert window.freq_spin.value() * 1e6 == pytest.approx(150e6 - LISTEN_OFFSET_HZ)
    assert window._listen_problem() == ""
    # Le volume ne recentre pas.
    window.freq_spin.setValue(150.0)
    assert "DC" in window._listen_problem()
    window.listen.volume_slider.setValue(80)
    assert window.freq_spin.value() == pytest.approx(150.0)


def test_sweep_list_jump_sets_listen_frequency(window):
    window.mode_box.setCurrentText(MODE_SWEEP)
    window._on_sweep_tune(868.3e6)
    assert window.mode_box.currentText() == MODE_ZOOM
    assert window.listen.settings().listen_hz == pytest.approx(868.3e6)
    assert window.freq_spin.value() == pytest.approx(868.3)


def test_missing_sound_card_keeps_level_meter(app, tmp_path):
    w = make_window(tmp_path, audio=NoAudio)
    try:
        w.listen.set_frequency(101e6)
        w.start()
        w.listen.enable_check.setChecked(True)
        assert w.listener is not None and w.audio is None
        wait_levels(w)
        assert "Son indisponible" in w.listen.status_label.text()
    finally:
        w.close()


def test_listen_settings_saved_but_not_enabled(app, tmp_path):
    w = make_window(tmp_path)
    w.listen.mode_box.setCurrentIndex(w.listen.mode_box.findData("AM"))
    w.listen.bw_spin.setValue(8.0)
    w.listen.enable_check.setChecked(True)
    w.close()
    w2 = make_window(tmp_path)
    try:
        assert w2.listen.mode_key == "AM"
        assert w2.listen.settings().bandwidth_hz == pytest.approx(8000)
        assert not w2.listen.enabled
    finally:
        w2.close()


def test_listener_reconfigures_on_retune():
    src = SimulatedSource(emitters=[SimulatedEmitter(101e6, -20.0)], noise_dbfs=-90)
    src.apply(TunerSettings(center_hz=100e6, sample_rate=4e6))
    src.start()
    lis = Listener(src, ListenSettings(mode="SPEC", listen_hz=101e6), AudioFifo())
    lis.step()
    time.sleep(0.05)
    lis.step()
    assert lis.levels_since(0)[-1][1] == pytest.approx(-20, abs=1)
    src.apply(TunerSettings(center_hz=100.5e6, sample_rate=4e6))
    lis.step()
    time.sleep(0.05)
    lis.step()
    assert lis.in_band
    assert lis.levels_since(0)[-1][1] == pytest.approx(-20, abs=1)


def test_audio_fifo_prefill_and_overflow():
    f = AudioFifo(rate=1000, prefill_s=0.1, max_s=0.4)
    f.push(np.ones(50, np.float32))
    assert not f.pull(10).any()          # réserve pas encore constituée
    f.push(np.ones(1000, np.float32))
    assert len(f) == 400 and f.dropped > 0
    assert f.pull(10).all()
