"""Fichiers CSV au format de ``hackrf_sweep``.

Chaque ligne : ``date, heure, hz_low, hz_high, hz_bin_width, num_samples, dB, dB, …``
(format de ``hackrf_sweep.c`` v2024.02.1 : date ``%Y-%m-%d``, heure
``%H:%M:%S.%06ld``, largeur de case ``%.2f``, niveaux ``%.2f``). Une tranche de
5 MHz par ligne, deux lignes par accord.

Les fichiers écrits ici se relisent avec le script de comparaison du guide
(§7.4.3) et, inversement, les relevés faits avec ``hackrf_sweep`` s'affichent
comme référence dans le logiciel.
"""

from __future__ import annotations

import csv
import datetime as _dt
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Optional, TextIO

import numpy as np

from ..dsp.sweep import SEGMENT_HZ, SweepPlan


def format_line(timestamp: float, low_hz: int, bin_width: float, fft_size: int, levels: Iterable[float]) -> str:
    t = _dt.datetime.fromtimestamp(timestamp)
    head = (f"{t:%Y-%m-%d}, {t:%H:%M:%S}.{t.microsecond:06d}, {int(low_hz)}, "
            f"{int(low_hz + SEGMENT_HZ)}, {bin_width:.2f}, {fft_size}")
    return head + "".join(f", {v:.2f}" for v in levels) + "\n"


class SweepCsvWriter:
    """Écrit les tranches au fil de l'eau (appelé depuis le fil de traitement)."""

    def __init__(self, path: str | Path, plan: SweepPlan):
        self.path = Path(path)
        self.plan = plan
        self._f: Optional[TextIO] = open(self.path, "w", newline="", encoding="ascii", buffering=1 << 16)
        self._lock = threading.Lock()
        self.lines = 0

    def write_segments(self, timestamp: float, freq_hz: int, low: np.ndarray, high: np.ndarray) -> None:
        bw = self.plan.bin_width
        n = self.plan.fft_size
        with self._lock:
            if self._f is None:
                return
            self._f.write(format_line(timestamp, freq_hz, bw, n, low))
            self._f.write(format_line(timestamp, freq_hz + 2 * SEGMENT_HZ, bw, n, high))
            self.lines += 2

    def close(self) -> None:
        with self._lock:
            if self._f is not None:
                self._f.close()
                self._f = None


@dataclass
class SweepRecord:
    """Relevé relu : centre de chaque case (Hz) et niveau maximal sur tous les balayages."""

    freqs: np.ndarray
    max_db: np.ndarray
    mean_db: np.ndarray
    lines: int
    bin_width: float


def read_sweep_csv(path: str | Path) -> SweepRecord:
    """Relit un fichier hackrf_sweep (ou écrit par ce logiciel).

    Comme le script du guide, la fréquence centrale d'une case vaut
    ``hz_low + (i + 0,5) × hz_bin_width`` et on garde le maximum de chaque case.
    """
    acc_max: dict[int, float] = {}
    acc_sum: dict[int, float] = {}
    acc_n: dict[int, int] = {}
    lines = 0
    bw = 0.0
    with open(path, newline="", encoding="ascii", errors="replace") as f:
        for row in csv.reader(f):
            if len(row) < 7:
                continue
            try:
                low = float(row[2])
                bw = float(row[4])
                values = np.array([float(v) for v in row[6:]], dtype=np.float64)
            except ValueError:
                continue
            lines += 1
            for i, v in enumerate(values):
                fc = int(round(low + (i + 0.5) * bw))
                if fc not in acc_max or v > acc_max[fc]:
                    acc_max[fc] = v
                acc_sum[fc] = acc_sum.get(fc, 0.0) + 10 ** (v / 10)
                acc_n[fc] = acc_n.get(fc, 0) + 1
    if not acc_max:
        raise ValueError(f"aucune ligne hackrf_sweep lisible dans {path}")
    keys = np.array(sorted(acc_max), dtype=np.int64)
    max_db = np.array([acc_max[k] for k in keys], dtype=np.float32)
    mean_db = np.array([10 * np.log10(acc_sum[k] / acc_n[k]) for k in keys], dtype=np.float32)
    return SweepRecord(keys.astype(np.float64), max_db, mean_db, lines, bw)


def default_filename(room: str = "salle", antenna: str = "antenne", lna: int = 16, vga: int = 20,
                     amp: bool = False, when: Optional[_dt.datetime] = None) -> str:
    """Nom conseillé par le guide : AAAA-MM-JJ_salle_antenne_gains.csv."""
    when = when or _dt.datetime.now()
    return f"{when:%Y-%m-%d}_{room}_{antenna}_L{lna}-G{vga}-A{int(amp)}.csv"
