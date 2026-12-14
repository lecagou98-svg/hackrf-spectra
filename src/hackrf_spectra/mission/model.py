"""Dossier de mission OSE sur disque.

Un dossier par mission (sur la clé chiffrée) :

- ``mission.json`` : fiche de mission, zones, liste blanche et liste des relevés ;
- ``releves/`` : pour chaque relevé, l'image PNG, la crête CSV (format hackrf_sweep)
  et le fichier brut de tous les balayages (``…_brut.csv``) ;
- ``synthese-signaux.csv`` : tous les signaux de tous les relevés, pour le rapport
  (séparateur « ; », s'ouvre dans Excel) ;
- ``paquet-intelliris_…/`` : paquets exportés pour Intelliris (manifeste + PNG + CSV).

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

    def exchange_entry(self) -> dict:
        """Partie « relevé » du manifeste Intelliris (sans les fichiers)."""
        e = {"zone": self.zone[:MAX_ZONE_CHARS], "type": self.type, "debut": self.debut, "fin": self.fin,
             "frequenceMinHz": int(self.frequenceMinHz), "frequenceMaxHz": int(self.frequenceMaxHz),
             "resolutionHz": round(float(self.resolutionHz), 2), "unite": self.unite,
             "reglages": dict(self.reglages)}
        note = self.note.strip()
        if self.reference:
            note = (note + "\n" if note else "") + f"Comparé à : {self.reference}"
        if note:
            e["note"] = note
        e["signaux"] = sorted(self.signaux, key=lambda s: (STATUS_ORDER.get(s["statut"], 9), -(s.get("niveau") or -999)))[:MAX_SIGNALS]
        return e

    @property
    def suspects(self) -> int:
        return sum(1 for s in self.signaux if s["statut"] == "SUSPECT")


class Mission:
    def __init__(self, folder: str | Path, name: str, sheet: Optional[MissionSheet] = None,
                 created: Optional[str] = None):
        self.folder = Path(folder)
        self.name = name
        self.sheet = sheet
        self.created = created or iso_now()
        self.zones: list[str] = list(sheet.zones) if sheet else []
        self.whitelist: list[WhitelistEntry] = []
        self.surveys: list[Survey] = []

    # -- création / ouverture ----------------------------------------------------
    @classmethod
    def create(cls, parent: str | Path, sheet: Optional[MissionSheet] = None, name: str = "",
               today: Optional[_dt.date] = None) -> "Mission":
        today = today or _dt.date.today()
        label = sheet.dossier if sheet else name
        if not label.strip():
            raise ValueError("donnez un nom à la mission")
        base = Path(parent) / f"{today:%Y-%m-%d}_{slug(label)}"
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
        m.surveys = [Survey(**s) for s in data.get("releves", [])]
        (folder / SURVEYS_DIR).mkdir(exist_ok=True)
        return m

    def save(self) -> None:
        data = {"format": STATE_FORMAT, "version": 1, "nom": self.name, "creeLe": self.created,
                "ficheMission": self.sheet.to_json() if self.sheet else None, "zones": self.zones,
                "listeBlanche": [e.to_json() for e in self.whitelist],
                "releves": [asdict(s) for s in self.surveys]}
        tmp = self.folder / (STATE_NAME + ".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        os.replace(tmp, self.folder / STATE_NAME)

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
                        "Antenne", "Réglages", "Image", "Données"])
            for s in self.surveys:
                settings = ", ".join(f"{k}={v}" for k, v in s.reglages.items() if k != "antenne")
                rows = s.signaux or [None]
                for sig in rows:
                    freq = f"{sig['frequenceHz'] / 1e6:.4f}".replace(".", ",") if sig else ""
                    level = f"{sig['niveau']:.1f}".replace(".", ",") if sig and sig.get("niveau") is not None else ""
                    w.writerow([s.zone, SURVEY_TYPES.get(s.type, s.type), s.debut, s.fin, freq, level,
                                sig["statut"] if sig else "aucun signal", (sig or {}).get("commentaire", ""),
                                s.reglages.get("antenne", ""), settings, s.image or "", s.donnees or ""])
        return path

    # -- export ------------------------------------------------------------------------
    def export(self, surveys: Optional[list[Survey]] = None, software_version: str = "",
               device: Optional[dict] = None, when: Optional[_dt.datetime] = None) -> list[Path]:
        """Exporte un ou plusieurs paquets Intelliris (100 relevés au plus par paquet)."""
        surveys = list(self.surveys if surveys is None else surveys)
        if not surveys:
            raise ValueError("aucun relevé à exporter")
        when = when or _dt.datetime.now()
        chunks = [surveys[i:i + MAX_SURVEYS] for i in range(0, len(surveys), MAX_SURVEYS)]
        out = []
        for k, chunk in enumerate(chunks, 1):
            name = f"paquet-intelliris_{when:%Y-%m-%d_%H%M%S}" + (f"_{k}" if len(chunks) > 1 else "")
            items = []
            for s in chunk:
                files = {}
                if s.image:
                    files["IMAGE"] = self.path(s.image)
                if s.donnees:
                    files["DONNEES"] = self.path(s.donnees)
                items.append((s.exchange_entry(), files))
            out.append(export_package(self.folder / name, items, software_version, device, self.sheet).parent)
        return out
