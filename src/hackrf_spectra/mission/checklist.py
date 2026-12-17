"""Liste de contrôle par pièce, avec l'avancement de la mission.

Les étapes suivent le déroulé de la fiche OSE (section 4). Certaines se cochent toutes
seules à partir du dossier de mission (un relevé de référence enregistré dans la pièce,
un inventaire Wi-Fi importé…) ; les autres (préparation, fouille physique…) se cochent à la
main. Une étape peut aussi être marquée « sans objet » (par exemple : pas de Flipper
emporté), avec une note. Une étape automatique déjà faite ne peut pas être décochée : le
fichier qui la prouve est dans le dossier de mission.

Les coches manuelles sont rangées dans ``mission.json`` (« listeControle »). La liste est
aussi écrite dans ``liste-controle.csv`` pour le rapport.
"""

from __future__ import annotations

import csv
import datetime as _dt
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from .model import Mission, iso_now, slug

CSV_NAME = "liste-controle.csv"
STIMULATION_LOG = "stimulations.csv"
FLIPPER_LOGS = ("flipper-subghz.csv", "flipper-balayage.csv")

A_FAIRE = "A_FAIRE"
FAIT = "FAIT"
SANS_OBJET = "SANS_OBJET"
STATE_LABELS = {A_FAIRE: "À faire", FAIT: "Fait", SANS_OBJET: "Sans objet"}


@dataclass(frozen=True)
class Step:
    id: str
    label: str
    hint: str
    auto: bool          # se coche toute seule d'après le dossier de mission


STEPS = (
    Step("preparation", "Pièce préparée (téléphones en mode avion ou sortis, antenne au centre)",
         "Fiche OSE, étape 2.", False),
    Step("reference", "Empreinte de référence HackRF", "Relevé « Empreinte de référence » enregistré dans la pièce.", True),
    Step("liste_blanche", "Émetteurs légitimes identifiés (liste blanche)", "Fiche OSE, étape 4.", False),
    Step("controle", "Balayage de contrôle HackRF", "Relevé « Balayage de contrôle » enregistré dans la pièce.", True),
    Step("wifi_ble", "Inventaire Wi-Fi / Bluetooth", "Fichier Pineapple, M5StickC, Coconut ou WiGLE importé pour la pièce.", True),
    Step("subghz", "Sub-GHz au Flipper Zero", "Décodage ou balayage du Flipper noté pour la pièce.", True),
    Step("stimulation", "Provocation (son, porteuse, lumière, mouvement)",
         "Stimulation notée dans stimulations.csv pour la pièce, ou cochée à la main.", True),
    Step("fouille", "Fouille physique (visuelle, prises, mobilier ; NLJD, thermique, optique)",
         "Hors logiciel : à cocher à la main.", False),
    Step("suspects", "Signaux nouveaux traités (localisés, expliqués ou retirés)",
         "Fait tout seul si le dernier contrôle ou balayage final de la pièce n'a aucun signal nouveau.", True),
    Step("final", "Balayage final HackRF", "Relevé « Balayage final » enregistré dans la pièce.", True),
)
STEP_IDS = tuple(s.id for s in STEPS)


@dataclass
class StepState:
    step: Step
    state: str               # A_FAIRE, FAIT, SANS_OBJET
    automatic: bool          # état établi d'après les fichiers de la mission
    evidence: str            # preuve (relevé, fichier) ou note
    when: str = ""

    @property
    def done(self) -> bool:
        return self.state in (FAIT, SANS_OBJET)


def _zone_rows_in_log(path: Path, key: str) -> int:
    if not path.is_file():
        return 0
    n = 0
    try:
        with open(path, newline="", encoding="utf-8-sig") as f:
            for row in csv.DictReader(f, delimiter=";"):
                if slug(row.get("Zone") or "") == key:
                    n += 1
    except (OSError, csv.Error, UnicodeDecodeError):
        return n
    return n


def _hm(iso: str) -> str:
    return f"{iso[8:10]}/{iso[5:7]} {iso[11:16]}" if len(iso) >= 16 else iso


def automatic_states(mission: Mission, zone: str) -> dict[str, tuple[bool, str]]:
    """Étapes automatiques : (faite ?, preuve) d'après les fichiers de la mission."""
    key = slug(zone)
    surveys = [s for s in mission.surveys if slug(s.zone) == key]
    out: dict[str, tuple[bool, str]] = {}
    for step_id, survey_type in (("reference", "REFERENCE"), ("controle", "CONTROLE"), ("final", "FINAL")):
        found = [s for s in surveys if s.type == survey_type]
        out[step_id] = (bool(found), f"{len(found)} relevé(s), dernier le {_hm(found[-1].debut)}" if found else "")
    imports = [r for r in mission.inventory.imports if slug(r.zone) == key]
    out["wifi_ble"] = (bool(imports), ", ".join(sorted({r.source for r in imports})) if imports else "")
    n_flip = sum(_zone_rows_in_log(mission.folder / name, key) for name in FLIPPER_LOGS)
    out["subghz"] = (n_flip > 0, f"{n_flip} ligne(s) du Flipper" if n_flip else "")
    n_stim = _zone_rows_in_log(mission.folder / STIMULATION_LOG, key)
    out["stimulation"] = (n_stim > 0, f"{n_stim} stimulation(s) notée(s)" if n_stim else "")
    checks = [s for s in surveys if s.type in ("CONTROLE", "FINAL")]
    if checks:
        last = checks[-1]
        out["suspects"] = (last.suspects == 0,
                           f"aucun signal nouveau au dernier relevé ({_hm(last.debut)})" if last.suspects == 0
                           else f"{last.suspects} signal(aux) nouveau(x) au dernier relevé ({_hm(last.debut)})")
    else:
        out["suspects"] = (False, "")
    return out


def zone_states(mission: Mission, zone: str) -> list[StepState]:
    manual = mission.checklist.get(slug(zone), {})
    auto = automatic_states(mission, zone)
    out = []
    for step in STEPS:
        m = manual.get(step.id) or {}
        m_state, note, when = m.get("etat", A_FAIRE), m.get("note", ""), m.get("le", "")
        a_done, evidence = auto.get(step.id, (False, ""))
        if step.auto and a_done:
            out.append(StepState(step, FAIT, True, evidence + (f" ; {note}" if note else "")))
        elif m_state in (FAIT, SANS_OBJET):
            text = note or ("coché à la main" if m_state == FAIT else "")
            if evidence:
                text = f"{text} ({evidence})" if text else evidence
            out.append(StepState(step, m_state, False, text, when))
        else:
            out.append(StepState(step, A_FAIRE, False, evidence + (f" ; {note}" if evidence and note else note)))
    return out


def set_state(mission: Mission, zone: str, step_id: str, state: str, note: Optional[str] = None) -> None:
    """Coche (FAIT), marque sans objet ou remet à faire une étape ; ``note`` None garde la note."""
    if step_id not in STEP_IDS or state not in STATE_LABELS:
        raise ValueError(f"étape ou état inconnu : {step_id} / {state}")
    zone = mission.add_zone(zone)
    entries = mission.checklist.setdefault(slug(zone), {})
    entry = entries.get(step_id, {})
    if note is not None:
        entry["note"] = note.strip()[:300]
    entry["etat"] = state
    entry["le"] = iso_now()
    if state == A_FAIRE and not entry.get("note"):
        entries.pop(step_id, None)
    else:
        entries[step_id] = entry
    mission.save()


@dataclass
class Progress:
    done: int
    total: int

    @property
    def percent(self) -> int:
        return int(round(100 * self.done / self.total)) if self.total else 0


def zone_progress(states: list[StepState]) -> Progress:
    return Progress(sum(1 for s in states if s.done), len(states))


def mission_progress(mission: Mission) -> tuple[Progress, dict[str, list[StepState]]]:
    zones = {z: zone_states(mission, z) for z in mission.zones}
    done = sum(zone_progress(v).done for v in zones.values())
    total = sum(zone_progress(v).total for v in zones.values())
    return Progress(done, total), zones


def write_csv(mission: Mission, path: Optional[Path] = None) -> Path:
    path = path or mission.folder / CSV_NAME
    progress, zones = mission_progress(mission)
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow([f"Liste de contrôle : {mission.name}",
                    f"avancement {progress.done}/{progress.total} ({progress.percent} %)",
                    f"au {_dt.datetime.now():%d/%m/%Y %H:%M}"])
        w.writerow(["Pièce", "Étape", "État", "Automatique", "Preuve ou note", "Coché le"])
        for zone, states in zones.items():
            for s in states:
                w.writerow([zone, s.step.label, STATE_LABELS[s.state], "oui" if s.automatic else "non",
                            s.evidence, s.when])
    return path
