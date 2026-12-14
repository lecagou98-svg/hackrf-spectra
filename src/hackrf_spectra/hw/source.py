"""Sources d'échantillons IQ : HackRF réel ou signal simulé.

L'interface lit toujours les échantillons les plus récents avec ``read_latest`` ;
elle n'a pas besoin de traiter tout le flux pour afficher 30 images par seconde.
L'écoute, elle, a besoin du flux continu : elle le lit avec ``read_stream``.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from typing import NamedTuple, Optional

import numpy as np

from .hackrf import HackRF, DeviceInfo


@dataclass
class TunerSettings:
    center_hz: float = 100e6
    sample_rate: float = 10e6
    lna_db: int = 16
    vga_db: int = 20
    amp: bool = False


class StreamPos(NamedTuple):
    """Position de lecture dans le flux continu."""
    generation: int   # change à chaque coupure du flux (fréquence, débit…)
    index: int        # nombre d'échantillons reçus depuis le début


STREAM_MAX_SECONDS = 0.5  # au-delà de ce retard, la lecture du flux saute en avant


class RingBuffer:
    """Tampon circulaire complex64, écrit par le fil USB et lu par l'interface."""

    def __init__(self, capacity: int):
        self._buf = np.zeros(capacity, dtype=np.complex64)
        self._capacity = capacity
        self._write = 0
        self._filled = 0
        self._lock = threading.Lock()
        self.total_written = 0
        self.generation = 0

    @property
    def capacity(self) -> int:
        return self._capacity

    def clear(self) -> None:
        with self._lock:
            self._write = 0
            self._filled = 0
            self.generation += 1

    def write(self, samples: np.ndarray) -> None:
        n = samples.size
        if n == 0:
            return
        with self._lock:
            if n >= self._capacity:
                self._buf[:] = samples[-self._capacity:]
                self._write = 0
                self._filled = self._capacity
            else:
                end = self._write + n
                if end <= self._capacity:
                    self._buf[self._write:end] = samples
                else:
                    first = self._capacity - self._write
                    self._buf[self._write:] = samples[:first]
                    self._buf[: n - first] = samples[first:]
                self._write = end % self._capacity
                self._filled = min(self._capacity, self._filled + n)
            self.total_written += n

    def read_latest(self, n: int) -> Optional[np.ndarray]:
        """Renvoie une copie des ``n`` derniers échantillons, ou None s'il n'y en a pas assez."""
        with self._lock:
            if n > self._filled:
                return None
            start = (self._write - n) % self._capacity
            if start + n <= self._capacity:
                return self._buf[start:start + n].copy()
            return np.concatenate((self._buf[start:], self._buf[: (start + n) - self._capacity]))

    def read_since(self, pos: Optional[StreamPos], max_n: int) -> tuple[np.ndarray, StreamPos, bool]:
        """Échantillons reçus depuis ``pos`` (flux continu, pour l'écoute).

        Renvoie (échantillons, nouvelle position, coupure). ``coupure`` vaut True
        quand le flux n'est pas la suite exacte de la lecture précédente (première
        lecture, tampon vidé, retard trop grand) : l'appelant remet alors à zéro
        ses filtres.
        """
        with self._lock:
            total = self.total_written
            gap = pos is None or pos.generation != self.generation
            start = total if gap else pos.index
            available = total - start
            if available > min(self._filled, max_n):
                # Données écrasées ou retard trop grand : on reprend sur les plus récentes.
                gap = True
                available = min(self._filled, max_n)
                start = total - available
            new_pos = StreamPos(self.generation, total)
            if available <= 0:
                return np.zeros(0, dtype=np.complex64), new_pos, gap
            first = (self._write - available) % self._capacity
            if first + available <= self._capacity:
                data = self._buf[first:first + available].copy()
            else:
                data = np.concatenate((self._buf[first:], self._buf[: (first + available) - self._capacity]))
            return data, new_pos, gap


class Source:
    """Interface commune des sources."""

    name = "source"

    def __init__(self) -> None:
        self.settings = TunerSettings()

    def start(self) -> None: ...

    def stop(self) -> None: ...

    def close(self) -> None:
        self.stop()

    def apply(self, settings: TunerSettings) -> None:
        self.settings = settings

    def read_latest(self, n: int) -> Optional[np.ndarray]:
        raise NotImplementedError

    def read_stream(self, pos: Optional[StreamPos]) -> tuple[np.ndarray, StreamPos, bool]:
        """Flux continu depuis ``pos`` (voir ``RingBuffer.read_since``)."""
        raise NotImplementedError

    def device_info(self) -> Optional[DeviceInfo]:
        return None

    @property
    def samples_per_second(self) -> float:
        """Débit réellement reçu (0 si inconnu)."""
        return 0.0


class HackRFSource(Source):
    name = "HackRF"

    def __init__(self, serial: Optional[str] = None, buffer_seconds: float = 0.2):
        super().__init__()
        self._dev = HackRF(serial=serial)
        self._buffer_seconds = buffer_seconds
        self._ring = RingBuffer(int(20e6 * buffer_seconds))
        self._running = False
        self._rate_t0 = time.monotonic()
        self._rate_n0 = 0
        self._rate = 0.0

    def device_info(self) -> DeviceInfo:
        return self._dev.info()

    def apply(self, settings: TunerSettings) -> None:
        old = self.settings
        self.settings = settings
        self._dev.set_frequency(settings.center_hz)
        if settings.sample_rate != old.sample_rate or not self._running:
            restart = self._running
            if restart:
                self.stop()
            self._dev.set_sample_rate(settings.sample_rate)
            self._ring.clear()
            if restart:
                self.start()
        self._dev.set_lna_gain(settings.lna_db)
        self._dev.set_vga_gain(settings.vga_db)
        self._dev.set_amp(settings.amp)
        # Après un changement de fréquence, les échantillons en tampon sont périmés.
        if settings.center_hz != old.center_hz:
            self._ring.clear()

    def start(self) -> None:
        if self._running:
            return
        self._ring.clear()
        self._dev.start_rx(self._ring.write)
        self._running = True

    def stop(self) -> None:
        if self._running:
            self._dev.stop_rx()
            self._running = False

    def close(self) -> None:
        self.stop()
        self._dev.close()

    def read_latest(self, n: int) -> Optional[np.ndarray]:
        return self._ring.read_latest(n)

    def read_stream(self, pos: Optional[StreamPos]) -> tuple[np.ndarray, StreamPos, bool]:
        return self._ring.read_since(pos, int(self.settings.sample_rate * STREAM_MAX_SECONDS))

    @property
    def samples_per_second(self) -> float:
        now = time.monotonic()
        dt = now - self._rate_t0
        if dt >= 1.0:
            total = self._ring.total_written
            self._rate = (total - self._rate_n0) / dt
            self._rate_t0, self._rate_n0 = now, total
        return self._rate


@dataclass
class SimulatedEmitter:
    freq_hz: float          # fréquence absolue
    level_dbfs: float       # niveau de la porteuse
    burst_period_s: float = 0.0   # 0 = continu
    burst_length_s: float = 0.0
    fm_dev_hz: float = 0.0
    fm_rate_hz: float = 1000.0
    am_depth: float = 0.0         # 0 à 1
    am_rate_hz: float = 1000.0


def default_emitters() -> list[SimulatedEmitter]:
    return [
        SimulatedEmitter(100.0e6, -20.0, fm_dev_hz=75e3, fm_rate_hz=800.0),
        SimulatedEmitter(97.5e6, -45.0),
        SimulatedEmitter(98.2e6, -40.0, am_depth=0.6, am_rate_hz=600.0),
        SimulatedEmitter(103.5e6, -50.0, fm_dev_hz=2500.0, fm_rate_hz=1200.0),
        SimulatedEmitter(102.2e6, -35.0, burst_period_s=1.0, burst_length_s=0.05),
        SimulatedEmitter(433.92e6, -30.0, burst_period_s=2.0, burst_length_s=0.2),
        SimulatedEmitter(868.13e6, -40.0, burst_period_s=3.0, burst_length_s=0.5),
        SimulatedEmitter(2437.0e6, -25.0, burst_period_s=0.1, burst_length_s=0.01),
    ]


class SimulatedSource(Source):
    """Bruit + quelques émetteurs, pour développer et tester sans HackRF.

    Les échantillons sont synthétisés à la demande, avec une horloge réelle,
    ce qui coûte peu de calcul même à 20 Msps.
    """

    name = "Simulé"

    def __init__(self, emitters: Optional[list[SimulatedEmitter]] = None,
                 noise_dbfs: float = -70.0, seed: int = 1234):
        super().__init__()
        self.emitters = default_emitters() if emitters is None else emitters
        self.noise_dbfs = noise_dbfs
        self._rng = np.random.default_rng(seed)
        self._t0 = time.monotonic()
        self._running = False
        self._generation = 0
        self.clock = time.monotonic  # remplaçable dans les tests

    def apply(self, settings: TunerSettings) -> None:
        old = self.settings
        super().apply(settings)
        if (settings.center_hz, settings.sample_rate) != (old.center_hz, old.sample_rate):
            self._generation += 1

    def device_info(self) -> DeviceInfo:
        return DeviceInfo(board="Source simulée", firmware="-", serial="-", library="-")

    def start(self) -> None:
        self._running = True

    def stop(self) -> None:
        self._running = False

    def synthesize(self, n: int, t_start: float) -> np.ndarray:
        fs = self.settings.sample_rate
        fc = self.settings.center_hz
        t = t_start + np.arange(n, dtype=np.float64) / fs
        # Bruit complexe dont la densité donne noise_dbfs par case de FFT.
        sigma = 10 ** (self.noise_dbfs / 20) / np.sqrt(2)
        x = (self._rng.standard_normal(n) + 1j * self._rng.standard_normal(n)) * sigma
        for e in self.emitters:
            offset = e.freq_hz - fc
            if abs(offset) >= fs / 2:
                continue
            amp = 10 ** (e.level_dbfs / 20)
            if e.am_depth:
                amp = amp * (1 + e.am_depth * np.sin(2 * np.pi * e.am_rate_hz * t))
            phase = 2 * np.pi * offset * t
            if e.fm_dev_hz:
                phase += (e.fm_dev_hz / e.fm_rate_hz) * np.sin(2 * np.pi * e.fm_rate_hz * t)
            s = amp * np.exp(1j * phase)
            if e.burst_period_s > 0:
                s *= (np.mod(t, e.burst_period_s) < e.burst_length_s)
            x += s
        # Saturation comme un vrai convertisseur 8 bits.
        np.clip(x.real, -1, 127 / 128, out=x.real)
        np.clip(x.imag, -1, 127 / 128, out=x.imag)
        return x.astype(np.complex64)

    def read_latest(self, n: int) -> Optional[np.ndarray]:
        if not self._running:
            return None
        now = self.clock() - self._t0
        return self.synthesize(n, now - n / self.settings.sample_rate)

    def read_stream(self, pos: Optional[StreamPos]) -> tuple[np.ndarray, StreamPos, bool]:
        fs = self.settings.sample_rate
        total = int((self.clock() - self._t0) * fs)
        if not self._running:
            return np.zeros(0, dtype=np.complex64), StreamPos(self._generation, total), True
        gap = pos is None or pos.generation != self._generation
        start = total if gap else pos.index
        if total - start > fs * STREAM_MAX_SECONDS:
            gap, start = True, total - int(fs * STREAM_MAX_SECONDS)
        new_pos = StreamPos(self._generation, total)
        if total <= start:
            return np.zeros(0, dtype=np.complex64), new_pos, gap
        return self.synthesize(total - start, start / fs), new_pos, gap

    @property
    def samples_per_second(self) -> float:
        return self.settings.sample_rate if self._running else 0.0
