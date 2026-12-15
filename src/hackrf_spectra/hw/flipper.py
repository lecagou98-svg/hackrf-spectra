"""Flipper Zero par USB (port série de sa ligne de commande) : réception Sub-GHz seule.

Deux commandes de la ligne de commande du Flipper sont utilisées (vérifiées dans le code
source du firmware officiel et de Momentum, ``applications/main/subghz/subghz_cli.c``) :

- ``subghz rx_carrier <Hz>`` : niveau reçu (RSSI) toutes les 250 ms, ligne
  ``RSSI: -xx.xdbm``. Sous Momentum comme sous le firmware officiel, cette commande
  n'existe qu'en **mode Debug** (Réglages > Système > Debug : ON) ;
- ``subghz rx <Hz>`` : décodage des télécommandes et capteurs connus (protocole, clé…).

Toutes deux s'arrêtent par Ctrl+C (caractère ETX). Le logiciel **n'envoie aucune autre
commande** : tout texte qui n'est pas l'une de ces deux commandes est refusé avant
d'atteindre le port série, ce qui exclut toute émission (``tx``, ``tx_carrier``, ``chat``…).

Bandes du circuit CC1101 du Flipper : 300–348, 387–464 et 779–928 MHz.
"""

from __future__ import annotations

import re
import threading
import time
from dataclasses import dataclass, field
from typing import Callable, Optional

FLIPPER_VID = 0x0483
FLIPPER_PID = 0x5740
BANDS_HZ = ((299_999_755, 348_000_000), (386_999_938, 464_000_000), (778_999_847, 928_000_000))
PRESETS_MHZ = (315.0, 433.92, 868.35, 915.0)
ETX = b"\x03"
_ALLOWED = re.compile(r"^subghz (rx_carrier|rx) \d{9}( 0)?$")
_RSSI = re.compile(r"RSSI:\s*(-?\d+(?:\.\d+)?)\s*dbm", re.IGNORECASE)
# Codes couleur du terminal (ex. « \x1b[0;32mOK\x1b[0m » dans les messages de démarrage de Momentum).
_ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
# Messages du firmware qui ne sont pas des décodages (subghz_cli.c).
_NOISE_LINES = re.compile(r"^(Load_keystore|Listening at|Receiving at frequency|Press CTRL\+C|Packets received|>:|\.+$)",
                          re.IGNORECASE)
PACKET_GAP_S = 0.15
# Première ligne d'un décodage : « Princeton 24bit », « Nice FloR-S 52bit »…
_PACKET_HEAD = re.compile(r"^\S.*\b\d+\s?bit\b", re.IGNORECASE)


class FlipperError(RuntimeError):
    """Port série absent, Flipper occupé ou commande refusée."""


def frequency_ok(hz: float) -> bool:
    return any(lo <= hz <= hi for lo, hi in BANDS_HZ)


def safe_command(mode: str, hz: float) -> str:
    """Construit la commande ; refuse tout ce qui n'est pas une réception autorisée."""
    if mode not in ("rx_carrier", "rx"):
        raise FlipperError(f"commande « {mode} » refusée : réception seule")
    hz = int(round(hz))
    if not frequency_ok(hz):
        raise FlipperError("fréquence hors des bandes du Flipper (300–348, 387–464, 779–928 MHz)")
    cmd = f"subghz {mode} {hz}" + (" 0" if mode == "rx" else "")
    if not _ALLOWED.match(cmd):
        raise FlipperError("commande refusée")
    return cmd


@dataclass
class Packet:
    t: float
    frequency_hz: int
    text: str

    @property
    def protocol(self) -> str:
        return self.text.splitlines()[0].strip() if self.text else ""


def list_flipper_ports() -> list[tuple[str, str]]:
    """(port, description) des Flipper branchés ; liste vide si pyserial manque."""
    try:
        from serial.tools import list_ports
    except ImportError:
        return []
    out = []
    for p in list_ports.comports():
        if (p.vid, p.pid) == (FLIPPER_VID, FLIPPER_PID) or "flipper" in (p.description or "").lower():
            out.append((p.device, p.description or p.device))
    return out


def open_serial(port: str):
    try:
        import serial
    except ImportError as exc:
        raise FlipperError("module pyserial absent : dans radioconda Prompt, tapez  pip install pyserial") from exc
    try:
        return serial.Serial(port, 230400, timeout=0.05)
    except (serial.SerialException, OSError) as exc:
        raise FlipperError(f"port {port} inaccessible : fermez qflipper ou toute autre appli qui l'utilise ({exc})") \
            from exc


@dataclass
class FlipperReceiver:
    """Lance une commande de réception et lit ses résultats dans un fil séparé.

    ``port`` : objet de type ``serial.Serial`` (``write``, ``read``, ``close``).
    """

    port: object
    mode: str
    frequency_hz: float
    clock: Callable[[], float] = time.monotonic
    rssi: list = field(default_factory=list)       # (t, dBm)
    packets: list = field(default_factory=list)    # Packet
    error: str = ""

    def __post_init__(self) -> None:
        self.command = safe_command(self.mode, self.frequency_hz)
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._pending: list[str] = []
        self._pending_t = 0.0
        self._buf = ""

    def start(self) -> None:
        # Ctrl+C d'abord : arrête une commande restée ouverte, puis on vide l'entrée.
        self._write(ETX)
        self._write(b"\r")
        self._drain(0.2)
        self._write((self.command + "\r").encode("ascii"))
        self._thread = threading.Thread(target=self._run, name="flipper", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=2)
            self._thread = None
        try:
            self._write(ETX)
        except FlipperError:
            pass
        self._flush_packet(force=True)

    def _write(self, data: bytes) -> None:
        if data not in (ETX, b"\r") and not _ALLOWED.match(data.decode("ascii", "replace").strip()):
            raise FlipperError("commande refusée")  # dernier verrou avant le port série
        try:
            self.port.write(data)
        except Exception as exc:  # noqa: BLE001 - toute erreur du port série
            raise FlipperError(f"écriture impossible : {exc}") from exc

    def _drain(self, seconds: float) -> None:
        end = self.clock() + seconds
        while self.clock() < end:
            if not self.port.read(4096):
                break

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                chunk = self.port.read(4096)
            except Exception as exc:  # noqa: BLE001
                self.error = f"Flipper déconnecté ({exc})"
                return
            if chunk:
                self.feed(chunk.decode("utf-8", "replace"))
            else:
                self._flush_packet()
                time.sleep(0.01)

    def feed(self, text: str) -> None:
        """Analyse le texte reçu (appelé par le fil de lecture, ou directement dans les tests)."""
        self._buf += text
        # Le niveau est réécrit sur la même ligne (« \r ») : on découpe sur \r et \n.
        *lines, self._buf = re.split(r"\r\n|\r|\n", self._buf)
        now = self.clock()
        for line in lines:
            line = _ANSI.sub("", line)
            m = _RSSI.search(line)
            if m:
                with self._lock:
                    self.rssi.append((now, float(m.group(1))))
                    del self.rssi[:-2000]
                continue
            # Le firmware écrit un « . » à chaque remise à zéro du décodeur, sans retour à la ligne.
            stripped = line.strip().lstrip(".").strip()
            if stripped.startswith(">:"):
                stripped = stripped[2:].strip()
            if stripped.startswith("Frequency must be"):
                self.error = "Fréquence refusée par le Flipper."
                continue
            if "command not found" in stripped.lower() or stripped.startswith("Usage"):
                self.error = ("Commande inconnue du Flipper : pour le niveau, activez Réglages > Système > Debug, "
                              "et fermez l'appli Sub-GHz.")
                continue
            if not stripped or _NOISE_LINES.match(stripped) or stripped == self.command:
                continue
            if self.mode == "rx":
                # Nouveau paquet après un silence, ou quand une nouvelle en-tête « Protocole NNbit »
                # arrive (une télécommande répète sa trame plusieurs fois de suite).
                if self._pending and (now - self._pending_t > PACKET_GAP_S or _PACKET_HEAD.match(stripped)):
                    self._flush_packet(force=True)
                self._pending.append(stripped)
                self._pending_t = now
        self._flush_packet()

    def _flush_packet(self, force: bool = False) -> None:
        if not self._pending:
            return
        if not force and self.clock() - self._pending_t <= PACKET_GAP_S:
            return
        pkt = Packet(self._pending_t, int(round(self.frequency_hz)), "\n".join(self._pending))
        self._pending = []
        with self._lock:
            self.packets.append(pkt)
            del self.packets[:-500]

    def rssi_since(self, t: float) -> list[tuple[float, float]]:
        with self._lock:
            return [x for x in self.rssi if x[0] > t]

    def packets_since(self, t: float) -> list[Packet]:
        with self._lock:
            return [p for p in self.packets if p.t > t]
