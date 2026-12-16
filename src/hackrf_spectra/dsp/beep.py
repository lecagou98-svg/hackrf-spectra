"""Bip de localisation : la hauteur **et** la cadence montent avec le niveau.

Au seuil, un bip grave (400 Hz) par seconde ; 40 dB au-dessus, un bip aigu (2600 Hz)
toutes les 80 ms, presque continu. On repère ainsi l'émetteur à l'oreille, en se
déplaçant avec l'antenne, sans regarder l'écran ni écouter le signal lui-même.
Sert au bip du mode zoom (HackRF) et au mode localisation (RSSI Wi-Fi / BLE).
"""

from __future__ import annotations

from typing import Optional

import numpy as np

BEEP_LOW_HZ = 400.0       # même plage de hauteur que l'application Level du PortaPack
BEEP_HIGH_HZ = 2600.0
BEEP_SPAN_DB = 40.0       # du grave à l'aigu (et du lent au rapide) sur 40 dB au-dessus du seuil
BEEP_SLOW_S = 1.0         # intervalle entre deux bips au seuil
BEEP_FAST_S = 0.08        # intervalle au sommet de la plage
BEEP_ON_S = 0.05          # durée d'un bip
BEEP_FADE_S = 0.005       # montée et descente, contre les claquements
BEEP_AMPLITUDE = 0.5


def _fraction(level_db: float, threshold_db: float, span_db: float) -> Optional[float]:
    if not np.isfinite(level_db) or level_db < threshold_db:
        return None
    return min(1.0, (level_db - threshold_db) / span_db)


def beep_frequency(level_db: float, threshold_db: float, span_db: float = BEEP_SPAN_DB) -> Optional[float]:
    """Hauteur du bip pour un niveau donné (None sous le seuil)."""
    frac = _fraction(level_db, threshold_db, span_db)
    if frac is None:
        return None
    return BEEP_LOW_HZ + frac * (BEEP_HIGH_HZ - BEEP_LOW_HZ)


def beep_interval(level_db: float, threshold_db: float, span_db: float = BEEP_SPAN_DB) -> Optional[float]:
    """Intervalle entre deux bips (None sous le seuil). Progression géométrique : chaque
    tranche de dB raccourcit l'intervalle dans la même proportion, comme un détecteur."""
    frac = _fraction(level_db, threshold_db, span_db)
    if frac is None:
        return None
    return BEEP_SLOW_S * (BEEP_FAST_S / BEEP_SLOW_S) ** frac


class BeepPulser:
    """Génère les bips bloc par bloc, sans coupure de phase entre les blocs."""

    def __init__(self, rate: int = 48_000):
        self.rate = rate
        self._phase = 0.0
        self._pos = 0          # échantillons écoulés depuis le début du bip en cours
        self._silent = True

    def render(self, n: int, level_db: float, threshold_db: float, span_db: float = BEEP_SPAN_DB,
               amplitude: float = BEEP_AMPLITUDE) -> np.ndarray:
        f = beep_frequency(level_db, threshold_db, span_db)
        if n <= 0:
            return np.zeros(max(n, 0), np.float32)
        if f is None:
            self._silent = True
            return np.zeros(n, np.float32)
        if self._silent:       # le niveau vient de passer le seuil : bip immédiat
            self._silent = False
            self._pos = 0
        period = max(1, int(round(beep_interval(level_db, threshold_db, span_db) * self.rate)))
        on = min(int(BEEP_ON_S * self.rate), int(period * 0.6))
        fade = max(1, min(int(BEEP_FADE_S * self.rate), on // 2))
        pos = (self._pos + np.arange(n)) % period
        self._pos = int((self._pos + n) % period)
        env = np.zeros(n, np.float32)
        inside = pos < on
        p = pos[inside].astype(np.float32)
        env[inside] = np.minimum(1.0, np.minimum(p + 1, on - p) / fade)
        ph = self._phase + 2 * np.pi * f / self.rate * np.arange(1, n + 1)
        self._phase = float(ph[-1] % (2 * np.pi))
        return (amplitude * env * np.sin(ph)).astype(np.float32)
