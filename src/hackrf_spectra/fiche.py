"""Fiche de déroulé OSE livrée avec le logiciel (PDF, consultable hors ligne).

Le PDF est copié dans le paquet à l'installation (``hackrf_spectra/docs/``, voir
``pyproject.toml``). Lancé depuis le dépôt sans installation, le logiciel prend celui
du dossier ``docs/`` du dépôt.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Optional

FICHE_NAME = "fiche-deroule-ose.pdf"


def candidates() -> list[Path]:
    here = Path(__file__).resolve().parent
    paths = [here / "docs" / FICHE_NAME]
    bundle = getattr(sys, "_MEIPASS", None)  # version portable (exécutable autonome)
    if bundle:
        paths.append(Path(bundle) / "hackrf_spectra" / "docs" / FICHE_NAME)
    paths.append(here.parents[1] / "docs" / FICHE_NAME)  # dépôt, sans installation
    return paths


def fiche_path() -> Optional[Path]:
    """Chemin du PDF de la fiche, ou None s'il est introuvable."""
    for path in candidates():
        if path.is_file():
            return path
    return None
