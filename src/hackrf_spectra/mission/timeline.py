"""Chronologie par pièce : toutes les détections de la mission sur un seul fil, avec alertes.

Sources réunies pour une zone (pièce) :

- **HackRF** : signaux des relevés enregistrés (et, pendant un relevé, signaux en cours) ;
- **Wi-Fi / Bluetooth** : appareils de l'inventaire (Pineapple, M5StickC, Coconut, WiGLE) ;
- **Flipper Zero** : décodages Sub-GHz (``flipper-subghz.csv``) et balayage
  (``flipper-balayage.csv``) notés dans le dossier de mission.

Règle d'alerte (méthode OSE) : un émetteur est **nouveau** s'il n'est pas dans la liste
blanche et s'il était absent pendant l'empreinte de référence de la pièce. La période de
référence s'arrête à la fin du dernier relevé de référence de la zone, plus la marge de
présence des appareils (« Présent si vu », 2 min par défaut) : ce qui a été vu avant par
n'importe quel outil fait partie de l'empreinte. Sans relevé de référence pour la zone, rien
n'est comparé et aucune alerte n'est levée.

Chaque outil a sa façon de dire « absent de la référence » :

- HackRF : statut du relevé (« nouveau » = au moins 6 dB au-dessus de la référence),
  liste blanche actuelle appliquée ;
- Wi-Fi / Bluetooth : adresse MAC jamais vue dans la zone pendant la période de référence ;
- Flipper, décodage : protocole et identifiant jamais décodés pendant la période de référence ;
- Flipper, balayage : niveau au moins 6 dB au-dessus du maximum mesuré sur la même fréquence
  pendant la période de référence (sans mesure de référence sur cette fréquence : non comparé).

Une alerte est levée à la **première** apparition d'un émetteur nouveau. Les adresses
Wi-Fi / BLE qui changent régulièrement (téléphones) peuvent être exclues des alertes :
elles restent dans la chronologie avec le statut « nouveau ».

Deux alertes ne dépendent pas de la référence (sauf liste blanche) :

- **voie montante** : émission dans une bande où seuls les téléphones et modules
  cellulaires émettent, dans une pièce déclarée sans téléphone actif, après la déclaration
  (``dsp/uplink.py``) ;
- **traceur séparé** : traceur Bluetooth qui s'annonce séparé de son propriétaire
  (AirTag, réseau Localiser de Google, protocole DULT ; ``inventory/pistes.py``).
"""

from __future__ import annotations

import csv
import datetime as _dt
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Optional, Sequence

from ..dsp import regions
from ..dsp.uplink import uplink_text
from ..hw.subghz_id import classify as classify_subghz, kind_label as subghz_kind
from ..inventory.model import TECHNO_SHORT, Device
from ..inventory.pistes import is_separated_tracker
from ..inventory.readers import WIFI_CLIENT
from .compare import DEFAULT_MARGIN_DB, LEGITIME as SIG_LEGITIME, SUSPECT as SIG_SUSPECT

NOUVEAU = "NOUVEAU"
REFERENCE = "REFERENCE"
LEGITIME = "LEGITIME"
NON_COMPARE = "NON_COMPARE"
STATUS_LABELS = {NOUVEAU: "NOUVEAU", REFERENCE: "Présent à la référence", LEGITIME: "Légitime",
                 NON_COMPARE: "Non comparé"}

SRC_HACKRF = "HackRF"
SRC_HACKRF_LIVE = "HackRF (relevé en cours)"
SRC_FLIPPER_RX = "Flipper (décodage)"
SRC_FLIPPER_SWEEP = "Flipper (balayage)"

FLIPPER_RX_LOG = "flipper-subghz.csv"
FLIPPER_SWEEP_LOG = "flipper-balayage.csv"
TIMELINE_CSV = "chronologie_{zone}.csv"

ALARM_UPLINK = "montant"
ALARM_TRACKER = "traceur"
ALARM_LABELS = {ALARM_UPLINK: "Émission de téléphone dans une pièce sans téléphone actif",
                ALARM_TRACKER: "Traceur Bluetooth séparé de son propriétaire"}

# Deux observations du même émetteur séparées de plus de 15 min font deux lignes.
SIGHTING_GAP_S = 900.0
# Signaux HackRF : même émetteur si les fréquences sont à moins de 200 kHz (ou 0,05 %).
RF_MATCH_HZ = 200e3
# Signaux en cours : vus au moins deux fois, pour ne pas alerter sur un pic de bruit isolé.
LIVE_MIN_HITS = 2


@dataclass
class TimelineEvent:
    t: float                       # heure Unix (UTC) de l'apparition
    zone: str
    source: str
    kind: str                      # « Signal RF », « Wi-Fi AP », « BLE », « Sub-GHz décodé »…
    emitter: str                   # identité de l'émetteur (clé de regroupement)
    label: str                     # texte lisible
    status: str
    level: Optional[float] = None
    unit: str = ""
    detail: str = ""
    last: Optional[float] = None   # dernière observation de la ligne
    first: bool = False            # première apparition de cet émetteur dans la pièce
    rotating: bool = False         # adresse Wi-Fi / BLE qui change régulièrement
    freq_hz: Optional[float] = None
    mac: Optional[str] = None
    name: Optional[str] = None     # protocole Flipper (liste blanche par nom)
    alarm: str = ""                # ALARM_UPLINK ou ALARM_TRACKER : alerte hors référence
    alarm_first: bool = False      # première ligne de cet émetteur portant cette alerte

    @property
    def is_new(self) -> bool:
        return self.status == NOUVEAU and self.first

    @property
    def is_alarm(self) -> bool:
        return bool(self.alarm) and self.alarm_first

    def alert_key(self) -> tuple[str, str]:
        if self.is_alarm and not self.is_new:
            return (self.zone.lower(), f"{self.alarm}:{self.emitter}")
        return (self.zone.lower(), self.emitter)

    def alert_reason(self) -> str:
        if self.is_alarm:
            return ALARM_LABELS[self.alarm]
        return "Nouvel émetteur"

    def level_text(self) -> str:
        if self.level is None:
            return ""
        return f"{self.level:.1f} {self.unit}".replace(".", ",").strip()


@dataclass
class Timeline:
    zone: str
    events: list[TimelineEvent] = field(default_factory=list)
    reference_name: Optional[str] = None
    reference_end: Optional[float] = None   # fin de la période de référence (Unix), marge comprise
    phone_free_since: Optional[float] = None  # pièce déclarée sans téléphone actif depuis (Unix)

    def alerts(self, include_rotating: bool = False) -> list[TimelineEvent]:
        return [e for e in self.events if e.is_alarm or (e.is_new and (include_rotating or not e.rotating))]

    def counts(self) -> dict[str, int]:
        out: dict[str, int] = {}
        for e in self.events:
            out[e.status] = out.get(e.status, 0) + 1
        return out


def iso_to_epoch(text: str) -> Optional[float]:
    try:
        return _dt.datetime.fromisoformat(text.strip().replace("Z", "+00:00")).timestamp()
    except (ValueError, AttributeError):
        return None


def local_hms(t: float) -> str:
    return _dt.datetime.fromtimestamp(t).astimezone().strftime("%H:%M:%S")


def _mhz(hz: float) -> str:
    return f"{hz / 1e6:.3f}".replace(".", ",") + " MHz"


def _float(text: str) -> Optional[float]:
    try:
        return float(str(text).strip().replace(",", "."))
    except ValueError:
        return None


def _rf_tolerance(hz: float) -> float:
    return max(RF_MATCH_HZ, 5e-4 * hz)


def is_rotating(device: Device) -> bool:
    """Adresse qui change souvent : BLE « privée aléatoire », client Wi-Fi à MAC privée."""
    _vendor, kind = device.vendor_and_kind
    return "change souvent" in kind or (device.techno == WIFI_CLIENT and "privée" in kind)


def _clusters(times: Sequence[float], gap_s: float = SIGHTING_GAP_S) -> list[tuple[int, int]]:
    """Indices [début, fin) des groupes de ``times`` (triés) séparés de plus de ``gap_s``."""
    out, start = [], 0
    for i in range(1, len(times)):
        if times[i] - times[i - 1] > gap_s:
            out.append((start, i))
            start = i
    if times:
        out.append((start, len(times)))
    return out


def read_flipper_log(path: Path, zone: str) -> list[dict]:
    """Lignes d'un journal Flipper (séparateur « ; ») pour ``zone``, avec l'heure Unix en ``t``."""
    if not path.is_file():
        return []
    rows = []
    try:
        with open(path, newline="", encoding="utf-8-sig") as f:
            for row in csv.DictReader(f, delimiter=";"):
                if (row.get("Zone") or "").strip().lower() != zone.strip().lower():
                    continue
                t = iso_to_epoch(row.get("Date et heure") or "")
                if t is None:
                    continue
                row["t"] = t
                rows.append(row)
    except (OSError, csv.Error, UnicodeDecodeError):
        return rows
    rows.sort(key=lambda r: r["t"])
    return rows


# -- construction -------------------------------------------------------------------------------
def zone_reference(mission, zone: str) -> tuple[Optional[str], Optional[float]]:
    """Nom du dernier relevé de référence de la zone et fin de la période de référence (marge comprise)."""
    refs = [s for s in mission.surveys if s.type == "REFERENCE" and s.zone.lower() == zone.strip().lower()]
    for s in reversed(refs):
        end = iso_to_epoch(s.fin or s.debut)
        if end is not None:
            return s.name, end + float(mission.window_s)
    return None, None


def build_timeline(mission, zone: str, margin_db: float = DEFAULT_MARGIN_DB,
                   live_signals: Iterable = (), live_status=None) -> Timeline:
    """Chronologie de ``zone``. ``live_signals`` : signaux suivis pendant un relevé en cours
    (objets avec ``freq_hz``, ``max_db``, ``width_hz``, ``first_seen``, ``last_seen``, ``hits``) et
    ``live_status(freq, niveau, largeur) -> (statut, commentaire)`` pour les classer."""
    zone = zone.strip()
    ref_name, cutoff = zone_reference(mission, zone)
    since = phone_free_since(mission, zone)
    tl = Timeline(zone, reference_name=ref_name, reference_end=cutoff, phone_free_since=since)
    events: list[TimelineEvent] = []
    events += _hackrf_events(mission, zone, cutoff)
    if live_status is not None:
        events += _live_events(zone, live_signals, live_status, cutoff)
    events += _device_events(mission, zone, cutoff)
    events += _flipper_rx_events(mission, zone, cutoff)
    events += _flipper_sweep_events(mission, zone, cutoff, margin_db)
    events.sort(key=lambda e: (e.t, e.source, e.label))
    _mark_first(events)
    _mark_uplink(events, since, regions.get(getattr(mission, "region", None)))
    _mark_alarm_first(events)
    tl.events = events
    return tl


def phone_free_since(mission, zone: str) -> Optional[float]:
    """Heure (Unix) depuis laquelle la pièce est déclarée sans téléphone actif, ou None."""
    declared = getattr(mission, "phone_free", {}) or {}
    for z, when in declared.items():
        if z.strip().lower() == zone.strip().lower():
            return iso_to_epoch(when)
    return None


def _mark_uplink(events: list[TimelineEvent], since: Optional[float], region: regions.Region) -> None:
    """Alerte « voie montante » : émission de terminal mobile après la déclaration « sans téléphone »."""
    if since is None:
        return
    for e in events:
        if e.freq_hz is None or e.status == LEGITIME or e.kind not in ("Signal RF", "Sub-GHz niveau"):
            continue
        band = region.uplink_band(e.freq_hz)
        if band is None or (e.last if e.last is not None else e.t) < since:
            continue
        e.alarm = ALARM_UPLINK
        e.detail = (uplink_text(band) + " alors que la pièce est déclarée sans téléphone actif"
                    + (f" ; {e.detail}" if e.detail else ""))[:500]


def _mark_alarm_first(events: list[TimelineEvent]) -> None:
    seen: set[tuple[str, str]] = set()
    for e in events:
        if e.alarm and (e.alarm, e.emitter) not in seen:
            seen.add((e.alarm, e.emitter))
            e.alarm_first = True


def rf_key(status: str, freq_hz: float) -> str:
    """Clé d'un signal RF : un signal « nouveau » (plus fort que la référence) est un émetteur à part."""
    return f"{'rfnew' if status == NOUVEAU else 'rf'}:{round(freq_hz)}"


def same_rf(key_a: str, key_b: str) -> bool:
    """Deux clés RF du même type à moins de 200 kHz (ou 0,05 %) l'une de l'autre."""
    pa, _, fa = key_a.partition(":")
    pb, _, fb = key_b.partition(":")
    if pa != pb or pa not in ("rf", "rfnew"):
        return False
    try:
        a, b = float(fa), float(fb)
    except ValueError:
        return False
    return abs(a - b) <= _rf_tolerance(max(a, b))


def _mark_first(events: list[TimelineEvent]) -> None:
    """Marque la première ligne de chaque émetteur (les signaux RF proches sont le même émetteur)."""
    seen: set[str] = set()
    rf_seen: list[str] = []
    for e in events:
        if e.emitter.startswith(("rf:", "rfnew:")):
            match = next((k for k in rf_seen if same_rf(k, e.emitter)), None)
            if match is not None:
                e.emitter = match
            else:
                rf_seen.append(e.emitter)
        if e.emitter not in seen:
            seen.add(e.emitter)
            e.first = True


def _rf_whitelisted(mission, freq_hz: float) -> Optional[str]:
    for w in mission.whitelist:
        if w.matches(freq_hz):
            return w.label or "liste blanche"
    return None


def _hackrf_events(mission, zone: str, cutoff: Optional[float]) -> list[TimelineEvent]:
    out = []
    for s in mission.surveys:
        if s.zone.lower() != zone.lower():
            continue
        t0 = iso_to_epoch(s.debut)
        if t0 is None:
            continue
        t1 = iso_to_epoch(s.fin) if s.fin else None
        for sig in s.signaux:
            f = float(sig["frequenceHz"])
            comment = sig.get("commentaire") or ""
            wl = _rf_whitelisted(mission, f)
            if wl is not None or sig.get("statut") == SIG_LEGITIME:
                status, why = LEGITIME, wl or comment
            elif s.type == "REFERENCE":
                status, why = REFERENCE, "relevé de référence"
            elif sig.get("statut") == SIG_SUSPECT:
                status, why = NOUVEAU, comment
            elif "déjà présent" in comment:
                status, why = REFERENCE, comment
            else:
                status, why = NON_COMPARE, comment
            out.append(TimelineEvent(
                t=t0, last=t1, zone=s.zone, source=SRC_HACKRF, kind="Signal RF", emitter=rf_key(status, f),
                label=_mhz(f), status=status, level=sig.get("niveau"), unit="dB",
                detail=f"{s.name} ; {why}".strip(" ;"), freq_hz=f))
    return out


def _live_events(zone: str, signals: Iterable, live_status, cutoff: Optional[float]) -> list[TimelineEvent]:
    out = []
    for s in signals:
        if getattr(s, "hits", LIVE_MIN_HITS) < LIVE_MIN_HITS:
            continue
        status, comment = live_status(s.freq_hz, s.max_db, s.width_hz)
        mapped = {SIG_LEGITIME: LEGITIME, SIG_SUSPECT: NOUVEAU}.get(status)
        if mapped is None:
            mapped = REFERENCE if "déjà présent" in comment else NON_COMPARE
        out.append(TimelineEvent(
            t=float(s.first_seen), last=float(s.last_seen), zone=zone, source=SRC_HACKRF_LIVE, kind="Signal RF",
            emitter=rf_key(mapped, s.freq_hz), label=_mhz(s.freq_hz), status=mapped, level=round(float(s.max_db), 1),
            unit="dB", detail=comment, freq_hz=float(s.freq_hz)))
    return out


def _device_events(mission, zone: str, cutoff: Optional[float]) -> list[TimelineEvent]:
    inv = mission.inventory
    if not inv.observations:
        return []
    out = []
    z = zone.lower()
    for d in inv.devices():
        obs = sorted((o for o in d.observations if o.zone.lower() == z), key=lambda o: o.t)
        if not obs:
            continue
        listed = next((w for w in mission.device_whitelist if w.matches(d.mac, d.names)), None)
        in_ref = cutoff is not None and obs[0].t <= cutoff
        rotating = is_rotating(d)
        kind = TECHNO_SHORT.get(d.techno, d.techno)
        times = [o.t for o in obs]
        for a, b in _clusters(times):
            part = Device(d.mac, d.techno, obs[a:b])
            if listed is not None:
                status, why = LEGITIME, listed.label or "liste blanche"
            elif cutoff is None:
                status, why = NON_COMPARE, "pas de relevé de référence pour cette pièce"
            elif in_ref:
                status, why = REFERENCE, "vu pendant la période de référence"
            else:
                status, why = NOUVEAU, "absent de la période de référence"
            if rotating:
                why += " ; adresse qui change régulièrement (téléphone probable)"
            piste = part.piste
            alarm = ALARM_TRACKER if listed is None and is_separated_tracker(piste) else ""
            if alarm:
                why = f"{piste.detail} ; {why}"
            if part.freqs_mhz:
                why += " ; " + ", ".join(f"{m} MHz" for m in part.freqs_mhz[:3])
            out.append(TimelineEvent(
                t=times[a], last=times[b - 1], zone=obs[a].zone, source=", ".join(part.sources) or "Inventaire",
                kind=kind, emitter=f"dev:{d.mac}:{d.techno[:4]}", label=d.summary(), status=status,
                level=part.best_rssi, unit="dBm" if part.best_rssi is not None else "", detail=why,
                rotating=rotating, mac=d.mac, alarm=alarm,
                freq_hz=part.freqs_mhz[0] * 1e6 if part.freqs_mhz else None))
    return out


def _name_whitelisted(mission, name: str) -> Optional[str]:
    for w in mission.device_whitelist:
        if not w.mac and w.matches("", [name]):
            return w.label or "liste blanche"
    return None


def _flipper_rx_events(mission, zone: str, cutoff: Optional[float]) -> list[TimelineEvent]:
    rows = read_flipper_log(Path(mission.folder) / FLIPPER_RX_LOG, zone)
    by_proto: dict[str, list[dict]] = {}
    for r in rows:
        proto = (r.get("Protocole") or "").strip()
        if proto:
            by_proto.setdefault(proto, []).append(r)
    out = []
    for proto, rs in by_proto.items():
        times = [r["t"] for r in rs]
        wl = _name_whitelisted(mission, proto)
        in_ref = cutoff is not None and times[0] <= cutoff
        for a, b in _clusters(times):
            f = _float(rs[a].get("Fréquence (MHz)") or "")
            if wl is not None:
                status, why = LEGITIME, wl
            elif cutoff is None:
                status, why = NON_COMPARE, "pas de relevé de référence pour cette pièce"
            elif in_ref:
                status, why = REFERENCE, "décodé pendant la période de référence"
            else:
                status, why = NOUVEAU, "jamais décodé pendant la période de référence"
            n = b - a
            detail = (rs[a].get("Détail") or "").strip()
            info = classify_subghz(proto)
            if info.label():
                why += f" ; ressemble à : {info.label()}"
            why += f" ; {n} réception(s)" + (f" ; {detail}" if detail else "")
            out.append(TimelineEvent(
                t=times[a], last=times[b - 1], zone=zone, source=SRC_FLIPPER_RX, kind=subghz_kind(proto),
                emitter=f"flipper:{proto}", label=(proto + (f" ({_mhz(f * 1e6)})" if f else "")), status=status,
                detail=why[:500], name=proto, freq_hz=f * 1e6 if f else None))
    return out


def _flipper_sweep_events(mission, zone: str, cutoff: Optional[float], margin_db: float) -> list[TimelineEvent]:
    rows = read_flipper_log(Path(mission.folder) / FLIPPER_SWEEP_LOG, zone)
    by_freq: dict[float, list[tuple[float, float]]] = {}
    for r in rows:
        f, lvl = _float(r.get("Fréquence (MHz)") or ""), _float(r.get("Niveau max (dBm)") or "")
        if f is None or lvl is None:
            continue
        by_freq.setdefault(f, []).append((r["t"], lvl))
    out = []
    for f, pts in sorted(by_freq.items()):
        hz = f * 1e6
        base_pts = [lvl for t, lvl in pts if cutoff is not None and t <= cutoff]
        base = max(base_pts) if base_pts else None
        wl = _rf_whitelisted(mission, hz)
        times = [t for t, _ in pts]
        for a, b in _clusters(times):
            seg = pts[a:b]
            best = max(lvl for _, lvl in seg)
            t_first = seg[0][0]
            if wl is not None:
                status, why = LEGITIME, wl
            elif cutoff is None:
                status, why = NON_COMPARE, "pas de relevé de référence pour cette pièce"
            elif seg[-1][0] <= cutoff:
                status, why = REFERENCE, "mesuré pendant la période de référence"
            elif base is None:
                status, why = NON_COMPARE, "fréquence non mesurée pendant la période de référence"
            elif best >= base + margin_db:
                status = NOUVEAU
                why = f"+{best - base:.1f} dB par rapport à la référence ({base:.1f} dBm)".replace(".", ",")
                t_first = next(t for t, lvl in seg if lvl >= base + margin_db)
            else:
                status, why = REFERENCE, f"niveau habituel (référence {base:.1f} dBm)".replace(".", ",")
            # Le même émetteur n'est « nouveau » qu'au-dessus de la référence : clé distincte du niveau habituel.
            key = f"flipsweep:{f:.3f}" + (":haut" if status == NOUVEAU else "")
            out.append(TimelineEvent(
                t=t_first, last=seg[-1][0], zone=zone, source=SRC_FLIPPER_SWEEP, kind="Sub-GHz niveau",
                emitter=key, label=_mhz(hz), status=status, level=round(best, 1), unit="dBm",
                detail=f"{why} ; {b - a} mesure(s)", freq_hz=hz))
    return out


# -- export -------------------------------------------------------------------------------------
def write_timeline_csv(tl: Timeline, path: Path) -> Path:
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["Zone", "Début", "Fin", "Source", "Type", "Émetteur", "Niveau", "Statut", "Première apparition",
                    "Détail"])
        for e in tl.events:
            w.writerow([e.zone, _dt.datetime.fromtimestamp(e.t).astimezone().isoformat(timespec="seconds"),
                        _dt.datetime.fromtimestamp(e.last).astimezone().isoformat(timespec="seconds") if e.last else "",
                        e.source, e.kind, e.label, e.level_text(), STATUS_LABELS[e.status],
                        "oui" if e.first else "", e.detail])
    return path
