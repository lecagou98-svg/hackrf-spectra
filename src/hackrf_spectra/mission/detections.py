"""Détections des matériels d'appoint, au format d'échange Intelliris (manifeste v2).

Une détection = un appareil vu dans une zone :

- Wi-Fi et Bluetooth : appareils de l'inventaire de la mission (Pineapple, M5StickC,
  Coconut, fichiers WiGLE), un par adresse MAC et par zone ;
- Sub-GHz : télécommandes et capteurs décodés par le Flipper Zero (``flipper-subghz.csv``),
  un par zone, fréquence, protocole et numéro de série (ou clé quand il n'y a pas de
  numéro). Les codes tournants changent de clé à chaque appui : le numéro de série
  évite d'en faire autant de détections. Le protocole est rangé en « code tournant »,
  « code fixe » ou « capteur » (``hw/subghz_id.py``), rangement indicatif ajouté au
  commentaire. Réception et identification seules : aucune copie ni réémission de code.

Le statut vaut LEGITIME pour un appareil de la liste blanche, INCONNU sinon : une
détection n'est pas un dispositif suspect en soi (voisins, appareils des occupants).
Seule exception : un traceur Bluetooth qui s'annonce SÉPARÉ de son propriétaire
(AirTag, réseau Localiser de Google, protocole DULT) est SUSPECT, sauf liste blanche.
Le balayage de niveaux du Flipper et les badges RFID ne sont pas des détections
d'émetteurs et ne sont pas exportés.
"""

from __future__ import annotations

import csv
import datetime as _dt
import re
from pathlib import Path
from typing import Iterable, Optional, Sequence

from ..hw.subghz_id import classify as classify_subghz
from ..inventory.model import DeviceWhitelistEntry, Inventory
from ..inventory.pistes import is_separated_tracker
from ..inventory.readers import BLE
from .intelliris import ISO_RE, MAX_ZONE_CHARS

FLIPPER_LOG = "flipper-subghz.csv"
FLIPPER_SOURCE = "Flipper Zero"
NO_ZONE = "Zone non indiquée"
STATUS_ORDER = {"SUSPECT": 0, "INCONNU": 1, "LEGITIME": 2}
_SERIAL_RE = re.compile(r"\bSn:\s*(0x)?([0-9A-Fa-f]+)")
_KEY_RE = re.compile(r"\bKey:\s*(0x)?([0-9A-Fa-f]+)")


def _iso(t: float) -> str:
    return _dt.datetime.fromtimestamp(t).astimezone().isoformat(timespec="seconds")


def _cut(text: str, maxlen: int) -> str:
    text = text.strip()
    return text if len(text) <= maxlen else text[:maxlen - 1].rstrip() + "…"


def _clean(entry: dict) -> dict:
    return {k: v for k, v in entry.items() if v is not None and v != ""}


def device_detections(inventory: Inventory, whitelist: Sequence[DeviceWhitelistEntry] = (),
                      zones: Optional[Iterable[str]] = None) -> list[dict]:
    """Un appareil Wi-Fi / Bluetooth par zone où il a été vu."""
    wanted = {z.strip().lower() for z in zones} if zones is not None else None
    out = []
    for d in inventory.devices():
        wl = next((e for e in whitelist if e.matches(d.mac, d.names)), None)
        by_zone: dict[str, list] = {}
        for o in d.observations:
            by_zone.setdefault(o.zone or NO_ZONE, []).append(o)
        for zone, obs in by_zone.items():
            if wanted is not None and zone.lower() not in wanted:
                continue
            part = type(d)(d.mac, d.techno, obs)
            vendor, kind = part.vendor_and_kind
            if vendor and d.techno == BLE and kind != "publique":
                vendor = f"{vendor} (préfixe, si l'adresse est publique)"
            fabricant = " ; ".join(x for x in (vendor, f"annonce {part.company}" if part.company else None) if x)
            freqs = part.freqs_mhz
            rssi = part.best_rssi
            comment = [f"adresse {kind}"] if kind else []
            piste = part.piste
            if piste is not None:
                comment.insert(0, f"piste indicative, {piste.text()}")
            if wl is not None:
                comment.insert(0, f"liste blanche : {wl.label}" if wl.label else "liste blanche")
            if len(freqs) > 1:
                comment.append("fréquences " + ", ".join(str(f) for f in freqs) + " MHz")
            out.append(_clean({
                "zone": zone[:MAX_ZONE_CHARS],
                "source": _cut(", ".join(part.sources) or "inventaire", 100),
                "technologie": d.techno,
                "identifiant": d.mac,
                "nom": _cut(" / ".join(part.names), 200) or None,
                "fabricant": _cut(fabricant, 200) or None,
                "frequenceHz": int(freqs[0] * 1_000_000) if freqs else None,
                "niveauDbm": rssi,
                "premierVu": _iso(part.first),
                "dernierVu": _iso(part.last),
                "observations": max(1, part.count),
                "statut": "LEGITIME" if wl is not None else ("SUSPECT" if is_separated_tracker(piste) else "INCONNU"),
                "commentaire": _cut(" ; ".join(comment), 500) or None,
            }))
    return out


def _parse_time(text: str) -> Optional[str]:
    text = (text or "").strip()
    if ISO_RE.match(text):
        return text
    try:
        return _dt.datetime.fromisoformat(text).astimezone().isoformat(timespec="seconds")
    except ValueError:
        return None


def _subghz_whitelisted(whitelist: Sequence[DeviceWhitelistEntry], protocol: str) -> Optional[str]:
    """Libellé si une télécommande (par nom de protocole) est en liste blanche, sinon None."""
    for w in whitelist:
        if not w.mac and w.matches("", [protocol]):
            return w.label or "liste blanche"
    return None


def flipper_detections(mission_folder: str | Path, zones: Optional[Iterable[str]] = None,
                       whitelist: Sequence[DeviceWhitelistEntry] = ()) -> list[dict]:
    """Télécommandes et capteurs décodés par le Flipper (journal ``flipper-subghz.csv``).

    Statut LEGITIME si le protocole est en liste blanche (appareil du client), INCONNU sinon.
    """
    path = Path(mission_folder) / FLIPPER_LOG
    if not path.is_file():
        return []
    wanted = {z.strip().lower() for z in zones} if zones is not None else None
    groups: dict[tuple, dict] = {}
    with open(path, newline="", encoding="utf-8-sig", errors="replace") as f:
        rows = list(csv.reader(f, delimiter=";"))
    for row in rows[1:]:
        if len(row) < 4:
            continue
        when = _parse_time(row[0])
        zone = (row[1].strip() or NO_ZONE)[:MAX_ZONE_CHARS]
        protocol = row[3].strip()
        detail = row[4].strip() if len(row) > 4 else ""
        if when is None or not protocol or (wanted is not None and zone.lower() not in wanted):
            continue
        try:
            freq_hz = int(round(float(row[2].replace(",", ".").replace(" ", "")) * 1e6))
        except ValueError:
            continue
        serial = _SERIAL_RE.search(detail)
        key = _KEY_RE.search(detail)
        ident = f"{protocol} Sn:{serial.group(2).upper()}" if serial else \
            f"{protocol} Key:{key.group(2).upper()}" if key else protocol
        wl = _subghz_whitelisted(whitelist, protocol)
        g = groups.get((zone.lower(), ident.lower(), freq_hz))
        if g is None:
            groups[(zone.lower(), ident.lower(), freq_hz)] = {
                "zone": zone, "source": FLIPPER_SOURCE, "technologie": "SUBGHZ", "identifiant": _cut(ident, 200),
                "nom": _cut(protocol, 200), "frequenceHz": freq_hz, "premierVu": when, "dernierVu": when,
                "observations": 1, "statut": "LEGITIME" if wl is not None else "INCONNU",
                "_detail": detail, "_wl": wl, "_famille": classify_subghz(protocol).label()}
        else:
            g["dernierVu"] = when
            g["observations"] += 1
            g["_detail"] = detail
    out = []
    for g in groups.values():
        detail = g.pop("_detail")
        wl = g.pop("_wl")
        famille = g.pop("_famille")
        notes = []
        if famille:
            notes.append(f"ressemble à : {famille}")
        if wl is not None:
            notes.append(f"liste blanche : {wl}")
        if detail:
            notes.append(f"dernière trame : {detail}")
        if notes:
            g["commentaire"] = _cut(" ; ".join(notes), 500)
        out.append(g)
    return out


def mission_detections(mission, zones: Optional[Iterable[str]] = None) -> list[dict]:
    """Toutes les détections de la mission (ou des ``zones`` données), triées par zone puis statut.

    Deux appareils identiques (même zone, technologie, identifiant) sont regroupés.
    """
    zones = list(zones) if zones is not None else None
    items = device_detections(mission.inventory, mission.device_whitelist, zones) + \
        flipper_detections(mission.folder, zones, mission.device_whitelist)
    merged: dict[tuple, dict] = {}
    for d in items:
        key = (d["zone"].lower(), d["technologie"], d["identifiant"].lower())
        prev = merged.get(key)
        if prev is None:
            merged[key] = d
            continue
        # Même appareil sous deux fréquences (Flipper) : on garde une seule ligne.
        prev["premierVu"] = min(prev["premierVu"], d["premierVu"])
        prev["dernierVu"] = max(prev.get("dernierVu", prev["premierVu"]), d.get("dernierVu", d["premierVu"]))
        prev["observations"] = prev.get("observations", 1) + d.get("observations", 1)
    return sorted(merged.values(), key=lambda d: (d["zone"].lower(), STATUS_ORDER.get(d["statut"], 9),
                                                  d["technologie"], -(d.get("niveauDbm") if d.get("niveauDbm") is not None else -999),
                                                  d["identifiant"]))
