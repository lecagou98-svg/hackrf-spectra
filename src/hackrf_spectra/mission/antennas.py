"""Profils d'antenne : gain de chaque antenne par bande, pour comparer des relevés faits avec des antennes différentes.

Un même émetteur ne donne pas le même niveau avec la télescopique et avec l'antenne
GSM/3G/4G : l'écart peut dépasser 10 dB selon la bande. Sans correction, une référence
faite avec une antenne et un contrôle fait avec une autre (même mission, ou contrôle
précédent chez le client) fait apparaître de faux « nouveaux » signaux, ou en masque.

Un profil donne, pour une antenne, un gain par bande de fréquences (en dB). Le logiciel
n'utilise que la **différence** entre deux profils : peu importe la convention choisie
(dBi du constructeur, ou gain relatif à une antenne de référence qui vaut 0 dB), pourvu
que tous les profils utilisent la même. Hors des bandes d'un profil, le gain est inconnu
et rien n'est corrigé (le logiciel le signale).

Deux façons de remplir un profil :

- à la main, d'après la fiche du constructeur (« 2400–2500 MHz : 3 dB ») ;
- par **étalonnage** : deux relevés faits l'un après l'autre, au même endroit, avec les
  mêmes réglages, l'un avec l'antenne de référence, l'autre avec l'antenne à étalonner.
  Pour chaque bande de 100 MHz, l'écart médian des cases nettement au-dessus du bruit
  dans les deux relevés (émetteurs stables : FM, TV, relais GSM, box) donne le gain
  relatif. Précision attendue : quelques dB (réflexions, émetteurs qui varient).

Les profils sont rangés dans ``profils-antennes.json`` (sur la clé en mode portable).
Chaque relevé garde une copie du profil utilisé : la correction reste possible même si le
profil est modifié ou supprimé ensuite.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional, Sequence

import numpy as np

STORE_NAME = "profils-antennes.json"
STORE_FORMAT = "hackrf-spectra-antennes"
CALIBRATION_BAND_HZ = 100e6
CALIBRATION_MIN_SNR_DB = 10.0
CALIBRATION_MIN_BINS = 3
MAX_GAIN_DB = 60.0


@dataclass
class GainBand:
    min_hz: float
    max_hz: float
    gain_db: float

    def to_json(self) -> dict:
        return {"minHz": round(self.min_hz), "maxHz": round(self.max_hz), "gainDb": round(float(self.gain_db), 1)}

    @classmethod
    def from_json(cls, d: dict) -> "GainBand":
        return cls(float(d["minHz"]), float(d["maxHz"]), float(d["gainDb"]))


@dataclass
class AntennaProfile:
    """Gain d'une antenne par bande. ``name`` est le nom choisi dans la liste « Antenne »."""

    name: str
    bands: list[GainBand] = field(default_factory=list)
    note: str = ""

    def gain_at(self, freq_hz: float) -> Optional[float]:
        """Gain à ``freq_hz`` (bande la plus étroite qui la contient), None si inconnu."""
        best = None
        for b in self.bands:
            if b.min_hz <= freq_hz <= b.max_hz and (best is None or b.max_hz - b.min_hz < best.max_hz - best.min_hz):
                best = b
        return None if best is None else float(best.gain_db)

    def gains(self, freqs_hz: np.ndarray) -> np.ndarray:
        """Gain de chaque fréquence (NaN si inconnu)."""
        out = np.full(np.shape(freqs_hz), np.nan)
        # Les bandes larges d'abord : les plus étroites, écrites ensuite, l'emportent.
        for b in sorted(self.bands, key=lambda b: b.min_hz - b.max_hz):
            out[(freqs_hz >= b.min_hz) & (freqs_hz <= b.max_hz)] = b.gain_db
        return out

    def describe(self) -> str:
        if not self.bands:
            return "aucune bande renseignée"
        return " ; ".join(_fr(f"{b.min_hz / 1e6:.0f}–{b.max_hz / 1e6:.0f} MHz : {b.gain_db:+.1f} dB")
                          for b in sorted(self.bands, key=lambda b: b.min_hz))

    def to_json(self) -> dict:
        d = {"nom": self.name, "bandes": [b.to_json() for b in sorted(self.bands, key=lambda b: b.min_hz)]}
        if self.note:
            d["note"] = self.note
        return d

    @classmethod
    def from_json(cls, d: dict) -> "AntennaProfile":
        return cls(str(d.get("nom", "")), [GainBand.from_json(b) for b in d.get("bandes", [])], str(d.get("note", "")))


def _fr(text: str) -> str:
    return text.replace(".", ",")


def parse_bands(text: str) -> list[GainBand]:
    """Lit des bandes tapées à la main, une par ligne : « 2400-2500 3 » ou « 2400–2500 MHz : 3,5 dB ».

    Lève ValueError avec le numéro de la ligne fautive.
    """
    import re

    bands = []
    for k, line in enumerate(text.splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        nums = re.findall(r"[-+]?\d+(?:[.,]\d+)?", line.replace("–", " ").replace("—", " "))
        # « 2400-2500 » : le tiret fait lire « -2500 » ; on reprend la valeur absolue des deux bornes.
        if len(nums) != 3:
            raise ValueError(f"ligne {k} : il faut « début fin gain », par exemple « 2400-2500 3 »")
        lo, hi, gain = (float(n.replace(",", ".")) for n in nums)
        lo, hi = abs(lo), abs(hi)
        if hi <= lo or hi > 100_000:
            raise ValueError(f"ligne {k} : bande {lo:g}–{hi:g} MHz invalide")
        if abs(gain) > MAX_GAIN_DB:
            raise ValueError(f"ligne {k} : gain {gain:g} dB invraisemblable")
        bands.append(GainBand(lo * 1e6, hi * 1e6, gain))
    return bands


def bands_text(profile: AntennaProfile) -> str:
    """Texte modifiable des bandes (une par ligne), relu par ``parse_bands``."""
    return "\n".join(_fr(f"{b.min_hz / 1e6:g}-{b.max_hz / 1e6:g} {b.gain_db:g}")
                     for b in sorted(profile.bands, key=lambda b: b.min_hz))


class AntennaStore:
    """Profils d'antenne enregistrés (fichier JSON)."""

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.profiles: list[AntennaProfile] = []
        self.load()

    def load(self) -> None:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            self.profiles = []
            return
        if not isinstance(data, dict) or data.get("format") != STORE_FORMAT:
            self.profiles = []
            return
        self.profiles = [AntennaProfile.from_json(p) for p in data.get("profils", []) if isinstance(p, dict)]

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        data = {"format": STORE_FORMAT, "version": 1, "profils": [p.to_json() for p in self.profiles]}
        tmp = self.path.with_name(self.path.name + ".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        os.replace(tmp, self.path)

    def get(self, name: str) -> Optional[AntennaProfile]:
        key = name.strip().lower()
        return next((p for p in self.profiles if p.name.strip().lower() == key), None)

    def put(self, profile: AntennaProfile) -> None:
        key = profile.name.strip().lower()
        self.profiles = [p for p in self.profiles if p.name.strip().lower() != key] + [profile]
        self.profiles.sort(key=lambda p: p.name.lower())
        self.save()

    def remove(self, name: str) -> None:
        key = name.strip().lower()
        self.profiles = [p for p in self.profiles if p.name.strip().lower() != key]
        self.save()


# -- correction ---------------------------------------------------------------------------------
@dataclass
class Correction:
    """Écart à ajouter aux niveaux d'un relevé fait avec l'antenne A pour les ramener à l'antenne B."""

    offsets_db: np.ndarray        # par case (0 là où rien n'est corrigé)
    corrected: np.ndarray         # booléen par case
    note: str                     # texte pour l'utilisateur ("" si mêmes antennes)


def antenna_correction(freqs_hz: np.ndarray, from_name: str, from_profile: Optional[AntennaProfile],
                       to_name: str, to_profile: Optional[AntennaProfile]) -> Correction:
    """Correction des niveaux mesurés avec ``from`` pour les comparer à ceux mesurés avec ``to``.

    Niveau avec B ≈ niveau avec A − gain(A) + gain(B). Mêmes antennes (même nom) : rien à corriger.
    """
    freqs_hz = np.asarray(freqs_hz, dtype=np.float64)
    zeros = np.zeros(freqs_hz.shape)
    if not from_name.strip() or from_name.strip().lower() == to_name.strip().lower():
        return Correction(zeros, np.zeros(freqs_hz.shape, bool), "")
    if from_profile is None or to_profile is None:
        missing = [n for n, p in ((from_name, from_profile), (to_name, to_profile)) if p is None]
        return Correction(zeros, np.zeros(freqs_hz.shape, bool),
                          f"Antennes différentes ({from_name} / {to_name}) et pas de profil pour "
                          f"{' ni '.join(missing)} : niveaux non corrigés, comparaison faussée.")
    diff = to_profile.gains(freqs_hz) - from_profile.gains(freqs_hz)
    ok = np.isfinite(diff)
    offsets = np.where(ok, diff, 0.0)
    if ok.all():
        note = f"Niveaux corrigés de l'écart de gain entre « {from_name} » et « {to_name} »."
    elif ok.any():
        note = (f"Niveaux corrigés de l'écart de gain entre « {from_name} » et « {to_name} » sur "
                f"{100 * ok.mean():.0f} % de la plage ; ailleurs, profil incomplet : non corrigé.")
    else:
        note = (f"Antennes différentes ({from_name} / {to_name}) : les profils ne couvrent pas cette plage, "
                "niveaux non corrigés.")
    return Correction(offsets, ok, note)


def survey_profile(survey) -> Optional[AntennaProfile]:
    """Profil d'antenne enregistré avec un relevé (copie gardée dans ``mission.json``)."""
    data = getattr(survey, "profilAntenne", None)
    return AntennaProfile.from_json(data) if isinstance(data, dict) else None


# -- étalonnage ---------------------------------------------------------------------------------
@dataclass
class CalibrationBand:
    min_hz: float
    max_hz: float
    gain_db: float
    bins: int
    spread_db: float              # écart interquartile des différences (dispersion)


def _noise_floor(freqs: np.ndarray, levels: np.ndarray, band_hz: float) -> np.ndarray:
    """Plancher de bruit par case : médiane des niveaux de sa bande."""
    floor = np.empty(levels.shape)
    idx = np.floor(freqs / band_hz).astype(np.int64)
    for k in np.unique(idx):
        sel = idx == k
        floor[sel] = np.median(levels[sel])
    return floor


def calibrate(ref_freqs: np.ndarray, ref_db: np.ndarray, other_freqs: np.ndarray, other_db: np.ndarray,
              ref_gain: Callable[[float], Optional[float]] = lambda f: 0.0,
              band_hz: float = CALIBRATION_BAND_HZ, min_snr_db: float = CALIBRATION_MIN_SNR_DB,
              min_bins: int = CALIBRATION_MIN_BINS) -> list[CalibrationBand]:
    """Gain par bande de l'antenne « other » d'après deux relevés (crêtes) faits au même endroit.

    Seules les cases à au moins ``min_snr_db`` au-dessus du plancher de bruit dans les DEUX
    relevés comptent ; une bande en garde au moins ``min_bins``. Le gain de la bande est celui
    de l'antenne de référence (``ref_gain``, 0 dB par défaut) plus l'écart médian.
    """
    ref_freqs, other_freqs = np.asarray(ref_freqs, float), np.asarray(other_freqs, float)
    ref_db, other_db = np.asarray(ref_db, float), np.asarray(other_db, float)
    if ref_freqs.size == 0 or other_freqs.size == 0:
        return []
    # Mêmes cases attendues (mêmes réglages) ; sinon on ramène l'autre relevé sur les cases de la référence.
    if other_freqs.shape == ref_freqs.shape and np.allclose(other_freqs, ref_freqs):
        o_db = other_db
    else:
        lo, hi = max(ref_freqs[0], other_freqs[0]), min(ref_freqs[-1], other_freqs[-1])
        keep = (ref_freqs >= lo) & (ref_freqs <= hi)
        ref_freqs, ref_db = ref_freqs[keep], ref_db[keep]
        if ref_freqs.size == 0:
            return []
        o_db = np.interp(ref_freqs, other_freqs, other_db)
    r_floor = _noise_floor(ref_freqs, ref_db, band_hz)
    o_floor = _noise_floor(ref_freqs, o_db, band_hz)
    strong = (ref_db >= r_floor + min_snr_db) & (o_db >= o_floor + min_snr_db)
    out = []
    idx = np.floor(ref_freqs / band_hz).astype(np.int64)
    for k in np.unique(idx):
        sel = (idx == k) & strong
        n = int(sel.sum())
        if n < min_bins:
            continue
        lo, hi = k * band_hz, (k + 1) * band_hz
        base = ref_gain((lo + hi) / 2)
        if base is None:
            continue
        diffs = o_db[sel] - ref_db[sel]
        q1, q3 = np.percentile(diffs, [25, 75])
        out.append(CalibrationBand(lo, hi, round(float(base + np.median(diffs)), 1), n, round(float(q3 - q1), 1)))
    return out


def merge_bands(existing: Sequence[GainBand], new: Sequence[CalibrationBand]) -> list[GainBand]:
    """Ajoute les bandes étalonnées à un profil : une bande étalonnée remplace une bande identique."""
    keys = {(round(b.min_hz), round(b.max_hz)) for b in new}
    kept = [b for b in existing if (round(b.min_hz), round(b.max_hz)) not in keys]
    return sorted(kept + [GainBand(b.min_hz, b.max_hz, b.gain_db) for b in new], key=lambda b: b.min_hz)
