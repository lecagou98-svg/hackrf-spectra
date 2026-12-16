"""Point d'entrée de l'application."""

from __future__ import annotations

import argparse
import sys

from . import __version__


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="hackrf-spectra", description="Analyseur de spectre pour HackRF One")
    parser.add_argument("--simulation", action="store_true",
                        help="démarrer sur la source simulée (aucun HackRF nécessaire)")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument("--diagnostic", nargs="?", const="", metavar="FICHIER",
                        help="vérifier l'installation (bibliothèques, libhackrf, HackRF, son, ports série) "
                             "et écrire le rapport dans FICHIER (sinon à l'écran)")
    parser.add_argument("--sans-materiel", action="store_true",
                        help="avec --diagnostic : ne pas chercher de HackRF branché")
    # Essai de l'exécutable construit : source simulée quelques secondes, puis sortie.
    parser.add_argument("--auto-test", type=float, default=0.0, metavar="SECONDES", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)

    if args.diagnostic is not None:
        from . import diagnostic

        return diagnostic.run(args.diagnostic or None, with_device=not args.sans_materiel)

    from PySide6 import QtWidgets

    from .ui.main_window import SOURCE_SIMULATED, MainWindow

    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv[:1])
    app.setApplicationName("HackRF Spectra")
    window = MainWindow()
    if args.simulation or args.auto_test:
        window.source_box.setCurrentText(SOURCE_SIMULATED)
        window.start_button.setChecked(True)
    window.show()
    if args.auto_test:
        return _auto_test(app, window, args.auto_test)
    return app.exec()


def _auto_test(app, window, seconds: float) -> int:
    """Fait tourner la fenêtre sur la source simulée ; code 0 si des images ont été tracées
    et qu'aucune exception n'est remontée (Qt les avale sinon dans les slots)."""
    from PySide6 import QtCore

    errors: list[str] = []
    previous = sys.excepthook

    def hook(exc_type, exc, tb):
        errors.append(f"{exc_type.__name__}: {exc}")
        previous(exc_type, exc, tb)

    sys.excepthook = hook
    drawn = []
    QtCore.QTimer.singleShot(int(seconds * 1000) - 200, lambda: drawn.append(window.fps))
    QtCore.QTimer.singleShot(int(seconds * 1000), window.close)
    QtCore.QTimer.singleShot(int(seconds * 1000) + 300, app.quit)
    app.exec()
    sys.excepthook = previous
    ok = not errors and bool(drawn) and drawn[0] > 0
    message = f"auto-test : {'OK' if ok else 'ÉCHEC'}, {drawn[0] if drawn else 0:.1f} images/s, erreurs : {errors}"
    if sys.stdout is not None:
        print(message)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
