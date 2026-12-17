"""Émetteurs intermittents : maintien du maximum et taux d'occupation sur la durée.

Un micro qui enregistre puis émet par rafales (toutes les 10 minutes, ou quand il a
assez de son en mémoire) n'apparaît pas forcément pendant les quelques secondes où
l'on regarde l'écran. On laisse donc tourner le balayage (ou le zoom) et l'on garde,
pour chaque case de fréquence :

* le maximum vu depuis le début de l'observation (max hold) ;
* la part des images où la case dépassait le bruit (taux d'occupation).

Les cases au-dessus du bruit sont regroupées en émetteurs (``detect``), suivis d'une
image à l'autre. Pour chaque émetteur on compte les rafales (absent → présent), leur
durée et l'intervalle entre deux débuts de rafale, puis on le classe :

* **Continu** : présent sur au moins 90 % de l'observation ;
* **Intermittent périodique** : au moins 3 rafales à intervalle régulier ;
* **Intermittent** : plusieurs rafales irrégulières ;
* **Salve unique** : vu une seule fois, pendant moins de 90 % du temps.

Le classement est indicatif : de nombreux objets légitimes émettent par rafales
(capteurs météo 433 MHz, compteurs, télécommandes, balises). Seul le recoupement
avec la liste blanche, la référence et la localisation permet de conclure.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

import numpy as np

from .detection import Detection, detect, noise_floor

CONTINUOUS_RATIO = 0.90        # au-delà : émetteur continu
PERIODIC_MIN_INTERVALS = 2     # 3 rafales = 2 intervalles au moins
PERIODIC_MAX_SPREAD = 0.25     # écart-type / moyenne des intervalles
DEFAULT_GAP_S = 2.0            # absence plus courte : même rafale (images manquées)
MAX_EMITTERS = 400

CLASS_RUNNING = "Observation trop courte"
CLASS_CONTINUOUS = "Continu"
CLASS_PERIODIC = "Intermittent périodique"
CLASS_INTERMITTENT = "Intermittent"
CLASS_SINGLE = "Salve unique"
INTERMITTENT_CLASSES = (CLASS_PERIODIC, CLASS_INTERMITTENT, CLASS_SINGLE)


@dataclass
class Emitter:
    freq_hz: float
    max_db: float
    width_hz: float
    first_seen: float
    last_seen: float
    frames_present: int = 0
    present: bool = False
    burst_starts: list[float] = field(default_factory=list)
    burst_lengths: list[float] = field(default_factory=list)   # rafales terminées (s)
    _burst_from: float = 0.0
    _last_hit: float = 0.0

    @property
    def bursts(self) -> int:
        return len(self.burst_starts)

    def intervals(self) -> np.ndarray:
        return np.diff(np.asarray(self.burst_starts, dtype=float))

    def burst_durations(self) -> list[float]:
        """Durées des rafales, celle en cours comprise (jusqu'à la dernière image vue)."""
        out = list(self.burst_lengths)
        if self.present:
            out.append(max(0.0, self._last_hit - self._burst_from))
        return out


@dataclass
class EmitterSummary:
    freq_hz: float
    max_db: float
    width_hz: float
    occupancy: float           # part des images de l'observation où il était présent
    bursts: int
    mean_burst_s: float
    max_burst_s: float
    period_s: float            # intervalle moyen entre deux débuts de rafale (nan si < 2 rafales)
    first_seen: float
    last_seen: float
    classification: str

    @property
    def intermittent(self) -> bool:
        return self.classification in INTERMITTENT_CLASSES


def classify(occupancy: float, bursts: int, intervals: np.ndarray, observed_s: float,
             min_observation_s: float = 30.0) -> str:
    if observed_s < min_observation_s:
        return CLASS_RUNNING
    if occupancy >= CONTINUOUS_RATIO:
        return CLASS_CONTINUOUS
    if bursts <= 1:
        return CLASS_SINGLE
    if intervals.size >= PERIODIC_MIN_INTERVALS:
        mean = float(np.mean(intervals))
        if mean > 0 and float(np.std(intervals)) / mean <= PERIODIC_MAX_SPREAD:
            return CLASS_PERIODIC
    return CLASS_INTERMITTENT


class OccupancyMonitor:
    """Accumule les images (spectre en dB, une valeur par case) sur une longue durée.

    ``feed`` est appelé à chaque image ; ``freqs`` doit rester le même (sinon tout repart
    de zéro : changement de plage ou de mode).
    """

    def __init__(self, threshold_db: float = 10.0, gap_s: float = DEFAULT_GAP_S,
                 tolerance_hz: float = 50e3, min_observation_s: float = 30.0):
        self.threshold_db = threshold_db
        self.gap_s = gap_s
        self.tolerance_hz = tolerance_hz
        self.min_observation_s = min_observation_s
        self.reset()

    def reset(self) -> None:
        self.freqs: Optional[np.ndarray] = None
        self.max_hold: Optional[np.ndarray] = None
        self.above: Optional[np.ndarray] = None    # nombre d'images au-dessus du bruit, par case
        self.frames = 0
        self.t_start: Optional[float] = None
        self.t_last: Optional[float] = None
        self.emitters: list[Emitter] = []

    @property
    def observed_s(self) -> float:
        if self.t_start is None or self.t_last is None:
            return 0.0
        return self.t_last - self.t_start

    def occupancy_curve(self) -> Optional[np.ndarray]:
        """Taux d'occupation (0 à 1) de chaque case."""
        if self.above is None or self.frames == 0:
            return None
        return self.above / float(self.frames)

    def feed(self, freqs: np.ndarray, db: np.ndarray, t: float, threshold_db: Optional[float] = None,
             floor: Optional[np.ndarray] = None) -> list[Detection]:
        db = np.asarray(db, dtype=np.float32)
        if self.freqs is None or self.freqs.shape != freqs.shape or not np.array_equal(self.freqs, freqs):
            self.reset()
            self.freqs = np.array(freqs, dtype=np.float64)
            self.max_hold = db.copy()
            self.above = np.zeros(db.size, dtype=np.int64)
            self.t_start = t
        thr = self.threshold_db if threshold_db is None else max(self.threshold_db, threshold_db)
        if floor is None:
            floor = noise_floor(self.freqs, db)
        np.fmax(self.max_hold, db, out=self.max_hold)
        self.above += db > floor + thr
        self.frames += 1
        self.t_last = t
        detections = detect(self.freqs, db, thr, floor=floor)
        self._track(detections, t)
        return detections

    def _track(self, detections: list[Detection], t: float) -> None:
        matched: set[int] = set()
        freqs = np.array([e.freq_hz for e in self.emitters]) if self.emitters else np.empty(0)
        for d in detections:
            tol = max(self.tolerance_hz, d.width_hz / 2)
            idx = None
            if freqs.size:
                order = np.argsort(np.abs(freqs - d.freq_hz))
                for i in order[:3]:
                    if abs(freqs[i] - d.freq_hz) > tol:
                        break
                    if int(i) not in matched:
                        idx = int(i)
                        break
            if idx is None:
                if len(self.emitters) >= MAX_EMITTERS:
                    continue
                self.emitters.append(Emitter(d.freq_hz, d.level_db, d.width_hz, t, t))
                freqs = np.append(freqs, d.freq_hz)
                idx = len(self.emitters) - 1
            matched.add(idx)
            e = self.emitters[idx]
            e.frames_present += 1
            e.last_seen = t
            e.width_hz = max(e.width_hz, d.width_hz)
            if d.level_db >= e.max_db:
                e.max_db = d.level_db
                e.freq_hz = d.freq_hz
            if not e.present:
                if e.burst_starts and t - e._last_hit <= self.gap_s:
                    # Courte absence (images manquées) : la rafale précédente continue.
                    if e.burst_lengths and len(e.burst_lengths) == e.bursts:
                        e.burst_lengths.pop()
                else:
                    e.burst_starts.append(t)
                    e._burst_from = t
                e.present = True
            e._last_hit = t
        for i, e in enumerate(self.emitters):
            if i in matched or not e.present:
                continue
            e.present = False
            e.burst_lengths.append(max(0.0, e._last_hit - e._burst_from))

    def summaries(self) -> list[EmitterSummary]:
        out = []
        total = max(1, self.frames)
        observed = self.observed_s
        for e in self.emitters:
            occ = min(1.0, e.frames_present / total)
            durations = e.burst_durations()
            iv = e.intervals()
            out.append(EmitterSummary(
                freq_hz=e.freq_hz, max_db=e.max_db, width_hz=e.width_hz, occupancy=occ, bursts=e.bursts,
                mean_burst_s=float(np.mean(durations)) if durations else 0.0,
                max_burst_s=float(np.max(durations)) if durations else 0.0,
                period_s=float(np.mean(iv)) if iv.size else float("nan"),
                first_seen=e.first_seen, last_seen=e.last_seen,
                classification=classify(occ, e.bursts, iv, observed, self.min_observation_s)))
        # Intermittents d'abord (les plus rares en tête), puis les continus.
        rank = {CLASS_SINGLE: 0, CLASS_INTERMITTENT: 1, CLASS_PERIODIC: 2, CLASS_RUNNING: 3, CLASS_CONTINUOUS: 4}
        out.sort(key=lambda s: (rank.get(s.classification, 5), s.occupancy, -s.max_db))
        return out
