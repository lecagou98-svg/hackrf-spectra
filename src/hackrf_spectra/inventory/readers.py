"""Lecture des fichiers des autres outils (réception seule) → observations horodatées.

Formats pris en charge (vérifiés sur la documentation ou le code source des outils) :

- **WiFi Pineapple Mark VII** : JSON des résultats Recon (``APResults`` avec leurs
  ``clients``, ``UnassociatedClientResults``, ``OutOfRangeClientResults`` ; variante
  ``ReconResult`` de l'outil de rapport). ``last_seen`` en secondes Unix.
- **WiFi Coconut** : fichier pcap écrit par ``wifi_coconut --pcap=…`` (en-tête radiotap
  avec signal et canal, ou 802.11 seul avec ``--plain-dot11``).
- **Appli WiGLE (Android)** et journaux WiGLE (Pineapple Pager avec GPS) : CSV
  ``WigleWifi-1.x`` ; ``FirstSeen`` en UTC ; ``Type`` WIFI, BT, BLE, ou cellule
  (GSM, CDMA, WCDMA, LTE, NR) : les cellules sont les antennes-relais de l'opérateur
  vues par le téléphone, pas des appareils de la pièce ; elles sont comptées et écartées.
- **Kismet** : journal ``.kismet``, JSON des appareils, relevé en direct (module ``kismet``).

Chaque observation porte l'heure Unix (UTC). Le décalage d'horloge de l'outil
(``clock_offset_s`` : de combien son horloge avance) est retiré à la lecture.
"""

from __future__ import annotations

import csv
import datetime as _dt
import io
import json
import struct
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from .vendors import is_multicast, normalize_mac

WIFI_AP = "WIFI_AP"
WIFI_CLIENT = "WIFI_CLIENT"
BT = "BT"
BLE = "BLE"
TECHNO_LABELS = {WIFI_AP: "Wi-Fi (point d'accès)", WIFI_CLIENT: "Wi-Fi (appareil client)",
                 BT: "Bluetooth classique", BLE: "Bluetooth basse conso. (BLE)"}
CELL_TYPES = {"GSM", "CDMA", "WCDMA", "LTE", "NR"}

SOURCE_PINEAPPLE = "Pineapple Recon"
SOURCE_COCONUT = "WiFi Coconut"
SOURCE_WIGLE = "WiGLE"
SOURCE_M5STICK = "Scanner M5StickC"
SOURCE_ESP32C5 = "Scanner ESP32-C5"
SCANNER_FORMAT = "hackrf-spectra-scanner"

# Une trame pcap sur mille ne doit pas faire une observation : on regroupe par appareil et par tranche.
PCAP_BUCKET_S = 10.0
MAX_FILE_BYTES = 2 * 1024 ** 3


class InventoryFileError(ValueError):
    """Fichier illisible ou d'un format non reconnu."""


@dataclass
class Observation:
    mac: str
    techno: str
    t: float                      # heure Unix (UTC), horloge corrigée
    rssi: Optional[int] = None    # dBm
    nom: str = ""                 # SSID, nom BLE, SSID recherché par un client
    freq_mhz: Optional[int] = None
    canal: Optional[int] = None
    fabricant_id: Optional[int] = None   # identifiant Bluetooth SIG (annonces BLE)
    ap: Optional[str] = None      # point d'accès d'un client Wi-Fi
    nombre: int = 1               # trames regroupées (pcap)
    zone: str = ""                # renseignés à l'import dans la mission
    source: str = ""
    ble_aleatoire: Optional[bool] = None  # type d'adresse BLE, si l'outil le donne
    adv: str = ""                 # annonce BLE brute en hexadécimal (scanner M5StickC, firmware v2)

    def to_json(self) -> dict:
        d = {"mac": self.mac, "techno": self.techno, "t": round(self.t, 1)}
        for k in ("rssi", "freq_mhz", "canal", "fabricant_id", "ap"):
            v = getattr(self, k)
            if v is not None:
                d[k] = v
        if self.nom:
            d["nom"] = self.nom
        if self.nombre != 1:
            d["nombre"] = self.nombre
        d["zone"], d["source"] = self.zone, self.source
        if self.ble_aleatoire is not None:
            d["ble_aleatoire"] = self.ble_aleatoire
        if self.adv:
            d["adv"] = self.adv
        return d

    @classmethod
    def from_json(cls, d: dict) -> "Observation":
        return cls(mac=d["mac"], techno=d["techno"], t=float(d["t"]), rssi=d.get("rssi"), nom=d.get("nom", ""),
                   freq_mhz=d.get("freq_mhz"), canal=d.get("canal"), fabricant_id=d.get("fabricant_id"),
                   ap=d.get("ap"), nombre=int(d.get("nombre", 1)), zone=d.get("zone", ""),
                   source=d.get("source", ""), ble_aleatoire=d.get("ble_aleatoire"), adv=d.get("adv", ""))


@dataclass
class ReadResult:
    source: str
    observations: list[Observation] = field(default_factory=list)
    ignored_cells: int = 0
    ignored_rows: int = 0
    notes: list[str] = field(default_factory=list)


# ---------------------------------------------------------------------------------------------
def wifi_channel_to_mhz(channel: Optional[int]) -> Optional[int]:
    """Canal Wi-Fi → fréquence centrale (2,4 et 5 GHz ; None si inconnu ou 6 GHz ambigu)."""
    if channel is None or channel <= 0:
        return None
    if channel == 14:
        return 2484
    if channel <= 13:
        return 2407 + 5 * channel
    if 32 <= channel <= 177:
        return 5000 + 5 * channel
    return None


def _int(v) -> Optional[int]:
    if v is None or v == "" or isinstance(v, bool):
        return None
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return None


def _epoch(v) -> Optional[float]:
    """Secondes Unix (ou millisecondes), ou date texte ISO / « AAAA-MM-JJ HH:MM:SS » (UTC si sans fuseau)."""
    if v is None or v == "" or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        x = float(v)
    else:
        s = str(v).strip()
        try:
            x = float(s)
        except ValueError:
            try:
                d = _dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
            except ValueError:
                return None
            if d.tzinfo is None:
                d = d.replace(tzinfo=_dt.timezone.utc)
            return d.timestamp()
    if x <= 0:
        return None
    return x / 1000.0 if x > 1e11 else x


# -- Pineapple Mark VII -----------------------------------------------------------------------
def read_pineapple_json(data: dict, clock_offset_s: float = 0.0, file_time: Optional[float] = None) -> ReadResult:
    res = ReadResult(SOURCE_PINEAPPLE)
    root = data.get("ReconResult", data) if isinstance(data, dict) else None
    if not isinstance(root, dict) or "APResults" not in root:
        raise InventoryFileError("JSON sans « APResults » : ce n'est pas un export Recon du Pineapple")
    no_time = 0

    def when(v) -> Optional[float]:
        nonlocal no_time
        t = _epoch(v)
        if t is not None:
            return t - clock_offset_s
        no_time += 1
        return file_time  # heure de l'ordinateur : pas de correction

    def add_client(c: dict, ap_mac: Optional[str], channel: Optional[int]) -> None:
        mac = normalize_mac(str(c.get("client_mac", "")))
        t = when(c.get("last_seen"))
        if mac is None or t is None:
            res.ignored_rows += 1
            return
        ch = _int(c.get("ap_channel")) or channel
        res.observations.append(Observation(mac, WIFI_CLIENT, t, None, "", wifi_channel_to_mhz(ch), ch, ap=ap_mac))

    for ap in root.get("APResults") or []:
        if not isinstance(ap, dict):
            continue
        mac = normalize_mac(str(ap.get("bssid", "")))
        ch = _int(ap.get("channel"))
        t = when(ap.get("last_seen"))
        if mac is None or t is None:
            res.ignored_rows += 1
        else:
            ssid = "" if ap.get("hidden") else str(ap.get("ssid") or "")
            res.observations.append(Observation(mac, WIFI_AP, t, _int(ap.get("signal")), ssid,
                                                wifi_channel_to_mhz(ch), ch))
        for c in ap.get("clients") or []:
            if isinstance(c, dict):
                add_client(c, mac, ch)
    for key in ("UnassociatedClientResults", "OutOfRangeClientResults", "UnassociatedResult", "OutOfRangeResult"):
        for c in root.get(key) or []:
            if isinstance(c, dict):
                ap_mac = normalize_mac(str(c.get("ap_mac", ""))) if c.get("ap_mac") else None
                if ap_mac == "FF:FF:FF:FF:FF:FF":
                    ap_mac = None
                add_client(c, ap_mac, None)
    if no_time:
        res.notes.append(f"{no_time} élément(s) sans heure « last_seen » : heure du fichier utilisée.")
    return res


# -- WiGLE CSV ----------------------------------------------------------------------------------
def read_wigle_csv(text: str, clock_offset_s: float = 0.0) -> ReadResult:
    lines = text.splitlines()
    if not lines or not lines[0].startswith("WigleWifi-"):
        raise InventoryFileError("CSV sans en-tête « WigleWifi-… » : ce n'est pas un fichier WiGLE")
    res = ReadResult(SOURCE_WIGLE)
    reader = csv.DictReader(io.StringIO("\n".join(lines[1:])))
    if not reader.fieldnames or "MAC" not in reader.fieldnames or "FirstSeen" not in reader.fieldnames:
        raise InventoryFileError("fichier WiGLE sans colonnes « MAC » et « FirstSeen »")
    for row in reader:
        kind = (row.get("Type") or "WIFI").strip().upper()
        if kind in CELL_TYPES:
            res.ignored_cells += 1
            continue
        mac = normalize_mac(row.get("MAC") or "")
        t = _epoch(row.get("FirstSeen"))
        if mac is None or t is None or kind not in ("WIFI", "BT", "BLE"):
            res.ignored_rows += 1
            continue
        techno = {"WIFI": WIFI_AP, "BT": BT, "BLE": BLE}[kind]
        ch = _int(row.get("Channel"))
        freq = _int(row.get("Frequency"))
        if techno == WIFI_AP and not freq:
            freq = wifi_channel_to_mhz(ch)
        mfgr = _int(row.get("MfgrId")) if techno in (BT, BLE) else None
        res.observations.append(Observation(mac, techno, t - clock_offset_s, _int(row.get("RSSI")),
                                            (row.get("SSID") or "").strip(),
                                            freq if techno == WIFI_AP else None,
                                            ch if techno == WIFI_AP else None, mfgr or None))
    if res.ignored_cells:
        res.notes.append(f"{res.ignored_cells} ligne(s) d'antennes-relais (4G/5G…) écartées : ce sont les "
                         "antennes de l'opérateur vues par le téléphone, pas des appareils de la pièce.")
    return res


# -- pcap (WiFi Coconut) -------------------------------------------------------------------------
DLT_IEEE802_11 = 105
DLT_IEEE802_11_RADIO = 127
# Champs radiotap 0 à 5 : (alignement, taille). On s'arrête au signal (bit 5).
_RT_FIELDS = [(8, 8), (1, 1), (1, 1), (2, 4), (2, 2), (1, 1)]


def _radiotap(buf: bytes) -> tuple[int, Optional[int], Optional[int], bool]:
    """Longueur de l'en-tête, signal (dBm), fréquence (MHz), présence d'un FCS en fin de trame."""
    if len(buf) < 8:
        raise ValueError
    _ver, _pad, length = struct.unpack_from("<BBH", buf, 0)
    present_words = []
    off = 4
    while True:
        (word,) = struct.unpack_from("<I", buf, off)
        present_words.append(word)
        off += 4
        if not word & 0x80000000:
            break
    present = present_words[0]
    rssi = freq = None
    fcs = False
    for bit, (align, size) in enumerate(_RT_FIELDS):
        if not present & (1 << bit):
            continue
        off = (off + align - 1) & ~(align - 1)
        if off + size > length:
            break
        if bit == 1:
            fcs = bool(buf[off] & 0x10)
        elif bit == 3:
            freq = struct.unpack_from("<H", buf, off)[0] or None
        elif bit == 5:
            rssi = struct.unpack_from("<b", buf, off)[0]
        off += size
    return length, rssi, freq, fcs


def _ssid(body: bytes) -> str:
    off = 0
    while off + 2 <= len(body):
        tag, ln = body[off], body[off + 1]
        if tag == 0:
            raw = body[off + 2:off + 2 + ln]
            if not raw or all(b == 0 for b in raw):
                return ""
            return raw.decode("utf-8", errors="replace")
        off += 2 + ln
    return ""


def _mac(b: bytes) -> str:
    return ":".join(f"{x:02X}" for x in b)


def _parse_dot11(frame: bytes) -> list[tuple[str, str, str, Optional[str]]]:
    """(mac, techno, nom, ap) des émetteurs identifiables dans une trame 802.11."""
    if len(frame) < 10:
        return []
    fc = frame[0] | (frame[1] << 8)
    ftype, subtype = (fc >> 2) & 3, (fc >> 4) & 0xF
    to_ds, from_ds = bool(fc & 0x0100), bool(fc & 0x0200)
    if ftype == 0 and len(frame) >= 24:  # gestion
        a2, a3 = _mac(frame[10:16]), _mac(frame[16:22])
        if subtype in (8, 5):  # balise, réponse de sondage : point d'accès
            return [(a2, WIFI_AP, _ssid(frame[36:]), None)]
        if subtype == 4:  # demande de sondage : client (SSID recherché)
            return [(a2, WIFI_CLIENT, _ssid(frame[24:]), None)]
        if a2 == a3:
            return [(a2, WIFI_AP, "", None)]
        return [(a2, WIFI_CLIENT, "", a3)]
    if ftype == 2 and len(frame) >= 24:  # données
        a1, a2 = _mac(frame[4:10]), _mac(frame[10:16])
        if to_ds and not from_ds:
            return [(a2, WIFI_CLIENT, "", a1)]
        if from_ds and not to_ds:
            return [(a2, WIFI_AP, "", None)]
        if not to_ds and not from_ds:
            a3 = _mac(frame[16:22])
            return [(a2, WIFI_AP if a2 == a3 else WIFI_CLIENT, "", None if a2 == a3 else a3)]
    return []


class PcapAggregator:
    """Regroupe les trames 802.11 en observations (un appareil par tranche de ``bucket_s``)."""

    def __init__(self, linktype: int, clock_offset_s: float = 0.0, bucket_s: float = PCAP_BUCKET_S):
        if linktype not in (DLT_IEEE802_11, DLT_IEEE802_11_RADIO):
            raise InventoryFileError(f"capture pcap de type {linktype} : seules les captures Wi-Fi 802.11 "
                                     "(radiotap) sont lues")
        self.linktype = linktype
        self.clock_offset_s = clock_offset_s
        self.bucket_s = bucket_s
        self.groups: dict[tuple[str, str, int], Observation] = {}
        self.bad = 0
        self.frames = 0

    def add(self, t: float, pkt: bytes) -> None:
        self.frames += 1
        t -= self.clock_offset_s
        rssi = freq = None
        frame = pkt
        if self.linktype == DLT_IEEE802_11_RADIO:
            try:
                hlen, rssi, freq, fcs = _radiotap(pkt)
            except (struct.error, ValueError):
                self.bad += 1
                return
            frame = pkt[hlen:]
            if fcs and len(frame) >= 4:
                frame = frame[:-4]
        for mac, techno, name, ap in _parse_dot11(frame):
            if is_multicast(mac):
                continue
            key = (mac, techno, int(t // self.bucket_s))
            obs = self.groups.get(key)
            if obs is None:
                ch = None
                if freq:
                    ch = (freq - 2407) // 5 if 2412 <= freq <= 2472 else (14 if freq == 2484 else
                                                                         ((freq - 5000) // 5 if 5160 <= freq <= 5885 else None))
                self.groups[key] = Observation(mac, techno, t, rssi, name, freq, ch, ap=ap)
            else:
                obs.nombre += 1
                if rssi is not None and (obs.rssi is None or rssi > obs.rssi):
                    obs.rssi = rssi
                if name and not obs.nom:
                    obs.nom = name
                if ap and not obs.ap:
                    obs.ap = ap

    def observations(self) -> list[Observation]:
        return sorted(self.groups.values(), key=lambda o: o.t)


def parse_pcap_header(raw: bytes) -> tuple[str, bool, int]:
    """(boutisme, horodatage en ns, type de lien) de l'en-tête global d'un pcap."""
    if len(raw) < 24:
        raise InventoryFileError("fichier pcap trop court")
    magic = raw[:4]
    if magic in (b"\xd4\xc3\xb2\xa1", b"\x4d\x3c\xb2\xa1"):
        endian = "<"
    elif magic in (b"\xa1\xb2\xc3\xd4", b"\xa1\xb2\x3c\x4d"):
        endian = ">"
    elif magic == b"\x0a\x0d\x0d\x0a":
        raise InventoryFileError("fichier pcapng : enregistrez-le en pcap (Wireshark : Fichier > Enregistrer sous, "
                                 "format « Wireshark/tcpdump - pcap »)")
    else:
        raise InventoryFileError("ce n'est pas un fichier pcap")
    nano = magic in (b"\x4d\x3c\xb2\xa1", b"\xa1\xb2\x3c\x4d")
    linktype = struct.unpack_from(endian + "I", raw, 20)[0] & 0x0FFFFFFF
    return endian, nano, linktype


def iter_pcap_records(raw: bytes, offset: int, endian: str, nano: bool):
    """Enregistrements complets à partir de ``offset`` : (heure, trame, position après la trame)."""
    off = offset
    while off + 16 <= len(raw):
        sec, frac, incl, _orig = struct.unpack_from(endian + "IIII", raw, off)
        if off + 16 + incl > len(raw):
            break
        pkt = raw[off + 16:off + 16 + incl]
        off += 16 + incl
        yield sec + frac / (1e9 if nano else 1e6), pkt, off


def read_pcap(raw: bytes, clock_offset_s: float = 0.0, bucket_s: float = PCAP_BUCKET_S) -> ReadResult:
    endian, nano, linktype = parse_pcap_header(raw)
    agg = PcapAggregator(linktype, clock_offset_s, bucket_s)
    for t, pkt, _off in iter_pcap_records(raw, 24, endian, nano):
        agg.add(t, pkt)
    res = ReadResult(SOURCE_COCONUT)
    if agg.bad:
        res.notes.append(f"{agg.bad} trame(s) illisible(s) ignorée(s).")
        res.ignored_rows = agg.bad
    res.observations = agg.observations()
    return res


# -- scanner passif maison (M5StickC Plus, ESP32-C5) ------------------------------------------------------
def scanner_source(materiel: str) -> str:
    """Source affichée dans l'inventaire d'après le nom annoncé par le firmware."""
    return SOURCE_ESP32C5 if "ESP32-C5" in str(materiel).upper() else SOURCE_M5STICK


def scanner_line_to_observation(d: dict, t: float) -> Optional[Observation]:
    """Une ligne JSON du firmware ``m5stick-scanner`` ou ``esp32c5-scanner`` → observation (None si inutilisable)."""
    if not isinstance(d, dict):
        return None
    kind = d.get("type")
    mac = normalize_mac(str(d.get("mac", "")))
    if mac is None or kind not in ("wifi", "ble"):
        return None
    rssi = _int(d.get("rssi"))
    if kind == "wifi":
        ch = _int(d.get("ch"))
        return Observation(mac, WIFI_AP, t, rssi, str(d.get("ssid") or ""), wifi_channel_to_mhz(ch), ch)
    addr = d.get("addr")
    return Observation(mac, BLE, t, rssi, str(d.get("name") or ""), fabricant_id=_int(d.get("mfg")),
                       ble_aleatoire=None if addr not in ("public", "random") else addr == "random",
                       adv=_adv_hex(d.get("adv")))


def _adv_hex(value) -> str:
    """Annonce BLE brute (hexadécimal, 31 octets au plus en scan passif) ; « » si invalide."""
    text = str(value or "").strip().upper()
    if not text or len(text) > 124 or len(text) % 2 or not all(c in "0123456789ABCDEF" for c in text):
        return ""
    return text


def read_scanner_log(text: str, clock_offset_s: float = 0.0) -> ReadResult:
    """Journal enregistré par hackrf-spectra : en-tête puis une ligne JSON par appareil, avec ``t`` (Unix)."""
    lines = [ln for ln in text.splitlines() if ln.strip()]
    try:
        head = json.loads(lines[0]) if lines else {}
    except json.JSONDecodeError:
        head = {}
    if not isinstance(head, dict) or head.get("format") != SCANNER_FORMAT:
        raise InventoryFileError("journal sans en-tête « hackrf-spectra-scanner »")
    res = ReadResult(scanner_source(head.get("materiel", "")))
    for ln in lines[1:]:
        try:
            d = json.loads(ln)
        except json.JSONDecodeError:
            res.ignored_rows += 1
            continue
        if not isinstance(d, dict) or d.get("type") in ("cycle", None) or "format" in d:
            continue
        t = _epoch(d.get("t"))
        obs = scanner_line_to_observation(d, (t or 0) - clock_offset_s) if t else None
        if obs is None:
            res.ignored_rows += 1
        else:
            res.observations.append(obs)
    return res


# -- détection du format -------------------------------------------------------------------------------
def read_file(path: str | Path, clock_offset_s: float = 0.0) -> ReadResult:
    """Reconnaît le format au contenu (et pas seulement à l'extension) et lit le fichier."""
    from . import kismet     # import tardif : ce module utilise les définitions ci-dessus

    path = Path(path)
    try:
        with open(path, "rb") as f:
            if f.read(len(kismet.SQLITE_MAGIC)) == kismet.SQLITE_MAGIC:
                return kismet.read_kismetdb(path, clock_offset_s)
        size = path.stat().st_size
        if size > MAX_FILE_BYTES:
            raise InventoryFileError("fichier de plus de 2 Go : découpez la capture")
        raw = path.read_bytes()
    except OSError as exc:
        raise InventoryFileError(f"fichier illisible : {exc}") from exc
    if raw[:4] in (b"\xd4\xc3\xb2\xa1", b"\xa1\xb2\xc3\xd4", b"\x4d\x3c\xb2\xa1", b"\xa1\xb2\x3c\x4d",
                   b"\x0a\x0d\x0d\x0a"):
        return read_pcap(raw, clock_offset_s)
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise InventoryFileError("format non reconnu (ni pcap, ni JSON Pineapple, ni CSV WiGLE)") from exc
    stripped = text.lstrip()
    if stripped.startswith('{"format":"' + SCANNER_FORMAT) or stripped.startswith('{"format": "' + SCANNER_FORMAT):
        return read_scanner_log(stripped, clock_offset_s)
    if stripped.startswith(("{", "[")):
        found = kismet.parse_kismet_text(stripped, clock_offset_s)
        if found is not None:
            return found
    if stripped.startswith("{"):
        try:
            data = json.loads(stripped)
        except json.JSONDecodeError as exc:
            raise InventoryFileError(f"JSON illisible : {exc}") from exc
        return read_pineapple_json(data, clock_offset_s, file_time=path.stat().st_mtime)
    if stripped.startswith("WigleWifi-"):
        return read_wigle_csv(stripped, clock_offset_s)
    raise InventoryFileError("format non reconnu : attendu un JSON Recon du Pineapple, un pcap du Coconut, "
                             "un CSV WiGLE ou un fichier Kismet (.kismet, JSON)")
