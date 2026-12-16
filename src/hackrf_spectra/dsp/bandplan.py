"""Plan de bandes indicatif (France) et plan de balayage de la fiche T6.

Les limites viennent des bandes 3GPP/ETSI usuelles et des valeurs citées dans le
guide TSCM de l'utilisateur. Elles sont INDICATIVES : la référence
réglementaire est le Tableau national de répartition des bandes de fréquences
(TNRBF) de l'ANFR, à consulter avant de citer une attribution dans un rapport.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional


@dataclass(frozen=True)
class Band:
    low_mhz: float
    high_mhz: float
    name: str
    note: str = ""

    def contains(self, mhz: float) -> bool:
        return self.low_mhz <= mhz <= self.high_mhz

    @property
    def width_mhz(self) -> float:
        return self.high_mhz - self.low_mhz


# (début, fin en MHz, nom, intérêt OSE)
FRENCH_BANDS: tuple[Band, ...] = (
    Band(87.5, 108.0, "Radio FM", "micros-émetteurs « classiques » souvent dans ou près de la bande"),
    Band(118.0, 137.0, "Aéronautique VHF (AM)"),
    Band(144.0, 146.0, "Radioamateurs 2 m"),
    Band(156.0, 162.05, "VHF marine"),
    Band(138.0, 174.0, "VHF professionnelle", "liaisons professionnelles, micros VHF"),
    Band(380.0, 400.0, "Réseaux radio sécurité (TETRA / INPT)"),
    Band(430.0, 440.0, "Radioamateurs 70 cm"),
    Band(433.05, 434.79, "ISM 433 MHz", "télécommandes, micros-émetteurs ISM bon marché"),
    Band(446.0, 446.2, "PMR446", "talkies-walkies grand public"),
    Band(470.0, 694.0, "TNT", "télévision numérique terrestre"),
    Band(703.0, 733.0, "LTE 700 montant (B28)", "téléphones / modules 4G en émission"),
    Band(758.0, 788.0, "LTE 700 descendant (B28)", "relais"),
    Band(791.0, 821.0, "LTE 800 descendant (B20)", "relais"),
    Band(832.0, 862.0, "LTE 800 montant (B20)", "téléphones / modules 4G en émission"),
    Band(863.0, 870.0, "SRD 868 MHz", "objets connectés, LoRa, Sigfox, alarmes"),
    Band(880.0, 915.0, "GSM 900 montant (E-GSM)", "salves de 0,58 ms des téléphones et balises GSM"),
    Band(925.0, 960.0, "GSM 900 descendant", "relais"),
    Band(1164.0, 1215.0, "GNSS L5 / E5"),
    Band(1559.0, 1610.0, "GNSS L1 (GPS 1575,42 MHz)", "réception seule : un traceur GPS émet ailleurs (GSM/LTE)"),
    Band(1710.0, 1785.0, "DCS 1800 / LTE 1800 montant", "téléphones / modules en émission"),
    Band(1805.0, 1880.0, "DCS 1800 / LTE 1800 descendant", "relais"),
    Band(1880.0, 1900.0, "DECT", "téléphones sans fil, babyphones, micros DECT"),
    Band(1920.0, 1980.0, "UMTS / LTE 2100 montant", "téléphones en émission"),
    Band(2110.0, 2170.0, "UMTS / LTE 2100 descendant", "relais"),
    Band(2400.0, 2483.5, "ISM 2,4 GHz (Wi-Fi, Bluetooth)", "caméras et micros Wi-Fi, balises BLE"),
    Band(2500.0, 2570.0, "LTE 2600 montant (B7)", "téléphones en émission"),
    Band(2620.0, 2690.0, "LTE 2600 descendant (B7)", "relais"),
    Band(3400.0, 3800.0, "5G 3,5 GHz (n78)"),
    Band(5150.0, 5350.0, "Wi-Fi 5 GHz (bas)", "caméras Wi-Fi 5 GHz"),
    Band(5470.0, 5725.0, "Wi-Fi 5 GHz (haut)", "caméras Wi-Fi 5 GHz"),
    Band(5725.0, 5875.0, "ISM / SRD 5,8 GHz", "émetteurs vidéo analogiques, FPV"),
    Band(5945.0, 6425.0, "Wi-Fi 6E (UE)", "limite haute du HackRF : 6 GHz"),
)


def bands_at(mhz: float) -> list[Band]:
    """Bandes contenant ``mhz``, de la plus étroite à la plus large."""
    return sorted((b for b in FRENCH_BANDS if b.contains(mhz)), key=lambda b: b.width_mhz)


def band_name(hz: float) -> str:
    found = bands_at(hz / 1e6)
    return found[0].name if found else ""


@dataclass(frozen=True)
class Preset:
    name: str
    low_mhz: int
    high_mhz: int
    bin_hz: int


# Plages proposées dans l'interface (fréquences en MHz entiers, comme hackrf_sweep).
PRESETS: tuple[Preset, ...] = (
    Preset("Vue d'ensemble 1–6000 MHz", 1, 6000, 1_000_000),
    Preset("700 MHz – 3,8 GHz (mobiles, DECT, 2,4 GHz)", 700, 3800, 250_000),
    Preset("Sub-GHz 30–1000 MHz", 30, 1000, 100_000),
    Preset("Radio FM 88–108 MHz", 88, 108, 25_000),
    Preset("VHF professionnelle 138–174 MHz", 138, 174, 25_000),
    Preset("UHF 380–470 MHz (TETRA, 433, PMR446)", 380, 470, 25_000),
    Preset("ISM 433 MHz (430–440)", 430, 440, 25_000),
    Preset("SRD 868 MHz (863–870)", 863, 870, 25_000),
    Preset("GSM 900 montant (880–915)", 880, 915, 100_000),
    Preset("DCS 1800 montant (1710–1785)", 1710, 1785, 100_000),
    Preset("DECT (1880–1900)", 1880, 1900, 50_000),
    Preset("2,4 GHz (2400–2490)", 2400, 2490, 100_000),
    Preset("5 GHz Wi-Fi et vidéo (5150–5900)", 5150, 5900, 500_000),
    Preset("FPV / vidéo 5,8 GHz (5600–5900)", 5600, 5900, 250_000),
)


@dataclass(frozen=True)
class PlanWindow:
    band: str
    low_mhz: int
    high_mhz: int


# Fiche T6 du guide : une fenêtre de 20 MHz par case à cocher.
T6_BANDS: tuple[tuple[str, float, float, Optional[int]], ...] = (
    ("FM", 88, 108, 1),
    ("VHF professionnelle", 138, 174, 2),
    ("UHF (TETRA, PMR446, 433)", 380, 470, 5),
    ("ISM 868", 863, 870, 1),
    ("GSM 900 montant", 880, 915, 2),
    ("DCS 1800 montant", 1710, 1785, 4),
    ("DECT", 1880, 1900, 1),
    ("2,4 GHz", 2400, 2483.5, 5),
    ("FPV Detect (5,6–5,9 GHz)", 5600, 5900, None),  # une seule plage balayée
)
# Complément 4G/5G (fiche de déroulé OSE, § 5.2) : voies montantes des bandes mobiles
# françaises absentes du plan T6 (attributions Arcep en métropole), plus le Wi-Fi 5 GHz.
# Les voies montantes 900 et 1800 MHz sont déjà dans le plan T6.
COMPLEMENT_BANDS: tuple[tuple[str, float, float, Optional[int]], ...] = (
    ("700 MHz montant (4G/5G)", 700, 740, 2),       # 703–733 MHz
    ("800 MHz montant (4G)", 832, 872, 2),          # 832–862 MHz
    ("2,1 GHz montant (3G/4G/5G)", 1920, 1980, 3),  # 1920–1980 MHz
    ("2,6 GHz montant (4G)", 2500, 2580, 4),        # 2500–2570 MHz
    ("5G 3,5 GHz (TDD)", 3400, 3800, None),
    ("Wi-Fi 5 GHz bas", 5150, 5350, None),
    ("Wi-Fi 5 GHz haut", 5470, 5730, None),         # 5470–5725 MHz
)

T6_REFERENCE_SECONDS = 30
T6_SWEEP_SECONDS = 120


def plan_windows(bands: tuple[tuple[str, float, float, Optional[int]], ...]) -> list[PlanWindow]:
    """Fenêtres de 20 MHz (``count`` par bande), ou la bande d'un bloc si ``count`` vaut None."""
    out = []
    for name, lo, hi, count in bands:
        if count is None:
            out.append(PlanWindow(name, int(lo), int(hi)))
            continue
        for k in range(count):
            a = int(lo) + 20 * k
            out.append(PlanWindow(name, a, a + 20))
    return out


def t6_windows() -> list[PlanWindow]:
    """Fenêtres de la fiche T6 : 20 MHz chacune, sauf FPV balayée d'un bloc."""
    return plan_windows(T6_BANDS)


def complement_windows() -> list[PlanWindow]:
    """Complément 4G/5G : voies montantes hors plan T6 et Wi-Fi 5 GHz."""
    return plan_windows(COMPLEMENT_BANDS)


def uplink_windows() -> list[PlanWindow]:
    """Voies montantes des réseaux mobiles (terminaux en émission), GSM-R compris."""
    from .uplink import uplink_plan_bands

    return plan_windows(uplink_plan_bands())


@dataclass(frozen=True)
class ScanPlan:
    key: str
    name: str
    short: str
    windows: tuple[PlanWindow, ...]


# Plans automatiques proposés dans le panneau de balayage.
SCAN_PLANS: tuple[ScanPlan, ...] = (
    ScanPlan("T6", "Fiche T6 (22 fenêtres)", "T6", tuple(t6_windows())),
    ScanPlan("4G5G", "Complément 4G/5G et Wi-Fi 5 GHz (14 fenêtres)", "4G/5G", tuple(complement_windows())),
    ScanPlan("MONTANT", "Voies montantes 2G/3G/4G/5G (17 fenêtres)", "montantes", tuple(uplink_windows())),
)
