"""Régénère le PDF de la fiche de déroulé OSE à partir de sa source Markdown.

À lancer après chaque modification de ``docs/fiche-deroule-ose.md`` (et donc à chaque
version du logiciel, puisque l'en-tête de la fiche cite la version) :

    python tools/make_fiche_pdf.py

Un autre document s'imprime de la même façon : ``python tools/make_fiche_pdf.py SOURCE.md SORTIE.pdf``.

Seul PySide6, déjà nécessaire au logiciel, est utilisé : la commande marche aussi sous
Windows dans « radioconda Prompt ». Le PDF porte dans ses métadonnées (champ « Creator »)
l'empreinte SHA-256 du Markdown dont il est issu : les tests vérifient que le PDF livré
correspond bien au Markdown du dépôt, et que l'en-tête cite la version du logiciel.
Le PDF est ensuite embarqué dans le paquet et s'ouvre par le menu « Aide » du logiciel.
"""

from __future__ import annotations

import hashlib
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "docs" / "fiche-deroule-ose.md"
OUTPUT = ROOT / "docs" / "fiche-deroule-ose.pdf"
CREATOR_PREFIX = "hackrf-spectra tools/make_fiche_pdf.py, source sha256 "

# Feuille de style appliquée au HTML que Qt produit à partir du Markdown.
CSS = """
body { font-family: 'DejaVu Sans', 'Segoe UI', Arial, sans-serif; font-size: 9.5pt; }
h1 { font-size: 17pt; }
h2 { font-size: 13pt; margin-top: 14px; }
h3 { font-size: 11pt; margin-top: 10px; }
code, pre { font-family: 'DejaVu Sans Mono', Consolas, 'Courier New', monospace; font-size: 8.5pt; }
pre { background-color: #f2f2f2; }
th { background-color: #e8e8e8; }
"""


def source_digest(path: Path = SOURCE) -> str:
    """SHA-256 du Markdown, fins de ligne ramenées à LF (git sous Windows les passe en CRLF)."""
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def software_version() -> str:
    text = (ROOT / "src" / "hackrf_spectra" / "__init__.py").read_text(encoding="utf-8")
    match = re.search(r'__version__\s*=\s*"([^"]+)"', text)
    if match is None:
        raise SystemExit("Version du logiciel introuvable dans src/hackrf_spectra/__init__.py")
    return match.group(1)


def build(source: Path = SOURCE, output: Path = OUTPUT) -> int:
    """Écrit le PDF et renvoie son nombre de pages."""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6 import QtCore, QtGui, QtWidgets

    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])  # noqa: F841 (polices)
    markdown = source.read_text(encoding="utf-8")
    title = markdown.splitlines()[0].lstrip("# ").strip()
    version = software_version()
    footer_title = "Fiche de déroulé OSE" if source == SOURCE else title

    tmp = QtGui.QTextDocument()
    tmp.setMarkdown(markdown)
    html = tmp.toHtml()
    doc = QtGui.QTextDocument()
    doc.setDefaultStyleSheet(CSS)
    doc.setHtml(html)
    doc.setDocumentMargin(0)

    writer = QtGui.QPdfWriter(str(output))
    writer.setPageSize(QtGui.QPageSize(QtGui.QPageSize.A4))
    writer.setPageMargins(QtCore.QMarginsF(16, 14, 16, 16), QtGui.QPageLayout.Millimeter)
    writer.setResolution(300)
    writer.setTitle(title)
    writer.setCreator(CREATOR_PREFIX + source_digest(source))

    painter = QtGui.QPainter(writer)
    try:
        rect = writer.pageLayout().paintRectPixels(writer.resolution())
        footer_h = int(writer.resolution() * 0.30)
        body_h = rect.height() - footer_h
        # Mise en page à la largeur de la zone imprimable, en pixels de l'imprimante.
        doc.documentLayout().setPaintDevice(writer)
        doc.setPageSize(QtCore.QSizeF(rect.width(), body_h))
        pages = doc.pageCount()
        footer_font = QtGui.QFont("DejaVu Sans", 7)
        for index in range(pages):
            if index:
                writer.newPage()
            painter.save()
            painter.translate(0, -index * body_h)
            clip = QtCore.QRectF(0, index * body_h, rect.width(), body_h)
            ctx = QtGui.QAbstractTextDocumentLayout.PaintContext()
            ctx.clip = clip
            painter.setClipRect(clip)
            doc.documentLayout().draw(painter, ctx)
            painter.restore()
            painter.setFont(footer_font)
            painter.setPen(QtGui.QColor("#666666"))
            painter.drawText(QtCore.QRectF(0, body_h, rect.width(), footer_h),
                             QtCore.Qt.AlignHCenter | QtCore.Qt.AlignBottom,
                             f"{footer_title}, HackRF Spectra v{version} · page {index + 1}/{pages}")
    finally:
        painter.end()
    return pages


def main(argv: list[str]) -> int:
    source = Path(argv[1]) if len(argv) > 1 else SOURCE
    output = Path(argv[2]) if len(argv) > 2 else OUTPUT
    pages = build(source, output)
    print(f"{output} : {pages} pages")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
