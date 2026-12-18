"""Identification des télécommandes et capteurs Sub-GHz décodés par le Flipper Zero.

Le Flipper (micrologiciel officiel et Momentum) renvoie, pour chaque trame reconnue,
un nom de protocole en première ligne, par exemple « Nice FloR-S 52bit » ou
« KeeLoq 64bit ». Ce module range ce nom dans une **famille** et lui associe un **usage
probable**, à partir de la liste des protocoles du registre Sub-GHz du micrologiciel.

Familles :

- ``ROULANT`` (« code tournant ») : la trame change à chaque appui (compteur chiffré).
  C'est le cas des télécommandes de portail, de garage et de voiture modernes
  (Nice FloR-S, KeeLoq et ses variantes constructeur, Somfy RTS/Keytis, CAME Atomo,
  FAAC SLH, Security+…). Une trame rejouée est refusée par le récepteur : **ce logiciel
  ne fait que la recevoir et l'identifier**, jamais la copier ni la réémettre.
- ``FIXE`` (« code fixe ») : la trame ne change jamais (vieilles télécommandes et
  sonnettes PT2262/Princeton, CAME 12/24 bits, Nice Flo, Holtek…). À signaler dans le
  rapport : un accès à code fixe se copie trivialement.
- ``CAPTEUR`` : station météo, sonde de température, détecteur, pèse-personne…
- ``INCONNU`` : nom non répertorié ici ; la trame est quand même journalisée.

L'identification se fait **uniquement sur le nom du protocole** renvoyé par le Flipper ;
elle ne lit ni ne reconstruit aucune clé. Le rangement est indicatif (« ressemble à »).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

ROULANT = "code tournant"
FIXE = "code fixe"
CAPTEUR = "capteur"
INCONNU = ""

# Usages types, pour la colonne « Ressemble à » / le détail.
U_PORTAIL = "portail / garage / voiture"
U_VOLET = "volet roulant / store"
U_PORTAIL_FIXE = "portail / garage (ancien)"
U_SONNETTE = "sonnette / télécommande simple"
U_METEO = "station météo / sonde"
U_ALARME = "alarme / détecteur"


@dataclass(frozen=True)
class ProtocolInfo:
    """Rangement indicatif d'un protocole Sub-GHz."""
    famille: str          # ROULANT, FIXE, CAPTEUR ou INCONNU
    usage: str            # texte court, éventuellement vide

    @property
    def is_rolling(self) -> bool:
        return self.famille == ROULANT

    def label(self) -> str:
        """« code tournant, portail / garage / voiture » (ou vide si inconnu)."""
        if not self.famille:
            return ""
        return f"{self.famille}, {self.usage}" if self.usage else self.famille


# Protocoles à code tournant du registre Sub-GHz du Flipper (officiel + Momentum).
# Chaque entrée est un motif, cherché sans tenir compte de la casse, dans le nom du
# protocole renvoyé par le Flipper.
_ROLLING: tuple[tuple[str, str], ...] = (
    (r"nice\s*flor", U_PORTAIL),           # Nice FloR-S, Nice Smilo, Nice One
    (r"nice\s*smilo", U_PORTAIL),
    (r"nice\s*one", U_PORTAIL),
    (r"keeloq", U_PORTAIL),                 # KeeLoq et toutes ses déclinaisons constructeur
    (r"\bhcs\d", U_PORTAIL),                # puces HCS2xx/HCS3xx (KeeLoq Microchip)
    (r"somfy\s*telis", U_VOLET),
    (r"somfy\s*keytis", U_VOLET),
    (r"\bcame\s*atomo", U_PORTAIL),
    (r"\bfaac\s*slh", U_PORTAIL),           # FAAC SLH / SLH 868 (auto-apprentissage)
    (r"alutech\s*at", U_PORTAIL),           # Alutech AT-4N
    (r"security\s*\+?\s*2", U_PORTAIL),     # Security+ 2.0 (Chamberlain / LiftMaster)
    (r"security\s*\+?\s*1", U_PORTAIL),     # Security+ 1.0
    (r"\bstar\s*line", U_PORTAIL),          # StarLine (alarme auto)
    (r"\bkia\b", U_PORTAIL),
    (r"\bhormann\s*bisecur", U_PORTAIL),    # Hörmann BiSecur (868)
    (r"\bmagellan", U_ALARME),              # rolling, centrale d'alarme
    (r"\bgangqi", U_PORTAIL),
    (r"\bdooya", U_VOLET),
)

# Protocoles à code fixe courants (télécommandes et sonnettes anciennes).
_FIXED: tuple[tuple[str, str], ...] = (
    (r"princeton", U_SONNETTE),             # PT2262 et compatibles
    (r"\bpt22", U_SONNETTE),
    (r"\bcame\b(?!\s*atomo)", U_PORTAIL_FIXE),   # CAME 12/24 bits (hors Atomo)
    (r"nice\s*flo\b(?!r)", U_PORTAIL_FIXE),      # Nice Flo (sans « R » : code fixe)
    (r"holtek", U_SONNETTE),
    (r"\bht12", U_SONNETTE),
    (r"\blinear", U_PORTAIL_FIXE),
    (r"\bchamberlain\b(?!.*security)", U_PORTAIL_FIXE),
    (r"\bhormann\s*hsm", U_PORTAIL_FIXE),
    (r"\bansonic", U_SONNETTE),
    (r"\bsmc5326", U_PORTAIL_FIXE),
    (r"\bgate[\s-]*tx", U_PORTAIL_FIXE),
    (r"\bnero", U_PORTAIL_FIXE),
    (r"\bbft\s*mitto", U_PORTAIL_FIXE),
    (r"\bdoorhan", U_PORTAIL_FIXE),         # code fixe sur la plupart des modèles
    (r"\bintertechno", U_SONNETTE),
    (r"\bclemsa", U_PORTAIL_FIXE),
    (r"\bmarantec\b(?!.*rolling)", U_PORTAIL_FIXE),
    (r"\bhoneywell", U_ALARME),
    (r"\bx10\b", U_SONNETTE),
)

# Capteurs (stations météo, sondes, détecteurs, pèse-personnes…).
_SENSORS: tuple[tuple[str, str], ...] = (
    (r"lacrosse", U_METEO),
    (r"nexus", U_METEO),
    (r"acurite", U_METEO),
    (r"oregon", U_METEO),
    (r"\bthermo", U_METEO),
    (r"\bgt[\s-]*wt", U_METEO),
    (r"inkbird", U_METEO),
    (r"\blgt\b", U_METEO),
    (r"\bauriol", U_METEO),
    (r"nexa", U_METEO),
    (r"\bkedsum", U_METEO),
    (r"\bambient", U_METEO),
    (r"\btpms", "pression de pneu (TPMS)"),
    (r"\bscales?\b|\bpese", "pèse-personne"),
    (r"\bfinedigital", U_METEO),
)

_TABLE: tuple[tuple[str, tuple[tuple[str, str], ...]], ...] = (
    (ROULANT, _ROLLING),
    (CAPTEUR, _SENSORS),
    (FIXE, _FIXED),
)


def classify(protocol: str) -> ProtocolInfo:
    """Range un nom de protocole Flipper dans une famille (rangement indicatif)."""
    name = (protocol or "").strip().lower()
    if not name:
        return ProtocolInfo(INCONNU, "")
    for famille, patterns in _TABLE:
        for pattern, usage in patterns:
            if re.search(pattern, name):
                return ProtocolInfo(famille, usage)
    return ProtocolInfo(INCONNU, "")


def kind_label(protocol: str) -> str:
    """Libellé de type pour la chronologie : « Télécommande (code tournant) »…"""
    info = classify(protocol)
    if info.famille == ROULANT:
        return "Télécommande (code tournant)"
    if info.famille == FIXE:
        return "Télécommande (code fixe)"
    if info.famille == CAPTEUR:
        return "Capteur Sub-GHz"
    return "Sub-GHz décodé"
