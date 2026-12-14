"""Statut d'un signal : liste blanche, puis comparaison avec un relevé de référence.

La méthode OSE fait une empreinte de référence par pièce, note les émetteurs
légitimes, puis compare chaque balayage à cette empreinte : ce qui dépasse la
référence d'une marge donnée est un « nouvel » émetteur, à examiner.

Statuts (ceux du format d'échange avec Intelliris) :

- ``LEGITIME`` : le signal est dans la liste blanche (identifié) ;
- ``SUSPECT`` : absent de la référence, ou nettement plus fort qu'elle ;
- ``INCONNU`` : non identifié, mais déjà présent dans la référence (ou pas de référence).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, Sequence

import numpy as np

LEGITIME = "LEGITIME"
SUSPECT = "SUSPECT"
INCONNU = "INCONNU"
STATUS_LABELS = {LEGITIME: "Légitime", SUSPECT: "NOUVEAU / suspect", INCONNU: "Non identifié"}

DEFAULT_MARGIN_DB = 6.0
MIN_TOLERANCE_HZ = 50e3


@dataclass
class WhitelistEntry:
    """Émetteur légitime : fréquence, tolérance (± Hz) et libellé (« Box Wi-Fi du client »)."""

    freq_hz: float
    tolerance_hz: float
    label: str

    def matches(self, freq_hz: float) -> bool:
        return abs(freq_hz - self.freq_hz) <= self.tolerance_hz

    def to_json(self) -> dict:
        return {"frequenceHz": round(self.freq_hz), "toleranceHz": round(self.tolerance_hz), "libelle": self.label}

    @classmethod
    def from_json(cls, d: dict) -> "WhitelistEntry":
        return cls(float(d["frequenceHz"]), float(d.get("toleranceHz", MIN_TOLERANCE_HZ)), str(d.get("libelle", "")))


def whitelist_tolerance(width_hz: float, bin_width_hz: float = 0.0) -> float:
    """Tolérance proposée pour un signal détecté : la moitié de sa largeur, au moins 50 kHz."""
    return float(max(MIN_TOLERANCE_HZ, width_hz / 2, 2 * bin_width_hz))


def reference_level(ref_freqs: np.ndarray, ref_db: np.ndarray, freq_hz: float, half_width_hz: float) -> Optional[float]:
    """Niveau maximal de la référence autour de ``freq_hz`` (None si la référence ne couvre pas cette fréquence)."""
    if ref_freqs is None or ref_freqs.size == 0:
        return None
    step = float(np.median(np.diff(ref_freqs))) if ref_freqs.size > 1 else 0.0
    half = max(half_width_hz, step)
    i0 = int(np.searchsorted(ref_freqs, freq_hz - half, side="left"))
    i1 = int(np.searchsorted(ref_freqs, freq_hz + half, side="right"))
    if i1 <= i0:
        return None
    # Hors de la plage couverte (ou dans un trou de plus de deux cases) : pas de comparaison possible.
    if freq_hz < ref_freqs[0] - step or freq_hz > ref_freqs[-1] + step:
        return None
    return float(np.max(ref_db[i0:i1]))


def classify(freq_hz: float, level_db: float, width_hz: float, whitelist: Sequence[WhitelistEntry],
             ref_freqs: Optional[np.ndarray] = None, ref_db: Optional[np.ndarray] = None,
             margin_db: float = DEFAULT_MARGIN_DB) -> tuple[str, str]:
    """Statut et commentaire d'un signal (fréquence de son maximum, niveau, largeur)."""
    for e in whitelist:
        if e.matches(freq_hz):
            return LEGITIME, e.label or "liste blanche"
    if ref_freqs is None or ref_db is None:
        return INCONNU, ""
    ref = reference_level(ref_freqs, ref_db, freq_hz, max(width_hz / 2, MIN_TOLERANCE_HZ))
    if ref is None:
        return INCONNU, "hors de la plage de la référence"
    diff = level_db - ref
    if diff >= margin_db:
        return SUSPECT, f"nouveau : +{diff:.1f} dB par rapport à la référence".replace(".", ",")
    return INCONNU, "déjà présent dans la référence"
