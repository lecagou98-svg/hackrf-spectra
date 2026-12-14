"""Calcul du spectre : fenêtrage, FFT, moyennage, max-hold, échelle en dBFS."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

import numpy as np

FFT_SIZES = (512, 1024, 2048, 4096, 8192, 16384)
WINDOWS = ("Blackman-Harris", "Hann", "Rectangulaire")


def make_window(name: str, size: int) -> np.ndarray:
    if name == "Hann":
        w = np.hanning(size)
    elif name == "Rectangulaire":
        w = np.ones(size)
    else:  # Blackman-Harris 4 termes : faibles lobes secondaires (-92 dB)
        n = np.arange(size)
        a = (0.35875, 0.48829, 0.14128, 0.01168)
        k = 2 * np.pi * n / (size - 1)
        w = a[0] - a[1] * np.cos(k) + a[2] * np.cos(2 * k) - a[3] * np.cos(3 * k)
    return w.astype(np.float32)


def frequency_axis(center_hz: float, sample_rate: float, size: int) -> np.ndarray:
    """Fréquence absolue (Hz) de chaque case, après fftshift."""
    return center_hz + np.fft.fftshift(np.fft.fftfreq(size, d=1.0 / sample_rate))


@dataclass
class SpectrumConfig:
    fft_size: int = 4096
    window: str = "Blackman-Harris"
    frames_per_update: int = 8        # FFT moyennées dans une même image
    smoothing: float = 0.5            # 0 = aucun lissage entre images, proche de 1 = fort
    remove_dc: bool = True            # atténue la raie parasite au centre (DC)


class SpectrumProcessor:
    """Transforme des blocs IQ en puissance par case de fréquence (dBFS).

    0 dBFS correspond à une porteuse pure à pleine échelle, quelle que soit la
    fenêtre (correction du gain cohérent de la fenêtre).
    """

    def __init__(self, config: Optional[SpectrumConfig] = None):
        self.config = config or SpectrumConfig()
        self._window = make_window(self.config.window, self.config.fft_size)
        self._norm = float(np.sum(self._window)) ** 2
        self._avg_lin: Optional[np.ndarray] = None
        self.max_hold: Optional[np.ndarray] = None
        self.max_hold_enabled = False

    def reconfigure(self, config: SpectrumConfig) -> None:
        changed = (config.fft_size != self.config.fft_size or config.window != self.config.window)
        self.config = config
        if changed:
            self._window = make_window(config.window, config.fft_size)
            self._norm = float(np.sum(self._window)) ** 2
            self.reset()

    def reset(self) -> None:
        self._avg_lin = None
        self.max_hold = None

    def reset_max_hold(self) -> None:
        self.max_hold = None

    @property
    def samples_needed(self) -> int:
        return self.config.fft_size * self.config.frames_per_update

    def power_linear(self, iq: np.ndarray) -> np.ndarray:
        """Puissance moyenne (linéaire, normalisée) sur tous les blocs complets de ``iq``."""
        size = self.config.fft_size
        frames = iq.size // size
        if frames == 0:
            raise ValueError("pas assez d'échantillons pour une FFT")
        blocks = iq[: frames * size].reshape(frames, size)
        if self.config.remove_dc:
            blocks = blocks - blocks.mean(axis=1, keepdims=True)
        spec = np.fft.fft(blocks * self._window, axis=1)
        power = (spec.real ** 2 + spec.imag ** 2).mean(axis=0) / self._norm
        return np.fft.fftshift(power)

    def process(self, iq: np.ndarray) -> np.ndarray:
        """Renvoie le spectre affichable en dBFS (lissé) et met à jour le max-hold."""
        p = self.power_linear(iq)
        a = self.config.smoothing
        if self._avg_lin is None or self._avg_lin.shape != p.shape or a <= 0:
            self._avg_lin = p
        else:
            self._avg_lin = a * self._avg_lin + (1 - a) * p
        db = 10 * np.log10(self._avg_lin + 1e-20)
        if self.max_hold_enabled:
            instant = 10 * np.log10(p + 1e-20)
            if self.max_hold is None or self.max_hold.shape != instant.shape:
                self.max_hold = instant
            else:
                np.maximum(self.max_hold, instant, out=self.max_hold)
        return db.astype(np.float32)


def peak(freqs: np.ndarray, db: np.ndarray) -> tuple[float, float]:
    """Fréquence et niveau du point le plus fort."""
    i = int(np.argmax(db))
    return float(freqs[i]), float(db[i])
