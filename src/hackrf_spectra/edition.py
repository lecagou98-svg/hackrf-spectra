"""Édition du logiciel : complète (avec l'échange Intelliris) ou « autonome ».

L'édition autonome sert aux missions faites en sous-traitance pour un confrère :
aucune mention d'Intelliris dans le logiciel ni dans les fichiers exportés, pas de
création de mission depuis une fiche Intelliris ; l'export produit un dossier
``export-resultats_…`` (PNG, CSV, synthèse, manifeste avec empreintes SHA-256) à
remettre au confrère.

L'édition est fixée à la construction : le script ``packaging/construire.py`` écrit
le fichier ``edition.txt`` dans le paquet. La variable ``HACKRF_SPECTRA_EDITION``
l'emporte (essais, développement).
"""

from __future__ import annotations

import os
from importlib import resources

COMPLETE = "complete"
AUTONOME = "autonome"
EDITIONS = (COMPLETE, AUTONOME)
ENV_EDITION = "HACKRF_SPECTRA_EDITION"
EDITION_FILE = "edition.txt"


def current() -> str:
    value = os.environ.get(ENV_EDITION, "").strip().lower()
    if not value:
        try:
            value = resources.files(__package__).joinpath(EDITION_FILE).read_text(encoding="utf-8").strip().lower()
        except (FileNotFoundError, OSError):
            value = COMPLETE
    return value if value in EDITIONS else COMPLETE


def with_intelliris() -> bool:
    """Vrai si l'échange avec Intelliris (fiche de mission, paquet) est proposé."""
    return current() == COMPLETE


def label() -> str:
    return "édition complète" if with_intelliris() else "édition autonome (sous-traitance)"
