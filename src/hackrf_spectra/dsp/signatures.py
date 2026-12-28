"""Bibliothèque de signatures : à quoi ressemble un signal détecté.

Chaque signature associe des plages de fréquences, une largeur occupée typique et
un comportement (continu ou en salves). Un signal détecté est comparé à chacune ;
le résultat est une liste de « ressemblances » avec un niveau de confiance.

Principe OSE : une ressemblance N'EST JAMAIS une preuve de légitimité. Un micro
espion peut utiliser le DECT, le Wi-Fi ou le GSM comme n'importe quel appareil
du commerce. Ce module ne modifie donc ni la liste blanche ni le statut
« Comparaison » : il aide seulement à trier et à savoir quoi vérifier.

Sources des plages de fréquences (France métropolitaine ; autres régions : ``region_data.py``) :
- ANFR, « Équipements de faible puissance – Liste des bandes de fréquences
  utilisables en France », édition AFP 2023 (Table-SRD_FR.pdf) : 27 MHz, 40 MHz,
  169 MHz, 433 MHz, 863–870 MHz, 2,4 GHz, 5 GHz, 5,8 GHz, 6 GHz.
- Arcep, attributions de fréquences aux opérateurs mobiles en métropole
  (700, 800, 900, 1800, 2100, 2600 MHz et 3490–3800 MHz).
- Arcep, fréquences des équipements auxiliaires sonores (PMSE) utilisables
  librement : 174–223, 470–694, 823–832 et 1785–1805 MHz.
- CEPT ECC/DEC(15)05 : PMR446, 446,0–446,2 MHz.
- DECT : 1880–1900 MHz (ERC/DEC(98)22, ETSI EN 300 175).
Les largeurs et comportements viennent des normes techniques (3GPP, ETSI,
IEEE 802.11, Bluetooth Core) et sont des ordres de grandeur : la largeur mesurée
par le balayage dépend de la résolution et du niveau du signal.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

# Comportements
CONTINU = "continu"
SALVES = "salves"
INDIFFERENT = "indifférent"

# Seuils de confiance (score de 0 à 1)
FORTE = "forte"
MOYENNE = "moyenne"
FAIBLE = "faible"
SCORE_FORTE = 0.85
SCORE_MOYENNE = 0.55

MIN_FRAMES_FOR_BEHAVIOUR = 10   # images vues avant de juger continu / salves
CONTINUOUS_OCCUPANCY = 0.8
BURST_OCCUPANCY = 0.5


@dataclass(frozen=True)
class Signature:
    key: str
    name: str
    ranges_mhz: tuple[tuple[float, float], ...]
    width_khz: tuple[float, float]       # largeur occupée typique (min, max)
    behaviour: str                       # CONTINU, SALVES ou INDIFFERENT
    vigilance: str                       # ce qu'il faut vérifier en OSE
    source: str

    def in_range(self, mhz: float) -> bool:
        return any(lo <= mhz <= hi for lo, hi in self.ranges_mhz)


SIGNATURES: tuple[Signature, ...] = (
    Signature("cibi-40", "Appareil courte portée 27 / 40 MHz (babyphone analogique, jouet)",
              ((26.957, 27.283), (40.66, 40.70)), (3, 25), INDIFFERENT,
              "Babyphones analogiques anciens et micros bon marché : un émetteur continu ici est à localiser.",
              "ANFR AFP 2023"),
    Signature("fm", "Radio FM ou micro-émetteur FM", ((87.5, 108.0),), (100, 300), CONTINU,
              "Une station FM et un micro-émetteur FM se ressemblent : comparer aux stations locales "
              "(Cartoradio) et chercher un niveau anormalement fort dans la pièce.",
              "Plan FM radiodiffusion 87,5–108 MHz"),
    Signature("telereleve-169", "Télérelève 169 MHz (compteurs eau / gaz)", ((169.4, 169.475),), (5, 30), SALVES,
              "Salves brèves et rares de compteurs ; un émetteur continu ici n'est pas un compteur.",
              "ANFR AFP 2023"),
    Signature("dab", "Radio numérique DAB+ (bloc 1,5 MHz)", ((174.0, 230.0),), (1300, 1750), CONTINU,
              "Émetteur de radiodiffusion distant, niveau stable.", "TNRBF ANFR, ETSI EN 300 401"),
    Signature("pmse-vhf", "Micro sans fil professionnel (VHF)", ((174.0, 223.0),), (50, 250), CONTINU,
              "Micro sans fil ou retour de scène : rarement justifié dans un bureau ou une maison.",
              "Arcep, PMSE"),
    Signature("tetra", "Radio professionnelle TETRA / INPT", ((380.0, 400.0),), (15, 35), SALVES,
              "Réseaux de sécurité (police, secours) : salves intermittentes, souvent faibles en intérieur ; "
              "un émetteur fort et proche est à identifier.",
              "TNRBF ANFR, ETSI EN 300 392"),
    Signature("ism-433", "Télécommande ou capteur 433 MHz", ((433.05, 434.79),), (5, 300), SALVES,
              "Télécommandes, stations météo, alarmes. Un 433 MHz CONTINU évoque un micro-émetteur bon marché.",
              "ANFR AFP 2023"),
    Signature("ism-433-continu", "Émetteur continu 433 MHz (micro-émetteur possible)",
              ((433.05, 434.79),), (5, 300), CONTINU,
              "Les capteurs 433 MHz émettent par salves : une porteuse continue est à localiser.",
              "ANFR AFP 2023"),
    Signature("pmr446", "Talkie-walkie PMR446", ((446.0, 446.2),), (5, 16), INDIFFERENT,
              "Talkies grand public ; aussi utilisé par des babyphones et des micros d'écoute.",
              "CEPT ECC/DEC(15)05"),
    Signature("tnt", "TNT (multiplex 8 MHz)", ((470.0, 694.0),), (6000, 8500), CONTINU,
              "Émetteur de télévision distant, niveau stable.", "TNRBF ANFR"),
    Signature("pmse-uhf", "Micro sans fil ou retour audio (UHF)",
              ((470.0, 694.0), (823.0, 832.0), (1785.0, 1805.0)), (50, 250), CONTINU,
              "Micros sans fil utilisables sans autorisation : un émetteur étroit et continu dans une salle "
              "de réunion doit correspondre à un équipement identifié.",
              "Arcep, PMSE"),
    Signature("audio-863", "Audio sans fil 863–865 MHz (casque, babyphone)", ((863.0, 865.0),), (50, 300), CONTINU,
              "Casques et babyphones ; également utilisé par des micros d'écoute du commerce.",
              "ANFR AFP 2023"),
    Signature("srd-868", "Objet connecté 868 MHz (LoRa, Sigfox, alarme, domotique)",
              ((863.0, 870.0),), (0.1, 300), SALVES,
              "Capteurs et alarmes. Un traceur peut aussi utiliser LoRa ou Sigfox.",
              "ANFR AFP 2023"),
    Signature("gsm-up", "Téléphone ou module 2G (GSM) en émission",
              ((880.0, 915.0), (1710.0, 1785.0)), (150, 300), SALVES,
              "Téléphone, balise GSM, micro GSM : salves de 0,58 ms, à localiser si aucun téléphone n'est en cours "
              "d'utilisation.", "Arcep, ETSI GSM 05.05"),
    Signature("gsm-down", "Relais 2G (GSM, voie descendante)",
              ((925.0, 960.0), (1805.0, 1880.0)), (150, 300), CONTINU,
              "Antenne relais extérieure, niveau stable.", "Arcep"),
    Signature("lte-up", "Téléphone ou module 3G/4G/5G en émission (voie montante)",
              ((703.0, 733.0), (832.0, 862.0), (880.0, 915.0), (1710.0, 1785.0), (1920.0, 1980.0),
               (2500.0, 2570.0)), (150, 20000), SALVES,
              "Un terminal émet : téléphone, routeur 4G, balise ou micro 4G. Vérifier qu'il correspond "
              "à un appareil présent et identifié.", "Arcep, 3GPP TS 36.101 / 38.101"),
    Signature("lte-down", "Relais 3G/4G/5G (voie descendante)",
              ((758.0, 788.0), (791.0, 821.0), (925.0, 960.0), (1805.0, 1880.0), (2110.0, 2170.0),
               (2620.0, 2690.0)), (1400, 20000), CONTINU,
              "Antenne relais extérieure, niveau stable dans toute la pièce.", "Arcep, 3GPP TS 36.104"),
    Signature("nr-35", "5G 3,5 GHz (TDD)", ((3490.0, 3800.0),), (20000, 100000), INDIFFERENT,
              "Relais et terminaux partagent la même bande : un niveau qui croît vers un objet est à vérifier.",
              "Arcep, 3GPP TS 38.101"),
    Signature("dect", "DECT (téléphone sans fil, babyphone, micro DECT)", ((1880.0, 1900.0),), (800, 2000), INDIFFERENT,
              "Base et combinés DECT ; nombreux babyphones et micros d'écoute DECT : identifier la base.",
              "ERC/DEC(98)22, ETSI EN 300 175"),
    Signature("bluetooth", "Bluetooth / BLE", ((2400.0, 2483.5),), (500, 2500), SALVES,
              "Sauts de fréquence de 1 ou 2 MHz : balises, écouteurs, traceurs BLE. Croiser avec le M5StickC "
              "ou le Pineapple pour identifier l'appareil.", "ANFR AFP 2023, Bluetooth Core"),
    Signature("ism-24-continu", "Porteuse étroite continue 2,4 GHz (micro-émetteur possible)",
              ((2400.0, 2483.5),), (5, 500), CONTINU,
              "Bluetooth et Wi-Fi émettent par salves : une porteuse étroite et continue est à localiser.",
              "ANFR AFP 2023"),
    Signature("wifi-24", "Wi-Fi 2,4 GHz", ((2400.0, 2483.5),), (12000, 45000), INDIFFERENT,
              "Box, caméras IP, prises connectées : identifier le point d'accès avec le Pineapple.",
              "ANFR AFP 2023, IEEE 802.11"),
    Signature("video-24", "Transmetteur vidéo analogique 2,4 GHz (caméra sans fil)",
              ((2400.0, 2483.5),), (10000, 25000), CONTINU,
              "Porteuse large et CONTINUE : typique des caméras sans fil analogiques, à localiser.",
              "ANFR AFP 2023"),
    Signature("wifi-5", "Wi-Fi 5 GHz", ((5150.0, 5350.0), (5470.0, 5725.0)), (15000, 170000), INDIFFERENT,
              "Box et caméras Wi-Fi 5 GHz : identifier le point d'accès.", "ANFR AFP 2023, IEEE 802.11"),
    Signature("video-58", "Vidéo analogique 5,8 GHz (FPV, caméra sans fil)", ((5725.0, 5875.0),), (10000, 25000),
              CONTINU, "Émetteur vidéo continu : drone FPV ou caméra sans fil, à localiser.", "ANFR AFP 2023"),
    Signature("wifi-6e", "Wi-Fi 6E (bas de bande)", ((5945.0, 6000.0),), (15000, 170000), INDIFFERENT,
              "Le HackRF s'arrête à 6 GHz : seul le bas de la bande est visible.", "ANFR AFP 2023"),
)


@dataclass(frozen=True)
class Resemblance:
    signature: Signature
    score: float
    confidence: str
    reasons: tuple[str, ...]

    @property
    def label(self) -> str:
        return f"{self.signature.name} ({self.confidence})"


def _confidence(score: float) -> str:
    if score >= SCORE_FORTE:
        return FORTE
    if score >= SCORE_MOYENNE:
        return MOYENNE
    return FAIBLE


def _behaviour(occupancy: Optional[float], frames: int) -> Optional[str]:
    if occupancy is None or frames < MIN_FRAMES_FOR_BEHAVIOUR:
        return None
    if occupancy >= CONTINUOUS_OCCUPANCY:
        return CONTINU
    if occupancy < BURST_OCCUPANCY:
        return SALVES
    return None


def resemblances(freq_hz: float, width_hz: float, occupancy: Optional[float] = None, frames: int = 0,
                 bin_hz: float = 0.0, library: tuple[Signature, ...] = SIGNATURES) -> list[Resemblance]:
    """Signatures compatibles avec un signal, de la plus à la moins ressemblante.

    ``occupancy`` est la part des images où le signal était présent, sur ``frames``
    images ; ``bin_hz`` la résolution du balayage. Une largeur attendue plus fine
    que deux cases ne peut pas être vérifiée : elle ne compte ni pour ni contre.
    """
    mhz = freq_hz / 1e6
    seen = _behaviour(occupancy, frames)
    out = []
    for sig in library:
        if not sig.in_range(mhz):
            continue
        score = 0.4
        reasons = ["bande"]
        lo_hz, hi_hz = sig.width_khz[0] * 1e3, sig.width_khz[1] * 1e3
        if hi_hz < 2 * bin_hz:
            score += 0.1
            reasons.append("largeur non vérifiable à cette résolution")
        elif 0.5 * lo_hz - 2 * bin_hz <= width_hz <= 1.5 * hi_hz + 2 * bin_hz:
            score += 0.35
            reasons.append("largeur")
        else:
            score -= 0.25
            reasons.append("largeur atypique")
        if seen is not None and sig.behaviour != INDIFFERENT:
            if seen == sig.behaviour:
                score += 0.25
                reasons.append(f"émission {seen}")
            else:
                score -= 0.3
                reasons.append(f"émission {seen} (attendu : {sig.behaviour})")
        elif sig.behaviour == INDIFFERENT:
            score += 0.1
        score = max(0.0, min(1.0, score))
        out.append(Resemblance(sig, score, _confidence(score), tuple(reasons)))
    out.sort(key=lambda r: -r.score)
    return out


def best_label(found: list[Resemblance]) -> str:
    """Texte court pour un tableau : meilleure ressemblance ou rien."""
    return found[0].label if found else ""


def describe(found: list[Resemblance]) -> str:
    """Détail lisible (infobulle, commentaire de relevé)."""
    if not found:
        return "Aucune signature connue : signal hors des bandes de la bibliothèque, à examiner."
    lines = ["Ressemblance indicative, jamais une preuve de légitimité."]
    for r in found:
        lines.append(f"• {r.label} : {', '.join(r.reasons)}. {r.signature.vigilance} "
                     f"[{r.signature.source}]")
    return "\n".join(lines)
