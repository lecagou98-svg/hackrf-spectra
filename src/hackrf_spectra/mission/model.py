"""Dossier de mission OSE sur disque.

Un dossier par mission (sur la clé chiffrée) :

- ``mission.json`` : fiche de mission, zones, liste blanche et liste des relevés ;
- ``releves/`` : pour chaque relevé, l'image PNG, la crête CSV (format hackrf_sweep)
  et le fichier brut de tous les balayages (``…_brut.csv``) ;
- ``synthese-signaux.csv`` : tous les signaux de tous les relevés, pour le rapport
  (séparateur « ; », s'ouvre dans Excel) ;
- ``paquet-intelliris_…/`` : paquets exportés pour Intelliris (manifeste + PNG + CSV) ;
  le manifeste reprend aussi les détections Wi-Fi, Bluetooth et Sub-GHz (format v2).

Les fichiers sont nommés comme dans le guide : ``AAAA-MM-JJ_salle_antenne_gains``,
suivis du type de relevé et de l'heure (``_REF_093012``) pour rester uniques.
Le dossier de mission est conservé : il sert de référence pour le contrôle suivant.
"""

from __future__ import annotations

import csv
import datetime as _dt
import json
import os
import re
import unicodedata
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Optional

from ..dsp import regions
from ..inventory.model import DEFAULT_WINDOW_S, DeviceWhitelistEntry, Inventory
from .compare import WhitelistEntry
from .intelliris import MAX_SIGNALS, MAX_SURVEYS, MAX_ZONE_CHARS, SURVEY_TYPES, MissionSheet, export_package, parse_mission_sheet

STATE_FORMAT = "hackrf-spectra-mission"
STATE_NAME = "mission.json"
SURVEYS_DIR = "releves"
SUMMARY_NAME = "synthese-signaux.csv"
TYPE_SHORT = {"REFERENCE": "REF", "CONTROLE": "CTRL", "FINAL": "FINAL", "LOCALISATION": "LOC"}
STATUS_ORDER = {"SUSPECT": 0, "INCONNU": 1, "LEGITIME": 2}


def slug(text: str, maxlen: int = 40) -> str:
    """« Bureau de direction » → « bureau-de-direction » (sans accent, pour les noms de fichiers)."""
    t = unicodedata.normalize("NFKD", text)
    t = "".join(c for c in t if not unicodedata.combining(c)).lower()
    t = re.sub(r"[^a-z0-9]+", "-", t).strip("-")
    return t[:maxlen].strip("-") or "sans-nom"


def gains_text(lna_db: int, vga_db: int, amp: bool, external_amp_db: int = 0) -> str:
    text = f"L{lna_db}-G{vga_db}-A{int(bool(amp))}"
    return text + (f"-E{external_amp_db}" if external_amp_db else "")


def iso_now(ts: Optional[float] = None) -> str:
    """Date ISO 8601 locale avec son fuseau (« 2026-12-14T09:30:12+01:00 »)."""
    when = _dt.datetime.fromtimestamp(ts) if ts is not None else _dt.datetime.now()
    return when.astimezone().isoformat(timespec="seconds")


@dataclass
class Survey:
    """Un relevé terminé. ``signaux`` est déjà au format d'échange (frequenceHz, niveau, statut, commentaire)."""

    name: str
    zone: str
    type: str
    debut: str
    fin: str
    frequenceMinHz: int
    frequenceMaxHz: int
    resolutionHz: float
    unite: str = "dB"
    reglages: dict = field(default_factory=dict)
    note: str = ""
    signaux: list = field(default_factory=list)
    image: Optional[str] = None
    donnees: Optional[str] = None
    brut: Optional[str] = None
    balayages: int = 0
    reference: Optional[str] = None
    # Copie du profil d'antenne utilisé (voir ``antennas.py``) ; pas exportée vers Intelliris.
    profilAntenne: Optional[dict] = None

    def exchange_entry(self, devices_comment=None) -> dict:
        """Partie « relevé » du manifeste Intelliris (sans les fichiers).

        ``devices_comment(survey, signal) -> str`` ajoute au commentaire de chaque signal
        les appareils Wi-Fi / Bluetooth présents (format v1 inchangé : 500 caractères au plus).
        """
        e = {"zone": self.zone[:MAX_ZONE_CHARS], "type": self.type, "debut": self.debut, "fin": self.fin,
             "frequenceMinHz": int(self.frequenceMinHz), "frequenceMaxHz": int(self.frequenceMaxHz),
             "resolutionHz": round(float(self.resolutionHz), 2), "unite": self.unite,
             "reglages": dict(self.reglages)}
        note = self.note.strip()
        if self.reference:
            note = (note + "\n" if note else "") + f"Comparé à : {self.reference}"
        if note:
            e["note"] = note
        signals = sorted(self.signaux, key=lambda s: (STATUS_ORDER.get(s["statut"], 9), -(s.get("niveau") or -999)))[:MAX_SIGNALS]
        if devices_comment is not None:
            signals = [_with_devices(sig, devices_comment(self, sig)) for sig in signals]
        e["signaux"] = signals
        return e

    @property
    def suspects(self) -> int:
        return sum(1 for s in self.signaux if s["statut"] == "SUSPECT")


def _with_devices(signal: dict, text: str) -> dict:
    """Ajoute les appareils présents au commentaire du signal (500 caractères au plus en tout)."""
    if not text:
        return signal
    out = dict(signal)
    base = (out.get("commentaire") or "").strip()
    if len(base) > 200:
        base = base[:199].rstrip() + "…"
    combined = f"{base} | {text}" if base else text
    out["commentaire"] = combined if len(combined) <= 500 else combined[:499].rstrip() + "…"
    return out



def default_client(sheet: Optional[MissionSheet], name: str = "") -> str:
    """Client ou site proposé : le bien de la fiche Intelliris, sinon le nom de la mission."""
    if sheet is not None:
        return (sheet.bien or sheet.lieu or sheet.dossier or "").strip()
    return re.sub(r"^\d{4}-\d{2}-\d{2}[ _-]*", "", name.strip()).strip()


def missions_root(folder: str | Path) -> Path:
    """Dossier où ranger une nouvelle mission : jamais à l'intérieur d'une autre mission.

    Si l'on choisit par erreur le dossier d'une mission existante (ou un de ses sous-dossiers),
    la nouvelle mission est créée à côté d'elle, pas dedans.
    """
    folder = Path(folder)
    root = folder
    for p in (folder, *folder.parents):
        if (p / STATE_NAME).is_file():
            root = p.parent
    return root

class Mission:
    def __init__(self, folder: str | Path, name: str, sheet: Optional[MissionSheet] = None,
                 created: Optional[str] = None):
        self.folder = Path(folder)
        self.name = name
        self.sheet = sheet
        self.created = created or iso_now()
        self.zones: list[str] = list(sheet.zones) if sheet else []
        self.whitelist: list[WhitelistEntry] = []
        self.device_whitelist: list[DeviceWhitelistEntry] = []
        self.surveys: list[Survey] = []
        self.window_s = DEFAULT_WINDOW_S
        # Pièces déclarées sans téléphone actif : zone → date ISO de la déclaration.
        self.phone_free: dict[str, str] = {}
        self._inventory: Optional[Inventory] = None
        self._presence_cache: dict = {}
        # Client ou site contrôlé : sert à retrouver le contrôle précédent (voir ``history.py``).
        self.client: str = default_client(sheet, name)
        # Dossier du contrôle précédent choisi à la main (nom du dossier, à côté de celui-ci).
        self.previous: Optional[str] = None
        # Liste de contrôle par pièce : {zone en minuscules: {étape: {"etat", "le", "note"}}}.
        self.checklist: dict = {}
        # Région (plan de bandes) des relevés : fixe les voies montantes surveillées.
        self.region: str = regions.active().key

    # -- création / ouverture ----------------------------------------------------
    @classmethod
    def create(cls, parent: str | Path, sheet: Optional[MissionSheet] = None, name: str = "",
               today: Optional[_dt.date] = None) -> "Mission":
        today = today or _dt.date.today()
        label = sheet.dossier if sheet else name
        if not label.strip():
            raise ValueError("donnez un nom à la mission")
        base = missions_root(parent) / f"{today:%Y-%m-%d}_{slug(label)}"
        folder, k = base, 2
        while folder.exists():
            folder = base.with_name(f"{base.name}-{k}")
            k += 1
        folder.mkdir(parents=True)
        (folder / SURVEYS_DIR).mkdir()
        title = f"Dossier {sheet.dossier} – {sheet.bien}" if sheet else name.strip()
        m = cls(folder, title, sheet)
        m.save()
        return m

    @classmethod
    def open(cls, folder: str | Path) -> "Mission":
        folder = Path(folder)
        if folder.name == STATE_NAME:
            folder = folder.parent
        try:
            data = json.loads((folder / STATE_NAME).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ValueError(f"pas de mission lisible dans {folder} ({exc})") from exc
        if data.get("format") != STATE_FORMAT:
            raise ValueError(f"{folder / STATE_NAME} n'est pas un fichier de mission hackrf-spectra")
        sheet = parse_mission_sheet(data["ficheMission"]) if data.get("ficheMission") else None
        m = cls(folder, data.get("nom", folder.name), sheet, data.get("creeLe"))
        m.zones = list(data.get("zones", []))
        m.whitelist = [WhitelistEntry.from_json(d) for d in data.get("listeBlanche", [])]
        m.device_whitelist = [DeviceWhitelistEntry.from_json(d) for d in data.get("listeBlancheAppareils", [])]
        m.window_s = float(data.get("fenetreAppareilsS", DEFAULT_WINDOW_S))
        m.phone_free = {str(k): str(v) for k, v in (data.get("piecesSansTelephone") or {}).items()}
        known = set(Survey.__dataclass_fields__)
        m.surveys = [Survey(**{k: v for k, v in s.items() if k in known}) for s in data.get("releves", [])]
        if isinstance(data.get("client"), str) and data["client"].strip():
            m.client = data["client"].strip()
        m.previous = data.get("controlePrecedent") if isinstance(data.get("controlePrecedent"), str) else None
        m.checklist = data.get("listeControle") if isinstance(data.get("listeControle"), dict) else {}
        m.region = regions.get(data.get("region")).key  # absente (avant la 0.26) : France
        (folder / SURVEYS_DIR).mkdir(exist_ok=True)
        return m

    def save(self) -> None:
        data = {"format": STATE_FORMAT, "version": 1, "nom": self.name, "creeLe": self.created,
                "ficheMission": self.sheet.to_json() if self.sheet else None, "zones": self.zones,
                "listeBlanche": [e.to_json() for e in self.whitelist],
                "listeBlancheAppareils": [e.to_json() for e in self.device_whitelist],
                "fenetreAppareilsS": self.window_s,
                "piecesSansTelephone": self.phone_free,
                "client": self.client, "controlePrecedent": self.previous, "listeControle": self.checklist,
                "region": self.region,
                "releves": [asdict(s) for s in self.surveys]}
        tmp = self.folder / (STATE_NAME + ".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        os.replace(tmp, self.folder / STATE_NAME)

    # -- pièces sans téléphone actif (surveillance des voies montantes) ----------------------
    def phone_free_since(self, zone: str) -> Optional[str]:
        z = zone.strip().lower()
        return next((v for k, v in self.phone_free.items() if k.strip().lower() == z), None)

    def set_phone_free(self, zone: str, on: bool, when: Optional[str] = None) -> None:
        """Déclare (ou non) ``zone`` sans téléphone actif à partir de maintenant (ou ``when``)."""
        zone = zone.strip()
        if not zone:
            raise ValueError("indiquez la pièce")
        z = zone.lower()
        self.phone_free = {k: v for k, v in self.phone_free.items() if k.strip().lower() != z}
        if on:
            self.phone_free[zone] = when or iso_now()
        self.save()

    # -- appareils Wi-Fi / Bluetooth --------------------------------------------------------
    @property
    def inventory(self) -> Inventory:
        if self._inventory is None:
            self._inventory = Inventory(self.folder)
        return self._inventory

    def import_devices(self, path: str | Path, zone: str, clock_offset_s: float = 0.0):
        """Importe un fichier Pineapple / Coconut / WiGLE pour ``zone`` ; renvoie (import, lecture)."""
        zone = self.add_zone(zone)
        record, result = self.inventory.import_file(path, zone, clock_offset_s)
        self.write_inventory()
        self.write_summary()
        return record, result

    def write_inventory(self) -> Optional[Path]:
        if not self.inventory.observations:
            return None
        return self.inventory.write_csv(whitelist=self.device_whitelist)

    def add_device_whitelist(self, entry: DeviceWhitelistEntry) -> None:
        key = (entry.mac, (entry.nom or "").lower())
        if all((e.mac, (e.nom or "").lower()) != key for e in self.device_whitelist):
            self.device_whitelist.append(entry)
        self.save()
        self.write_inventory()
        self.write_summary()

    def remove_device_whitelist(self, entry: DeviceWhitelistEntry) -> None:
        self.device_whitelist[:] = [e for e in self.device_whitelist if e is not entry]
        self.save()
        self.write_inventory()
        self.write_summary()

    def devices_for_survey(self, survey: Survey):
        inv = self.inventory
        if not inv.observations:
            return []
        key = (survey.name, survey.zone, len(inv.observations), self.window_s,
               tuple((e.mac, e.nom) for e in self.device_whitelist))
        cached = self._presence_cache.get(survey.name)
        if cached is None or cached[0] != key:
            cached = (key, inv.present_for_survey(survey, self.window_s, self.device_whitelist))
            self._presence_cache[survey.name] = cached
        return cached[1]

    def devices_comment(self, survey: Survey, signal: dict) -> str:
        """Appareils présents pendant le relevé, classés par rapport à la fréquence du signal."""
        if signal.get("statut") == "LEGITIME":
            return ""
        devices = self.devices_for_survey(survey)
        return Inventory.signal_comment(float(signal["frequenceHz"]), devices, self.window_s)

    # -- zones et relevés ------------------------------------------------------------
    @property
    def surveys_dir(self) -> Path:
        return self.folder / SURVEYS_DIR

    def add_zone(self, zone: str) -> str:
        zone = zone.strip()[:MAX_ZONE_CHARS]
        if zone and zone.lower() not in (z.lower() for z in self.zones):
            self.zones.append(zone)
            self.save()
        return zone

    def base_name(self, zone: str, antenna: str, gains: str, survey_type: str,
                  when: Optional[_dt.datetime] = None) -> str:
        """``AAAA-MM-JJ_salle_antenne_gains_TYPE_HHMMSS`` (unique dans le dossier des relevés)."""
        when = when or _dt.datetime.now()
        base = f"{when:%Y-%m-%d}_{slug(zone)}_{slug(antenna, 25)}_{gains}_{TYPE_SHORT[survey_type]}_{when:%H%M%S}"
        name, k = base, 2
        while any(self.surveys_dir.glob(name + "*")) or any(s.name == name for s in self.surveys):
            name = f"{base}-{k}"
            k += 1
        return name

    def add_survey(self, survey: Survey) -> None:
        self.add_zone(survey.zone)
        self.surveys.append(survey)
        self.save()
        self.write_summary()

    def path(self, file_name: Optional[str]) -> Optional[Path]:
        return self.surveys_dir / file_name if file_name else None

    def reference_for(self, zone: str) -> Optional[Survey]:
        """Dernière empreinte de référence de la zone."""
        refs = [s for s in self.surveys if s.type == "REFERENCE" and s.zone.lower() == zone.lower() and s.donnees]
        return refs[-1] if refs else None

    def write_summary(self) -> Path:
        path = self.folder / SUMMARY_NAME
        with open(path, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f, delimiter=";")
            w.writerow(["Zone", "Type", "Début", "Fin", "Fréquence (MHz)", "Niveau (dB)", "Statut", "Commentaire",
                        "Antenne", "Réglages", "Image", "Données", "Appareils Wi-Fi / Bluetooth présents"])
            for s in self.surveys:
                settings = ", ".join(f"{k}={v}" for k, v in s.reglages.items() if k != "antenne")
                rows = s.signaux or [None]
                for sig in rows:
                    freq = f"{sig['frequenceHz'] / 1e6:.4f}".replace(".", ",") if sig else ""
                    level = f"{sig['niveau']:.1f}".replace(".", ",") if sig and sig.get("niveau") is not None else ""
                    w.writerow([s.zone, SURVEY_TYPES.get(s.type, s.type), s.debut, s.fin, freq, level,
                                sig["statut"] if sig else "aucun signal", (sig or {}).get("commentaire", ""),
                                s.reglages.get("antenne", ""), settings, s.image or "", s.donnees or "",
                                self.devices_comment(s, sig) if sig else ""])
        return path

    # -- export ------------------------------------------------------------------------
    def detections(self, zones=None) -> list[dict]:
        """Détections Wi-Fi, Bluetooth et Sub-GHz au format d'échange (voir ``detections.py``)."""
        from .detections import mission_detections
        return mission_detections(self, zones)

    def export(self, surveys: Optional[list[Survey]] = None, software_version: str = "",
               device: Optional[dict] = None, when: Optional[_dt.datetime] = None,
               include_detections: bool = True, prefix: str = "paquet-intelliris") -> list[Path]:
        """Exporte un ou plusieurs paquets Intelliris (100 relevés au plus par paquet).

        Les détections (toutes, ou celles des zones des relevés choisis) vont dans le
        premier paquet, qui passe alors en version 2 du format.
        ``prefix`` : début du nom des dossiers (``export-resultats`` dans l'édition autonome).
        """
        everything = surveys is None
        surveys = list(self.surveys if surveys is None else surveys)
        detections: list[dict] = []
        if include_detections:
            detections = self.detections(None if everything else {s.zone for s in surveys})
        if not surveys and not detections:
            raise ValueError("aucun relevé ni aucune détection à exporter")
        when = when or _dt.datetime.now()
        chunks = [surveys[i:i + MAX_SURVEYS] for i in range(0, len(surveys), MAX_SURVEYS)] or [[]]
        out = []
        for k, chunk in enumerate(chunks, 1):
            name = f"{prefix}_{when:%Y-%m-%d_%H%M%S}" + (f"_{k}" if len(chunks) > 1 else "")
            items = []
            for s in chunk:
                files = {}
                if s.image:
                    files["IMAGE"] = self.path(s.image)
                if s.donnees:
                    files["DONNEES"] = self.path(s.donnees)
                items.append((s.exchange_entry(self.devices_comment), files))
            out.append(export_package(self.folder / name, items, software_version, device, self.sheet,
                                      detections if k == 1 else ()).parent)
        return out
