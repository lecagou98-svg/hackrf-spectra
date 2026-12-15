"""Relecture des captures IQ enregistrées par le PortaPack (carte SD, firmware Mayhem).

L'appli « Capture » de Mayhem écrit deux fichiers de même nom :

- ``XXX.C16`` (I et Q entrelacés en entiers 16 bits, petit-boutiste) ou ``XXX.C8``
  (entiers 8 bits signés) ;
- ``XXX.TXT`` : ``center_frequency=…`` et ``sample_rate=…`` (en Hz), plus la position
  GPS si elle était disponible.

(Format lu dans le code de Mayhem : ``ui_record_view.cpp`` et ``metadata_file.cpp``.)

La source rejoue le fichier en temps réel, en boucle, pour le spectre, le waterfall et
l'écoute, comme si le HackRF recevait. Le fichier n'est jamais modifié.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

import numpy as np

from .hackrf import DeviceInfo
from .source import STREAM_MAX_SECONDS, Source, StreamPos, TunerSettings

SAMPLE_FORMATS = {".c16": (np.int16, 32768.0), ".c8": (np.int8, 128.0)}
MIN_SAMPLE_RATE = 1_000
MAX_SAMPLE_RATE = 40_000_000


class CaptureFileError(ValueError):
    """Capture illisible ou incomplète."""


@dataclass
class CaptureFile:
    path: Path
    center_hz: float
    sample_rate: float
    dtype: type
    scale: float
    n_samples: int
    latitude: Optional[float] = None
    longitude: Optional[float] = None

    @property
    def duration_s(self) -> float:
        return self.n_samples / self.sample_rate

    def describe(self) -> str:
        def fr(x: str) -> str:
            return x.replace(".", ",")

        rate = (fr(f"{self.sample_rate / 1e6:g}") + " Méch./s" if self.sample_rate >= 1e6
                else fr(f"{self.sample_rate / 1e3:g}") + " kéch./s")
        return (f"{self.path.name} : " + fr(f"{self.center_hz / 1e6:.6f}") + f" MHz, {rate}, "
                + fr(f"{self.duration_s:.1f}") + " s")


def read_metadata(path: Path) -> dict[str, str]:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        raise CaptureFileError(f"fichier {path.name} illisible : {exc}") from exc
    out = {}
    for line in text.splitlines():
        key, sep, value = line.partition("=")
        if sep:
            out[key.strip().lower()] = value.strip()
    return out


def _find(base: Path, suffixes) -> Optional[Path]:
    for s in suffixes:
        for cand in (base.with_suffix(s.upper()), base.with_suffix(s.lower())):
            if cand.exists():
                return cand
    return None


def open_capture(path: str | Path) -> CaptureFile:
    """Ouvre ``XXX.C16`` / ``XXX.C8`` (ou son ``XXX.TXT``) et vérifie la paire de fichiers."""
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix == ".txt":
        data_path = _find(path, (".C16", ".C8"))
        if data_path is None:
            raise CaptureFileError(f"pas de fichier .C16 ni .C8 à côté de {path.name}")
        meta_path = path
    elif suffix in SAMPLE_FORMATS:
        data_path = path
        meta_path = _find(path, (".TXT",))
        if meta_path is None:
            raise CaptureFileError(f"fichier {path.with_suffix('.TXT').name} absent : copiez-le de la carte SD "
                                   "avec la capture (il donne la fréquence et le débit)")
    else:
        raise CaptureFileError("choisissez un fichier .C16 ou .C8 enregistré par le PortaPack")
    meta = read_metadata(meta_path)
    try:
        center = float(meta["center_frequency"])
        rate = float(meta["sample_rate"])
    except (KeyError, ValueError) as exc:
        raise CaptureFileError(f"{meta_path.name} ne donne pas center_frequency et sample_rate") from exc
    if not (0 < center <= 7.25e9) or not (MIN_SAMPLE_RATE <= rate <= MAX_SAMPLE_RATE):
        raise CaptureFileError(f"{meta_path.name} : fréquence ou débit hors limites")
    dtype, scale = SAMPLE_FORMATS[data_path.suffix.lower()]
    size = data_path.stat().st_size
    item = 2 * np.dtype(dtype).itemsize
    n = size // item
    if n < 4096:
        raise CaptureFileError(f"{data_path.name} est vide ou trop court")

    def _f(key: str) -> Optional[float]:
        try:
            return float(meta[key])
        except (KeyError, ValueError):
            return None

    return CaptureFile(data_path, center, rate, dtype, scale, int(n), _f("latitude"), _f("longitude"))


class CaptureFileSource(Source):
    """Rejoue une capture en temps réel et en boucle (même interface que la source HackRF).

    La fréquence centrale et le débit sont ceux du fichier : ``apply`` ne les change pas.
    """

    name = "Fichier IQ"

    def __init__(self, capture: CaptureFile, clock: Callable[[], float] = time.monotonic):
        super().__init__()
        self.capture = capture
        self.clock = clock
        self.settings = TunerSettings(center_hz=capture.center_hz, sample_rate=capture.sample_rate)
        self._raw = np.memmap(capture.path, dtype=capture.dtype, mode="r", shape=(capture.n_samples * 2,))
        self._t0 = 0.0
        self._running = False
        self._generation = 0

    def apply(self, settings: TunerSettings) -> None:
        # Gains et fréquence n'agissent pas sur un enregistrement : on garde ceux du fichier.
        self.settings = TunerSettings(center_hz=self.capture.center_hz, sample_rate=self.capture.sample_rate,
                                      lna_db=settings.lna_db, vga_db=settings.vga_db, amp=settings.amp)

    def device_info(self) -> DeviceInfo:
        return DeviceInfo(board="Capture PortaPack", firmware="-", serial="-", library="-")

    def start(self) -> None:
        if not self._running:
            self._t0 = self.clock()
            self._generation += 1
            self._running = True

    def stop(self) -> None:
        self._running = False

    def close(self) -> None:
        self.stop()
        mm = getattr(self._raw, "_mmap", None)
        self._raw = None
        if mm is not None:
            mm.close()

    def _elapsed_samples(self) -> int:
        return int((self.clock() - self._t0) * self.capture.sample_rate)

    @property
    def position_s(self) -> float:
        """Position de lecture dans le fichier (secondes, revient à 0 à chaque boucle)."""
        if not self._running:
            return 0.0
        return (self._elapsed_samples() % self.capture.n_samples) / self.capture.sample_rate

    def samples(self, start: int, count: int) -> np.ndarray:
        """``count`` échantillons à partir de l'index absolu ``start`` (le fichier boucle)."""
        n = self.capture.n_samples
        out = np.empty(count, dtype=np.complex64)
        done = 0
        pos = start % n
        while done < count:
            take = min(count - done, n - pos)
            block = np.asarray(self._raw[2 * pos:2 * (pos + take)], dtype=np.float32)
            out.real[done:done + take] = block[0::2]
            out.imag[done:done + take] = block[1::2]
            done += take
            pos = 0
        out /= self.capture.scale
        return out

    def read_latest(self, n: int) -> Optional[np.ndarray]:
        if not self._running or self._raw is None or n > self.capture.n_samples:
            return None
        end = self._elapsed_samples()
        if end < n:
            end = n  # au tout début, on montre le premier bloc du fichier
        return self.samples(end - n, n)

    def read_stream(self, pos: Optional[StreamPos]) -> tuple[np.ndarray, StreamPos, bool]:
        fs = self.capture.sample_rate
        total = self._elapsed_samples() if self._running else 0
        if not self._running or self._raw is None:
            return np.zeros(0, dtype=np.complex64), StreamPos(self._generation, total), True
        gap = pos is None or pos.generation != self._generation
        start = total if gap else pos.index
        if total - start > fs * STREAM_MAX_SECONDS:
            gap, start = True, total - int(fs * STREAM_MAX_SECONDS)
        new_pos = StreamPos(self._generation, total)
        if total <= start:
            return np.zeros(0, dtype=np.complex64), new_pos, gap
        return self.samples(start, total - start), new_pos, gap

    @property
    def samples_per_second(self) -> float:
        return self.capture.sample_rate if self._running else 0.0
