"""Surveillance automatique : calendrier des balayages et journal, sans interface.

Usage OSE : le matériel est posé discrètement dans la pièce et laissé seul. Le logiciel
fait d'abord une empreinte de référence, puis, après un délai choisi, un balayage de
contrôle comparé à cette référence ; il peut ensuite répéter le contrôle toutes les
X heures jusqu'à une date de fin. Chaque balayage est un relevé normal de la mission
(PNG + CSV + signaux classés), et une ligne est ajoutée au journal ``surveillance.csv``.

Le calendrier suit l'horloge murale (``time.time()``) : après une mise en veille du PC,
le prochain contrôle part dès le réveil s'il est en retard. Les créneaux manqués ne
sont pas rattrapés un par un (un seul contrôle, puis retour à la cadence prévue).
"""

from __future__ import annotations

import csv
import datetime as _dt
import math
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Optional

from ..dsp import regions
from ..dsp.bandplan import PlanWindow

JOURNAL_NAME = "surveillance.csv"

# Plans proposés. « Toutes les bandes » = fiche T6 puis complément 4G/5G et Wi-Fi 5 GHz :
# ce sont les bandes où émettent les micros, caméras, balises et modules GSM/4G posés
# (fiche de déroulé OSE § 5). La vue d'ensemble couvre tout, mais en cases de 250 kHz,
# moins sensible aux émetteurs faibles et étroits.
PLAN_ALL = "TOUT"
PLAN_OVERVIEW = "LARGE"
OVERVIEW_WINDOW = PlanWindow("Vue d'ensemble", 1, 6000)
DWELL_CHOICES_S = (10, 20, 30, 60, 120)
DEFAULT_DWELL_S = 30  # durée d'une empreinte de référence par fenêtre dans la fiche T6

POWER_AWAKE = "eveille"   # PC allumé en continu (écran éteint par Windows), HackRF arrêté
POWER_SLEEP = "veille"    # PC mis en veille entre deux balayages, réveil programmé
# Réveil programmé avant l'heure du balayage : le temps que Windows et l'USB reviennent.
WAKE_AHEAD_S = 90
# Fenêtre avant l'heure où le PC est maintenu éveillé (Windows se rendort au bout de
# 2 minutes environ après un réveil automatique si aucune application ne le retient).
HOLD_AHEAD_S = 180
# En dessous de ce délai, mettre le PC en veille ne vaut pas la peine.
MIN_SLEEP_S = 10 * 60
# Mode discret : délai entre « Démarrer » et le verrouillage du PC (le temps de rabattre
# le capot ou de sortir), puis entre le verrouillage et l'extinction de l'écran.
DISCREET_LOCK_DELAY_S = 15
DISCREET_SCREEN_DELAY_S = 3


def plan_labels() -> dict[str, str]:
    """Plans proposés dans la région choisie, avec leur nombre de fenêtres."""
    region = regions.active()
    n = {p.key: len(p.windows) for p in region.scan_plans}
    base = "Fiche T6" if region.key == regions.DEFAULT_KEY else f"Base T6 adaptée ({region.name})"
    return {
        PLAN_ALL: f"Toutes les bandes à risque : {base[0].lower() + base[1:]} + complément 4G/5G "
                  f"({n['T6'] + n['4G5G']} fenêtres)",
        "T6": f"{base} seule ({n['T6']} fenêtres)",
        "4G5G": f"Complément 4G/5G et Wi-Fi 5 GHz seul ({n['4G5G']} fenêtres)",
        "MONTANT": f"Voies montantes seules : téléphones et modules cellulaires ({n['MONTANT']} fenêtres)",
        PLAN_OVERVIEW: "Vue d'ensemble 1–6000 MHz (1 fenêtre, cases de 250 kHz)",
    }


def plan_windows(key: str) -> list[PlanWindow]:
    if key == PLAN_OVERVIEW:
        return [OVERVIEW_WINDOW]
    plans = {p.key: list(p.windows) for p in regions.active().scan_plans}
    if key == PLAN_ALL:
        return plans["T6"] + plans["4G5G"]
    if key not in plans:
        raise ValueError(f"plan inconnu : {key}")
    return plans[key]


def window_bin_hz(w: PlanWindow) -> int:
    """Largeur de case d'une fenêtre : 25 kHz pour 20 MHz (comme le plan T6), sinon 250 kHz."""
    return 25_000 if w.high_mhz - w.low_mhz <= 20 else 250_000


@dataclass
class SurveillanceConfig:
    zone: str
    antenna: str = ""
    plan: str = PLAN_ALL
    dwell_s: float = DEFAULT_DWELL_S
    new_reference: bool = True        # False : comparer à l'empreinte déjà faite dans la zone
    first_delay_s: float = 3600.0     # entre la fin de la référence et le premier contrôle
    repeat: bool = False
    interval_s: float = 4 * 3600.0    # cadence des contrôles suivants
    end_ts: Optional[float] = None    # fin de la surveillance (contrôles répétés)
    power: str = POWER_AWAKE
    # Mode discret : session verrouillée et écran éteint peu après le départ, capot
    # rabattable sans mise en veille, écran du PortaPack et LED USB/RX du HackRF éteints.
    discreet: bool = False

    def check(self) -> str:
        if not self.zone.strip():
            return "Indiquez la pièce surveillée (zone)."
        if self.dwell_s <= 0:
            return "La durée par fenêtre doit être positive."
        if self.first_delay_s < 0:
            return "Le délai avant le premier contrôle ne peut pas être négatif."
        if self.repeat:
            if self.interval_s < self.scan_seconds():
                return (f"Intervalle trop court : un balayage complet dure environ "
                        f"{format_duration(self.scan_seconds())}.")
            if self.end_ts is None:
                return "Indiquez la date de fin de la surveillance."
        return ""

    def windows(self) -> list[PlanWindow]:
        return plan_windows(self.plan)

    def scan_seconds(self) -> float:
        """Durée d'un balayage complet (référence ou contrôle)."""
        return len(self.windows()) * self.dwell_s

    def to_json(self) -> dict:
        return asdict(self)

    @classmethod
    def from_json(cls, d: dict) -> "SurveillanceConfig":
        known = {f for f in cls.__dataclass_fields__}
        return cls(**{k: v for k, v in d.items() if k in known})


@dataclass
class Schedule:
    """Heures des contrôles : créneau n = fin de la référence + délai + n × intervalle."""

    config: SurveillanceConfig
    reference_end: float
    done: list = field(default_factory=list)  # créneaux déjà faits

    def slot_time(self, n: int) -> float:
        return self.reference_end + self.config.first_delay_s + n * self.config.interval_s

    def _allowed(self, n: int) -> bool:
        if n == 0:
            return True
        if not self.config.repeat:
            return False
        end = self.config.end_ts
        return end is None or self.slot_time(n) <= end

    def next_slot(self, now: float) -> Optional[int]:
        """Prochain créneau à faire (None : surveillance terminée).

        Un créneau dont l'heure est passée est fait aussitôt ; si plusieurs sont passés
        (PC resté en veille), un seul est fait : le dernier.
        """
        first = (self.done[-1] + 1) if self.done else 0
        n = first
        if n > 0 and self.config.repeat and self.config.interval_s > 0 and self.slot_time(n) < now:
            n = max(n, math.floor((now - self.slot_time(0)) / self.config.interval_s))
            while n > first and not self._allowed(n):
                n -= 1
        return n if self._allowed(n) else None

    def next_time(self, now: float) -> Optional[float]:
        n = self.next_slot(now)
        return None if n is None else self.slot_time(n)

    def mark_done(self, n: int) -> None:
        self.done.append(n)

    def remaining(self, now: float) -> int:
        """Nombre de contrôles encore prévus (le prochain compris)."""
        n = self.next_slot(now)
        if n is None:
            return 0
        k = 1
        while self.config.repeat and self._allowed(n + k) and k < 100_000:
            k += 1
        return k


def format_duration(seconds: float) -> str:
    seconds = int(round(seconds))
    h, rest = divmod(seconds, 3600)
    m, s = divmod(rest, 60)
    if h:
        return f"{h} h {m:02d} min"
    if m:
        return f"{m} min {s:02d} s" if s else f"{m} min"
    return f"{s} s"


def format_when(ts: float) -> str:
    return _dt.datetime.fromtimestamp(ts).strftime("%d/%m/%Y %H:%M")


JOURNAL_COLUMNS = ["Début", "Fin", "Type", "Zone", "Relevé", "Signaux", "Nouveaux / suspects", "Remarque"]


def append_journal(folder: str | Path, start_ts: float, end_ts: Optional[float], kind: str, zone: str,
                   survey_name: str = "", signals: Optional[int] = None, suspects: Optional[int] = None,
                   note: str = "") -> Path:
    """Ajoute une ligne au journal de surveillance du dossier de mission (« ; », s'ouvre dans Excel)."""
    path = Path(folder) / JOURNAL_NAME
    new = not path.exists()
    with open(path, "a", newline="", encoding="utf-8-sig" if new else "utf-8") as f:
        w = csv.writer(f, delimiter=";")
        if new:
            w.writerow(JOURNAL_COLUMNS)
        w.writerow([_iso(start_ts), _iso(end_ts) if end_ts else "", kind, zone, survey_name,
                    "" if signals is None else signals, "" if suspects is None else suspects, note])
    return path


def _iso(ts: float) -> str:
    return _dt.datetime.fromtimestamp(ts).astimezone().isoformat(timespec="seconds")
