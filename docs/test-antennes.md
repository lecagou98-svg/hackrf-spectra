# Test d'antennes : quelles bandes chaque antenne reçoit

Menu « Matériel > Test d'antennes (bandes couvertes)… » (fenêtre non modale). Procédure de
terrain : fiche OSE, section 13.4. Code : `src/hackrf_spectra/dsp/antenna_test.py`,
`src/hackrf_spectra/ui/antenna_test_window.py`.

## Pourquoi cette méthode

Mesurer l'adaptation d'une antenne (ROS, S11) demande un pont de mesure et une source de bruit
large bande qui fait rayonner l'antenne sur toute la plage, donc hors des bandes libres : exclu.
Le test se fait donc **en réception seule**, sur des émetteurs qui sont là en permanence :

| Bande | MHz | Émetteurs |
|---|---|---|
| Radio FM | 87,5–108 | radiodiffusion |
| DAB+ (bande III) | 174–240 | radio numérique |
| TNT | 470–694 | télévision |
| LTE 700 / 800 descendant | 758–788 / 791–821 | relais |
| GSM 900 descendant | 925–960 | relais |
| 1800 descendant | 1805–1880 | relais |
| DECT | 1880–1900 | bases DECT des bâtiments |
| 2100 descendant | 2110–2170 | relais |
| ISM 2,4 GHz | 2400–2483,5 | Wi-Fi, Bluetooth |
| LTE 2600 descendant | 2620–2690 | relais |
| 5G 3,5 GHz | 3400–3800 | relais |
| Wi-Fi 5 GHz bas / haut | 5150–5350 / 5470–5725 | box, points d'accès |

Les voies montantes et l'ISM 433/868 n'émettent que par moments : elles ne servent pas à juger
une antenne. Limites de bandes : plan de bandes du logiciel (`dsp/bandplan.py`, bandes 3GPP
utilisées en France, indicatives).

## Calcul

- Chaque mesure : balayage maintenu (maximum et moyenne) pendant la durée choisie (30 s par
  défaut), avec les gains du moment. La mesure est abandonnée si les gains ou la plage changent.
- Niveau d'une bande : 90e centile du maximum maintenu dans la bande. Bruit : 20e centile de la
  bande ou des 50 MHz autour (le plus bas des deux, car la bande FM est pleine en ville).
- **Témoin** « Sans antenne » : ce que le HackRF capte déjà nu. Apport = niveau − niveau témoin.
- Verdict par bande, relatif aux antennes mesurées ensemble :
  - aucune antenne à 6 dB au-dessus du bruit : « Pas d'émetteur ambiant » (aucune conclusion) ;
  - apport < 3 dB sur le témoin : « Aucun apport » ;
  - ≥ 10 dB au-dessus du bruit et à moins de 6 dB de la meilleure : « Bonne » ;
  - ≥ 6 dB au-dessus du bruit et à moins de 15 dB de la meilleure : « Moyenne » ;
  - sinon « Faible ».
- Profils d'antenne : gain relatif à la référence = médiane des écarts sur les cases à 10 dB
  au-dessus du bruit avec la référence, si l'autre antenne voit aussi les émetteurs (sinon
  l'écart ne serait qu'une borne). Ajouté au profil de la référence s'il existe.

## Fichiers

« Exporter (CSV + image) » écrit dans `tests-antennes/` de la mission ouverte (sinon dans le
dossier choisi) : `test-antennes_<date>.csv` (une ligne par bande et par antenne, gains de chaque
mesure en tête), une courbe CSV par antenne (fréquence, maximum, moyenne) et l'image de la fenêtre.

## Précision et pièges

- Quelques dB : émetteurs qui varient, réflexions, position de l'antenne. Ne bougez ni le HackRF
  ni le câble entre deux mesures ; gardez l'antenne dans la même orientation.
- Ampli coupé conseillé : avec l'ampli, la FM et les relais proches peuvent saturer, ce qui
  écrase les écarts.
- Une bande grise reste inconnue. Pour une bande libre, un appareil à vous peut servir de
  source (signal de test, section 9.7 de la fiche).
