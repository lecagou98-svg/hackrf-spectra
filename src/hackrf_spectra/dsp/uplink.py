"""Voies montantes des réseaux mobiles : émissions de téléphones et de modules cellulaires.

Dans une bande montante (FDD), seuls les TERMINAUX émettent : téléphones, routeurs 4G,
balises GSM, micros GSM ou 4G, traceurs cellulaires. Les antennes-relais émettent dans la
bande descendante, ailleurs. Un signal dans une bande montante veut donc dire qu'un
terminal émet à portée de l'antenne, dans la pièce ou à côté (voisin, couloir, rue).

Règle de surveillance : quand l'opérateur déclare une pièce **sans téléphone actif**
(téléphones sortis, éteints ou en mode avion), toute émission dans une voie montante
à partir de ce moment est signalée, même si elle existait pendant la référence. Un
téléphone voisin peut déclencher l'alerte : comparer le niveau à l'intérieur et à
l'extérieur de la pièce, puis localiser.

Sources (France métropolitaine) :

- Arcep, attributions de fréquences aux opérateurs mobiles en métropole : 700 MHz
  (703–733 / 758–788), 800 MHz (832–862 / 791–821), 900 MHz (880–915 / 925–960),
  1800 MHz (1710–1785 / 1805–1880), 2,1 GHz (1920–1980 / 2110–2170), 2,6 GHz
  (2500–2570 / 2620–2690) ; 3490–3800 MHz en TDD (même bande dans les deux sens).
- GSM-R (réseau ferroviaire SNCF Réseau, décision Arcep 2022-2480) : 876–880 MHz montant
  (bande R-GSM, ETSI TS 145 005) ; n'apparaît que près des voies ferrées.

Limites : la bande 3,5 GHz (TDD) n'est pas une voie montante pure (le relais émet aussi) ;
elle n'est pas surveillée par cette règle. Une salve GSM dure 0,58 ms : en balayage large,
elle peut passer entre deux passages ; le plan « Voies montantes » reste sur chaque bande.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional


@dataclass(frozen=True)
class UplinkBand:
    low_mhz: float
    high_mhz: float
    name: str
    techno: str

    def contains(self, mhz: float) -> bool:
        return self.low_mhz <= mhz <= self.high_mhz


UPLINK_BANDS: tuple[UplinkBand, ...] = (
    UplinkBand(703.0, 733.0, "700 MHz montant (B28)", "4G/5G"),
    UplinkBand(832.0, 862.0, "800 MHz montant (B20)", "4G"),
    UplinkBand(876.0, 880.0, "GSM-R montant (SNCF)", "GSM-R"),
    UplinkBand(880.0, 915.0, "900 MHz montant (B8)", "2G/3G/4G"),
    UplinkBand(1710.0, 1785.0, "1800 MHz montant (B3)", "2G/4G"),
    UplinkBand(1920.0, 1980.0, "2,1 GHz montant (B1)", "3G/4G/5G"),
    UplinkBand(2500.0, 2570.0, "2,6 GHz montant (B7)", "4G"),
)


def uplink_band(freq_hz: float) -> Optional[UplinkBand]:
    """Voie montante contenant ``freq_hz`` (None hors des voies montantes)."""
    mhz = freq_hz / 1e6
    for b in UPLINK_BANDS:
        if b.contains(mhz):
            return b
    return None


def uplink_text(band: UplinkBand) -> str:
    return f"émission de terminal mobile ({band.techno}, {band.name})"


def uplink_plan_bands() -> tuple[tuple[str, float, float, Optional[int]], ...]:
    """Fenêtres de 20 MHz couvrant les voies montantes (format des plans de balayage)."""
    out = []
    for b in UPLINK_BANDS:
        if b.techno == "GSM-R":
            continue  # couvert par la première fenêtre de 900 MHz élargie ci-dessous
        lo = b.low_mhz - 4 if b.name.startswith("900") else b.low_mhz
        count = int(-(-(b.high_mhz - lo) // 20))
        out.append((b.name + (" et GSM-R" if lo < b.low_mhz else ""), lo, b.high_mhz, count))
    return tuple(out)
