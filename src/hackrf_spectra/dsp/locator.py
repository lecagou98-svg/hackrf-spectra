"""Suivi d'un niveau pour la localisation : valeur lissée, maximum, tendance, fraîcheur.

Indépendant de la source : niveau du canal HackRF (dBFS, une dizaine de mesures par
seconde) ou RSSI d'un appareil Wi-Fi / BLE (dBm, une mesure toutes les quelques secondes).
"""

from __future__ import annotations

from typing import Optional

import numpy as np

TREND_S = 2.0          # la tendance compare au niveau d'il y a environ 2 s (ou à la mesure précédente)
TREND_DEADBAND_DB = 1.5


def power_mean_db(values) -> float:
    a = np.asarray(values, dtype=float)
    return float(10 * np.log10(np.mean(10 ** (a / 10))))


class LevelTrack:
    def __init__(self, smooth_s: float = 0.0, stale_s: float = 2.0, history_s: float = 60.0):
        self.smooth_s = smooth_s      # moyenne en puissance sur cette durée (0 : dernière mesure)
        self.stale_s = stale_s        # au-delà, la mesure est jugée périmée (jauge grisée, bip coupé)
        self.history_s = history_s
        self.points: list[tuple[float, float]] = []
        self.peak: Optional[float] = None

    def clear(self) -> None:
        self.points.clear()
        self.peak = None

    def reset_peak(self) -> None:
        self.peak = self.current()

    def add(self, t: float, value: float) -> None:
        if value is None or not np.isfinite(value):
            return
        if self.points and t < self.points[-1][0]:
            return
        self.points.append((float(t), float(value)))
        cut = t - self.history_s
        if self.points[0][0] < cut:
            self.points = [p for p in self.points if p[0] >= cut]
        cur = self.current()
        if cur is not None and (self.peak is None or cur > self.peak):
            self.peak = cur

    def _level_at(self, t_end: float) -> Optional[float]:
        vals = [v for t, v in self.points if t_end - self.smooth_s <= t <= t_end]
        if not vals:
            before = [v for t, v in self.points if t <= t_end]
            return before[-1] if before else None
        return power_mean_db(vals) if self.smooth_s > 0 else vals[-1]

    def current(self) -> Optional[float]:
        if not self.points:
            return None
        return self._level_at(self.points[-1][0])

    def age(self, now: float) -> Optional[float]:
        return None if not self.points else max(0.0, now - self.points[-1][0])

    def fresh(self, now: float) -> bool:
        a = self.age(now)
        return a is not None and a <= self.stale_s

    def trend(self) -> Optional[float]:
        """Écart (dB) entre le niveau actuel et celui d'il y a ``TREND_S`` secondes ;
        pour une source lente, avec la mesure précédente."""
        if len(self.points) < 2:
            return None
        t_last = self.points[-1][0]
        older = [p for p in self.points if p[0] <= t_last - TREND_S]
        if older:
            ref = self._level_at(older[-1][0])
        else:
            return None
        cur = self.current()
        return None if ref is None or cur is None else cur - ref


def trend_text(diff: Optional[float]) -> str:
    if diff is None:
        return ""
    if diff >= TREND_DEADBAND_DB:
        return f"▲ +{diff:.0f} dB (plus fort)".replace(".", ",")
    if diff <= -TREND_DEADBAND_DB:
        return f"▼ −{-diff:.0f} dB (plus faible)".replace(".", ",")
    return "= stable"
