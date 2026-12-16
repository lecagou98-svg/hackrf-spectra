"""Mode portable (clé USB) : réglages et missions rangés sur la clé, pas sur le PC.

Le mode portable est actif quand un fichier ``portable.ini`` se trouve à côté de
l'exécutable (version livrée sur la clé), ou quand la variable
``HACKRF_SPECTRA_PORTABLE`` donne le dossier du programme. Dans ce cas :

- les réglages sont écrits dans ce ``portable.ini`` (au lieu du registre Windows ou de
  ``~/.config``), donc rien ne reste sur le PC hôte ;
- les boîtes « Où créer la mission ? » s'ouvrent par défaut sur le dossier
  ``Missions`` de la clé (à côté du dossier du programme).

Les lettres de lecteur changent d'un PC à l'autre (E:, F:…) : un dossier retenu qui
n'existe plus est remplacé par le dossier ``Missions`` de la clé.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Optional

PORTABLE_FILE = "portable.ini"
MISSIONS_DIR = "Missions"
ENV_PORTABLE = "HACKRF_SPECTRA_PORTABLE"


def program_dir() -> Path:
    """Dossier du programme : celui de l'exécutable livré, sinon celui du paquet."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def portable_dir() -> Optional[Path]:
    """Dossier du programme en mode portable, ou None en installation normale."""
    env = os.environ.get(ENV_PORTABLE)
    if env:
        return Path(env)
    d = program_dir()
    return d if (d / PORTABLE_FILE).is_file() else None


def is_portable() -> bool:
    return portable_dir() is not None


def settings_path() -> Optional[Path]:
    d = portable_dir()
    return d / PORTABLE_FILE if d is not None else None


def missions_dir() -> Path:
    """Dossier proposé par défaut pour les missions.

    Portable : ``<clé>/Missions`` (créé au besoin). Sinon : le dossier personnel.
    """
    d = portable_dir()
    if d is None:
        return Path.home()
    target = d.parent / MISSIONS_DIR
    try:
        target.mkdir(exist_ok=True)
    except OSError:
        return d.parent
    return target


def start_dir(remembered: str) -> str:
    """Dossier de départ d'une boîte de dialogue : le dossier retenu s'il existe encore."""
    if remembered and Path(remembered).is_dir():
        return remembered
    return str(missions_dir())


def make_settings():
    """QSettings du logiciel : fichier ``portable.ini`` en mode portable."""
    from PySide6 import QtCore

    path = settings_path()
    if path is not None:
        return QtCore.QSettings(str(path), QtCore.QSettings.Format.IniFormat)
    return QtCore.QSettings("hackrf-spectra", "hackrf-spectra")
