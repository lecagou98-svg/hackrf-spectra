"""Historique client : comparer la mission en cours avec le contrôle précédent chez le même client.

La méthode OSE conserve l'empreinte de chaque pièce au dossier client pour le contrôle
suivant. Ce module retrouve ce contrôle précédent et dit, pièce par pièce, ce qui a changé :

- **signaux RF** : le dernier relevé de la pièce (empreinte de référence de préférence) est
  comparé au relevé de la même pièce lors du contrôle précédent (balayage final de
  préférence : c'est l'état « propre » laissé au client, après les éventuels retraits).
  Un signal hors liste blanche plus fort qu'avant de la marge (6 dB par défaut), ou absent
  avant, est **nouveau depuis le contrôle précédent** ; un signal d'avant qui a baissé de la
  marge a **disparu** (information). Les niveaux d'avant sont corrigés de l'écart de gain
  entre les antennes (profils d'antenne) ; un écart de réglages est signalé ;
- **appareils Wi-Fi / Bluetooth** : adresses vues dans la pièce maintenant et pas lors du
  contrôle précédent (et l'inverse). Les adresses qui changent souvent (téléphones) sont
  laissées de côté : elles seraient toutes « nouvelles » ;
- **pièces** : pièces contrôlées la dernière fois et pas encore cette fois ;
- **liste blanche** : émetteurs légitimes d'avant absents de la liste actuelle (à reprendre).

Le contrôle précédent est cherché à côté du dossier de la mission (même dossier
« Missions ») : mission du même client (champ « Client / site », sans tenir compte des
majuscules ni des accents), la plus récente créée avant celle-ci. Il peut aussi être
choisi à la main.
"""

from __future__ import annotations

import csv
import datetime as _dt
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional, Sequence

import numpy as np

from ..io.sweep_csv import read_sweep_csv
from .antennas import AntennaProfile, antenna_correction, survey_profile
from .compare import DEFAULT_MARGIN_DB, MIN_TOLERANCE_HZ, reference_level
from .intelliris import SURVEY_TYPES
from .model import STATE_FORMAT, STATE_NAME, Mission, Survey, default_client, slug

REPORT_NAME = "comparaison-controle-precedent.csv"

NOUVEAU = "NOUVEAU"
DISPARU = "DISPARU"
INCHANGE = "INCHANGE"
INFO = "INFO"
ATTENTION = "ATTENTION"
STATUS_LABELS = {NOUVEAU: "Nouveau depuis le contrôle précédent", DISPARU: "Disparu depuis le contrôle précédent",
                 INCHANGE: "Déjà présent la dernière fois", INFO: "Information", ATTENTION: "Attention"}

CAT_RF = "Signal RF"
CAT_DEVICE = "Appareil Wi-Fi / Bluetooth"
CAT_ZONE = "Pièce"
CAT_WHITELIST = "Liste blanche"
CAT_SETTINGS = "Réglages"
ALL_ZONES = "(toutes les pièces)"

# Relevé retenu dans chaque mission : maintenant, l'empreinte du jour ; avant, l'état laissé au client.
CURRENT_PREFERENCE = ("REFERENCE", "CONTROLE", "FINAL")
PREVIOUS_PREFERENCE = ("FINAL", "REFERENCE", "CONTROLE")


@dataclass
class HistoryRow:
    zone: str
    category: str
    status: str
    item: str
    before: str = ""
    now: str = ""
    delta: str = ""
    comment: str = ""


@dataclass
class HistoryReport:
    previous_name: str
    previous_date: str
    previous_folder: Path
    rows: list[HistoryRow] = field(default_factory=list)

    def new_count(self, zone: Optional[str] = None) -> int:
        key = slug(zone) if zone is not None else None
        return sum(1 for r in self.rows if r.status == NOUVEAU and (key is None or slug(r.zone) == key))

    def zone_summary(self, zone: str) -> str:
        key = slug(zone)
        rows = [r for r in self.rows if slug(r.zone) == key]
        new_rf = sum(1 for r in rows if r.status == NOUVEAU and r.category == CAT_RF)
        new_dev = sum(1 for r in rows if r.status == NOUVEAU and r.category == CAT_DEVICE)
        gone = sum(1 for r in rows if r.status == DISPARU)
        warn = [r.comment for r in rows if r.status == ATTENTION]
        text = (f"Contrôle précédent ({self.previous_date}) : {new_rf} signal(aux) RF et {new_dev} appareil(s) "
                f"nouveau(x) dans « {zone} », {gone} disparu(s).")
        if warn:
            text += " " + " ".join(warn)
        return text


# -- recherche du contrôle précédent ------------------------------------------------------------
def _created(text: Optional[str]) -> Optional[_dt.datetime]:
    if not text:
        return None
    try:
        d = _dt.datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    return d if d.tzinfo is not None else d.astimezone()


def _client_of(data: dict) -> str:
    if isinstance(data.get("client"), str) and data["client"].strip():
        return data["client"].strip()
    sheet = data.get("ficheMission")
    if isinstance(sheet, dict):
        return str(sheet.get("bien") or sheet.get("lieu") or sheet.get("dossier") or "").strip()
    return default_client(None, str(data.get("nom", "")))


@dataclass
class MissionSummary:
    folder: Path
    name: str
    client: str
    created: Optional[_dt.datetime]
    surveys: int

    def label(self) -> str:
        when = self.created.astimezone().strftime("%d/%m/%Y") if self.created else "date inconnue"
        return f"{self.name} ({when}, {self.surveys} relevé(s))"


def scan_missions(root: str | Path) -> list[MissionSummary]:
    """Missions rangées directement dans ``root`` (lecture rapide de ``mission.json``)."""
    out = []
    try:
        children = [p for p in Path(root).iterdir() if p.is_dir()]
    except OSError:
        return out
    for d in children:
        try:
            data = json.loads((d / STATE_NAME).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError, UnicodeDecodeError):
            continue
        if not isinstance(data, dict) or data.get("format") != STATE_FORMAT:
            continue
        out.append(MissionSummary(d, str(data.get("nom", d.name)), _client_of(data), _created(data.get("creeLe")),
                                  len(data.get("releves", []) or [])))
    return out


def resolve_previous(mission: Mission) -> Optional[Path]:
    """Dossier du contrôle précédent : celui choisi à la main, sinon le plus récent du même client."""
    if mission.previous:
        p = Path(mission.previous)
        if not p.is_absolute():
            p = mission.folder.parent / p
        if (p / STATE_NAME).is_file():
            return p
    return find_previous(mission)


def find_previous(mission: Mission) -> Optional[Path]:
    key = slug(mission.client or "")
    if not mission.client.strip():
        return None
    mine = _created(mission.created)
    me = mission.folder.resolve()
    best: Optional[MissionSummary] = None
    for m in scan_missions(mission.folder.parent):
        if m.folder.resolve() == me or slug(m.client) != key or m.surveys == 0:
            continue
        if mine is not None and m.created is not None and m.created >= mine:
            continue
        if best is None or (m.created or _dt.datetime.min.replace(tzinfo=_dt.timezone.utc)) > \
                (best.created or _dt.datetime.min.replace(tzinfo=_dt.timezone.utc)):
            best = m
    return best.folder if best is not None else None


def previous_reference(mission: Mission, folder: Path, zone: str) -> Optional[Path]:
    """CSV du relevé à prendre comme point de comparaison dans le contrôle précédent, pour ``zone``."""
    prev = Mission.open(folder)
    s = pick_survey(prev, zone, PREVIOUS_PREFERENCE)
    return prev.path(s.donnees) if s is not None else None


# -- comparaison ----------------------------------------------------------------------------------
def pick_survey(mission: Mission, zone: str, preference: Sequence[str]) -> Optional[Survey]:
    """Dernier relevé de ``zone`` du premier type disponible dans ``preference``."""
    key = slug(zone)
    for t in preference:
        found = [s for s in mission.surveys if s.type == t and slug(s.zone) == key and s.donnees
                 and mission.path(s.donnees).is_file()]
        if found:
            return found[-1]
    return None


def _fr(text: str) -> str:
    return text.replace(".", ",")


def _mhz(hz: float) -> str:
    return _fr(f"{hz / 1e6:.3f} MHz")


def _db(v: Optional[float]) -> str:
    return "" if v is None else _fr(f"{v:.1f} dB")


def _survey_label(s: Survey) -> str:
    return f"{SURVEY_TYPES.get(s.type, s.type)} du {s.debut[8:10]}/{s.debut[5:7]}/{s.debut[:4]} {s.debut[11:16]}"


def _settings_problems(cur: Survey, prev: Survey) -> list[str]:
    a, b = cur.reglages, prev.reglages
    out = []
    pairs = (("gainLnaDb", "LNA"), ("gainVgaDb", "VGA"), ("ampliHackrf", "ampli HackRF"), ("ampliExterneDb", "ampli externe"))
    for key, label in pairs:
        if a.get(key) != b.get(key):
            out.append(f"{label} {b.get(key)} avant, {a.get(key)} maintenant")
    bw_a, bw_b = float(cur.resolutionHz or 0), float(prev.resolutionHz or 0)
    if bw_a > 0 and bw_b > 0 and abs(bw_a / bw_b - 1) > 0.1:
        out.append(_fr(f"cases de {bw_b / 1e3:.0f} kHz avant, {bw_a / 1e3:.0f} kHz maintenant"))
    return out


def _is_whitelisted(freq_hz: float, whitelists) -> Optional[str]:
    for wl in whitelists:
        for e in wl:
            if e.matches(freq_hz):
                return e.label or "liste blanche"
    return None


def compare_zone_rf(current: Mission, previous: Mission, zone: str, margin_db: float,
                    profile_for: Callable[[str], Optional[AntennaProfile]]) -> list[HistoryRow]:
    cur_s = pick_survey(current, zone, CURRENT_PREFERENCE)
    prev_s = pick_survey(previous, zone, PREVIOUS_PREFERENCE)
    if cur_s is None or prev_s is None:
        which = "cette fois" if cur_s is None else "la dernière fois"
        return [HistoryRow(zone, CAT_RF, INFO, "Pas de comparaison RF",
                           comment=f"Aucun relevé HackRF de cette pièce {which}.")]
    try:
        cur = read_sweep_csv(current.path(cur_s.donnees))
        prev = read_sweep_csv(previous.path(prev_s.donnees))
    except (OSError, ValueError) as exc:
        return [HistoryRow(zone, CAT_RF, INFO, "Pas de comparaison RF", comment=f"Relevé illisible : {exc}")]
    rows = [HistoryRow(zone, CAT_RF, INFO, "Relevés comparés", before=_survey_label(prev_s), now=_survey_label(cur_s))]
    problems = _settings_problems(cur_s, prev_s)
    if problems:
        rows.append(HistoryRow(zone, CAT_SETTINGS, ATTENTION, "Réglages différents",
                               comment="Comparaison faussée : " + " ; ".join(problems) + "."))
    a_prev = prev_s.reglages.get("antenne", "")
    a_cur = cur_s.reglages.get("antenne", "")
    corr = antenna_correction(prev.freqs, a_prev, survey_profile(prev_s) or profile_for(a_prev),
                              a_cur, survey_profile(cur_s) or profile_for(a_cur))
    if corr.note:
        rows.append(HistoryRow(zone, CAT_SETTINGS, ATTENTION if not corr.corrected.any() else INFO,
                               "Antennes différentes", before=a_prev, now=a_cur, comment=corr.note))
    prev_db = prev.max_db.astype(np.float64) + corr.offsets_db
    # Niveaux actuels ramenés à l'antenne d'avant, pour l'autre sens (signaux disparus).
    corr_back = antenna_correction(cur.freqs, a_cur, survey_profile(cur_s) or profile_for(a_cur),
                                   a_prev, survey_profile(prev_s) or profile_for(a_prev))
    cur_db = cur.max_db.astype(np.float64) + corr_back.offsets_db
    whitelists = (current.whitelist, previous.whitelist)
    half = max(MIN_TOLERANCE_HZ, 2 * max(cur.bin_width, prev.bin_width))

    seen_new = []
    for sig in sorted(cur_s.signaux, key=lambda s: -(s.get("niveau") or -999)):
        f = float(sig["frequenceHz"])
        level = sig.get("niveau")
        if level is None or _is_whitelisted(f, whitelists):
            continue
        before = reference_level(prev.freqs, prev_db, f, half)
        if before is None:
            rows.append(HistoryRow(zone, CAT_RF, INFO, _mhz(f), now=_db(level),
                                   comment="Fréquence hors de la plage du relevé précédent."))
            continue
        diff = float(level) - before
        if diff >= margin_db:
            seen_new.append(f)
            rows.append(HistoryRow(zone, CAT_RF, NOUVEAU, _mhz(f), before=_db(before), now=_db(level),
                                   delta=_fr(f"+{diff:.1f} dB"), comment=(sig.get("commentaire") or "")[:200]))
        else:
            rows.append(HistoryRow(zone, CAT_RF, INCHANGE, _mhz(f), before=_db(before), now=_db(level),
                                   delta=_fr(f"{diff:+.1f} dB")))
    for sig in prev_s.signaux:
        f = float(sig["frequenceHz"])
        level = sig.get("niveau")
        if level is None or _is_whitelisted(f, whitelists):
            continue
        now = reference_level(cur.freqs, cur_db, f, half)
        if now is not None and float(level) - now >= margin_db:
            rows.append(HistoryRow(zone, CAT_RF, DISPARU, _mhz(f), before=_db(level), now=_db(now),
                                   delta=_fr(f"{now - float(level):+.1f} dB"),
                                   comment="Émetteur d'avant nettement plus faible ou absent aujourd'hui."))
    return rows


def compare_zone_devices(current: Mission, previous: Mission, zone: str) -> list[HistoryRow]:
    from .timeline import is_rotating

    key = slug(zone)

    def devices(m: Mission):
        out = {}
        for d in m.inventory.devices():
            if any(slug(o.zone) == key for o in d.observations) and not is_rotating(d):
                out[(d.mac, d.techno)] = d
        return out

    cur, prev = devices(current), devices(previous)
    if not cur or not prev:
        if cur or prev:
            which = "cette fois" if not cur else "la dernière fois"
            return [HistoryRow(zone, CAT_DEVICE, INFO, "Pas de comparaison Wi-Fi / Bluetooth",
                               comment=f"Aucun inventaire de cette pièce {which}.")]
        return []
    wl = list(current.device_whitelist) + list(previous.device_whitelist)
    prev_macs = {mac for mac, _ in prev}
    rows = []
    for (mac, _techno), d in sorted(cur.items()):
        if mac in prev_macs or any(w.matches(d.mac, d.names) for w in wl):
            continue
        rows.append(HistoryRow(zone, CAT_DEVICE, NOUVEAU, d.summary(),
                               now=f"{d.best_rssi} dBm" if d.best_rssi is not None else "",
                               comment="Adresse jamais vue dans cette pièce lors du contrôle précédent."))
    cur_macs = {mac for mac, _ in cur}
    for (mac, _techno), d in sorted(prev.items()):
        if mac not in cur_macs:
            rows.append(HistoryRow(zone, CAT_DEVICE, DISPARU, d.summary(),
                                   before=f"{d.best_rssi} dBm" if d.best_rssi is not None else ""))
    return rows


def compare_missions(current: Mission, previous_folder: str | Path, margin_db: float = DEFAULT_MARGIN_DB,
                     profile_for: Callable[[str], Optional[AntennaProfile]] = lambda name: None,
                     zones: Optional[Sequence[str]] = None) -> HistoryReport:
    """Compare ``current`` au contrôle rangé dans ``previous_folder`` (toutes les pièces, ou ``zones``)."""
    previous = Mission.open(previous_folder)
    created = _created(previous.created)
    report = HistoryReport(previous.name, created.astimezone().strftime("%d/%m/%Y") if created else "date inconnue",
                           previous.folder)
    prev_keys = {slug(z): z for z in previous.zones}
    cur_keys = {slug(z): z for z in current.zones}
    wanted = [slug(z) for z in zones] if zones is not None else list(dict.fromkeys([*cur_keys, *prev_keys]))
    for key in wanted:
        zone = cur_keys.get(key) or prev_keys.get(key) or key
        if key not in prev_keys:
            report.rows.append(HistoryRow(zone, CAT_ZONE, INFO, "Pièce nouvelle",
                                          comment="Pas contrôlée la dernière fois : pas de point de comparaison."))
            continue
        if zones is None and not any(slug(s.zone) == key for s in current.surveys) and \
                not any(slug(o.zone) == key for o in current.inventory.observations):
            report.rows.append(HistoryRow(zone, CAT_ZONE, INFO, "Pas encore contrôlée cette fois",
                                          comment="Pièce contrôlée la dernière fois, sans relevé ni inventaire aujourd'hui."))
            continue
        report.rows += compare_zone_rf(current, previous, zone, margin_db, profile_for)
        report.rows += compare_zone_devices(current, previous, zone)
    if zones is None:
        known = [(round(e.freq_hz), round(e.tolerance_hz)) for e in current.whitelist]
        for e in previous.whitelist:
            if (round(e.freq_hz), round(e.tolerance_hz)) not in known:
                report.rows.append(HistoryRow(ALL_ZONES, CAT_WHITELIST, INFO, _mhz(e.freq_hz), before=e.label,
                                              comment="Émetteur légitime la dernière fois, absent de la liste "
                                                      "actuelle (« Reprendre la liste d'une autre mission… »)."))
    order = {NOUVEAU: 0, ATTENTION: 1, DISPARU: 2, INFO: 3, INCHANGE: 4}
    report.rows.sort(key=lambda r: (r.zone == ALL_ZONES, slug(r.zone), order.get(r.status, 9)))
    return report


def write_report(mission: Mission, report: HistoryReport, path: Optional[Path] = None) -> Path:
    path = path or mission.folder / REPORT_NAME
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow([f"Comparaison avec le contrôle précédent : {report.previous_name} ({report.previous_date})"])
        w.writerow(["Pièce", "Catégorie", "Statut", "Élément", "Avant", "Maintenant", "Écart", "Commentaire"])
        for r in report.rows:
            w.writerow([r.zone, r.category, STATUS_LABELS.get(r.status, r.status), r.item, r.before, r.now,
                        r.delta, r.comment])
    return path
