"""Adresses MAC : forme normalisée, adresses privées (aléatoires) et fabricant, hors ligne.

- Fabricant par préfixe MAC (OUI de l'IEEE, blocs de 24, 28 et 36 bits), liste reprise
  de Wireshark ; fabricant BLE par l'identifiant « fabricant » des annonces (Bluetooth SIG).
  Les deux listes sont embarquées (``data/``) : aucun accès à Internet sur le terrain.
- Une adresse dont le 2ᵉ bit de poids faible du 1ᵉʳ octet vaut 1 est « administrée
  localement » : c'est le cas des MAC privées (aléatoires) des téléphones et ordinateurs
  récents. Le préfixe n'y désigne aucun fabricant.
- En Bluetooth basse consommation, une adresse peut être publique (avec OUI) ou aléatoire.
  Le fichier WiGLE ne dit pas laquelle : sans fabricant connu pour le préfixe, l'adresse
  est signalée « probablement aléatoire ».
"""

from __future__ import annotations

import gzip
import re
from functools import lru_cache
from importlib import resources
from typing import Optional

_HEX = re.compile(r"[0-9A-Fa-f]{2}")
_MAC_RE = re.compile(r"^[0-9A-Fa-f]{2}([:\-.]?[0-9A-Fa-f]{2}){5}$")


def normalize_mac(text: str) -> Optional[str]:
    """« aa-bb-cc-dd-ee-ff », « aabb.ccdd.eeff »… → « AA:BB:CC:DD:EE:FF » (None si ce n'est pas une MAC)."""
    t = (text or "").strip()
    compact = re.sub(r"[:\-.]", "", t)
    if len(compact) != 12 or not re.fullmatch(r"[0-9A-Fa-f]{12}", compact):
        return None
    if not _MAC_RE.match(t) and not re.fullmatch(r"[0-9A-Fa-f]{4}(\.[0-9A-Fa-f]{4}){2}", t):
        return None
    return ":".join(compact[i:i + 2] for i in range(0, 12, 2)).upper()


def first_octet(mac: str) -> int:
    return int(mac[:2], 16)


def is_locally_administered(mac: str) -> bool:
    """MAC « locale » : bit 0x02 du 1ᵉʳ octet (MAC privée aléatoire, ou réseau virtuel d'une box)."""
    return bool(first_octet(mac) & 0x02)


def is_multicast(mac: str) -> bool:
    return bool(first_octet(mac) & 0x01)


@lru_cache(maxsize=1)
def _oui_table() -> dict[str, str]:
    table: dict[str, str] = {}
    data = resources.files(__package__).joinpath("data/oui.tsv.gz").read_bytes()
    for line in gzip.decompress(data).decode("utf-8").splitlines():
        prefix, _, name = line.partition("\t")
        if prefix:
            table[prefix] = name
    return table


@lru_cache(maxsize=1)
def _bt_table() -> dict[int, str]:
    table: dict[int, str] = {}
    data = resources.files(__package__).joinpath("data/bt_companies.tsv.gz").read_bytes()
    for line in gzip.decompress(data).decode("utf-8").splitlines():
        value, _, name = line.partition("\t")
        if value.isdigit():
            table[int(value)] = name
    return table


def oui_vendor(mac: str) -> Optional[str]:
    """Fabricant enregistré à l'IEEE pour le préfixe de ``mac`` (bloc le plus précis d'abord)."""
    compact = mac.replace(":", "").upper()
    table = _oui_table()
    for digits in (9, 7, 6):
        name = table.get(compact[:digits])
        if name:
            return name
    return None


def bt_company(company_id) -> Optional[str]:
    """Nom du fabricant pour un identifiant Bluetooth SIG (« 76 » → « Apple, Inc. »)."""
    try:
        value = int(company_id)
    except (TypeError, ValueError):
        return None
    return _bt_table().get(value)


def describe_address(mac: str, techno: str, ble_random: Optional[bool] = None) -> tuple[Optional[str], str]:
    """Fabricant (ou None) et nature de l'adresse : « publique », « privée (aléatoire) »…

    ``techno`` : ``WIFI_AP``, ``WIFI_CLIENT``, ``BT`` ou ``BLE``. ``ble_random`` : type
    d'adresse BLE quand l'outil le donne (scanner M5StickC), sinon None.
    """
    vendor = oui_vendor(mac)
    if techno == "BLE" and ble_random is not None:
        if ble_random:
            top = first_octet(mac) >> 6
            return None, {0b11: "aléatoire statique", 0b01: "privée aléatoire (change souvent)",
                          0b00: "aléatoire non résoluble"}.get(top, "aléatoire")
        return vendor, "publique"
    if techno == "BLE":
        if vendor and not is_locally_administered(mac):
            return vendor, "publique (fabricant si l'adresse n'est pas aléatoire)"
        top = first_octet(mac) >> 6
        kind = {0b11: "aléatoire statique probable", 0b01: "privée aléatoire probable (change souvent)",
                0b00: "aléatoire non résoluble probable"}.get(top, "inconnue")
        return None, kind
    if is_locally_administered(mac):
        if techno == "WIFI_AP":
            return None, "locale (réseau virtuel ou point d'accès mobile)"
        return None, "privée (aléatoire)"
    return vendor, "publique"
