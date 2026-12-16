"""Point d'entrée de l'exécutable autonome (PyInstaller)."""

import os
import sys

if __name__ == "__main__":
    # Exécutable sans console (Windows) : pas de sortie standard. Le diagnostic écrit
    # alors son rapport dans un fichier ; le reste du logiciel écrit dans le vide.
    no_console = sys.stdout is None
    if no_console:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
        sys.stderr = sys.stdout
    from hackrf_spectra import diagnostic
    from hackrf_spectra.app import main

    diagnostic.NO_CONSOLE = no_console
    raise SystemExit(main())
