"""Porteuse de réveil : courte émission non modulée du HackRF, dans les bandes libres seulement.

But : pendant une OSE, réveiller un objet caché qui sort de veille quand il capte de
l'énergie radio sur sa fréquence, puis le voir émettre au balayage suivant. Ce n'est
pas un brouilleur : une seule raie, très faible, quelques secondes, et seulement là où
un appareil de faible portée non spécifique a le droit d'émettre sans licence.

Conditions retenues (dispositifs à courte portée non spécifiques) :
- France : décision Arcep n° 2014-1263 modifiée par la décision n° 2021-1589 ;
- Europe : recommandation CEPT ERC/REC 70-03, annexe 1, et décision 2006/771/CE modifiée.
Le coefficient d'utilisation (« duty cycle ») est compté sur toute période d'une heure,
comme dans ERC/REC 70-03.

Garde-fous appliqués ici, et non dans l'interface seulement :
- fréquence obligatoirement dans une bande du tableau ``BANDS``, avec une marge aux bords
  (tolérance du quartz du HackRF) ;
- ampli RF toujours coupé, gain d'émission plafonné à ``TXVGA_LIMIT_DB`` : puissance
  estimée au plus −13 dBm (0,05 mW), bien sous 10 mW ;
- émission de ``MAX_BURST_S`` secondes au plus, arrêt automatique ;
- temps d'émission cumulé sur l'heure glissante borné par le coefficient d'utilisation.
"""

from __future__ import annotations

import json
import threading
import time
from dataclasses import dataclass
from typing import Callable, Iterable, Optional

MAX_BURST_S = 30.0
DEFAULT_BURST_S = 5.0
WINDOW_S = 3600.0               # période d'observation du coefficient d'utilisation
TXVGA_LIMIT_DB = 30             # gain IF d'émission maximal autorisé ici (le HackRF va à 47)
DEFAULT_TXVGA_DB = 15
AMP_GAIN_DB = 11.0              # ampli RF du HackRF, nominal (doc Great Scott Gadgets)
TX_SAMPLE_RATE = 2_000_000
TX_FILTER_HZ = 1_750_000
CARRIER_LEVEL = 96              # amplitude int8 de la porteuse (sous la pleine échelle)
CRYSTAL_PPM = 30.0              # tolérance retenue pour la marge aux bords de bande
MIN_EDGE_MARGIN_HZ = 25_000.0


@dataclass(frozen=True)
class FreeBand:
    """Bande où un appareil non spécifique peut émettre sans licence (Arcep 2014-1263 modifiée)."""

    key: str
    label: str
    low_hz: float
    high_hz: float
    default_hz: float
    max_power: str        # limite réglementaire, pour l'affichage
    duty: float           # coefficient d'utilisation maximal (1.0 = pas de limite)
    note: str = ""

    def margin_hz(self) -> float:
        return max(MIN_EDGE_MARGIN_HZ, self.high_hz * CRYSTAL_PPM * 1e-6)

    def allowed_range(self) -> tuple[float, float]:
        m = self.margin_hz()
        return self.low_hz + m, self.high_hz - m

    def budget_s(self) -> float:
        return self.duty * WINDOW_S


BANDS: tuple[FreeBand, ...] = (
    FreeBand("433", "433,050–434,790 MHz (télécommandes, capteurs, micros 433)",
             433.050e6, 434.790e6, 433.920e6, "10 mW PAR", 0.10),
    FreeBand("434", "434,040–434,790 MHz (canal ≤ 25 kHz, sans limite de temps)",
             434.040e6, 434.790e6, 434.400e6, "10 mW PAR", 1.0,
             "100 % autorisé sous réserve d'un canal de 25 kHz au plus : la porteuse est une raie."),
    FreeBand("868.0", "868,000–868,600 MHz (objets connectés, LoRa, Sigfox)",
             868.000e6, 868.600e6, 868.300e6, "25 mW PAR", 0.01),
    FreeBand("869.4", "869,400–869,650 MHz",
             869.400e6, 869.650e6, 869.525e6, "500 mW PAR", 0.10),
    FreeBand("869.7", "869,700–870,000 MHz",
             869.700e6, 870.000e6, 869.850e6, "25 mW PAR", 0.01),
    FreeBand("2400", "2400–2483,5 MHz (Bluetooth, Wi-Fi, ZigBee)",
             2400.0e6, 2483.5e6, 2441.75e6, "10 mW PIRE", 1.0),
)


def band(key: str) -> FreeBand:
    for b in BANDS:
        if b.key == key:
            return b
    raise KeyError(key)


def band_for(freq_hz: float) -> Optional[FreeBand]:
    """Bande autorisée contenant ``freq_hz`` (marges comprises), la moins contrainte d'abord."""
    fits = [b for b in BANDS if b.allowed_range()[0] <= freq_hz <= b.allowed_range()[1]]
    return max(fits, key=lambda b: b.duty) if fits else None


def max_output_dbm(freq_hz: float) -> float:
    """Puissance maximale typique du HackRF One (ampli RF allumé, gain IF 47 dB), d'après
    la documentation Great Scott Gadgets « Typical maximum transmit power » : borne haute."""
    if freq_hz <= 2_740e6:
        return 15.0
    if freq_hz <= 4_000e6:
        return 5.0
    return 0.0


def estimated_power_dbm(freq_hz: float, txvga_db: int) -> float:
    """Borne haute estimée de la puissance de sortie, ampli RF coupé."""
    return max_output_dbm(freq_hz) - AMP_GAIN_DB - (47 - int(txvga_db))


class DutyLedger:
    """Temps d'émission par bande sur l'heure glissante. Sérialisable pour survivre à un redémarrage."""

    def __init__(self, entries: Iterable[tuple[str, float, float]] = (),
                 clock: Callable[[], float] = time.time):
        self._clock = clock
        self._entries: list[tuple[str, float, float]] = [tuple(e) for e in entries]  # (bande, début, durée)
        self._lock = threading.Lock()

    def _prune(self, now: float) -> None:
        self._entries = [e for e in self._entries if e[1] + e[2] > now - WINDOW_S]

    def used_s(self, key: str) -> float:
        now = self._clock()
        with self._lock:
            self._prune(now)
            total = 0.0
            for k, start, dur in self._entries:
                if k != key:
                    continue
                end = min(start + dur, now) if start <= now else start
                total += max(0.0, end - max(start, now - WINDOW_S))
            return total

    def remaining_s(self, b: FreeBand) -> float:
        if b.duty >= 1.0:
            return float("inf")
        return max(0.0, b.budget_s() - self.used_s(b.key))

    def record(self, key: str, start: float, duration: float) -> None:
        with self._lock:
            self._entries.append((key, float(start), float(max(0.0, duration))))
            self._prune(self._clock())

    def to_json(self) -> str:
        with self._lock:
            self._prune(self._clock())
            return json.dumps(self._entries)

    @classmethod
    def from_json(cls, text: str, clock: Callable[[], float] = time.time) -> "DutyLedger":
        try:
            raw = json.loads(text or "[]")
            entries = [(str(k), float(s), float(d)) for k, s, d in raw]
        except (ValueError, TypeError):
            entries = []
        return cls(entries, clock=clock)


class CarrierRefused(ValueError):
    """Émission refusée par les garde-fous (fréquence, durée, gain ou temps d'émission)."""


@dataclass(frozen=True)
class CarrierRequest:
    freq_hz: float
    duration_s: float
    txvga_db: int


def check_request(req: CarrierRequest, ledger: DutyLedger) -> FreeBand:
    """Vérifie la demande ; renvoie la bande, ou lève ``CarrierRefused`` avec la raison."""
    b = band_for(req.freq_hz)
    if b is None:
        raise CarrierRefused(
            f"{req.freq_hz / 1e6:.4f} MHz n'est pas dans une bande libre (ou trop près d'un bord) : "
            "émission refusée.")
    if not 0 < req.duration_s <= MAX_BURST_S:
        raise CarrierRefused(f"Durée hors limites : 1 à {MAX_BURST_S:.0f} s par émission.")
    if not 0 <= req.txvga_db <= TXVGA_LIMIT_DB:
        raise CarrierRefused(f"Gain d'émission hors limites : 0 à {TXVGA_LIMIT_DB} dB.")
    left = ledger.remaining_s(b)
    if req.duration_s > left:
        raise CarrierRefused(
            f"Temps d'émission épuisé dans cette bande : il reste {left:.0f} s sur l'heure glissante "
            f"(coefficient d'utilisation {b.duty * 100:g} %, soit {b.budget_s():.0f} s par heure).")
    return b


def carrier_payload(n_samples: int = 8192) -> bytes:
    """Bloc IQ int8 d'une porteuse pure au centre : I constant, Q nul."""
    return bytes([CARRIER_LEVEL, 0]) * n_samples


class CarrierTransmitter:
    """Émet une porteuse pendant ``duration_s`` puis s'arrête seul, dans un fil séparé.

    ``open_device`` rend un objet ayant l'interface de ``hw.hackrf.HackRF`` ; il est
    fermé à la fin. ``on_done(message)`` est appelé depuis ce fil.
    """

    def __init__(self, open_device: Callable[[], object], ledger: DutyLedger,
                 clock: Callable[[], float] = time.time, sleep: Callable[[float], None] = time.sleep):
        self._open = open_device
        self._ledger = ledger
        self._clock = clock
        self._sleep = sleep
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self.active = False
        self.started_at = 0.0
        self.request: Optional[CarrierRequest] = None

    def start(self, req: CarrierRequest, on_done: Callable[[str], None] = lambda _m: None) -> FreeBand:
        if self.active:
            raise CarrierRefused("Une émission est déjà en cours.")
        b = check_request(req, self._ledger)
        self._stop.clear()
        self.active = True
        self.request = req
        self._thread = threading.Thread(target=self._run, args=(req, b, on_done), daemon=True,
                                        name="porteuse-reveil")
        self._thread.start()
        return b

    def stop(self) -> None:
        self._stop.set()

    def wait(self, timeout: Optional[float] = None) -> None:
        if self._thread is not None:
            self._thread.join(timeout)

    def _run(self, req: CarrierRequest, b: FreeBand, on_done: Callable[[str], None]) -> None:
        dev = None
        start = None
        message = ""
        try:
            dev = self._open()
            dev.set_amp(False)                     # jamais d'ampli RF
            dev.set_sample_rate(TX_SAMPLE_RATE)
            dev.set_baseband_filter(TX_FILTER_HZ)
            dev.set_frequency(req.freq_hz)
            dev.set_txvga_gain(min(int(req.txvga_db), TXVGA_LIMIT_DB))
            start = self._clock()
            self.started_at = start
            dev.start_tx(carrier_payload())
            deadline = start + req.duration_s
            while not self._stop.is_set():
                now = self._clock()
                if now >= deadline:
                    break
                self._sleep(min(0.05, deadline - now))
            message = "Émission terminée." if not self._stop.is_set() else "Émission arrêtée."
        except Exception as exc:  # HackRFError, OSError…
            message = f"Émission impossible : {exc}"
        finally:
            if dev is not None:
                try:
                    dev.stop_tx()
                finally:
                    try:
                        dev.close()
                    except Exception:
                        pass
            if start is not None:
                self._ledger.record(b.key, start, self._clock() - start)
            self.active = False
            on_done(message)


class SimulatedCarrierDevice:
    """HackRF factice (source « Simulé ») : rien n'est émis, les appels sont notés."""

    def __init__(self) -> None:
        self.calls: list[tuple] = []

    def __getattr__(self, name):
        if name.startswith(("set_", "start_tx", "stop_tx", "close")):
            return lambda *a: self.calls.append((name,) + a)
        raise AttributeError(name)
