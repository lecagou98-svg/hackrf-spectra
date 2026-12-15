"""WiFi Coconut en direct : capture passive lancée depuis le logiciel.

Le programme ``wifi_coconut`` de Hak5 (https://github.com/hak5/hak5-wifi-coconut) écoute
les 14 canaux de 2,4 GHz à la fois et, avec ``--pcap=<fichier>``, écrit chaque trame reçue
dans un pcap (en-tête radiotap : canal et signal), vidé sur disque après chaque trame.
Le logiciel le lance avec ``--no-display --pcap=<fichier du dossier de mission>``, lit le
fichier au fur et à mesure pour afficher les appareils, puis l'importe à l'arrêt.

On n'utilise pas la sortie standard (``--pcap=-``) : sous Windows elle est en mode texte
dans ce programme, ce qui abîmerait les données binaires.

Le Coconut ne fait qu'écouter : le programme n'a pas de fonction d'émission.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path
from typing import Callable, Optional

from ..inventory.readers import InventoryFileError, PcapAggregator, iter_pcap_records, parse_pcap_header

EXE_NAMES = ("wifi_coconut.exe", "wifi_coconut")


class CoconutError(RuntimeError):
    """Programme introuvable ou arrêté sur une erreur."""


def find_executable(hint: str = "") -> Optional[str]:
    if hint and Path(hint).is_file():
        return hint
    for name in EXE_NAMES:
        found = shutil.which(name)
        if found:
            return found
    return None


class PcapTail:
    """Lit un pcap qui grandit : ne traite que les enregistrements complets."""

    def __init__(self, path: Path, clock_offset_s: float = 0.0):
        self.path = Path(path)
        self.clock_offset_s = clock_offset_s
        self._offset = 0
        self._header = None
        self.aggregator: Optional[PcapAggregator] = None

    def poll(self) -> int:
        """Traite les nouvelles trames ; renvoie leur nombre."""
        try:
            with open(self.path, "rb") as f:
                f.seek(self._offset)
                data = f.read()
        except FileNotFoundError:
            return 0
        if self._header is None:
            if len(data) < 24:
                return 0
            endian, nano, linktype = parse_pcap_header(data)
            self._header = (endian, nano)
            self.aggregator = PcapAggregator(linktype, self.clock_offset_s)
            data = data[24:]
            self._offset = 24
        endian, nano = self._header
        n = 0
        consumed = 0
        for t, pkt, off in iter_pcap_records(data, 0, endian, nano):
            self.aggregator.add(t, pkt)
            consumed = off
            n += 1
        self._offset += consumed
        return n


class CoconutCapture:
    def __init__(self, exe: str, pcap_path: Path, popen: Callable = subprocess.Popen):
        self.exe = exe
        self.pcap_path = Path(pcap_path)
        self._popen = popen
        self.proc = None
        self.tail = PcapTail(self.pcap_path)
        self._log_path = self.pcap_path.with_suffix(".log")

    def start(self) -> None:
        if not self.exe:
            raise CoconutError("programme wifi_coconut introuvable : indiquez où se trouve wifi_coconut.exe")
        self.pcap_path.parent.mkdir(parents=True, exist_ok=True)
        args = [self.exe, "--no-display", f"--pcap={self.pcap_path}"]
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
        self._log = open(self._log_path, "wb")
        try:
            self.proc = self._popen(args, stdout=self._log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                    cwd=str(Path(self.exe).resolve().parent),
                                    creationflags=flags)
        except OSError as exc:
            self._log.close()
            raise CoconutError(f"impossible de lancer {self.exe} : {exc}") from exc

    @property
    def running(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    def poll(self) -> int:
        try:
            return self.tail.poll()
        except InventoryFileError as exc:
            raise CoconutError(f"fichier de capture illisible : {exc}") from exc

    def exit_message(self) -> str:
        """Dernières lignes écrites par wifi_coconut (pour expliquer un arrêt)."""
        try:
            text = self._log_path.read_bytes().decode("utf-8", "replace")
        except OSError:
            return ""
        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        return " / ".join(lines[-3:])

    def stop(self) -> None:
        if self.proc is not None and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait(timeout=5)
        if getattr(self, "_log", None) is not None:
            self._log.close()
            self._log = None
        self.poll()

    def devices(self) -> list:
        agg = self.tail.aggregator
        if agg is None:
            return []
        best: dict[tuple[str, str], object] = {}
        for o in agg.observations():
            k = (o.mac, o.techno)
            cur = best.get(k)
            if cur is None or (o.rssi or -999) > (cur.rssi or -999):
                best[k] = o
        return sorted(best.values(), key=lambda o: -(o.rssi if o.rssi is not None else -999))

    @property
    def frames(self) -> int:
        return self.tail.aggregator.frames if self.tail.aggregator else 0
