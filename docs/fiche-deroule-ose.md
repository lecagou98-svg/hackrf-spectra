# Fiche de déroulé d'une mission OSE avec HackRF Spectra

Version 25, janvier 2027, pour HackRF Spectra v0.27.0 (HackRF One / PortaPack H4M en mode HackRF).
Document de terrain, à imprimer. Usage interne. Elle est aussi livrée avec le logiciel :
menu « Aide > Fiche de déroulé OSE (PDF) », sans connexion Internet.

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
      GSM/3G/4G, lame 2,4/5/5,8 GHz, et celles livrées avec le HackRF une fois testées (13.7).
      Amplificateur faible bruit (LNA) 20 dB et son câble USB si vous l'utilisez (13.6).
- [ ] PC chargé, logiciel testé la veille (« Source : HackRF », « Démarrer »).
- [ ] Flipper Zero (Debug ON, Bluetooth OFF), WiFi Pineapple, Coconut, M5StickC, téléphone avec
      WiGLE, selon la mission (section 9). Câbles USB de données.
      Pineapple : câble USB-C, hub alimenté si besoin, mot de passe connu (section 9.1).
- [ ] Antennes testées et profils à jour (section 13.4, une fois par antenne et après un choc).
- [ ] Bruit du PC mesuré et raies du PC notées (section 13.5, une fois par PC, par chargeur et
      après l'ajout d'un accessoire).
- [ ] Autorisation écrite du client présente au dossier.

---

## 3. Réglages communs (à garder pour toute la mission)

| Réglage | Valeur conseillée | Pourquoi |
| --- | --- | --- |
| Mode | « Balayage large bande » | Les relevés de mission ne se font qu'en balayage |
| Gain LNA (IF) | **24 dB** | Validé en essai ; 8 dB rend les signaux faibles invisibles |
| Gain VGA (bande de base) | **30 dB** | Validé en essai |
| Ampli RF (+11 dB) | Coupé | À couper près d'émetteurs forts (box, relais) : risque de saturation |
| LNA externe 20 dB | Au choix, **le même pour la référence et le contrôle** | Cocher « LNA externe en amont » (Gains) ou « Ampli externe (LNA) 20 dB branché » (Mission) s'il est en place : son gain est déduit des niveaux (13.6) |
| Courbe | « Crête des balayages (salves) » | Garde le maximum de chaque balayage : une salve n'est pas perdue |
| Persistance | « Infinie (crête) » pendant un relevé | Équivalent du PEAK du Looking Glass |
| Largeur de case | **Réglée par les plans automatiques** : 25 kHz par fenêtre de 20 MHz, 250 kHz pour les blocs plus larges | Identique en référence et en contrôle ; le logiciel prévient si elle diffère |

Si « SATURATION » ou « Niveau proche de la saturation » s'affiche : baissez d'abord le LNA, puis
le VGA, coupez l'ampli RF. Notez-le : il faudra refaire la référence avec ces gains.

Pour insister sur une bande pendant un relevé, **double-cliquez sa fenêtre dans la liste du
plan** : elle garde la même largeur de case que la référence. Les préréglages (autres largeurs
de case) servent à jeter un coup d'œil hors relevé.

Pendant les relevés, mettez **le PC lui aussi en mode avion** (Wi-Fi et Bluetooth coupés) et
éloignez l'antenne du PC avec le câble USB : le PC émet et produit du bruit. Le test de la
section 13.5 dit, pour votre PC, ce qu'il faut éviter (secteur, HackRF trop près, accessoires).

---

## 4. Déroulé de la mission, pas à pas

### Étape 1 : ouvrir la mission

1. Branchez le PortaPack, passez-le en mode HackRF, puis double-cliquez sur
   « Lancer HackRF Spectra.bat » à la racine de la clé chiffrée (ou menu Démarrer si le
   logiciel est installé ; voir la fiche d'installation et de clé USB).
2. Panneau « Mission OSE » (à droite ; menu « Affichage » s'il est fermé) :
   « Nouvelle mission depuis une fiche Intelliris… », choisissez le fichier
   `fiche-mission-<dossier>.json`, puis l'emplacement du dossier **sur la clé chiffrée**.
3. Les zones de la fiche apparaissent dans « Zone ». Une pièce absente peut être tapée à la main.

**Mission hors de France :** choisissez d'abord la région dans le menu « Région », avant la
première empreinte. Voir la section 5.4.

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
5. Inventaire des appareils (section 9) : Coconut et M5StickC **pendant** ce relevé ;
   Pineapple et WiGLE **juste après**.

### Étape 6 : faire émettre (provocation)

Un appareil caché peut dormir pendant le contrôle. Avant ou pendant un second contrôle :

- **son** (micros à déclenchement par la voix, VOX) : menu « Stimulation » >
  « Stimulation acoustique (micros VOX) », « Brouhaha de parole », par salves 10 s / 20 s,
  2 min, volume d'une conversation, PC au centre de la pièce. Le balayage continue pendant
  le son. À défaut : parlez, mettez de la musique. Pour trouver le seuil d'un VOX :
  « Séquence sonore programmable… », modèle « Seuil VOX : volume croissant » ;
- **porteuse radio** (objets qui se réveillent en captant une émission sur leur fréquence) :
  menu « Stimulation » > « Porteuse de réveil HackRF » (une fréquence) ou « Balayage de
  porteuses » (plusieurs fréquences enchaînées), section 9.7.
  Seulement avec l'accord écrit du client, alarme du client hors service ;
- allumez et éteignez la lumière, bougez dans la pièce (déclenchement par mouvement) ;
- pour un véhicule : roulez quelques minutes, ouvrez et fermez les portes, démarrez le moteur ;
- laissez tourner le balayage sur les fenêtres de la cible (section 6) au moins 10 à 15 min.

Pendant ce temps, panneau « Émetteurs intermittents » (menu « Affichage ») sur « Observer » :
il garde tout ce qui est apparu au moins une fois et classe les émetteurs par rafales
(section 9.8).

Une nouvelle raie rouge qui **apparaît au rythme des salves** de son ou juste après chaque
porteuse est suspecte. Pour **prouver** qu'un signal suspect est un micro : test de
corrélation acoustique (section 9.8). Ni le son ni la porteuse ne réveillent un micro GSM/4G qui attend un
appel, ni un micro télécommandé par un code. Chaque stimulation est notée dans
`stimulations.csv`.

### Étape 7 : localiser un signal rouge (fiche T8)

Voir la section 7.

### Étape 8 : balayage final

Après la fouille physique et les éventuels retraits : « Type » = « Balayage final », même plan,
mêmes réglages. Le résultat attendu : plus aucune ligne rouge inexpliquée.

### Étape 9 : pièce suivante

Répétez les étapes 2 à 8 pour chaque zone.

### Pièce à surveiller sans rester sur place : surveillance automatique

Si la pièce ne peut pas être surveillée en votre présence (matériel posé discrètement, sans
y retourner), utilisez la surveillance automatique : voir la section 12.

### Étape 10 : export et import dans Intelliris

1. Panneau Mission : « Exporter le paquet pour Intelliris ». Un dossier
   `paquet-intelliris_…` est créé (ne prenez pas le dossier `releves/`).
2. Dans Intelliris, la fiche de contrôle : « Importer des relevés », puis sélectionnez
   **ensemble** `manifeste.json` et **tous** les PNG et CSV du dossier exporté
   (Windows masque les extensions : un CSV peut avoir la même icône qu'un classeur).
3. Avec la case « Inclure les détections Wi-Fi, Bluetooth et Sub-GHz » cochée (par
   défaut), les appareils de l'inventaire et les télécommandes décodées par le Flipper
   arrivent aussi dans la fiche, section « Détections », et dans son PDF. Un Intelliris
   qui n'est pas à jour refuse ce paquet (« version 2 ») : décochez la case et exportez à nouveau.
4. Import réussi : supprimez les fichiers d'origine s'ils ne sont pas sur une clé chiffrée.
5. Le dossier de mission (avec les CSV bruts) reste sur la clé : il sert de référence au
   prochain contrôle chez ce client.

---

## 5. Plans de balayage

Les sections 5.1 à 5.3 et les fiches de la section 6 donnent les fréquences **de France**. Pour un
autre pays, voir la section 5.4.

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

### 5.3 Plan « Voies montantes 2G/3G/4G/5G (17 fenêtres) »

Seulement les bandes où **seuls les terminaux émettent** (téléphones, routeurs 4G, micros
GSM/4G, traceurs cellulaires) : 703–733, 832–862, 876–915 (dont GSM-R 876–880 près des voies
ferrées), 1710–1785, 1920–1980 et 2500–2570 MHz, en fenêtres de 20 MHz (25 kHz). À utiliser
avec « Pièce sans téléphone actif » (6.1) et en surveillance automatique (« Voies montantes
seules »). La 5G 3,5 GHz (TDD) n'en fait pas partie : relais et terminaux y partagent la bande.

---

### 5.4 Travailler hors de France : menu « Région »

Le menu **Région** remplace les noms de bandes, les ressemblances, les préréglages et les trois
plans de balayage. Régions disponibles : France, Europe (CEPT), États-Unis, Japon, Chine
continentale, Corée du Sud, Singapour. Il n'existe pas de plan unique pour l'Asie.

1. Ouvrez la mission, puis choisissez la région **avant la première empreinte**. Elle est
   affichée en bas de la fenêtre et enregistrée dans la mission.
2. Faites la référence et tous les contrôles avec la même région.
3. Si le panneau « Mission OSE » affiche une différence de région, corrigez-la avant de balayer.

| Pays | Téléphones et modules 2G à 5G, sous 1 GHz | Téléphones et modules, au-dessus de 1 GHz |
| --- | --- | --- |
| France | 703–733 ; 832–862 ; 880–915 | 1710–1785 ; 1920–1980 ; 2500–2570 |
| États-Unis | 663–716 ; 776–787 ; 788–798 ; 817–849 ; 897,5–900,5 | 1695–1780 ; 1850–1920 ; 2305–2315 |
| Japon | 715–748 ; 815–845 ; 900–915 | 1427,9–1462,9 ; 1710–1785 ; 1920–1980 |
| Chine | 703–733 ; 824–835 ; 889–915 | 1710–1785 ; 1920–1965 |
| Corée du Sud | 718–728 ; 824–849 ; 904–915 | 1710–1785 ; 1920–1980 ; 2500–2570 |
| Singapour | 703–748 ; 880–915 | 1710–1785 ; 1920–1980 ; 2500–2570 |

Autres appareils courants :

| Pays | Télécommandes | Objets connectés | DECT (micros) | Wi-Fi, Bluetooth |
| --- | --- | --- | --- | --- |
| France | 433,05–434,79 | 863–870 | 1880–1900 | 2400–2483,5 |
| États-Unis | 314–316 ; 433,05–434,79 | 902–928 | 1920–1930 | 2400–2483,5 |
| Japon | 312–315,25 ; 433,05–434,79 | 915,9–929,7 | 1884,5–1915,7 | 2400–2497 |
| Chine | 314–316 ; 430–432 ; 433,05–434,79 | 868–868,6 ; 920–925 | — | 2400–2483,5 |
| Corée du Sud | 433,67–434,17 ; 447,26–447,99 | 917–923,5 | — | 2400–2483,5 |
| Singapour | 312–316 ; 433,05–434,79 | 866–869 ; 920–925 | 1880–1900 | 2400–2483,5 |

Fréquences en MHz. « — » : aucune bande de ce type dans le plan du logiciel, ce qui ne prouve pas
qu'il n'y en a pas dans le pays.

**Émission radio bloquée hors de France**, Europe comprise : le logiciel refuse les porteuses du
HackRF et du Flipper et la balise M5StickC / ESP32, car leurs limites sont celles de l'Arcep. La
stimulation par le son reste possible. Le logiciel ne connaît pas votre position : c'est le choix
de la région qui active ce blocage.

Ces plans sont **indicatifs** et n'ont pas été essayés sur place. Listes complètes, sources et
points non confirmés : document « Plans de bandes par région » (`docs/regions.md`).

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

**Pièce sans téléphone actif (alerte « téléphone »).** Une fois tous les téléphones sortis,
éteints ou en mode avion (les vôtres compris), cochez dans l'onglet **Chronologie** la case
« Pièce sans téléphone actif ». À partir de cet instant, toute émission dans une voie montante
(700, 800, 900, 1800, 2100, 2600 MHz) déclenche une alerte orange (bip, bandeau), **même si
elle existait à la référence** ; la liste du balayage marque la ligne « ⚠ TÉLÉPHONE en
émission ». L'heure de la déclaration est enregistrée dans la mission. Un routeur 4G du client
se met en liste blanche ; un téléphone voisin peut déclencher l'alerte : comparez le niveau
dans et hors de la pièce avant de conclure. Décochez dès qu'un téléphone est rallumé.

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
bruit. **Prouver** : test de corrélation acoustique en FM étroite (section 9.8), qui ne fait
pas entendre le signal. L'écoute (FM étroite) n'est à faire que si elle est indispensable et
autorisée.

### 6.3 Micros numériques (DECT, Wi-Fi, Bluetooth, 4G)

Ils reprennent les bandes des appareils grand public : voir 6.1 (4G), 6.5 (Wi-Fi),
6.6 (Bluetooth) et 6.7 (DECT). Certains enregistrent puis transmettent par **rafales**
(quelques secondes, de temps en temps) : relevé long sur la fenêtre concernée, persistance
« Infinie (crête) », panneau « Émetteurs intermittents » sur « Observer » 15 min à 1 h
(section 9.8). S'il réagit au son (VOX), le test de corrélation sur le **niveau radio** le
montre même sans savoir le démoduler. Un micro qui enregistre sur carte sans émettre est **invisible** :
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

**Identifier par le fabricant (Pineapple, M5StickC, Coconut).** L'inventaire signale une
**piste** d'après le préfixe de l'adresse MAC : « caméra » (Hikvision, Ezviz, Dahua, Imou,
Uniview, Axis, Reolink, Wyze, Arlo, Ring, Blink, Netatmo…), « module connecté » (Espressif,
Tuya, Beken, Bouffalo, LB-Link… : prises, ampoules, caméras bon marché et caméras espions),
« module cellulaire » (Quectel, SIMCom, Fibocom, u-blox, Sierra Wireless), ou un nom de réseau
évoquant une caméra (« cam », « IPC », « EZVIZ_… »). Une caméra est souvent un **client**
Wi-Fi rattaché à la box : regardez aussi les clients. Une piste n'est **jamais une preuve** :
une adresse privée (aléatoire) n'a pas de fabricant, et un module Espressif équipe aussi
une prise connectée. Elle ne met jamais un appareil en liste blanche.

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

**Identifier.** Le WiFi Pineapple (2,4 GHz ; 5 GHz avec son module MK7AC), le Coconut et le M5StickC (2,4 GHz) et la carte
ESP32-C5 (2,4 et 5 GHz, 9.9) donnent la liste des réseaux et appareils Wi-Fi (section 9).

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
souris. Pour identifier, utilisez le M5StickC (9.4) ou l'appli WiGLE (9.5), puis localisez au
niveau (section 7).

**Traceurs reconnus par le M5StickC (firmware version 2).** Le logiciel lit l'annonce
complète et reconnaît : réseau Localiser d'Apple (AirTag, accessoires d'autres marques,
écouteurs, appareils Apple hors ligne), Samsung Galaxy SmartTag, Tile, réseau Localiser de
Google, Chipolo et le protocole commun Apple/Google (IETF DULT). Le point clé est l'état
**séparé de son propriétaire** : c'est l'état d'un traceur caché, loin du téléphone de celui
qui l'a posé. Un traceur séparé apparaît **en tête de liste, en rouge**, déclenche une alerte
« traceur » dans la chronologie **même sans référence** (contrôle d'un véhicule) et passe en
SUSPECT dans l'export, sauf liste blanche. Un traceur « près de son propriétaire » appartient
en général à une personne présente. Limites : seules les annonces sont lues (le M5StickC
n'émet rien) ; Tile et SmartTag ne disent pas s'ils sont séparés ; une étiquette d'un modèle
non reconnu reste visible par son fabricant (colonne « annonce »). La partie UWB des AirTag (6–8,5 GHz) est hors de portée du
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
4. En parallèle, M5StickC dans l'habitacle puis près du coffre (9.4) : un traceur
   Bluetooth séparé de son propriétaire (AirTag, SmartTag, Tile…) s'affiche en rouge en tête
   de liste, avec une alerte « traceur ». Personne ne doit avoir son propre traceur sur soi.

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

**Identifier et localiser.** Le Flipper Zero décode les télécommandes et capteurs connus et
mesure le niveau en se déplaçant (section 9.2).

---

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

## 9. Méthodes d'utilisation des autres appareils

Le HackRF voit l'énergie d'un signal. Les autres appareils disent **qui** émet (nom, adresse
MAC, fabricant, protocole) ou servent de **second récepteur**. Le logiciel ne leur demande que
de la réception.

| Appareil | Ce qu'il apporte | Émet-il pendant l'usage ? | Quand l'utiliser | Essayé sur le vrai matériel |
| --- | --- | --- | --- | --- |
| WiFi Pineapple Mark VII (9.1) | Réseaux et appareils Wi-Fi 2,4 GHz (5 GHz **seulement avec le module MK7AC** de Hak5) | **Oui** (son Wi-Fi d'administration) | Juste **après** le relevé HackRF | **Oui** |
| Flipper Zero (9.2) | Niveau, décodage et balayage Sub-GHz (300–348, 387–464, 779–928 MHz) ; badges 125 kHz | Non, si son Bluetooth est coupé | **Pendant** le relevé, ou pour localiser | **Oui** (Sub-GHz, v0.8.5 et v0.9.0) ; badges à confirmer (non essayé, faute de badge 125 kHz) |
| WiFi Coconut (9.3) | Appareils Wi-Fi 2,4 GHz, 14 canaux à la fois | Non (écoute passive) | **Pendant** le relevé | Pas encore |
| M5StickC Plus (9.4) | Points d'accès Wi-Fi 2,4 GHz et appareils BLE | Non (firmware passif fourni) | **Pendant** le relevé | **Oui** (15/12/2026, v0.9.2) |
| Carte ESP32-C5 (9.9) | Points d'accès Wi-Fi 2,4 **et 5 GHz**, appareils BLE | Non (firmware scanner) | **Pendant** le relevé | Pas encore (firmware compilé seulement) |
| Kismet, sur Raspberry Pi ou PC Linux (9.10) | Points d'accès **et clients** Wi-Fi 2,4 et 5 GHz selon l'adaptateur, Bluetooth si un récepteur est branché | Non avec un adaptateur en écoute, Wi-Fi et Bluetooth du Pi coupés | **Pendant** le relevé | Pas encore (matériel non acheté ; import vérifié avec des captures simulées) |
| Téléphone avec WiGLE (9.5) | Wi-Fi et Bluetooth vus par le téléphone | **Oui** (le téléphone émet) | Juste **après** le relevé HackRF | Pas encore |
| PortaPack seul, appli Capture (9.6) | Enregistrement d'un signal sur la carte SD, relu au bureau | Non | Sur le terrain sans PC, puis au bureau | Pas encore |

Pour un appareil « pas encore » essayé : suivez la procédure chez vous avant de vous en servir
en mission, et notez le message exact de toute erreur.

Règle commune : **un appareil qui émet reste éteint pendant les relevés HackRF**, sinon il
apparaît en rouge. Il sert juste après le relevé, et « Présent si vu » (panneau Mission) est
réglé pour couvrir le délai (5 min si vous enchaînez).

Depuis la v0.12, la version portable (clé USB) et l'installateur contiennent tout ce qu'il
faut pour ces appareils (pyserial compris) : rien à installer en plus. Voir la fiche
d'installation et de clé USB.

Tous les appareils sont aussi accessibles par le menu **Matériel**, en haut de la fenêtre.

### 9.1 WiFi Pineapple Mark VII (inventaire Wi-Fi, fiche T9)

**À quoi il sert.** Le HackRF voit l'énergie d'un signal ; le Pineapple donne les **noms de
réseaux (SSID), adresses MAC, canaux et fabricants** des appareils Wi-Fi présents. Le
logiciel croise les deux : pour un signal rouge à 2,4 ou 5 GHz, il montre les appareils Wi-Fi
vus dans la pièce au même moment, sur la même bande ou le même canal.

**Essayé sur le vrai matériel.**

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
| Bandes | « 2,4 et 5 GHz » (sans module MK7AC, le Mark VII n'écoute que le 2,4 GHz) |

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
| Autre message d'erreur | Noter le message exact et le transmettre |

Le PC peut rester en mode avion pendant tout ce temps : la liaison USB avec le Pineapple
n'est pas du Wi-Fi.

#### F. Interpréter les résultats

- **Nom de réseau (SSID) connu** (box du client, imprimante) : appareil légitime, liste blanche.
- **Réseau sans nom, ou nom inconnu du client**, surtout s'il est fort (−30 à −50 dBm) dans
  une seule pièce : point d'accès proche à expliquer (caméra Wi-Fi, objet connecté).
- **Client associé à la box du client avec un fabricant inattendu** (fabricant de modules pour
  objets connectés, de caméras) : objet connecté non déclaré, à retrouver.
- **« MAC privée »** : téléphone ou ordinateur récent ; retenez plutôt le nom.
- **Le canal** permet de relier l'appareil au signal rouge du HackRF (canal 1 = 2412 MHz,
  6 = 2437, 11 = 2462 ; en 5 GHz, canal 36 = 5180 MHz, etc.).

#### G. Les fichiers

- `inventaire/pineapple-recon_….json` : copie du scan, avec son empreinte SHA-256 (preuve).
- `inventaire-appareils.csv` (racine du dossier de mission) : **un appareil par ligne**, tous
  outils confondus (voir section 10). C'est le fichier à ouvrir dans le tableur pour le rapport
  et pour préparer la liste blanche du contrôle suivant.

#### H. À la fin de la mission

« Exporter le paquet pour Intelliris » : les appareils présents apparaissent dans le
commentaire des signaux importés dans la fiche de contrôle, et chaque appareil vu (un par
zone) dans la section « Détections » de la fiche et de son PDF, légitime s'il est dans la
liste blanche. Le dossier `inventaire/` reste
dans le dossier de mission, sur la clé chiffrée.

### 9.2 Flipper Zero (Sub-GHz et badges 125 kHz)

**À quoi il sert en mission.** Un second récepteur pour les bandes 433 et 868 MHz
(télécommandes, alarmes, capteurs, micros ISM bon marché), et un lecteur de badges 125 kHz.
Quatre modes :

- **Niveau (RSSI)** : le niveau sur une fréquence, 4 fois par seconde, avec une courbe sur
  60 s. On se déplace avec le Flipper pendant que le HackRF reste en place : localisation par
  approche (fiche T8) d'un signal rouge Sub-GHz.
- **Décodage télécommandes / capteurs** : le protocole et l'identifiant des télécommandes,
  sonnettes et capteurs connus (par exemple « Nice FloR-S 52bit »).
- **Balayage Sub-GHz (plusieurs fréquences)** : environ 1 s sur chacune de 11 fréquences, en
  boucle : 315 ; 390 ; 418 ; 433,075 ; 433,92 ; 434,775 ; 446,1 (PMR446) ; 868,35 ; 868,95 ;
  869,85 ; 915 MHz. Il repère un émetteur qui ne transmet que par moments.
- **Lecture badge RFID 125 kHz** : type (EM4100, HID Prox, Indala…) et identifiant d'un badge
  ou d'une étiquette trouvés sur place.

**Ce qu'il ne fait pas.** Il ne reçoit que 300–348, 387–464 et 779–928 MHz : ni la 4G, ni le
Wi-Fi, ni le Bluetooth, ni la VHF 138–174 MHz. 315, 390, 418 et 915 MHz ne sont pas des
fréquences d'usage courant en France : elles servent à repérer un appareil importé. Il ne lit
pas les badges NFC 13,56 MHz (cartes bancaires, Navigo, la plupart des badges récents) :
utilisez l'appli NFC du Flipper lui-même. Le logiciel ne lui envoie que des commandes de
réception et de lecture ; toute autre (émission, écriture ou émulation de badge) est refusée.

**Essayé sur le vrai matériel** : niveau et décodage (v0.8.5), balayage (v0.9.0). La lecture
de badges est à confirmer : non essayée, faute de badge 125 kHz.

#### A. Préparer le Flipper (une fois)

1. Sur le Flipper : **Settings > System > Debug : ON** (nécessaire pour le niveau et le
   balayage ; le décodage et les badges marchent sans).
2. Sur le Flipper : **Settings > Bluetooth : OFF** pendant les missions. Sinon il s'annonce en
   Bluetooth et apparaît à 2,4 GHz.
3. Sur le PC : rien à installer avec la version portable ou l'installateur (v0.12).

#### B. Sur place

1. Branchez le Flipper en USB avec un câble de données, écran d'accueil affiché.
   **Fermez qFlipper** et **n'ouvrez pas l'appli Sub-GHz** du Flipper.
2. Menu **Matériel > Flipper Zero (panneau Sub-GHz)**. Cliquez sur **Rechercher** : le port
   du Flipper apparaît (par exemple « COM5 »). Ouvrez la mission avant : les résultats sont
   alors enregistrés avec la zone.
3. **Balayage d'abord** : « Mode » = « Balayage Sub-GHz (plusieurs fréquences) »,
   **Démarrer la réception**. Laissez tourner pendant tout le relevé HackRF de la pièce
   (au moins 2 minutes). Le tableau donne, pour chaque fréquence, le « Dernier max (dBm) »,
   le « Max depuis le début (dBm) » et l'« Heure du max ». **Arrêter**.
4. **Pour identifier** un signal : « Mode » = « Décodage télécommandes / capteurs »,
   « Fréquence (MHz) » = celle du signal (433,920 par exemple, avec une virgule),
   **Démarrer la réception**. Une ligne apparaît à chaque trame reconnue. **Arrêter**.
5. **Pour localiser** : « Mode » = « Niveau (RSSI) », même fréquence, **Démarrer la
   réception**, puis déplacez-vous avec le Flipper : le niveau monte en approchant.
   **Arrêter**.
6. **Badges trouvés sur place** : « Mode » = « Lecture badge RFID 125 kHz », **Démarrer la
   réception**, posez le badge contre le **dos** du Flipper. Le type et l'identifiant
   s'affichent en une ou deux secondes ; la lecture reprend seule pour le badge suivant.
   **Arrêter**. (Le Flipper alimente le badge par un champ de quelques centimètres, comme
   tout lecteur ; il n'écrit rien dessus.)
7. Arrêtez toujours avant de changer de mode ou de fréquence.

#### C. Interpréter les résultats

- **Niveau de fond.** Sans émission, le Flipper mesure environ **−85 dBm à 433 et 446 MHz**
  et **−103 dBm à 868 et 915 MHz** (mesuré chez Frederic). Une émission réelle se voit
  nettement au-dessus : une télécommande pressée près du Flipper monte à **−55 dBm**.
- **Balayage.** Comparez le « Max depuis le début » au fond de la même fréquence. Quelques
  dB de plus : bruit, sans valeur. **20 dB ou plus au-dessus du fond** sans que personne n'ait
  appuyé sur une télécommande : quelque chose a émis. Notez l'« Heure du max », passez en
  Décodage sur cette fréquence pour l'identifier, puis en Niveau pour le localiser.
- **Décodage.** Un protocole reconnu (télécommande de portail, sonnette, sonde météo, capteur
  d'alarme) explique le signal : demandez au client si l'appareil est à lui, puis liste
  blanche. Le même identifiant qui revient à intervalles réguliers est un capteur (météo,
  alarme), chez le client ou chez un voisin. Une émission **continue** (niveau élevé et stable
  en mode Niveau) qui **ne se décode pas** reste suspecte (micro ISM) : localisez-la.
- **Type de télécommande (code fixe / code tournant).** Le logiciel range chaque protocole
  décodé et l'affiche entre crochets dans la liste (par exemple `[code tournant, portail /
  garage / voiture]`). Ce rangement, indicatif, sert surtout au rapport :
  - **Code tournant** (Nice FloR-S, KeeLoq, Somfy RTS/Keytis, CAME Atomo, FAAC SLH,
    Security+…) : la trame change à chaque appui. C'est le cas normal d'une télécommande de
    portail, de garage ou de voiture récente ; rien d'anormal en soi.
  - **Code fixe** (vieilles télécommandes et sonnettes PT2262/Princeton, CAME 12/24 bits,
    Nice Flo, Holtek…) : la trame ne change jamais. **À signaler dans le rapport :** un accès
    (portail, garage) à code fixe se copie trivialement avec du matériel courant, comme un
    badge 125 kHz ; recommandez au client de passer à un modèle à code tournant.
  - **Capteur** (station météo, sonde, détecteur) : émission périodique, souvent du client ou
    d'un voisin.
  Le type est aussi repris dans le commentaire des détections exportées vers Intelliris.
- **Réception et identification seulement.** Le logiciel **reçoit et identifie** ces trames ;
  il ne les **copie pas** et ne les **réémet pas**, et n'en donne pas le moyen. Un code
  tournant capté ne « rejoue » pas de toute façon : le récepteur attend une trame nouvelle à
  chaque appui et refuse une trame déjà vue. L'objectif en OSE est d'inventorier et de
  localiser les émetteurs d'une pièce, pas d'ouvrir un accès.
- **Niveau.** Comme pour le HackRF, environ **6 dB de plus à chaque division par deux de la
  distance**. Les niveaux du Flipper ne se comparent pas à ceux du HackRF (autre récepteur,
  autre antenne).
- **Badges.** Ce mode sert à l'inventaire : un badge ou une étiquette 125 kHz trouvé dans une
  pièce est noté avec son type et son identifiant. Un badge EM4100 ou HID Prox utilisé pour
  les accès du client se copie facilement : c'est une recommandation à faire dans le rapport.

#### D. Les fichiers

Tous dans le **dossier de la mission** (à la racine, à côté de `mission.json`), au format
tableur (séparateur « ; ») : ils s'ouvrent par double-clic dans Excel ou OpenOffice. Une ligne
est ajoutée à chaque résultat ; le fichier est créé au premier résultat. Sans mission ouverte,
rien n'est enregistré.

| Fichier | Colonnes | À quoi il sert |
| --- | --- | --- |
| `flipper-balayage.csv` | Date et heure ; Zone ; Fréquence (MHz) ; Niveau max (dBm) ; Niveau moyen (dBm) ; Mesures | Filtrer par zone et par fréquence pour retrouver le moment d'une émission ; garder le fond de chaque pièce pour le contrôle suivant ; annexe du rapport |
| `flipper-subghz.csv` | Date et heure ; Zone ; Fréquence (MHz) ; Protocole ; Détail | Liste des télécommandes et capteurs identifiés par pièce, pour la liste blanche et le rapport |
| `flipper-rfid.csv` | Date et heure ; Zone ; Protocole et identifiant ; Détail | Inventaire des badges 125 kHz trouvés, pour le rapport |

Les télécommandes et capteurs de `flipper-subghz.csv` sont repris dans le paquet exporté pour
Intelliris (un appareil par zone, fréquence, protocole et numéro de série). Le balayage et les
badges n'y sont pas : joignez ces fichiers à la main au dossier si vous en avez besoin dans le rapport. Au contrôle suivant chez le même client,
comparez le « Niveau max » de chaque fréquence et de chaque pièce avec la visite précédente.

#### E. Si ça ne marche pas

| Message | Que faire |
| --- | --- |
| « Aucun Flipper trouvé » | Câble de charge seule : prenez un câble de données. Vérifiez que pyserial est installé |
| « port … inaccessible » | qFlipper (ou une autre appli) occupe le port : fermez-le |
| « Commande inconnue du Flipper » | Mode Debug désactivé, ou appli Sub-GHz ouverte sur le Flipper |
| « Fréquence refusée » / « hors des bandes du Flipper » | Le Flipper ne reçoit que 300–348, 387–464 et 779–928 MHz |

### 9.3 WiFi Coconut (Wi-Fi 2,4 GHz, écoute passive)

**À quoi il sert en mission.** Ses 14 radios écoutent tous les canaux Wi-Fi 2,4 GHz en même
temps : il voit les points d'accès et les appareils clients (téléphones, caméras) avec leur
fabricant, leur nom et leur niveau. Il n'émet pas : il peut tourner **pendant** le relevé
HackRF. Il ne voit pas le 5 GHz (Pineapple avec module MK7AC, ou carte ESP32-C5, 9.9).

**Pas encore essayé sur le vrai matériel.**

#### A. Préparer le PC (une fois)

1. **Pilote** : branchez le Coconut, ouvrez **Zadig**, **Options > List All Devices**,
   choisissez une radio « 802.11n WLAN » (identifiant USB 148F 5370), pilote **WinUSB**,
   **Replace Driver**. Une seule suffit pour les 14. Attention : une clé Wi-Fi USB du même
   type (rt2800) branchée sur le PC cessera de marcher.
2. **Programme** : téléchargez la version « win64 » des outils Coconut sur le portail Hak5
   (downloads.hak5.org/coconut) et décompressez-la dans `C:\coconut`.
3. **Vérification** : dans une invite de commandes, `cd C:\coconut` puis
   `wifi_coconut.exe --list-coconuts`. Le Coconut doit apparaître.

#### B. Sur place

1. Mission ouverte, zone choisie. Menu **Matériel > WiFi Coconut en direct…**.
2. La première fois : **Parcourir…** et choisissez `C:\coconut\wifi_coconut.exe` (retenu ensuite).
3. « Zone » = la pièce. **Démarrer l'écoute**.
4. Lancez en même temps le relevé HackRF de la pièce. La liste du Coconut se remplit
   (type, fabricant, nom du réseau, niveau en dBm).
5. À la fin du relevé : **Arrêter et importer**, puis **Fermer**. La capture
   `coconut_….pcap` est rangée dans `inventaire/` de la mission.
6. Cliquez sur le relevé dans « Relevés de la mission » : les appareils présents s'affichent.
   Liste blanche comme pour le Pineapple (9.1, partie C, points 9 et 10).

#### C. Si ça ne marche pas

« wifi_coconut s'est arrêté » suivi d'un message : en général, le pilote WinUSB n'est pas
installé (partie A, point 1).

#### D. Interpréter et fichiers

Même lecture que le Pineapple (9.1, partie F). Le Coconut voit aussi beaucoup de **clients**
qui cherchent un réseau (téléphones de passage, souvent en « MAC privée ») : seul un appareil
**fort et présent à chaque relevé** de la pièce mérite d'être recherché. La capture
`inventaire/coconut_….pcap` (et son journal `.log`) s'ouvre dans Wireshark si besoin ; les
appareils vont dans `inventaire-appareils.csv` (section 10).

### 9.4 M5StickC Plus (scanner Wi-Fi 2,4 GHz et BLE passif)

**À quoi il sert en mission.** Un petit boîtier qui écoute les points d'accès Wi-Fi 2,4 GHz
(caméras Wi-Fi, box, points d'accès mobiles) et les appareils **Bluetooth basse consommation**
qui s'annoncent (balises et traceurs type Tile ou AirTag, montres). Il indique si l'adresse BLE
est publique ou aléatoire. Avec le firmware fourni, il n'émet rien : il peut tourner
**pendant** le relevé HackRF. Il ne voit ni le 5 GHz, ni les téléphones clients Wi-Fi, ni le
Bluetooth « classique », ni la 4G. N'utilisez pas Marauder pour cet usage (il contient des
fonctions d'attaque).

**Essayé sur le vrai matériel** (15/12/2026, hackrf-spectra 0.9.2, esp32 3.3.13, port COM6) :
6 appareils importés dans la zone « chambre 2 ». Le test minimal « bonjour » (partie B) reste
utile pour diagnostiquer un boîtier ou un PC qui ne répond pas.

#### A. Installer Arduino IDE et le paquet ESP32 (une fois)

1. **Arduino IDE 2** : sur arduino.cc, rubrique Software, téléchargez la version Windows et
   installez-la (accepter l'installation des pilotes USB proposée par l'installateur).
2. Ouvrez Arduino IDE, menu **File > Preferences** (Fichier > Préférences). Dans
   « Additional boards manager URLs », collez exactement :
   `https://espressif.github.io/arduino-esp32/package_esp32_index.json`
   puis **OK**.
3. Menu **Tools > Board > Boards Manager** (Outils > Carte > Gestionnaire de cartes). Tapez
   **esp32** dans la recherche. Sur la ligne **esp32 by Espressif Systems**, choisissez dans la
   liste des versions **3.3.13** (une 3.3.x), puis **Install**. Attendez la fin (plusieurs
   minutes).
4. **Surtout pas la version 4.x** : le firmware ne se compile pas avec (la partie Bluetooth a
   changé). Arduino IDE proposera ensuite des mises à jour (« Updates are available for some
   of your boards », ou un bouton **Update** dans le gestionnaire de cartes) : **refusez-les**.
5. Si la 4.0.0 a été installée par erreur : **Tools > Board > Boards Manager**, ligne
   **esp32 by Espressif Systems**, choisissez **3.3.13** dans la liste des versions, puis
   **Install** : la 3.3.13 remplace la 4.0.0.
6. Refusez aussi la **mise à jour d'Arduino IDE** lui-même pendant un essai : faites-la plus
   tard, une fois l'essai terminé.

#### B. Brancher le boîtier et faire le test « bonjour »

1. Le port **USB-C** du M5StickC Plus est sur un **petit côté** du boîtier. Utilisez un câble
   USB-C **de données** (un câble de charge seule ne crée aucun port).
2. Allumez le boîtier (bouton du côté gauche, appui de 2 secondes).
3. Sur le PC, ouvrez le **Gestionnaire de périphériques** de Windows, rubrique
   **Ports (COM et LPT)**. Le boîtier apparaît sous l'un de ces noms, avec son numéro de port :
    - « **USB Serial Port (COMx)** » : circuit FTDI ;
    - un nom contenant « **CH9102** » : circuit WCH (boîtiers plus récents).

    Sans aucune de ces lignes : installez le pilote indiqué sur la page « M5StickC Plus » de
    docs.m5stack.com (FTDI, ou CH9102 selon le modèle), débranchez et rebranchez le boîtier.
    La documentation M5Stack précise qu'il faut parfois installer le pilote deux fois.

4. Dans Arduino IDE : **File > New Sketch** (Fichier > Nouveau croquis). Effacez tout et collez :

```cpp
void setup() {
  Serial.begin(115200);
}

void loop() {
  Serial.println("bonjour");
  delay(1000);
}
```

5. **Tools > Board > esp32 > M5StickCPlus**, puis **Tools > Port** : le port COM vu au point 3.
6. Cliquez sur le bouton **Upload** (la **flèche vers la droite**, en haut à gauche).
   Attendez « **Done uploading** » en bas de la fenêtre.
7. **Tools > Serial Monitor**. En bas à droite du moniteur, choisissez **115200 baud**.
   « bonjour » doit s'afficher une fois par seconde.

| Ce que vous voyez | Ce que cela veut dire |
| --- | --- |
| « bonjour » chaque seconde | Pilote, câble, carte et port sont bons : passez à la partie C |
| Des carrés ou caractères illisibles | Vitesse du moniteur différente de 115200 (en bas à droite), carte autre que M5StickCPlus, ou quelques caractères au redémarrage du boîtier (normal s'ils s'arrêtent) |
| Rien du tout | Mauvais port, ou le croquis n'a pas été téléversé (« Done uploading » absent) |
| Échec du téléversement | Port occupé (moniteur série ou hackrf-spectra ouvert) ; essayez **Tools > Upload Speed > 115200** puis **Upload** |

#### C. Installer le firmware du scanner (une fois)

1. **File > Open** : `C:\hackrf-spectra\firmware\m5stick-scanner\m5stick-scanner.ino`.
2. Vérifiez **Tools > Board** = **M5StickCPlus** et **Tools > Port** = le port du boîtier.
3. **Upload** (la flèche), attendez « **Done uploading** ».
4. **Tools > Serial Monitor**, **115200 baud**, puis appuyez une fois sur le bouton du côté
   gauche du boîtier pour revoir le démarrage. Vous devez lire :

   ```
   m5stick-scanner : demarrage
   m5stick-scanner : cause du dernier redemarrage = mise sous tension
   m5stick-scanner : memoire libre = ... octets
   m5stick-scanner : Wi-Fi pret (scan passif)
   m5stick-scanner : Bluetooth pret (scan passif)
   m5stick-scanner : memoire libre = ... octets
   m5stick-scanner : pret, premier cycle Wi-Fi puis BLE (environ 8 s)
   {"format":"hackrf-spectra-scanner","version":2,"materiel":"M5StickC Plus"}
   ```

   puis des lignes `{"type":"wifi",…}`, `{"type":"ble",…}` et `{"type":"cycle",…}` toutes les
   8 secondes environ. **L'écran et la LED restent éteints** : l'activité ne se voit que dans
   le moniteur série et dans la fenêtre du logiciel. Si les lignes « demarrage » reviennent
   sans cesse, le boîtier redémarre en boucle : la ligne « cause du dernier redemarrage » dit
   pourquoi ; notez-la.
5. **Fermez le moniteur série, puis fermez Arduino IDE** : sinon hackrf-spectra ne peut pas
   ouvrir le port.

**Mise à jour v0.17 : rechargez le firmware** (points 1 à 5). La version 2 (« version »:2
dans la ligne ci-dessus) ajoute l'annonce complète (`"adv":"…"`) dont le logiciel a besoin pour
reconnaître les traceurs. Avec l'ancienne version, le scanner marche mais ne reconnaît aucun
traceur.

Pour revenir au firmware d'origine plus tard, suivez la page « restore factory » du M5StickC
Plus sur docs.m5stack.com.

#### D. Sur place

1. Mission ouverte, zone choisie. Menu **Matériel > Scanner M5StickC Plus en direct…**.
2. Choisissez le port (**Rechercher** si la liste est vide), vérifiez la zone,
   **Démarrer l'écoute**.
3. Lancez en même temps le relevé HackRF. Un cycle dure environ 8 s ; l'écran et la LED du
   boîtier restent éteints : l'activité se voit dans la fenêtre du logiciel, dont la liste se
   remplit (type, MAC, fabricant ou nature de l'adresse, nom, niveau).
4. À la fin du relevé : **Arrêter et importer**, puis **Fermer**. Le journal
   `m5stick_….jsonl` est rangé dans `inventaire/`.
5. Cliquez sur le relevé : les appareils présents s'affichent. Liste blanche comme en 9.1.

#### E. Si ça ne marche pas

| Symptôme | Cause probable |
| --- | --- |
| « port COMx inaccessible » | Moniteur série d'Arduino IDE encore ouvert : fermez Arduino IDE |
| Aucun port dans la liste | Pilote FTDI ou CH9102 absent, câble de charge seule, ou pyserial non installé |
| Aucun appareil après 15 s | Firmware non installé, ou mauvais port : refaites le test « bonjour » (partie B) |
| Erreur de compilation qui parle de BLE | Paquet esp32 en version 4.x : revenez en 3.3.13 (partie A, point 5) |

#### F. Interpréter et fichiers

- **Adresse BLE publique** : le fabricant est connu d'après l'adresse. **Adresse aléatoire** :
  pas de fabricant d'après l'adresse, mais la colonne « Fabricant (annonce Bluetooth) » de
  l'inventaire peut le donner.
- **Traceurs** : la liste met en tête, en rouge, les traceurs reconnus (6.6) ; la mention
  « SÉPARÉ de son propriétaire » est la plus importante. Localisez au niveau (plus le dBm est
  proche de 0, plus il est près), ou avec le mode localisation.
- Un appareil BLE d'un **fabricant de traceurs** (Apple, Samsung, Tile…) non reconnu comme
  traceur, qui n'appartient à aucune personne présente et reste là d'un relevé à l'autre, est
  un **traceur possible**.
- Points d'accès Wi-Fi : même lecture que le Pineapple (9.1, partie F).
- Fichiers : `inventaire/m5stick_….jsonl` (journal brut, ré-importable dans une autre mission
  par « Importer un fichier… ») et `inventaire-appareils.csv` (section 10).

### 9.5 Téléphone avec l'appli WiGLE (Wi-Fi et Bluetooth)

**À quoi il sert en mission.** Le téléphone enregistre les réseaux Wi-Fi et les appareils
Bluetooth qu'il voit ; le fichier exporté est importé dans la mission. Utile pour le Bluetooth,
que le Pineapple et le Coconut ne voient pas. Le téléphone **émet** (Wi-Fi et Bluetooth
allumés pour scanner) : il sert juste **après** le relevé HackRF, pas pendant. WiGLE ne dit pas
si une adresse BLE est publique ou aléatoire. Les antennes-relais du fichier sont écartées.

**Pas encore essayé sur le vrai matériel.**

1. Faites le relevé HackRF de la pièce, téléphone en mode avion.
2. Sur le téléphone : activez la localisation, le Wi-Fi et le Bluetooth, ouvrez WiGLE et
   lancez le scan dans la pièce pendant 2 à 3 minutes. Puis remettez le téléphone en mode avion.
3. Dans WiGLE : **Base de données > Exporter le parcours vers CSV**. Copiez le fichier sur le
   PC (câble USB).
4. Dans le logiciel : menu **Matériel > Importer un fichier (Pineapple, Coconut, WiGLE,
   M5StickC)…**, choisissez le CSV, la zone, écart d'horloge **0 s** (WiGLE écrit ses heures
   en temps universel, le logiciel en tient compte), **OK**.
5. Réglez « Présent si vu » pour couvrir le délai, puis cliquez sur le relevé : les appareils
   présents s'affichent. Liste blanche comme en 9.1.

**Interpréter et fichiers.** Même lecture que le M5StickC pour le Bluetooth (9.4, partie D) et
que le Pineapple pour le Wi-Fi (9.1, partie F). Les lignes « antennes-relais » du fichier sont
les antennes de l'opérateur : le logiciel les écarte. Le CSV importé est copié dans
`inventaire/`, les appareils vont dans `inventaire-appareils.csv` (section 10).

### 9.6 PortaPack seul : capture IQ relue au bureau

**À quoi il sert en mission.** Sans PC (véhicule, lieu où le PC est gênant), l'appli
**Capture** du PortaPack enregistre un morceau de spectre sur la carte SD. Au bureau, le
logiciel rejoue ce fichier comme si le HackRF recevait : spectre, waterfall, niveau. Utile pour
garder une trace d'un signal suspect pour le rapport. Le fichier n'est jamais modifié.
La loi interdit d'écouter le contenu des communications d'autrui : le niveau et la forme du
signal suffisent.

**Pas encore essayé sur le vrai matériel.**

#### A. Sur le terrain

1. Sur le H4M (sans le PC) : **Receive > Capture**.
2. Fréquence du signal suspect, débit (**Rate**) 500k, format **C16**.
3. Bouton d'enregistrement, attendez 10 à 30 secondes, arrêtez. Notez la pièce et l'heure.

#### B. Au bureau

1. H4M éteint, retirez la carte microSD et insérez-la dans le PC.
2. Dans le dossier `CAPTURES`, copiez **les deux** fichiers de même nom, par exemple
   `BBD_0001.C16` **et** `BBD_0001.TXT` (sans le `.TXT`, le logiciel refuse le fichier).
3. Dans le logiciel : « Source » = « Capture IQ (carte SD du PortaPack) » (ou menu
   **Matériel > Capture IQ du PortaPack (carte SD)…**), puis
   **Choisir la capture (.C16 / .C8)…**.
4. « Mode » = « Zoom (temps réel, 20 MHz max) », **Démarrer**. En bas : « Relecture … s / … s » ;
   la lecture recommence au début à la fin. Le mode balayage ne s'applique pas à une capture.

#### C. Interpréter et fichiers

- **Raie fine et stable** : porteuse continue (micro analogique FM, émetteur permanent).
  **Bloc large** de 10 à 20 MHz : vidéo analogique ou Wi-Fi. **Traits courts et répétés** sur
  le waterfall : salves (télécommande, capteur, téléphone, balise).
- Le niveau se mesure comme en direct (clic sur le signal) ; il ne se compare qu'à une autre
  capture faite avec les mêmes réglages du PortaPack.
- Le logiciel ne crée aucun fichier pour une capture. Copiez vous-même le `.C16` et le `.TXT`
  dans le dossier de la mission (par exemple un sous-dossier `captures`) et notez la pièce et
  l'heure : c'est la trace du signal pour le rapport.

### 9.7 Émissions : porteuse, balayage, signal de test, Flipper, balise M5StickC ou ESP32 (bandes libres)

Courte porteuse non modulée émise par le HackRF pour réveiller un objet qui sort de veille
dès qu'il capte de l'énergie radio sur sa fréquence. Procédure complète :
`docs/stimulation.md`.

**Garde-fous du logiciel.** Case d'avertissement à cocher à chaque ouverture ; fréquences
limitées aux bandes libres ci-dessous ; ampli RF toujours coupé, gain 30 dB au plus
(−13 dBm, 0,05 mW, au plus) ; 30 s au plus par émission ; temps d'émission par heure compté
et bloqué au-delà du coefficient d'utilisation (Arcep, décision 2014-1263 modifiée).

| Bande | Limite | Par heure |
| --- | --- | --- |
| 433,050–434,790 MHz | 10 mW PAR, 10 % | 360 s |
| 434,040–434,790 MHz | 10 mW PAR, 100 % (canal ≤ 25 kHz) | sans limite |
| 868,000–868,600 MHz | 25 mW PAR, 1 % | 36 s |
| 869,400–869,650 MHz | 500 mW PAR, 10 % | 360 s |
| 869,700–870,000 MHz | 25 mW PAR, 1 % | 36 s |
| 2400–2483,5 MHz | 10 mW PIRE | sans limite |

**Sur place.**

1. Référence et contrôle de la pièce faits, balayage sur une plage qui couvre la bande
   (420–440 MHz pour 433 ; 863–883 MHz pour 868 ; 2400–2490 MHz pour 2,4 GHz).
2. Relevé CONTROLE lancé dans la zone.
3. « Stimulation » > « Porteuse de réveil HackRF », cochez la case, choisissez la bande.
4. 5 s, gain 15 dB. « Émettre la porteuse » : la réception s'arrête (le HackRF ne reçoit
   pas et n'émet pas en même temps), la porteuse part, la réception reprend seule.
5. Une raie rouge qui apparaît juste après chaque émission est suspecte. Recommencez 2 ou
   3 fois ; sans réaction, montez le gain par pas de 5 dB jusqu'à 30.
6. Si un appareil du client réagit (portail, volet, alarme) : arrêtez, notez-le, liste blanche.

**Balayage de porteuses** (« Stimulation » > « Balayage de porteuses ») : plusieurs
fréquences des bandes libres à la suite, 3 s chacune par défaut, avec 10 s d'écoute après
chaque porteuse (la réception est relancée seule). Par défaut 433,920 et 868,300 MHz,
2 tours. Le logiciel affiche le temps d'émission demandé par bande et **refuse le balayage
entier** s'il dépasse ce qui reste sur l'heure (868 MHz : 36 s par heure). Une raie rouge
qui apparaît pendant l'écoute qui suit toujours la même fréquence désigne la bande de l'objet.

**Signal de test d'antenne** (« Stimulation » > « Signal de test d'antenne ») : porteuse
continue ou hachée (0,5 s / 0,5 s par défaut), 20 s, mêmes bandes et mêmes limites. Le
HackRF ne reçoit pas son propre signal : recevez-le au Flipper Zero (panneau Sub-GHz, mode
« Niveau (RSSI) », même fréquence). Sert à vérifier un récepteur et son antenne sur un
émetteur connu, à mesurer l'affaiblissement d'un mur ou d'une porte, à s'entraîner à la
localisation. Notez gain et puissance estimée avec le niveau reçu.

**Porteuse Flipper Zero** (« Stimulation » > « Porteuse de réveil Flipper Zero ») : le Flipper
émet pendant que le HackRF **continue de recevoir** (balayage 860–875 MHz). Mode Debug du
Flipper, panneau Flipper du logiciel et appli Sub-GHz fermés. Seulement 868–870 MHz : la
puissance du Flipper (environ 12 dBm d'après son firmware) dépasse les 10 mW de la bande
433 MHz. 30 s au plus, 36 s par heure en 868,0–868,6 MHz, compté à part du HackRF. Si le
Flipper refuse (région, Debug), rien n'est émis : prenez la porteuse HackRF.

**Balise de test M5StickC ou ESP32** (« Stimulation » > « Balise de test M5StickC / ESP32 ») :
firmware `firmware/m5stick-balise` (téléversement comme en 9.4, à la place du scanner) ou, sur
une carte ESP32 D1 Mini, `firmware/esp32-balise` (14.5) ; sur une carte ESP32-C5,
`firmware/esp32c5-balise` (9.9), qui propose aussi le Wi-Fi **5 GHz** (canal 36). Point d'accès
Wi-Fi et/ou annonces Bluetooth « OSE-TEST-xxxx », 2 dBm / 0 dBm, 1 à 30 min, LED rouge
allumée. Pour vérifier que le Pineapple et WiGLE la retrouvent, et s'entraîner au mode
localisation. Ses adresses sont dans `stimulations.csv` : ne pas la confondre avec un
appareil du client.

---

### 9.8 Analyse approfondie d'un signal suspect (réception seule)

Détails, exemples et limites : `docs/analyse-approfondie.md`.

#### A. Test de corrélation acoustique : ce signal est-il un micro ?

Le PC joue un son haché selon un motif tiré au hasard ; le logiciel cherche ce motif dans le
son démodulé et dans le niveau radio du signal suspect.

1. Mode zoom sur le signal, panneau d'écoute « Activer », mode **FM étroite** (micro VHF/UHF,
   babyphone analogique), FM large, AM ou BLU selon le signal.
2. Menu « Stimulation » > « Test de corrélation acoustique (preuve d'un micro)… ».
3. Enceinte ou PC au centre de la pièce, volume d'une conversation. « Lancer le test »,
   silence 20 à 35 s.
4. **Corrélé** (rouge) : l'émetteur retransmet le son de la pièce. Retard de quelques ms =
   analogique ; une seconde ou plus = numérique. **Douteux** : refaire plus près, plus fort,
   63 éléments. **Non corrélé** : le son ne passe pas par ce signal dans ces conditions
   (n'innocente pas un micro hors de portée du son ou à émission différée).
5. Témoin : une station FM doit sortir « Non corrélé ».

Le son démodulé est coupé pendant le test et n'est pas enregistré (seule son énergie par
tranches de 20 ms sert au calcul). Accord écrit du client, comme pour l'écoute. Résultat
noté dans `correlations.csv`. Un micro numérique (DECT, Wi-Fi, 4G) ne se teste que par son
niveau radio, et seulement s'il réagit au son.

#### B. Émetteurs intermittents : ce qui n'émet que par rafales

1. Menu « Affichage » > « Émetteurs intermittents (occupation, maximum) ».
2. Balayage (plage aussi étroite que possible) ou zoom, puis « Observer ». PC et antenne
   immobiles, 15 min au minimum, 1 h pour un micro à rafales soupçonné ; stimulation
   acoustique par salves en même temps si besoin.
3. Courbe rouge : maximum vu ; courbe orange : part du temps où la fréquence est occupée.
4. Liste : **Salve unique** (rouge), **Intermittent** (orange), **Intermittent périodique**
   (jaune), Continu (gris). Regarder d'abord les rouges et orange absents de la référence et
   de la liste blanche. Double-clic : zoom, puis test de corrélation.
5. « Exporter CSV » : `intermittents_<zone>_<date>.csv` dans le dossier de mission.

Classement indicatif : capteurs météo, compteurs, télécommandes et balises émettent aussi par
rafales. Avec un plan large, augmenter « Fusion des absences » (une fréquence n'est revue
qu'à chaque passage du balayage).

### 9.9 Carte ESP32-C5 (scanner Wi-Fi 2,4 / 5 GHz et BLE, ou balise de test 5 GHz)

**À quoi elle sert.** Même rôle que le M5StickC (9.4), avec en plus les **points d'accès Wi-Fi
5 GHz**. Une carte **ESP32-C5-DevKitC-1** (deux ports USB-C) reçoit l'un des deux firmwares
fournis, jamais les deux à la fois :

| Firmware | Ce qu'il fait | Émet-il ? |
| --- | --- | --- |
| `firmware/esp32c5-scanner` | Liste les points d'accès 2,4 et 5 GHz et les appareils BLE, traceurs compris (6.6) | **Non** : utilisable pendant le relevé HackRF |
| `firmware/esp32c5-balise` | Point d'accès « OSE-TEST-xxxx » en 2,4 GHz (canal 6) **ou** 5 GHz (canal 36, 5180 MHz), et/ou annonces Bluetooth | Seulement sur commande du logiciel, 1 à 30 min |

**État : les deux firmwares se compilent (paquet esp32 3.3.13), aucun n'a encore été essayé sur
une carte.** Faites les essais chez vous avant toute mission et notez le message exact de toute
erreur. Limites du scanner : il ne voit pas les téléphones clients Wi-Fi, ni le Bluetooth
« classique », ni la 4G/5G, ni le Wi-Fi 6 GHz.

#### A. Installer un firmware

1. Arduino IDE 2 et paquet **esp32 by Espressif Systems 3.3.13** : comme en 9.4, partie A.
   Rien à refaire si c'est déjà fait pour le M5StickC.
2. Câble USB-C **de données** sur le port de la carte marqué **UART** (pas celui marqué
   « USB »). **Gestionnaire de périphériques > Ports (COM et LPT)** : un nouveau port COM
   apparaît. Sinon, essayez un autre câble, puis le pilote **CP210x** (silabs.com) si le port
   manque toujours.
3. **File > Open** : `C:\hackrf-spectra\firmware\esp32c5-scanner\esp32c5-scanner.ino`
   (ou `esp32c5-balise\esp32c5-balise.ino`).
4. **Tools > Board > esp32 > ESP32C5 Dev Module**, **Tools > Port** = le port du point 2.
5. **Tools > Partition Scheme > Huge APP (3MB No OTA/1MB SPIFFS)**. **Obligatoire** : avec le
   réglage par défaut, la compilation s'arrête sur « Sketch too big ». Laissez le reste.
6. **Upload** (la flèche), attendez « **Done uploading** ». En cas de « Failed to connect » :
   tenez le bouton **Boot**, appuyez brièvement sur **Reset**, relâchez **Boot**, recommencez.
7. **Tools > Serial Monitor**, **115200 baud**, bouton **Reset**. Vous devez lire :
    - scanner : `esp32c5-scanner : Wi-Fi 2,4 et 5 GHz pret (scan passif)`, puis
      `{"format":"hackrf-spectra-scanner","version":2,"materiel":"ESP32-C5"}` et des lignes
      `{"type":"wifi",…}` ; un `"ch"` de 36 ou plus est un réseau 5 GHz ;
    - balise : `{"format":"hackrf-spectra-balise",…,"materiel":"ESP32-C5",…,"wifi5_canal":36}`,
      LED éteinte. Notez le nom et les deux adresses sur une étiquette collée sur la carte.
8. **Fermez le moniteur série et Arduino IDE.**

#### B. Scanner : sur place

Comme le M5StickC (9.4, partie D) : **Matériel > Scanner M5StickC Plus ou ESP32-C5 en
direct…**, port, zone, **Démarrer l'écoute**, puis **Arrêter et importer**. Un cycle dure environ
10 s. Journal : `inventaire/esp32c5_….jsonl`. La carte sert aussi de source au mode localisation.
Premier essai : votre box ou votre téléphone en partage de connexion 5 GHz doit apparaître avec
son canal.

#### C. Balise : essai de détection en 5 GHz

1. Pièce d'essai à vous, **en intérieur**, REF faite avant (plan « Complément 4G/5G et Wi-Fi
   5 GHz »). Voir « Avant tout essai » en section 14.
2. **Stimulation > Balise de test M5StickC / ESP32**, cochez l'avertissement, port de la carte,
   **Connecter**. Émission **« Wi-Fi 5 GHz, canal 36 (ESP32-C5) »**, 10 min, **Allumer la balise**.
   La LED de la carte passe au **rouge** ; bandeau « BALISE ESP32-C5 EN COURS ».
3. Attendu : activité au HackRF autour de **5180 MHz** (balayage 5150–5250 MHz), réseau
   « OSE-TEST-… » dans la liste Wi-Fi d'un téléphone 5 GHz ou dans WiGLE. Le M5StickC ne la voit
   **pas** : il n'a pas le 5 GHz.
4. **Éteindre** à la fin. `stimulations.csv` contient la ligne « Balise ESP32-C5 ».

**Pourquoi le canal 36.** La bande 5150–5250 MHz est libre jusqu'à 200 mW PIRE, en intérieur et
de façon limitée en extérieur (sans antenne extérieure fixe). Les canaux 52 à 144 exigent la
détection des radars (DFS), que l'ESP32-C5 ne fait pas en point d'accès : le firmware ne les
propose pas. La puissance est réglée à 2 dBm (environ 1,6 mW), valeur demandée à la puce et non
mesurée. Le firmware relit canal et puissance au démarrage et coupe l'émission en cas d'écart.

### 9.10 Kismet (inventaire Wi-Fi par un Raspberry Pi ou un PC Linux, facultatif)

**À quoi il sert.** Kismet est un logiciel libre d'écoute Wi-Fi. Avec un adaptateur 2,4 / 5 GHz, il
liste les points d'accès **et les appareils clients** des deux bandes, ce que ni le M5StickC ni
l'ESP32-C5 ne font. Il ne voit ni micro analogique, ni GSM/4G : cela reste le rôle du HackRF.

**État : facultatif, matériel non acheté.** L'import a été vérifié sur un vrai serveur Kismet
(2026-10-R1) nourri de captures **simulées**, jamais avec un adaptateur Wi-Fi ni sur un Raspberry
Pi. Faites l'essai chez vous avant toute mission.

**Il faut** un Raspberry Pi ou un PC démarré sous Linux (sous Windows, Kismet ne capture pas le
Wi-Fi local) et un adaptateur USB en mode écoute, par exemple l'Alfa AWUS036ACM.

#### A. Sur place

1. Coupez le Wi-Fi et le Bluetooth **intégrés** du Pi : ils émettraient pendant le relevé HackRF.
2. Reliez le Pi au PC par un **câble Ethernet**, jamais par le réseau du client : la liaison n'est
   pas chiffrée. L'interface de Kismet doit s'ouvrir dans le navigateur, port **2501**.
3. Mission ouverte, zone choisie : **Matériel > Kismet en direct (Raspberry Pi ou PC Linux)…**.
   Adresse du Pi, identifiant et mot de passe de Kismet (ou une clé d'API « readonly »), durée 120 s
   ou plus.
4. Démarrez le relevé HackRF, puis **Lancer l'écoute**. À la fin, les appareils entendus sont
   importés dans la zone. L'horloge du Pi est comparée à celle du PC et corrigée.

#### B. Par fichier

Lancez Kismet **une fois par pièce**, arrêtez-le, copiez son fichier `.kismet`, puis **Matériel >
Importer un fichier…** : zone, et écart d'horloge en secondes (un Pi sans Internet ni pile
d'horloge n'est pas à l'heure). Le fichier est **plus précis** que le direct : chaque trame est datée.

#### C. Interpréter

- Points d'accès et pistes : même lecture que le Pineapple (9.1, partie F) ; traceurs : 6.6.
- Le compte rendu indique les appareils **filaires** vus derrière une box et les adresses citées
  mais jamais reçues : ils sont écartés, car ils n'émettent pas dans la pièce.
- En direct, « vu à » peut être prolongé par la box qui relaie les trames d'un client. En cas de
  doute sur l'heure d'un client, utilisez le fichier `.kismet`.

Détails et préparation du Pi : `docs/kismet.md`.

---

## 10. Les fichiers de la mission : où ils sont, à quoi ils servent

Tout est dans le **dossier de la mission**, choisi à sa création (sur la clé chiffrée). Pour
l'ouvrir : bouton « Ouvrir le dossier » du panneau Mission. Les fichiers marqués « tableur »
utilisent le séparateur « ; » et s'ouvrent par double-clic dans Excel ou OpenOffice. Ne
modifiez pas les fichiers de `releves/` et `inventaire/` : leur empreinte SHA-256 sert de preuve.

| Fichier | Où | Contenu | À quoi il sert |
| --- | --- | --- | --- |
| `mission.json` | racine | Fiche, zones, liste blanche, liste des relevés, pièces déclarées sans téléphone actif (heure) | Rouvrir la mission (« Ouvrir une mission… ») ; ne pas modifier à la main |
| `…_REF_hhmmss.png` (et `_CTRL_`, `_FINAL_`, `_LOC_`) | `releves/` | Image du relevé : crête, référence en vert, signaux classés | Illustration du rapport ; importée dans Intelliris |
| `…_REF_hhmmss.csv` | `releves/` | Crête du relevé, format `hackrf_sweep` (séparateur virgule, une ligne par tranche de 5 MHz) | **Comparaison** : référence du contrôle suivant (« Autre référence (hors site, mission précédente)… » ou « Afficher une référence… ») ; importé dans Intelliris. Pas fait pour le tableur |
| `…_brut.csv` | `releves/` | Tous les balayages du relevé | Archive pour une analyse fine ; non exporté |
| `synthese-signaux.csv` | racine | Tableur : Zone ; Type ; Début ; Fin ; Fréquence (MHz) ; Niveau (dB) ; Statut ; Commentaire ; Antenne ; Réglages ; Image ; Données ; Appareils Wi-Fi / Bluetooth présents | **Rapport** : trier par Statut (SUSPECT d'abord), filtrer par Zone ; tableau des signaux par pièce |
| `inventaire-appareils.csv` | racine | Tableur : Technologie ; Adresse MAC ; Type d'adresse ; Fabricant (préfixe MAC) ; Fabricant (annonce Bluetooth) ; Noms / SSID ; Zones ; Sources ; Premier vu ; Dernier vu ; Meilleur signal (dBm) ; Fréquences (MHz) ; Observations ; Liste blanche ; Piste (indicatif) | **Rapport** et **liste blanche** : filtrer « Liste blanche » vide pour voir les appareils non expliqués |
| fichiers importés et `inventaire.json` | `inventaire/` | Copies des scans Pineapple, Coconut, M5StickC, WiGLE, Kismet | Preuve et ré-import ; ne pas modifier |
| `flipper-balayage.csv`, `flipper-subghz.csv`, `flipper-rfid.csv` | racine | Tableurs du Flipper (section 9.2, partie D) | Rapport, liste blanche, comparaison avec la visite suivante |
| `stimulations.csv` | racine | Tableur : Date et heure ; Zone ; Type (Acoustique, Séquence sonore, Porteuse HackRF, Balayage de porteuses, Signal de test HackRF, Porteuse Flipper, Balise M5StickC) ; Détail ; Durée (s) | **Rapport** : prouver quand et comment chaque pièce a été stimulée |
| `correlations.csv` | racine | Tableur : Date et heure ; Zone ; Fréquence (MHz) ; Mode ; Son joué ; verdict, corrélation, retard (s) et probabilité pour le son puis pour le niveau radio | **Rapport** : preuve qu'un émetteur retransmet le son de la pièce (section 9.8) |
| `intermittents_<zone>_<date>.csv` | racine | Tableur : paramètres de l'observation, puis Fréquence ; Classement ; Occupation (%) ; Rafales ; durées et intervalle des rafales ; Crête ; Largeur ; Première ; Dernière | **Rapport** : émetteurs vus par rafales pendant une longue observation (section 9.8) |
| `surveillance.csv` | racine | Tableur : Début ; Fin ; Type (Début de surveillance, Référence, Contrôle, Fin de surveillance) ; Zone ; Relevé ; Signaux ; Nouveaux / suspects ; Remarque | **Rapport** de la surveillance automatique (section 12) : une ligne par balayage, erreurs comprises |
| `comparaison-controle-precedent.csv` | racine | Tableur : Pièce ; Catégorie ; Statut ; Élément ; Avant ; Maintenant ; Écart ; Commentaire | **Rapport** : ce qui a changé depuis le contrôle précédent chez ce client (section 13.1) |
| `liste-controle.csv` | racine | Tableur : Pièce ; Étape ; État ; Automatique ; Preuve ou note ; Coché le | **Rapport** : étapes faites par pièce (section 13.3) |
| `paquet-intelliris_…` | racine | Manifeste (relevés et détections), PNG et CSV de crête des relevés | Import dans Intelliris (étape 10 du déroulé) |

**Au contrôle suivant chez le même client.** Gardez le dossier de mission, et créez la
nouvelle mission **dans le même dossier « Missions »** : le logiciel retrouve seul le contrôle
précédent (section 13.1). « Reprendre la liste d'une autre mission… » pour la liste blanche.
Mêmes gains et plans de balayage que la fois précédente ; si l'antenne change, renseignez les
profils d'antenne (section 13.2).

**Dans Intelliris.** Le paquet contient les relevés (PNG et CSV de crête) et les détections
Wi-Fi, Bluetooth et Sub-GHz (appareils de l'inventaire, télécommandes du Flipper) ; les
appareils présents apparaissent aussi dans le commentaire des signaux. `synthese-signaux.csv`,
`inventaire-appareils.csv`, `flipper-balayage.csv`, `flipper-rfid.csv`, `stimulations.csv`, `correlations.csv` et `intermittents_…csv` sont à joindre à la
main au dossier si le rapport en a besoin.

## 11. Récapitulatif des bandes (France)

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

## 12. Surveillance automatique (pièce laissée sans opérateur)

Pour une pièce qu'on ne peut pas surveiller sur place : le matériel est posé discrètement,
le logiciel fait seul une empreinte de référence, puis des balayages de contrôle comparés à
elle, à l'heure choisie ou toutes les X heures. Réception seule : rien n'est émis. Seul le
HackRF est piloté (Flipper, M5StickC et Pineapple ne font pas de balayage programmé).

### 12.1 Préparer (au bureau, une fois par PC)

1. **Tester la veille du PC**, si vous voulez qu'il dorme entre deux balayages. Dans une
   invite de commandes, `powercfg /a` indique le type de veille : « Veille (S3) » se réveille
   en général bien par minuterie ; « Veille (S0 Faible consommation) » (veille moderne) n'est
   pas garantie par Microsoft. Activez « Autoriser les minuteurs de réveil » (Options
   d'alimentation > Modifier les paramètres du mode > Paramètres d'alimentation avancés >
   Veille), sur secteur ET sur batterie. Puis, dans la fenêtre de surveillance, bouton
   **Tester le réveil (veille de 2 minutes)** : ne touchez à rien ; le message doit dire
   « le réveil programmé fonctionne ». Sinon, gardez toujours « PC allumé en continu ».
2. **Mesurer la consommation** de l'ensemble (PC écran éteint + hub + H4M) pendant une
   surveillance d'essai d'une heure (testeur USB, écran de la station d'énergie ou
   `powercfg /batteryreport`). C'est elle qui dimensionne l'accu.
3. **Vérifier le bruit** de la station d'énergie une nuit chez vous si vous en utilisez une.

### 12.2 Sur place, avant de partir

1. Mission ouverte, HackRF branché, source « HackRF One », mode « Balayage large bande ».
2. **Gains** réglés comme pour un relevé normal (section 3). Ils restent les mêmes pour la
   référence et tous les contrôles.
3. **Antenne** au centre de la pièce, en hauteur, loin des masses métalliques. Si l'ampli
   externe 20 dB est branché, cochez « Ampli externe 20 dB branché » dans le panneau Mission.
4. **Station d'énergie, hub et PC déjà allumés** pendant la référence, exactement comme
   pendant les contrôles (leur Wi-Fi/Bluetooth éventuel est ainsi dans la référence).
5. Réglages Windows : capot sur « Ne rien faire » (sinon le portable fermé se met en veille
   quoi qu'il arrive ; fait tout seul en mode discret, 12.6) ; Paramètres > Windows Update > « Suspendre les mises à jour » (un
   redémarrage arrêterait la surveillance) ; son coupé ; luminosité au minimum.
6. **Essai de portée** (conseillé) : surveillance courte, toutes les bandes, 10 s par
   fenêtre, contrôle après 0 h 05 ; pendant tout le contrôle, restez en appel avec votre
   téléphone dans le coin le plus éloigné. Le contrôle doit montrer l'appel en rouge dans
   une bande mobile montante. Sinon : rapprochez l'antenne ou activez l'ampli interne.
7. Lancez la vraie surveillance (12.3), vérifiez que la fenêtre indique « Référence en
   cours », puis quittez la pièce.

### 12.3 La fenêtre « Surveillance automatique » et ses options

Menu **Surveillance > Surveillance automatique…** (Ctrl+Maj+S). La fenêtre peut rester
ouverte ; la barre d'état du logiciel rappelle l'heure du prochain balayage.

| Option | Choix possibles | Conseil |
| --- | --- | --- |
| Pièce (zone) | Une zone de la mission ou un nouveau nom | Le nom figure dans chaque relevé et dans le journal |
| Antenne | Liste du panneau Mission, modifiable | Notée dans les relevés |
| Bandes | **Toutes les bandes à risque** : fiche T6 + complément 4G/5G (36 fenêtres) ; fiche T6 seule (22) ; complément 4G/5G et Wi-Fi 5 GHz seul (14) ; vue d'ensemble 1–6000 MHz (1 fenêtre, cases de 250 kHz) | Garder « toutes les bandes ». La vue d'ensemble est plus rapide mais moins sensible aux émetteurs faibles et étroits |
| Durée par fenêtre | 10 s, 20 s, **30 s**, 1 min, 2 min | 30 s ≈ 18 min par balayage complet. Plus long = plus de chances de voir un émetteur intermittent (micro VOX, balise) |
| Référence | **Nouvelle empreinte maintenant** ; reprendre l'empreinte déjà faite dans cette pièce | Nouvelle empreinte si le matériel vient d'être posé à sa place définitive |
| Contrôle après | 0 à 336 h et 0 à 59 min | Délai entre la FIN de la référence et le premier contrôle |
| Puis répéter toutes les | 0,5 à 72 h, si la case est cochée | Doit être plus long qu'un balayage complet ; cadence fixe à partir du premier contrôle |
| Jusqu'au | Date et heure | Dernier contrôle possible. Le résumé sous les options donne le nombre de contrôles prévus |
| Énergie | **PC allumé en continu (écran éteint)** ; PC en veille entre deux balayages, réveil programmé | Veille seulement après un test de réveil réussi (12.1). En veille, le PC se réveille 90 s avant le balayage ; sans veille prévue de plus de 10 min, il reste allumé |
| Discrétion | Mode discret (case) | PC verrouillé et écran éteint 15 s après le départ, capot rabattable, écran du PortaPack et LED USB/RX éteints : voir 12.6 |

Boutons : **Démarrer la surveillance** ; **Arrêter** (le balayage en cours est enregistré) ;
**Tester le réveil**. La zone de texte du bas donne le journal de la séance.

Ce que fait le logiciel, sans aucune fenêtre d'erreur :

- passe en mode balayage, démarre le HackRF, fait la référence fenêtre par fenêtre, puis
  **ferme le HackRF** jusqu'au contrôle suivant ;
- en mode « veille » : programme le réveil, attend 60 s puis met le PC en veille ; le garde
  éveillé à partir de 3 minutes avant le balayage ;
- si le HackRF ne répond pas : 3 essais à 30 s d'intervalle, puis l'échec est noté au journal
  et le contrôle suivant est attendu (si c'est la référence qui échoue, la surveillance
  s'arrête) ;
- si la réception se coupe pendant un balayage : ce qui a été reçu est enregistré, noté
  « interrompu » ;
- contrôle manqué (PC resté en veille) : fait dès le réveil ; si plusieurs sont manqués, un
  seul est fait, puis la cadence prévue reprend.

### 12.4 Au retour

1. Le journal de la fenêtre se termine par « Surveillance terminée », sinon la fenêtre affiche
   le prochain contrôle : cliquez alors **Arrêter**.
2. Liste des relevés du panneau Mission : une référence et les contrôles de la pièce. Les
   **nouveaux signaux sont en rouge** (« NOUVEAU / suspect »), comme à l'étape 5 du déroulé.
3. Ouvrez `surveillance.csv` (section 10) : une ligne par balayage avec le nombre de
   nouveaux signaux. Une ligne avec « échec » ou « interrompu » signale un trou de
   surveillance à mentionner dans le rapport.
4. Un signal rouge : vérifiez d'abord qu'il ne vient pas d'un appareil légitime (téléphone
   de l'occupant, box), puis localisez-le (section 7).

### 12.5 Énergie, hub, accu et ampli : l'essentiel

- **Hub USB alimenté** indispensable avec plusieurs appareils : le HackRF demande 500 mA, tout
  ce que fournit un port USB 2.0. Le Pineapple (2 A au moins) garde sa propre alimentation.
- **Autonomie** : heures ≈ énergie utilisable (Wh) ÷ consommation de l'ensemble (W). C'est le
  PC qui consomme le plus.
- **Station d'énergie 220 V (EcoFlow…)** : branchez le PC en **USB-C** plutôt que sur la
  prise 220 V (l'onduleur consomme à vide) ; réglez les arrêts automatiques de la station sur
  « toujours allumé » dans son application ; ventilateur parfois actif en permanence.
  Exemple pour 15 W en USB-C : River 3 (210 Wh mesurés) ≈ 14 h, Delta 3 Plus (910 Wh
  mesurés) ≈ 60 h.
- **Ampli** : il ne remplace pas la proximité. Il amplifie aussi le bruit et les signaux forts
  voisins (saturation, fausses alertes). Utile surtout pour compenser un long câble entre
  l'antenne et le HackRF. Référence et contrôles toujours avec la même configuration. Le LNA
  externe alimenté en USB se branche sur le hub alimenté ; mode d'emploi en 13.6.

Détails et sources : `docs/surveillance-automatique.md`.

### 12.6 Mode discret (rien de visible dans la pièce)

Case **Mode discret** de la fenêtre. Avant : mot de passe ou code PIN sur le compte Windows
(sans eux le verrouillage ne protège rien), « Ne pas déranger » activé, son coupé,
rétroéclairage du clavier coupé (touche Fn).

1. Cochez **Mode discret**, puis **Démarrer la surveillance**.
2. Le logiciel met tout de suite le capot sur « Ne rien faire » (ancien réglage noté, remis
   à l'arrêt). Vous avez **15 s** pour vérifier « Référence en cours » et rabattre le capot.
3. À 15 s : **session verrouillée**, puis **écran éteint**. La surveillance continue.
4. À chaque balayage : **écran du PortaPack et LED USB/RX du HackRF éteints**.
5. Au retour : ouvrez le capot, mot de passe ou PIN, **Arrêter**.

Restent allumés, car câblés sur l'alimentation (aucun logiciel ne les coupe) : voyants
d'alimentation et de charge du PC, **LED 3V3, 1V8 et RF du HackRF**. Masquez-les avec un
**adhésif opaque** noir, ou posez le H4M face cachée (jamais dans une boîte métallique).
**Débranchez** Flipper (voyant de charge), M5StickC et Pineapple : ils ne servent pas à la
surveillance. Capot fermé, le PC chauffe plus : à plat, aérations dégagées. En option
« veille », refaites le test de réveil capot fermé.

Détails, limites et sources : `docs/mode-discret.md`.

---

## 13. Contrôle précédent, profils d'antenne, liste de contrôle et tests du matériel

### 13.1 Comparer avec le contrôle précédent chez le même client

1. Panneau Mission, section « Contrôle précédent chez ce client » : vérifiez « Client / site »
   (même nom que la dernière fois ; majuscules et accents ignorés). La ligne dessous dit quel
   contrôle a été trouvé. Sinon : « Choisir… » et le `mission.json` du contrôle précédent.
2. Après chaque relevé, le résumé de la pièce s'affiche sous « Démarrer le relevé » :
   signaux RF et appareils Wi-Fi / Bluetooth **nouveaux depuis le contrôle précédent**.
3. « Référence : relevé du contrôle précédent pour cette zone » : la courbe verte devient le
   balayage final de la même pièce la dernière fois ; le rouge montre ce qui est apparu depuis.
4. En fin de mission : « Comparer au contrôle précédent » : tableau par pièce (rouge =
   nouveau, orange = réglages ou antennes différents, gris = disparu), écrit dans
   `comparaison-controle-precedent.csv`.

Nouveau ne veut pas dire micro : nouvelle box, nouveau voisin, téléphone oublié… à vérifier
comme un signal rouge (sections 6 et 7).

### 13.2 Profils d'antenne

Menu « Matériel > Profils d'antenne (gain par bande)… » ou bouton « Profils… » à côté de
« Antenne ». Une bande par ligne, en MHz : `2400-2500 3`. Prenez **une seule convention** : soit
les dBi du constructeur pour toutes, soit la télescopique = 0 dB et les autres par rapport à elle.

Étalonner une antenne sans fiche (une fois, au bureau) :

1. Mode balayage, plage large (par exemple 80–2700 MHz), mêmes gains pour les deux relevés.
2. Relevé avec l'antenne de référence (télescopique), puis, au même endroit, relevé avec
   l'antenne à étalonner (bon nom dans « Antenne »).
3. Fenêtre « Profils d'antenne » : choisissez les deux relevés, « Calculer les gains », puis
   « Ajouter ces bandes au profil affiché ». Précision : quelques dB.

Ensuite, si la référence a été faite avec une autre antenne que celle choisie, la courbe verte
est corrigée d'office ; sans profil, « Comparaison faussée » s'affiche en rouge.

### 13.3 Liste de contrôle par pièce

Onglet « Liste de contrôle » (à côté de Mission OSE). Chaque pièce a ses 10 étapes (préparation,
empreinte, liste blanche, contrôle, inventaire Wi-Fi / Bluetooth, Flipper, provocation, fouille
physique, signaux nouveaux traités, final). Celles marquées « (auto) » se cochent seules d'après
les fichiers de la mission ; les autres : double-clic, ou « Fait » / « Sans objet » / « Note… ».
Le titre de l'onglet donne l'avancement (%). « Écrire liste-controle.csv » pour le rapport.

Détails : `docs/suivi-client.md`.

### 13.4 Test d'antennes et étalonnage (au bureau, avant la première mission)

But : savoir **quelles bandes chaque antenne reçoit vraiment** (y compris l'antenne non
identifiée) et remplir les profils d'antenne en une seule séance. Réception seule : rien n'est
émis. Le logiciel s'appuie sur les émetteurs présents partout (FM, DAB+, TNT, relais 4G/5G
descendants, DECT, Wi-Fi 2,4 et 5 GHz).

1. Près d'une fenêtre, HackRF posé à plat, câble USB qui ne bouge plus. Menu
   « Matériel > Test d'antennes (bandes couvertes)… ».
2. « Préparer le balayage 70–6000 MHz » (cases de 1 MHz, réception lancée). Gains fixes pour
   toute la séance : LNA 32, VGA 20, **ampli coupé** conseillé (pas de saturation sur la FM).
3. **Témoin** : retirez l'antenne (connecteur nu ou bouchon 50 Ω), « Antenne » = « Sans antenne
   (témoin) », « Mesurer cette antenne » (30 s). Ne touchez à rien pendant la mesure.
4. Vissez la première antenne, choisissez son nom, « Mesurer cette antenne ». Recommencez pour
   chaque antenne, **au même endroit et dans la même position** (verticale).
5. Lisez le tableau (une ligne par bande, une colonne par antenne) :
   - **Bonne** (vert) : au moins 10 dB au-dessus du bruit et à moins de 6 dB de la meilleure ;
   - **Moyenne** (jaune) : reçoit, mais nettement moins bien que la meilleure ;
   - **Faible / Aucun apport** (rouge) : à peine mieux que sans antenne, ou très en dessous ;
   - **Pas d'émetteur ambiant** (gris) : rien à mesurer ici, aucune conclusion.
   La ligne de résumé donne, pour chaque antenne, la plage où elle reçoit bien.
6. « Exporter (CSV + image) » : dossier `tests-antennes/` de la mission ouverte (sinon au choix).
   Gardez-le : c'est la preuve de l'état du matériel à cette date.
7. **Étalonnage** : « Référence pour les profils » = la télescopique, puis « Enregistrer dans les
   profils d'antenne ». Chaque autre antenne reçoit son gain relatif dans chaque bande exploitable ;
   les comparaisons de relevés faits avec des antennes différentes sont alors corrigées (13.2).

Limites : ce n'est ni un ROS ni un gain absolu (précision de quelques dB, selon les émetteurs
et les réflexions). Une bande grise (par exemple Wi-Fi 5 GHz haut sans box à proximité) reste
inconnue : refaites le test ailleurs ou faites émettre un appareil à vous dans la bande libre
(section 9.7, signal de test reçu au HackRF ou au Flipper). Refaites le test après un choc,
un connecteur desserré ou un niveau anormalement bas en mission. Détails : `docs/test-antennes.md`.

### 13.5 Test de bruit du PC (au bureau, à la réception d'un PC, avant la première mission)

But : savoir si **le portable pollue les bandes surveillées** (horloges, chargeur, USB 3,
écran) et dans quelles conditions. Une raie du PC peut masquer un micro faible ou passer pour un
émetteur. Aucun fabricant ne publie cette mesure. Réception seule : rien n'est émis.

1. Endroit calme (toujours le même), **PC en mode avion** (Wi-Fi et Bluetooth coupés : sinon on
   mesure ses émissions), antenne télescopique déployée, HackRF sur un câble USB de 1 à 2 m.
   Menu « Matériel > Test de bruit du PC (réception seule)… ».
2. « Préparer le balayage 1–6000 MHz » (cases de 1 MHz, réception lancée). **Gains de mission**
   (LNA 24, VGA 30, ampli coupé), inchangés pendant tout l'essai.
3. Mesurez les conditions dans l'ordre de la liste (30 s chacune, la consigne s'affiche sous la
   liste et la condition suivante est proposée à la fin de chaque mesure) :
   - **Référence** : HackRF à 1–2 m, PC sur batterie, chargeur débranché, au repos ;
   - **PC sur secteur** : chargeur de mission branché (ou la station EcoFlow) ;
   - **Processeur chargé** : la case « Charger le processeur pendant la mesure » est cochée
     d'office ; le logiciel fait calculer le PC pendant 30 s puis s'arrête ;
   - **HackRF près du PC** : posé contre le portable ;
   - **Accessoires branchés** : Flipper, M5StickC, Pineapple, hub…, HackRF à distance ;
   - **Sans antenne (témoin)** : antenne retirée, HackRF près du PC. Ce qui monte encore entre
     par le câble USB ou le boîtier ;
   - **Référence (contrôle)** : la configuration de la référence, refaite à la fin. Elle mesure
     la variation naturelle du site (relais 4G, TNT) ; les seuils sont relevés d'autant.
   L'alimentation détectée (batterie ou secteur) est affichée et notée dans chaque mesure.
4. Lisez les résultats :
   - **courbe** : écart de chaque condition à la référence (moyenne sur 30 s), ligne rouge à +6 dB ;
   - onglet **Par bande** : **Propre** (vert), **Léger** (jaune : plancher remonté de 2 à 6 dB ou
     raie de moins de 10 dB), **Gênant** (rouge : plancher remonté de 6 dB ou plus, ou raie de
     10 dB ou plus) ;
   - onglet **Raies du PC** : fréquence, condition, dépassement, bande, et « Vue aussi dans » (une
     raie présente dans plusieurs conditions est presque sûrement du PC) ;
   - le **verdict** en bas, avec un conseil par condition gênante (rester sur batterie, éloigner
     le HackRF, débrancher les accessoires, éviter les traitements lourds).
5. « Exporter (CSV + image) » : dossier `tests-bruit-pc/` de la mission ouverte (sinon au choix).
   **Notez les raies du PC dans la fiche de mission** : un signal à ces fréquences, de même
   niveau, vient de votre matériel tant que la condition qui le produit est présente.

Achat d'un PC : faites ce test dans les 14 jours (droit de rétractation d'un achat de
particulier ; un achat professionnel n'y donne pas droit d'office). Limites : la mesure porte sur
le bruit permanent ; un bruit qui ne dure que quelques secondes (écriture sur le disque, mise en
veille) peut échapper à la moyenne. Une raie de moins de 6 dB n'est pas signalée. Détails :
`docs/test-bruit-pc.md`.

### 13.6 Amplificateur faible bruit externe (LNA 20 dB, 50 MHz–6 GHz, alimenté en USB)

**Statut : possédé, pas encore essayé.** Faites la procédure d'essai ci-dessous au bureau avant
de l'emporter en mission.

**À quoi il sert.** Un LNA placé **juste après l'antenne** relève tous les signaux de 20 dB
environ avant le HackRF. Le HackRF ajoute son propre bruit ; avec le LNA devant, ce bruit compte
beaucoup moins : le **bruit de fond baisse** et des émetteurs faibles (micro à pile peu
puissant, objet lointain, salve courte) sortent du bruit. Il ne remplace pas la proximité et il
amplifie aussi les signaux forts.

**Quand l'utiliser.**
- Pièce calme (loin des relais, pas de box ni de borne Wi-Fi collée à l'antenne), quand le
  bruit de fond masque les bandes surveillées.
- Long câble entre l'antenne et le HackRF (antenne en hauteur, surveillance) : le LNA, placé
  côté antenne, compense les pertes du câble.
- **Pas** près d'émetteurs forts ni pendant la localisation finale à courte distance : risque
  de saturation (voir plus bas). Pas pendant une émission (section 9.7) : le logiciel la refuse.

**Branchement (HackRF débranché du PC pendant le montage).**
1. Antenne → **entrée** du LNA (repère IN / RF IN) → **sortie** du LNA (OUT / RF OUT) → port
   ANTENNA du HackRF, avec un câble SMA court ou un adaptateur SMA mâle-mâle. Sens inversé :
   le LNA n'amplifie pas et atténue.
2. Alimentation USB du LNA sur le **hub alimenté** ou une batterie, de préférence pas sur le
   même port USB 3 que le HackRF (bruit de l'USB 3 vers 2,4 GHz, section 13.5).
3. Ne laissez jamais le LNA éteint mais branché : sans dérivation, il **atténue** au lieu
   d'amplifier. LNA éteint = retirez-le de la chaîne.
4. L'alimentation d'antenne du HackRF (3,0–3,3 V, 50 mA au plus, commandée par logiciel) reste
   **coupée** : HackRF Spectra ne l'active jamais ; ne l'activez pas depuis le PortaPack ou un
   autre logiciel tant que le LNA est branché (il a sa propre alimentation USB).

**Dans le logiciel.** Panneau « Réglages », section « Gains » : cochez **« LNA externe en amont
(mode faible bruit) »** (même case que « Ampli externe (LNA) 20 dB branché » du panneau Mission).
- Le gain du LNA (20 dB par défaut, réglable) est **déduit** des niveaux affichés, enregistrés,
  comparés et exportés : les niveaux restent ceux de l'antenne, comparables à ceux d'un relevé
  sans LNA. L'axe indique « (LNA déduit) ». Le relevé note `lnaExterneGainDb` et
  `niveauxRamenesAntenne`, et le nom des fichiers prend `-E20`.
- À l'activation, le logiciel **coupe l'ampli RF interne** et **baisse le gain LNA (IF) de
  16 dB** (24 → 8 dB). Point de départ : remontez-le si les signaux restent faibles et
  qu'aucune saturation n'apparaît. En décochant, le gain IF d'avant revient ; l'ampli RF
  interne reste coupé.
- **Saturation** : la limite d'entrée du HackRF est −5 dBm (au-delà, dommage permanent
  possible, documentation Great Scott Gadgets). Avec 20 dB devant, elle est atteinte dès
  **−25 dBm à l'antenne** : un téléphone qui émet à moins d'un mètre, une box ou une borne
  Wi-Fi collée peuvent y arriver. Le logiciel juge la saturation sur le niveau brut, avant
  déduction, et l'affiche (« SATURATION avec le LNA externe »). Dans ce cas : éloignez
  l'antenne, puis débranchez le LNA.
- **Référence et contrôle** : faites-les dans la même configuration. Le gain est déduit, mais
  le bruit de fond diffère : avec le LNA, des signaux faibles apparaissent, que la référence sans
  LNA n'avait pas. Le logiciel le signale dans l'avertissement « Comparaison faussée ».
- Pas de changement de mode pendant un relevé (refusé). Le mode n'est **jamais réactivé seul**
  au démarrage du logiciel, comme l'ampli RF interne.
- « Par bande… » : saisissez le gain mesuré par bande (une ligne « début-fin gain » en MHz,
  par exemple `50-1000 22`) ; hors de ces bandes, le gain unique s'applique.

**Procédure d'essai (au bureau, une fois, puis après un choc).** Réception seule.
1. Antenne télescopique, mode « Balayage large bande », plan « Fiche T6 » ou plage 70–6000 MHz
   en cases de 1 MHz, gains fixes : LNA (IF) 8, VGA 20, ampli RF coupé. Mode LNA **décoché**
   pendant tout l'essai (on veut les niveaux bruts).
2. **Sans LNA** : antenne directement sur le HackRF, 30 s de balayage en « Crête des
   balayages ». Notez le niveau de 4 ou 5 émetteurs stables répartis sur la bande (FM vers
   100 MHz, TNT 470–694 MHz, relais 4G 800 MHz et 1800 MHz, Wi-Fi 2,4 GHz) et le bruit de
   fond. Ou faites un relevé de mission « Essai sans LNA ».
3. **Avec LNA** (alimenté, bon sens IN/OUT), même antenne, même position : même mesure.
4. Écart par émetteur = gain réel du LNA à cette fréquence. Attendez-vous à un gain qui baisse
   vers le haut de la bande (souvent nettement moins de 20 dB vers 5–6 GHz sur ces modules ;
   à vérifier). Un écart nul ou négatif : sens inversé, LNA non alimenté ou défectueux.
5. Reportez les gains mesurés dans « Par bande… » (par exemple `50-1000 22`, `1000-3000 18`,
   `3000-6000 12`, avec VOS valeurs). Vérifiez enfin que le bruit de fond baisse avec le LNA
   (sinon il n'apporte rien sur ce site) et qu'aucune raie nouvelle n'apparaît (oscillation ou
   bruit de l'alimentation USB du LNA : changez de câble ou de port, ou mettez-le sur batterie).
6. Option : refaites le test de bruit du PC (13.5) avec le LNA branché, pour voir si son
   alimentation USB ajoute des raies.

Détails : `docs/lna-externe.md`.

### 13.7 Antennes livrées avec le HackRF (pas encore testées)

Le lot livré avec le HackRF s'ajoute aux antennes en service (section 2). **Aucune n'a encore été
essayée et leurs fréquences ne sont pas indiquées** : leur couverture reste à établir avec le
test d'antennes (13.4), puis à enregistrer dans les profils d'antenne (13.2).

| Antenne (d'après la photo du lot) | Utilisation probable, à confirmer au test |
| --- | --- |
| Fouet souple en caoutchouc, connecteur SMA, à visser directement sur le HackRF | Antenne de poche ; bande à mesurer |
| Base magnétique, brin court coudé, avec câble | Se fixe sur une surface métallique (armoire, véhicule) ; bande à mesurer |
| Base magnétique, brin long avec bobine d'allongement, câble coaxial et SMA | Bobine = antenne prévue pour une bande plutôt basse ; à mesurer |
| Base magnétique, brin vertical, long câble et SMA | Antenne déportée (en hauteur, hors de portée du PC) ; bande à mesurer |
| Télescopique chromée, connecteur SMA | Longueur réglable ; à comparer à la télescopique 40 MHz–6 GHz déjà en service |

Le lot comprend aussi un câble USB. Pour chaque antenne : un nom clair dans la liste
« Antenne » (par exemple « Magnétique bobine (lot HackRF) »), une mesure au test d'antennes au
même endroit et dans la même position que les autres, puis « Enregistrer dans les profils
d'antenne ». Les bases magnétiques et leurs longs câbles éloignent l'antenne du PC (moins de
bruit du PC, 13.5) et la placent en hauteur ; le câble perd du signal, surtout au-dessus de
1 GHz : c'est là que le LNA (13.6), branché côté antenne, est utile.

---

## 14. Essais de détection avec des implants de test (Hak5, O.MG, kit bon marché)

But : vérifier, **chez vous ou au bureau, sur votre propre matériel**, que la chaîne de détection
fonctionne (HackRF, Pineapple, M5StickC, alertes, localisation) et chronométrer le temps pour
trouver l'objet. Peut aussi servir de démonstration au client, appareil branché sur un simple
chargeur. Défensif uniquement : aucune charge utile, aucune capture de frappe ou d'écran, aucun
branchement sur un poste ou un réseau du client.

Avant tout essai :

- [ ] Pièce d'essai à vous. Empreinte de référence (REF) faite **avant** de cacher l'appareil
      (sans REF, pas d'alerte « nouvel émetteur »).
- [ ] Pour les appareils qui se connectent à un réseau (câble O.MG en mode client, Key Croc,
      Screen Crab) : un **point d'accès d'essai à vous** (partage de connexion du téléphone,
      nommé par exemple `OSE-TEST`), jamais le Wi-Fi du client.
- [ ] Objets test déclarés dans **Matériel > Objets test du kit** (14.10) : ils ressortiront en
      magenta sur la cascade une fois repérés.
- [ ] Un collègue cache l'objet ; vous ne savez pas où. Notez l'heure de début.
- [ ] Ces objets sont des outils d'attaque. Selon l'ANSSI, détenir un appareil listé à l'annexe de
      l'arrêté du 4 juillet 2012 demande une autorisation (art. 226-3 et R.226-3 du Code pénal).
      La présence de ces modèles dans cette liste n'a pas été vérifiée : renseignez-vous avant de
      les emporter en mission.

Déroulé commun (à chaque essai) :

1. Balayage 2400–2500 MHz (onglet Balayage) + panneau « Émetteurs intermittents » ouvert.
2. Pineapple en direct (scan Recon) et/ou scanner M5StickC : nouvel appareil dans l'inventaire ?
3. Chronologie par pièce : l'alerte « nouvel émetteur » est-elle levée ?
4. Mode localisation (Ctrl+L) : source Pineapple (point d'accès) ou M5StickC (RSSI), sinon HackRF
   en mode zoom sur le canal Wi-Fi ; approchez jusqu'à l'objet.
5. Consignez dans les notes de la pièce : appareil, mode, vu / pas vu par chaque outil, temps pour
   le trouver, distance de la dernière mesure. Retirez l'objet, refaites un balayage final.

### 14.1 WiFi Pineapple (vous l'avez) : point d'accès caché ou à nom trompeur

Radio : 2,4 GHz intégré (wlan1) ; 5 GHz avec un adaptateur USB compatible (doc Hak5).
Le Pineapple joue l'implant, donc il faut **un second outil** pour le chercher (M5StickC, HackRF,
téléphone WiGLE).

1. Dans l'interface du Pineapple, ouvrez un point d'accès d'essai au nom trompeur (par exemple un
   nom qui imite la box du client) ; si votre version le permet, refaites l'essai avec le nom caché.
2. Cachez le Pineapple sur batterie. Attendu : balises Wi-Fi visibles en continu au HackRF sur son
   canal ; nouvel appareil au M5StickC ; nom caché = réseau sans nom, mais même adresse et même
   niveau.
3. Leçon pour le client : le nom d'un réseau ne prouve rien, seules l'adresse (BSSID) et la
   localisation comptent.

### 14.2 Câble O.MG Elite + programmateur O.MG USB A+C (vous les avez)

Radio : Wi-Fi 802.11b/g/n **2,4 GHz** ; mode point d'accès (par défaut, réseau « O.MG ») ou mode
client d'un réseau existant ; l'Elite annonce une portée Wi-Fi étendue et une consommation
réduite (doc O.MG). Le programmateur sert à mettre à jour le micrologiciel (outil officiel
WebFlasher, o.mg.lol) et à récupérer un câble.

1. Au bureau : mettez le câble à jour avec le programmateur (WebFlasher officiel). Ne chargez
   **aucune** charge utile. Renommez le réseau d'essai si vous voulez un nom plausible.
2. **Essai A, point d'accès** : câble branché sur un chargeur USB secteur (pas un ordinateur).
   Attendu : nouveau point d'accès au Pineapple et au M5StickC, balises au HackRF sur 2,4 GHz,
   alerte « nouvel émetteur ». Localisez-le (source Pineapple ou M5StickC). Débranché, le câble
   n'émet plus rien : la radio ne voit qu'un câble **alimenté**.
3. **Essai B, mode client** : câble connecté au point d'accès d'essai `OSE-TEST`. Il ne diffuse plus
   de nom : il n'apparaît que comme **client** associé à `OSE-TEST` (Pineapple) et comme salves
   dans « Émetteurs intermittents ». C'est le cas réaliste et le plus difficile : un client inconnu
   sur le réseau du client se traite comme un signal rouge.
4. Montrez au client le câble à côté d'un câble ordinaire : rien ne les distingue à l'œil. La
   fouille physique et le remplacement des câbles USB laissés dans les salles restent nécessaires.

### 14.3 Key Croc (si acquis)

Radio : module Wi-Fi 2,4 GHz, **client** d'un réseau dont le nom et le mot de passe sont écrits
dans `config.txt` (`WIFI_SSID`, `WIFI_PASS`) ; sans ces lignes, il ne se connecte à rien (doc Hak5).
Placé entre un clavier et un PC.

1. Réglez `WIFI_SSID` = `OSE-TEST`. Branchez-le entre un clavier et un PC **à vous**, sans
   charge utile.
2. Attendu : client associé à `OSE-TEST` (Pineapple), salves au HackRF sur le canal du point
   d'accès d'essai, alerte si son adresse n'était pas dans la référence.
3. Sans réseau configuré, il n'émet pas : seule l'inspection visuelle de chaque clavier
   (boîtier entre le câble et le PC) le trouve.

### 14.4 Screen Crab (si acquis)

Radio : Wi-Fi 802.11b/g/n, 2,412–2,4835 GHz ; il rejoint le réseau indiqué dans `config.txt`
(`WIFI_SSID`, `WIFI_PASS`) pour joindre son serveur (doc Hak5). Placé entre une source HDMI et un
écran (salle de réunion).

1. Réglez `WIFI_SSID` = `OSE-TEST`, sans serveur de collecte configuré. Branchez-le entre un PC
   à vous et un écran.
2. Attendu et consignes : comme le Key Croc. Contrôle physique : derrière chaque écran et
   vidéoprojecteur, tout boîtier intercalé sur le câble HDMI.

### 14.5 ESP32 D1 Mini : programmation et essai « module Wi-Fi bon marché »

**Pourquoi.** Beaucoup de caméras et de micros espions bon marché sont bâtis sur un module
Espressif ESP32 ou ESP8266. Une carte ESP32 D1 Mini (module ESP32-WROOM-32, port USB-C) avec le
firmware `firmware/esp32-balise` joue cet implant : point d'accès Wi-Fi et/ou annonces Bluetooth
« OSE-TEST-xxxx », **Wi-Fi 2 dBm, Bluetooth 0 dBm**, 1 à 30 min, **uniquement sur commande du
PC**, LED de la carte allumée pendant l'émission, chaque émission notée dans `stimulations.csv`
(bande 2400–2483,5 MHz, 100 mW PIRE au plus : la carte reste très en dessous). Elle n'émet rien
au démarrage. Elle remplace le M5StickC comme balise, qui peut ainsi rester scanner pendant
l'essai. Le firmware se compile (esp32 3.3.13) mais n'a pas encore été essayé sur la carte : signalez
toute erreur.

#### A. Arduino IDE et paquet ESP32

Comme le M5StickC (9.4, partie A) : Arduino IDE 2, paquet **esp32 by Espressif Systems**
**3.3.x** (3.3.13 conseillée), **pas** la 4.x. Si c'est déjà fait pour le M5StickC, rien à refaire.

#### B. Brancher la carte, test « bonjour » et sens de la LED

1. Câble USB-C **de données**. La carte s'allume dès qu'elle est branchée (pas de bouton
   marche).
2. **Gestionnaire de périphériques** > **Ports (COM et LPT)** : une ligne « **USB-SERIAL CH340
   (COMx)** » ou contenant « **CH9102** » apparaît, selon le convertisseur de votre lot (il est
   écrit sur la petite puce près du port USB). Sans ligne : installez le pilote CH340 ou CH9102
   du fabricant WCH (wch-ic.com, rubrique Downloads, « CH341SER » pour le CH340, « CH9102 » /
   « CH343SER » pour le CH9102), puis débranchez et rebranchez.
3. **File > New Sketch**, effacez tout et collez :

```cpp
void setup() {
  Serial.begin(115200);
  pinMode(2, OUTPUT);
}

void loop() {
  digitalWrite(2, HIGH);
  Serial.println("bonjour : broche 2 HAUTE");
  delay(2000);
  digitalWrite(2, LOW);
  Serial.println("bonjour : broche 2 BASSE");
  delay(2000);
}
```

4. **Tools > Board > esp32 > ESP32 Dev Module**, puis **Tools > Port** : le port du point 2.
   Laissez les autres réglages du menu **Tools** par défaut (ce test est petit ; le firmware de
   la partie C demande un réglage de plus).
5. **Upload** (la flèche). Attendez « **Done uploading** » (ou « Hard resetting via RTS pin »).
6. **Tools > Serial Monitor**, **115200 baud**. Regardez la LED bleue de la carte en lisant
   les lignes : notez si elle s'allume sur « **HAUTE** » (cas courant) ou sur « **BASSE** ».

| Ce que vous voyez | Ce que cela veut dire |
| --- | --- |
| « bonjour » toutes les 2 s, LED allumée sur HAUTE | Tout est bon : partie C sans rien changer |
| « bonjour » toutes les 2 s, LED allumée sur BASSE | LED inversée : à la partie C, réglez `LED_ACTIVE_HIGH = false` |
| « bonjour » mais aucune LED ne clignote | Carte sans LED sur la broche 2 : la balise marche quand même, l'émission se voit seulement dans le logiciel |
| « Connecting…….____ » puis « Failed to connect » | La carte n'est pas passée en mode programmation : refaites **Upload** en tenant le bouton **BOOT** (s'il existe) jusqu'à « Writing » ; sans bouton BOOT, essayez **Tools > Upload Speed > 115200** et un autre câble |
| Caractères illisibles | Vitesse du moniteur différente de 115200 (quelques caractères au redémarrage sont normaux) |
| Échec du téléversement, « port busy » | Moniteur série ou hackrf-spectra ouvert sur ce port : fermez-les |

#### C. Installer le firmware de balise (une fois)

1. **File > Open** : `C:\hackrf-spectra\firmware\esp32-balise\esp32-balise.ino`.
2. Seulement si la LED était allumée sur « BASSE » à la partie B : remplacez
   `LED_ACTIVE_HIGH = true` par `LED_ACTIVE_HIGH = false` (ligne `static const bool…`).
3. **Tools > Board** = **ESP32 Dev Module**, **Tools > Port** = le port de la carte, puis
   **Tools > Partition Scheme > Huge APP (3MB No OTA/1MB SPIFFS)** : **obligatoire**, sinon la
   compilation s'arrête sur « Sketch too big ». Ensuite **Upload**.
4. **Tools > Serial Monitor**, 115200 baud, puis bouton **RST** (ou débranchez/rebranchez).
   Vous devez lire une ligne :
   `{"format":"hackrf-spectra-balise","version":1,"materiel":"ESP32 D1 Mini","nom":"OSE-TEST-…",…}`.
   La LED reste **éteinte** : rien n'est émis. Notez le nom et les deux adresses (`wifi_mac`,
   `ble_mac`) sur une étiquette collée sur la carte.
5. **Fermez le moniteur série et Arduino IDE.**

#### D. Essai de détection

1. Pièce d'essai, REF faite **avant** (liste « Avant tout essai » ci-dessus).
2. Menu **Stimulation > Balise de test M5StickC / ESP32**, cochez l'avertissement, port de la
   carte, **Connecter** : « Balise prête : OSE-TEST-… ». Mode **Wi-Fi et Bluetooth**, 10 min,
   **Allumer la balise**. La LED s'allume, le bandeau rouge « BALISE ESP32 EN COURS » s'affiche.
3. Le PC alimente **et** pilote la carte : un collègue la cache au bout d'une rallonge USB
   (3 à 5 m). Débranchée, la carte s'éteint aussitôt : arrêtez la balise depuis le logiciel
   avant de la débrancher, pour que l'arrêt soit noté.
4. Déroulé commun, points 1 à 5. Attendu : balises Wi-Fi au HackRF sur le canal 6
   (2437 MHz) ; nouveau point d'accès « OSE-TEST-… » au Pineapple et au M5StickC avec la
   **piste « module connecté : Espressif (ESP32) »** ; annonces BLE au M5StickC ; alerte
   « nouvel émetteur » dans la chronologie ; localisation par le mode localisation.
5. Variante plus difficile : mode **Bluetooth** seul (une seule annonce toutes les 100 ms à
   0 dBm) : seul le M5StickC ou WiGLE la voit ; le HackRF la noie dans le Wi-Fi.
6. **Arrêter** à la fin. `stimulations.csv` contient la ligne « Balise ESP32 » avec les adresses :
   ne la confondez pas avec un appareil du client.

### 14.6 Tile Mate : traceur Bluetooth

Radio : Bluetooth basse consommation, 2,4 GHz, portée annoncée 105 m (350 ft), pile intégrée
non remplaçable de 3 ans (Life360, page « Tile Models »). Le scanner M5StickC (firmware version 2)
le reconnaît : « **Tile (activé)** » (service 0xFEED) ou « Tile (non activé) » (0xFEEC).

1. Avant l'essai : faites une REF sans le Tile. Laissez-le **non activé** (sorti de l'emballage)
   pour un premier essai, puis activez-le dans l'appli Tile ou Life360 pour le second.
2. Cachez-le (sac, voiture, sous un meuble). Scanner M5StickC en direct (9.4 D) dans la zone.
3. Attendu : ligne rouge en tête de la liste « Tile (activé) » ou « (non activé) », adresse
   fixe ; nouvel appareil dans l'inventaire et alerte « nouvel émetteur » s'il n'était pas dans
   la REF. Le Tile **ne dit pas s'il est séparé** de son propriétaire : contrairement à un
   AirTag, pas d'alerte « traceur » sans REF ; c'est la REF ou la persistance d'un relevé à
   l'autre qui le désigne.
4. Localisez : mode localisation (Ctrl+L), source **M5StickC**, adresse du Tile (une mesure
   toutes les 8 s environ : avancez lentement). Confirmez en le faisant sonner depuis l'appli.
5. Au HackRF : quelques pointes brèves sur 2402, 2426 et 2480 MHz, indiscernables d'une montre :
   le HackRF seul ne suffit pas pour un traceur BLE.

### 14.7 Caméra Wi-Fi Tapo C100

Radio : Wi-Fi 802.11b/g/n **2,4 GHz seulement** (fiche TP-Link). Enregistre aussi sur carte
microSD. À n'installer que dans votre pièce d'essai, en filmant un mur : elle filme et peut
enregistrer le son.

1. **Mise en service sur votre réseau d'essai** (partage de connexion du téléphone `OSE-TEST`,
   pas le Wi-Fi d'un client) avec l'appli Tapo. Pendant la mise en service, la caméra crée son
   propre réseau « **Tapo_Cam_xxxx** » : lancez le Pineapple ou le M5StickC à ce moment, le
   logiciel signale la **piste « nom évoquant une caméra »**.
2. **Essai A, au repos** (personne ne regarde l'image). Attendu : un **client** associé à
   `OSE-TEST` au Pineapple (adresse TP-Link : le logiciel ne la classe pas « caméra », car TP-Link
   fait aussi des box et des répéteurs) ; au HackRF, salves sur le canal du point d'accès ;
   panneau « Émetteurs intermittents » : **intermittent**.
3. **Essai B, image regardée** dans l'appli (vue en direct) : la caméra envoie la vidéo en
   continu. Attendu : bloc de 20 MHz plein sur le canal, « Activité » élevée, panneau
   « Émetteurs intermittents » : **continu**. Faites bouger quelqu'un devant l'objectif : le débit
   monte. C'est la signature d'une caméra qui diffuse.
4. **Essai C, détection de mouvement** (si réglée dans l'appli) : la caméra envoie une alerte
   à chaque mouvement : salves corrélées à vos passages devant elle.
5. Localisez (mode localisation, source Pineapple sur le client, ou HackRF en zoom sur le
   canal). Leçon : une caméra cliente de la box ne diffuse **aucun nom** ; c'est la liste des
   clients et l'activité qui la trahissent. Débranchée du réseau et en enregistrement sur
   carte microSD seule, elle n'émet plus rien : inspection optique (détecteur de lentilles).

### 14.8 Talkies-walkies PMR446 en VOX : micro analogique et test de corrélation

Radio : PMR446, FM analogique, 16 canaux de 446,00625 à 446,19375 MHz, espacés de 12,5 kHz,
500 mW PAR au plus, utilisation libre (autorisation générale, Arcep ; décision ECC (15)05).
Un talkie en **VOX** (émission déclenchée par la voix) posé dans une pièce est exactement un
micro espion analogique : il émet quand on parle et retransmet le son.

1. Les deux talkies sur le **même canal**, codes CTCSS/DCS **désactivés**, puissance basse si
   le modèle le permet. Activez le **VOX** sur le talkie qui joue le micro (sensibilité moyenne).
   Notez le canal (canal 1 = 446,00625 MHz ; canal n = 446,00625 + (n − 1) × 0,0125 MHz).
2. REF faite sans talkie. Cachez le talkie VOX dans la pièce ; l'autre reste éteint ou loin
   (sinon c'est lui que vous trouverez).
3. Balayage 440–450 MHz (25 kHz) et panneau « Émetteurs intermittents ». Parlez ou lancez
   « Stimulation acoustique » : une raie apparaît sur le canal à chaque déclenchement du VOX,
   classée **intermittent**. Le silence la fait disparaître : une REF faite en silence ne
   la contenait pas.
4. **Test de corrélation** (9.8 A) : double-clic sur la raie, zoom, écoute **FM étroite**,
   puis « Test de corrélation acoustique ». Attendu : **Corrélé**, retard de quelques ms
   (analogique). Témoin : une station FM doit sortir « Non corrélé ». Si le VOX ne suit pas les
   hachures du motif (il reste ouvert quelques secondes après chaque son), le calcul sur le
   son démodulé reste valable ; le calcul sur le niveau radio seul peut sortir « Douteux ».
5. Écoute : vous entendez la pièce dans le panneau d'écoute. Faites-le **devant le client**
   en démonstration seulement avec votre propre talkie et votre propre voix.
6. Localisez au niveau (mode zoom, mode localisation source HackRF) en faisant parler
   quelqu'un en continu, ou avec la stimulation acoustique en boucle.
7. Seuil du VOX : « Séquence sonore programmable », modèle « Seuil VOX : volume croissant » ;
   notez le volume qui déclenche.

### 14.9 Vieux téléphone 4G + carte SIM : micro GSM et voies montantes

Radio : un téléphone émet vers le relais sur la **voie montante** (6.1). Le forfait 2 € de
Free Mobile (sans engagement ; 2 h d'appels, 4G, quantité de données limitée : vérifiez sur
mobile.free.fr) suffit. Free utilise 700, 900, 1800, 2100 et 2600 MHz, **pas** 800 MHz
(Arcep, patrimoine de fréquences) : ses voies montantes 4G sont 703–733, 880–915, 1710–1785,
1920–1980 et 2500–2570 MHz. Le téléphone joue le **micro GSM / 4G** (on l'appelle, il décroche,
on écoute la pièce) ou le **traceur cellulaire** (il envoie sa position de temps en temps).

1. Préparation : SIM activée, Wi-Fi et Bluetooth du téléphone **coupés** (sinon vous le
   trouverez par le Wi-Fi). Si le téléphone le propose (Accessibilité, ou réglage d'appel),
   activez le **décroché automatique** ; sinon un collègue décrochera.
2. REF de la pièce, **tous les autres téléphones sortis ou en mode avion** (les vôtres compris).
   Onglet Chronologie : cochez **« Pièce sans téléphone actif »**.
3. Cachez le téléphone allumé. Balayage plan **« Voies montantes 2G/3G/4G/5G »**.
4. **Essai A, veille** : 15 min. Attendu : rien, ou de rares salves (mise à jour de position,
   parfois plusieurs minutes d'écart). Un téléphone en veille est **difficile à voir** :
   c'est normal. Panneau « Émetteurs intermittents » : **salve unique** ou rien.
5. **Essai B, appel** : appelez-le depuis un autre téléphone **hors de la pièce**, décrochage.
   Attendu : émission continue et forte dans une voie montante (souvent 1710–1785 MHz),
   alerte orange « ⚠ TÉLÉPHONE en émission » même si la bande existait à la REF. Notez la
   bande. Raccrochez au bout de 2 min.
6. **Essai C, données** : depuis le téléphone, avant de le cacher, lancez l'envoi d'une photo
   (messagerie) ou une page web qui se recharge : blocs de quelques MHz qui apparaissent et
   disparaissent. Attention au volume de données du forfait.
7. Localisez pendant un appel (mode localisation, source HackRF en zoom sur la bande vue à
   l'essai B ; antenne 700–2700 MHz). Faites le tour de la pièce : un téléphone **voisin**
   donne un niveau qui ne monte pas.
8. Décochez « Pièce sans téléphone actif » dès qu'un téléphone est rallumé. Notez dans la
   pièce : bande vue, délai de détection en veille, distance de la dernière mesure.

Le test de corrélation acoustique ne marche pas sur un téléphone en appel : la voix est
numérique et l'émission ne suit pas le son (6.3). C'est l'alerte « téléphone » et le niveau
qui le trouvent.

### 14.10 Faire ressortir les objets test sur la cascade

But : voir d'un coup d'œil, pendant l'essai, que l'objet apporté est repéré, sans le confondre
avec le reste du spectre. Marquage **visuel seulement** : comparaison, liste blanche et alertes
ne changent pas.

1. **Avant le balayage**, objet allumé : **Matériel > Objets test du kit (déclarer avant le
   balayage)…**. Une ligne par objet :
   - balise ESP32 / M5StickC : « Modèle du kit > Balise OSE-TEST » (identifiant `OSE-TEST`,
     reconnu dans le nom Wi-Fi ou BLE) ;
   - Tile, caméra Tapo : faites un scan (M5StickC ou Pineapple), puis **« Depuis
     l'inventaire… »** et choisissez l'appareil : son adresse MAC est retenue ;
   - talkies PMR446, télécommande : « Modèle du kit » (446,1 MHz ; 433,92 ou 868,35 MHz,
     200 kHz), ou **« Signal sélectionné (HackRF) »** après l'avoir choisi dans la liste ;
   - télécommande décodée au Flipper : identifiant = nom du protocole ou numéro (`Sn:0x…`).
2. Repéré = signal HackRF dans la plage déclarée, ou adresse / nom vu par le M5StickC (en
   direct), le Pineapple ou un import de moins de 10 min, ou décodage Flipper de moins de 10 min.
3. À l'écran : bande **magenta** clignotante sur le spectre et la cascade, étiquette ★ en haut de
   la cascade, **bandeau « OBJET TEST REPÉRÉ » sous la cascade** (source, fréquence, niveau) ;
   en mode balayage, la ligne du signal passe en magenta dans la liste (« ★ Objet test »).
   Pour un objet Wi-Fi, la bande couvre son canal (20 MHz) ; en BLE sans canal connu, les
   trois canaux d'annonce (2402, 2426, 2480 MHz).
4. Clignotement ou couleur fixe : case dans la même fenêtre. Tout couper : **Affichage > Faire
   ressortir les objets test repérés**.

Limites : une plage déclarée par fréquence marque **tout** signal qui y tombe (talkie du voisin
compris) ; un canal Wi-Fi est partagé, donc la liste HackRF ne marque que les objets déclarés
par fréquence. Retirez les objets test, ou décochez-les, **avant le contrôle réel** : un objet
oublié reste un émetteur comme un autre dans le rapport.

Ce que ces essais montrent : les implants Wi-Fi sont repérables **tant qu'ils émettent**. En mode
client, leur trace est faible (salves sur un canal déjà occupé). Les implants qui stockent sans
émettre (Rubber Ducky, Bash Bunny, Shark Jack, LAN Turtle, Packet Squirrel) ne se trouvent qu'à
la fouille physique.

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
- Great Scott Gadgets, documentation HackRF One (puissance d'entrée maximale −5 dBm ; alimentation
  d'antenne 3,0–3,3 V, 50 mA au plus, commandée par logiciel) et « Setting Gain Controls for RX »
  (ampli RF ~11 dB, IF 0–40 dB par pas de 8, bande de base 0–62 dB par pas de 2) :
  https://hackrf.readthedocs.io/en/latest/hackrf_one.html ;
  https://hackrf.readthedocs.io/en/latest/setting_gain.html
- Hak5, documentation du WiFi Pineapple Mark VII (branchement USB, adresse 172.16.42.1:1471,
  alimentation 2 A) : https://docs.hak5.org/wifi-pineapple
- Procédures détaillées des appareils, dans le dossier `docs/` du logiciel : `pineapple-direct.md`,
  `flipper-zero.md`, `coconut-direct.md`, `m5stick-scanner.md`, `inventaire-appareils.md`
  (WiGLE), `captures-portapack.md`.
- Arcep, décision n° 2021-1589 modifiant la décision n° 2014-1263 (dispositifs à courte
  portée : bandes libres, puissances, coefficient d'utilisation sur une heure) :
  https://www.arcep.fr/uploads/tx_gsavis/21-1589.pdf
- Bandes descendantes 3GPP utilisées en France (B28, B20, B8, B3, B1, B7, n78), TNT 470–694 MHz,
  DAB+ bande III : bandes ambiantes du test d'antennes (13.4) ; voir aussi les sources Arcep ci-dessus.
- O.MG, mise en route du câble (Wi-Fi 802.11b/g/n 2,4 GHz, réseau par défaut « O.MG ») :
  https://o.mg.lol/setup/OMGCable/ ; wiki du micrologiciel (mode point d'accès / client) :
  https://github.com/O-MG/O.MG-Firmware/wiki ; comparatif Basic / Elite : https://shop.hak5.org/pages/omg-tier-compare
- Hak5, Key Croc « Getting the Key Croc online » (Wi-Fi 2,4 GHz, `WIFI_SSID` / `WIFI_PASS`) et
  Screen Crab « Specifications » (802.11b/g/n, 2,412–2,4835 GHz) : https://docs.hak5.org
- ANSSI, « La protection du secret des correspondances et de la vie privée » (art. 226-3,
  arrêté du 4 juillet 2012) :
  https://cyber.gouv.fr/reglementation/reglementation-identite-confiance-numerique/protection-secret-des-correspondances-et-de-la-vie-privee/
- Kit bon marché (14.5 à 14.9) : TP-Link, fiche technique Tapo C100 (Wi-Fi 802.11b/g/n 2,4 GHz) ;
  Life360, « Tile Models » (Tile Mate : portée 350 ft, pile non remplaçable 3 ans) ; ECC Decision (15)05
  (PMR446 analogique, 16 canaux 446,0–446,2 MHz, 500 mW PAR) et Arcep, « Utilisation des fréquences sous le
  régime d'autorisation générale » (PMR 446) ; Arcep, « Le patrimoine de fréquences des opérateurs mobiles »
  (Free : 700, 900, 1800, 2100, 2600, 3400–3800 MHz) ; Free Mobile, fiche du forfait 2 € ;
  espboards.dev, « WEMOS D1 MINI ESP32 » (ESP32-WROOM-32, LED sur GPIO 2) ; WCH (pilotes CH340 / CH9102).
- Great Scott Gadgets, documentation HackRF One (puissance d'émission maximale typique,
  ampli RF ~11 dB, gain IF d'émission 0–47 dB) : https://hackrf.readthedocs.io
- Hak5, comparatif Mark VII (« 2.4 GHz 802.11 b/g/n (5 GHz/ac with module) ») :
  https://shop.hak5.org/pages/wifi-pineapple-mark-vii-compare
- Arcep, décision n° 2022-1960 (Wi-Fi 5 GHz : 5150–5250 MHz, 200 mW PIRE et 10 mW/MHz ; TPC et DFS
  exigés au-dessus) : https://www.arcep.fr/uploads/tx_gsavis/22-1960.pdf ; modifiée par la décision
  n° 2026-0002 (véhicules routiers, 5470–5725 MHz) :
  https://www.legifrance.gouv.fr/jorf/id/JORFTEXT000053926520
- Espressif, ESP32-C5 : guide de la carte ESP32-C5-DevKitC-1 (ports USB et UART, LED sur GPIO 27) et
  guide Wi-Fi (pas de point d'accès sur les canaux DFS) :
  https://docs.espressif.com/projects/esp-dev-kits/en/latest/esp32c5/esp32-c5-devkitc-1/user_guide.html
- ANFR, Tableau national de répartition des bandes de fréquences (TNRBF).
- Essais de HackRF Spectra sur PortaPack H4M, décembre 2026 (gains, téléphone vu en 1800 MHz,
  artefacts de début de pas).
