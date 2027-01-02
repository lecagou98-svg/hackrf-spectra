"""Diagnostic de l'installation : ``hackrf-spectra --diagnostic [FICHIER]``.

Vérifie, sans rien émettre, ce dont le logiciel a besoin : bibliothèques Python,
libhackrf, HackRF branché (et pilote WinUSB sous Windows), carte son, ports série
(Flipper, M5StickC), mode portable. Le rapport est un texte simple, à garder ou à
envoyer en cas de problème.
"""

from __future__ import annotations

import datetime as _dt
import importlib
import platform
import sys
from pathlib import Path
from typing import Callable

from . import __version__, edition, portable

# Mis à vrai par le lanceur de l'exécutable Windows, qui n'a pas de console.
NO_CONSOLE = False

OK = "OK"
KO = "ÉCHEC"
INFO = "info"


def _check(lines: list[str], label: str, fn: Callable[[], str]) -> bool:
    try:
        detail = fn()
        lines.append(f"[{OK}]   {label} : {detail}")
        return True
    except Exception as exc:  # un diagnostic ne doit jamais planter
        lines.append(f"[{KO}] {label} : {type(exc).__name__}: {exc}")
        return False


def _modules() -> str:
    names = ["numpy", "scipy", "PySide6", "pyqtgraph", "serial"]
    out = []
    for n in names:
        m = importlib.import_module(n)
        out.append(f"{n} {getattr(m, '__version__', '?')}")
    # Modules du logiciel : une dépendance oubliée à l'empaquetage se voit ici.
    for n in ("ui.main_window", "mission.report", "inventory.vendors", "hw.flipper", "hw.m5stick",
              "hw.pineapple", "hw.kismet", "hw.coconut", "hw.capture_file"):
        importlib.import_module(f"{__package__}.{n}")
    from .inventory import vendors

    # Listes de fabricants embarquées (fichiers de données du paquet).
    out.append(f"fabricants Wi-Fi {len(vendors._oui_table())}, Bluetooth {len(vendors._bt_table())}")
    return ", ".join(out)


def _libhackrf() -> str:
    from .hw import hackrf

    lib = hackrf.load_library()
    version = ""
    for fn in ("hackrf_library_release", "hackrf_library_version"):
        if hasattr(lib, fn):
            getattr(lib, fn).restype = __import__("ctypes").c_char_p
            v = getattr(lib, fn)()
            if v:
                version += f" {fn.split('_')[-1]}={v.decode(errors='replace')}"
    return f"{lib._name}{version}"


def _device() -> str:
    from .hw.hackrf import HackRF

    with HackRF() as dev:
        info = dev.info()
    return f"{info.board}, firmware {info.firmware}, n° {info.serial or '?'}"


def _audio() -> str:
    import sounddevice as sd

    out = sd.query_devices(kind="output")
    return f"sortie par défaut : {out['name']}"


def _serial_ports() -> str:
    from serial.tools import list_ports

    ports = [f"{p.device} ({p.description})" for p in list_ports.comports()]
    return "; ".join(ports) if ports else "aucun port série (normal sans Flipper ni M5StickC)"


def report(with_device: bool = True) -> tuple[str, bool]:
    """Texte du diagnostic et vrai si l'essentiel fonctionne (modules + libhackrf)."""
    lines = [
        f"Diagnostic HackRF Spectra {__version__}, {edition.label()} — {_dt.datetime.now().astimezone().isoformat(timespec='seconds')}",
        f"[{INFO}] Système : {platform.platform()} ({platform.machine()}), Python {platform.python_version()}",
        f"[{INFO}] Programme : {portable.program_dir()}"
        + (" (exécutable autonome)" if getattr(sys, "frozen", False) else ""),
    ]
    pdir = portable.portable_dir()
    if pdir is not None:
        lines.append(f"[{INFO}] Mode portable : réglages dans {portable.settings_path()}, "
                     f"missions dans {portable.missions_dir()}")
    else:
        lines.append(f"[{INFO}] Mode installé : réglages dans le profil de l'utilisateur")
    essentials = _check(lines, "Bibliothèques Python", _modules)
    lib_ok = _check(lines, "libhackrf", _libhackrf)
    essentials &= lib_ok
    if with_device and lib_ok:
        if not _check(lines, "HackRF branché", _device):
            hint = ("Sous Windows, installez le pilote WinUSB avec Zadig (une fois par PC). "
                    if sys.platform == "win32" else
                    "Sous Ubuntu, installez le paquet hackrf (règles udev) puis rebranchez. ")
            lines.append(f"        → Vérifiez le câble, le mode HackRF du PortaPack. {hint}")
    _check(lines, "Carte son (écoute, bip)", _audio)
    _check(lines, "Ports série", _serial_ports)
    lines.append("Résultat : " + ("le logiciel peut démarrer." if essentials else
                                   "il manque un élément indispensable (voir ÉCHEC ci-dessus)."))
    return "\n".join(lines) + "\n", essentials


def run(target: str | None, with_device: bool = True) -> int:
    text, ok = report(with_device=with_device)
    if target:
        Path(target).write_text(text, encoding="utf-8")
    elif sys.stdout is not None and not NO_CONSOLE:
        sys.stdout.write(text)
    else:  # exécutable sans console : fichier à côté du programme
        (portable.program_dir() / "diagnostic.txt").write_text(text, encoding="utf-8")
    return 0 if ok else 1
