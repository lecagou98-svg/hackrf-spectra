import ctypes

import numpy as np
import pytest

from hackrf_spectra.hw import hackrf
from hackrf_spectra.hw.hackrf import HackRFError, _Transfer, iq_from_bytes, load_library


def test_iq_conversion_signed_and_scaled():
    raw = np.array([0x7F, 0x80, 0x00, 0xFF], dtype=np.uint8)  # 127, -128, 0, -1
    iq = iq_from_bytes(raw)
    assert iq.dtype == np.complex64
    assert iq[0] == pytest.approx(127 / 128 - 1j)
    assert iq[1] == pytest.approx(0 - 1j / 128)


def test_iq_conversion_odd_length():
    assert iq_from_bytes(np.zeros(5, np.uint8)).size == 2


def test_transfer_struct_layout_matches_header():
    # hackrf_transfer : pointeur, pointeur, int, int, pointeur, pointeur
    p = ctypes.sizeof(ctypes.c_void_p)
    expected = p + p + 4 + 4 + p + p
    assert ctypes.sizeof(_Transfer) == expected


def test_missing_library_gives_helpful_error(monkeypatch):
    with pytest.raises(HackRFError) as err:
        load_library("/chemin/inexistant/libhackrf.so.0")
    assert "libhackrf introuvable" in str(err.value)


def test_env_variable_is_tried_first(monkeypatch):
    monkeypatch.setenv(hackrf.ENV_LIBRARY, "/opt/test/libhackrf.so.0")
    assert hackrf._candidate_paths()[0] == "/opt/test/libhackrf.so.0"


def test_windows_conda_name_is_known():
    # conda-forge (radioconda) livre la bibliothèque sous le nom hackrf-0.dll
    import sys
    if sys.platform == "win32":
        assert hackrf.LIBRARY_NAMES[0] == "hackrf-0.dll"


def test_conda_prefix_library_is_found(monkeypatch, tmp_path):
    import sys
    sub = tmp_path / ("Library/bin" if sys.platform == "win32" else "lib")
    sub.mkdir(parents=True)
    lib = sub / hackrf.LIBRARY_NAMES[0]
    lib.write_bytes(b"pas une vraie bibliotheque")
    other = sub / ("hackrf-7.dll" if sys.platform == "win32" else "libhackrf.so.7")
    other.write_bytes(b"x")
    monkeypatch.setenv("CONDA_PREFIX", str(tmp_path))
    monkeypatch.delenv(hackrf.ENV_LIBRARY, raising=False)
    paths = hackrf._candidate_paths()
    assert str(lib) in paths
    assert str(other) in paths  # variante de nom trouvée par motif
    assert paths.index(str(lib)) < paths.index(str(other))


def test_error_says_when_file_exists_but_cannot_load(tmp_path):
    bad = tmp_path / hackrf.LIBRARY_NAMES[0]
    bad.write_bytes(b"pas une vraie bibliotheque")
    with pytest.raises(HackRFError) as err:
        load_library(str(bad))
    assert "fichier présent" in str(err.value)
