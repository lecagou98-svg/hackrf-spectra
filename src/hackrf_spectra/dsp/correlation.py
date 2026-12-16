"""Test de corrélation acoustique : prouver qu'un émetteur retransmet le son de la pièce.

Principe (réception seule) :

1. Le PC joue un son découpé en « éléments » de durée fixe, allumés ou éteints selon une
   suite pseudo-aléatoire (suite binaire de longueur maximale, comme un code de radar).
2. Pendant ce temps, l'écoute démodule le signal suspect (FM, AM, BLU). On ne garde
   que l'**énergie** du son démodulé, par tranches de 20 ms, dans la bande de la voix :
   rien n'est enregistré ni rejoué.
3. On compare cette énergie au motif joué, pour tous les retards possibles (un micro
   numérique peut retarder le son d'une ou deux secondes). Le coefficient de corrélation
   le plus fort et son retard sont retenus.
4. Pour savoir si ce coefficient peut être dû au hasard, on refait le calcul avec
   des centaines de motifs tirés au hasard (qui n'ont pas été joués). La probabilité
   « p » est la part de ces motifs qui font aussi bien que le vrai.

Un émetteur qui reproduit le motif avec p < 1 % et une corrélation forte capte le son de
la pièce : c'est un micro (ou un appareil avec micro : babyphone, talkie-walkie en VOX…).

Le même calcul est fait sur le **niveau** du canal radio : un émetteur numérique qu'on ne
sait pas démoduler, mais qui ne s'allume ou n'augmente son débit que quand il entend du
son (VOX), suit lui aussi le motif.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, Sequence

import numpy as np

FRAME_S = 0.02             # tranche d'analyse de l'énergie
VOICE_BAND_HZ = (300.0, 3400.0)
DEFAULT_CHIP_S = 0.5
DEFAULT_CHIPS = 31
DEFAULT_MAX_LAG_S = 2.0
MIN_LAG_S = -0.5           # tolérance sur l'heure de départ du son (carte son, USB)
SURROGATES = 300

# Seuils du verdict
P_STRONG = 0.01
R_STRONG = 0.5
P_WEAK = 0.05
R_WEAK = 0.25

VERDICT_YES = "Corrélé : l'émetteur retransmet le son de la pièce"
VERDICT_WEAK = "Douteux : faible ressemblance, refaire le test plus près ou plus fort"
VERDICT_NO = "Non corrélé : le son de la pièce ne se retrouve pas dans ce signal"
VERDICT_SILENT = "Pas de son démodulé : vérifier le mode (FM/AM/BLU) et la fréquence"
VERDICT_SHORT = "Pas assez de mesures : test interrompu trop tôt"


def mls(n_chips: int = DEFAULT_CHIPS, seed: int = 1) -> np.ndarray:
    """Suite binaire (0/1) de longueur maximale ``2^k − 1`` (registre à décalage).

    Une telle suite est équilibrée et ne se ressemble pas à elle-même une fois décalée :
    la corrélation ne donne un pic qu'au bon retard. ``n_chips`` est arrondi à 15, 31, 63
    ou 127. ``seed`` choisit l'état initial (même motif, décalé circulairement).
    """
    taps = {4: (4, 3), 5: (5, 3), 6: (6, 5), 7: (7, 6)}
    k = int(np.clip(round(np.log2(max(n_chips, 2) + 1)), 4, 7))
    t1, t2 = taps[k]
    state = (seed % ((1 << k) - 1)) + 1
    out = np.empty((1 << k) - 1, dtype=np.int8)
    for i in range(out.size):
        out[i] = state & 1
        bit = ((state >> (k - t1)) ^ (state >> (k - t2))) & 1
        state = (state >> 1) | (bit << (k - 1))
    return out


@dataclass
class Pattern:
    chips: np.ndarray                  # 0/1
    chip_s: float = DEFAULT_CHIP_S

    @property
    def duration_s(self) -> float:
        return self.chips.size * self.chip_s

    def value_at(self, t: np.ndarray) -> np.ndarray:
        """Valeur attendue (0/1) aux instants ``t`` (secondes depuis le début du son) ; nan hors motif."""
        idx = np.floor(np.asarray(t, dtype=float) / self.chip_s)
        out = np.full(idx.shape, np.nan)
        ok = (idx >= 0) & (idx < self.chips.size)
        out[ok] = self.chips[idx[ok].astype(int)]
        return out


class PatternGate:
    """Enveloppe (0 à 1) qui allume et éteint un son selon le motif, avec fondus de 20 ms."""

    def __init__(self, pattern: Pattern, rate: int, fade_s: float = 0.02):
        self.pattern = pattern
        self.rate = rate
        self.fade = max(1, int(fade_s * rate))
        chip_n = int(round(pattern.chip_s * rate))
        steps = np.repeat(pattern.chips.astype(np.float32), chip_n)
        ramp = np.ones(self.fade, dtype=np.float32) / self.fade
        smooth = np.convolve(steps, ramp, mode="full")[:steps.size]
        self.envelope = smooth.astype(np.float32)

    def __len__(self) -> int:
        return self.envelope.size

    def slice(self, start: int, n: int) -> np.ndarray:
        out = np.zeros(n, dtype=np.float32)
        if start < self.envelope.size:
            k = min(n, self.envelope.size - start)
            out[:k] = self.envelope[start:start + k]
        return out


class GatedStimulus:
    """Fait jouer un ``StimulusGenerator`` (bruit de parole, tonalité…) au rythme du motif.

    S'utilise comme le générateur d'origine avec ``StimulusOutput`` (méthode ``pull``,
    propriétés ``finished`` et ``elapsed_s``).
    """

    def __init__(self, generator, pattern: Pattern, rate: int, tail_s: float = 0.5):
        self.generator = generator
        self.gate = PatternGate(pattern, rate)
        self.rate = rate
        self._n = 0
        self._total = len(self.gate) + int(tail_s * rate)

    @property
    def finished(self) -> bool:
        return self._n >= self._total

    @property
    def elapsed_s(self) -> float:
        return min(self._n, self._total) / self.rate

    def pull(self, n: int) -> np.ndarray:
        src = self.generator.pull(n)
        out = (src * self.gate.slice(self._n, n)).astype(np.float32)
        self._n += n
        return out


# -- mesure de l'énergie du son démodulé -------------------------------------------

class EnvelopeMeter:
    """Énergie (dB) du son démodulé par tranches de ``FRAME_S``, dans la bande de la voix.

    Reçoit les blocs de son au fil de l'eau (``push``), avec l'heure de fin de chaque bloc.
    Ne garde que les énergies : le son lui-même n'est pas conservé.
    """

    def __init__(self, rate: int, frame_s: float = FRAME_S, band: tuple[float, float] = VOICE_BAND_HZ):
        from scipy.signal import butter

        self.rate = rate
        self.frame_n = max(1, int(round(frame_s * rate)))
        self.frame_s = self.frame_n / rate
        hi = min(band[1], 0.45 * rate)
        self._sos = butter(4, [band[0], hi], btype="band", fs=rate, output="sos")
        self._zi = np.zeros((self._sos.shape[0], 2))
        self._rest = np.zeros(0, dtype=np.float64)
        self._t_first: Optional[float] = None
        self._count = 0           # échantillons reçus
        self.times: list[float] = []
        self.values: list[float] = []

    def push(self, t_end: float, audio: np.ndarray) -> None:
        from scipy.signal import sosfilt

        if audio.size == 0:
            return
        if self._t_first is None:
            self._t_first = t_end - audio.size / self.rate
        y, self._zi = sosfilt(self._sos, audio.astype(np.float64), zi=self._zi)
        buf = np.concatenate((self._rest, y))
        n_frames = buf.size // self.frame_n
        if n_frames:
            frames = buf[:n_frames * self.frame_n].reshape(n_frames, self.frame_n)
            energy = 10 * np.log10(np.mean(frames ** 2, axis=1) + 1e-12)
            # Horodatage du milieu de chaque tranche, d'après le nombre d'échantillons reçus
            # (plus régulier que l'heure d'arrivée des blocs).
            start = self._count - self._rest.size
            centers = self._t_first + (start + (np.arange(n_frames) + 0.5) * self.frame_n) / self.rate
            self.times.extend(centers.tolist())
            self.values.extend(energy.tolist())
        self._rest = buf[n_frames * self.frame_n:]
        self._count += audio.size

    def series(self) -> tuple[np.ndarray, np.ndarray]:
        return np.asarray(self.times, dtype=float), np.asarray(self.values, dtype=float)


def resample_series(times: Sequence[float], values: Sequence[float], t0: float, t1: float,
                    step: float = FRAME_S) -> tuple[np.ndarray, np.ndarray]:
    """Ramène une série irrégulière (niveau du canal) sur une grille régulière (moyenne par case)."""
    t = np.asarray(times, dtype=float)
    v = np.asarray(values, dtype=float)
    ok = np.isfinite(v) & (t >= t0) & (t < t1)
    grid = np.arange(t0 + step / 2, t1, step)
    if not ok.any() or grid.size == 0:
        return grid, np.full(grid.size, np.nan)
    idx = ((t[ok] - t0) // step).astype(int)
    idx = np.clip(idx, 0, grid.size - 1)
    sums = np.bincount(idx, v[ok], grid.size)
    counts = np.bincount(idx, None, grid.size)
    out = np.full(grid.size, np.nan)
    has = counts > 0
    out[has] = sums[has] / counts[has]
    # Cases vides (mesures à ~50/s, plus lentes que la grille) : valeur précédente.
    if not has.all():
        last = np.nan
        for i in range(out.size):
            if has[i]:
                last = out[i]
            else:
                out[i] = last
    return grid, out


# -- corrélation -----------------------------------------------------------------

@dataclass
class CorrelationResult:
    r: float                   # meilleur coefficient de corrélation (−1 à 1)
    lag_s: float               # retard correspondant (s)
    p_value: float             # part des motifs au hasard qui font au moins aussi bien
    frames: int                # tranches analysées
    contrast_db: float         # écart d'énergie moyen entre « son joué » et « silence » au bon retard
    verdict: str

    @property
    def detected(self) -> bool:
        return self.verdict == VERDICT_YES


def _lag_matrix(times_rel: np.ndarray, chips: np.ndarray, chip_s: float, lags: np.ndarray) -> np.ndarray:
    """Valeur attendue (0/1, nan hors motif) pour chaque retard (lignes) et chaque tranche (colonnes)."""
    t = times_rel[None, :] - lags[:, None]
    idx = np.floor(t / chip_s)
    ok = (idx >= 0) & (idx < chips.size)
    out = np.full(t.shape, np.nan)
    out[ok] = chips[idx[ok].astype(int)]
    return out


def _best_r(x: np.ndarray, expected: np.ndarray, min_frames: int) -> tuple[np.ndarray, np.ndarray]:
    """Coefficient de Pearson entre ``x`` et chaque ligne de ``expected`` (cases nan ignorées)."""
    mask = np.isfinite(expected) & np.isfinite(x)[None, :]
    n = mask.sum(axis=1)
    e = np.where(mask, expected, 0.0)
    xv = np.where(mask, x[None, :], 0.0)
    with np.errstate(invalid="ignore", divide="ignore"):
        me = e.sum(axis=1) / n
        mx = xv.sum(axis=1) / n
        de = np.where(mask, e - me[:, None], 0.0)
        dx = np.where(mask, xv - mx[:, None], 0.0)
        cov = (de * dx).sum(axis=1)
        r = cov / np.sqrt((de ** 2).sum(axis=1) * (dx ** 2).sum(axis=1))
    r = np.where((n >= min_frames) & np.isfinite(r), r, -np.inf)
    return r, n


def correlate(times: np.ndarray, values: np.ndarray, pattern: Pattern, t_play: float,
              max_lag_s: float = DEFAULT_MAX_LAG_S, min_lag_s: float = MIN_LAG_S,
              step_s: float = FRAME_S, surrogates: int = SURROGATES, seed: int = 0,
              silent_db: Optional[float] = None) -> CorrelationResult:
    """Compare une série (énergie du son démodulé, ou niveau du canal en dB) au motif joué.

    ``times`` : instants (horloge ``time.monotonic``) ; ``t_play`` : début du son joué.
    ``silent_db`` : si donné et que la série reste en dessous, verdict « pas de son ».
    """
    times = np.asarray(times, dtype=float)
    values = np.asarray(values, dtype=float)
    ok = np.isfinite(values)
    times, values = times[ok], values[ok]
    min_frames = max(20, int(0.5 * pattern.duration_s / step_s))
    if times.size < min_frames:
        return CorrelationResult(float("nan"), float("nan"), 1.0, int(times.size), float("nan"), VERDICT_SHORT)
    if silent_db is not None and np.percentile(values, 90) < silent_db:
        return CorrelationResult(float("nan"), float("nan"), 1.0, int(times.size), float("nan"), VERDICT_SILENT)
    rel = times - t_play
    lags = np.arange(min_lag_s, max_lag_s + step_s / 2, step_s)
    expected = _lag_matrix(rel, pattern.chips.astype(float), pattern.chip_s, lags)
    r, n = _best_r(values, expected, min_frames)
    if not np.isfinite(r).any():
        return CorrelationResult(float("nan"), float("nan"), 1.0, int(times.size), float("nan"), VERDICT_SHORT)
    best = int(np.argmax(r))
    r_best = float(r[best])
    lag = float(lags[best])
    row = expected[best]
    on = values[row == 1]
    off = values[row == 0]
    contrast = float(np.mean(on) - np.mean(off)) if on.size and off.size else float("nan")
    # Motifs au hasard (équilibrés, même durée d'élément) : même calcul, même plage de retards.
    rng = np.random.default_rng(seed)
    beat = 0
    base = pattern.chips.copy()
    for _ in range(surrogates):
        chips = rng.permutation(base).astype(float)
        e = _lag_matrix(rel, chips, pattern.chip_s, lags)
        rs, _ = _best_r(values, e, min_frames)
        if np.max(rs) >= r_best:
            beat += 1
    p = (beat + 1) / (surrogates + 1)
    return CorrelationResult(r_best, lag, p, int(n[best]), contrast, verdict(r_best, p))


def verdict(r: float, p: float) -> str:
    if not np.isfinite(r):
        return VERDICT_SHORT
    if p < P_STRONG and r >= R_STRONG:
        return VERDICT_YES
    if p < P_WEAK and r >= R_WEAK:
        return VERDICT_WEAK
    return VERDICT_NO
