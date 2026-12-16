"""Régénère les bases hors ligne des fabricants (préfixes MAC et identifiants Bluetooth).

À lancer par un développeur quand on veut rafraîchir les listes (pas sur le terrain) :

    python tools/make_vendor_data.py manuf-data.c company_identifiers.yaml [member_uuids.yaml]

Sources :

- ``manuf-data.c`` du projet Wireshark (GPL-2.0-or-later), généré à partir des listes
  publiques de l'IEEE (MA-L/OUI 24 bits, MA-M 28 bits, MA-S 36 bits) :
  https://gitlab.com/wireshark/wireshark/-/raw/master/epan/manuf-data.c
- ``company_identifiers.yaml`` du Bluetooth SIG (identifiants « fabricant » des annonces BLE) :
  https://bitbucket.org/bluetooth-SIG/public/raw/main/assigned_numbers/company_identifiers/company_identifiers.yaml
- ``member_uuids.yaml`` du Bluetooth SIG (services 16 bits des membres : 0xFEED Tile,
  0xFD5A Samsung…), facultatif :
  https://bitbucket.org/bluetooth-SIG/public/raw/main/assigned_numbers/uuids/member_uuids.yaml

Résultat : ``src/hackrf_spectra/inventory/data/oui.tsv.gz`` (préfixe hexadécimal, tabulation,
nom), ``bt_companies.tsv.gz`` (identifiant décimal, tabulation, nom) et
``bt_member_uuids.tsv.gz`` (service 16 bits en décimal, tabulation, nom).
"""

from __future__ import annotations

import gzip
import re
import sys
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "src" / "hackrf_spectra" / "inventory" / "data"
ROW = re.compile(r'\{\s*\{\s*(0x[^{}]*)\}\s*,\s*"((?:[^"\\]|\\.)*)"\s*,\s*"((?:[^"\\]|\\.)*)"\s*\}')
TABLES = {"global_manuf_oui24_table": 6, "global_manuf_oui28_table": 7, "global_manuf_oui36_table": 9}


def _unescape(s: str) -> str:
    return re.sub(r"\\(.)", r"\1", s).replace("\t", " ").strip()


def parse_manuf(text: str) -> list[tuple[str, str]]:
    rows: list[tuple[str, str]] = []
    for table, digits in TABLES.items():
        start = text.index(table)
        end = text.index("};", start)
        for m in ROW.finditer(text, start, end):
            octets = [int(x, 16) for x in m.group(1).replace(" ", "").split(",") if x]
            prefix = "".join(f"{o:02X}" for o in octets)[:digits]
            name = _unescape(m.group(3)) or _unescape(m.group(2))
            rows.append((prefix, name))
    return rows


def parse_bt(text: str) -> list[tuple[int, str]]:
    rows = []
    for m in re.finditer(r"value:\s*0x([0-9A-Fa-f]+)\s*\n\s*name:\s*'((?:[^']|'')*)'", text):
        rows.append((int(m.group(1), 16), m.group(2).replace("''", "'").strip()))
    return sorted(rows)


def parse_member_uuids(text: str) -> list[tuple[int, str]]:
    rows = []
    for m in re.finditer(r"uuid:\s*0x([0-9A-Fa-f]{4})\s*\n\s*name:\s*(.+)", text):
        name = m.group(2).strip()
        if len(name) >= 2 and name[0] == name[-1] and name[0] in "'\"":
            name = name[1:-1]
        rows.append((int(m.group(1), 16), name.strip()))
    return sorted(rows)


def main(argv: list[str]) -> int:
    if len(argv) not in (3, 4):
        print(__doc__)
        return 2
    oui = parse_manuf(Path(argv[1]).read_text(encoding="utf-8"))
    bt = parse_bt(Path(argv[2]).read_text(encoding="utf-8"))
    if len(oui) < 30000 or len(bt) < 3000:
        print(f"listes trop courtes ({len(oui)} préfixes, {len(bt)} identifiants) : fichiers sources incomplets ?")
        return 1
    OUT.mkdir(parents=True, exist_ok=True)
    with gzip.open(OUT / "oui.tsv.gz", "wt", encoding="utf-8", compresslevel=9) as f:
        for prefix, name in oui:
            f.write(f"{prefix}\t{name}\n")
    with gzip.open(OUT / "bt_companies.tsv.gz", "wt", encoding="utf-8", compresslevel=9) as f:
        for value, name in bt:
            f.write(f"{value}\t{name}\n")
    if len(argv) == 4:
        members = parse_member_uuids(Path(argv[3]).read_text(encoding="utf-8"))
        if len(members) < 500:
            print(f"liste des services trop courte ({len(members)}) : fichier source incomplet ?")
            return 1
        with gzip.open(OUT / "bt_member_uuids.tsv.gz", "wt", encoding="utf-8", compresslevel=9) as f:
            for value, name in members:
                f.write(f"{value}\t{name}\n")
    print(f"{len(oui)} préfixes MAC, {len(bt)} identifiants Bluetooth écrits dans {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
