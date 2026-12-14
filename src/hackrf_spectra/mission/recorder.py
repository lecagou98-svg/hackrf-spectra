"""Accumulation d'un relevé : crête de chaque case sur toute la durée du relevé.

Le relevé reçoit les tranches de 5 MHz au fil de l'eau (fil de traitement du
balayage). Il garde pour chaque tranche le maximum de chaque case (« crête »,
comme le script de comparaison du guide) et peut écrire en parallèle tous les
balayages bruts au format ``hackrf_sweep``.

La crête est enregistrée au même format ``hackrf_sweep`` (une ligne par tranche) :
le fichier reste lisible par le script du guide et s'affiche comme référence dans
le logiciel. Il est bien plus petit que le fichier brut (moins de 1 Mo pour
1–6000 MHz en cases de 100 kHz), ce qui respecte la limite de 40 Mo d'Intelliris.

Si la plage change pendant le relevé (plan T6), les tranches s'ajoutent ; si la
largeur de case d'une tranche change, sa crête repart de zéro avec la nouvelle.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import numpy as np

from ..dsp.sweep import SEGMENT_HZ
from ..io.sweep_csv import SweepCsvWriter, format_line


@dataclass
class _Segment:
    bin_width: float
    fft_size: int
    peak: np.ndarray
    sum_power: np.ndarray
    count: int
    last_ts: float


class SurveyRecorder:
    def __init__(self, raw_path: Optional[str | Path] = None, plan=None):
        self._segments: dict[int, _Segment] = {}
        self._lock = threading.Lock()
        self._raw: Optional[SweepCsvWriter] = SweepCsvWriter(raw_path, plan) if raw_path is not None and plan is not None else None
        self.started = time.time()
        self.plan = plan

    # -- appelé depuis le fil de traitement ------------------------------------
    def write_segments(self, timestamp: float, freq_hz: int, low: np.ndarray, high: np.ndarray) -> None:
        # Une tranche de 5 MHz contient N/4 cases de 20 MHz / N : la largeur de case se déduit
        # de la taille du tableau, sans dépendre du plan (qui peut changer pendant le relevé).
        bw, n = SEGMENT_HZ / low.size, 4 * low.size
        with self._lock:
            self._add(int(freq_hz), bw, n, low, timestamp)
            self._add(int(freq_hz + 2 * SEGMENT_HZ), bw, n, high, timestamp)
        raw = self._raw
        if raw is not None:
            raw.write_segments(timestamp, freq_hz, low, high)

    def _add(self, low_hz: int, bw: float, n: int, values: np.ndarray, ts: float) -> None:
        seg = self._segments.get(low_hz)
        if seg is None or seg.bin_width != bw or seg.peak.size != values.size:
            self._segments[low_hz] = _Segment(bw, n, values.astype(np.float32, copy=True),
                                              10 ** (values.astype(np.float64) / 10), 1, ts)
            return
        np.maximum(seg.peak, values, out=seg.peak)
        seg.sum_power += 10 ** (values.astype(np.float64) / 10)
        seg.count += 1
        seg.last_ts = ts

    # -- appelé depuis l'interface ---------------------------------------------
    def set_plan(self, plan) -> None:
        """Nouvelle plage (plan T6, réglage modifié) : les tranches suivantes s'ajoutent."""
        self.plan = plan
        if self._raw is not None:
            self._raw.plan = plan

    def close(self) -> None:
        if self._raw is not None:
            self._raw.close()

    @property
    def raw_path(self) -> Optional[Path]:
        return self._raw.path if self._raw is not None else None

    @property
    def empty(self) -> bool:
        with self._lock:
            return not self._segments

    @property
    def passes(self) -> int:
        """Nombre de passages sur la tranche la plus balayée (≈ nombre de balayages)."""
        with self._lock:
            return max((s.count for s in self._segments.values()), default=0)

    def spectrum(self) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Centres des cases (Hz), crête et moyenne (dB), triés par fréquence."""
        with self._lock:
            items = sorted(self._segments.items())
            freqs = [low + (np.arange(s.peak.size) + 0.5) * s.bin_width for low, s in items]
            peaks = [s.peak.copy() for _, s in items]
            means = [(10 * np.log10(s.sum_power / max(1, s.count))).astype(np.float32) for _, s in items]
        if not items:
            return np.empty(0), np.empty(0, np.float32), np.empty(0, np.float32)
        return np.concatenate(freqs), np.concatenate(peaks), np.concatenate(means)

    def frequency_range(self) -> tuple[int, int]:
        with self._lock:
            lows = sorted(self._segments)
        if not lows:
            return 0, 0
        return lows[0], lows[-1] + SEGMENT_HZ

    def resolution(self) -> float:
        """Largeur de case la plus grande utilisée pendant le relevé (Hz)."""
        with self._lock:
            return max((s.bin_width for s in self._segments.values()), default=0.0)

    def write_peak_csv(self, path: str | Path, timestamp: Optional[float] = None) -> int:
        """Écrit la crête au format hackrf_sweep (une ligne par tranche de 5 MHz)."""
        with self._lock:
            items = sorted(self._segments.items())
            lines = [format_line(timestamp if timestamp is not None else s.last_ts, low, s.bin_width, s.fft_size,
                                 s.peak) for low, s in items]
        with open(path, "w", newline="", encoding="ascii") as f:
            f.writelines(lines)
        return len(lines)
