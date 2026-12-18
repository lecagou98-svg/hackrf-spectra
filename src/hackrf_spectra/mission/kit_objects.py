"""Objets test du kit : déclarés au départ, mis en évidence sur la cascade quand ils sont repérés.

Un objet test est un émetteur que l'opérateur a apporté lui-même pour vérifier la chaîne
de mesure (balise « OSE-TEST » ESP32 ou M5StickC, Tile, caméra Tapo, talkies PMR446,
télécommande…). On le **déclare avant le balayage** par l'un de ces moyens :

- **identifiant** : adresse MAC (vue dans l'inventaire), ou morceau de nom (SSID, nom BLE,
  protocole ou numéro de série Flipper : « OSE-TEST », « Princeton », « Sn:0x1A2B ») ;
- **fréquence** (et largeur) : talkie, télécommande, signal sélectionné dans la liste HackRF.

Un objet est **repéré** quand :

- HackRF : un signal détecté recouvre sa plage de fréquence (tenu quelques secondes) ;
- Wi-Fi / Bluetooth : son adresse ou son nom est vu par le M5StickC, le Pineapple ou un
  fichier importé (observation de moins de 10 min) ;
- Flipper : son protocole ou son numéro apparaît dans ``flipper-subghz.csv`` (moins de 10 min).

Ce marquage est **visuel seulement** : il ne change ni la comparaison à la référence ni la
liste blanche, ni les alertes. Un objet test oublié dans la pièce reste un émetteur comme
un autre dans le rapport : on le retire avant le contrôle réel.
"""

from __future__ import annotations

import csv
import datetime as _dt
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Optional, Sequence

from ..inventory.readers import BLE, BT, WIFI_AP, WIFI_CLIENT
from ..inventory.vendors import normalize_mac

RF_DEFAULT_KHZ = 200.0          # largeur par défaut d'un objet déclaré par sa fréquence
RF_HOLD_S = 5.0                 # un signal HackRF reste marqué 5 s après sa dernière détection
DEVICE_HOLD_S = 600.0           # observation Wi-Fi / BLE / Flipper prise en compte 10 min
WIFI_WIDTH_MHZ = 20.0           # canal Wi-Fi 20 MHz
BLE_WIDTH_MHZ = 2.0             # canal BLE 2 MHz
BLE_ADV_MHZ = (2402.0, 2426.0, 2480.0)   # canaux d'annonce BLE 37, 38, 39
FLIPPER_WIDTH_KHZ = 200.0

SRC_HACKRF = "HackRF"
SRC_FLIPPER = "Flipper"


@dataclass
class KitObject:
    """Objet test déclaré par l'opérateur."""

    label: str
    ident: str = ""                    # MAC, ou morceau de nom / protocole (insensible à la casse)
    freq_mhz: Optional[float] = None   # fréquence connue (sinon prise sur l'observation)
    width_khz: float = 0.0             # 0 : largeur par défaut
    active: bool = True

    @property
    def mac(self) -> Optional[str]:
        return normalize_mac(self.ident)

    def matches_device(self, mac: str, names: Iterable[str]) -> bool:
        if not self.ident.strip():
            return False
        own = self.mac
        if own is not None:
            return (normalize_mac(mac) or mac.upper()) == own
        needle = self.ident.strip().lower()
        return any(needle in (n or "").lower() for n in names)

    def matches_text(self, text: str) -> bool:
        """Protocole / détail Flipper (jamais par adresse MAC)."""
        needle = self.ident.strip().lower()
        return bool(needle) and self.mac is None and needle in (text or "").lower()

    def rf_span(self) -> Optional[tuple[float, float]]:
        """Plage (Hz) surveillée sur le spectre HackRF, si la fréquence est déclarée."""
        if self.freq_mhz is None:
            return None
        half = (self.width_khz or RF_DEFAULT_KHZ) * 1e3 / 2
        f = self.freq_mhz * 1e6
        return f - half, f + half

    def to_json(self) -> dict:
        d: dict = {"libelle": self.label, "actif": self.active}
        if self.ident.strip():
            d["identifiant"] = self.ident.strip()
        if self.freq_mhz is not None:
            d["frequenceMHz"] = self.freq_mhz
        if self.width_khz:
            d["largeurKHz"] = self.width_khz
        return d

    @classmethod
    def from_json(cls, d: dict) -> "KitObject":
        freq = d.get("frequenceMHz")
        return cls(str(d.get("libelle", "")).strip() or "Objet test", str(d.get("identifiant", "")),
                   float(freq) if freq is not None else None, float(d.get("largeurKHz", 0.0) or 0.0),
                   bool(d.get("actif", True)))


# Modèles proposés pour le kit de test (à compléter : adresse MAC lue dans l'inventaire).
KIT_PRESETS: tuple[KitObject, ...] = (
    KitObject("Balise OSE-TEST (ESP32 / M5StickC)", "OSE-TEST"),
    KitObject("Talkies PMR446", freq_mhz=446.1, width_khz=200.0),
    KitObject("Télécommande 433,92 MHz", freq_mhz=433.92, width_khz=200.0),
    KitObject("Télécommande 868 MHz", freq_mhz=868.35, width_khz=200.0),
    KitObject("Tile Mate (adresse à choisir dans l'inventaire)"),
    KitObject("Caméra Tapo C100 (adresse à choisir dans l'inventaire)"),
)


def dumps(objects: Sequence[KitObject]) -> str:
    return json.dumps([o.to_json() for o in objects], ensure_ascii=False)


def loads(text: str) -> list[KitObject]:
    try:
        data = json.loads(text or "[]")
    except ValueError:
        return []
    return [KitObject.from_json(d) for d in data if isinstance(d, dict)] if isinstance(data, list) else []


@dataclass
class Sighting:
    """Objet test repéré : où le marquer (plages en Hz) et quoi écrire."""

    label: str
    source: str
    spans: list[tuple[float, float]] = field(default_factory=list)
    detail: str = ""
    t: float = 0.0

    def text(self) -> str:
        parts = [self.source]
        if self.spans:
            lo, hi = self.spans[0]
            parts.append(_mhz((lo + hi) / 2) + ("" if len(self.spans) == 1 else f" (+{len(self.spans) - 1})"))
        if self.detail:
            parts.append(self.detail)
        return f"{self.label} ({', '.join(parts)})"


def _mhz(hz: float) -> str:
    return f"{hz / 1e6:.3f}".replace(".", ",") + " MHz"


def _span(center_mhz: float, width_mhz: float) -> tuple[float, float]:
    return (center_mhz - width_mhz / 2) * 1e6, (center_mhz + width_mhz / 2) * 1e6


def rf_sightings(objects: Sequence[KitObject], detections: Iterable, now: float) -> list[Sighting]:
    """Objets déclarés par fréquence qu'un signal HackRF détecté recouvre.

    ``detections`` : objets ayant ``low_hz``, ``high_hz``, ``freq_hz`` et ``level_db``.
    """
    dets = list(detections)
    out = []
    for o in objects:
        span = o.rf_span()
        if not o.active or span is None:
            continue
        hits = [d for d in dets if d.high_hz >= span[0] and d.low_hz <= span[1]]
        if hits:
            best = max(hits, key=lambda d: d.level_db)
            out.append(Sighting(o.label, SRC_HACKRF, [span], f"{best.level_db:.0f} dB".replace("-", "−"), now))
    return out


def _device_spans(o: KitObject, techno: str, freq_mhz: Optional[float]) -> list[tuple[float, float]]:
    span = o.rf_span()
    if span is not None:
        return [span]
    if freq_mhz:
        return [_span(float(freq_mhz), BLE_WIDTH_MHZ if techno in (BLE, BT) else WIFI_WIDTH_MHZ)]
    if techno == BLE:
        return [_span(f, BLE_WIDTH_MHZ) for f in BLE_ADV_MHZ]
    return []


def device_sightings(objects: Sequence[KitObject], observations: Iterable, now: float,
                     hold_s: float = DEVICE_HOLD_S) -> list[Sighting]:
    """Objets reconnus parmi des observations Wi-Fi / Bluetooth récentes.

    ``observations`` : objets ayant ``mac``, ``techno``, ``t``, ``nom``, ``freq_mhz``, ``rssi``, ``source``.
    """
    latest: dict[int, object] = {}
    for obs in observations:
        if now - obs.t > hold_s or obs.t - now > 60:
            continue
        for i, o in enumerate(objects):
            if o.active and o.matches_device(obs.mac, [obs.nom]):
                cur = latest.get(i)
                if cur is None or obs.t > cur.t:
                    latest[i] = obs
    out = []
    for i, obs in sorted(latest.items()):
        o = objects[i]
        techno = {WIFI_AP: "Wi-Fi", WIFI_CLIENT: "Wi-Fi", BLE: "BLE", BT: "Bluetooth"}.get(obs.techno, obs.techno)
        detail = [f"« {obs.nom} »"] if obs.nom else []
        if obs.rssi is not None:
            detail.append(f"{obs.rssi} dBm".replace("-", "−"))
        out.append(Sighting(o.label, f"{techno}, {obs.source or 'inventaire'}",
                            _device_spans(o, obs.techno, obs.freq_mhz), ", ".join(detail), obs.t))
    return out


@dataclass
class FlipperRow:
    t: float
    zone: str
    freq_hz: float
    protocol: str
    detail: str


def read_flipper_log(path: str | Path) -> list[FlipperRow]:
    """Décodages du Flipper notés dans le dossier de mission (``flipper-subghz.csv``)."""
    p = Path(path)
    if not p.is_file():
        return []
    out = []
    with open(p, newline="", encoding="utf-8-sig", errors="replace") as f:
        for row in list(csv.reader(f, delimiter=";"))[1:]:
            if len(row) < 4:
                continue
            try:
                t = _dt.datetime.fromisoformat(row[0].strip()).timestamp()
                freq = float(row[2].replace(",", ".").replace(" ", "")) * 1e6
            except ValueError:
                continue
            out.append(FlipperRow(t, row[1].strip(), freq, row[3].strip(), row[4].strip() if len(row) > 4 else ""))
    return out


def flipper_sightings(objects: Sequence[KitObject], rows: Iterable[FlipperRow], now: float,
                      hold_s: float = DEVICE_HOLD_S) -> list[Sighting]:
    latest: dict[int, FlipperRow] = {}
    for r in rows:
        if now - r.t > hold_s or r.t - now > 60:
            continue
        text = f"{r.protocol} {r.detail}"
        for i, o in enumerate(objects):
            if o.active and o.matches_text(text):
                cur = latest.get(i)
                if cur is None or r.t >= cur.t:
                    latest[i] = r
    out = []
    for i, r in sorted(latest.items()):
        o = objects[i]
        span = o.rf_span() or (r.freq_hz - FLIPPER_WIDTH_KHZ * 500, r.freq_hz + FLIPPER_WIDTH_KHZ * 500)
        out.append(Sighting(o.label, SRC_FLIPPER, [span], r.protocol, r.t))
    return out


def merge(sightings: Iterable[Sighting]) -> list[Sighting]:
    """Une entrée par objet : la source la plus récente, plages réunies (sans doublon)."""
    by_label: dict[str, Sighting] = {}
    for s in sightings:
        cur = by_label.get(s.label)
        if cur is None:
            by_label[s.label] = Sighting(s.label, s.source, list(s.spans), s.detail, s.t)
            continue
        for sp in s.spans:
            if not any(abs(sp[0] - c[0]) < 1e3 and abs(sp[1] - c[1]) < 1e3 for c in cur.spans):
                cur.spans.append(sp)
        if s.source not in cur.source.split(" + "):
            cur.source += " + " + s.source
        if s.t > cur.t:
            cur.detail, cur.t = s.detail, s.t
    return sorted(by_label.values(), key=lambda s: s.label.lower())
