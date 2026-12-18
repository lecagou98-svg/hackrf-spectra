"""Balayage large bande avec le mode « sweep » natif de libhackrf.

Le HackRF se règle lui-même d'une fréquence à l'autre et renvoie des blocs de
16 384 octets. Chaque bloc commence par un en-tête de 10 octets :
``0x7F 0x7F`` puis la fréquence ``f`` (uint64, petit-boutiste, en Hz), suivi des
échantillons IQ 8 bits reçus avec l'oscillateur réglé sur ``f + 7,5 MHz``
(20 Msps). Comme ``hackrf_sweep`` (mode INTERLEAVED), on garde deux tranches de
5 MHz par bloc : ``[f, f + 5 MHz]`` et ``[f + 10 MHz, f + 15 MHz]``, loin du
centre (raie DC) et des bords (filtre). Le pas suivant, décalé de 5 MHz, comble
les trous.

Les niveaux suivent exactement la convention de ``hackrf_sweep`` (fenêtre de
Hann, ``10·log10(|X/N|²)``, échantillons divisés par 128) pour que les relevés
soient comparables aux fichiers CSV produits par cet outil. Une porteuse pure à
pleine échelle y vaut environ −6 dB (gain de la fenêtre de Hann).

Référence : ``host/hackrf-tools/src/hackrf_sweep.c`` (v2024.02.1).
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from typing import Callable, Optional, Sequence

import numpy as np

SWEEP_SAMPLE_RATE = 20_000_000      # fixé par hackrf_sweep
SWEEP_FILTER_BW = 15_000_000        # filtre bande de base de hackrf_sweep
TUNE_STEP_MHZ = 20                  # pas d'accord
SWEEP_OFFSET_HZ = 7_500_000         # décalage oscillateur / fréquence d'en-tête
BYTES_PER_BLOCK = 16384
HEADER_BYTES = 10
SAMPLES_PER_BLOCK = (BYTES_PER_BLOCK - HEADER_BYTES) // 2   # 8187
MAX_SWEEP_RANGES = 10
SEGMENT_HZ = SWEEP_SAMPLE_RATE // 4  # 5 MHz par tranche
SWEEP_FREQ_MAX_MHZ = 6000           # limite haute utile du HackRF One
BIN_WIDTH_MIN = 2445                # bornes de hackrf_sweep -w
BIN_WIDTH_MAX = 5_000_000
# Échantillons analysés par bloc : seulement les N derniers, comme hackrf_sweep.
# Essai sur H4M (2026-12-14) : en analysant une plus grande part du bloc, une raie
# parasite apparaissait dans les premières cases de chaque pas de 20 MHz, absente
# des relevés hackrf_sweep. Le bloc qui ouvre un pas suit un saut d'accord de
# 15 MHz (mode INTERLEAVED) et le début du bloc n'est probablement pas encore
# stabilisé. On garde donc strictement la fin du bloc.
ANALYSIS_SAMPLES = 0  # 0 = une seule FFT de N échantillons en fin de bloc
MAX_BINS = 1_000_000                # garde-fou mémoire / affichage

# Durée approximative d'un pas (deux blocs) : la doc HackRF annonce 8 GHz/s,
# soit 2,5 ms par pas de 20 MHz. Ne sert qu'à la source simulée et aux
# estimations avant la première mesure.
NOMINAL_STEP_SECONDS = TUNE_STEP_MHZ * 1e6 / 8e9


def fft_size_for_bin_width(bin_width_hz: float) -> int:
    """Taille de FFT choisie par hackrf_sweep pour une largeur de case demandée.

    Comme l'outil : ``N = 20 MHz / w`` (division entière), puis arrondi au
    multiple impair de 4 suivant, pour que les cases tombent pile sur les tranches.
    """
    w = int(min(max(bin_width_hz, BIN_WIDTH_MIN), BIN_WIDTH_MAX))
    n = SWEEP_SAMPLE_RATE // w
    while (n + 4) % 8:
        n += 1
    return n


def hann_window(n: int) -> np.ndarray:
    """Fenêtre de Hann symétrique, comme hackrf_sweep."""
    i = np.arange(n)
    return (0.5 * (1.0 - np.cos(2 * np.pi * i / (n - 1)))).astype(np.float32)


@dataclass(frozen=True)
class SweepPlan:
    """Plages à balayer (MHz entiers) et résolution, normalisées comme hackrf_sweep."""

    ranges_mhz: tuple[tuple[int, int], ...]
    fft_size: int

    @classmethod
    def create(cls, ranges_mhz: Sequence[tuple[float, float]], bin_width_hz: float) -> "SweepPlan":
        if not ranges_mhz:
            raise ValueError("aucune plage à balayer")
        if len(ranges_mhz) > MAX_SWEEP_RANGES:
            raise ValueError(f"{MAX_SWEEP_RANGES} plages au maximum")
        norm = []
        for lo, hi in ranges_mhz:
            lo, hi = int(np.floor(lo)), int(np.ceil(hi))
            if not 0 <= lo < hi <= SWEEP_FREQ_MAX_MHZ:
                raise ValueError(f"plage invalide : {lo}–{hi} MHz (0 à {SWEEP_FREQ_MAX_MHZ} MHz)")
            # Nombre entier de pas de 20 MHz : la fin est repoussée si besoin.
            steps = 1 + (hi - lo - 1) // TUNE_STEP_MHZ
            norm.append((lo, lo + steps * TUNE_STEP_MHZ))
        plan = cls(tuple(norm), fft_size_for_bin_width(bin_width_hz))
        if plan.total_bins > MAX_BINS:
            raise ValueError(
                f"trop de cases ({plan.total_bins:,}) : élargissez la case ou réduisez la plage".replace(",", " "))
        return plan

    @property
    def bin_width(self) -> float:
        return SWEEP_SAMPLE_RATE / self.fft_size

    @property
    def bins_per_segment(self) -> int:
        return self.fft_size // 4

    @property
    def steps(self) -> int:
        return sum((hi - lo) // TUNE_STEP_MHZ for lo, hi in self.ranges_mhz)

    @property
    def total_bins(self) -> int:
        return sum((hi - lo) * 1_000_000 // SEGMENT_HZ for lo, hi in self.ranges_mhz) * self.bins_per_segment

    @property
    def start_hz(self) -> int:
        """Fréquence d'en-tête qui marque le début d'un balayage (comme hackrf_sweep)."""
        return self.ranges_mhz[0][0] * 1_000_000

    def frequencies(self) -> np.ndarray:
        """Centre de chaque case (Hz), plages mises bout à bout dans l'ordre."""
        bw = self.bin_width
        parts = []
        for lo, hi in self.ranges_mhz:
            n = (hi - lo) * 1_000_000 // SEGMENT_HZ * self.bins_per_segment
            parts.append(lo * 1e6 + (np.arange(n) + 0.5) * bw)
        return np.concatenate(parts)

    def segment_index(self, low_hz: int) -> Optional[int]:
        """Position (en cases) de la tranche commençant à ``low_hz``, ou None hors plan."""
        offset = 0
        for lo, hi in self.ranges_mhz:
            lo_hz, hi_hz = lo * 1_000_000, hi * 1_000_000
            if lo_hz <= low_hz < hi_hz:
                seg = (low_hz - lo_hz) // SEGMENT_HZ
                return offset + seg * self.bins_per_segment
            offset += (hi_hz - lo_hz) // SEGMENT_HZ * self.bins_per_segment
        return None

    def near_step_start(self, freq_hz: float) -> bool:
        """Vrai si ``freq_hz`` tombe dans les premières cases d'un pas de 20 MHz.

        Essais sur H4M : des raies rares et parasites y apparaissent (début de bloc
        après un saut d'accord). On les signale au lieu de les masquer.
        """
        margin = max(50e3, 1.5 * self.bin_width)
        for lo, hi in self.ranges_mhz:
            lo_hz, hi_hz = lo * 1e6, hi * 1e6
            if lo_hz <= freq_hz < hi_hz:
                return (freq_hz - lo_hz) % (TUNE_STEP_MHZ * 1e6) < margin
        return False

    def observation_seconds(self) -> float:
        """Durée d'échantillons analysée par passage sur une tranche."""
        return analysis_frames(self.fft_size) * self.fft_size / SWEEP_SAMPLE_RATE


def analysis_frames(fft_size: int) -> int:
    """Nombre de FFT moyennées par bloc (1, comme hackrf_sweep)."""
    return max(1, min(ANALYSIS_SAMPLES, SAMPLES_PER_BLOCK) // fft_size)


def parse_header(block: np.ndarray) -> Optional[int]:
    """Fréquence de l'en-tête d'un bloc (uint8), ou None si l'en-tête est absent."""
    if block[0] != 0x7F or block[1] != 0x7F:
        return None
    return int(block[2:10].view("<u8")[0])


def make_block(freq_hz: int, iq: np.ndarray) -> np.ndarray:
    """Fabrique un bloc de sweep (pour la source simulée et les tests).

    ``iq`` (complexe, pleine échelle ±1) est placé à la fin du bloc.
    """
    block = np.zeros(BYTES_PER_BLOCK, dtype=np.uint8)
    block[0] = block[1] = 0x7F
    block[2:10] = np.frombuffer(np.uint64(freq_hz).astype("<u8").tobytes(), dtype=np.uint8)
    n = min(iq.size, SAMPLES_PER_BLOCK)
    inter = np.empty(2 * n, dtype=np.float32)
    inter[0::2] = iq[-n:].real
    inter[1::2] = iq[-n:].imag
    q = np.clip(np.round(inter * 128.0), -128, 127).astype(np.int8)
    block[BYTES_PER_BLOCK - 2 * n:] = q.view(np.uint8)
    return block


def block_powers(blocks: np.ndarray, fft_size: int, window: np.ndarray) -> np.ndarray:
    """Puissance (dB, convention hackrf_sweep) de chaque case FFT, non décalée.

    ``blocks`` : tableau (nb_blocs, 16384) d'octets. Renvoie (nb_blocs, fft_size).
    Plusieurs FFT successives prises en fin de bloc sont moyennées en puissance.
    """
    k = analysis_frames(fft_size)
    nbytes = 2 * k * fft_size
    raw = blocks[:, BYTES_PER_BLOCK - nbytes:].view(np.int8).astype(np.float32)
    raw *= 1.0 / 128.0
    iq = raw.view(np.complex64).reshape(blocks.shape[0], k, fft_size)
    spec = np.fft.fft(iq * window, axis=2)
    spec *= 1.0 / fft_size
    power = (spec.real ** 2 + spec.imag ** 2).mean(axis=1)
    return 10.0 * np.log10(power + 1e-20)


def segment_columns(fft_size: int) -> tuple[np.ndarray, np.ndarray]:
    """Indices FFT des deux tranches gardées : [f, f+5 MHz] et [f+10, f+15 MHz]."""
    q = fft_size // 4
    low = 1 + (fft_size * 5) // 8 + np.arange(q)
    high = 1 + fft_size // 8 + np.arange(q)
    return low, high


@dataclass
class SweepFrame:
    """Ce que l'interface récupère à chaque rafraîchissement."""

    live: np.ndarray                 # dernière valeur connue de chaque case
    new_sweeps: int                  # balayages complets depuis la lecture précédente
    peak: Optional[np.ndarray]       # maximum sur ces balayages (None si aucun)
    mean: Optional[np.ndarray]       # moyenne (en puissance) sur ces balayages
    sweeps_per_second: float = 0.0
    total_sweeps: int = 0


class SweepAssembler:
    """Reconstitue les balayages complets à partir des blocs reçus.

    Appelé depuis un fil de traitement ; ``take`` est appelé par l'interface.
    """

    def __init__(self, plan: SweepPlan, clock: Callable[[], float] = time.monotonic):
        self.plan = plan
        self.clock = clock
        self.freqs = plan.frequencies()
        n = self.freqs.size
        self._window = hann_window(plan.fft_size)
        self._cols_low, self._cols_high = segment_columns(plan.fft_size)
        self._current = np.full(n, np.nan, dtype=np.float32)
        self._live = np.full(n, np.nan, dtype=np.float32)
        self._acc_max: Optional[np.ndarray] = None
        self._acc_lin: Optional[np.ndarray] = None
        self._acc_n = 0
        self._started = False
        self._lock = threading.Lock()
        self.total_sweeps = 0
        self._rate_t0 = clock()
        self._rate_n0 = 0
        self._rate = 0.0
        self.on_segments: Optional[Callable[[float, int, np.ndarray, np.ndarray], None]] = None
        # Gain d'un LNA externe à retrancher, par case (None : niveaux bruts). Voir hw/external_lna.py.
        self.level_offset: Optional[np.ndarray] = None

    def set_level_offset(self, offset: Optional[np.ndarray]) -> None:
        """Écart (dB) retranché à chaque case dès réception ; ``None`` pour revenir aux niveaux bruts."""
        if offset is not None:
            offset = np.asarray(offset, dtype=np.float32)
            if offset.shape != self.freqs.shape:
                raise ValueError("écart de niveau : une valeur par case attendue")
        self.level_offset = offset

    # -- alimentation ----------------------------------------------------------
    def feed(self, data: np.ndarray, timestamp: Optional[float] = None) -> None:
        """Traite des octets reçus (un transfert USB = plusieurs blocs)."""
        nblocks = data.size // BYTES_PER_BLOCK
        if nblocks == 0:
            return
        blocks = data[: nblocks * BYTES_PER_BLOCK].reshape(nblocks, BYTES_PER_BLOCK)
        valid = (blocks[:, 0] == 0x7F) & (blocks[:, 1] == 0x7F)
        if not valid.any():
            return
        blocks = blocks[valid]
        freqs = blocks[:, 2:10].copy().view("<u8").ravel()
        powers = block_powers(blocks, self.plan.fft_size, self._window)
        lows = powers[:, self._cols_low]
        highs = powers[:, self._cols_high]
        seg = self.plan.bins_per_segment
        offset = self.level_offset
        with self._lock:
            for f, row_lo, row_hi in zip(freqs.tolist(), lows, highs):
                if f == self.plan.start_hz:
                    if self._started:
                        self._complete_sweep()
                    self._started = True
                if not self._started:
                    continue
                rows = []
                for base, row in ((f, row_lo), (f + 2 * SEGMENT_HZ, row_hi)):
                    i = self.plan.segment_index(base)
                    if i is not None:
                        if offset is not None:
                            row = row - offset[i:i + seg]
                        self._current[i:i + seg] = row
                        self._live[i:i + seg] = row
                    rows.append(row)
                row_lo, row_hi = rows
                if self.on_segments is not None:
                    self.on_segments(timestamp if timestamp is not None else time.time(), f, row_lo, row_hi)

    def _complete_sweep(self) -> None:
        sweep = self._current
        if np.isnan(sweep).any():  # balayage incomplet (blocs perdus) : trous comblés
            sweep = np.where(np.isnan(sweep), self._live, sweep)
        if self._acc_max is None:
            self._acc_max = sweep.copy()
            self._acc_lin = 10 ** (sweep / 10)
        else:
            np.maximum(self._acc_max, sweep, out=self._acc_max)
            self._acc_lin += 10 ** (sweep / 10)
        self._acc_n += 1
        self.total_sweeps += 1
        self._current = np.full_like(self._current, np.nan)

    # -- lecture ---------------------------------------------------------------
    @property
    def sweeps_per_second(self) -> float:
        now = self.clock()
        dt = now - self._rate_t0
        if dt >= 1.0:
            self._rate = (self.total_sweeps - self._rate_n0) / dt
            self._rate_t0, self._rate_n0 = now, self.total_sweeps
        return self._rate

    def take(self) -> SweepFrame:
        with self._lock:
            live = self._live.copy()
            n = self._acc_n
            peak = self._acc_max
            mean = None if self._acc_lin is None else 10 * np.log10(self._acc_lin / max(n, 1))
            self._acc_max = self._acc_lin = None
            self._acc_n = 0
            total = self.total_sweeps
        return SweepFrame(live=live, new_sweeps=n, peak=peak,
                          mean=None if mean is None else mean.astype(np.float32),
                          sweeps_per_second=self.sweeps_per_second, total_sweeps=total)


def burst_intercept_probability(burst_s: float, sweep_s: float, observation_s: float) -> float:
    """Probabilité de voir une salve isolée de durée ``burst_s`` à un balayage donné.

    Une tranche est observée pendant ``observation_s`` toutes les ``sweep_s``
    secondes ; la salve est vue si elle chevauche cette fenêtre, ce qui arrive
    avec une probabilité ``(burst + observation) / sweep`` (plafonnée à 1),
    l'instant de la salve étant supposé quelconque.
    """
    if sweep_s <= 0:
        return 1.0
    return float(min(1.0, (burst_s + observation_s) / sweep_s))


def repeated_intercept_probability(p_single: float, repetitions: int) -> float:
    """Probabilité de voir au moins une fois une salve répétée ``repetitions`` fois."""
    return float(1.0 - (1.0 - p_single) ** max(0, repetitions))
