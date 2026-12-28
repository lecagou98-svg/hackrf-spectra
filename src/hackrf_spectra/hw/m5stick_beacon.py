"""Balise de test Wi-Fi / Bluetooth sur M5StickC Plus (firmware ``firmware/m5stick-balise``)
ou sur carte ESP32 D1 Mini (firmware ``firmware/esp32-balise``) ou ESP32-C5 (firmware
``firmware/esp32c5-balise``, 2,4 et 5 GHz), même protocole.

Le boîtier n'émet rien tant que le logiciel ne le lui demande pas. Le logiciel lui écrit
seulement trois commandes : ``BALISE WIFI|WIFI5|BLE|TOUT|TOUT5 <minutes>``, ``STOP`` et ``INFO``.
Il lit en retour une ligne JSON par événement (démarrage, état, arrêt), datée par
l'horloge du PC.

Bande 2400–2483,5 MHz, transmission de données à large bande : 100 mW PIRE au plus
(décision Arcep n° 2014-1263 modifiée). Le firmware règle le Wi-Fi à 2 dBm et le
Bluetooth à 0 dBm, durée 1 à 30 minutes, arrêt automatique.

Modes ``WIFI5`` et ``TOUT5`` (ESP32-C5 seulement) : canal 36, bande 5150–5250 MHz, 200 mW PIRE
au plus (décision Arcep n° 2022-1960 modifiée), 2 dBm réglés, sans contrainte radar (DFS).
Le logiciel les refuse si la carte n'a pas annoncé qu'elle sait émettre en 5 GHz.
"""

from __future__ import annotations

import json
import re
import threading
import time
from typing import Callable, Optional

from ..dsp import regions

BEACON_FORMAT = "hackrf-spectra-balise"
MODES = (("Wi-Fi 2,4 GHz (point d'accès OSE-TEST)", "WIFI"), ("Bluetooth (annonces OSE-TEST)", "BLE"),
         ("Wi-Fi 2,4 GHz et Bluetooth", "TOUT"),
         ("Wi-Fi 5 GHz, canal 36 (ESP32-C5)", "WIFI5"),
         ("Wi-Fi 5 GHz et Bluetooth (ESP32-C5)", "TOUT5"))
MODES_5GHZ = ("WIFI5", "TOUT5")
MAX_MINUTES = 30
_ALLOWED = re.compile(r"^(BALISE (WIFI5?|BLE|TOUT5?) ([1-9]|[12]\d|30)|STOP|INFO)$")


class BeaconError(RuntimeError):
    """Commande refusée ou port inaccessible."""


def beacon_command(mode: str, minutes: int) -> str:
    cmd = f"BALISE {mode} {int(minutes)}"
    if not _ALLOWED.match(cmd):
        raise BeaconError(f"Commande refusée : mode WIFI, WIFI5, BLE, TOUT ou TOUT5, 1 à {MAX_MINUTES} minutes.")
    return cmd


class BeaconController:
    """Pilote la balise et lit ses messages dans un fil séparé.

    ``port`` : objet de type ``serial.Serial`` (``write``, ``read``, ``close``).
    """

    def __init__(self, port, clock: Callable[[], float] = time.time):
        self.port = port
        self.clock = clock
        self.hello: Optional[dict] = None
        self.on: Optional[dict] = None          # dernier message « balise on »
        self.off: Optional[dict] = None         # dernier message « balise off »
        self.started_at = 0.0
        self.stopped_at = 0.0
        self.remaining_s: Optional[int] = None
        self.error = ""
        self._buf = b""
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None

    @property
    def active(self) -> bool:
        return self.on is not None and self.off is None

    @property
    def has_5ghz(self) -> bool:
        return bool((self.hello or {}).get("wifi5_canal"))

    def open(self) -> None:
        self._thread = threading.Thread(target=self._run, daemon=True, name="balise-m5stick")
        self._thread.start()
        self.send("INFO")

    def send(self, cmd: str) -> None:
        if not _ALLOWED.match(cmd):
            raise BeaconError("commande refusée")  # dernier verrou avant le port série
        try:
            self.port.write((cmd + "\n").encode("ascii"))
        except Exception as exc:  # noqa: BLE001
            raise BeaconError(f"écriture impossible : {exc}") from exc

    def start(self, mode: str, minutes: int) -> None:
        if regions.tx_problem():
            raise BeaconError(regions.tx_problem())
        cmd = beacon_command(mode, minutes)
        if mode in MODES_5GHZ and not self.has_5ghz:
            raise BeaconError("Ce boîtier n'émet pas en 5 GHz : il faut une carte ESP32-C5 avec le firmware "
                              "esp32c5-balise.")
        with self._lock:
            self.on = self.off = None
            self.error = ""
            self.remaining_s = None
        self.send(cmd)

    def stop(self) -> None:
        self.send("STOP")

    def close(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=2)
            self._thread = None
        try:
            self.port.close()
        except Exception:  # noqa: BLE001
            pass

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                chunk = self.port.read(4096)
            except Exception as exc:  # noqa: BLE001
                self.error = f"Balise déconnectée ({exc})"
                if self.active:
                    self.off = {"type": "balise", "etat": "off", "raison": "déconnexion"}
                    self.stopped_at = self.clock()
                return
            if chunk:
                self.feed(chunk)
            else:
                time.sleep(0.02)

    def feed(self, data: bytes) -> None:
        self._buf += data
        *lines, self._buf = self._buf.split(b"\n")
        for raw in lines:
            text = raw.decode("utf-8", "replace").strip()
            if not text.startswith("{"):
                continue
            try:
                msg = json.loads(text)
            except ValueError:
                continue
            with self._lock:
                self._handle(msg)

    def _handle(self, msg: dict) -> None:
        if msg.get("format") == BEACON_FORMAT:
            self.hello = msg
        elif msg.get("format"):
            self.error = ("Ce boîtier n'a pas le firmware de balise (firmware « " + str(msg.get("format")) +
                          " ») : téléversez firmware/m5stick-balise (M5StickC) ou "
                          "firmware/esp32-balise (ESP32 D1 Mini) ou firmware/esp32c5-balise (ESP32-C5).")
        elif msg.get("type") == "balise" and msg.get("etat") == "on":
            self.on, self.off = msg, None
            self.started_at = self.clock()
            self.remaining_s = int(msg.get("duree_s", 0))
        elif msg.get("type") == "balise" and msg.get("etat") == "off":
            if self.on is not None and self.off is None:
                self.off = msg
                self.stopped_at = self.clock()
        elif msg.get("type") == "etat":
            self.remaining_s = int(msg.get("reste_s", 0))
        elif msg.get("type") == "erreur":
            self.error = str(msg.get("message", "erreur"))

    def device_label(self) -> str:
        """Nom de l'appareil pour ``stimulations.csv`` (« Balise M5StickC », « Balise ESP32 » ou « Balise ESP32-C5 »)."""
        materiel = str((self.hello or {}).get("materiel", "")).upper()
        if "ESP32-C5" in materiel:
            return "Balise ESP32-C5"
        return "Balise ESP32" if "ESP32" in materiel else "Balise M5StickC"

    def describe(self) -> str:
        """Détail pour ``stimulations.csv`` : nom, mode, adresses, puissance."""
        m = self.on or {}
        parts = [f"{m.get('nom', '?')}, mode {m.get('mode', '?')}"]
        if m.get("mode") in ("wifi", "tout", "wifi5", "tout5"):
            parts.append(f"Wi-Fi canal {m.get('canal')} MAC {m.get('wifi_mac')} {m.get('wifi_dbm')} dBm")
        if m.get("mode") in ("ble", "tout", "tout5"):
            parts.append(f"Bluetooth MAC {m.get('ble_mac')} {m.get('ble_dbm')} dBm")
        if self.off is not None:
            parts.append(f"arrêt : {self.off.get('raison', '?')}")
        return ", ".join(parts)
