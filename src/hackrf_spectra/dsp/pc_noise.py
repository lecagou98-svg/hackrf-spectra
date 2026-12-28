"""Test de bruit radio du PC : le portable pollue-t-il les bandes surveillées ?

Réception seule. Un PC produit du bruit radio (horloges, alimentation à découpage, chargeur,
USB 3, écran) qui peut masquer un émetteur faible ou créer une fausse alerte. Ni les fabricants
ni les testeurs ne publient de mesure exploitable dans les bandes OSE : il faut la faire soi-même.

Méthode
-------
Le même balayage (1–6000 MHz, cases de 1 MHz, mêmes gains) est maintenu une trentaine de
secondes dans plusieurs **conditions**, l'une après l'autre :

1. **Référence** : HackRF à 1–2 m du PC (câble USB long), PC sur batterie, au repos, mode avion ;
2. PC **sur secteur** (son chargeur) ;
3. **processeur chargé** (le logiciel peut le charger lui-même pendant la mesure) ;
4. **HackRF près du PC** (posé contre le portable) ;
5. **accessoires branchés** (Flipper, M5StickC, Pineapple, hub…) ;
6. **témoin sans antenne** près du PC : ce qui reste passe par le câble ou le boîtier.

On compare la **moyenne** (en puissance) de chaque condition à celle de la référence, case par
case. La moyenne sur 30 s suit les bruits permanents du PC et lisse les salves des émetteurs
ambiants (téléphones, Wi-Fi). Deux résultats :

- les **raies** : cases au moins 6 dB au-dessus de la référence, regroupées si elles se touchent
  (horloges, harmoniques d'alimentation) ;
- la **remontée du plancher** par bande : médiane des écarts dans la bande (bruit large).

Une **seconde référence** facultative (« Référence (contrôle) », refaite à la fin) mesure la
variation naturelle du site entre deux mesures : les seuils sont relevés d'autant, case par case.
Sans elle, une raie dans une bande de relais (4G, TNT) peut venir d'une variation du trafic.

Les niveaux sont à l'échelle du balayage (dB, comme hackrf_sweep), comparables seulement à
gains identiques : le logiciel le signale si ce n'est pas le cas.
"""

from __future__ import annotations

import os
import sys
import threading
from dataclasses import dataclass, field
from typing import Optional, Sequence

import numpy as np

from .antenna_test import Accumulator, Measurement, same_gains  # noqa: F401  (réexporté pour la fenêtre)
from . import regions
from .bandplan import Band

REFERENCE = "Référence (HackRF loin, batterie, repos)"
REFERENCE_CHECK = "Référence (contrôle, refaite à la fin)"
ON_MAINS = "PC sur secteur"
CPU_LOADED = "Processeur chargé"
HACKRF_NEAR = "HackRF près du PC"
ACCESSORIES = "Accessoires branchés"
WITNESS = "Sans antenne, près du PC (témoin)"

# (nom, ce qu'il faut faire avant de mesurer, conseil si la condition est gênante)
CONDITIONS: tuple[tuple[str, str, str], ...] = (
    (REFERENCE,
     "HackRF à 1–2 m du PC (câble USB long), PC sur batterie, chargeur débranché, au repos, mode avion "
     "(Wi-Fi et Bluetooth du PC coupés), luminosité habituelle.",
     ""),
    (ON_MAINS,
     "Branchez le chargeur du PC (celui de la mission, ou la station EcoFlow). Ne bougez rien d'autre.",
     "Faites les relevés sur batterie, ou essayez un autre chargeur (USB-C PD de marque, ferrite sur le câble)."),
    (CPU_LOADED,
     "Chargeur débranché. Cochez « Charger le processeur pendant la mesure » (coché d'office pour cette "
     "condition).",
     "Évitez les traitements lourds pendant les relevés (mises à jour, antivirus, export)."),
    (HACKRF_NEAR,
     "Sur batterie, posez le HackRF contre le PC (à côté du clavier), câble court ou enroulé.",
     "Gardez le HackRF à distance du PC pendant les relevés (câble USB de 1 à 2 m)."),
    (ACCESSORIES,
     "Sur batterie, HackRF à distance comme pour la référence, branchez les accessoires de mission "
     "(Flipper, M5StickC, Pineapple, hub USB…).",
     "Débranchez les accessoires pendant les relevés HackRF, ou ajoutez des ferrites sur leurs câbles."),
    (WITNESS,
     "Retirez l'antenne (bouchon 50 Ω ou connecteur nu), HackRF près du PC. Ce qui monte encore passe par "
     "le câble USB ou le boîtier.",
     "Le bruit entre par le câble USB : câble blindé plus court, ferrite côté HackRF, autre port USB."),
    (REFERENCE_CHECK,
     "Remettez exactement la configuration de la référence (antenne, distance, batterie, repos) : "
     "mesure la variation naturelle du site.",
     ""),
)
CONDITION_NAMES = tuple(c[0] for c in CONDITIONS)
_INSTRUCTIONS = {c[0]: c[1] for c in CONDITIONS}
_ADVICE = {c[0]: c[2] for c in CONDITIONS}

LOW_BAND = Band(1.0, 87.5, "HF et VHF basse", "harmoniques d'horloges et d'alimentation du PC")

# Seuils (dB)
LINE_DB = 6.0             # une case est une raie du PC si elle dépasse la référence de 6 dB
STRONG_LINE_DB = 10.0
RISE_LIGHT_DB = 2.0       # remontée du plancher d'une bande
RISE_BAD_DB = 6.0
VARIATION_SPREAD = 2      # la variation entre références est élargie de ±2 cases

CLEAN, LIGHT, BAD, NOT_MEASURED = "Propre", "Léger", "Gênant", "Hors plage"
_ORDER = {CLEAN: 0, LIGHT: 1, BAD: 2, NOT_MEASURED: -1}


def instructions(name: str) -> str:
    return _INSTRUCTIONS.get(name, "Condition libre : notez ce qui change par rapport à la référence.")


def advice(name: str) -> str:
    return _ADVICE.get(name) or "Refaites les relevés sans ce qui a changé par rapport à la référence."


def is_reference(name: str) -> bool:
    return name.strip() == REFERENCE


def is_reference_check(name: str) -> bool:
    return name.strip() == REFERENCE_CHECK


def watched_bands() -> tuple[Band, ...]:
    return tuple(sorted((LOW_BAND,) + regions.active().bands, key=lambda b: (b.low_mhz, b.high_mhz)))


@dataclass
class Line:
    """Raie (ou groupe de cases voisines) au-dessus de la référence."""

    condition: str
    freq_hz: float            # case la plus haute au-dessus de la référence
    low_hz: float
    high_hz: float
    excess_db: float          # dépassement maximum de la référence
    level_db: float           # niveau moyen dans la condition à cette case
    band: str
    also_in: list[str] = field(default_factory=list)

    @property
    def width_mhz(self) -> float:
        return (self.high_hz - self.low_hz) / 1e6

    @property
    def strong(self) -> bool:
        return self.excess_db >= STRONG_LINE_DB


@dataclass
class BandCell:
    verdict: str
    rise_db: Optional[float] = None       # remontée médiane du plancher
    lines: int = 0
    max_excess_db: Optional[float] = None


@dataclass
class Result:
    reference: Optional[str]
    conditions: list[str]
    bands: tuple[Band, ...]
    cells: dict[tuple[str, str], BandCell]
    lines: list[Line]
    verdicts: dict[str, str]
    warnings: list[str]
    variation_known: bool

    def cell(self, condition: str, band: Band) -> BandCell:
        return self.cells[(condition, band.name)]

    def lines_of(self, condition: str) -> list[Line]:
        return [ln for ln in self.lines if ln.condition == condition]

    @property
    def overall(self) -> str:
        worst = max((self.verdicts[c] for c in self.conditions), key=lambda v: _ORDER[v], default=NOT_MEASURED)
        return worst

    def summary(self, condition: str) -> str:
        v = self.verdicts[condition]
        lines = self.lines_of(condition)
        rises = [(b, self.cell(condition, b).rise_db) for b in self.bands
                 if self.cell(condition, b).rise_db is not None and self.cell(condition, b).rise_db >= RISE_LIGHT_DB]
        parts = []
        if lines:
            top = sorted(lines, key=lambda ln: -ln.excess_db)[:4]
            parts.append(f"{len(lines)} raie(s) : " + ", ".join(
                f"{fmt_mhz(ln.freq_hz)} {fmt_db(ln.excess_db)} dB" for ln in top) + (" …" if len(lines) > 4 else ""))
        if rises:
            top = sorted(rises, key=lambda br: -br[1])[:3]
            parts.append("plancher remonté : " + ", ".join(f"{b.name} {fmt_db(r)} dB" for b, r in top))
        text = f"{condition} : {v}" + (" (" + " ; ".join(parts) + ")" if parts else "")
        if v != CLEAN:
            text += ". " + advice(condition)
        return text

    def verdict_text(self) -> str:
        """Phrase de conclusion pour le rapport."""
        if not self.conditions:
            return "Mesurez au moins une condition en plus de la référence."
        bad = [c for c in self.conditions if self.verdicts[c] == BAD]
        light = [c for c in self.conditions if self.verdicts[c] == LIGHT]
        if not bad and not light:
            return "PC propre dans toutes les conditions mesurées : utilisable tel quel pour les relevés."
        if not bad:
            return ("PC utilisable : bruit léger dans " + ", ".join(f"« {c} »" for c in light)
                    + ". Notez les raies dans la fiche de mission.")
        return ("PC gênant dans " + ", ".join(f"« {c} »" for c in bad)
                + " : appliquez les conseils ci-dessus pendant les relevés et notez les raies du PC.")


def fmt_mhz(hz: float) -> str:
    return (f"{hz / 1e6:.1f} MHz" if hz < 1e9 else f"{hz / 1e9:.4f} GHz").replace(".", ",")


def fmt_db(x: float) -> str:
    x = 0.0 if round(x, 1) == 0 else x
    return format(x, "+.1f").replace(".", ",").replace("-", "−")


def _band_label(hz: float) -> str:
    if LOW_BAND.contains(hz / 1e6):
        return LOW_BAND.name
    return regions.active().band_name(hz) or "hors bande listée"


def _variation(ref: Measurement, check: Optional[Measurement]) -> Optional[np.ndarray]:
    if check is None or check.mean_db.shape != ref.mean_db.shape:
        return None
    v = np.abs(np.nan_to_num(check.mean_db - ref.mean_db, nan=0.0))
    k = VARIATION_SPREAD
    padded = np.pad(v, k, mode="edge")
    return np.max(np.stack([padded[i:i + v.size] for i in range(2 * k + 1)]), axis=0)


def _group_lines(condition: str, freqs: np.ndarray, diff: np.ndarray, threshold: np.ndarray,
                 level: np.ndarray) -> list[Line]:
    hot = np.flatnonzero(np.nan_to_num(diff, nan=-np.inf) >= threshold)
    lines: list[Line] = []
    if hot.size == 0:
        return lines
    groups = np.split(hot, np.flatnonzero(np.diff(hot) > 2) + 1)   # un trou d'une case ne coupe pas la raie
    step = float(np.median(np.diff(freqs))) if freqs.size > 1 else 0.0
    for g in groups:
        i = int(g[np.argmax(diff[g])])
        lines.append(Line(condition, float(freqs[i]), float(freqs[g[0]] - step / 2), float(freqs[g[-1]] + step / 2),
                          round(float(diff[i]), 1), round(float(level[i]), 1),
                          _band_label(float(freqs[i]))))
    return lines


def analyse(measures: Sequence[Measurement], bands: Optional[Sequence[Band]] = None) -> Result:
    """Compare chaque condition à la référence. La dernière mesure d'une même condition compte."""
    bands = watched_bands() if bands is None else bands
    latest: dict[str, Measurement] = {}
    for m in measures:
        latest[m.antenna] = m
    warnings: list[str] = []
    ref = next((m for name, m in latest.items() if is_reference(name)), None)
    check = next((m for name, m in latest.items() if is_reference_check(name)), None)
    conditions = [m for name, m in latest.items() if not is_reference(name) and not is_reference_check(name)]
    if ref is None:
        if latest:
            warnings.append(f"Mesurez d'abord « {REFERENCE} » : tout est comparé à elle.")
        return Result(None, [m.antenna for m in conditions], tuple(bands), {}, [],
                      {m.antenna: NOT_MEASURED for m in conditions}, warnings, False)
    if not same_gains(list(latest.values())):
        warnings.append("Les mesures n'ont pas toutes les mêmes gains : comparaison faussée. "
                        "Refaites-les avec les mêmes réglages.")
    for m in list(conditions) + ([check] if check is not None else []):
        if m.freqs_hz.shape != ref.freqs_hz.shape or not np.allclose(m.freqs_hz[[0, -1]], ref.freqs_hz[[0, -1]]):
            warnings.append(f"« {m.antenna} » n'a pas la même plage que la référence : ignorée.")
    conditions = [m for m in conditions if m.freqs_hz.shape == ref.freqs_hz.shape
                  and np.allclose(m.freqs_hz[[0, -1]], ref.freqs_hz[[0, -1]])]
    variation = _variation(ref, check)
    if variation is None:
        warnings.append(f"Sans « {REFERENCE_CHECK} », la variation naturelle du site n'est pas connue : une raie "
                        "dans une bande de relais (4G, TNT, FM) peut venir du trafic. Refaites la référence à la fin.")
        variation = np.zeros(ref.mean_db.shape)
    else:
        moved = float(np.median(variation))
        if moved > 3.0:
            warnings.append(f"Les deux références diffèrent de {moved:.1f} dB en médiane : le site ou le montage "
                            "a changé entre les deux. Résultat peu fiable.".replace(".", ",", 1))
    f_mhz = ref.freqs_hz / 1e6
    threshold = LINE_DB + variation
    cells: dict[tuple[str, str], BandCell] = {}
    lines: list[Line] = []
    verdicts: dict[str, str] = {}
    for m in conditions:
        diff = m.mean_db - ref.mean_db
        found = _group_lines(m.antenna, ref.freqs_hz, diff, threshold, m.mean_db)
        lines += found
        line_mask = np.zeros(diff.shape, dtype=bool)
        for ln in found:
            line_mask |= (ref.freqs_hz >= ln.low_hz) & (ref.freqs_hz <= ln.high_hz)
        worst = CLEAN
        for band in bands:
            sel = (f_mhz >= band.low_mhz) & (f_mhz <= band.high_mhz) & np.isfinite(diff)
            if int(sel.sum()) < 2:
                cells[(m.antenna, band.name)] = BandCell(NOT_MEASURED)
                continue
            # Plancher : sans les cases des raies, pour ne pas compter deux fois une raie dans une bande étroite.
            floor_sel = sel & ~line_mask
            rise = round(float(np.median(diff[floor_sel if floor_sel.any() else sel])), 1)
            margin = float(np.median(variation[sel]))
            in_band = [ln for ln in found if band.low_mhz * 1e6 <= ln.freq_hz <= band.high_mhz * 1e6]
            top = max((ln.excess_db for ln in in_band), default=None)
            if rise >= RISE_BAD_DB + margin or (top is not None and top >= STRONG_LINE_DB + margin):
                verdict = BAD
            elif rise >= RISE_LIGHT_DB + margin or in_band:
                verdict = LIGHT
            else:
                verdict = CLEAN
            cells[(m.antenna, band.name)] = BandCell(verdict, rise, len(in_band), top)
            if _ORDER[verdict] > _ORDER[worst]:
                worst = verdict
        # Raies hors des bandes listées : elles comptent aussi pour le verdict de la condition.
        for ln in found:
            v = BAD if ln.excess_db >= STRONG_LINE_DB else LIGHT
            if _ORDER[v] > _ORDER[worst]:
                worst = v
        verdicts[m.antenna] = worst
    for ln in lines:
        ln.also_in = sorted({o.condition for o in lines if o.condition != ln.condition
                             and o.low_hz - 1e6 <= ln.freq_hz <= o.high_hz + 1e6})
    lines.sort(key=lambda ln: (ln.freq_hz, ln.condition))
    return Result(ref.antenna, [m.antenna for m in conditions], tuple(bands), cells, lines, verdicts, warnings,
                  check is not None)


def difference_curve(ref: Measurement, m: Measurement, step_mhz: float = 5.0) -> tuple[np.ndarray, np.ndarray]:
    """Écart à la référence pour l'affichage : maximum par tranche de ``step_mhz`` (une raie reste visible)."""
    diff = m.mean_db - ref.mean_db
    f = ref.freqs_hz / 1e6
    idx = np.floor(f / step_mhz).astype(np.int64)
    xs, ys = [], []
    for k in np.unique(idx):
        sel = (idx == k) & np.isfinite(diff)
        if sel.sum():
            xs.append((k + 0.5) * step_mhz)
            ys.append(float(np.max(diff[sel])))
    return np.asarray(xs), np.asarray(ys)


# -- état d'alimentation et charge du processeur ------------------------------------------------
def power_source() -> str:
    """« secteur », « batterie » ou « inconnue » (Windows : GetSystemPowerStatus ; Linux : sysfs)."""
    try:
        if sys.platform.startswith("win"):
            import ctypes

            class _Status(ctypes.Structure):
                _fields_ = [("ACLineStatus", ctypes.c_ubyte), ("BatteryFlag", ctypes.c_ubyte),
                            ("BatteryLifePercent", ctypes.c_ubyte), ("SystemStatusFlag", ctypes.c_ubyte),
                            ("BatteryLifeTime", ctypes.c_ulong), ("BatteryFullLifeTime", ctypes.c_ulong)]

            st = _Status()
            if ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(st)):
                return {0: "batterie", 1: "secteur"}.get(st.ACLineStatus, "inconnue")
            return "inconnue"
        base = "/sys/class/power_supply"
        if os.path.isdir(base):
            seen = False
            for name in os.listdir(base):
                try:
                    with open(os.path.join(base, name, "type")) as f:
                        kind = f.read().strip()
                    if kind not in ("Mains", "USB"):
                        continue
                    with open(os.path.join(base, name, "online")) as f:
                        seen = True
                        if f.read().strip() == "1":
                            return "secteur"
                except OSError:
                    continue
            return "batterie" if seen else "inconnue"
    except Exception:  # noqa: BLE001 — information de confort, jamais bloquante
        pass
    return "inconnue"


class CpuLoad:
    """Charge le processeur avec des produits de matrices NumPy (la bibliothèque de calcul libère le GIL,
    l'interface reste utilisable). Un fil par cœur moins un, pour laisser le balayage tourner."""

    def __init__(self, threads: Optional[int] = None, size: int = 384):
        self.threads = max(1, threads if threads is not None else (os.cpu_count() or 2) - 1)
        self.size = size
        self._stop = threading.Event()
        self._workers: list[threading.Thread] = []
        self.iterations = 0

    @property
    def running(self) -> bool:
        return any(t.is_alive() for t in self._workers)

    def start(self) -> None:
        if self.running:
            return
        self._stop.clear()
        self._workers = [threading.Thread(target=self._run, name=f"charge-cpu-{i}", daemon=True)
                         for i in range(self.threads)]
        for t in self._workers:
            t.start()

    def _run(self) -> None:
        rng = np.random.default_rng()
        a = rng.standard_normal((self.size, self.size))
        b = rng.standard_normal((self.size, self.size))
        while not self._stop.is_set():
            a = np.tanh(a @ b)
            self.iterations += 1

    def stop(self) -> None:
        self._stop.set()
        for t in self._workers:
            t.join(timeout=2.0)
        self._workers = []
