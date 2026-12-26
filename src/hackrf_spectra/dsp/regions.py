"""Région du monde : plan de bandes, plans de balayage et signatures utilisés par le logiciel.

La région change ce que le logiciel **dit** d'un signal (nom de bande, voie montante, ressemblance)
et les fenêtres des plans automatiques. Elle ne change ni la réception, ni les niveaux, ni la
comparaison à une référence.

Émission : les bandes libres, puissances et durées du menu « Stimulation » viennent des décisions
de l'Arcep. Elles ne valent qu'en France : dans toute autre région, ``tx_problem`` donne la raison
du refus et les modules d'émission (HackRF, Flipper, balise) refusent d'émettre.

Il n'existe pas de plan « Asie » : chaque pays a le sien. Données et sources : ``region_data.py``
et docs/regions.md.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from functools import cached_property
from typing import Optional

from .bandplan import (COMPLEMENT_BANDS, FRENCH_BANDS, PRESETS, SCAN_PLANS, Band, PlanWindow, Preset, ScanPlan,
                       plan_windows)
from .signatures import SIGNATURES, Signature
from .uplink import UPLINK_BANDS, UplinkBand

DEFAULT_KEY = "FR"
MERGE_GAP_MHZ = 4.0   # voies montantes plus proches que cela : balayées par les mêmes fenêtres

# Une ligne de plan : (nom, début, fin, nombre de fenêtres de 20 MHz ; None = d'un bloc).
PlanBand = tuple[str, float, float, Optional[int]]


def tiled(name: str, low_mhz: float, high_mhz: float) -> PlanBand:
    """Bande couverte par le nombre de fenêtres de 20 MHz qu'il faut."""
    lo = math.floor(low_mhz)
    return name, lo, high_mhz, max(1, math.ceil((high_mhz - lo) / 20))


def uplink_plan(bands: tuple[UplinkBand, ...]) -> tuple[PlanBand, ...]:
    """Fenêtres couvrant les voies montantes, en regroupant celles qui se touchent."""
    groups: list[list[UplinkBand]] = []
    for b in sorted(bands, key=lambda x: x.low_mhz):
        if groups and b.low_mhz - max(x.high_mhz for x in groups[-1]) <= MERGE_GAP_MHZ:
            groups[-1].append(b)
        else:
            groups.append([b])
    return tuple(tiled(" + ".join(b.name for b in g), g[0].low_mhz, max(b.high_mhz for b in g)) for g in groups)


@dataclass(frozen=True)
class Region:
    key: str
    name: str
    group: str                          # titre de rubrique dans le menu
    bands: tuple[Band, ...]
    uplinks: tuple[UplinkBand, ...]
    signatures: tuple[Signature, ...]
    ambient: tuple[str, ...]            # noms des bandes où un émetteur fixe est présent en permanence
    presets: tuple[Preset, ...]
    note: str                           # limites à connaître avant de s'y fier
    base_plan: tuple[PlanBand, ...] = ()
    complement: tuple[PlanBand, ...] = ()
    tx_allowed: bool = False

    @cached_property
    def scan_plans(self) -> tuple[ScanPlan, ...]:
        """Trois plans, toujours sous les mêmes clés (T6, 4G5G, MONTANT) : la surveillance s'en sert."""
        if self.key == DEFAULT_KEY:
            return SCAN_PLANS
        base = tuple(plan_windows(self.base_plan))
        comp = tuple(plan_windows(self.complement))
        up = tuple(plan_windows(uplink_plan(self.uplinks)))
        return (ScanPlan("T6", f"Base T6 adaptée, {self.name} ({len(base)} fenêtres)", "de base", base),
                ScanPlan("4G5G", f"Complément 4G/5G et Wi-Fi 5 GHz, {self.name} ({len(comp)} fenêtres)", "4G/5G", comp),
                ScanPlan("MONTANT", f"Voies montantes, {self.name} ({len(up)} fenêtres)", "montantes", up))

    def plan(self, key: str) -> ScanPlan:
        return next(p for p in self.scan_plans if p.key == key)

    @cached_property
    def ambient_bands(self) -> tuple[Band, ...]:
        by_name = {b.name: b for b in self.bands}
        return tuple(sorted((by_name[n] for n in self.ambient), key=lambda b: b.low_mhz))

    def bands_at(self, mhz: float) -> list[Band]:
        """Bandes contenant ``mhz``, de la plus étroite à la plus large."""
        return sorted((b for b in self.bands if b.contains(mhz)), key=lambda b: b.width_mhz)

    def band_name(self, hz: float) -> str:
        found = self.bands_at(hz / 1e6)
        return found[0].name if found else ""

    def uplink_band(self, freq_hz: float) -> Optional[UplinkBand]:
        """Voie montante contenant ``freq_hz`` (None hors des voies montantes)."""
        mhz = freq_hz / 1e6
        return next((b for b in self.uplinks if b.contains(mhz)), None)


def _france() -> Region:
    from .region_data import DAB, FRENCH_AMBIENT

    return Region("FR", "France", "Europe", FRENCH_BANDS + (DAB,), UPLINK_BANDS, SIGNATURES, FRENCH_AMBIENT, PRESETS,
                  "Plan par défaut (ANFR, Arcep). Seule région où le menu « Stimulation » peut émettre.",
                  complement=COMPLEMENT_BANDS, tx_allowed=True)


def _load() -> dict[str, Region]:
    from .region_data import FOREIGN

    regions = (_france(),) + tuple(Region(**d) for d in FOREIGN)
    return {r.key: r for r in regions}


REGIONS: dict[str, Region] = _load()
_active: Region = REGIONS[DEFAULT_KEY]


def get(key: Optional[str]) -> Region:
    """Région ``key``, ou la France si la clé est absente ou inconnue (missions et réglages anciens)."""
    return REGIONS.get(str(key or ""), REGIONS[DEFAULT_KEY])


def active() -> Region:
    return _active


def set_active(key: str) -> Region:
    global _active
    _active = get(key)
    return _active


def tx_problem() -> str:
    """Raison d'interdire toute émission radio dans la région choisie ("" en France)."""
    if _active.tx_allowed:
        return ""
    return (f"Émission radio bloquée : le logiciel est réglé sur la région « {_active.name} ». Les bandes libres, "
            "puissances et durées du menu Stimulation sont celles de l'Arcep et ne valent qu'en France.")
