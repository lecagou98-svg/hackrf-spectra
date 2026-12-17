"""Test d'antennes : quelles bandes chaque antenne reçoit bien, d'après les émetteurs ambiants.

Ce que le HackRF seul peut mesurer honnêtement
----------------------------------------------
Mesurer l'adaptation d'une antenne (ROS, S11) demande un pont de mesure et une source de
bruit qui fait rayonner l'antenne sur toute la plage : hors bandes libres, donc exclu ici.
Le module mesure autre chose, en **réception seule** : le niveau que chaque antenne apporte
sur les émetteurs qui sont de toute façon présents partout (radio FM, DAB+, TNT, relais
4G/5G, DECT, Wi-Fi). Pour chaque bande, on compare :

- l'antenne testée au **témoin** « sans antenne » (connecteur nu ou bouchon 50 Ω) : le
  HackRF capte déjà un peu sans antenne ; ce qui compte, c'est ce que l'antenne ajoute ;
- les antennes testées entre elles (même endroit, mêmes gains, l'une après l'autre).

Le résultat dit où une antenne **reçoit** bien. Ce n'est pas une mesure de gain absolu :
l'écart dépend des émetteurs présents et des réflexions (quelques dB de précision). Une bande
sans émetteur ambiant visible ne permet pas de conclure : elle est marquée comme telle.

Les niveaux sont ceux du balayage (échelle hackrf_sweep, en dB), comparables seulement à
gains identiques : chaque mesure garde ses gains et le logiciel refuse de comparer sinon.
"""

from __future__ import annotations

import datetime as _dt
from dataclasses import dataclass, field
from typing import Optional, Sequence

import numpy as np

from .bandplan import Band, FRENCH_BANDS

WITNESS_NAME = "Sans antenne (témoin)"

# Bandes où un émetteur fixe émet en permanence presque partout en France (radiodiffusion,
# voies descendantes des relais, DECT et Wi-Fi des bâtiments). Les voies montantes et l'ISM
# 433/868 n'émettent que de temps en temps : inutilisables pour juger une antenne.
_AMBIENT_NAMES = (
    "Radio FM", "TNT", "LTE 700 descendant (B28)", "LTE 800 descendant (B20)", "GSM 900 descendant",
    "DCS 1800 / LTE 1800 descendant", "DECT", "UMTS / LTE 2100 descendant", "ISM 2,4 GHz (Wi-Fi, Bluetooth)",
    "LTE 2600 descendant (B7)", "5G 3,5 GHz (n78)", "Wi-Fi 5 GHz (bas)", "Wi-Fi 5 GHz (haut)",
)
DAB = Band(174.0, 240.0, "DAB+ (bande III)", "radio numérique, multiplex de 1,5 MHz")


def _ambient_bands() -> tuple[Band, ...]:
    by_name = {b.name: b for b in FRENCH_BANDS}
    bands = [by_name[n] for n in _AMBIENT_NAMES] + [DAB]
    return tuple(sorted(bands, key=lambda b: b.low_mhz))


AMBIENT_BANDS: tuple[Band, ...] = _ambient_bands()

# Seuils de classement (dB)
VISIBLE_SNR_DB = 6.0      # un émetteur ambiant est « visible » à 6 dB au-dessus du bruit
GOOD_SNR_DB = 10.0
GOOD_REL_DB = -6.0        # « bonne » : à moins de 6 dB de la meilleure antenne testée
FAIR_REL_DB = -15.0
MIN_GAIN_OVER_WITNESS_DB = 3.0
LEVEL_PERCENTILE = 90.0
FLOOR_PERCENTILE = 20.0
FLOOR_MARGIN_MHZ = 50.0
MIN_BINS = 3

GOOD, FAIR, POOR, NO_GAIN, UNKNOWN, NOT_MEASURED = (
    "Bonne", "Moyenne", "Faible", "Aucun apport", "Pas d'émetteur ambiant", "Hors plage")


@dataclass
class Measurement:
    """Balayage maintenu pendant quelques dizaines de secondes avec une antenne."""

    antenna: str
    freqs_hz: np.ndarray
    max_db: np.ndarray
    mean_db: np.ndarray
    sweeps: int
    gains: dict = field(default_factory=dict)
    started: str = ""
    duration_s: float = 0.0

    @property
    def is_witness(self) -> bool:
        return self.antenna.strip().lower() == WITNESS_NAME.lower()


class Accumulator:
    """Maintien du maximum et moyenne (en puissance) des balayages reçus pendant une mesure."""

    def __init__(self, antenna: str, gains: dict, duration_s: float, now: float):
        self.antenna = antenna
        self.gains = dict(gains)
        self.duration_s = float(duration_s)
        self.t0 = now
        self.started = _dt.datetime.now().astimezone().isoformat(timespec="seconds")
        self.freqs: Optional[np.ndarray] = None
        self.max_db: Optional[np.ndarray] = None
        self._sum_lin: Optional[np.ndarray] = None
        self.sweeps = 0

    def feed(self, freqs: np.ndarray, peak_db: np.ndarray, mean_db: Optional[np.ndarray], sweeps: int = 1) -> None:
        """Ajoute un lot de balayages. Lève ValueError si la plage a changé pendant la mesure."""
        freqs = np.asarray(freqs, dtype=np.float64)
        peak = np.asarray(peak_db, dtype=np.float64)
        mean = peak if mean_db is None else np.asarray(mean_db, dtype=np.float64)
        if self.freqs is None:
            self.freqs = freqs.copy()
            self.max_db = np.full(freqs.shape, -np.inf)
            self._sum_lin = np.zeros(freqs.shape)
        elif freqs.shape != self.freqs.shape or not np.allclose(freqs[[0, -1]], self.freqs[[0, -1]]):
            raise ValueError("la plage du balayage a changé pendant la mesure")
        self.max_db = np.fmax(self.max_db, np.nan_to_num(peak, nan=-np.inf))
        self._sum_lin += np.nan_to_num(10 ** (mean / 10), nan=0.0) * max(1, sweeps)
        self.sweeps += max(1, sweeps)

    def progress(self, now: float) -> float:
        return min(1.0, (now - self.t0) / self.duration_s) if self.duration_s > 0 else 1.0

    def done(self, now: float, min_sweeps: int = 3) -> bool:
        return self.sweeps >= min_sweeps and now - self.t0 >= self.duration_s

    def result(self, now: float) -> Measurement:
        if self.freqs is None or self.sweeps == 0:
            raise ValueError("aucun balayage reçu : lancez le balayage (bouton Démarrer)")
        mean = 10 * np.log10(np.maximum(self._sum_lin / self.sweeps, 1e-30))
        mx = np.where(np.isfinite(self.max_db), self.max_db, np.nan)
        return Measurement(self.antenna, self.freqs, mx, mean, self.sweeps, self.gains, self.started,
                           round(now - self.t0, 1))


# -- analyse par bande ------------------------------------------------------------------------
@dataclass
class BandLevel:
    level_db: float          # 90e centile du maximum maintenu dans la bande
    floor_db: float          # plancher de bruit estimé autour de la bande
    bins: int

    @property
    def snr_db(self) -> float:
        return self.level_db - self.floor_db


def band_level(m: Measurement, band: Band) -> Optional[BandLevel]:
    """Niveau d'une bande pour une mesure ; None si la plage balayée ne la couvre pas."""
    f = m.freqs_hz / 1e6
    sel = (f >= band.low_mhz) & (f <= band.high_mhz) & np.isfinite(m.max_db)
    n = int(sel.sum())
    if n < MIN_BINS:
        return None
    level = float(np.percentile(m.max_db[sel], LEVEL_PERCENTILE))
    # Plancher : bas de la bande, ou des 50 MHz autour s'ils sont plus calmes (bande FM pleine en ville).
    around = ((f >= band.low_mhz - FLOOR_MARGIN_MHZ) & (f <= band.high_mhz + FLOOR_MARGIN_MHZ)
              & np.isfinite(m.max_db))
    floor = min(float(np.percentile(m.max_db[sel], FLOOR_PERCENTILE)),
                float(np.percentile(m.max_db[around], FLOOR_PERCENTILE)))
    return BandLevel(round(level, 1), round(floor, 1), n)


@dataclass
class Cell:
    """Résultat d'une antenne dans une bande."""

    verdict: str
    level: Optional[BandLevel] = None
    over_witness_db: Optional[float] = None   # apport par rapport au témoin
    vs_best_db: Optional[float] = None        # écart à la meilleure antenne testée (≤ 0)


@dataclass
class Result:
    bands: tuple[Band, ...]
    antennas: list[str]                       # antennes testées (sans le témoin)
    cells: dict[tuple[str, str], Cell]        # (antenne, nom de bande) -> case
    witness: Optional[str]
    warnings: list[str]

    def cell(self, antenna: str, band: Band) -> Cell:
        return self.cells[(antenna, band.name)]

    def covered(self, antenna: str, verdicts=(GOOD,)) -> list[Band]:
        return [b for b in self.bands if self.cell(antenna, b).verdict in verdicts]

    def summary(self, antenna: str) -> str:
        good = self.covered(antenna)
        fair = self.covered(antenna, (FAIR,))
        poor = self.covered(antenna, (POOR, NO_GAIN))
        parts = []
        if good:
            lo, hi = min(b.low_mhz for b in good), max(b.high_mhz for b in good)
            parts.append(f"reçoit bien de {_mhz(lo)} à {_mhz(hi)} ({', '.join(_short(b) for b in good)})")
        if fair:
            parts.append("moyen : " + ", ".join(_short(b) for b in fair))
        if poor:
            parts.append("faible : " + ", ".join(_short(b) for b in poor))
        return f"{antenna} : " + ("; ".join(parts) if parts else "aucune bande exploitable")


def _mhz(x: float) -> str:
    return (f"{x / 1000:.2f} GHz" if x >= 1000 else f"{x:.0f} MHz").replace(".", ",").replace(",00 GHz", " GHz")


def _short(b: Band) -> str:
    return b.name.split(" (")[0] if not b.name.startswith("ISM") else "Wi-Fi 2,4 GHz"


def same_gains(measures: Sequence[Measurement]) -> bool:
    return len({tuple(sorted(m.gains.items())) for m in measures}) <= 1


def analyse(measures: Sequence[Measurement], bands: Sequence[Band] = AMBIENT_BANDS) -> Result:
    """Classe chaque antenne dans chaque bande. La dernière mesure d'une même antenne compte."""
    latest: dict[str, Measurement] = {}
    for m in measures:
        latest[m.antenna] = m
    warnings = []
    if not same_gains(list(latest.values())):
        warnings.append("Les mesures n'ont pas toutes les mêmes gains : comparaison faussée. "
                        "Refaites-les avec les mêmes réglages (ampli coupé conseillé).")
    witness = next((m for m in latest.values() if m.is_witness), None)
    tested = [m for m in latest.values() if not m.is_witness]
    if witness is None and tested:
        warnings.append("Pas de mesure témoin « sans antenne » : l'apport de chaque antenne par rapport "
                        "au HackRF nu n'est pas connu.")
    cells: dict[tuple[str, str], Cell] = {}
    for band in bands:
        levels = {m.antenna: band_level(m, band) for m in tested}
        w = band_level(witness, band) if witness is not None else None
        present = [lv for lv in levels.values() if lv is not None]
        best = max((lv.level_db for lv in present), default=None)
        visible = any(lv.snr_db >= VISIBLE_SNR_DB for lv in present)
        for m in tested:
            lv = levels[m.antenna]
            if lv is None:
                cells[(m.antenna, band.name)] = Cell(NOT_MEASURED)
                continue
            over = None if w is None else round(lv.level_db - w.level_db, 1)
            rel = round(lv.level_db - best, 1)
            if not visible:
                verdict = UNKNOWN
            elif over is not None and over < MIN_GAIN_OVER_WITNESS_DB:
                verdict = NO_GAIN
            elif lv.snr_db >= GOOD_SNR_DB and rel >= GOOD_REL_DB:
                verdict = GOOD
            elif lv.snr_db >= VISIBLE_SNR_DB and rel >= FAIR_REL_DB:
                verdict = FAIR
            else:
                verdict = POOR
            cells[(m.antenna, band.name)] = Cell(verdict, lv, over, rel)
    return Result(tuple(bands), [m.antenna for m in tested], cells,
                  witness.antenna if witness is not None else None, warnings)


def relative_gains(reference: Measurement, other: Measurement, bands: Sequence[Band] = AMBIENT_BANDS,
                   min_snr_db: float = GOOD_SNR_DB) -> list[tuple[Band, float, int]]:
    """Gain de ``other`` par rapport à ``reference`` dans chaque bande ambiante exploitable.

    Médiane des écarts sur les cases nettement au-dessus du bruit avec la référence ; la bande
    n'est gardée que si l'autre antenne y voit aussi les émetteurs (sinon l'écart n'est qu'une
    borne). Pour remplir un profil d'antenne (menu Matériel > Profils d'antenne).
    """
    if reference.freqs_hz.shape != other.freqs_hz.shape or not np.allclose(reference.freqs_hz, other.freqs_hz):
        raise ValueError("les deux mesures n'ont pas la même plage : refaites-les avec le même balayage")
    out = []
    f = reference.freqs_hz / 1e6
    for band in bands:
        r, o = band_level(reference, band), band_level(other, band)
        if r is None or o is None or r.snr_db < min_snr_db or o.snr_db < VISIBLE_SNR_DB:
            continue
        sel = (f >= band.low_mhz) & (f <= band.high_mhz) & (reference.max_db >= r.floor_db + min_snr_db)
        sel &= np.isfinite(other.max_db)
        n = int(sel.sum())
        if n < MIN_BINS:
            continue
        out.append((band, round(float(np.median(other.max_db[sel] - reference.max_db[sel])), 1), n))
    return out


def smoothed(m: Measurement, step_mhz: float = 10.0) -> tuple[np.ndarray, np.ndarray]:
    """Courbe lissée pour l'affichage : 90e centile du maximum par tranche de ``step_mhz``."""
    f = m.freqs_hz / 1e6
    idx = np.floor(f / step_mhz).astype(np.int64)
    xs, ys = [], []
    for k in np.unique(idx):
        sel = (idx == k) & np.isfinite(m.max_db)
        if sel.sum():
            xs.append((k + 0.5) * step_mhz)
            ys.append(float(np.percentile(m.max_db[sel], LEVEL_PERCENTILE)))
    return np.asarray(xs), np.asarray(ys)
