"""Inventaire de la mission : fichiers importés, appareils, liste blanche, corrélation.

Rangement dans le dossier de mission :

- ``inventaire/`` : copie de chaque fichier importé (preuve, avec son SHA-256) ;
- ``inventaire/inventaire.json`` : imports (zone, source, décalage d'horloge) et observations ;
- ``inventaire-appareils.csv`` : un appareil par ligne (séparateur « ; », s'ouvre dans Excel).

La corrélation est une **présence simultanée** : pour un signal du relevé, on liste les
appareils Wi-Fi et Bluetooth vus dans la même zone pendant le relevé (± une marge).
Elle ne prouve pas que l'appareil est la source du signal : un traceur qui n'utilise
que le réseau mobile (4G) n'apparaît ni en Wi-Fi ni en Bluetooth.
"""

from __future__ import annotations

import csv
import datetime as _dt
import json
import os
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Optional, Sequence

from ..mission.intelliris import sha256_file
from .readers import BLE, BT, TECHNO_LABELS, WIFI_AP, WIFI_CLIENT, Observation, ReadResult, read_file
from .pistes import TRACEUR, Piste, device_piste
from .vendors import bt_company, describe_address, normalize_mac

INVENTORY_DIR = "inventaire"
INVENTORY_STATE = "inventaire.json"
INVENTORY_CSV = "inventaire-appareils.csv"
INVENTORY_FORMAT = "hackrf-spectra-inventaire"
DEFAULT_WINDOW_S = 120.0
COMMENT_MAX_CHARS = 500
TECHNO_SHORT = {WIFI_AP: "Wi-Fi AP", WIFI_CLIENT: "Wi-Fi client", BT: "Bluetooth", BLE: "BLE"}


def _family(techno: str) -> str:
    return "WIFI" if techno in (WIFI_AP, WIFI_CLIENT) else techno


@dataclass
class DeviceWhitelistEntry:
    """Appareil légitime, reconnu par son adresse MAC ou par son nom (SSID, nom BLE)."""

    mac: Optional[str]
    nom: Optional[str]
    label: str

    def matches(self, mac: str, names: Iterable[str]) -> bool:
        if self.mac:
            return mac.upper() == self.mac.upper()
        if self.nom:
            target = self.nom.strip().lower()
            return any(n.strip().lower() == target for n in names if n)
        return False

    def describe(self) -> str:
        what = self.mac if self.mac else f"nom « {self.nom} »"
        return f"{what} : {self.label}" if self.label else what

    def to_json(self) -> dict:
        d: dict = {"libelle": self.label}
        if self.mac:
            d["mac"] = self.mac
        if self.nom:
            d["nom"] = self.nom
        return d

    @classmethod
    def from_json(cls, d: dict) -> "DeviceWhitelistEntry":
        mac = normalize_mac(d.get("mac") or "") if d.get("mac") else None
        return cls(mac, d.get("nom") or None, str(d.get("libelle", "")))

    @classmethod
    def parse(cls, text: str, label: str) -> "DeviceWhitelistEntry":
        """Saisie libre : une MAC devient une entrée par adresse, sinon par nom."""
        text = text.strip()
        if not text:
            raise ValueError("indiquez une adresse MAC ou un nom")
        mac = normalize_mac(text)
        return cls(mac, None, label.strip()) if mac else cls(None, text, label.strip())


@dataclass
class ImportRecord:
    fichier: str
    source: str
    zone: str
    decalageS: float
    importeLe: str
    sha256: str
    observations: int
    notes: list[str] = field(default_factory=list)


@dataclass
class Device:
    """Un appareil (adresse MAC + famille radio) et ses observations."""

    mac: str
    techno: str
    observations: list[Observation] = field(default_factory=list)

    @property
    def names(self) -> list[str]:
        out: list[str] = []
        for o in self.observations:
            if o.nom and o.nom not in out:
                out.append(o.nom)
        return out

    @property
    def first(self) -> float:
        return min(o.t for o in self.observations)

    @property
    def last(self) -> float:
        return max(o.t for o in self.observations)

    @property
    def best_rssi(self) -> Optional[int]:
        vals = [o.rssi for o in self.observations if o.rssi is not None]
        return max(vals) if vals else None

    @property
    def zones(self) -> list[str]:
        return sorted({o.zone for o in self.observations if o.zone})

    @property
    def sources(self) -> list[str]:
        return sorted({o.source for o in self.observations if o.source})

    @property
    def freqs_mhz(self) -> list[int]:
        return sorted({o.freq_mhz for o in self.observations if o.freq_mhz})

    @property
    def company(self) -> Optional[str]:
        for o in self.observations:
            if o.fabricant_id is not None:
                name = bt_company(o.fabricant_id)
                if name:
                    return name
        return None

    @property
    def vendor_and_kind(self) -> tuple[Optional[str], str]:
        kinds = {o.ble_aleatoire for o in self.observations if o.ble_aleatoire is not None}
        return describe_address(self.mac, self.techno, kinds.pop() if len(kinds) == 1 else None)

    @property
    def advs(self) -> list[str]:
        out: list[str] = []
        for o in self.observations:
            if o.adv and o.adv not in out:
                out.append(o.adv)
        return out

    @property
    def piste(self) -> Optional[Piste]:
        """Piste indicative (traceur, caméra, module) : jamais une preuve, jamais un statut légitime."""
        vendor, kind = self.vendor_and_kind
        if self.techno == BLE and kind != "publique":
            vendor = None
        return device_piste(self.techno, vendor, self.names, self.advs)

    @property
    def count(self) -> int:
        return sum(o.nombre for o in self.observations)

    def summary(self) -> str:
        """« Wi-Fi AP 24:0A:C4:12:34:56, Espressif Inc., « cam-123 » »."""
        vendor, kind = self.vendor_and_kind
        parts = [f"{TECHNO_SHORT.get(self.techno, self.techno)} {self.mac}"]
        piste = self.piste
        # Caméra ou module reconnu au préfixe : noté après le fabricant ; traceur ou nom : en tête.
        by_vendor = piste is not None and piste.kind != TRACEUR and not piste.from_name
        if piste is not None and not by_vendor:
            parts.append(("⚠ " if piste.strong else "") + piste.text())
        if vendor and self.techno == BLE and kind != "publique":
            # En BLE, l'adresse peut être aléatoire : le préfixe ne désigne alors aucun fabricant.
            parts.append(f"préfixe {vendor} (si MAC publique)")
        elif vendor:
            parts.append(vendor + (f" ({'⚠ ' if piste.strong else ''}piste : {piste.kind})" if by_vendor else ""))
        elif "aléatoire" in kind or "locale" in kind:
            parts.append(f"MAC {kind}")
        if self.company:
            parts.append(f"annonce {self.company}")
        if self.names:
            parts.append("« " + " / ".join(self.names[:2]) + " »")
        return ", ".join(parts)


def band_relation(signal_hz: float, device: Device) -> str:
    """« même canal », « même bande » ou « » entre un signal RF et un appareil."""
    f = signal_hz / 1e6
    if device.techno in (WIFI_AP, WIFI_CLIENT):
        for fm in device.freqs_mhz:
            if abs(f - fm) <= (11 if fm < 3000 else 41):
                return "même canal"
        if 2400 <= f <= 2500 or 5150 <= f <= 5895:
            bands = {"24" if fm < 3000 else "5" for fm in device.freqs_mhz}
            sig_band = "24" if f < 3000 else "5"
            if not bands or sig_band in bands:
                return "même bande"
        return ""
    if device.techno in (BLE, BT) and 2400 <= f <= 2483.5:
        return "même bande"
    return ""


def _iso_to_epoch(text: str) -> float:
    return _dt.datetime.fromisoformat(text.replace("Z", "+00:00")).timestamp()


def local_time(t: float) -> str:
    return _dt.datetime.fromtimestamp(t).astimezone().strftime("%d/%m/%Y %H:%M:%S")


class Inventory:
    def __init__(self, mission_folder: str | Path):
        self.mission_folder = Path(mission_folder)
        self.imports: list[ImportRecord] = []
        self.observations: list[Observation] = []
        self._devices: Optional[list[Device]] = None
        self.load()

    @property
    def folder(self) -> Path:
        return self.mission_folder / INVENTORY_DIR

    # -- disque --------------------------------------------------------------------------------
    def load(self) -> None:
        path = self.folder / INVENTORY_STATE
        if not path.exists():
            return
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ValueError(f"inventaire illisible ({path}) : {exc}") from exc
        if data.get("format") != INVENTORY_FORMAT:
            raise ValueError(f"{path} n'est pas un inventaire hackrf-spectra")
        self.imports = [ImportRecord(**d) for d in data.get("imports", [])]
        self.observations = [Observation.from_json(d) for d in data.get("observations", [])]
        self._devices = None

    def save(self) -> None:
        self.folder.mkdir(exist_ok=True)
        data = {"format": INVENTORY_FORMAT, "version": 1,
                "imports": [vars(r) for r in self.imports],
                "observations": [o.to_json() for o in self.observations]}
        tmp = self.folder / (INVENTORY_STATE + ".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
        os.replace(tmp, self.folder / INVENTORY_STATE)

    # -- import ----------------------------------------------------------------------------------
    def import_file(self, path: str | Path, zone: str, clock_offset_s: float = 0.0,
                    now: Optional[str] = None) -> tuple[ImportRecord, ReadResult]:
        """Lit le fichier, en garde une copie dans ``inventaire/`` et ajoute ses observations."""
        path = Path(path)
        zone = zone.strip()
        if not zone:
            raise ValueError("indiquez la zone (pièce) où le fichier a été enregistré")
        result = read_file(path, clock_offset_s)
        if not result.observations:
            raise ValueError("aucun appareil Wi-Fi ou Bluetooth dans ce fichier" +
                             (f" ({' '.join(result.notes)})" if result.notes else ""))
        digest = sha256_file(path)
        if any(r.sha256 == digest and r.zone.lower() == zone.lower() for r in self.imports):
            raise ValueError("ce fichier a déjà été importé pour cette zone")
        self.folder.mkdir(exist_ok=True)
        target = self.folder / path.name
        k = 2
        while target.exists() and sha256_file(target) != digest:
            target = self.folder / f"{path.stem}-{k}{path.suffix}"
            k += 1
        if not target.exists():
            shutil.copy2(path, target)
        for o in result.observations:
            o.zone, o.source = zone, result.source
        record = ImportRecord(fichier=target.name, source=result.source, zone=zone, decalageS=float(clock_offset_s),
                              importeLe=now or _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
                              sha256=digest, observations=len(result.observations), notes=list(result.notes))
        self.imports.append(record)
        self.observations.extend(result.observations)
        self._devices = None
        self.save()
        return record, result

    # -- appareils ----------------------------------------------------------------------------------
    def devices(self) -> list[Device]:
        if self._devices is None:
            by_key: dict[tuple[str, str], Device] = {}
            for o in self.observations:
                key = (o.mac, _family(o.techno))
                d = by_key.get(key)
                if d is None:
                    d = by_key[key] = Device(o.mac, o.techno)
                elif d.techno == WIFI_CLIENT and o.techno == WIFI_AP:
                    d.techno = WIFI_AP
                d.observations.append(o)
            self._devices = sorted(by_key.values(), key=lambda d: (d.techno, d.mac))
        return self._devices

    def present(self, zone: str, start: float, end: float, window_s: float = DEFAULT_WINDOW_S,
                whitelist: Sequence[DeviceWhitelistEntry] = ()) -> list[Device]:
        """Appareils vus dans ``zone`` entre ``start - window_s`` et ``end + window_s`` (hors liste blanche).

        Chaque appareil renvoyé ne contient que ses observations de cette fenêtre.
        """
        out = []
        z = zone.strip().lower()
        for d in self.devices():
            obs = [o for o in d.observations if o.zone.lower() == z and start - window_s <= o.t <= end + window_s]
            if not obs:
                continue
            if any(w.matches(d.mac, d.names) for w in whitelist):
                continue
            out.append(Device(d.mac, d.techno, obs))
        return out

    def present_for_survey(self, survey, window_s: float = DEFAULT_WINDOW_S,
                           whitelist: Sequence[DeviceWhitelistEntry] = ()) -> list[Device]:
        try:
            start = _iso_to_epoch(survey.debut)
            end = _iso_to_epoch(survey.fin) if survey.fin else start
        except ValueError:
            return []
        return self.present(survey.zone, start, end, window_s, whitelist)

    # -- textes ---------------------------------------------------------------------------------------
    @staticmethod
    def ranked(signal_hz: float, devices: Sequence[Device]) -> list[tuple[str, Device]]:
        rel = [(band_relation(signal_hz, d), d) for d in devices]
        order = {"même canal": 0, "même bande": 1, "": 2}
        return sorted(rel, key=lambda x: (order[x[0]], -(x[1].best_rssi if x[1].best_rssi is not None else -999)))

    @classmethod
    def signal_comment(cls, signal_hz: float, devices: Sequence[Device], window_s: float = DEFAULT_WINDOW_S,
                       max_chars: int = COMMENT_MAX_CHARS) -> str:
        """Texte court pour le commentaire d'un signal (Intelliris, synthèse)."""
        if not devices:
            return ""
        head = f"Présents (±{window_s / 60:g} min) : ".replace(".", ",")
        parts = []
        for rel, d in cls.ranked(signal_hz, devices):
            txt = d.summary()
            if d.best_rssi is not None:
                txt += f", {d.best_rssi} dBm"
            if rel:
                txt = f"[{rel}] " + txt
            parts.append(txt)
        text = head
        for k, p in enumerate(parts):
            rest = len(parts) - k - 1
            tail = f" ; et {rest} autre(s)" if rest else ""
            candidate = text + (" ; " if k else "") + p
            if len(candidate) + len(tail) > max_chars:
                more = len(parts) - k
                return (text + f" ; et {more} autre(s)") if k else (head + f"{more} appareil(s), voir l'inventaire")[:max_chars]
            text = candidate
        return text

    def write_csv(self, path: Optional[Path] = None,
                  whitelist: Sequence[DeviceWhitelistEntry] = ()) -> Path:
        path = path or (self.mission_folder / INVENTORY_CSV)
        with open(path, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f, delimiter=";")
            w.writerow(["Technologie", "Adresse MAC", "Type d'adresse", "Fabricant (préfixe MAC)",
                        "Fabricant (annonce Bluetooth)", "Noms / SSID", "Zones", "Sources", "Premier vu",
                        "Dernier vu", "Meilleur signal (dBm)", "Fréquences (MHz)", "Observations",
                        "Liste blanche", "Piste (indicatif)"])
            for d in self.devices():
                vendor, kind = d.vendor_and_kind
                wl = next((e for e in whitelist if e.matches(d.mac, d.names)), None)
                w.writerow([TECHNO_LABELS.get(d.techno, d.techno), d.mac, kind, vendor or "", d.company or "",
                            " / ".join(d.names), ", ".join(d.zones), ", ".join(d.sources), local_time(d.first),
                            local_time(d.last), "" if d.best_rssi is None else d.best_rssi,
                            ", ".join(str(x) for x in d.freqs_mhz), d.count,
                            (wl.label or "oui") if wl else "",
                            d.piste.text() if d.piste else ""])
        return path
