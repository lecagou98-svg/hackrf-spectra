"""Régénère docs/regions.md à partir des plans de bandes du logiciel (``dsp/region_data.py``).

    python tools/make_regions_doc.py

Le texte (usage, sources, limites) est ici ; les tableaux viennent des données, pour que la
documentation ne puisse pas s'en écarter (vérifié par tests/test_regions.py).
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from hackrf_spectra.dsp.regions import REGIONS  # noqa: E402

OUTPUT = ROOT / "docs" / "regions.md"

INTRO = """# Plans de bandes par région

Relevé de décembre 2026. Plans **indicatifs** : ils servent à nommer un signal et à choisir les
fenêtres à balayer. Avant de citer une attribution dans un rapport, vérifiez-la auprès du
régulateur du pays.

## Choisir la région

Menu **Région** du logiciel. Le choix est gardé d'une session à l'autre et affiché en bas de la fenêtre.
Il change :

- le nom de bande de chaque signal et la colonne « Ressemble à » ;
- les préréglages et les trois plans automatiques (base T6, complément 4G/5G, voies montantes),
  aussi en surveillance automatique ;
- les bandes où une émission déclenche l'alerte « téléphone en émission » d'une pièce déclarée sans
  téléphone ;
- les bandes du test d'antennes et du test de bruit du PC.

Il ne change ni la réception, ni les niveaux, ni la comparaison à une référence.

La région est enregistrée dans la mission. Une mission créée avant la version 0.26 est considérée
comme française. Si la mission ouverte et le logiciel ne sont pas sur la même région, le panneau
Mission le signale. La région ne peut pas être changée pendant un relevé, une surveillance ou une
émission.

## Émission radio : France seulement

Les bandes libres, puissances et durées du menu « Stimulation » viennent des décisions de l'Arcep.
Dans toute autre région, **Europe comprise**, le logiciel refuse d'émettre avec le HackRF, le
Flipper et la balise M5StickC / ESP32. Les sons (stimulation acoustique, séquence) restent
disponibles. Le logiciel ne sait pas où il se trouve : à l'étranger, c'est à vous de choisir la
région, et le blocage n'existe que si vous l'avez fait.

## Pièges en passant d'une région à l'autre

| Fréquence | France | États-Unis | Japon | Chine | Corée du Sud |
| --- | --- | --- | --- | --- | --- |
| 868 MHz | objets connectés | relais mobiles | relais mobiles | clés, portails | rien de listé |
| 902–928 MHz | téléphones, puis relais | objets connectés | téléphones, puis objets connectés | téléphones, puis RFID | téléphones, objets, micros |
| 1880–1900 MHz | DECT | téléphones mobiles | DECT japonais | 4G/5G | rien de listé |
| 1920–1930 MHz | téléphones mobiles | DECT américain | téléphones mobiles | téléphones mobiles | téléphones mobiles |
| Clés, portails | 433 MHz | 315 et 433 MHz | 315 et 433 MHz | 315, 430 et 433 MHz | 424, 433 et 447 MHz |
"""

SOURCES = """## Sources

Consultées en décembre 2026.

**Europe (CEPT)**

- ERC/REC 70-03, appareils à courte portée, édition de février 2025 : <https://docdb.cept.org/download/4635>
- Bandes mobiles : bandes 3GPP B1, B3, B7, B8, B20, B28 (celles du plan français).

**États-Unis**

- 47 CFR 27.5, bandes 600, 700, AWS, WCS, 2,5, 3,45 et 3,7 GHz :
  <https://www.ecfr.gov/current/title-47/chapter-I/subchapter-B/part-27/subpart-A/section-27.5>
- 47 CFR 90.531, sécurité publique 700 MHz : <https://www.law.cornell.edu/cfr/text/47/90.531>
- FCC, service cellulaire 824–849 / 869–894 MHz :
  <https://www.fcc.gov/wireless/bureau-divisions/mobility-division/cellular-service>
- FCC, micros sans fil : <https://www.fcc.gov/sites/default/files/operation_of_wireless_microphones.pdf>
- FCC, talkies FRS : <https://www.fcc.gov/general/family-radio-service-frs>
- 47 CFR 15.231 (télécommandes) et 15.407 (Wi-Fi 5 et 6 GHz) :
  <https://www.law.cornell.edu/cfr/text/47/15.231>, <https://www.law.cornell.edu/cfr/text/47/15.407>
- Bloc H, 1915–1920 MHz réservé aux mobiles :
  <https://www.govinfo.gov/content/pkg/FR-2013-08-16/html/2013-19779.htm>
- UIT-R SM.2153-10 (juin 2026), règles FCC partie 15 et règles chinoises :
  <https://www.itu.int/dms_pub/itu-r/opb/rep/R-REP-SM.2153-10-2026-PDF-E.pdf>
- Sens montant / descendant des bandes : 3GPP TS 38.101-1, tableau 5.2-1 :
  <https://itecspec.com/spec/3gpp-38-101-1-5-2-operating-bands>

**Japon**

- Ministère des Affaires intérieures et des Communications (MIC), blocs par opérateur :
  <https://www.soumu.go.jp/main_content/000720962.pdf>
- MIC, attribution 700 MHz à Rakuten (octobre 2023) : <https://www.soumu.go.jp/menu_news/s-news/01kiban14_02000621.html>
- MIC, appareils faible puissance, micros et téléphones sans fil : <https://www.soumu.go.jp/main_content/000959596.pdf>
- Bandes 315 et 920 MHz (ARIB STD-T93, T108) : <https://www.cdt21.com/japan2/>
- Ouverture de 433,05–434,79 MHz le 24 juillet 2026 :
  <https://www.gmalabs.com/post/japan-433-mhz-tpms-keyless-entry-band-expansion-mic-2026>

**Chine continentale**

- Appareils faible puissance : UIT-R SM.2153-10, ci-dessus.
- Talkies, avis n° 1 de 2025 :
  <https://www.beijing.gov.cn/zhengce/zhengcefagui/qtwj/202505/W020250508533710250422.pdf>
- Wi-Fi, avis MIIT n° 129 de 2021 :
  <https://incompliancemag.com/chinas-latest-regulation-on-2-4-ghz-and-5-ghz-equipment/>
- RFID, avis MIIT n° 76 de 2024 :
  <https://www.tuvsud.com/en/knowledge-hub/technical-updates/consumer-products-and-retail-essentials/china-announcement-no-76-2024-of-radio-management-regulations-for-900-mhz-frequency>
- Blocs mobiles par opérateur : **compilation non officielle** citant le MIIT :
  <https://gitcode.csdn.net/6aa0d6a91a35784c842059cf.html>

**Corée du Sud**

- Appareils utilisables sans déclaration : <https://www.law.go.kr/LSW/flDownload.do?flSeq=161548805>
- Blocs mobiles par opérateur : **compilation du forum IAFI** pour l'Asie-Pacifique :
  <https://iafi.in/system/static/uploads/pdf/IAFI-OPERATOR-FREQ-AWG-33.pdf>
- Réseau de secours 718–728 / 773–783 MHz : <https://arxiv.org/html/1809.09617v1>
- Talkies : notice Motorola T82 coréenne :
  <https://aem-cloud-prod-cdn.motorolasolutions.com/content/dam/msi/docs/ko_kr/T82_T82_Extreme_manuals.pdf>

**Singapour**

- IMDA, spécification des appareils à courte portée (édition de 2013) :
  <https://imda.gov.sg/-/media/imda/files/regulation-licensing-and-consultations/ict-standards/telecommunication-standards/radio-comms/tssrd.pdf>
- IMDA, manuel de gestion du spectre (juin 2022) :
  <https://www.imda.gov.sg/assets/8a86155c-71af-42fe-93cf-95adf12a90c7.pdf>
- Décision de 2016 (700, 900, 2300 et 2500 MHz) :
  <https://www.imda.gov.sg/-/media/imda/files/inner/pcdg/consultations/20150707_secondpublicconsultation/decision.pdf>
- Décision 5G, bande 3450–3650 MHz :
  <https://www.imda.gov.sg/-/media/imda/files/regulation-licensing-and-consultations/consultations/consultation-papers/second-public-consultation-on-5g-mobile-services-and-networks/5g-second-consultation-decision.pdf>
- 1800, 2100 et 2600 MHz : compilation IAFI, ci-dessus.

## Points non confirmés par un texte officiel

- **États-Unis :** les limites exactes des bandes professionnelles VHF et UHF (150–174, 450–470, 806–817 /
  851–862 MHz) et de la radio FM sont les valeurs usuelles, non relues dans le règlement. 315 MHz est un
  usage courant, pas une bande réservée. Le sens d'émission de 1995–2020 MHz reste à vérifier.
- **Chine :** les blocs mobiles viennent d'une compilation, qui se contredit pour China Telecom à
  3,4–3,6 GHz ; la limite haute de la télévision (702 MHz) est la valeur usuelle.
- **Corée du Sud :** radio FM et T-DMB aux valeurs usuelles. Les licences mobiles de la compilation
  arrivaient à échéance en 2026 et ont été réattribuées depuis.
- **Japon :** la limite basse de 715 MHz est déduite du bloc de relais 770–773 MHz de Rakuten. Les
  bandes de radio professionnelle ne sont pas listées, et 4900–5000 MHz non plus.
- **Singapour :** le texte sur les appareils à courte portée date de 2013. Le Wi-Fi 6 GHz n'est pas listé.
- **Tous pays :** les plans n'ont pas été essayés sur place avec le HackRF.
- **Pays absents :** Inde, Hong Kong, Taïwan, Thaïlande, Émirats, Canada, etc. Ne prenez pas le plan
  d'un pays voisin pour eux.
"""


def _mhz(x: float) -> str:
    return f"{x:.4f}".rstrip("0").rstrip(".").replace(".", ",")


def region_text(r) -> str:
    out = [f"## {r.name}", "", r.note, "", "| Plage (MHz) | Bande | Ce qu'on y trouve |", "| --- | --- | --- |"]
    for b in sorted(r.bands, key=lambda b: (b.low_mhz, b.high_mhz)):
        out.append(f"| {_mhz(b.low_mhz)}–{_mhz(b.high_mhz)} | {b.name} | {b.note or '—'} |")
    out += ["", "**Voies montantes** (seuls les téléphones et modules émettent) : "
            + ", ".join(f"{_mhz(u.low_mhz)}–{_mhz(u.high_mhz)}" for u in r.uplinks) + " MHz.", ""]
    for p in r.scan_plans:
        groups: list[list] = []
        for w in p.windows:
            if groups and groups[-1][0] == w.band:
                groups[-1][2] = w.high_mhz
            else:
                groups.append([w.band, w.low_mhz, w.high_mhz])
        out += [f"**Plan « {p.name} »** : " + " ; ".join(f"{n} {lo}–{hi}" for n, lo, hi in groups) + " MHz.", ""]
    return "\n".join(out)


def render() -> str:
    return "\n".join([INTRO] + [region_text(r) for r in REGIONS.values()] + [SOURCES])


if __name__ == "__main__":
    OUTPUT.write_text(render(), encoding="utf-8", newline="\n")
    print(f"{OUTPUT} : {len(REGIONS)} régions")
