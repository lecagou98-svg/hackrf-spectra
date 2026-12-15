# Fiche de déroulé d'une mission OSE avec HackRF Spectra

Version 3, décembre 2026, pour HackRF Spectra v0.8 (HackRF One / PortaPack H4M en mode HackRF).
Document de terrain, à imprimer. Usage interne.

Cette fiche dit **quoi faire, dans quel ordre, sur quelles fréquences et avec quels réglages**.
Les noms entre « » sont ceux des boutons et des menus du logiciel.

---

## 1. Ce que le logiciel sait faire, et ce qu'il ne sait pas faire

| Il sait | Il ne sait pas |
| --- | --- |
| Voir un appareil **pendant qu'il émet**, de 1 à 6000 MHz | Voir un appareil qui **enregistre sans émettre** (carte SD, dictaphone) |
| Comparer une pièce à son **empreinte de référence** et marquer en rouge ce qui est nouveau | Dire **ce qu'est** un signal : il montre une fréquence, une largeur et un niveau |
| Suivre le niveau d'un signal pour **localiser** l'émetteur en s'approchant | Mesurer une puissance en watts ou en dBm : les niveaux sont **relatifs** |
| Produire des relevés PNG + CSV signés SHA-256 pour Intelliris | Voir au-delà de 6 GHz (UWB des AirTag, 60 GHz…) |
|  | Remplacer le NLJD, la caméra thermique, l'inspection optique et physique, le contrôle des lignes |

Trois règles à garder en tête :

1. **Un appareil en veille n'émet presque rien.** Un téléphone, une balise ou une caméra 4G ne
   sortent que des salves de temps en temps. Il faut balayer assez longtemps, sur des fenêtres
   étroites, avec la courbe « Crête des balayages (salves) ».
2. **Les niveaux ne se comparent qu'à réglages identiques** : même antenne, même largeur de case,
   mêmes gains, même ampli. Le logiciel prévient si la référence n'a pas les mêmes réglages.
3. **Détecter, ne pas écouter.** Pour localiser, utilisez « Niveau seul (sans son) » et le
   « Bip de niveau ». L'écoute du contenu n'est à faire que si elle est indispensable et
   autorisée.

---

## 2. Avant de partir

- [ ] Fiche de contrôle créée dans Intelliris (en général « Locaux »), champ **Zones à balayer**
      rempli (une pièce par ligne), enregistrée.
- [ ] Rubrique « Relevés spectraux » : **Télécharger la fiche de mission** (`fiche-mission-<dossier>.json`),
      copiée sur la clé chiffrée.
- [ ] PortaPack chargé, câble USB, antennes : télescopique 40 MHz–6 GHz, 700–2700 MHz,
      GSM/3G/4G, lame 2,4/5/5,8 GHz. Ampli externe 20 dB si vous l'utilisez.
- [ ] PC chargé, logiciel testé la veille (« Source : HackRF », « Démarrer »).
- [ ] Smartphone avec l'application BLE, Flipper Zero, WiFi Pineapple / Coconut si prévus (fiche T9).
      Pineapple : essai fait chez vous, câble USB-C, hub alimenté si besoin, mot de passe connu (section 6.10).
- [ ] Autorisation écrite du client présente au dossier.

---

## 3. Réglages communs (à garder pour toute la mission)

| Réglage | Valeur conseillée | Pourquoi |
| --- | --- | --- |
| Mode | « Balayage large bande » | Les relevés de mission ne se font qu'en balayage |
| Gain LNA (IF) | **24 dB** | Validé en essai ; 8 dB rend les signaux faibles invisibles |
| Gain VGA (bande de base) | **30 dB** | Validé en essai |
| Ampli RF (+11 dB) | Coupé | À couper près d'émetteurs forts (box, relais) : risque de saturation |
| Ampli externe 20 dB | Au choix, **le même pour la référence et le contrôle** | Cocher « Ampli externe 20 dB branché » s'il est en place |
| Courbe | « Crête des balayages (salves) » | Garde le maximum de chaque balayage : une salve n'est pas perdue |
| Persistance | « Infinie (crête) » pendant un relevé | Équivalent du PEAK du Looking Glass |
| Largeur de case | **Réglée par les plans automatiques** : 25 kHz par fenêtre de 20 MHz, 250 kHz pour les blocs plus larges | Identique en référence et en contrôle ; le logiciel prévient si elle diffère |

Si « SATURATION » ou « Niveau proche de la saturation » s'affiche : baissez d'abord le LNA, puis
le VGA, coupez l'ampli RF. Notez-le : il faudra refaire la référence avec ces gains.

Pour insister sur une bande pendant un relevé, **double-cliquez sa fenêtre dans la liste du
plan** : elle garde la même largeur de case que la référence. Les préréglages (autres largeurs
de case) servent à jeter un coup d'œil hors relevé.

Pendant les relevés, mettez **le PC lui aussi en mode avion** (Wi-Fi et Bluetooth coupés) et
éloignez l'antenne du PC avec le câble USB : le PC émet et produit du bruit.

---

## 4. Déroulé de la mission, pas à pas

### Étape 1 : ouvrir la mission

1. Branchez le PortaPack, passez-le en mode HackRF, ouvrez « radioconda Prompt », tapez
   `hackrf-spectra`.
2. Panneau « Mission OSE » (à droite ; menu « Affichage » s'il est fermé) :
   « Nouvelle mission depuis une fiche Intelliris… », choisissez le fichier
   `fiche-mission-<dossier>.json`, puis l'emplacement du dossier **sur la clé chiffrée**.
3. Les zones de la fiche apparaissent dans « Zone ». Une pièce absente peut être tapée à la main.

### Étape 2 : préparer la pièce

1. Demandez que **tous les téléphones présents soient en mode avion** (les vôtres aussi),
   ou sortis de la pièce. C'est la condition d'une empreinte propre.
2. Laissez allumés les appareils normaux du lieu (box, bornes Wi-Fi, téléphones DECT,
   imprimantes) : ils feront partie de l'empreinte et iront en liste blanche.
3. Posez l'antenne au centre de la pièce, toujours au même endroit pour la même pièce
   (notez-le dans « Note »).

### Étape 3 : empreinte de référence de la pièce

1. « Mode » : « Balayage large bande ». Réglages de la section 3. « Démarrer ».
2. Panneau Mission : « Zone » = la pièce, « Type » = « Empreinte de référence », « Antenne »,
   case ampli externe si besoin. « Démarrer le relevé ».
3. Plan de balayage automatique : « Durée par fenêtre » = « Référence (30 s) »,
   « Plan » = « Fiche T6 (22 fenêtres) », « Lancer le plan T6 » (environ 11 min).
4. Quand il est terminé, **sans arrêter le relevé** : « Plan » = « Complément 4G/5G et Wi-Fi
   5 GHz (14 fenêtres) », « Lancer le plan 4G/5G » (environ 7 min).
5. « Terminer le relevé ». Le PNG et le CSV sont rangés dans le dossier de mission.

> La référence doit couvrir **toutes** les plages que vous contrôlerez ensuite : une plage
> absente de la référence apparaîtra entièrement en rouge au contrôle.

### Étape 4 : liste blanche

Pour chaque émetteur connu (box Wi-Fi du client, base DECT, relais du voisin identifié…) :
sélectionnez la ligne dans la liste des signaux, clic droit, « Ajouter à la liste blanche… »,
donnez un nom clair (« Box Wi-Fi du client, 2,4 GHz »). Pour un client déjà vu :
« Reprendre la liste d'une autre mission… ».

### Étape 5 : balayage de contrôle

1. « Type » = « Balayage de contrôle ». La référence de la zone est chargée d'office
   (courbe verte). « Démarrer le relevé ».
2. « Durée par fenêtre » = « Balayage (2 min) ». Plan T6 (environ 45 min), puis plan
   Complément 4G/5G (environ 28 min), dans le même relevé. Les cases cochées montrent les
   fenêtres faites ; une fenêtre se décoche à la main pour la refaire. Si le temps manque,
   « Arrêter le plan » puis double-cliquez seulement les fenêtres utiles pour la cible
   recherchée (section 6), et notez-le dans « Note ».
3. Regardez la colonne « Comparaison » : **rouge = nouveau ou plus fort que la référence de
   6 dB** (« Marge »), vert = liste blanche, sans couleur = déjà présent dans la référence.
4. « Terminer le relevé ».
5. Si vous avez le WiFi Pineapple : inventaire Wi-Fi de la pièce juste après ce relevé
   (section 6.10, partie C).

### Étape 6 : faire émettre (provocation)

Un appareil caché peut dormir pendant le contrôle. Avant ou pendant un second contrôle :

- parlez, faites du bruit, mettez de la musique (micros à déclenchement par la voix) ;
- allumez et éteignez la lumière, bougez dans la pièce (déclenchement par mouvement) ;
- pour un véhicule : roulez quelques minutes, ouvrez et fermez les portes, démarrez le moteur ;
- laissez tourner le balayage sur les fenêtres de la cible (section 6) au moins 10 à 15 min.

### Étape 7 : localiser un signal rouge (fiche T8)

Voir la section 7.

### Étape 8 : balayage final

Après la fouille physique et les éventuels retraits : « Type » = « Balayage final », même plan,
mêmes réglages. Le résultat attendu : plus aucune ligne rouge inexpliquée.

### Étape 9 : pièce suivante

Répétez les étapes 2 à 8 pour chaque zone.

### Étape 10 : export et import dans Intelliris

1. Panneau Mission : « Exporter le paquet pour Intelliris ». Un dossier
   `paquet-intelliris_…` est créé (ne prenez pas le dossier `releves/`).
2. Dans Intelliris, la fiche de contrôle : « Importer des relevés », puis sélectionnez
   **ensemble** `manifeste.json` et **tous** les PNG et CSV du dossier exporté
   (Windows masque les extensions : un CSV peut avoir la même icône qu'un classeur).
3. Import réussi : supprimez les fichiers d'origine s'ils ne sont pas sur une clé chiffrée.
4. Le dossier de mission (avec les CSV bruts) reste sur la clé : il sert de référence au
   prochain contrôle chez ce client.

---

## 5. Plans de balayage

### 5.1 Plan « Fiche T6 (22 fenêtres) »

| Bande | Plage (MHz) | Fenêtres | Ce qu'on y cherche |
| --- | --- | --- | --- |
| Radio FM | 88–108 | 1 | Micros analogiques FM bon marché |
| VHF professionnelle | 138–174 | 2 | Micros VHF, talkies professionnels |
| UHF | 380–470 | 5 | Micros UHF, ISM 433, PMR446 |
| ISM 868 | 863–870 | 1 | Objets connectés, LoRa, alarmes, traceurs |
| 900 MHz montant | 880–915 | 2 | Téléphones et modules 3G/4G (bande 900) |
| 1800 MHz montant | 1710–1785 | 4 | Téléphones et modules 4G (bande 1800) |
| DECT | 1880–1900 | 1 | Téléphones sans fil, babyphones, micros DECT |
| 2,4 GHz | 2400–2483,5 | 5 | Wi-Fi, Bluetooth, caméras et vidéo 2,4 GHz |
| FPV / vidéo 5,8 GHz | 5600–5900 | 1 plage | Émetteurs vidéo analogiques |

### 5.2 Plan « Complément 4G/5G et Wi-Fi 5 GHz (14 fenêtres) »

La 2G n'existe presque plus en France (voir 6.1) : les appareils récents passent par la 4G,
dont plusieurs voies montantes ne sont pas dans le plan T6. Ce second plan les couvre.

| Bande | Voie montante (téléphone → relais) | Fenêtres du plan (MHz) | Largeur de case |
| --- | --- | --- | --- |
| 700 MHz (4G, 5G) | 703–733 MHz | 700–720, 720–740 | 25 kHz |
| 800 MHz (4G) | 832–862 MHz | 832–852, 852–872 | 25 kHz |
| 2,1 GHz (3G, 4G, 5G) | 1920–1980 MHz | 1920–1940, 1940–1960, 1960–1980 | 25 kHz |
| 2,6 GHz (4G) | 2500–2570 MHz | 2500–2520, 2520–2540, 2540–2560, 2560–2580 | 25 kHz |
| 3,5 GHz (5G) | 3400–3800 MHz (TDD : même bande pour les deux sens) | 3400–3800 d'un bloc | 250 kHz |
| Wi-Fi 5 GHz | 5150–5350 et 5470–5725 MHz | 5150–5350, 5470–5730 (deux blocs) | 250 kHz |

Un bloc large (3,5 GHz, Wi-Fi 5 GHz) est parcouru moins souvent qu'une fenêtre de 20 MHz :
une salve courte y est plus facilement manquée (le panneau affiche la probabilité de la voir).

Les voies **descendantes**
(relais → téléphones : 758–788, 791–821, 925–960, 1805–1880, 2110–2170, 2620–2690 MHz) sont
présentes partout, en permanence : elles sont dans l'empreinte et ne désignent pas un
appareil dans la pièce.

---

## 6. Fiches par cible

Chaque fiche donne : comment l'appareil émet, les bandes, les réglages, ce qui doit apparaître
à l'écran, et les pièges.

### 6.1 Téléphones, micros GSM/4G, modules cellulaires cachés

**Comment ça émet.** Vers le relais, sur la **voie montante**. En veille : quelques salves
espacées (parfois plusieurs minutes). En appel ou en transfert de données : émission continue
et forte.

**État des réseaux en France (Arcep, décembre 2026).** 2G : Orange éteinte depuis le
20/10/2026 (Free Mobile, qui utilisait Orange, aussi), SFR du 16/11 au 15/12/2026,
Bouygues Telecom du 1er au 15/12/2026. 3G : Orange 2028, SFR fin 2028, Bouygues fin 2029.
Conséquence : un vieux micro « GSM » 2G seul ne trouve plus de réseau et reste muet
(un téléphone ne transmet pas tant qu'il n'a pas trouvé de relais). Les micros et caméras
« 4G » restent actifs. La bande 900 MHz sert désormais à la 3G/4G.

| Réglage | Valeur |
| --- | --- |
| Bandes | 880–915, 1710–1785 (plan T6) + 703–733, 832–862, 1920–1980, 2500–2570, 3400–3800 (plan Complément 4G/5G) |
| Plans | T6 et Complément 4G/5G, dans le même relevé |
| Largeur de case | Réglée par le plan (25 kHz ; 250 kHz pour 3,5 GHz) |
| Antenne | 700–2700 MHz ou GSM/3G/4G ; télescopique repliée au-dessus de 2,7 GHz |
| Durée | 2 min par fenêtre au minimum ; 10–15 min sur une fenêtre si soupçon |

**À l'écran.** Des pointes brèves qui apparaissent et disparaissent dans la voie montante,
plusieurs blocs de 1 à 20 MHz de large en 4G, plus fortes quand on s'approche.
En essai, un téléphone actif a été vu vers 1712–1714 MHz (bande 1800).

**Pièges.**

- Les téléphones des voisins traversent les murs : un signal rouge faible qui ne monte pas
  quand on fait le tour de la pièce vient probablement d'ailleurs.
- Le 880–920 MHz n'a rien montré en essai alors que le téléphone émettait en 1800 :
  balayez **toutes** les voies montantes, l'opérateur choisit la bande.
- Une seule fenêtre « vue 1 fois » près du bruit peut être une fausse détection.
- Raie fixe dans la 1re case de chaque pas de 20 MHz (par exemple 900,05 MHz) :
  artefact du récepteur (signalé « début de pas : artefact possible »).

**Confirmer.** Faites émettre vos propres téléphones un par un (appel, données) pour
apprendre à reconnaître l'allure d'un téléphone actif, puis remettez-les en mode avion.

### 6.2 Micros espions analogiques (VHF / UHF)

**Comment ça émet.** En continu, en FM, quand ils sont alimentés (ou quand la voix les
déclenche). Signal étroit (12,5 à 200 kHz), stable.

| Réglage | Valeur |
| --- | --- |
| Bandes | 88–108 (radio FM), 138–174 (VHF), 380–470 (UHF dont 433 et PMR446) ; en option 30–1000 MHz complet |
| Plan | T6 (fenêtres FM, VHF, UHF) ; hors relevé, préréglage « Sub-GHz 30–1000 MHz » pour un premier coup d'œil |
| Largeur de case | 25 kHz (réglée par le plan) |
| Antenne | Télescopique **déployée** (quart d'onde ≈ 75 / f en MHz, en mètres : 75 cm à 100 MHz, 17 cm à 433 MHz) |
| Durée | 2 min par fenêtre ; plus long en faisant du bruit dans la pièce |

**À l'écran.** Une raie fine et permanente (« Activité » élevée), absente de la référence,
qui monte quand on s'approche.

**Pièges.**

- En 88–108 MHz, les stations de radio sont fortes et nombreuses : elles sont dans la
  référence. Un micro se cache souvent **près** d'une station.
- Les relais TETRA / INPT (380–400 MHz) des services de sécurité sont légitimes.
- 433 MHz : télécommandes, stations météo, sonnettes, alarmes. Ce sont des salves courtes
  et rares ; un micro, lui, émet en continu.

**Confirmer sans écouter.** En mode zoom sur le signal, faites du bruit dans la pièce :
la trace d'un émetteur FM qui transmet le son s'élargit souvent sur le waterfall avec le
bruit. L'écoute (FM étroite) n'est à faire que si elle est indispensable et autorisée.

### 6.3 Micros numériques (DECT, Wi-Fi, Bluetooth, 4G)

Ils reprennent les bandes des appareils grand public : voir 6.1 (4G), 6.5 (Wi-Fi),
6.6 (Bluetooth) et 6.7 (DECT). Certains enregistrent puis transmettent par **rafales**
(quelques secondes, de temps en temps) : relevé long sur la fenêtre concernée, persistance
« Infinie (crête) ». Un micro qui enregistre sur carte sans émettre est **invisible** :
fouille physique et NLJD.

### 6.4 Caméras cachées

| Type | Bandes | Réglages |
| --- | --- | --- |
| Caméra Wi-Fi | 2400–2483,5 ; 5150–5350 ; 5470–5725 MHz | Plan T6 (2,4 GHz) + plan Complément (Wi-Fi 5 GHz) ; antenne lame |
| Émetteur vidéo analogique | 1080–1360 MHz (« 1,2 GHz », en option), 2400–2483,5, 5645–5945 MHz | Plan T6 (FPV 5600–5900, 250 kHz) ; en option « Plage libre » 5900–5980 et 1080–1360, 250 kHz, à faire aussi dans la référence |
| Caméra 4G | Voies montantes 4G (6.1) | Voir 6.1 |

**À l'écran.** Une caméra qui **diffuse** émet en continu : bloc large (Wi-Fi : 20 MHz ;
vidéo analogique : environ 10 à 20 MHz), « Activité » élevée, permanent. Une caméra Wi-Fi
au repos n'envoie que des balises (environ 10 par seconde) : une raie fine qui revient.

**Pièges.**

- La box et les bornes Wi-Fi du client font la même chose : liste blanche.
- Une caméra qui enregistre sur carte SD sans réseau n'émet rien : inspection optique
  (reflet de l'objectif) et physique.
- Le HackRF voit l'énergie, pas le nom du réseau : pour l'inventaire SSID / adresses MAC,
  utilisez le Pineapple ou le Coconut (fiche T9).

### 6.5 Wi-Fi (inventaire et appareils inconnus)

| Réglage | Valeur |
| --- | --- |
| Bandes | 2400–2483,5 MHz (canaux 1 à 13) ; 5150–5350 et 5470–5725 MHz |
| Plans | T6 (2,4 GHz) + Complément (Wi-Fi 5 GHz bas et haut) |
| Largeur de case | Réglée par le plan : 25 kHz (2,4 GHz), 250 kHz (blocs 5 GHz) |
| Antenne | Lame 2,4/5/5,8 GHz |

**À l'écran.** Blocs de 20 MHz (40 ou 80 MHz en 5 GHz) centrés sur les canaux
(2412, 2437, 2462 MHz pour les canaux 1, 6, 11…).

**Méthode.** Avec l'accord du client, éteignez sa box et ses bornes, puis rebalayez : ce qui
reste en Wi-Fi vient d'un autre appareil (ou du voisinage, à vérifier par le niveau).

**Limite.** Le Wi-Fi 6E (5945–6425 MHz) n'est vu que jusqu'à 6000 MHz.

**Identifier.** Le WiFi Pineapple donne la liste des réseaux et appareils Wi-Fi (section 6.10).

### 6.6 Bluetooth et balises BLE (AirTag, SmartTag, Tile…)

**Comment ça émet.** Bluetooth classique : saute sur 79 canaux de 1 MHz entre 2402 et
2480 MHz. Bluetooth basse consommation (BLE) : des annonces brèves sur 2402, 2426 et
2480 MHz, à intervalles réguliers.

| Réglage | Valeur |
| --- | --- |
| Bande | 2400–2483,5 MHz |
| Plan | T6, fenêtres 2,4 GHz (25 kHz) |
| Antenne | Lame 2,4/5/5,8 GHz |
| Durée | 2 min minimum, persistance « Infinie (crête) » |

**À l'écran.** Des pointes très brèves, surtout à 2402, 2426 et 2480 MHz, mélangées au Wi-Fi.

**Pièges.** Le HackRF ne distingue pas une balise BLE d'une montre, d'un casque ou d'une
souris. Pour identifier, utilisez **l'application BLE du smartphone** ou le Flipper Zero, puis
localisez au niveau (section 7). La partie UWB des AirTag (6–8,5 GHz) est hors de portée du
HackRF.

### 6.7 DECT (téléphones sans fil, babyphones, micros DECT)

| Réglage | Valeur |
| --- | --- |
| Bande | 1880–1900 MHz (10 canaux) |
| Plan | T6, fenêtre DECT 1880–1900 (25 kHz) |
| Antenne | 700–2700 MHz ou télescopique |

**À l'écran.** Une base DECT émet **en permanence** (une salve toutes les 10 ms) :
raie présente dans toute la pièce. Un combiné au repos n'émet pas ; en communication, il émet.

**Pièges.** Les bases du client et des voisins sont nombreuses : liste blanche. Un babyphone
DECT allumé émet en continu, comme un micro : c'est sa fonction. Tout appareil DECT
inconnu dans la pièce doit être retrouvé physiquement.

### 6.8 Balises GPS de véhicule

**Comment ça émet.** La balise **reçoit** le GPS (1575,42 MHz) : cette partie est invisible.
Elle **transmet** sa position par le réseau mobile (4G, LTE-M, NB-IoT : voies montantes 4G,
surtout les bandes basses 700/800/900 MHz), parfois par LoRa ou Sigfox (863–870 MHz), parfois
seulement par Bluetooth (balises BLE, 6.6). Beaucoup dorment et ne transmettent que
**quand le véhicule bouge**, toutes les quelques minutes ou moins.

| Réglage | Valeur |
| --- | --- |
| Bandes, par ordre | 832–862 et 703–733 MHz, 880–915, 1710–1785, 863–870 MHz, puis 2400–2483,5 MHz |
| Largeur de case | 25 kHz (réglée par le plan) ; pour insister, double-clic sur la fenêtre dans la liste du plan |
| Antenne | GSM/3G/4G ou 700–2700 MHz, posée dans l'habitacle puis près du coffre, des passages de roue, sous le véhicule |
| Durée | **10–15 min par bande** juste après un trajet, ou pendant qu'une personne bouge le véhicule |

**Déroulé véhicule.**

1. Empreinte de référence **à côté** du véhicule, moteur coupé, véhicule fermé
   (« Zone » = immatriculation ou « Véhicule »).
2. Contrôle après un court trajet, puis en ouvrant, fermant et démarrant le véhicule.
3. Signal rouge : localisation au niveau autour et dans le véhicule (section 7).

**Pièges.**

- Les voitures récentes ont un **module télématique d'origine** (eCall, obligatoire sur
  les nouveaux modèles depuis 2018 en Europe ; services connectés du constructeur) :
  il peut émettre. Idéalement, comparez avec un véhicule identique ou demandez au client
  si les services connectés sont activés.
- Une balise passive (enregistreur GPS sans émission, relevé à la main) est invisible :
  fouille physique.
- Une balise peut rester muette pendant tout le contrôle : un résultat vide n'est pas une
  preuve d'absence. Notez la durée balayée dans le rapport.

### 6.9 Objets ISM 433 MHz et 868 MHz (télécommandes, alarmes, LoRa)

| Réglage | Valeur |
| --- | --- |
| Bandes | 433,05–434,79 MHz ; 863–870 MHz |
| Plan | T6, fenêtres 420–440 et 863–883 MHz (25 kHz) |
| Durée | Long (10 min) : ces appareils émettent rarement et brièvement |

**À l'écran.** Salves rares. Une émission continue dans ces bandes est anormale (micro 433).
Les capteurs d'alarme, stations météo et compteurs du client vont en liste blanche.

---

### 6.10 Utiliser le WiFi Pineapple Mark VII (inventaire Wi-Fi, fiche T9)

**À quoi il sert.** Le HackRF voit l'énergie d'un signal ; le Pineapple donne les **noms de
réseaux (SSID), adresses MAC, canaux et fabricants** des appareils Wi-Fi présents. Le
logiciel croise les deux : pour un signal rouge à 2,4 ou 5 GHz, il montre les appareils Wi-Fi
vus dans la pièce au même moment, sur la même bande ou le même canal.

**Ce que le logiciel lui demande.** Un scan **Recon** uniquement, c'est-à-dire de l'écoute :
pas de PineAP, pas de désauthentification, pas de capture de poignées de main, pas de modules.
N'utilisez pas non plus ces fonctions depuis l'interface web pendant une mission.

#### A. Le branchement

| Point | Valeur |
| --- | --- |
| Câble | USB-C, entre le Pineapple et le PC. Sur le PC, il apparaît comme une **carte réseau** (adaptateur Ethernet) |
| Adresse de l'interface | **http://172.16.42.1:1471** (le « :1471 » est obligatoire) |
| Identifiant | `root`, et le mot de passe choisi à l'installation du Pineapple |
| Alimentation | Le fabricant demande une source d'au moins **2 A**. Un port USB de PC en fournit souvent moins (0,5 A en USB 2, 0,9 A en USB 3) : s'il s'éteint ou redémarre, branchez-le sur un concentrateur (hub) USB alimenté ou un port USB-C qui fournit plus de courant |
| Démarrage | 2 à 3 minutes après le branchement (10 à 15 minutes au tout premier démarrage) |

#### B. Avant la mission (une fois, chez vous)

1. Branchez le Pineapple au PC et attendez 2 à 3 minutes.
2. Ouvrez le navigateur à l'adresse `http://172.16.42.1:1471` : la page de connexion du
   Pineapple doit s'afficher. Connectez-vous pour vérifier le mot de passe.
3. Comparez l'heure affichée par le Pineapple à celle du PC. Le scan en direct corrige seul un
   écart de plus de 2 minutes ; pour un import de fichier, il faudra saisir l'écart.
4. Faites un essai complet chez vous (partie C, sur une « Nouvelle mission sans fiche… »).
5. Dans le sac : Pineapple, câble USB-C, hub USB alimenté si votre PC ne suffit pas.

#### C. Sur place, pour chaque pièce

Le Pineapple **émet lui aussi** : il diffuse son propre réseau Wi-Fi d'administration (et,
selon ses réglages, d'autres réseaux). Pour qu'il n'apparaisse pas en rouge dans les relevés
HackRF, il reste **débranché pendant les relevés** et ne sert qu'**entre deux relevés**.

Champs de la fenêtre « Pineapple en direct » :

| Champ | À saisir |
| --- | --- |
| Adresse | `172.16.42.1`, port `1471` (déjà remplis) |
| Identifiant | `root` (déjà rempli) |
| Mot de passe | celui du Pineapple (il n'est pas enregistré, à retaper à chaque fois) |
| Zone | la même pièce que le relevé |
| Durée du scan | 120 s conseillé (60 s au minimum) |
| Bandes | « 2,4 et 5 GHz » |

1. Faites l'empreinte de référence puis le balayage de contrôle HackRF de la pièce
   (étapes 3 à 5 du déroulé), Pineapple débranché.
2. Juste après « Terminer le relevé » du contrôle, branchez le Pineapple au PC. Posez-le à
   l'endroit où était l'antenne. Attendez 2 à 3 minutes.
3. Panneau Mission, section « Appareils Wi-Fi / Bluetooth » :
   cliquez sur « Pineapple en direct (scan Recon)… ».
4. Remplissez la fenêtre comme dans le tableau ci-dessus.
5. Cliquez sur « Lancer le scan ». La fenêtre affiche l'avancement. Pendant le scan, ne
   déplacez pas le Pineapple ; vous pouvez continuer la provocation (étape 6 du déroulé).
6. À la fin, le compte rendu indique « pineapple-recon_….json importé pour « pièce » :
   N appareil(s) ». Cliquez sur « Fermer ». Le fichier JSON est gardé dans le dossier
   `inventaire/` de la mission, avec son empreinte SHA-256.
7. Réglez « Présent si vu » pour couvrir le temps écoulé entre la fin du relevé et la fin du
   scan : 5 min si vous avez enchaîné sans attendre.
8. Dans « Relevés de la mission », cliquez sur le balayage de contrôle de la pièce : la liste
   des appareils présents se remplit. Les plus proches en fréquence du signal le plus fort
   sont en tête, en rouge ceux de la même bande ou du même canal.
9. Pour chaque appareil connu du client (box, imprimante, télévision…) : sélectionnez-le,
   « Liste blanche : appareil sélectionné… ». Pour un appareil absent de la liste mais connu,
   « MAC ou nom… ».
10. Ce qui reste est à expliquer : notez le nom, l'adresse MAC et le canal, puis localisez le
    signal au HackRF (section 7). Une adresse marquée « MAC privée » est une adresse
    aléatoire (téléphone, ordinateur récent) : elle ne donne pas le fabricant.
11. Débranchez le Pineapple avant le relevé suivant (balayage final ou autre pièce).

**À savoir.** Être présent dans la liste ne prouve pas qu'un appareil est la source du signal
rouge : c'est une piste, à confirmer par la localisation. Le Pineapple ne voit ni le
Bluetooth ni la 4G.

#### D. Méthode de secours : par fichier

Si le scan en direct ne marche pas :

1. Dans le navigateur, à l'adresse `http://172.16.42.1:1471`, ouvrez la page **Recon**,
   lancez un scan dans la pièce, puis téléchargez les résultats au format JSON (les noms
   exacts des boutons dépendent de la version du Pineapple).
2. Dans le logiciel : « Importer un fichier (Pineapple, Coconut, WiGLE)… », choisissez le
   JSON, la zone, et l'écart d'horloge en secondes (positif si le Pineapple avance, négatif
   s'il retarde ; 0 s'il est à l'heure du PC).
3. Reprenez au point 7 de la partie C.

#### E. Si ça ne marche pas

| Message ou symptôme | Que faire |
| --- | --- |
| « injoignable » | Attendre la fin du démarrage ; vérifier le câble, l'alimentation, et que `http://172.16.42.1:1471` répond dans le navigateur |
| Identifiants refusés | Vérifier le mot de passe en vous connectant dans le navigateur |
| Le Pineapple s'éteint ou redémarre | Alimentation trop faible : hub USB alimenté |
| Autre message d'erreur | Noter le message exact et le transmettre : l'API du Pineapple a été vérifiée sur la documentation du firmware 1.x, pas encore sur le 2.1.3 |

Le PC peut rester en mode avion pendant tout ce temps : la liaison USB avec le Pineapple
n'est pas du Wi-Fi.

#### F. À la fin de la mission

« Exporter le paquet pour Intelliris » : les appareils présents apparaissent dans le
commentaire des signaux importés dans la fiche de contrôle. Le dossier `inventaire/` reste
dans le dossier de mission, sur la clé chiffrée.

## 7. Localiser un signal (fiche T8)

1. Dans la liste des signaux, double-clic sur la ligne (ou « Écouter en mode zoom ») :
   le logiciel passe en mode zoom sur ce signal, centre décalé de 250 kHz.
2. Mode d'écoute « Niveau seul (sans son) ». Cochez « Activer », réglez une bande passante
   adaptée et **ne la changez plus** pendant la localisation.
3. Cochez « Bip de niveau » : le bip monte de 400 à 2600 Hz quand le niveau monte.
   Réglez le seuil juste sous le niveau du signal.
4. Panneau Mission : « Type » = « Localisation d'un signal », « Démarrer le relevé »
   (facultatif, pour garder une trace).
5. Déplacez-vous lentement. À chaque position, « Noter le point » : heure, niveau moyen de la
   dernière seconde et écart avec le point précédent.
6. Le niveau monte d'environ **6 dB à chaque division par deux de la distance**. Quand il
   monte vite, l'émetteur est proche : cherchez à la main.
7. Sans antenne directionnelle : utilisez votre corps comme écran (le niveau baisse quand
   vous êtes entre l'antenne et l'émetteur), et réduisez les gains quand le niveau sature
   pour garder de la marge.
8. Appareil trouvé : photo, puis **balayage final** pour vérifier que le signal a disparu.

---

## 8. Lire l'écran : repères rapides

| Ce que vous voyez | Ce que c'est probablement |
| --- | --- |
| Raie présente partout, à niveau égal dans toutes les pièces | Relais extérieur (voie descendante), radio, TNT |
| Signal rouge qui monte nettement quand on s'approche d'un point | Émetteur dans la pièce : à localiser |
| Signal rouge faible, constant quel que soit l'endroit | Voisinage, à confirmer |
| Raie dans la 1re case d'un pas de 20 MHz, « début de pas » | Artefact du récepteur |
| « SATURATION » | Gains trop forts ou émetteur très proche : baisser LNA, puis VGA |
| Tout le spectre rouge sur une plage | Plage absente de la référence, ou réglages différents |

---

## 9. Récapitulatif des bandes (France)

| Cible | Plage (MHz) | Case | Plan |
| --- | --- | --- | --- |
| Micros FM | 88–108 | 25 kHz | T6 |
| Micros VHF | 138–174 | 25 kHz | T6 |
| Micros UHF, 433, PMR446 | 380–470 | 25 kHz | T6 |
| 4G/5G 700 montant | 703–733 | 25 kHz | Complément 4G/5G |
| 4G 800 montant | 832–862 | 25 kHz | Complément 4G/5G |
| ISM 868, LoRa | 863–870 | 25 kHz | T6 |
| 3G/4G 900 montant | 880–915 | 25 kHz | T6 |
| Vidéo 1,2 GHz | 1080–1360 | 250 kHz | Plage libre (option) |
| 4G 1800 montant | 1710–1785 | 25 kHz | T6 |
| DECT | 1880–1900 | 25 kHz | T6 |
| 3G/4G/5G 2100 montant | 1920–1980 | 25 kHz | Complément 4G/5G |
| Wi-Fi, Bluetooth, BLE, vidéo 2,4 | 2400–2483,5 | 25 kHz | T6 |
| 4G 2600 montant | 2500–2570 | 25 kHz | Complément 4G/5G |
| 5G 3,5 GHz | 3400–3800 | 250 kHz | Complément 4G/5G |
| Wi-Fi 5 GHz | 5150–5350, 5470–5725 | 250 kHz | Complément 4G/5G |
| Vidéo 5,8 GHz | 5645–5945 | 250 kHz | T6 (5600–5900), + plage libre 5900–5980 en option |

Plan de bandes indicatif. La référence réglementaire est le Tableau national de répartition
des bandes de fréquences (TNRBF) de l'ANFR.

---

## Sources

- Arcep, fiche pratique « Extinction des réseaux mobiles 2G et 3G » (calendrier par
  opérateur, mise à jour du 27/11/2026) :
  https://www.arcep.fr/mes-demarches-et-services/consommateurs/fiches-pratiques/extinction-reseaux-mobiles-2g-3g.html
- Arcep, « Les attributions de fréquences aux opérateurs de réseaux mobiles » (métropole,
  bandes 700 à 3,5 GHz) :
  https://www.arcep.fr/fileadmin/reprise/dossiers/frequences/attributions-frequences-operateurs-mobiles-metropole-novembre2020.pdf
- Arcep, « Le patrimoine de fréquences des opérateurs mobiles » :
  https://www.arcep.fr/la-regulation/grands-dossiers-reseaux-mobiles/la-couverture-mobile-en-metropole/le-patrimoine-de-frequences-des-operateurs-mobiles.html
- Hak5, documentation du WiFi Pineapple Mark VII (branchement USB, adresse 172.16.42.1:1471,
  alimentation 2 A) : https://docs.hak5.org/wifi-pineapple
- ANFR, Tableau national de répartition des bandes de fréquences (TNRBF).
- Essais de HackRF Spectra sur PortaPack H4M, décembre 2026 (gains, téléphone vu en 1800 MHz,
  artefacts de début de pas).
