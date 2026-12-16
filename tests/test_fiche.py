"""La fiche de déroulé OSE embarquée doit suivre le logiciel à chaque version."""

import hashlib
import os
import re
from pathlib import Path

import pytest

from hackrf_spectra import __version__
from hackrf_spectra.fiche import FICHE_NAME, fiche_path

ROOT = Path(__file__).resolve().parents[1]
MD = ROOT / "docs" / "fiche-deroule-ose.md"
PDF = ROOT / "docs" / FICHE_NAME
REGEN = "Régénérez le PDF : python tools/make_fiche_pdf.py"


def test_header_cites_current_version():
    header = MD.read_text(encoding="utf-8").splitlines()[2]
    assert f"pour HackRF Spectra v{__version__} " in header, (
        f"L'en-tête de la fiche doit citer la version {__version__} du logiciel "
        "(et son numéro de version de fiche doit être augmenté). " + REGEN)


def test_pdf_matches_markdown():
    pypdf = pytest.importorskip("pypdf")
    reader = pypdf.PdfReader(str(PDF))
    creator = str(reader.metadata.get("/Creator", ""))
    digest = hashlib.sha256(MD.read_bytes().replace(b"\r\n", b"\n")).hexdigest()  # CRLF sous Windows
    assert creator.endswith(digest), "Le PDF ne correspond pas au Markdown de la fiche. " + REGEN
    first = reader.pages[0].extract_text()
    assert f"v{__version__}" in first


def test_pdf_is_packaged():
    toml = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert "[tool.hatch.build.targets.wheel.force-include]" in toml
    assert f'"docs/{FICHE_NAME}" = "hackrf_spectra/docs/{FICHE_NAME}"' in toml
    assert fiche_path() is not None and fiche_path().read_bytes()[:5] == b"%PDF-"


def test_help_menu_opens_fiche(tmp_path, monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    QtWidgets = pytest.importorskip("PySide6.QtWidgets")
    from PySide6 import QtCore, QtGui

    from hackrf_spectra.ui.main_window import MainWindow

    QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    opened = []
    monkeypatch.setattr(QtGui.QDesktopServices, "openUrl", lambda url: opened.append(url) or True)
    settings = QtCore.QSettings(str(tmp_path / "t.ini"), QtCore.QSettings.IniFormat)
    w = MainWindow(settings=settings)
    try:
        assert [a.text() for a in w.menuBar().actions()][-1] == "Aide"
        w.fiche_action.trigger()
        assert len(opened) == 1
        assert Path(opened[0].toLocalFile()).name == FICHE_NAME
    finally:
        w.close()


def test_version_numbers_agree():
    toml = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert re.search(rf'^version = "{re.escape(__version__)}"', toml, re.M)
