"""Produit docs/fiche-deroule-ose.pdf à partir du Markdown (Chromium via Playwright).

Usage : python tools/make_fiche_pdf.py docs/fiche-deroule-ose.md docs/fiche-deroule-ose.pdf 0.10.0
Dépendances (développement seulement) : pip install markdown playwright
Variable CHROMIUM_PATH : chemin d'un Chromium déjà installé, si besoin.
"""
import os
import sys, markdown
from playwright.sync_api import sync_playwright
src, out, version = sys.argv[1], sys.argv[2], sys.argv[3]
body = markdown.markdown(open(src, encoding="utf-8").read(), extensions=["tables", "sane_lists", "fenced_code"])
body = body.replace("<li>[ ]", "<li>☐").replace("<li><p>[ ]", "<li><p>☐")
css = """
body{font-family:'DejaVu Sans',sans-serif;font-size:9.5pt;line-height:1.45;color:#111}
h1{font-size:18pt;margin:0 0 8pt}
h2{font-size:13pt;border-bottom:1.5px solid #333;padding-bottom:3pt;margin-top:16pt}
h3{font-size:11pt;margin-top:12pt}
h4{font-size:9.5pt;margin-top:10pt}
table{border-collapse:collapse;width:100%;margin:6pt 0;font-size:8.5pt;page-break-inside:auto}
th,td{border:1px solid #bbb;padding:3pt 5pt;text-align:left;vertical-align:top}
th{background:#e6e6e6}
tr{page-break-inside:avoid}
code{font-family:'DejaVu Sans Mono',monospace;font-size:8pt;background:#f0f0f0;padding:0 2pt}
pre{background:#f4f4f4;border:1px solid #ddd;padding:5pt;white-space:pre-wrap;font-size:8pt}
pre code{background:none;padding:0}
hr{border:none;margin:4pt 0}
h2,h3,h4{page-break-after:avoid}
"""
html = f"<!DOCTYPE html><html lang='fr'><head><meta charset='utf-8'><style>{css}</style></head><body>{body}</body></html>"
foot = (f"<div style='font-family:DejaVu Sans;font-size:7pt;color:#777;width:100%;text-align:center'>"
        f"Fiche de déroulé OSE, HackRF Spectra v{version} · page <span class='pageNumber'></span>/<span class='totalPages'></span></div>")
with sync_playwright() as p:
    b = p.chromium.launch(executable_path=os.environ.get("CHROMIUM_PATH") or None); pg = b.new_page(); pg.set_content(html)
    pg.pdf(path=out, format="A4", margin={"top":"16mm","bottom":"16mm","left":"15mm","right":"15mm"},
           display_header_footer=True, header_template="<div></div>", footer_template=foot, print_background=True)
    b.close()
