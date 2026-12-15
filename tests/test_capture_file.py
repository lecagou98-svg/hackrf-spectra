"""Relecture des captures IQ du PortaPack (.C16 / .C8 + .TXT)."""

import os

import numpy as np
import pytest

from hackrf_spectra.hw.capture_file import CaptureFileError, CaptureFileSource, open_capture
from hackrf_spectra.hw.source import TunerSettings

FS = 500_000
CENTER = 433_920_000
TONE = 50_000  # porteuse à 433,97 MHz


def _write_capture(folder, name="CAPT_0001", ext=".C16", seconds=0.2, meta=True):
    n = int(FS * seconds)
    t = np.arange(n) / FS
    x = 0.5 * np.exp(2j * np.pi * TONE * t)
    if ext.upper() == ".C16":
        iq = np.empty(2 * n, dtype=np.int16)
        iq[0::2], iq[1::2] = np.round(x.real * 32767), np.round(x.imag * 32767)
    else:
        iq = np.empty(2 * n, dtype=np.int8)
        iq[0::2], iq[1::2] = np.round(x.real * 127), np.round(x.imag * 127)
    path = folder / (name + ext)
    iq.tofile(path)
    if meta:
        (folder / (name + ".TXT")).write_text(f"center_frequency={CENTER}\nsample_rate={FS}\n", encoding="utf-8")
    return path


class Clock:
    def __init__(self):
        self.t = 100.0

    def __call__(self):
        return self.t


def _peak_hz(src, iq):
    spec = np.abs(np.fft.fftshift(np.fft.fft(iq)))
    freqs = src.settings.center_hz + np.fft.fftshift(np.fft.fftfreq(iq.size, 1 / src.settings.sample_rate))
    return freqs[int(np.argmax(spec))]


@pytest.mark.parametrize("ext", [".C16", ".C8"])
def test_open_and_replay(tmp_path, ext):
    path = _write_capture(tmp_path, ext=ext)
    cap = open_capture(path)
    assert (cap.center_hz, cap.sample_rate, cap.n_samples) == (CENTER, FS, int(FS * 0.2))
    assert "433,920000 MHz" in cap.describe() and "500 kéch./s" in cap.describe()
    clock = Clock()
    src = CaptureFileSource(cap, clock=clock)
    assert src.read_latest(4096) is None  # pas démarrée
    src.start()
    iq = src.read_latest(4096)
    assert iq.dtype == np.complex64 and abs(np.abs(iq).mean() - 0.5) < 0.01
    assert abs(_peak_hz(src, iq) - (CENTER + TONE)) < FS / 4096 * 1.5
    # La fréquence du fichier ne change pas quand l'interface règle le récepteur.
    src.apply(TunerSettings(center_hz=100e6, sample_rate=10e6, lna_db=8))
    assert (src.settings.center_hz, src.settings.sample_rate, src.settings.lna_db) == (CENTER, FS, 8)
    src.close()


def test_open_from_txt_and_errors(tmp_path):
    path = _write_capture(tmp_path)
    assert open_capture(tmp_path / "CAPT_0001.TXT").path == path
    _write_capture(tmp_path, name="SANS_META", meta=False)
    with pytest.raises(CaptureFileError, match="absent"):
        open_capture(tmp_path / "SANS_META.C16")
    (tmp_path / "BAD.C16").write_bytes(b"\x00" * 100000)
    (tmp_path / "BAD.TXT").write_text("frequence=1\n", encoding="utf-8")
    with pytest.raises(CaptureFileError, match="center_frequency"):
        open_capture(tmp_path / "BAD.C16")
    (tmp_path / "SHORT.C8").write_bytes(b"\x00" * 100)
    (tmp_path / "SHORT.TXT").write_text(f"center_frequency={CENTER}\nsample_rate={FS}\n", encoding="utf-8")
    with pytest.raises(CaptureFileError, match="trop court"):
        open_capture(tmp_path / "SHORT.C8")
    with pytest.raises(CaptureFileError, match=".C16 ou .C8"):
        open_capture(tmp_path / "x.wav")


def test_stream_is_continuous_and_loops(tmp_path):
    cap = open_capture(_write_capture(tmp_path, seconds=0.1))
    clock = Clock()
    src = CaptureFileSource(cap, clock=clock)
    src.start()
    data, pos, gap = src.read_stream(None)
    assert gap and data.size == 0
    clock.t += 0.03
    a, pos, gap = src.read_stream(pos)
    clock.t += 0.03
    b, pos, gap2 = src.read_stream(pos)
    assert not gap and not gap2 and a.size == b.size == 15_000
    whole = np.concatenate((a, b))
    assert np.allclose(whole, src.samples(0, whole.size))
    # Après la fin du fichier, la lecture reprend au début.
    clock.t += 0.07
    assert 0.0 <= src.position_s < 0.1
    assert np.allclose(src.samples(cap.n_samples, 10), src.samples(0, 10))
    # Retard de plus de 0,5 s : la lecture saute en avant (coupure signalée).
    clock.t += 2.0
    _, _, gap = src.read_stream(pos)
    assert gap
    src.close()


def test_mayhem_name_with_date_and_lowercase_extension(tmp_path):
    path = _write_capture(tmp_path, name="BBD_20261214T101530_433920000Hz", ext=".c16")
    os.rename(tmp_path / "BBD_20261214T101530_433920000Hz.TXT", tmp_path / "BBD_20261214T101530_433920000Hz.txt")
    assert open_capture(path).center_hz == CENTER


def test_main_window_replays_capture(tmp_path, monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    QtWidgets = pytest.importorskip("PySide6.QtWidgets")
    from PySide6 import QtCore
    from hackrf_spectra.ui.main_window import MODE_SWEEP, MODE_ZOOM, SOURCE_FILE, MainWindow

    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    shown = []
    monkeypatch.setattr(QtWidgets.QMessageBox, "warning", lambda *a, **k: shown.append(a[2]))
    monkeypatch.setattr(QtWidgets.QMessageBox, "information", lambda *a, **k: shown.append(a[2]))
    settings = QtCore.QSettings(str(tmp_path / "s.ini"), QtCore.QSettings.IniFormat)
    w = MainWindow(settings=settings)
    try:
        w.source_box.setCurrentText(SOURCE_FILE)
        w.mode_box.setCurrentText(MODE_ZOOM)
        assert not w.start()  # aucune capture choisie : message, pas de plantage
        assert "Choisissez d'abord la capture" in shown[-1]
        path = _write_capture(tmp_path, seconds=1.0)
        assert "433,920000 MHz" in w.set_capture_file(str(path))
        assert "CAPT_0001.C16" in w.file_label.text()
        w.freq_spin.setValue(100.0)
        assert w.start()
        assert w.freq_spin.value() == pytest.approx(433.92) and not w.freq_spin.isEnabled()
        for _ in range(3):
            w.refresh()
        mhz = float(w.peak_status.text().split(":")[1].split("MHz")[0])
        assert mhz == pytest.approx(433.97, abs=0.002)
        w.stop()
        assert w.freq_spin.isEnabled()
        w.mode_box.setCurrentText(MODE_SWEEP)
        assert not w.start()  # pas de balayage sur une capture
        assert "mode zoom" in shown[-1]
        w._save_settings()
        w2 = MainWindow(settings=settings)
        assert w2.capture_path == str(path) and w2.source_box.currentText() == SOURCE_FILE
        w2.close()
    finally:
        w.close()
    app.processEvents()
