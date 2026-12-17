"""Pistes d'identification d'un appareil Wi-Fi / BLE : traceur, caméra, module connecté.

Une « piste » dit à quoi un appareil RESSEMBLE, d'après des indices publics. Ce n'est
jamais une preuve, ni dans un sens ni dans l'autre : une caméra peut porter une adresse
MAC sans fabricant connu, et un module Espressif équipe aussi bien une prise connectée
qu'un micro Wi-Fi. Une piste ne rend jamais un appareil « légitime » : la liste blanche
reste la seule façon de le faire, à la main.

**Traceurs Bluetooth (scanner M5StickC, annonces brutes ``adv``)** :

- Réseau Localiser d'Apple : données fabricant Apple (0x004C), type 0x12 ; longueur 25
  = accessoire **séparé de son propriétaire** (Heinrich et al., « AirGuard », 2022,
  tableau 1). Bits 5-4 de l'octet d'état (bits « 2 et 3 » de l'article, comptés depuis
  le poids fort) : 0 appareil Apple, 1 AirTag, 2 accessoire tiers Localiser (Chipolo ONE
  Spot…), 3 écouteurs (AirPods…). Les appareils près de leur propriétaire envoient une
  annonce courte.
- Samsung SmartTag : service 0xFD5A (étiquette enregistrée, réseau SmartThings Find),
  0xFD59 (étiquette non enregistrée) ; 0xFD69 = téléphone Samsung en mode « perdu »
  (Yu et al., « Privacy Analysis of Samsung's Crowd-Sourced Bluetooth Location Tracking
  System », 2022, arXiv:2210.14702).
- Tile : service 0xFEED (étiquette activée), 0xFEEC (non activée) (Bluetooth SIG,
  member_uuids ; arXiv:2510.00350). Adresse MAC fixe.
- Réseau Localiser de Google (Find Hub) : données de service 0xFEAA, trame 0x40, ou 0x41
  quand le mode de protection contre le pistage indésirable est actif (spécification
  « Find Hub Network Accessory » de Google). 0xFEAA avec une autre trame = balise
  Eddystone, pas un traceur.
- Protocole commun IETF DULT (draft-ietf-dult-accessory-protocol) : données de service
  0xFCB2, octet 1 bit 0 = près du propriétaire (1) ou séparé (0).
- Chipolo : services 0xFE33 et 0xFE65 (Bluetooth SIG, member_uuids).

**Caméras et modules Wi-Fi (préfixe MAC, liste de l'IEEE)** : fabricants de caméras de
surveillance (Hikvision, Ezviz, Dahua, Uniview, Axis…), modules Wi-Fi d'objets connectés
(Espressif, Tuya, Beken…) et modules cellulaires (Quectel, SIMCom…). Les noms recherchés
ont été vérifiés dans la liste embarquée. Une adresse privée (aléatoire) n'a pas de
fabricant : pas de piste possible par le préfixe.
"""

from __future__ import annotations

import gzip
import re
from dataclasses import dataclass
from functools import lru_cache
from importlib import resources
from typing import Iterable, Optional

APPLE = 0x004C

TRACEUR = "traceur"
CAMERA = "caméra"
MODULE_IOT = "module connecté"
MODULE_CELL = "module cellulaire"
KIND_ORDER = {TRACEUR: 0, CAMERA: 1, MODULE_CELL: 2, MODULE_IOT: 3}


@dataclass(frozen=True)
class Piste:
    kind: str          # TRACEUR, CAMERA, MODULE_IOT, MODULE_CELL
    label: str         # texte court (« AirTag probable, séparé de son propriétaire »)
    detail: str = ""   # ce qu'il faut vérifier
    strong: bool = False   # indice direct (annonce de traceur, fabricant de caméras)
    from_name: bool = False    # déduite du nom (SSID), indice faible

    def text(self) -> str:
        return f"{self.kind.capitalize()} : {self.label}"


# -- annonces BLE brutes ------------------------------------------------------------------------
@dataclass
class AdvInfo:
    company: Optional[int] = None
    mfg: bytes = b""                              # données fabricant après l'identifiant
    uuids16: tuple[int, ...] = ()                 # services annoncés (listes 0x02 / 0x03)
    service_data: tuple[tuple[int, bytes], ...] = ()   # (service 16 bits, données) (type 0x16)

    def data_for(self, uuid: int) -> Optional[bytes]:
        for u, d in self.service_data:
            if u == uuid:
                return d
        return None

    @property
    def all_uuids(self) -> list[int]:
        out = list(self.uuids16)
        for u, _ in self.service_data:
            if u not in out:
                out.append(u)
        return out


def parse_adv(hex_text: str) -> Optional[AdvInfo]:
    """Données d'annonce BLE (hexadécimal, structures longueur-type-valeur) → AdvInfo."""
    try:
        raw = bytes.fromhex((hex_text or "").strip())
    except ValueError:
        return None
    if not raw:
        return None
    info = AdvInfo()
    uuids: list[int] = []
    sdata: list[tuple[int, bytes]] = []
    off = 0
    while off < len(raw):
        ln = raw[off]
        if ln == 0:
            break
        if off + 1 + ln > len(raw):
            break
        ad_type, value = raw[off + 1], raw[off + 2:off + 1 + ln]
        if ad_type in (0x02, 0x03):
            for k in range(0, len(value) - 1, 2):
                uuids.append(value[k] | (value[k + 1] << 8))
        elif ad_type == 0x16 and len(value) >= 2:
            sdata.append((value[0] | (value[1] << 8), bytes(value[2:])))
        elif ad_type == 0xFF and len(value) >= 2 and info.company is None:
            info.company = value[0] | (value[1] << 8)
            info.mfg = bytes(value[2:])
        off += 1 + ln
    info.uuids16 = tuple(uuids)
    info.service_data = tuple(sdata)
    return info


@lru_cache(maxsize=1)
def _member_uuids() -> dict[int, str]:
    table: dict[int, str] = {}
    data = resources.files(__package__).joinpath("data/bt_member_uuids.tsv.gz").read_bytes()
    for line in gzip.decompress(data).decode("utf-8").splitlines():
        value, _, name = line.partition("\t")
        if value.isdigit():
            table[int(value)] = name
    return table


def service_owner(uuid16: int) -> Optional[str]:
    """Membre du Bluetooth SIG titulaire d'un service 16 bits (0xFEED → « Tile, Inc. »)."""
    return _member_uuids().get(int(uuid16))


def _apple_findmy(mfg: bytes) -> Optional[Piste]:
    """Annonce du réseau Localiser d'Apple (type 0x12) contenue dans ``mfg``."""
    off = 0
    while off + 2 <= len(mfg):
        kind, ln = mfg[off], mfg[off + 1]
        if kind == 0x12:
            if ln >= 25 and off + 2 < len(mfg):
                status = mfg[off + 2]
                sub = (status & 0x30) >> 4
                what = {1: "AirTag probable", 2: "accessoire Localiser d'une autre marque (Chipolo, Pebblebee…)",
                        3: "écouteurs Apple (AirPods…)", 0: "appareil Apple (iPhone, iPad, Mac) hors ligne"}[sub]
                strong = sub in (1, 2)
                return Piste(TRACEUR, f"réseau Localiser d'Apple, {what}, SÉPARÉ de son propriétaire",
                             "Un traceur séparé de son propriétaire depuis un moment est le cas d'un traceur caché. "
                             "Le localiser (niveau en approche) ; un iPhone ou un Android peut aussi le faire sonner.",
                             strong)
            return Piste(TRACEUR, "réseau Localiser d'Apple, annonce courte (près de son propriétaire)",
                         "Appareil ou accessoire Apple dont le propriétaire est à proximité : vérifier qu'il "
                         "appartient à une personne présente.")
        if ln == 0:
            break
        off += 2 + ln
    return None


def ble_piste(adv_hex: str = "", company_id: Optional[int] = None) -> Optional[Piste]:
    """Piste « traceur » d'après une annonce BLE brute (scanner M5StickC)."""
    info = parse_adv(adv_hex) if adv_hex else None
    if info is None:
        return None
    if info.company == APPLE:
        p = _apple_findmy(info.mfg)
        if p is not None:
            return p
    uuids = info.all_uuids
    if 0xFCB2 in uuids:
        d = info.data_for(0xFCB2) or b""
        if len(d) >= 2 and not d[1] & 0x01:
            return Piste(TRACEUR, "traceur au protocole commun (IETF DULT), SÉPARÉ de son propriétaire",
                         "Traceur compatible Apple / Google séparé de son propriétaire : à localiser.", True)
        return Piste(TRACEUR, "traceur au protocole commun (IETF DULT), près de son propriétaire",
                     "Vérifier qu'il appartient à une personne présente.")
    if 0xFD5A in uuids:
        return Piste(TRACEUR, "Samsung Galaxy SmartTag (enregistré)",
                     "Étiquette Samsung rattachée à un compte : vérifier à qui elle appartient.", True)
    if 0xFD59 in uuids:
        return Piste(TRACEUR, "Samsung Galaxy SmartTag (non enregistré)",
                     "Étiquette Samsung pas encore associée : ne transmet pas sa position.")
    if 0xFD69 in uuids:
        return Piste(TRACEUR, "téléphone Samsung en mode « perdu »",
                     "Téléphone Samsung hors ligne qui se signale au réseau SmartThings Find.")
    if 0xFEED in uuids:
        return Piste(TRACEUR, "Tile (activé)", "Étiquette Tile : adresse fixe, se localise bien en approche.", True)
    if 0xFEEC in uuids:
        return Piste(TRACEUR, "Tile (non activé)", "Étiquette Tile pas encore associée à un compte.")
    if 0xFEAA in uuids:
        d = info.data_for(0xFEAA) or b""
        if d[:1] == b"\x41":
            return Piste(TRACEUR, "réseau Localiser de Google, mode protection contre le pistage (séparé du "
                         "propriétaire)", "Traceur Android séparé de son propriétaire : à localiser.", True)
        if d[:1] == b"\x40":
            return Piste(TRACEUR, "réseau Localiser de Google (Find Hub)",
                         "Traceur ou appareil Android au réseau Localiser : vérifier à qui il appartient.", True)
    if 0xFE33 in uuids or 0xFE65 in uuids:
        return Piste(TRACEUR, "Chipolo", "Étiquette Chipolo : vérifier à qui elle appartient.", True)
    return None


# -- caméras et modules Wi-Fi --------------------------------------------------------------------
# (motif cherché dans le nom du fabricant de la liste IEEE, catégorie, nom court)
_VENDOR_RULES: tuple[tuple[str, str, str], ...] = (
    ("hikvision", CAMERA, "Hikvision"),
    ("ezviz", CAMERA, "Ezviz (Hikvision)"),
    ("zhejiang dahua", CAMERA, "Dahua"),
    ("huacheng network", CAMERA, "Imou (Dahua)"),
    ("uniview", CAMERA, "Uniview"),
    ("axis communications", CAMERA, "Axis"),
    ("reolink", CAMERA, "Reolink"),
    ("wyze labs", CAMERA, "Wyze"),
    ("arlo technology", CAMERA, "Arlo"),
    ("ring llc", CAMERA, "Ring (sonnette, caméra)"),
    ("blink by amazon", CAMERA, "Blink"),
    ("netatmo", CAMERA, "Netatmo (caméras et domotique)"),
    ("hanwha vision", CAMERA, "Hanwha Vision"),
    ("samsung techwin", CAMERA, "Samsung Techwin"),
    ("mobotix", CAMERA, "Mobotix"),
    ("geovision", CAMERA, "GeoVision"),
    ("milesight", CAMERA, "Milesight"),
    ("lorex", CAMERA, "Lorex"),
    ("swann communications", CAMERA, "Swann"),
    ("tvt co", CAMERA, "TVT"),
    ("imilab", CAMERA, "Imilab (caméras Xiaomi)"),
    ("shanghai xiaoyi", CAMERA, "Yi (caméras)"),
    ("jooan", CAMERA, "Jooan"),
    ("apexis", CAMERA, "Apexis"),
    ("sentry360", CAMERA, "Sentry360"),
    ("sentry 360", CAMERA, "Sentry360"),
    ("espressif", MODULE_IOT, "Espressif (ESP8266 / ESP32)"),
    ("tuya smart", MODULE_IOT, "Tuya"),
    ("beken", MODULE_IOT, "Beken"),
    ("bouffalo", MODULE_IOT, "Bouffalo Lab"),
    ("bilian", MODULE_IOT, "LB-Link (Bilian)"),
    ("gaoshengda", MODULE_IOT, "Gaoshengda"),
    ("ai-link", MODULE_IOT, "AI-Link"),
    ("fn-link", MODULE_IOT, "Fn-Link"),
    ("azurewave", MODULE_IOT, "AzureWave"),
    ("ai-thinker", MODULE_IOT, "Ai-Thinker"),
    ("winner micro", MODULE_IOT, "Winner Micro"),
    ("coolkit", MODULE_IOT, "Coolkit (Sonoff / eWeLink)"),
    ("ingenic semiconductor", MODULE_IOT, "Ingenic (puces de caméras)"),
    ("sigmastar", MODULE_IOT, "SigmaStar (puces de caméras)"),
    ("goke microelectronics", MODULE_IOT, "Goke (puces de caméras)"),
    ("quectel", MODULE_CELL, "Quectel"),
    ("simcom", MODULE_CELL, "SIMCom"),
    ("fibocom", MODULE_CELL, "Fibocom"),
    ("u-blox", MODULE_CELL, "u-blox"),
    ("sierra wireless", MODULE_CELL, "Sierra Wireless"),
)
_DETAILS = {
    CAMERA: "Fabricant de caméras de surveillance : localiser l'appareil et vérifier ce qu'il filme et à qui il "
            "appartient.",
    MODULE_IOT: "Module Wi-Fi courant dans les objets connectés (prises, ampoules, caméras bon marché) et dans les "
                "micros ou caméras espions : identifier l'objet.",
    MODULE_CELL: "Module cellulaire 2G/4G avec Wi-Fi (routeur 4G, traceur, micro GSM) : identifier l'objet.",
}
# Noms de réseau évoquant une caméra ou un module en configuration (liste courte et indicative).
_SSID_RE = re.compile(r"(?:^|[^a-z])(?:(?:ip-?)?cam(?:era)?|ipc|v380)(?![a-z])"
                      r"|(?:^|[^a-z])(?:hik|ezviz|imou|reolink|wyze|smartlife|tuya|espressif|esp[_-])",
                      re.IGNORECASE)


def vendor_piste(vendor: Optional[str]) -> Optional[Piste]:
    if not vendor:
        return None
    low = vendor.lower()
    for pattern, kind, short in _VENDOR_RULES:
        if pattern in low:
            return Piste(kind, f"{short} (préfixe MAC)", _DETAILS[kind], strong=kind == CAMERA)
    return None


def name_piste(names: Iterable[str]) -> Optional[Piste]:
    for n in names:
        if n and _SSID_RE.search(n):
            return Piste(CAMERA, f"nom « {n} » évoquant une caméra ou un module connecté",
                         "Indice faible (le nom est libre) : identifier l'appareil.", from_name=True)
    return None


def device_piste(techno: str, vendor: Optional[str], names: Iterable[str],
                 advs: Iterable[str] = ()) -> Optional[Piste]:
    """Meilleure piste pour un appareil : traceur (BLE) d'abord, puis fabricant, puis nom."""
    names = list(names)
    if techno in ("BLE", "BT"):
        found = [p for p in (ble_piste(a) for a in advs if a) if p is not None]
        if found:
            return sorted(found, key=lambda p: (not is_separated_tracker(p), not p.strong))[0]
        return None
    return vendor_piste(vendor) or name_piste(names)


def is_separated_tracker(piste: Optional[Piste]) -> bool:
    """Traceur qui s'annonce séparé de son propriétaire (cas d'un traceur caché)."""
    return piste is not None and piste.kind == TRACEUR and piste.strong and "séparé" in piste.label.lower()
