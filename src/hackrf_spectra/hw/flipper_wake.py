"""Porteuse de réveil émise par le Flipper Zero, pendant que le HackRF continue de recevoir.

Le HackRF ne sait pas émettre et recevoir en même temps : avec la porteuse HackRF, la
réception est coupée pendant l'émission, et un objet qui ne répond qu'une fraction de
seconde après son réveil peut passer inaperçu. Le Flipper émet à la place du HackRF, qui
reste en réception.

Commande utilisée (vérifiée dans le code source de Momentum mntm-009,
``applications/main/subghz/subghz_cli.c``) : ``subghz tx_carrier <Hz>``. Comme
``rx_carrier``, elle n'existe qu'en **mode Debug** (Réglages > Système > Debug : ON). Elle
émet une porteuse non modulée jusqu'à Ctrl+C et répond :

- ``Transmitting at frequency <Hz> Hz`` : émission en cours ;
- ``This frequency can only be used for RX in your settings/region`` : refus du Flipper
  (réglage de région) ;
- ``Frequency must be in ... range`` : fréquence hors des bandes du Flipper ;
- la liste des commandes (« Cmd list ») : mode Debug désactivé, commande inconnue.

Puissance : non réglable depuis la ligne de commande. Le préréglage utilisé
(``subghz_device_cc1101_preset_ook_650khz_async_regs``, ``lib/subghz/devices/cc1101_configs.c``)
met la table de puissance du CC1101 à 0xC0, noté « 12dBm » dans ce fichier. 12 dBm dépasse
les 10 mW (10 dBm) de la bande 433 MHz : le Flipper n'est donc proposé **que** dans les
bandes 868–870 MHz où la limite est 25 mW (14 dBm) ou 500 mW. La bande 433 MHz reste à la
porteuse HackRF, dont la puissance est plafonnée bien plus bas.

Garde-fous, comme pour le HackRF : bandes ``FLIPPER_BANDS`` seulement (marges aux bords
comprises), 30 s au plus, temps d'émission par heure compté dans un journal propre au
Flipper (le coefficient d'utilisation s'applique à chaque appareil), arrêt par Ctrl+C à
l'échéance. Ce module n'envoie que ``subghz tx_carrier <Hz>``, Ctrl+C et Entrée.
"""

from __future__ import annotations

import re
import threading
import time
from typing import Callable, Optional

from ..dsp import regions
from .wake_carrier import MAX_BURST_S, CarrierRefused, DutyLedger, FreeBand, band, band_for

FLIPPER_BANDS = ("868.0", "869.4", "869.7")
FLIPPER_POWER_NOTE = "environ 12 dBm (16 mW) à la sortie de la puce, fixé par le firmware, non mesuré"
START_TIMEOUT_S = 2.5
ETX = b"\x03"
_ALLOWED = re.compile(r"^subghz tx_carrier \d{9}$")
_ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")


def flipper_band_for(freq_hz: float) -> Optional[FreeBand]:
    b = band_for(freq_hz)
    return b if b is not None and b.key in FLIPPER_BANDS else None


def check_flipper_request(freq_hz: float, duration_s: float, ledger: DutyLedger) -> FreeBand:
    if regions.tx_problem():
        raise CarrierRefused(regions.tx_problem())
    b = flipper_band_for(freq_hz)
    if b is None:
        raise CarrierRefused(
            f"{freq_hz / 1e6:.4f} MHz refusé pour le Flipper : seulement 868,000–868,600, 869,400–869,650 "
            "et 869,700–870,000 MHz (sa puissance dépasse la limite de 10 mW de la bande 433 MHz).")
    if not 0 < duration_s <= MAX_BURST_S:
        raise CarrierRefused(f"Durée hors limites : 1 à {MAX_BURST_S:.0f} s par émission.")
    left = ledger.remaining_s(b)
    if duration_s > left:
        raise CarrierRefused(
            f"Temps d'émission du Flipper épuisé dans cette bande : il reste {left:.0f} s sur l'heure "
            f"glissante (coefficient d'utilisation {b.duty * 100:g} %, soit {b.budget_s():.0f} s par heure).")
    return b


def tx_command(freq_hz: float) -> str:
    cmd = f"subghz tx_carrier {int(round(freq_hz))}"
    if not _ALLOWED.match(cmd) or flipper_band_for(freq_hz) is None:
        raise CarrierRefused("commande refusée")
    return cmd


def interpret(text: str) -> tuple[str, str]:
    """Réponse du Flipper → (« ok » | « refus » | « attente », message pour l'utilisateur)."""
    clean = _ANSI.sub("", text)
    if "Transmitting at frequency" in clean:
        return "ok", ""
    if "can only be used for RX" in clean:
        return "refus", ("Le Flipper refuse d'émettre sur cette fréquence (réglage de région du firmware). "
                         "Rien n'a été émis. Utilisez la porteuse HackRF.")
    if "Frequency must be" in clean:
        return "refus", "Fréquence refusée par le Flipper. Rien n'a été émis."
    if "Cmd list" in clean or "command not found" in clean.lower():
        return "refus", ("Commande d'émission indisponible : activez Réglages > Système > Debug sur le Flipper "
                         "et fermez l'appli Sub-GHz. Rien n'a été émis. Utilisez la porteuse HackRF.")
    return "attente", ""


class FlipperCarrier:
    """Émet ``subghz tx_carrier`` pendant ``duration_s`` puis envoie Ctrl+C, dans un fil séparé.

    ``open_port()`` rend un objet de type ``serial.Serial`` (``write``, ``read``, ``close``),
    fermé à la fin. ``on_done(message)`` est appelé depuis ce fil. Le temps n'est compté dans
    le journal que si le Flipper a confirmé l'émission.
    """

    def __init__(self, open_port: Callable[[], object], ledger: DutyLedger,
                 clock: Callable[[], float] = time.time, sleep: Callable[[float], None] = time.sleep):
        self._open = open_port
        self._ledger = ledger
        self._clock = clock
        self._sleep = sleep
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self.active = False
        self.started_at = 0.0
        self.freq_hz = 0.0
        self.duration_s = 0.0

    def start(self, freq_hz: float, duration_s: float, on_done: Callable[[str], None] = lambda _m: None) -> FreeBand:
        if self.active:
            raise CarrierRefused("Une émission est déjà en cours.")
        b = check_flipper_request(freq_hz, duration_s, self._ledger)
        cmd = tx_command(freq_hz)
        self._stop.clear()
        self.active = True
        self.started_at = 0.0
        self.freq_hz, self.duration_s = freq_hz, duration_s
        self._thread = threading.Thread(target=self._run, args=(cmd, b, duration_s, on_done), daemon=True,
                                        name="porteuse-flipper")
        self._thread.start()
        return b

    def stop(self) -> None:
        self._stop.set()

    def wait(self, timeout: Optional[float] = None) -> None:
        if self._thread is not None:
            self._thread.join(timeout)

    def _read(self, port) -> str:
        data = port.read(4096)
        return data.decode("utf-8", "replace") if data else ""

    def _run(self, cmd: str, b: FreeBand, duration_s: float, on_done: Callable[[str], None]) -> None:
        port = None
        start = None
        message = ""
        try:
            port = self._open()
            port.write(ETX)          # arrête une commande restée ouverte
            port.write(b"\r")
            t_end = self._clock() + 0.3
            while self._clock() < t_end and self._read(port):
                pass
            port.write((cmd + "\r").encode("ascii"))
            cmd_t = self._clock()
            seen = ""
            deadline = self._clock() + START_TIMEOUT_S
            state = "attente"
            while state == "attente" and self._clock() < deadline and not self._stop.is_set():
                seen += self._read(port)
                state, message = interpret(seen)
                if state == "attente":
                    self._sleep(0.02)
            if state == "ok":
                start = self._clock()
                self.started_at = start
                end = start + duration_s
                while not self._stop.is_set() and self._clock() < end:
                    self._read(port)
                    self._sleep(min(0.05, max(0.0, end - self._clock())))
                message = "Émission du Flipper terminée." if not self._stop.is_set() else "Émission du Flipper arrêtée."
            elif state == "attente":
                # Sans confirmation, on compte quand même le temps écoulé depuis la commande (prudent).
                self._ledger.record(b.key, cmd_t, self._clock() - cmd_t)
                message = ("Le Flipper n'a pas confirmé l'émission (pas de réponse « Transmitting ») : "
                           "commande annulée. Vérifiez le port et le mode Debug.")
        except Exception as exc:  # FlipperError, SerialException, OSError…
            message = f"Émission du Flipper impossible : {exc}"
        finally:
            if port is not None:
                try:
                    port.write(ETX)
                except Exception:
                    pass
                try:
                    port.close()
                except Exception:
                    pass
            if start is not None:
                self._ledger.record(b.key, start, self._clock() - start)
            self.active = False
            on_done(message)


def flipper_bands() -> list[FreeBand]:
    return [band(k) for k in FLIPPER_BANDS]
