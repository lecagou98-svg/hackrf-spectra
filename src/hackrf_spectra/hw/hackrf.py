"""Liaison ctypes minimale vers libhackrf (bibliothèque officielle Great Scott Gadgets).

Aucune compilation n'est nécessaire : on charge la bibliothèque partagée installée
sur le système (``libhackrf.so.0`` sous Linux, ``hackrf.dll`` sous Windows) et on
déclare les signatures des fonctions utilisées, d'après ``hackrf.h``.

Le logiciel reçoit. Les seules émissions possibles passent par ``hw/wake_carrier.py``
(porteuse de réveil, balayage de porteuses, signal de test) : ampli RF coupé, gain d'émission plafonné, fréquences
limitées aux bandes libres, durée courte. ``start_tx`` n'est appelé que par ce module.
"""

from __future__ import annotations

import ctypes
import ctypes.util
import os
import shutil
import sys
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

import numpy as np

HACKRF_SUCCESS = 0
HACKRF_TRUE = 1

# Limites matérielles du HackRF One (doc officielle).
FREQ_MIN_HZ = 1_000_000
FREQ_MAX_HZ = 6_000_000_000
SAMPLE_RATE_MIN = 2_000_000
SAMPLE_RATE_MAX = 20_000_000
LNA_GAIN_STEPS = tuple(range(0, 41, 8))  # 0 à 40 dB par pas de 8
VGA_GAIN_STEPS = tuple(range(0, 63, 2))  # 0 à 62 dB par pas de 2
TXVGA_GAIN_MAX = 47  # gain IF d'émission du MAX2837 : 0 à 47 dB par pas de 1

ENV_LIBRARY = "HACKRF_SPECTRA_LIBHACKRF"


class HackRFError(RuntimeError):
    """Erreur renvoyée par libhackrf ou survenue lors de son chargement."""


class _Transfer(ctypes.Structure):
    _fields_ = [
        ("device", ctypes.c_void_p),
        ("buffer", ctypes.POINTER(ctypes.c_uint8)),
        ("buffer_length", ctypes.c_int),
        ("valid_length", ctypes.c_int),
        ("rx_ctx", ctypes.c_void_p),
        ("tx_ctx", ctypes.c_void_p),
    ]


class _PartIdSerial(ctypes.Structure):
    _fields_ = [
        ("part_id", ctypes.c_uint32 * 2),
        ("serial_no", ctypes.c_uint32 * 4),
    ]


# enum sweep_style de hackrf.h
SWEEP_STYLE_LINEAR = 0
SWEEP_STYLE_INTERLEAVED = 1

SampleBlockCallback = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.POINTER(_Transfer))


# Noms possibles de la bibliothèque. Sous Windows, conda-forge (et donc radioconda)
# la livre sous le nom « hackrf-0.dll » (paquet libhackrf0), d'autres builds sous
# « hackrf.dll ».
if sys.platform == "win32":
    LIBRARY_NAMES = ["hackrf-0.dll", "hackrf.dll", "libhackrf.dll", "libhackrf-0.dll"]
elif sys.platform == "darwin":
    LIBRARY_NAMES = ["libhackrf.0.dylib", "libhackrf.dylib"]
else:
    LIBRARY_NAMES = ["libhackrf.so.0", "libhackrf.so"]

# Garde les répertoires ajoutés par os.add_dll_directory pour toute la session.
_dll_dirs: list = []


def _search_dirs() -> list[Path]:
    """Répertoires où chercher libhackrf, du plus spécifique au plus général."""
    dirs: list[Path] = []
    # Bibliothèque livrée à côté de l'exécutable (PyInstaller) ou du paquet.
    dirs.append(Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent)))
    # Environnement conda (radioconda) éventuel.
    prefix = os.environ.get("CONDA_PREFIX")
    if prefix:
        dirs.append(Path(prefix) / ("Library/bin" if sys.platform == "win32" else "lib"))
    # Dossier des outils hackrf (hackrf_info) s'ils sont dans le PATH.
    tool = shutil.which("hackrf_info")
    if tool:
        dirs.append(Path(tool).resolve().parent)
        if sys.platform != "win32":
            dirs.append(Path(tool).resolve().parent.parent / "lib")
    unique: list[Path] = []
    for d in dirs:
        if d not in unique:
            unique.append(d)
    return unique


def _candidate_paths() -> list[str]:
    """Emplacements essayés, dans l'ordre, pour trouver libhackrf."""
    candidates: list[str] = []
    env = os.environ.get(ENV_LIBRARY)
    if env:
        candidates.append(env)
    for d in _search_dirs():
        for n in LIBRARY_NAMES:
            p = d / n
            if p.is_file():
                candidates.append(str(p))
        # Autre variante de nom (ex. hackrf-1.dll dans une version future).
        if d.is_dir():
            pattern = "*hackrf*.dll" if sys.platform == "win32" else "libhackrf*.so*"
            for p in sorted(d.glob(pattern)):
                if str(p) not in candidates:
                    candidates.append(str(p))
    candidates += LIBRARY_NAMES  # recherche standard du système
    found = ctypes.util.find_library("hackrf") or ctypes.util.find_library("hackrf-0")
    if found:
        candidates.append(found)
    return candidates


def _load_one(candidate: str) -> ctypes.CDLL:
    if sys.platform != "win32":
        return ctypes.CDLL(candidate)
    if os.path.isabs(candidate):
        # Les dépendances (libusb-1.0.dll, libwinpthread-1.dll) sont dans le même dossier.
        _dll_dirs.append(os.add_dll_directory(os.path.dirname(candidate)))
    try:
        return ctypes.CDLL(candidate)
    except OSError:
        # Recherche Windows classique, PATH compris (utile dans radioconda Prompt).
        return ctypes.CDLL(candidate, winmode=0)


def load_library(path: Optional[str] = None) -> ctypes.CDLL:
    """Charge libhackrf et déclare les signatures utilisées."""
    errors = []
    lib = None
    candidates = [path] if path else _candidate_paths()
    for candidate in candidates:
        try:
            lib = _load_one(candidate)
            break
        except OSError as exc:  # essai suivant
            exists = os.path.isabs(candidate) and os.path.isfile(candidate)
            note = " (fichier présent : une dépendance manque)" if exists else ""
            errors.append(f"{candidate}{note}: {exc}")
    if lib is None:
        hint = (
            "Ubuntu : sudo apt install hackrf. Windows : lancez le logiciel depuis "
            "« radioconda Prompt », ou placez hackrf-0.dll (ou hackrf.dll) et ses DLL "
            "(libusb-1.0.dll, libwinpthread-1.dll) à côté du programme. "
            f"Vous pouvez aussi indiquer le chemin complet dans la variable {ENV_LIBRARY}."
        )
        searched = ", ".join(str(d) for d in _search_dirs())
        raise HackRFError(
            "libhackrf introuvable. " + hint + "\nDossiers examinés : " + searched
            + "\n" + "\n".join(errors[-4:])
        )
    _declare(lib)
    return lib


def _declare(lib: ctypes.CDLL) -> None:
    dev = ctypes.c_void_p
    sig = {
        "hackrf_init": (ctypes.c_int, []),
        "hackrf_exit": (ctypes.c_int, []),
        "hackrf_open": (ctypes.c_int, [ctypes.POINTER(dev)]),
        "hackrf_open_by_serial": (ctypes.c_int, [ctypes.c_char_p, ctypes.POINTER(dev)]),
        "hackrf_close": (ctypes.c_int, [dev]),
        "hackrf_start_rx": (ctypes.c_int, [dev, SampleBlockCallback, ctypes.c_void_p]),
        "hackrf_stop_rx": (ctypes.c_int, [dev]),
        "hackrf_is_streaming": (ctypes.c_int, [dev]),
        "hackrf_set_freq": (ctypes.c_int, [dev, ctypes.c_uint64]),
        "hackrf_set_sample_rate": (ctypes.c_int, [dev, ctypes.c_double]),
        "hackrf_set_baseband_filter_bandwidth": (ctypes.c_int, [dev, ctypes.c_uint32]),
        "hackrf_compute_baseband_filter_bw": (ctypes.c_uint32, [ctypes.c_uint32]),
        "hackrf_set_amp_enable": (ctypes.c_int, [dev, ctypes.c_uint8]),
        "hackrf_set_lna_gain": (ctypes.c_int, [dev, ctypes.c_uint32]),
        "hackrf_set_vga_gain": (ctypes.c_int, [dev, ctypes.c_uint32]),
        "hackrf_set_antenna_enable": (ctypes.c_int, [dev, ctypes.c_uint8]),
        "hackrf_version_string_read": (ctypes.c_int, [dev, ctypes.c_char_p, ctypes.c_uint8]),
        "hackrf_board_id_read": (ctypes.c_int, [dev, ctypes.POINTER(ctypes.c_uint8)]),
        "hackrf_board_id_name": (ctypes.c_char_p, [ctypes.c_int]),
        "hackrf_board_partid_serialno_read": (ctypes.c_int, [dev, ctypes.POINTER(_PartIdSerial)]),
        "hackrf_error_name": (ctypes.c_char_p, [ctypes.c_int]),
        "hackrf_library_version": (ctypes.c_char_p, []),
        "hackrf_library_release": (ctypes.c_char_p, []),
        "hackrf_init_sweep": (ctypes.c_int, [dev, ctypes.POINTER(ctypes.c_uint16), ctypes.c_int,
                                             ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint32,
                                             ctypes.c_int]),
        "hackrf_start_rx_sweep": (ctypes.c_int, [dev, SampleBlockCallback, ctypes.c_void_p]),
        "hackrf_start_tx": (ctypes.c_int, [dev, SampleBlockCallback, ctypes.c_void_p]),
        "hackrf_stop_tx": (ctypes.c_int, [dev]),
        "hackrf_set_txvga_gain": (ctypes.c_int, [dev, ctypes.c_uint32]),
        # Mode discret (libhackrf 2023.01.1 et plus pour les LED, API USB 0x0104 pour l'écran).
        "hackrf_set_leds": (ctypes.c_int, [dev, ctypes.c_uint8]),
        "hackrf_set_ui_enable": (ctypes.c_int, [dev, ctypes.c_uint8]),
    }
    for name, (restype, argtypes) in sig.items():
        fn = getattr(lib, name, None)
        if fn is None:
            continue  # anciennes versions : fonction absente, ignorée
        fn.restype = restype
        fn.argtypes = argtypes


def iq_from_bytes(raw: np.ndarray) -> np.ndarray:
    """Convertit des octets IQ entrelacés (int8) en échantillons complex64 dans [-1, 1)."""
    data = raw.view(np.int8)
    if data.size % 2:
        data = data[:-1]
    iq = data.astype(np.float32)
    iq *= 1.0 / 128.0
    return iq.view(np.complex64)


@dataclass
class DeviceInfo:
    board: str
    firmware: str
    serial: str
    library: str


class HackRF:
    """Accès à un HackRF en réception.

    ``on_samples`` est appelé depuis le fil USB de libhackrf avec un tableau
    complex64 ; il doit rester court (copie dans un tampon, rien de plus).
    """

    def __init__(self, serial: Optional[str] = None, lib: Optional[ctypes.CDLL] = None):
        self._lib = lib or load_library()
        self._check(self._lib.hackrf_init(), "hackrf_init")
        self._dev = ctypes.c_void_p()
        if serial:
            rc = self._lib.hackrf_open_by_serial(serial.encode(), ctypes.byref(self._dev))
        else:
            rc = self._lib.hackrf_open(ctypes.byref(self._dev))
        if rc != HACKRF_SUCCESS:
            self._lib.hackrf_exit()
            raise HackRFError(
                "Impossible d'ouvrir le HackRF : " + self._error_name(rc)
                + ". Vérifiez le câble USB et, sous Windows, le pilote WinUSB (Zadig)."
            )
        self._callback_ref = None
        self._tx_callback_ref = None
        self._on_samples: Optional[Callable[[np.ndarray], None]] = None
        self._lock = threading.Lock()
        self.sample_rate = 10e6

    # -- utilitaires ---------------------------------------------------------
    def _error_name(self, rc: int) -> str:
        try:
            name = self._lib.hackrf_error_name(rc)
            return name.decode(errors="replace") if name else str(rc)
        except Exception:  # pragma: no cover - très anciennes versions
            return str(rc)

    def _check(self, rc: int, what: str) -> None:
        if rc != HACKRF_SUCCESS:
            raise HackRFError(f"{what} a échoué : {self._error_name(rc)} ({rc})")

    # -- informations --------------------------------------------------------
    def info(self) -> DeviceInfo:
        buf = ctypes.create_string_buffer(255)
        self._check(self._lib.hackrf_version_string_read(self._dev, buf, 254), "lecture firmware")
        board_id = ctypes.c_uint8()
        self._check(self._lib.hackrf_board_id_read(self._dev, ctypes.byref(board_id)), "lecture carte")
        board = self._lib.hackrf_board_id_name(board_id.value)
        ps = _PartIdSerial()
        if self._lib.hackrf_board_partid_serialno_read(self._dev, ctypes.byref(ps)) == HACKRF_SUCCESS:
            serial = "".join(f"{v:08x}" for v in ps.serial_no)
        else:
            serial = ""  # certains firmwares ne répondent pas : non bloquant
        lib_version = ""
        if hasattr(self._lib, "hackrf_library_release"):
            rel = self._lib.hackrf_library_release()
            lib_version = rel.decode(errors="replace") if rel else ""
        return DeviceInfo(
            board=board.decode(errors="replace") if board else str(board_id.value),
            firmware=buf.value.decode(errors="replace"),
            serial=serial,
            library=lib_version,
        )

    # -- réglages ------------------------------------------------------------
    def set_frequency(self, hz: float) -> None:
        hz = int(min(max(hz, FREQ_MIN_HZ), FREQ_MAX_HZ))
        self._check(self._lib.hackrf_set_freq(self._dev, hz), "réglage de fréquence")

    def set_sample_rate(self, sps: float) -> None:
        sps = float(min(max(sps, SAMPLE_RATE_MIN), SAMPLE_RATE_MAX))
        self._check(self._lib.hackrf_set_sample_rate(self._dev, sps), "réglage d'échantillonnage")
        # Filtre bande de base à ~75 % de l'échantillonnage, comme hackrf_transfer.
        bw = self._lib.hackrf_compute_baseband_filter_bw(int(sps * 0.75))
        self._check(self._lib.hackrf_set_baseband_filter_bandwidth(self._dev, bw), "réglage du filtre")
        self.sample_rate = sps

    def set_baseband_filter(self, hz: int) -> None:
        bw = self._lib.hackrf_compute_baseband_filter_bw(int(hz))
        self._check(self._lib.hackrf_set_baseband_filter_bandwidth(self._dev, bw), "réglage du filtre")

    def set_lna_gain(self, db: int) -> None:
        db = max(0, min(40, int(db) // 8 * 8))
        self._check(self._lib.hackrf_set_lna_gain(self._dev, db), "gain LNA")

    def set_vga_gain(self, db: int) -> None:
        db = max(0, min(62, int(db) // 2 * 2))
        self._check(self._lib.hackrf_set_vga_gain(self._dev, db), "gain VGA")

    def set_amp(self, enabled: bool) -> None:
        self._check(self._lib.hackrf_set_amp_enable(self._dev, 1 if enabled else 0), "ampli RF")

    def set_txvga_gain(self, db: int) -> None:
        db = max(0, min(TXVGA_GAIN_MAX, int(db)))
        self._check(self._lib.hackrf_set_txvga_gain(self._dev, db), "gain d'émission")

    # -- flux ----------------------------------------------------------------
    def start_rx(self, on_samples: Callable[[np.ndarray], None]) -> None:
        self._on_samples = on_samples

        def _cb(transfer_ptr):
            t = transfer_ptr.contents
            n = t.valid_length
            if n > 0 and self._on_samples is not None:
                raw = np.ctypeslib.as_array(t.buffer, shape=(n,))
                try:
                    self._on_samples(iq_from_bytes(raw))  # copie : le tampon est réutilisé
                except Exception:  # une exception ici bloquerait libhackrf
                    return 0
            return 0

        self._callback_ref = SampleBlockCallback(_cb)  # garder une référence vivante
        self._check(self._lib.hackrf_start_rx(self._dev, self._callback_ref, None), "démarrage réception")

    def start_sweep(self, ranges_mhz, num_bytes: int, step_width_hz: int, offset_hz: int,
                    on_bytes: Callable[[np.ndarray], None],
                    style: int = SWEEP_STYLE_INTERLEAVED) -> None:
        """Lance le balayage natif (comme hackrf_sweep).

        ``ranges_mhz`` : liste de couples (début, fin) en MHz entiers.
        ``on_bytes`` reçoit une copie des octets bruts (blocs avec en-tête de fréquence)
        depuis le fil USB : il doit rester court.
        """
        if not hasattr(self._lib, "hackrf_init_sweep"):
            raise HackRFError("cette version de libhackrf ne gère pas le balayage (hackrf_init_sweep absent)")
        flat = [int(v) for pair in ranges_mhz for v in pair]
        freqs = (ctypes.c_uint16 * len(flat))(*flat)
        self._check(self._lib.hackrf_init_sweep(self._dev, freqs, len(ranges_mhz), num_bytes,
                                                step_width_hz, offset_hz, style), "initialisation du balayage")
        self._on_samples = on_bytes

        def _cb(transfer_ptr):
            t = transfer_ptr.contents
            n = t.valid_length
            if n > 0 and self._on_samples is not None:
                try:
                    self._on_samples(np.ctypeslib.as_array(t.buffer, shape=(n,)).copy())
                except Exception:
                    return 0
            return 0

        self._callback_ref = SampleBlockCallback(_cb)
        self._check(self._lib.hackrf_start_rx_sweep(self._dev, self._callback_ref, None),
                    "démarrage du balayage")

    def start_tx(self, payload: bytes) -> None:
        """Émet en boucle ``payload`` (octets IQ int8 entrelacés). Réservé aux émissions de ``wake_carrier``."""
        if not payload or len(payload) % 2:
            raise ValueError("bloc IQ d'émission vide ou de longueur impaire")
        pattern = np.frombuffer(payload, dtype=np.uint8)
        pos = [0]  # la lecture reprend où le bloc précédent s'est arrêté (motifs longs : porteuse hachée)

        def _cb(transfer_ptr):
            t = transfer_ptr.contents
            n = t.buffer_length
            buf = np.ctypeslib.as_array(t.buffer, shape=(n,))
            idx = (pos[0] + np.arange(n)) % pattern.size
            buf[:] = pattern[idx]
            pos[0] = (pos[0] + n) % pattern.size
            t.valid_length = n
            return 0

        self._tx_callback_ref = SampleBlockCallback(_cb)
        self._check(self._lib.hackrf_start_tx(self._dev, self._tx_callback_ref, None), "démarrage de l'émission")

    def stop_tx(self) -> None:
        if self._tx_callback_ref is not None:
            self._lib.hackrf_stop_tx(self._dev)
            self._tx_callback_ref = None

    def stop_rx(self) -> None:
        if self._callback_ref is not None:
            self._lib.hackrf_stop_rx(self._dev)
            self._callback_ref = None
        self._on_samples = None

    def set_leds(self, state: int) -> None:
        """Force les LED commandables (bit 0 USB, bit 1 RX, bit 2 TX sur la HackRF One).

        Les LED 3V3, 1V8 et RF sont des témoins d'alimentation câblés : aucun logiciel ne
        les éteint. Le firmware rallume RX au démarrage de chaque réception et USB à
        chaque ouverture : appeler cette fonction APRÈS ``start_sweep``/``start_rx``."""
        if not hasattr(self._lib, "hackrf_set_leds"):
            raise HackRFError("cette version de libhackrf ne sait pas éteindre les LED (2023.01.1 ou plus)")
        self._check(self._lib.hackrf_set_leds(self._dev, state & 0xFF), "réglage des LED")

    def set_ui_enable(self, on: bool) -> None:
        """Allume ou éteint l'écran du PortaPack en mode HackRF (rétroéclairage compris).

        L'état reste en mémoire du firmware jusqu'à la réinitialisation du HackRF
        (débranchement, RESET, sortie du mode HackRF)."""
        if not hasattr(self._lib, "hackrf_set_ui_enable"):
            raise HackRFError("cette version de libhackrf ne sait pas éteindre l'écran du PortaPack")
        self._check(self._lib.hackrf_set_ui_enable(self._dev, 1 if on else 0), "écran du PortaPack")

    def is_streaming(self) -> bool:
        return self._lib.hackrf_is_streaming(self._dev) == HACKRF_TRUE

    def close(self) -> None:
        with self._lock:
            if self._dev:
                self.stop_tx()
                self.stop_rx()
                self._lib.hackrf_close(self._dev)
                self._lib.hackrf_exit()
                self._dev = ctypes.c_void_p()

    def __enter__(self) -> "HackRF":
        return self

    def __exit__(self, *exc) -> None:
        self.close()
