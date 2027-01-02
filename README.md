# HackRF Spectra

Analyseur de spectre pour PC (Windows et Ubuntu) destiné au HackRF One : fréquence en
abscisse, niveau en dBFS en ordonnée, avec waterfall.

État actuel (v0.5, étape 5) : mode zoom (temps réel) avec écoute et niveau du canal,
mode balayage large bande, et relevés de mission OSE par pièce avec échange de
fichiers avec Intelliris Gestion.

Mode zoom :

- Spectre et waterfall en temps réel, jusqu'à 20 MHz de large.
- Réglage de la fréquence centrale (1 MHz à 6 GHz), de la largeur, des gains LNA, VGA
  et de l'ampli RF.
- Taille de FFT (512 à 16 384), fenêtre, moyennage, lissage, max-hold.
- Lecture fréquence/niveau sous le curseur, double-clic pour se caler sur un signal.
- Indicateur de saturation, pic affiché en bas de la fenêtre.
- Source simulée (bruit + émetteurs, dont des salves) pour essayer sans HackRF.
- Réglages conservés d'une session à l'autre.

Mode balayage large bande (façon Looking Glass, avec le balayage natif de libhackrf,
le même que `hackrf_sweep`) :

- Plage de 20 MHz à 1–6000 MHz, préréglages (vue d'ensemble, 700 MHz–3,8 GHz, sub-GHz,
  bandes de la fiche T6, 5,8 GHz…), largeur de case de 10 kHz à 5 MHz.
- Courbe « crête » (maximum de tous les balayages reçus entre deux images, pour ne pas
  perdre une salve) ou « moyenne », persistance réglable (2 s, 10 s, infinie = PEAK).
- Waterfall du balayage, une ligne par image.
- Détection automatique des signaux au-dessus du plancher de bruit local, liste avec
  crête, nombre de fois vu, taux d'activité, première et dernière détection, bande
  (plan de bandes français indicatif). Double-clic sur une ligne ou sur le spectre :
  passage en mode zoom sur cette fréquence.
- Durée de balayage mesurée et probabilité d'interception des salves courtes affichées.
- Plan de balayage de la fiche T6 : 22 fenêtres de 20 MHz parcourues automatiquement
  (30 s en référence, 2 min en balayage), cochées au fur et à mesure.
- Second plan automatique « Complément 4G/5G et Wi-Fi 5 GHz » (14 fenêtres) : voies
  montantes 700, 800, 2100 et 2600 MHz, 5G 3,5 GHz et Wi-Fi 5 GHz, absentes du plan T6.
  Choix du plan dans la liste « Plan » ; faire les deux dans le même relevé donne une
  empreinte complète.
- Enregistrement au format CSV de `hackrf_sweep` et affichage d'un relevé de référence
  (fait avec ce logiciel ou avec `hackrf_sweep`).

Écoute et niveau du canal (mode zoom, façon « RX Audio » et « Level » du PortaPack) :

- Choix de la fréquence d'écoute par clic sur le spectre (arrondie au pas choisi), en
  déplaçant le repère vert, au clavier, ou par double-clic sur un signal de la liste du
  balayage. Le canal écouté est dessiné en vert sur le spectre.
- Modes : « Niveau seul (sans son) », AM, FM étroite, FM large (désaccentuation 50 µs),
  BLU supérieure (USB) et inférieure (LSB) ; bande passante réglable selon le mode.
- Squelch (seuil en dBFS), volume, « bip de niveau » : un bip dont la hauteur monte de
  400 à 2600 Hz avec le niveau au-dessus d'un seuil, pour localiser sans regarder
  l'écran et sans écouter le signal.
- Niveau du canal en dBFS (grand affichage, barre, minimum / moyenne / maximum),
  historique sur 60 s, et bouton « Noter le point » : heure, niveau moyen de la dernière
  seconde et écart avec le point précédent (fiche T8, localisation par approche).
- Double-clic sur un signal pendant l'écoute : la fréquence d'écoute s'y place et le
  centre est décalé de 250 kHz, pour que la raie parasite du centre (DC) ne tombe pas
  dans le canal.
- L'écoute est toujours désactivée au démarrage du logiciel ; rien n'est enregistré.

Mission OSE (panneau de droite, relevés en mode balayage) :

- Dossier de mission créé à partir de la **fiche de mission Intelliris** (fichier
  `fiche-mission-<dossier>.json` : dossier, fiche, bien, lieu, zones) ou sans fiche.
  Choisissez de préférence un emplacement sur la clé chiffrée.
- Relevés horodatés **par zone** : empreinte de référence, balayage de contrôle,
  balayage final, localisation. L'antenne, les gains, l'ampli du HackRF et l'ampli
  externe 20 dB sont notés dans chaque relevé et dans le nom des fichiers, selon le
  guide : `AAAA-MM-JJ_salle_antenne_gains` + type + heure, par exemple
  `2026-12-14_bureau-de-direction_telescopique-40-mhz-6-ghz_L16-G20-A0-E20_REF_093012`.
- Chaque relevé produit une **image PNG** (crête, référence en vert, signaux classés),
  un **CSV de la crête** au format `hackrf_sweep` (une ligne par tranche de 5 MHz) et
  le **CSV brut** de tous les balayages (`…_brut.csv`, gardé dans le dossier de
  mission, non exporté). Le relevé couvre tout ce qui a été balayé pendant sa durée,
  y compris avec le plan T6.
- **Liste blanche** des émetteurs légitimes (sélectionner un signal dans la liste du
  balayage, puis « Ajouter le signal sélectionné… » en bas du panneau Mission, ou clic
  droit sur la ligne), reprise possible d'une mission précédente. Le panneau fermé se
  rouvre par le menu « Affichage ».
- **Comparaison** à une référence : celle de la zone (chargée d'office au début d'un
  contrôle ou du balayage final), un relevé hors site ou d'une mission précédente.
  La colonne « Comparaison » de la liste des signaux indique en direct : vert =
  légitime, rouge = **nouveau / suspect** (absent de la référence ou plus fort qu'elle
  de la marge choisie, 6 dB par défaut), sans couleur = non identifié mais déjà présent.
- `synthese-signaux.csv` (séparateur « ; », s'ouvre dans Excel) : tous les signaux de
  tous les relevés, pour le rapport.
- **Export pour Intelliris** : dossier `paquet-intelliris_…` avec `manifeste.json`
  (format `hackrf-spectra-releves`, dates ISO avec fuseau, SHA-256 de chaque
  fichier), les PNG et les CSV de crête. Le manifeste reprend aussi, par zone, les
  détections Wi-Fi et Bluetooth de l'inventaire et les télécommandes Sub-GHz décodées
  par le Flipper (version 2 du format ; case à décocher pour un Intelliris ancien, qui
  ne lit que la version 1). Dans Intelliris : « Importer des relevés », puis
  sélectionner tous les fichiers du dossier.

Arrêter la réception (ou passer en mode zoom) termine le relevé en cours : ce qui a été
reçu est enregistré.

Le logiciel reçoit. Il n'émet que si vous le demandez dans le menu « Stimulation »
(porteuse de réveil, balayage de porteuses, signal de test d'antenne ; porteuse du Flipper en
868–870 MHz ; balise M5StickC à 2,4 GHz) : une raie très faible (ampli RF coupé, −13 dBm au plus), quelques
secondes, et seulement dans les bandes libres (433, 434, 868–870 MHz, 2,4 GHz) avec le
temps d'émission par heure autorisé par l'Arcep. Voir [`docs/stimulation.md`](docs/stimulation.md).

Fiche de terrain imprimable (déroulé d'une mission, bandes et réglages par type d'appareil) :
[`docs/fiche-deroule-ose.md`](docs/fiche-deroule-ose.md), en PDF : `docs/fiche-deroule-ose.pdf`.
Le PDF est installé avec le logiciel : menu **Aide > Fiche de déroulé OSE (PDF)** (touche F1),
qui l'ouvre hors ligne dans la visionneuse PDF du système.

Après toute modification de la fiche (et à chaque nouvelle version, dont l'en-tête de la
fiche cite le numéro), régénérez le PDF puis réinstallez :

```bash
python tools/make_fiche_pdf.py
```

Les tests (`tests/test_fiche.py`) échouent si le PDF ne correspond plus au Markdown ou si
l'en-tête ne cite pas la version du logiciel.

## Installation simple : installateur, clé USB portable (recommandé)

Depuis la v0.12, chaque version publiée (page **Releases** du dépôt) contient, en édition
complète et en édition autonome (missions en sous-traitance, sans Intelliris) :

- un **installateur Windows** (`…-windows-installateur.exe`, Zadig inclus) ;
- une **version portable** pour clé USB chiffrée BitLocker To Go (`…-windows-portable.zip`,
  `…-linux-x86_64-portable.tar.gz`) : réglages et missions restent sur la clé ;
- aucun besoin de radioconda : Python, Qt et libhackrf sont inclus.

Procédure pas à pas et commandes : [`docs/fiche-installation-cle.md`](docs/fiche-installation-cle.md)
(PDF : `docs/fiche-installation-cle.pdf`). Vérification : `hackrf-spectra --diagnostic`.
Construction : `packaging/construire.py`, lancé par le workflow « Distribution » ; une
étiquette `vX.Y.Z` poussée, ou une Release publiée sur GitHub avec cette étiquette, reçoit les fichiers.

## Installation sous Ubuntu depuis le code (22.04 ou plus récent)

```bash
sudo apt install hackrf libportaudio2 python3-venv pipx
pipx install git+https://github.com/lecagou98-svg/hackrf-spectra.git
hackrf-spectra
```

`hackrf_info` (installé avec le paquet `hackrf`) permet de vérifier que le HackRF est
bien détecté.

## Installation sous Windows 10/11 depuis le code (radioconda)

1. Installez le pilote WinUSB pour le HackRF avec [Zadig](https://zadig.akeo.ie/)
   (une seule fois) : Options > List All Devices, choisissez « HackRF One », pilote
   WinUSB, puis « Install Driver ». Avec un PortaPack, passez-le d'abord en mode HackRF.
2. Installez [radioconda](https://github.com/ryanvolz/radioconda) : il fournit Python et
   libhackrf (fichier `Library\bin\hackrf-0.dll`). Dans « radioconda Prompt »,
   `hackrf_info` doit afficher « Found HackRF ».
3. Téléchargez le code (bouton Code > Download ZIP), décompressez-le, puis dans
   « radioconda Prompt » :
   ```bat
   cd C:\chemin\vers\hackrf-spectra
   pip install .
   hackrf-spectra
   ```
   Pour une mise à jour (nouveau ZIP), utilisez
   `pip install --force-reinstall --no-deps .` : sinon pip peut garder l'ancienne copie.
   Depuis la v0.3, le logiciel a besoin de `scipy` et `sounddevice` ; après une mise à
   jour depuis une version plus ancienne, lancez une fois `pip install scipy sounddevice`.
   Lancez toujours le logiciel depuis « radioconda Prompt » : c'est là qu'il trouve
   libhackrf. Ailleurs, indiquez le chemin complet de la DLL dans la variable
   `HACKRF_SPECTRA_LIBHACKRF`.

## Relire une capture du PortaPack

Les fichiers `BBD_xxxx.C16` / `.C8` (avec leur `.TXT`) enregistrés par l'appli Capture du
PortaPack se rejouent en mode zoom : Source « Capture IQ (carte SD du PortaPack) ». Voir
[docs/captures-portapack.md](docs/captures-portapack.md).

## Essai sans HackRF

```bash
hackrf-spectra --simulation
```

## Flipper Zero (Sub-GHz et badges 125 kHz, réception et lecture seules)

Le panneau « Flipper Zero (Sub-GHz) » lit le niveau, les décodages et un balayage de
fréquences Sub-GHz du Flipper branché en USB, ainsi que les badges RFID 125 kHz
(`pip install pyserial` une fois). Voir [docs/flipper-zero.md](docs/flipper-zero.md).

## Stimulation : réveiller les objets dormants

Menu « Stimulation » :
- **Stimulation acoustique (micros VOX)** : le PC joue un brouhaha de parole, une tonalité,
  une sirène 300–3400 Hz, du bruit rose ou un fichier WAV, en continu ou par salves, pendant
  que le balayage tourne. Fonctionne en même temps que la réception.
- **Séquence sonore programmable** : enchaînement de sons, volumes et silences écrit en
  clair (une étape par ligne), avec des modèles : volume croissant pour trouver le seuil
  d'un VOX, tonalités 300 à 3400 Hz, conversation intermittente.
- **Porteuse de réveil HackRF (bandes libres)** : désactivée tant que la case
  d'avertissement n'est pas cochée. Le HackRF ne reçoit pas pendant qu'il émet : le logiciel
  arrête la réception, émet, puis la relance.
- **Balayage de porteuses (bandes libres)** : courtes porteuses enchaînées sur plusieurs
  fréquences des bandes libres, avec une écoute après chacune ; le plan entier est vérifié
  contre le temps d'émission par heure avant la première porteuse.
- **Signal de test d'antenne (bandes libres)** : porteuse continue ou hachée, à recevoir
  avec un autre appareil (Flipper Zero en mode RSSI) pour vérifier une chaîne de réception,
  mesurer l'affaiblissement d'un mur ou s'entraîner à la localisation.
- **Porteuse de réveil Flipper Zero (868–870 MHz)** : le Flipper émet pendant que le HackRF
  continue de recevoir (commande `subghz tx_carrier`, mode Debug). Rien n'est émis si le
  Flipper refuse.
- **Balise de test M5StickC ou ESP32 (Wi-Fi / Bluetooth)** : firmware `firmware/m5stick-balise`
  ou, sur une carte ESP32 D1 Mini, `firmware/esp32-balise` (même protocole) ; sur une carte
  ESP32-C5, `firmware/esp32c5-balise`, qui ajoute le Wi-Fi 5 GHz (canal 36) : point
  d'accès et annonces « OSE-TEST-xxxx » à puissance réduite, 1 à 30 min, pour vérifier
  l'inventaire et le mode localisation sur une source connue.

Chaque stimulation est notée dans `stimulations.csv` du dossier de mission. Procédure et
sources réglementaires : [`docs/stimulation.md`](docs/stimulation.md).

## Analyser un signal suspect en profondeur

- **Test de corrélation acoustique** (menu « Stimulation ») : le PC joue un son haché selon
  un motif tiré au hasard ; le logiciel cherche ce motif dans le son démodulé (FM, AM, BLU) et
  dans le niveau radio du signal écouté. « Corrélé » : l'émetteur retransmet le son de la
  pièce, c'est un micro. Le son démodulé n'est ni joué ni enregistré pendant le test.
  Résultats dans `correlations.csv`.
- **Émetteurs intermittents** (menu « Affichage ») : maintien du maximum et taux
  d'occupation par fréquence sur une longue observation, émetteurs classés (salve unique,
  intermittent, périodique, continu), export CSV.

Mode opératoire et limites : [`docs/analyse-approfondie.md`](docs/analyse-approfondie.md).

## Développement

```bash
python -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
QT_QPA_PLATFORM=offscreen pytest
```

Organisation du code :

| Dossier | Rôle |
| --- | --- |
| `src/hackrf_spectra/hw/hackrf.py` | Liaison ctypes vers libhackrf (aucune compilation) |
| `src/hackrf_spectra/hw/source.py` | Sources HackRF et simulée, tampon circulaire |
| `src/hackrf_spectra/dsp/spectrum.py` | Fenêtrage, FFT, moyennage, max-hold, dBFS |
| `src/hackrf_spectra/dsp/demod.py` | Extraction du canal, démodulation, squelch, niveau, bip |
| `src/hackrf_spectra/hw/listener.py` | Écoute en tâche de fond (flux continu → démodulation → son) |
| `src/hackrf_spectra/hw/audio.py` | Sortie son (sounddevice / PortAudio) |
| `src/hackrf_spectra/dsp/sweep.py` | Balayage natif : plan, décodage des blocs, assemblage |
| `src/hackrf_spectra/dsp/detection.py` | Plancher de bruit, détection, suivi, persistance |
| `src/hackrf_spectra/dsp/bandplan.py` | Plan de bandes français indicatif, plan T6 |
| `src/hackrf_spectra/dsp/regions.py`, `region_data.py` | Région active et plans des autres régions |
| `src/hackrf_spectra/dsp/signatures.py` | Bibliothèque de signatures (« Ressemble à ») |
| `src/hackrf_spectra/hw/sweep_source.py` | Sources de balayage HackRF et simulée |
| `src/hackrf_spectra/io/sweep_csv.py` | Lecture/écriture CSV au format `hackrf_sweep` |
| `src/hackrf_spectra/mission/` | Mission OSE : relevés, liste blanche, comparaison, image, échange Intelliris |
| `src/hackrf_spectra/ui/` | Fenêtre PySide6, spectre et waterfall pyqtgraph |

## Notes de mesure

- Les niveaux sont en **dBFS** : 0 dBFS est une porteuse pure à pleine échelle du
  convertisseur 8 bits. Ce ne sont pas des dBm ; le HackRF n'est pas étalonné.
- La raie au centre du spectre (DC) est un défaut connu des récepteurs à conversion
  directe ; l'option de suppression du DC l'atténue.
- En cas de « SATURATION », baissez d'abord le gain LNA, puis le VGA, et coupez l'ampli RF.

### Écoute

- Le niveau du canal est mesuré après le filtre de bande passante, en dBFS : une
  porteuse pure à pleine échelle dans le canal vaut 0 dBFS. Il dépend de la bande
  passante choisie (le bruit d'un canal de 200 kHz est plus fort que celui d'un canal de
  12,5 kHz) : gardez la même bande passante pendant une localisation.
- Le canal doit tenir dans les 80 % centraux de la largeur reçue ; sinon le niveau et le
  son sont coupés et le logiciel le signale. Choisir une fréquence d'écoute hors de la
  fenêtre recentre la réception.
- Le canal est extrait par FFT à recouvrement puis ramené à ~50 kHz (250 kHz en FM
  large) : environ 10 % d'un cœur de processeur à 10 Msps, 20 % à 20 Msps (mesuré sur
  un processeur de serveur ; à vérifier sur votre PC).
- Le son a ~0,1 à 0,2 s de retard. Sans carte son ou sans `sounddevice`, le niveau
  reste mesuré et un message l'indique.

### Mode balayage

- Les niveaux sont en **dB à l'échelle de `hackrf_sweep`** (fenêtre de Hann,
  `10·log10(|X/N|²)`) pour que les relevés soient comparables à ceux de cet outil.
  Une porteuse pure à pleine échelle y vaut environ −6 dB ; au-dessus de −10 dB, le
  logiciel signale un risque de saturation.
- Comme `hackrf_sweep`, l'échantillonnage est fixé à 20 Msps et la fin de plage est
  arrondie à un nombre entier de pas de 20 MHz (2400–2490 devient 2400–2500).
- Chaque fréquence n'est écoutée qu'une fraction de milliseconde par passage. Une
  émission continue, ou plus longue que la durée d'un balayage, est toujours vue ; une
  salve plus courte peut être manquée. Le panneau affiche la probabilité de la voir.
  Pour les salves courtes (GSM, DECT, balises), réduisez la plage : sur une fenêtre de
  20 MHz, le balayage repasse plusieurs centaines de fois par seconde.
- Le plan de bandes est indicatif : la référence est le TNRBF de l'ANFR.
- Comme `hackrf_sweep`, seule la fin de chaque bloc reçu est analysée (une FFT). Analyser
  davantage du bloc faisait apparaître une raie parasite en début de chaque pas de
  20 MHz (début de bloc probablement pas stabilisé après le changement de fréquence).
  Des détections rares peuvent subsister dans les premières cases d'un pas : la liste
  les signale « début de pas : artefact possible ».
- La colonne **« Ressemble à (indicatif) »** compare chaque signal à une bibliothèque
  de signatures (DECT, Bluetooth, Wi-Fi, 2G/4G/5G, babyphones, micros FM, 433/868 MHz…)
  d'après sa bande, sa largeur et son activité (continu ou salves), avec une confiance
  faible, moyenne ou forte. Ce n'est jamais un statut : la liste blanche et la
  comparaison restent seules à décider. Détail et sources : `docs/signatures.md`.
- **Traceurs, caméras et voies montantes** : le scanner M5StickC (firmware v2) reconnaît les
  traceurs Bluetooth (AirTag et réseau Localiser d'Apple, SmartTag, Tile, réseau Localiser de
  Google, Chipolo, protocole IETF DULT) et signale ceux qui sont séparés de leur propriétaire ;
  l'inventaire Wi-Fi signale les fabricants de caméras et de modules connectés d'après le
  préfixe MAC ; une pièce déclarée « sans téléphone actif » déclenche une alerte à toute
  émission dans une voie montante 2G/3G/4G/5G. Détail et sources :
  [`docs/traceurs-cameras-montantes.md`](docs/traceurs-cameras-montantes.md).
- La détection compare chaque case au niveau médian du bruit local. Avec des cases
  fines, le seuil est relevé automatiquement pour que le bruit seul ne déclenche pas
  (valeur affichée dans le panneau).

### Plans de bandes par région

Menu « Région » : France, Europe (CEPT), États-Unis, Japon, Chine continentale, Corée du Sud,
Singapour. Le choix change les noms de bandes, « Ressemble à », les préréglages et les plans de
balayage ; il est enregistré dans la mission. L'émission radio n'est possible qu'en région France.
Plans indicatifs, sources et limites : [docs/regions.md](docs/regions.md).

### Mission OSE

- Les niveaux ne sont pas étalonnés : la comparaison n'a de sens qu'entre relevés faits
  avec le même HackRF, la même antenne et les mêmes gains. Le logiciel note dans le
  relevé si les gains ont été modifiés pendant sa durée.
- Les signaux d'un relevé sont ceux de la liste de détection pendant sa durée (la liste
  est vidée au début du relevé). Un signal « vu 1 fois » près du bruit peut être une
  fausse détection : le nombre de passages est indiqué dans le commentaire.
- Un émetteur qui n'émet pas pendant le relevé n'apparaît pas, et un micro GSM/4G peut
  se confondre avec les réseaux mobiles : le logiciel ne remplace pas les autres
  contrôles de la méthode.
- Les empreintes SHA-256 prouvent que les fichiers importés dans Intelliris sont ceux du
  manifeste, pas l'heure du relevé (ce n'est pas un horodatage qualifié).

### Surveillance automatique

Menu **Surveillance > Surveillance automatique…** (Ctrl+Maj+S) : pour une pièce où l'on ne
peut pas rester, le logiciel fait une empreinte de référence, puis des balayages de contrôle
comparés à elle (délai choisi, puis toutes les X heures jusqu'à une date de fin). Le HackRF
est fermé entre deux balayages ; le PC reste allumé ou se met en veille avec réveil
programmé (Windows, à tester sur le PC). Journal `surveillance.csv` dans le dossier de
mission. Procédure, énergie, hub, accu et ampli : [docs/surveillance-automatique.md](docs/surveillance-automatique.md).

### Appareils Wi-Fi et Bluetooth

Le panneau Mission importe les fichiers du WiFi Pineapple (JSON Recon), du WiFi Coconut
(pcap) et de l'appli WiGLE (CSV), puis liste pour chaque relevé les appareils vus dans la
même pièce au même moment, avec leur fabricant (listes embarquées, sans Internet) et les
MAC privées signalées. Lecture seule : rien n'est émis. Voir
[docs/inventaire-appareils.md](docs/inventaire-appareils.md) (limites et procédure d'essai).
Le Pineapple peut aussi être interrogé en direct (scan Recon lancé depuis le logiciel) :
[docs/pineapple-direct.md](docs/pineapple-direct.md).
Le WiFi Coconut peut aussi écouter en direct depuis le logiciel :
[docs/coconut-direct.md](docs/coconut-direct.md).
Les détections de Kismet (Raspberry Pi ou PC Linux) s'importent par fichier ou en direct :
[docs/kismet.md](docs/kismet.md) (vérifié sur un serveur Kismet avec des captures simulées, pas
encore avec un adaptateur Wi-Fi).

Le M5StickC Plus, programmé avec le firmware passif `firmware/m5stick-scanner`, s'utilise
en direct depuis le panneau Mission : voir [docs/m5stick-scanner.md](docs/m5stick-scanner.md).
Une carte ESP32-C5 (`firmware/esp32c5-scanner`) s'utilise dans la même fenêtre et voit aussi les
points d'accès Wi-Fi 5 GHz : fiche OSE, section 9.9 (compilé, pas encore essayé sur une carte).

### Mode localisation (jauge et bip)

Menu **Matériel > Mode localisation** (Ctrl+L) : grande jauge, tendance et bip dont la
hauteur et la cadence montent avec le niveau, pour repérer un émetteur à l'antenne en se
déplaçant. Sources : fréquence d'écoute du HackRF, appareil Wi-Fi/BLE vu par le M5StickC
Plus, point d'accès vu par le Pineapple. Voir [docs/mode-localisation.md](docs/mode-localisation.md).

### Chronologie par pièce et alertes

Le panneau « Chronologie par pièce » (onglet à côté de Mission OSE, menu Affichage) réunit
sur un seul fil les détections du HackRF, du Pineapple, du M5StickC, du Coconut, de WiGLE et
du Flipper Zero, et alerte (bip, bandeau rouge, barre d'état) à la première apparition d'un
émetteur hors liste blanche et absent de l'empreinte de référence de la pièce. Voir
[docs/chronologie-pieces.md](docs/chronologie-pieces.md).

### Contrôle précédent, profils d'antenne, liste de contrôle

- **Contrôle précédent** : le panneau Mission retrouve la mission précédente du même client
  (même dossier « Missions ») et dit, pièce par pièce, quels signaux et appareils sont nouveaux.
- **Profils d'antenne** (menu Matériel) : gain par bande, saisi ou étalonné à partir de deux
  relevés ; la référence faite avec une autre antenne est corrigée.
- **Liste de contrôle** : étapes de la fiche OSE par pièce, cochées seules quand un fichier le
  prouve, avancement de la mission.

Voir [docs/suivi-client.md](docs/suivi-client.md).

### Test d'antennes (bandes couvertes)

Menu « Matériel > Test d'antennes (bandes couvertes)… ». Réception seule : chaque antenne est
mesurée à son tour sur les émetteurs ambiants (FM, DAB+, TNT, relais 4G/5G, DECT, Wi-Fi), avec une
mesure témoin sans antenne. Tableau bande par bande (Bonne / Moyenne / Faible / pas d'émetteur
ambiant), courbes, export CSV + image, et enregistrement direct dans les profils d'antenne.
Voir [docs/test-antennes.md](docs/test-antennes.md). Essais de détection avec des implants de
test (Pineapple, câble O.MG, Key Croc, Screen Crab) et un kit bon marché (ESP32 D1 Mini avec
sa programmation, Tile Mate, caméra Tapo C100, talkies PMR446 en VOX, vieux téléphone 4G) : fiche
OSE, section 14.

### Objets test du kit (mis en évidence sur la cascade)

Menu « Matériel > Objets test du kit (déclarer avant le balayage)… ». On déclare au départ les
émetteurs apportés pour les essais (balise OSE-TEST, Tile, caméra Tapo, talkies, télécommande) :
par adresse MAC choisie dans l'inventaire, morceau de nom (SSID, nom BLE, protocole Flipper) ou
fréquence. Une fois repérés (HackRF, M5StickC en direct, Pineapple, import, Flipper), ils
ressortent en magenta clignotant sur le spectre et la cascade, avec un bandeau sous la cascade
et la ligne du signal en magenta dans la liste. Visuel seulement : comparaison, liste blanche et
alertes inchangées. Voir [docs/objets-test.md](docs/objets-test.md) et la fiche OSE, section 14.10.

### Test de bruit du PC

Menu « Matériel > Test de bruit du PC (réception seule)… ». Le même balayage 1–6000 MHz est
mesuré dans plusieurs conditions (référence sur batterie, secteur, processeur chargé par le
logiciel, HackRF près du PC, accessoires branchés, témoin sans antenne, référence de contrôle) ;
écart à la référence, raies du PC, remontée du plancher par bande, verdict et conseils, export
CSV + image. Voir [docs/test-bruit-pc.md](docs/test-bruit-pc.md) et la fiche OSE, section 13.5.

### Mode amplificateur faible bruit (LNA externe)

Case « LNA externe en amont (mode faible bruit) » dans « Gains » (ou « Ampli externe (LNA)
branché » du panneau Mission) quand un LNA est branché entre l'antenne et le HackRF. Son gain
(20 dB par défaut, réglable, ou mesuré par bande) est déduit des niveaux affichés, enregistrés et
comparés ; la saturation est jugée sur le niveau brut ; ampli RF interne coupé et gain IF baissé à
l'activation ; émission du HackRF refusée dans ce mode. Voir
[docs/lna-externe.md](docs/lna-externe.md) et la fiche OSE, sections 13.6 (LNA) et 13.7 (antennes
livrées avec le HackRF).

## Licence

GPL-3.0-or-later (voir `LICENSE`). libhackrf est distribuée sous GPL-2.0-or-later.
