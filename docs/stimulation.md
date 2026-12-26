# Stimulation : réveiller les objets dormants

Menu « Stimulation » de HackRF Spectra (version 0.11.0 et suivantes ; séquences sonores,
balayage de porteuses, signal de test d'antenne, porteuse Flipper Zero et balise M5StickC ou ESP32
depuis la version 0.14.0).

Toutes les émissions radio de ce menu sont **visibles** (bandeau rouge « ÉMISSION EN COURS »
pendant qu'elles durent), **bornées dans le code** aux bandes libres, ampli RF coupé, et
**notées** dans `stimulations.csv`. Elles sont **refusées hors de la région France** (menu
« Région », voir [regions.md](regions.md)) : leurs limites sont celles de l'Arcep. Le logiciel n'a aucune émission cachée ni automatique.

Un objet caché peut rester silencieux pendant tout le contrôle : il n'émet que lorsqu'il
« entend » quelque chose. La stimulation provoque ce réveil pendant que le balayage tourne,
pour que l'émission apparaisse en rouge dans la comparaison avec l'empreinte de référence.

| Déclencheur de l'objet | Exemple | Ce qui le réveille | Outil |
| --- | --- | --- | --- |
| Son (VOX) | Micro espion à déclenchement par la voix, dictaphone émetteur | Parole, bruit | **Stimulation acoustique** |
| Énergie radio sur sa fréquence | Récepteur de réveil qui sort de veille dès qu'il capte un signal | Porteuse courte | **Porteuse de réveil HackRF** |
| Commande codée | Micro télécommandé (code 433 MHz, SMS) | Seulement son propre code | Aucun des deux |
| Appel GSM/4G | Micro GSM qui décroche sur appel | Un appel vers sa carte SIM | Aucun des deux |
| Mouvement, lumière | Caméra à détection | Bouger, allumer la lumière | Fiche OSE, étape 6 |

La porteuse ne réveille donc qu'une partie des objets : elle complète la stimulation
acoustique, elle ne la remplace pas.

---

## 1. Stimulation acoustique (micros VOX)

Elle fonctionne **en même temps** que la réception : la carte son et le HackRF sont indépendants.

1. Lancez le balayage de contrôle de la pièce (« Nouveau relevé », type CONTROLE), sur les
   fenêtres de la cible : micros analogiques 30–500 MHz, 433 et 868 MHz, DECT, 2,4 GHz,
   bandes 2G/4G (fiche OSE, section 6).
2. Menu « Stimulation » > « Stimulation acoustique (micros VOX)… ».
3. Choisissez le son :
   - **Brouhaha de parole** (par défaut) : bruit limité à 200–4000 Hz et modulé à environ
     4 syllabes par seconde, comme une conversation. C'est le plus proche de ce qu'un VOX
     attend.
   - **Tonalité fixe** : une seule fréquence (1000 Hz par défaut).
   - **Sirène** : balayage aller-retour 300 → 3400 Hz en 4 s, toute la bande téléphonique.
   - **Bruit rose** : large bande.
   - **Fichier WAV** : votre voix enregistrée, une émission de radio, de la musique. Format
     WAV seulement (Audacity : Fichier > Exporter > Exporter en WAV).
4. Volume : celui d'une conversation ou un peu plus fort. Le volume Windows s'applique aussi.
   Posez le PC ou une enceinte au centre de la pièce.
5. Rythme : **par salves** (par défaut 10 s de son, 20 s de silence) ou en continu. Les salves
   laissent le micro se rendormir puis le réveillent : son émission apparaît et disparaît au
   même rythme, ce qui la distingue d'un émetteur permanent.
6. « Jouer ». Regardez la liste des signaux pendant toute la durée (2 min par défaut).
7. À la fin, ou avec « Arrêter le son », la séance est notée dans `stimulations.csv`.

---

## 1 bis. Séquence sonore programmable

Menu « Stimulation » > « Séquence sonore programmable… ». Enchaîne des sons, des volumes et
des silences, une étape par ligne :

```
# commentaire
brouhaha 10 s 40 %
tonalité 1000 Hz 5 s 60 %
sirène 4 s
rose 5 s 50 %
wav "C:\sons\voix.wav" 15 s 70 %
silence 20 s
```

Sons : `brouhaha` (ou `parole`), `tonalité`, `sirène`, `rose`, `wav` (fichier entre
guillemets), `silence`. La durée est obligatoire (0,1 à 600 s) ; volume 60 % et 1000 Hz si
rien n'est indiqué. Durée totale, répétitions comprises : une heure au plus.

Modèles fournis :

- **Seuil VOX : volume croissant** : brouhaha à 15, 30, 50, 75 puis 100 %, séparés de 15 s
  de silence. Le palier où l'émission apparaît donne le niveau sonore qui réveille le micro ;
  il dit aussi à quelle distance une conversation normale le déclenche.
- **Tonalités 300 à 3400 Hz** : une tonalité par zone de la bande téléphonique, pour un VOX
  filtré sur une partie seulement de la voix.
- **Conversation intermittente** : prises de parole irrégulières, comme une réunion.

« Enregistrer sous… » garde une séquence dans un fichier `.txt` (par exemple sur la clé) ;
la dernière séquence jouée est reprise à l'ouverture suivante. Le journal note le nom du
modèle et toutes les étapes.

---

## 2. Porteuse de réveil HackRF (bandes libres)

### Ce que fait le logiciel

Une porteuse est une raie radio pure, sans modulation. Le logiciel l'émet quelques secondes
sur la fréquence choisie, puis relance la réception pour voir si un objet s'est mis à émettre.
**Le HackRF ne peut pas recevoir et émettre en même temps** : le logiciel arrête la réception,
émet, puis la relance (case « Relancer la réception juste après l'émission »).

Avec la source « Simulé », rien n'est émis : utile pour s'entraîner.

### Garde-fous (dans le code, pas seulement à l'écran)

- Désactivée à chaque ouverture du logiciel : il faut cocher la case d'avertissement.
- Fréquence **uniquement dans les bandes du tableau ci-dessous**, avec une marge aux bords
  (au moins 25 kHz, ou 30 ppm de la fréquence, pour la tolérance du quartz du HackRF).
  Toute autre fréquence est refusée.
- **Ampli RF toujours coupé** ; gain d'émission limité à 30 dB sur les 47 dB du HackRF.
  Puissance estimée **au plus −13 dBm (0,05 mW)**, par défaut −28 dBm (0,002 mW).
  Estimation tirée de la puissance maximale typique publiée par Great Scott Gadgets
  (15 dBm au plus jusqu'à 2,74 GHz, ampli allumé et gain 47 dB), moins 11 dB d'ampli et
  l'écart de gain : c'est une borne haute, pas une mesure.
- **30 s au plus par émission**, 5 s par défaut, arrêt automatique.
- **Temps d'émission par heure** : le logiciel additionne vos émissions de la dernière
  heure dans chaque bande (même après une fermeture du logiciel) et refuse une émission qui
  dépasserait le coefficient d'utilisation autorisé.
- Une seule raie : ce n'est pas un brouilleur.

### Bandes autorisées

Dispositifs à courte portée non spécifiques, décision Arcep n° 2014-1263 modifiée par la
décision n° 2021-1589 (reprend la recommandation CEPT ERC/REC 70-03). Le coefficient
d'utilisation est compté sur toute période continue d'une heure.

| Bande | Limite | Temps d'émission | Par heure |
| --- | --- | --- | --- |
| 433,050–434,790 MHz | 10 mW PAR | 10 % | 360 s |
| 434,040–434,790 MHz | 10 mW PAR | 100 % (canal ≤ 25 kHz) | sans limite |
| 868,000–868,600 MHz | 25 mW PAR | 1 % | 36 s |
| 869,400–869,650 MHz | 500 mW PAR | 10 % | 360 s |
| 869,700–870,000 MHz | 25 mW PAR | 1 % | 36 s |
| 2400–2483,5 MHz | 10 mW PIRE | pas de limite | sans limite |

Le logiciel n'utilise pas la variante « techniques d'accès au spectre » (écoute avant
émission), il s'en tient donc au coefficient d'utilisation.

### Procédure

1. Faites d'abord l'empreinte de référence et le balayage de contrôle de la pièce (fiche OSE,
   étapes 3 à 5), en mode balayage, avec la plage qui couvre la bande stimulée
   (par exemple 420–440 MHz pour 433 MHz).
2. Lancez un relevé CONTROLE dans la zone.
3. Menu « Stimulation » > « Porteuse de réveil HackRF (bandes libres)… ».
4. Lisez l'avertissement, cochez la case.
5. Choisissez la bande ; la fréquence par défaut est au milieu (433,920 MHz pour 433).
   Durée 5 s, gain 15 dB pour commencer. Si rien ne réagit, montez le gain par pas de 5 dB
   jusqu'à 30 dB.
6. « Émettre la porteuse ». La réception s'arrête, la porteuse part, la réception reprend.
7. Regardez ce qui apparaît **juste après** la reprise : une nouvelle raie rouge, absente de
   la référence, qui apparaît à chaque émission, est suspecte. Votre propre porteuse ne
   reste pas : elle s'arrête avant la reprise.
8. Recommencez 2 ou 3 fois pour confirmer que la réaction suit vos émissions.

### À ne pas faire

- Pas d'émission sans l'accord écrit du client (lettre de mission).
- Pas d'émission près d'un équipement médical, ni quand l'alarme du client est en service
  (ses capteurs travaillent en 433 ou 868 MHz).
- Arrêtez si un appareil du client réagit (portail, volet, alarme) : notez-le, c'est un
  émetteur légitime à mettre en liste blanche.

---

## 2 bis. Balayage de porteuses (bandes libres)

Menu « Stimulation » > « Balayage de porteuses (bandes libres)… ». Même avertissement, même
case à cocher, mêmes limites que la porteuse seule, mais sur plusieurs fréquences à la suite.

Réglages :

- **Bandes** : cochez celles à stimuler (par défaut 433 et 868,0 MHz).
- **Fréquences par bande** : 1 = la fréquence la plus courante (433,920 ; 434,400 ;
  868,300 ; 869,525 ; 869,850 ; 2441,75 MHz). 2 à 5 = fréquences réparties dans la bande,
  marges aux bords comprises.
- **Porteuse sur chaque fréquence** : 1 à 30 s (3 s par défaut).
- **Écoute après chaque porteuse** : 0 à 60 s (10 s par défaut). Le logiciel relance la
  réception pendant ce temps, puis l'arrête pour la porteuse suivante. 0 = porteuses
  enchaînées sans écoute.
- **Répéter** : 1 à 5 tours (2 par défaut). 60 porteuses au plus.
- **Gain** : comme pour la porteuse seule, 30 dB au plus, ampli RF coupé.

**Contrôle avant émission.** Le logiciel additionne le temps d'émission demandé dans chaque
bande et le compare à ce qui reste sur l'heure glissante. Si une seule bande dépasse, **rien
n'est émis** et le message dit laquelle. Exemple : 868,0 MHz (1 %, 36 s par heure) avec 3 s
par porteuse et 2 tours = 6 s, accepté ; 5 points × 5 s × 2 tours = 50 s, refusé.

**Lecture.** Mettez le balayage de réception sur une plage qui couvre toutes les bandes
choisies (par exemple 420–880 MHz), ou faites un balayage par bande. Une raie rouge qui
apparaît **pendant l'écoute qui suit toujours la même fréquence**, à chaque tour, désigne la
bande à laquelle l'objet réagit.

À la fin (ou sur « Arrêter »), la réception est laissée en marche si elle tournait avant ou
si une écoute était demandée. Chaque porteuse est une ligne de `stimulations.csv`
(« pas 3/8 : 868,300 MHz, gain 15 dB… »).

---

## 2 ter. Signal de test d'antenne (bandes libres)

Menu « Stimulation » > « Signal de test d'antenne (bandes libres)… ». Un émetteur connu, à
fréquence et puissance connues, pour vérifier la chaîne de réception.

- **Forme** : porteuse continue ; hachée 0,5 s / 0,5 s (le niveau reçu monte et descend :
  on ne la confond pas avec un autre signal) ; bips 0,1 s toutes les secondes.
- **Durée** 1 à 30 s (20 s par défaut), **gain** 30 dB au plus, ampli RF coupé, mêmes bandes
  et même temps d'émission par heure que la porteuse. Le temps « éteint » d'un signal haché
  n'est pas déduit : il compte comme une émission continue.

**Le HackRF ne reçoit pas son propre signal** (il n'émet et ne reçoit pas en même temps).
Il faut un second récepteur :

- **Flipper Zero** : menu « Matériel » > « Flipper Zero (panneau Sub-GHz) », mode
  « Niveau (RSSI) », même fréquence (bandes 433 et 868 MHz) ;
- un autre SDR ou le PortaPack d'un collègue.

Usages :

1. **Vérifier un récepteur et son antenne** : à 1 m, le niveau reçu doit nettement sortir du
   bruit et suivre le hachage. Sinon : mauvaise antenne pour la bande, câble ou connecteur.
2. **Mesurer l'affaiblissement d'un mur, d'une porte, d'un plancher** : niveau reçu de part
   et d'autre, à la même distance de l'émetteur. Utile pour savoir si un relevé fait d'une
   pièce voisine couvre la pièce contrôlée.
3. **S'entraîner à la localisation** : un collègue cache le HackRF (sur batterie, PC à côté)
   et vous cherchez la source au Flipper.

Notez gain, puissance estimée et niveau reçu : la puissance affichée est une borne haute
estimée, pas une mesure.

---

## 2 quater. Porteuse de réveil Flipper Zero (868–870 MHz)

Menu « Stimulation » > « Porteuse de réveil Flipper Zero (868–870 MHz)… ». Le Flipper émet
la porteuse **pendant que le HackRF continue de recevoir** : pas de coupure de la réception,
donc un objet qui répond tout de suite après son réveil reste visible.

**Commande utilisée.** `subghz tx_carrier <fréquence en Hz>`, vérifiée dans le code source de
Momentum mntm-009 (`applications/main/subghz/subghz_cli.c`). Elle n'existe qu'en **mode
Debug** (Réglages > Système > Debug : ON, déjà nécessaire pour le niveau RSSI), émet une
porteuse non modulée et s'arrête par Ctrl+C, que le logiciel envoie à l'échéance.

**Bandes.** Seulement 868,000–868,600, 869,400–869,650 et 869,700–870,000 MHz. La puissance
du Flipper n'est pas réglable par cette commande : son préréglage met la puce CC1101 à 0xC0,
noté « 12 dBm » dans le code de Momentum (`lib/subghz/devices/cc1101_configs.c`), soit
environ 16 mW à la sortie de la puce (valeur du firmware, non mesurée). C'est plus que les
10 mW de la bande 433 MHz, mais moins que les 25 mW de 868,0–868,6 et 869,7–870,0 MHz et les
500 mW de 869,4–869,65 MHz. Pour 433 MHz, utilisez la porteuse HackRF.

**Limites.** 30 s au plus par émission ; temps d'émission par heure compté **séparément pour
le Flipper** (le coefficient d'utilisation s'applique à chaque appareil : 36 s par heure en
868,0–868,6 MHz). Le temps n'est compté que si le Flipper a confirmé l'émission
(« Transmitting at frequency… ») ; sans réponse dans les 2,5 s, la commande est annulée par
Ctrl+C et le temps écoulé est quand même compté, par prudence.

**Repli.** Si le Flipper répond qu'il ne peut que recevoir sur cette fréquence (réglage de
région du firmware), ou si la commande est inconnue (mode Debug désactivé), **rien n'est émis**
et le message le dit : utilisez alors la porteuse HackRF.

**Procédure.**

1. Fermez le panneau Flipper du logiciel et l'appli Sub-GHz du Flipper (un seul programme à la
   fois sur le port USB).
2. Lancez le balayage de réception du HackRF sur 860–875 MHz (relevé CONTROLE).
3. Onglet « Flipper » : port du Flipper, bande, fréquence (868,300 MHz par défaut), 5 s.
4. « Émettre avec le Flipper ». Le bandeau rouge « FLIPPER, ÉMISSION EN COURS » reste affiché
   pendant l'émission. Votre porteuse apparaît dans le balayage : c'est normal. Regardez ce
   qui apparaît **ailleurs** pendant et juste après.

---

## 2 quinquies. Balise de test M5StickC ou ESP32 (Wi-Fi / Bluetooth 2,4 GHz)

Menu « Stimulation » > « Balise de test M5StickC / ESP32 (Wi-Fi / Bluetooth)… ». Une source 2,4 GHz
**connue**, pour vérifier pendant une OSE que l'inventaire des appareils la retrouve et pour
s'entraîner au mode localisation.

**Firmware.** `firmware/m5stick-balise/m5stick-balise.ino`, à téléverser à la place du scanner
avec la même procédure (fiche OSE, section 9.4). Le M5StickC ne peut pas être scanner et
balise à la fois : pour revenir au scanner, téléversez à nouveau `firmware/m5stick-scanner`.

**Variante ESP32 D1 Mini (v0.20).** `firmware/esp32-balise/esp32-balise.ino`, même protocole,
mêmes limites (Wi-Fi 2 dBm, Bluetooth 0 dBm, 1 à 30 min, rien au démarrage), LED de la carte
(GPIO 2) allumée pendant l'émission. Carte « ESP32 Dev Module », Partition Scheme « Huge APP »
(sinon « Sketch too big »), procédure pas à pas : fiche OSE,
section 14.5. Le M5StickC reste alors disponible comme scanner. Journal : « Balise ESP32 ».

**Variante ESP32-C5 (v0.25).** `firmware/esp32c5-balise/esp32c5-balise.ino`, même protocole et
mêmes limites, avec deux choix de plus : « Wi-Fi 5 GHz, canal 36 » et « Wi-Fi 5 GHz et Bluetooth ».
Bande 5150–5250 MHz : 200 mW PIRE au plus, intérieur et extérieur limité (décision Arcep
n° 2022-1960 modifiée). Le logiciel refuse ces deux choix aux autres boîtiers. LED rouge pendant
l'émission. Journal : « Balise ESP32-C5 ». Procédure : fiche OSE, section 9.9. Compilé, pas encore
essayé sur une carte.

**Ce qu'il émet, et seulement sur commande du logiciel :**

- Wi-Fi : un point d'accès « OSE-TEST-xxxx » (xxxx = fin de son adresse), canal 6, mot de
  passe aléatoire (personne ne peut s'y connecter), puissance réglée à 2 dBm ;
- Bluetooth : des annonces non connectables « OSE-TEST-xxxx » toutes les 100 ms, 0 dBm ;
- ou les deux. Durée 1 à 30 minutes, arrêt automatique. **LED rouge allumée** pendant toute
  l'émission. Au démarrage, il n'émet rien.

Bande 2400–2483,5 MHz (M5StickC et ESP32 D1 Mini) : transmission de données à large bande, 100 mW PIRE au plus (décision
Arcep n° 2014-1263 modifiée). Les puissances réglées sont celles demandées au circuit ESP32
par le firmware, non mesurées.

**Procédure.**

1. Branchez le M5StickC (firmware balise), onglet « Balise M5StickC / ESP32 », choisissez le port,
   « Connecter ». Le logiciel affiche son nom et ses adresses Wi-Fi et Bluetooth : rien n'est
   encore émis.
2. Choisissez Wi-Fi, Bluetooth ou les deux, la durée, puis « Allumer la balise ». Bandeau
   rouge « BALISE M5STICKC EN COURS » (ou « BALISE ESP32 EN COURS ») dans la fenêtre.
3. Vérifiez : le Pineapple (Recon) doit lister le point d'accès « OSE-TEST-xxxx », l'appli
   WiGLE l'appareil Bluetooth ; en mode localisation, la jauge doit monter quand vous vous en
   approchez.
4. « Éteindre » ou fin de la durée. Ses adresses sont notées dans `stimulations.csv` : ne la
   confondez pas avec un appareil du client dans l'inventaire.

---

## 3. Traçabilité

Chaque stimulation est ajoutée à `stimulations.csv` dans le dossier de mission (séparateur
« ; », s'ouvre dans Excel) : date et heure, zone, type (Acoustique, Séquence sonore,
Porteuse HackRF, Balayage de porteuses, Signal de test HackRF, Porteuse Flipper, Balise
M5StickC, ESP32 ou ESP32-C5), détail (son, volume, rythme ; étapes de la séquence ; fréquence, gain, bande,
hachage ; nom et adresses de la balise) et durée réelle.

---

## Sources

- Arcep, décision n° 2021-1589 du 29 juillet 2021 modifiant la décision n° 2014-1263
  (conditions d'utilisation des fréquences par les dispositifs à courte portée), annexe :
  bandes, puissances, coefficient d'utilisation et définition (Tobs = une heure) :
  https://www.arcep.fr/uploads/tx_gsavis/21-1589.pdf
- Arcep, consultation publique de septembre 2026 sur le projet de décision suivant : les
  valeurs de ces bandes y sont inchangées :
  https://www.arcep.fr/uploads/tx_gspublication/consultation-projdec-condition-utilisation-frequences-dispositifs-courte-portee-sept2026.pdf
- CEPT, recommandation ERC/REC 70-03 (édition de juin 2024), annexe 1.
- Momentum Firmware mntm-009 (Flipper Zero), `applications/main/subghz/subghz_cli.c`
  (commande `tx_carrier`, mode Debug, messages) et `lib/subghz/devices/cc1101_configs.c`
  (table de puissance 0xC0, « 12dBm ») :
  https://github.com/Next-Flip/Momentum-Firmware/tree/mntm-009
- Great Scott Gadgets, documentation HackRF One, « Typical maximum transmit power » et
  « Setting Gain Controls » (ampli RF environ 11 dB, gain IF d'émission 0–47 dB) :
  https://hackrf.readthedocs.io
