"""Scanner passif Wi-Fi / BLE sur M5StickC Plus (firmware ``firmware/m5stick-scanner``, 2,4 GHz)
ou sur carte ESP32-C5 (firmware ``firmware/esp32c5-scanner``, 2,4 et 5 GHz, même protocole).

Le boîtier envoie une ligne JSON par appareil sur son port USB ; le logiciel ne lui écrit
**rien** (lecture seule du port). Chaque ligne reçue est datée par l'horloge du PC, ce qui
évite tout écart d'horloge.
"""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from typing import Callable, Optional

from ..inventory.readers import SCANNER_FORMAT, Observation, scanner_line_to_observation

BAUD = 115200
DIAG_PREFIXES = ("m5stick-scanner :", "esp32c5-scanner :")   # lignes lisibles du firmware (démarrage, cause de redémarrage)


class ScannerError(RuntimeError):
    """Port inaccessible ou boîtier muet."""


def list_serial_ports() -> list[tuple[str, str]]:
    try:
        from serial.tools import list_ports
    except ImportError:
        return []
    return [(p.device, p.description or p.device) for p in list_ports.comports()]


def open_port(name: str):
    try:
        import serial
    except ImportError as exc:
        raise ScannerError("module pyserial absent : dans radioconda Prompt, tapez  pip install pyserial") from exc
    try:
        return serial.Serial(name, BAUD, timeout=0.1)
    except (serial.SerialException, OSError) as exc:
        raise ScannerError(f"port {name} inaccessible : fermez l'Arduino IDE (moniteur série) ou toute autre "
                           f"appli qui l'utilise ({exc})") from exc


class ScannerReceiver:
    """Lit le port dans un fil séparé. Aucune écriture vers le boîtier."""

    def __init__(self, port, clock: Callable[[], float] = time.time):
        self.port = port
        self.clock = clock
        self.lines: list[dict] = []          # lignes datées, pour le journal
        self.hello: Optional[dict] = None
        self.cycles = 0
        self.boots = 0                       # nombre de démarrages vus pendant l'écoute
        self.boot_cause = ""                 # cause du dernier redémarrage annoncée par le firmware
        self.last_diag = ""                  # dernière ligne de diagnostic lisible
        self.error = ""
        self._buf = b""
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, name="m5stick", daemon=True)
        self._thread.start()

    def stop(self) -> None:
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
                self.error = f"boîtier déconnecté ({exc})"
                return
            if chunk:
                self.feed(chunk)

    def feed(self, data: bytes) -> None:
        self._buf += data
        *lines, self._buf = self._buf.split(b"\n")
        now = self.clock()
        for raw in lines:
            text = raw.decode("utf-8", "replace").strip()
            if text.startswith(DIAG_PREFIXES):
                self._diag(text.split(":", 1)[1].strip())
                continue
            if not text.startswith("{"):
                continue  # messages de démarrage de l'ESP32
            try:
                d = json.loads(text)
            except json.JSONDecodeError:
                continue
            if not isinstance(d, dict):
                continue
            if d.get("format") == SCANNER_FORMAT:
                self.hello = d
                continue
            if d.get("type") == "cycle":
                self.cycles += 1
                continue
            if d.get("type") in ("wifi", "ble"):
                d["t"] = round(now, 2)
                with self._lock:
                    self.lines.append(d)

    @property
    def materiel(self) -> str:
        """Nom annoncé par le firmware (« M5StickC Plus » tant que rien n'est reçu)."""
        return str((self.hello or {}).get("materiel") or "M5StickC Plus")

    def _diag(self, msg: str) -> None:
        self.last_diag = msg
        if msg == "demarrage":
            self.boots += 1
        elif msg.startswith("cause du dernier redemarrage"):
            self.boot_cause = msg.split("=", 1)[-1].strip()

    def lines_since(self, index: int) -> list[dict]:
        """Lignes reçues à partir du rang ``index`` (pour un suivi incrémental)."""
        with self._lock:
            return self.lines[index:]

    def observations(self) -> list[Observation]:
        with self._lock:
            lines = list(self.lines)
        out = []
        for d in lines:
            o = scanner_line_to_observation(d, d["t"])
            if o is not None:
                out.append(o)
        return out

    def devices(self) -> list[Observation]:
        best: dict[tuple[str, str], Observation] = {}
        for o in self.observations():
            k = (o.mac, o.techno)
            cur = best.get(k)
            if cur is None or (o.rssi or -999) > (cur.rssi or -999):
                best[k] = o
        return sorted(best.values(), key=lambda o: -(o.rssi if o.rssi is not None else -999))

    def write_log(self, path: Path) -> Path:
        """Journal relisible par l'import (en-tête puis une ligne JSON datée par appareil)."""
        head = {"format": SCANNER_FORMAT, "version": 1,
                "materiel": self.materiel}
        with self._lock:
            lines = list(self.lines)
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(json.dumps(head, ensure_ascii=False, separators=(",", ":")) + "\n")
            for d in lines:
                f.write(json.dumps(d, ensure_ascii=False, separators=(",", ":")) + "\n")
        return path
