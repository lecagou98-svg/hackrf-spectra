"""Échange par fichiers avec Intelliris Gestion (docs/RELEVES-RF.md d'Intelliris).

- Intelliris → analyseur : « fiche de mission » JSON (``intelliris-fiche-mission-rf``, version 1).
- Analyseur → Intelliris : « paquet de relevés » = un dossier avec ``manifeste.json``
  (``hackrf-spectra-releves``) et les PNG / CSV qu'il cite, chacun avec son SHA-256.
  Version 1 : relevés spectraux seulement. Version 2 : en plus, ``detections`` = les
  appareils Wi-Fi / Bluetooth (Pineapple, M5StickC, Coconut, WiGLE) et les télécommandes
  ou capteurs Sub-GHz décodés par le Flipper, par zone. Un paquet sans détection reste
  en version 1, lisible par un Intelliris qui ne connaît pas la version 2.

Les règles d'Intelliris sont reprises ici pour refuser un paquet invalide avant
l'import (Intelliris refuse tout le paquet à la moindre erreur).
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional, Sequence

MISSION_FORMAT = "intelliris-fiche-mission-rf"
MANIFEST_FORMAT = "hackrf-spectra-releves"
FORMAT_VERSION = 1          # fiche de mission ; manifeste sans détection
DETECTIONS_VERSION = 2      # manifeste avec détections
MANIFEST_NAME = "manifeste.json"

SURVEY_TYPES = {
    "REFERENCE": "Empreinte de référence",
    "CONTROLE": "Balayage de contrôle",
    "FINAL": "Balayage final",
    "LOCALISATION": "Localisation d'un signal",
}
SIGNAL_STATUSES = ("LEGITIME", "SUSPECT", "INCONNU")
DETECTION_TECHNOS = {
    "WIFI_AP": "Wi-Fi (point d'accès)",
    "WIFI_CLIENT": "Wi-Fi (appareil client)",
    "BT": "Bluetooth classique",
    "BLE": "Bluetooth basse consommation",
    "SUBGHZ": "Sub-GHz (télécommande, capteur)",
}
MAX_DETECTIONS = 5000

MAX_SURVEYS = 100
MAX_SIGNALS = 200
MAX_ZONE_CHARS = 200
MAX_FILE_BYTES = 40 * 1024 * 1024
MAX_PACKAGE_BYTES = 200 * 1024 * 1024
MAX_FREQUENCY_HZ = 100e9
ISO_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2}(\.\d+)?)?(Z|[+-]\d{2}:\d{2})$")
BAD_NAME_RE = re.compile(r'[\\/:*?"<>|\x00-\x1f]')


class MissionFileError(ValueError):
    """Fiche de mission illisible ou d'un autre format."""


@dataclass
class MissionSheet:
    dossier: str
    fiche: str
    bien: str
    lieu: Optional[str]
    zones: list[str] = field(default_factory=list)
    created: Optional[str] = None

    def to_json(self) -> dict:
        return {"format": MISSION_FORMAT, "version": FORMAT_VERSION, "creeLe": self.created,
                "dossier": self.dossier, "fiche": self.fiche, "bien": self.bien, "lieu": self.lieu,
                "zones": list(self.zones)}


def _text(v, name: str, required: bool = True, maxlen: int = 300) -> Optional[str]:
    if v is None and not required:
        return None
    if not isinstance(v, str) or (required and not v.strip()):
        raise MissionFileError(f"fiche de mission : champ « {name} » absent ou invalide")
    return v.strip()[:maxlen]


def parse_mission_sheet(data) -> MissionSheet:
    if not isinstance(data, dict) or data.get("format") != MISSION_FORMAT:
        raise MissionFileError("ce fichier n'est pas une fiche de mission Intelliris "
                               f"(format attendu : « {MISSION_FORMAT} »)")
    if data.get("version") != FORMAT_VERSION:
        raise MissionFileError(f"version de fiche de mission non prise en charge ({data.get('version')!r}) : "
                               f"ce logiciel lit la version {FORMAT_VERSION}")
    zones_raw = data.get("zones", [])
    if not isinstance(zones_raw, list) or not all(isinstance(z, str) for z in zones_raw):
        raise MissionFileError("fiche de mission : « zones » doit être une liste de textes")
    zones: list[str] = []
    for z in zones_raw:
        z = z.strip()[:MAX_ZONE_CHARS]
        if z and z.lower() not in (x.lower() for x in zones):
            zones.append(z)
    return MissionSheet(
        dossier=_text(data.get("dossier"), "dossier", maxlen=40),
        fiche=_text(data.get("fiche"), "fiche", maxlen=60),
        bien=_text(data.get("bien"), "bien", required=False) or "",
        lieu=_text(data.get("lieu"), "lieu", required=False) or None,
        zones=zones,
        created=data.get("creeLe") if isinstance(data.get("creeLe"), str) else None,
    )


def read_mission_sheet(path: str | Path) -> MissionSheet:
    try:
        raw = Path(path).read_text(encoding="utf-8-sig")
        data = json.loads(raw)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise MissionFileError(f"fiche de mission illisible : {exc}") from exc
    return parse_mission_sheet(data)


def sha256_file(path: str | Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def is_plain_file_name(name: str) -> bool:
    return 0 < len(name) <= 200 and not BAD_NAME_RE.search(name) and name not in (".", "..")


def validate_manifest(m: dict) -> list[str]:
    """Contrôles d'Intelliris (src/lib/inspections/rf.ts, parseRfManifest) ; liste vide = valide."""
    errors: list[str] = []
    version = m.get("version")
    if m.get("format") != MANIFEST_FORMAT or version not in (FORMAT_VERSION, DETECTIONS_VERSION):
        return ["format ou version du manifeste"]
    releves = m.get("releves")
    detections = m.get("detections")
    if version == FORMAT_VERSION and detections is not None:
        return ["détections : version 2 du manifeste nécessaire"]
    if detections is not None and (not isinstance(detections, list) or len(detections) > MAX_DETECTIONS):
        return [f"détections : liste de {MAX_DETECTIONS} au plus"]
    low = 0 if version == DETECTIONS_VERSION and detections else 1
    if not isinstance(releves, list) or not low <= len(releves) <= MAX_SURVEYS:
        return [f"{low} à {MAX_SURVEYS} relevés par manifeste"]
    errors += validate_detections(detections or [])
    seen: set[str] = set()
    for k, r in enumerate(releves, 1):
        w = f"relevé {k}"
        if not isinstance(r.get("zone"), str) or not r["zone"].strip() or len(r["zone"]) > MAX_ZONE_CHARS:
            errors.append(f"{w} : zone")
        if r.get("type") not in SURVEY_TYPES:
            errors.append(f"{w} : type")
        if not isinstance(r.get("debut"), str) or not ISO_RE.match(r["debut"]):
            errors.append(f"{w} : début sans fuseau")
        if r.get("fin") is not None and (not isinstance(r["fin"], str) or not ISO_RE.match(r["fin"])):
            errors.append(f"{w} : fin sans fuseau")
        fmin, fmax = r.get("frequenceMinHz"), r.get("frequenceMaxHz")
        if not all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in (fmin, fmax)) \
                or fmin < 0 or fmax > MAX_FREQUENCY_HZ or fmin >= fmax:
            errors.append(f"{w} : plage de fréquences")
        if r.get("resolutionHz") is not None and not (isinstance(r["resolutionHz"], (int, float)) and r["resolutionHz"] > 0):
            errors.append(f"{w} : résolution")
        if not isinstance(r.get("unite"), str) or not r["unite"].strip() or len(r["unite"]) > 20:
            errors.append(f"{w} : unité")
        reg = r.get("reglages")
        if reg is not None and (not isinstance(reg, dict) or not all(isinstance(v, (str, int, float, bool)) for v in reg.values())):
            errors.append(f"{w} : réglages (valeurs simples seulement)")
        sig = r.get("signaux", [])
        if not isinstance(sig, list) or len(sig) > MAX_SIGNALS:
            errors.append(f"{w} : signaux")
        else:
            for s in sig:
                if not isinstance(s.get("frequenceHz"), (int, float)) or s.get("statut") not in SIGNAL_STATUSES:
                    errors.append(f"{w} : signal invalide")
        roles: set[str] = set()
        files = r.get("fichiers") or []
        if not files:
            errors.append(f"{w} : aucun fichier")
        for f in files:
            name, role = f.get("nom", ""), f.get("role")
            ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
            if not is_plain_file_name(name) or name.lower() == MANIFEST_NAME:
                errors.append(f"{w} : nom de fichier {name!r}")
            elif role not in ("IMAGE", "DONNEES") or role in roles:
                errors.append(f"{w} : rôle {role!r}")
            elif (role == "IMAGE" and ext not in ("png", "jpg", "jpeg")) or (role == "DONNEES" and ext != "csv"):
                errors.append(f"{w} : extension de {name}")
            elif not re.fullmatch(r"[0-9a-fA-F]{64}", f.get("sha256", "")):
                errors.append(f"{w} : empreinte de {name}")
            elif name.lower() in seen:
                errors.append(f"{w} : {name} cité deux fois")
            roles.add(role)
            seen.add(name.lower())
    return errors


def validate_detections(detections: Sequence) -> list[str]:
    """Contrôles d'Intelliris sur les détections (parseRfManifest, version 2)."""
    errors: list[str] = []
    keys: set[tuple] = set()
    for k, d in enumerate(detections, 1):
        w = f"détection {k}"
        if not isinstance(d, dict):
            errors.append(f"{w} : contenu")
            continue
        for name, maxlen in (("zone", MAX_ZONE_CHARS), ("source", 100), ("identifiant", 200)):
            if not isinstance(d.get(name), str) or not d[name].strip() or len(d[name]) > maxlen:
                errors.append(f"{w} : {name}")
        if d.get("technologie") not in DETECTION_TECHNOS:
            errors.append(f"{w} : technologie")
        if d.get("statut") not in SIGNAL_STATUSES:
            errors.append(f"{w} : statut")
        if not isinstance(d.get("premierVu"), str) or not ISO_RE.match(d["premierVu"]):
            errors.append(f"{w} : premierVu sans fuseau")
        if d.get("dernierVu") is not None and (not isinstance(d["dernierVu"], str) or not ISO_RE.match(d["dernierVu"])):
            errors.append(f"{w} : dernierVu sans fuseau")
        for name in ("frequenceHz", "niveauDbm"):
            v = d.get(name)
            if v is not None and (not isinstance(v, (int, float)) or isinstance(v, bool)):
                errors.append(f"{w} : {name}")
        f = d.get("frequenceHz")
        if isinstance(f, (int, float)) and not 0 <= f <= MAX_FREQUENCY_HZ:
            errors.append(f"{w} : frequenceHz")
        n = d.get("observations")
        if n is not None and (not isinstance(n, int) or isinstance(n, bool) or n < 1):
            errors.append(f"{w} : observations")
        for name, maxlen in (("nom", 200), ("fabricant", 200), ("commentaire", 500)):
            if d.get(name) is not None and (not isinstance(d[name], str) or len(d[name]) > maxlen):
                errors.append(f"{w} : {name}")
        key = (str(d.get("zone", "")).strip().lower(), d.get("technologie"), str(d.get("identifiant", "")).strip().lower())
        if key in keys:
            errors.append(f"{w} : en double (même zone, technologie et identifiant)")
        keys.add(key)
    return errors


def build_manifest(surveys: Sequence[dict], software_version: str, device: Optional[dict],
                   sheet: Optional[MissionSheet], detections: Sequence[dict] = ()) -> dict:
    """Manifeste à partir de relevés déjà au format d'échange (``fichiers`` avec ``sha256``).

    Version 1 sans détection, version 2 avec.
    """
    m: dict = {"format": MANIFEST_FORMAT, "version": DETECTIONS_VERSION if detections else FORMAT_VERSION,
               "logiciel": {"nom": "hackrf-spectra", "version": software_version}}
    if device:
        m["materiel"] = {k: v for k, v in device.items() if isinstance(v, str) and v and v != "-"}
    if sheet is not None:
        m["mission"] = {"dossier": sheet.dossier, "fiche": sheet.fiche}
    m["releves"] = list(surveys)
    if detections:
        m["detections"] = list(detections)
    return m


def export_package(dest: str | Path, surveys: Sequence[tuple[dict, dict[str, Path]]], software_version: str,
                   device: Optional[dict], sheet: Optional[MissionSheet], detections: Sequence[dict] = ()) -> Path:
    """Copie les fichiers dans ``dest`` (créé, doit être vide) et écrit ``manifeste.json``.

    ``surveys`` : pour chaque relevé, la partie « relevé » du manifeste (sans ``fichiers``)
    et les fichiers à joindre par rôle (``{"IMAGE": chemin_png, "DONNEES": chemin_csv}``).
    Les empreintes sont calculées sur les copies. ``detections`` : appareils détectés
    (format v2), déjà au format d'échange.
    """
    dest = Path(dest)
    if not surveys and not detections:
        raise ValueError("aucun relevé ni aucune détection à exporter")
    if len(detections) > MAX_DETECTIONS:
        raise ValueError(f"{MAX_DETECTIONS} détections au plus par paquet")
    if len(surveys) > MAX_SURVEYS:
        raise ValueError(f"{MAX_SURVEYS} relevés au plus par paquet")
    total = 0
    names: set[str] = set()
    for _, files in surveys:
        for src in files.values():
            src = Path(src)
            size = src.stat().st_size  # OSError si un fichier a disparu
            if size > MAX_FILE_BYTES:
                raise ValueError(f"{src.name} dépasse 40 Mo : Intelliris le refuserait")
            if src.name.lower() in names:
                raise ValueError(f"deux fichiers portent le nom {src.name}")
            names.add(src.name.lower())
            total += size
    if total > MAX_PACKAGE_BYTES:
        raise ValueError("paquet de plus de 200 Mo : exportez les zones en plusieurs fois")
    dest.mkdir(parents=True, exist_ok=False)
    entries = []
    for releve, files in surveys:
        entry = dict(releve)
        entry["fichiers"] = []
        for role in ("IMAGE", "DONNEES"):
            src = files.get(role)
            if src is None:
                continue
            src = Path(src)
            target = dest / src.name
            shutil.copy2(src, target)
            entry["fichiers"].append({"nom": target.name, "role": role, "sha256": sha256_file(target)})
        entries.append(entry)
    manifest = build_manifest(entries, software_version, device, sheet, detections)
    errors = validate_manifest(manifest)
    if errors:
        raise ValueError("manifeste invalide : " + " ; ".join(errors[:5]))
    (dest / MANIFEST_NAME).write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return dest / MANIFEST_NAME
