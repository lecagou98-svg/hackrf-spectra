"""Lecture des détections de Kismet (https://www.kismetwireless.net) → observations horodatées.

Trois formes, vérifiées sur un serveur Kismet 2026-10-R1 alimenté par des captures simulées :

- **journal ``.kismet``** (base SQLite, tables ``devices``, ``packets`` et ``data``) : la
  meilleure source, car chaque trame y est datée ;
- **JSON ou ekjson** des appareils (``/devices/…/devices.json``, ``kismetdb_dump_devices``) :
  une première et une dernière heure par appareil seulement ;
- **relevé en direct** enregistré par ``hw/kismet.py`` (en-tête ``hackrf-spectra-kismet``) :
  une observation à chaque fois qu'un appareil est réentendu.

Deux pièges de Kismet, vus lors des essais :

- il liste aussi des adresses qu'il n'a **jamais reçues par radio** : appareils filaires derrière
  une box (« Wi-Fi Bridged ») et simples destinataires d'une trame (sans niveau de signal). Ils
  sont écartés et comptés, sinon ils passeraient pour des émetteurs de la pièce ;
- une trame relayée par une box porte l'adresse du client d'origine. Dans le journal, on relit
  donc la trame elle-même pour connaître son véritable émetteur.
"""

from __future__ import annotations

import json
import re
import sqlite3
from collections import Counter
from pathlib import Path
from typing import Iterable, Optional

from .pistes import ble_piste
from .readers import (BLE, BT, DLT_IEEE802_11, DLT_IEEE802_11_RADIO, WIFI_AP, WIFI_CLIENT, InventoryFileError,
                      Observation, PcapAggregator, ReadResult)
from .vendors import is_multicast, normalize_mac

SOURCE_KISMET = "Kismet"
LIVE_FORMAT = "hackrf-spectra-kismet"
SQLITE_MAGIC = b"SQLite format 3\x00"
BUCKET_S = 30.0      # une observation par appareil et par tranche, dans un journal .kismet

_BASE = "kismet.device.base."
_WIFI, _BTLE, _BT = "IEEE802.11", "BTLE", "Bluetooth"
_BT_PHYS = (_BTLE, _BT)
_UUID16 = re.compile(r"^(?:0x|0000)?([0-9a-f]{4})(?:-0000-1000-8000-00805f9b34fb)?$", re.IGNORECASE)
# Traceur reconnu par Kismet → service 16 bits (Bluetooth SIG), si l'annonce n'en donne pas la liste.
_TRACKER_UUID = {"samsung_smarttag": 0xFD5A, "tile": 0xFEED, "chipolo": 0xFE33}


# -- champs d'un appareil --------------------------------------------------------------------
def _sub(d: dict, *path: str):
    """Champ imbriqué, ou remonté au premier niveau par la « simplification » de l'API."""
    cur = d
    for key in path:
        if not isinstance(cur, dict) or key not in cur:
            return d.get(path[-1])
        cur = cur[key]
    return cur


def _num(v) -> Optional[float]:
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and v else None


def _text(v) -> str:
    return v.strip() if isinstance(v, str) else ""


def _records(v) -> list[dict]:
    """Liste (ou dictionnaire, selon la version de Kismet) d'enregistrements."""
    values = v.values() if isinstance(v, dict) else v if isinstance(v, list) else []
    return [x for x in values if isinstance(x, dict)]


def _ssid(dev: dict, field: str, prefix: str) -> str:
    """Dernier SSID non vide de la liste annoncée ou recherchée."""
    found = [(_num(r.get(prefix + "last_time")) or 0, _text(r.get(prefix + "ssid")))
             for r in _records(_sub(dev, "dot11.device", field))]
    return max(((t, s) for t, s in found if s), default=(0, ""))[1]


def _signal(dev: dict) -> Optional[int]:
    """Dernier niveau reçu, en dBm (None si Kismet n'en a pas, ou pas en dBm)."""
    sig = dev.get(_BASE + "signal")
    if not isinstance(sig, dict) or sig.get("kismet.common.signal.type", "dbm") != "dbm":
        return None
    v = _num(sig.get("kismet.common.signal.last_signal"))
    return int(v) if v is not None else None


def _bt_field(dev: dict, name: str):
    for parent in ("btle.device", "bluetooth.device"):
        v = _sub(dev, parent, f"{parent}.{name}")
        if v not in (None, 0, "", [], {}):
            return v
    return None


def _company(dev: dict) -> Optional[int]:
    text = _text(_bt_field(dev, "manuf_company_id"))
    try:
        return int(text, 16) if text else None
    except ValueError:
        return None


def _adv(dev: dict) -> str:
    """Annonce BLE **reconstituée** (hexadécimal) avec ce que Kismet en garde.

    Kismet ne rend pas l'annonce brute, mais l'identifiant et les données du fabricant, les
    services, et pour un traceur son état. Les remettre sous forme d'annonce permet de
    réutiliser la reconnaissance des traceurs déjà faite pour le M5StickC.
    """
    out = b""
    company = _company(dev)
    if company is not None:
        try:
            data = bytes.fromhex(_text(_bt_field(dev, "manuf_data")))
        except ValueError:
            data = b""
        out += bytes([len(data) + 3, 0xFF]) + company.to_bytes(2, "little") + data if len(data) <= 250 else b""
    uuids = []
    for field in ("service_uuid_vec", "service_uuid_strs"):
        values = _bt_field(dev, field)
        for u in values if isinstance(values, list) else []:
            m = _UUID16.match(str(u))
            if m and int(m.group(1), 16) not in uuids:
                uuids.append(int(m.group(1), 16))
    tracker = _bt_field(dev, "tracker")
    if isinstance(tracker, dict):
        def info(name: str) -> int:
            return int(_num(tracker.get(f"btle.device.tracker.{name}",
                                        tracker.get(f"bluetooth.device.tracker.{name}"))) or 0) & 0xFF
        kind = tracker.get("btle.device.tracker.type", tracker.get("bluetooth.device.tracker.type"))
        if kind == "google_fmdn":
            out += bytes([4, 0x16, 0xAA, 0xFE, info("state")])
        elif kind == "dult":
            out += bytes([5, 0x16, 0xB2, 0xFC, info("network_id"), info("state")])
        elif kind in _TRACKER_UUID and ble_piste((out + _uuid_block(uuids)).hex()) is None:
            uuids.append(_TRACKER_UUID[kind])
    return (out + _uuid_block(uuids)).hex().upper()


def _uuid_block(uuids: list[int]) -> bytes:
    uuids = uuids[:100]
    return bytes([1 + 2 * len(uuids), 0x03]) + b"".join(u.to_bytes(2, "little") for u in uuids) if uuids else b""


# -- un appareil → modèle d'observation --------------------------------------------------------
WIRED, UNHEARD, OTHER = "filaire", "jamais reçu", "autre"


def _template(dev: dict, wifi_has_signal: bool) -> tuple[Optional[Observation], str]:
    """(observation sans heure, motif de rejet). L'appelant fixe ``t``."""
    mac = normalize_mac(_text(dev.get(_BASE + "macaddr")))
    phy, kind = _text(dev.get(_BASE + "phyname")), _text(dev.get(_BASE + "type"))
    if phy != _WIFI and phy not in _BT_PHYS:
        return None, OTHER
    if mac is None or is_multicast(mac) and phy == _WIFI or mac == "00:00:00:00:00:00":
        return None, UNHEARD
    rssi = _signal(dev)
    if phy == _WIFI:
        ap = kind in ("Wi-Fi AP", "Wi-Fi WDS AP", "Wi-Fi S1G AP")
        if kind == "Wi-Fi Bridged":
            return None, WIRED
        if not ap and rssi is None and wifi_has_signal:
            return None, UNHEARD
        khz = _num(dev.get(_BASE + "frequency"))
        m = re.match(r"\d+", _text(dev.get(_BASE + "channel")))
        bssid = None
        if not ap:
            bssid = normalize_mac(_text(_sub(dev, "dot11.device", "dot11.device.last_bssid")))
            if bssid in (mac, "00:00:00:00:00:00", "FF:FF:FF:FF:FF:FF"):
                bssid = None
        name = (_ssid(dev, "dot11.device.advertised_ssid_map", "dot11.advertisedssid.") if ap else
                _ssid(dev, "dot11.device.probed_ssid_map", "dot11.probedssid."))
        return Observation(mac, WIFI_AP if ap else WIFI_CLIENT, 0.0, rssi, name,
                           round(khz / 1000) if khz else None, int(m.group()) if m else None, ap=bssid), ""
    ble = phy == _BTLE or kind.startswith("BTLE")
    name = _text(dev.get(_BASE + "name"))
    return Observation(mac, BLE if ble else BT, 0.0, rssi, "" if normalize_mac(name) else name,
                       fabricant_id=_company(dev),
                       ble_aleatoire=True if ble and _bt_field(dev, "random_address_type") else None,
                       adv=_adv(dev) if ble else ""), ""


def _at(model: Observation, t: float, rssi: Optional[int], nombre: int = 1) -> Observation:
    return Observation(model.mac, model.techno, t, rssi, model.nom, model.freq_mhz, model.canal, model.fabricant_id,
                       model.ap, nombre, ble_aleatoire=model.ble_aleatoire, adv=model.adv)


class _Rejects:
    """Compte par adresse ce qui est écarté, pour le dire dans le compte rendu."""

    def __init__(self) -> None:
        self.by_reason: dict[str, set[str]] = {WIRED: set(), UNHEARD: set()}
        self.other: dict[str, set[str]] = {}

    def add(self, dev: dict, reason: str) -> None:
        mac = str(dev.get(_BASE + "macaddr"))
        if reason == OTHER:
            self.other.setdefault(_text(dev.get(_BASE + "phyname")) or "inconnu", set()).add(mac)
        else:
            self.by_reason[reason].add(mac)

    def report(self, res: ReadResult) -> None:
        wired, unheard = len(self.by_reason[WIRED]), len(self.by_reason[UNHEARD])
        if wired:
            res.notes.append(f"{wired} appareil(s) filaire(s) vu(s) derrière une box, écarté(s) : ils n'émettent "
                             "pas en Wi-Fi.")
        if unheard:
            res.notes.append(f"{unheard} adresse(s) citée(s) mais jamais reçue(s) par radio, écartée(s).")
        if self.other:
            counts = Counter({k: len(v) for k, v in self.other.items()})
            res.notes.append("Autres radios non importées : " +
                             ", ".join(f"{k} ({n})" for k, n in counts.most_common()) + ".")
        res.ignored_rows += wired + unheard + sum(len(v) for v in self.other.values())


def _wifi_has_signal(devices: Iterable[dict]) -> bool:
    return any(d.get(_BASE + "phyname") == _WIFI and _signal(d) is not None for d in devices)


# -- JSON des appareils ------------------------------------------------------------------------
def is_device(d) -> bool:
    return isinstance(d, dict) and _BASE + "macaddr" in d


def read_kismet_devices(devices: list, clock_offset_s: float = 0.0) -> ReadResult:
    """Export JSON : deux observations par appareil (première et dernière heure)."""
    res, rejects = ReadResult(SOURCE_KISMET), _Rejects()
    devices = [d for d in devices if is_device(d)]
    has_signal = _wifi_has_signal(devices)
    for dev in devices:
        model, reason = _template(dev, has_signal)
        if model is None:
            rejects.add(dev, reason)
            continue
        first, last = _num(dev.get(_BASE + "first_time")), _num(dev.get(_BASE + "last_time"))
        if last is None:
            res.ignored_rows += 1
            continue
        if first is not None and first < last:
            res.observations.append(_at(model, first - clock_offset_s, None))
        res.observations.append(_at(model, last - clock_offset_s, model.rssi))
    if res.observations:
        res.notes.append("Ce JSON ne donne que la première et la dernière heure de chaque appareil : le fichier "
                         ".kismet est plus précis.")
    rejects.report(res)
    return res


def read_kismet_live(doc: dict, clock_offset_s: float = 0.0) -> ReadResult:
    """Relevé en direct : une observation par appareil à chaque « vu à » nouveau."""
    res, rejects = ReadResult(SOURCE_KISMET), _Rejects()
    polls = [p for p in doc.get("releves") or [] if isinstance(p, dict)]
    polls = [[d for d in p.get("devices") or [] if is_device(d)] for p in polls]
    has_signal = any(_wifi_has_signal(p) for p in polls)
    seen: dict[tuple[str, str], float] = {}
    accepted: set[str] = set()
    refused: list[tuple[dict, str]] = []
    for devices in polls:
        for dev in devices:
            model, reason = _template(dev, has_signal)
            last = _num(dev.get(_BASE + "last_time"))
            if model is None:
                refused.append((dev, reason))
                continue
            accepted.add(str(dev.get(_BASE + "macaddr")))
            key = (model.mac, model.techno)
            if last is None or last <= seen.get(key, 0.0):
                continue
            seen[key] = last
            res.observations.append(_at(model, last - clock_offset_s, model.rssi))
    for dev, reason in refused:      # un appareil d'abord cité puis reçu n'est pas un rejet
        if str(dev.get(_BASE + "macaddr")) not in accepted:
            rejects.add(dev, reason)
    rejects.report(res)
    return res


def parse_kismet_text(text: str, clock_offset_s: float = 0.0) -> Optional[ReadResult]:
    """Lit un JSON ou ekjson de Kismet ; None si le texte n'en est pas un."""
    if '"' + _BASE not in text and LIVE_FORMAT not in text[:200]:
        return None
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        rows = []
        for line in text.splitlines():
            if line.strip():
                try:
                    rows.append(json.loads(line))
                except json.JSONDecodeError as exc:
                    raise InventoryFileError(f"JSON Kismet illisible : {exc}") from exc
        data = rows
    if isinstance(data, dict) and data.get("format") == LIVE_FORMAT:
        return read_kismet_live(data, clock_offset_s)
    if is_device(data):
        data = [data]
    if isinstance(data, list) and any(is_device(d) for d in data):
        return read_kismet_devices(data, clock_offset_s)
    return None


# -- journal .kismet -----------------------------------------------------------------------------
def read_kismetdb(path: Path, clock_offset_s: float = 0.0, bucket_s: float = BUCKET_S) -> ReadResult:
    """Journal SQLite de Kismet, ouvert en lecture seule."""
    con = None
    try:
        con = sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)
        tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if not {"KISMET", "devices"} <= tables:
            raise InventoryFileError("base SQLite qui n'est pas un journal Kismet")
        return _read_db(con, tables, clock_offset_s, bucket_s)
    except sqlite3.Error as exc:
        raise InventoryFileError(f"journal Kismet illisible ({exc}) : arrêtez Kismet avant de copier le "
                                 "fichier .kismet") from exc
    finally:
        if con is not None:
            con.close()


def _read_db(con: sqlite3.Connection, tables: set[str], clock_offset_s: float, bucket_s: float) -> ReadResult:
    res, rejects = ReadResult(SOURCE_KISMET), _Rejects()
    devices = []
    for (blob,) in con.execute("SELECT device FROM devices"):
        try:
            dev = json.loads(blob.decode("utf-8", "replace") if isinstance(blob, bytes) else blob)
        except (TypeError, ValueError):
            dev = None
        if is_device(dev):
            devices.append(dev)
        else:
            res.ignored_rows += 1

    # Wi-Fi : la trame enregistrée dit qui a réellement émis.
    wifi: dict[int, PcapAggregator] = {}
    bt: dict[str, dict[int, list]] = {}     # MAC → tranche → [heure, meilleur niveau, nombre]

    def add_bt(mac_text, t: float, signal) -> None:
        mac = normalize_mac(str(mac_text or ""))
        if mac is None:
            return
        t -= clock_offset_s
        level = int(signal) if signal else None
        group = bt.setdefault(mac, {}).setdefault(int(t // bucket_s), [t, level, 0])
        group[2] += 1
        if level is not None and (group[1] is None or level > group[1]):
            group[1] = level

    if "packets" in tables:
        for sec, usec, dlt, raw in con.execute(
                "SELECT ts_sec, ts_usec, dlt, packet FROM packets WHERE phyname = ? AND error = 0", (_WIFI,)):
            if raw and dlt in (DLT_IEEE802_11, DLT_IEEE802_11_RADIO):
                if dlt not in wifi:
                    wifi[dlt] = PcapAggregator(dlt, clock_offset_s, bucket_s)
                wifi[dlt].add(sec + usec / 1e6, bytes(raw))
        for row in con.execute("SELECT sourcemac, ts_sec + ts_usec / 1e6, signal FROM packets "
                               "WHERE phyname IN (?, ?) AND error = 0", _BT_PHYS):
            add_bt(*row)
    if "data" in tables:
        for row in con.execute("SELECT devmac, ts_sec + ts_usec / 1e6, signal FROM data "
                               "WHERE phyname IN (?, ?)", _BT_PHYS):
            add_bt(*row)

    for agg in wifi.values():
        res.observations.extend(agg.observations())
    heard = {o.mac for o in res.observations}
    has_signal = _wifi_has_signal(devices)
    undated = 0
    for dev in devices:
        model, reason = _template(dev, has_signal)
        mac = normalize_mac(_text(dev.get(_BASE + "macaddr")))
        if dev.get(_BASE + "phyname") == _WIFI and mac in heard:
            continue
        if model is None:
            rejects.add(dev, reason)
            continue
        groups = [] if model.techno in (WIFI_AP, WIFI_CLIENT) else bt.get(mac, {}).values()
        if groups:
            res.observations.extend(_at(model, t, level, n) for t, level, n in groups)
            continue
        first, last = _num(dev.get(_BASE + "first_time")), _num(dev.get(_BASE + "last_time"))
        if last is None:
            res.ignored_rows += 1
            continue
        undated += 1
        if first is not None and first < last:
            res.observations.append(_at(model, first - clock_offset_s, None))
        res.observations.append(_at(model, last - clock_offset_s, model.rssi))
    if undated:
        res.notes.append(f"{undated} appareil(s) sans trame enregistrée : première et dernière heure seulement.")
    rejects.report(res)
    res.observations.sort(key=lambda o: o.t)
    return res
