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


class _FakeLib:
    """Imite libhackrf : enregistre les appels, renvoie HACKRF_SUCCESS."""

    def __init__(self):
        self.calls = []

    def __getattr__(self, name):
        if not name.startswith("hackrf_"):
            raise AttributeError(name)

        def fn(*args):
            self.calls.append((name, args))
            return 0
        return fn


def test_start_sweep_passes_hackrf_sweep_parameters():
    from hackrf_spectra.hw.hackrf import SWEEP_STYLE_INTERLEAVED, HackRF
    lib = _FakeLib()
    dev = HackRF(lib=lib)
    got = []
    dev.start_sweep([(2400, 2500), (863, 883)], 16384, 20_000_000, 7_500_000, got.append)
    name, args = next(c for c in lib.calls if c[0] == "hackrf_init_sweep")
    _dev, freqs, n_ranges, num_bytes, step, offset, style = args
    assert list(freqs) == [2400, 2500, 863, 883]
    assert (n_ranges, num_bytes, step, offset, style) == (2, 16384, 20_000_000, 7_500_000, SWEEP_STYLE_INTERLEAVED)
    assert any(c[0] == "hackrf_start_rx_sweep" for c in lib.calls)
    # Le rappel USB transmet une copie des octets reçus.
    buf = (ctypes.c_uint8 * 32)(*range(32))
    t = _Transfer(None, ctypes.cast(buf, ctypes.POINTER(ctypes.c_uint8)), 32, 32, None, None)
    assert dev._callback_ref(ctypes.pointer(t)) == 0
    assert got[0].tolist() == list(range(32))
    dev.stop_rx()


def test_real_library_has_sweep_functions():
    try:
        lib = load_library()
    except HackRFError:
        pytest.skip("libhackrf non installée")
    assert lib.hackrf_init_sweep.argtypes is not None
    assert lib.hackrf_start_rx_sweep.argtypes is not None
