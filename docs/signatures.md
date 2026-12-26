# Bibliothèque de signatures (« Ressemble à »)

En mode balayage, la colonne **« Ressemble à (indicatif) »** de la liste des signaux
indique la signature connue la plus proche, avec une confiance. L'infobulle de la case
donne toutes les signatures compatibles, ce qui a pesé dans le score, le point à
vérifier en OSE et la source. Dans un relevé de mission, la meilleure ressemblance est
ajoutée au commentaire du signal (repris par Intelliris).

La bibliothèque suit la région choisie dans le menu « Région ». Ce document décrit celle de la
France ; pour les autres régions, voir [regions.md](regions.md).

## Ce que la ressemblance ne fait pas

- Elle **ne classe jamais un signal comme légitime** et ne change ni la couleur, ni la
  colonne « Comparaison », ni la liste blanche. Un micro espion peut utiliser le DECT,
  le Wi-Fi, le Bluetooth ou le GSM comme un appareil du commerce : « ressemble à DECT »
  veut dire « il faut identifier la base DECT », pas « c'est normal ».
- Elle ne démodule rien : elle se fonde sur la bande, la largeur mesurée et l'activité.
  Pour confirmer, écouter le signal en zoom (double-clic) ou croiser avec le Pineapple,
  le Flipper ou le M5StickC.

## Calcul de la confiance

| Critère | Effet sur le score (0 à 1) |
| --- | --- |
| Fréquence dans une plage de la signature | 0,40 (obligatoire) |
| Largeur mesurée compatible (de la moitié du minimum à 1,5 fois le maximum, ± 2 cases) | + 0,35 |
| Largeur attendue plus fine que 2 cases (non vérifiable à cette résolution) | + 0,10 |
| Largeur incompatible | − 0,25 |
| Activité conforme (continu si présent ≥ 80 % des images, salves si < 50 %) | + 0,25 |
| Activité contraire | − 0,30 |
| Signature sans activité caractéristique | + 0,10 |

L'activité n'est jugée qu'après 10 images. Confiance **forte** à partir de 0,85,
**moyenne** à partir de 0,55, sinon **faible**. Pour départager 2G (200 kHz) et 4G
(1,4 à 20 MHz), choisir une largeur de case de 100 kHz ou moins.

## Signatures

| Signature | Plages (MHz) | Largeur typique | Activité | À vérifier | Source des plages |
| --- | --- | --- | --- | --- | --- |
| Appareil courte portée 27 / 40 MHz (babyphone analogique, jouet) | 26,957–27,283, 40,66–40,7 | 3 kHz – 25 kHz | indifférent | Babyphones analogiques anciens et micros bon marché : un émetteur continu ici est à localiser. | ANFR AFP 2023 |
| Radio FM ou micro-émetteur FM | 87,5–108 | 100 kHz – 300 kHz | continu | Une station FM et un micro-émetteur FM se ressemblent : comparer aux stations locales (Cartoradio) et chercher un niveau anormalement fort dans la pièce. | Plan FM radiodiffusion 87,5–108 MHz |
| Télérelève 169 MHz (compteurs eau / gaz) | 169,4–169,475 | 5 kHz – 30 kHz | salves | Salves brèves et rares de compteurs ; un émetteur continu ici n'est pas un compteur. | ANFR AFP 2023 |
| Radio numérique DAB+ (bloc 1,5 MHz) | 174–230 | 1,3 MHz – 1,75 MHz | continu | Émetteur de radiodiffusion distant, niveau stable. | TNRBF ANFR, ETSI EN 300 401 |
| Micro sans fil professionnel (VHF) | 174–223 | 50 kHz – 250 kHz | continu | Micro sans fil ou retour de scène : rarement justifié dans un bureau ou une maison. | Arcep, PMSE |
| Radio professionnelle TETRA / INPT | 380–400 | 15 kHz – 35 kHz | salves | Réseaux de sécurité (police, secours) : salves intermittentes, souvent faibles en intérieur ; un émetteur fort et proche est à identifier. | TNRBF ANFR, ETSI EN 300 392 |
| Télécommande ou capteur 433 MHz | 433,05–434,79 | 5 kHz – 300 kHz | salves | Télécommandes, stations météo, alarmes. Un 433 MHz CONTINU évoque un micro-émetteur bon marché. | ANFR AFP 2023 |
| Émetteur continu 433 MHz (micro-émetteur possible) | 433,05–434,79 | 5 kHz – 300 kHz | continu | Les capteurs 433 MHz émettent par salves : une porteuse continue est à localiser. | ANFR AFP 2023 |
| Talkie-walkie PMR446 | 446–446,2 | 5 kHz – 16 kHz | indifférent | Talkies grand public ; aussi utilisé par des babyphones et des micros d'écoute. | CEPT ECC/DEC(15)05 |
| TNT (multiplex 8 MHz) | 470–694 | 6 MHz – 8,5 MHz | continu | Émetteur de télévision distant, niveau stable. | TNRBF ANFR |
| Micro sans fil ou retour audio (UHF) | 470–694, 823–832, 1785–1805 | 50 kHz – 250 kHz | continu | Micros sans fil utilisables sans autorisation : un émetteur étroit et continu dans une salle de réunion doit correspondre à un équipement identifié. | Arcep, PMSE |
| Audio sans fil 863–865 MHz (casque, babyphone) | 863–865 | 50 kHz – 300 kHz | continu | Casques et babyphones ; également utilisé par des micros d'écoute du commerce. | ANFR AFP 2023 |
| Objet connecté 868 MHz (LoRa, Sigfox, alarme, domotique) | 863–870 | 0,1 kHz – 300 kHz | salves | Capteurs et alarmes. Un traceur peut aussi utiliser LoRa ou Sigfox. | ANFR AFP 2023 |
| Téléphone ou module 2G (GSM) en émission | 880–915, 1710–1785 | 150 kHz – 300 kHz | salves | Téléphone, balise GSM, micro GSM : salves de 0,58 ms, à localiser si aucun téléphone n'est en cours d'utilisation. | Arcep, ETSI GSM 05.05 |
| Relais 2G (GSM, voie descendante) | 925–960, 1805–1880 | 150 kHz – 300 kHz | continu | Antenne relais extérieure, niveau stable. | Arcep |
| Téléphone ou module 3G/4G/5G en émission (voie montante) | 703–733, 832–862, 880–915, 1710–1785, 1920–1980, 2500–2570 | 150 kHz – 20 MHz | salves | Un terminal émet : téléphone, routeur 4G, balise ou micro 4G. Vérifier qu'il correspond à un appareil présent et identifié. | Arcep, 3GPP TS 36.101 / 38.101 |
| Relais 3G/4G/5G (voie descendante) | 758–788, 791–821, 925–960, 1805–1880, 2110–2170, 2620–2690 | 1,4 MHz – 20 MHz | continu | Antenne relais extérieure, niveau stable dans toute la pièce. | Arcep, 3GPP TS 36.104 |
| 5G 3,5 GHz (TDD) | 3490–3800 | 20 MHz – 100 MHz | indifférent | Relais et terminaux partagent la même bande : un niveau qui croît vers un objet est à vérifier. | Arcep, 3GPP TS 38.101 |
| DECT (téléphone sans fil, babyphone, micro DECT) | 1880–1900 | 800 kHz – 2 MHz | indifférent | Base et combinés DECT ; nombreux babyphones et micros d'écoute DECT : identifier la base. | ERC/DEC(98)22, ETSI EN 300 175 |
| Bluetooth / BLE | 2400–2483,5 | 500 kHz – 2,5 MHz | salves | Sauts de fréquence de 1 ou 2 MHz : balises, écouteurs, traceurs BLE. Croiser avec le M5StickC ou le Pineapple pour identifier l'appareil. | ANFR AFP 2023, Bluetooth Core |
| Porteuse étroite continue 2,4 GHz (micro-émetteur possible) | 2400–2483,5 | 5 kHz – 500 kHz | continu | Bluetooth et Wi-Fi émettent par salves : une porteuse étroite et continue est à localiser. | ANFR AFP 2023 |
| Wi-Fi 2,4 GHz | 2400–2483,5 | 12 MHz – 45 MHz | indifférent | Box, caméras IP, prises connectées : identifier le point d'accès avec le Pineapple. | ANFR AFP 2023, IEEE 802.11 |
| Transmetteur vidéo analogique 2,4 GHz (caméra sans fil) | 2400–2483,5 | 10 MHz – 25 MHz | continu | Porteuse large et CONTINUE : typique des caméras sans fil analogiques, à localiser. | ANFR AFP 2023 |
| Wi-Fi 5 GHz | 5150–5350, 5470–5725 | 15 MHz – 170 MHz | indifférent | Box et caméras Wi-Fi 5 GHz : identifier le point d'accès. | ANFR AFP 2023, IEEE 802.11 |
| Vidéo analogique 5,8 GHz (FPV, caméra sans fil) | 5725–5875 | 10 MHz – 25 MHz | continu | Émetteur vidéo continu : drone FPV ou caméra sans fil, à localiser. | ANFR AFP 2023 |
| Wi-Fi 6E (bas de bande) | 5945–6000 | 15 MHz – 170 MHz | indifférent | Le HackRF s'arrête à 6 GHz : seul le bas de la bande est visible. | ANFR AFP 2023 |

## Sources

- ANFR, *Équipements de faible puissance – Liste des bandes de fréquences utilisables
  en France*, édition AFP 2023 :
  <https://www.anfr.fr/fileadmin/mediatheque/documents/PMR/Table-SRD_FR.pdf>
- Arcep, attributions des fréquences aux opérateurs mobiles en métropole (700, 800,
  900, 1800, 2100, 2600 MHz ; 3490–3800 MHz) :
  <https://www.arcep.fr/fileadmin/reprise/dossiers/frequences/attributions-frequences-operateurs-mobiles-metropole-novembre2020.pdf>
- Arcep, équipements auxiliaires sonores (micros sans fil) utilisables librement :
  174–223, 470–694, 823–832 et 1785–1805 MHz :
  <https://www.arcep.fr/la-regulation/grands-dossiers-reseaux-mobiles/les-frequences-pour-les-professionnels-de-laudiovisuel-et-du-spectacle/les-equipements-auxiliaires-sonores-de-conception-de-programmes-et-de-radiodiffusion.html>
- CEPT ECC/DEC(15)05, PMR446 (446,0–446,2 MHz) : <https://docdb.cept.org/document/448>
- DECT 1880–1900 MHz : ERC/DEC(98)22, ETSI EN 300 175.
- Largeurs et comportements : normes 3GPP (TS 36.101, 38.101), ETSI (GSM, DECT,
  TETRA), IEEE 802.11 et Bluetooth Core. Ce sont des ordres de grandeur : la largeur
  mesurée dépend de la résolution du balayage et du niveau du signal.

La référence réglementaire reste le Tableau national de répartition des bandes de
fréquences (TNRBF) de l'ANFR.
