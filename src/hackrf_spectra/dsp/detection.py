"""Détection des signaux sur un balayage et suivi dans le temps (persistance).

Le plancher de bruit est estimé localement (par tranches de fréquence), puis
toute zone qui le dépasse d'un seuil devient un « signal ». Le suivi compte
combien de fois chaque signal a été vu, quand, et à quel niveau maximal : une
salve vue une seule fois reste dans la liste.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Callable, Optional

import numpy as np

FLOOR_SEGMENT_HZ = 5e6        # tranche pour le percentile local
FLOOR_PERCENTILE = 50.0      # plancher = niveau médian du bruit
FLOOR_NEIGHBORHOOD_HZ = 40e6  # minimum glissant sur ±40 MHz (évite qu'un Wi-Fi relève le plancher)


def noise_floor(freqs: np.ndarray, db: np.ndarray) -> np.ndarray:
    """Plancher de bruit estimé pour chaque case (dB)."""
    n = db.size
    if n == 0:
        return db.copy()
    bw = float(freqs[1] - freqs[0]) if n > 1 else FLOOR_SEGMENT_HZ
    seg = max(8, int(round(FLOOR_SEGMENT_HZ / bw)))
    nseg = int(np.ceil(n / seg))
    pad = nseg * seg - n
    padded = np.concatenate((db, np.full(pad, np.nan, dtype=db.dtype))) if pad else db
    seg_floor = np.nanpercentile(padded.reshape(nseg, seg), FLOOR_PERCENTILE, axis=1)
    k = max(0, int(round(FLOOR_NEIGHBORHOOD_HZ / (seg * bw))))
    if k:
        ext = np.concatenate((np.full(k, np.inf), seg_floor, np.full(k, np.inf)))
        win = np.lib.stride_tricks.sliding_window_view(ext, 2 * k + 1)
        local = win.min(axis=1)
    else:
        local = seg_floor
    return np.repeat(local, seg)[:n].astype(np.float32)


def _gamma_tail(x: float, k: int) -> float:
    """P(G > x) pour G = moyenne de k exponentielles de moyenne 1 (loi Gamma(k, 1/k))."""
    kx = k * x
    # e^{-kx} Σ_{i<k} (kx)^i / i!, calculé en logarithmes pour rester stable.
    i = np.arange(k)
    log_terms = i * np.log(kx) - np.cumsum(np.log(np.maximum(i, 1))) - kx
    m = log_terms.max()
    return float(np.exp(m) * np.exp(log_terms - m).sum())


def noise_guard_db(averaged: int, bins: int, sweeps: int = 1, false_alarm: float = 0.01) -> float:
    """Écart minimal (dB au-dessus du bruit médian) pour qu'une case de bruit pur ne soit
    détectée qu'avec une probabilité ``false_alarm`` par image.

    Le bruit d'une case suit une loi Gamma : moyenne de ``averaged`` FFT, puis maximum
    sur ``sweeps`` balayages et ``bins`` cases. Plus on moyenne, plus le seuil peut
    être bas ; avec une seule FFT par bloc, il faut environ 13 dB pour 10 000 cases.
    """
    k = max(1, int(averaged))
    p = false_alarm / max(1, bins * max(1, sweeps))
    lo, hi = 1.0, 2.0
    while _gamma_tail(hi, k) > p:
        hi *= 2
    for _ in range(60):
        mid = (lo + hi) / 2
        if _gamma_tail(mid, k) > p:
            lo = mid
        else:
            hi = mid
    median = max(1e-3, (k - 1 / 3 + 0.02 / k) / k)  # médiane de Gamma(k, 1/k), approchée
    return float(10 * np.log10(hi / median))


@dataclass
class Detection:
    freq_hz: float        # fréquence de la case la plus forte
    level_db: float
    floor_db: float
    low_hz: float
    high_hz: float

    @property
    def width_hz(self) -> float:
        return self.high_hz - self.low_hz

    @property
    def snr_db(self) -> float:
        return self.level_db - self.floor_db


def detect(freqs: np.ndarray, db: np.ndarray, threshold_db: float = 10.0,
           floor: Optional[np.ndarray] = None, max_gap_bins: int = 1) -> list[Detection]:
    """Zones dépassant le plancher de ``threshold_db`` (cases voisines regroupées)."""
    if db.size == 0:
        return []
    if floor is None:
        floor = noise_floor(freqs, db)
    above = np.flatnonzero(db > floor + threshold_db)
    if above.size == 0:
        return []
    breaks = np.flatnonzero(np.diff(above) > max_gap_bins + 1)
    starts = np.concatenate(([0], breaks + 1))
    ends = np.concatenate((breaks, [above.size - 1]))
    half = (freqs[1] - freqs[0]) / 2 if freqs.size > 1 else 0.0
    out = []
    for s, e in zip(starts, ends):
        i0, i1 = above[s], above[e]
        j = i0 + int(np.argmax(db[i0:i1 + 1]))
        out.append(Detection(float(freqs[j]), float(db[j]), float(floor[j]),
                             float(freqs[i0] - half), float(freqs[i1] + half)))
    return out


@dataclass
class TrackedSignal:
    freq_hz: float
    level_db: float          # dernier niveau vu
    max_db: float            # niveau maximal vu
    width_hz: float
    first_seen: float
    last_seen: float
    hits: int = 1            # nombre d'images où le signal était présent
    seen_since: int = 1      # images analysées depuis sa première apparition
    present: bool = True

    @property
    def occupancy(self) -> float:
        """Part des images (depuis la première apparition) où le signal était présent."""
        return self.hits / max(1, self.seen_since)


class SignalTracker:
    """Associe les détections successives pour mesurer leur persistance."""

    def __init__(self, tolerance_hz: float = 50e3, max_signals: int = 500,
                 clock: Callable[[], float] = time.time):
        self.tolerance_hz = tolerance_hz
        self.max_signals = max_signals
        self.clock = clock
        self.signals: list[TrackedSignal] = []
        self.frames = 0

    def reset(self) -> None:
        self.signals = []
        self.frames = 0

    def update(self, detections: list[Detection]) -> None:
        now = self.clock()
        self.frames += 1
        for s in self.signals:
            s.present = False
            s.seen_since += 1
        freqs = np.array([s.freq_hz for s in self.signals]) if self.signals else np.empty(0)
        for d in detections:
            tol = max(self.tolerance_hz, d.width_hz / 2)
            match = None
            if freqs.size:
                i = int(np.argmin(np.abs(freqs - d.freq_hz)))
                if abs(freqs[i] - d.freq_hz) <= tol and not self.signals[i].present:
                    match = self.signals[i]
            if match is None:
                if len(self.signals) >= self.max_signals:
                    continue
                self.signals.append(TrackedSignal(d.freq_hz, d.level_db, d.level_db, d.width_hz, now, now))
                freqs = np.append(freqs, d.freq_hz)
                continue
            match.hits += 1
            match.present = True
            match.last_seen = now
            match.level_db = d.level_db
            match.width_hz = max(match.width_hz, d.width_hz)
            if d.level_db >= match.max_db:
                match.max_db = d.level_db
                match.freq_hz = d.freq_hz


class Persistence:
    """Maintien de crête avec décroissance (dB/s) ; 0 dB/s = maintien infini (PEAK)."""

    def __init__(self, decay_db_per_s: float = 0.0):
        self.decay = decay_db_per_s
        self.values: Optional[np.ndarray] = None
        self._t: Optional[float] = None

    def reset(self) -> None:
        self.values = None
        self._t = None

    def update(self, db: np.ndarray, now: Optional[float] = None) -> np.ndarray:
        now = time.monotonic() if now is None else now
        if self.values is None or self.values.shape != db.shape:
            self.values = db.astype(np.float32, copy=True)
        else:
            if self.decay > 0 and self._t is not None:
                self.values -= self.decay * (now - self._t)
            np.fmax(self.values, db, out=self.values)
        self._t = now
        return self.values
