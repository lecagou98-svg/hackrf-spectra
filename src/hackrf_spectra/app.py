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
    args = parser.parse_args(argv)

    from PySide6 import QtWidgets

    from .ui.main_window import SOURCE_SIMULATED, MainWindow

    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv[:1])
    app.setApplicationName("HackRF Spectra")
    window = MainWindow()
    if args.simulation:
        window.source_box.setCurrentText(SOURCE_SIMULATED)
        window.start_button.setChecked(True)
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
