# Flipper Zero par USB : Sub-GHz et badges 125 kHz (réception et lecture seules)

Le panneau **Flipper Zero (Sub-GHz)** (onglet à côté de « Mission OSE », ou menu
Affichage) utilise le Flipper branché en USB comme **second récepteur** :

- **Niveau (RSSI)** : le niveau reçu sur une fréquence, 4 fois par seconde, avec une courbe
  sur 60 s. Pratique pour se déplacer dans la pièce avec le Flipper pendant que le HackRF
  reste en place (localisation par approche, fiche T8).
- **Décodage télécommandes / capteurs** : le Flipper affiche le protocole et l'identifiant
  des télécommandes, sonnettes, capteurs connus (ex. « Princeton 24bit, Key:0x00ABCD »).
  Si une mission est ouverte, chaque décodage est noté dans `flipper-subghz.csv` du
  dossier de mission, avec la zone et l'heure.

Bandes du Flipper : 300–348, 387–464 et 779–928 MHz (circuit CC1101). Il ne couvre ni le
GSM/4G, ni le Wi-Fi, ni le Bluetooth : c'est le HackRF qui s'en charge.

- **Balayage Sub-GHz** : le Flipper passe environ 1 s sur chacune de ces fréquences, en
  boucle : 315 ; 390 ; 418 ; 433,075 ; 433,92 ; 434,775 ; 446,1 (PMR 446) ; 868,35 ;
  868,95 ; 869,85 ; 915 MHz. Le tableau donne pour chaque fréquence le dernier niveau maximal
  et le maximum depuis le début. Les niveaux sont notés dans `flipper-balayage.csv` de la
  mission. C'est un complément du HackRF pour repérer un émetteur 433/868 MHz qui ne
  transmet que par moments.
- **Lecture badge RFID 125 kHz** : posez un badge ou une étiquette trouvés sur place contre
  le dos du Flipper. Le type (EM4100, HID Prox, Indala…) et l'identifiant s'affichent, puis
  sont notés dans `flipper-rfid.csv` de la mission. La lecture reprend automatiquement pour
  le badge suivant.

**NFC** : la ligne de commande du firmware Momentum mntm-009 n'a pas de commande de lecture
NFC (seulement `nfc field`, qui allume le champ sans rien lire). La lecture NFC n'est donc pas
possible depuis le logiciel : utilisez l'appli NFC du Flipper lui-même.

## Réception seule

Le logiciel n'envoie au Flipper que trois commandes de sa ligne de commande :
`subghz rx_carrier <fréquence>`, `subghz rx <fréquence> 0` et `rfid read`, plus Ctrl+C pour
les arrêter. Toute autre commande est refusée par le logiciel avant d'atteindre le port USB :
aucune émission radio, aucune écriture ni émulation de badge (`subghz tx`, `rfid write`,
`rfid emulate`, `nfc field`…) n'est possible depuis hackrf-spectra.

Remarque sur la lecture RFID : pour lire un badge passif, le Flipper l'alimente par un champ
magnétique 125 kHz d'une portée de quelques centimètres, comme tout lecteur de badge. Il
n'écrit rien sur le badge et ne se fait passer pour aucun badge.

## Préparer le Flipper (une fois)

1. Le niveau (RSSI) utilise la commande `subghz rx_carrier`, que le firmware (Momentum comme
   officiel) ne propose qu'en **mode Debug** : sur le Flipper, **Settings > System > Debug : ON**.
   Le décodage, lui, marche sans le mode Debug.
2. Sur le PC, le module `pyserial` est nécessaire. Dans **radioconda Prompt** :

```bat
pip install pyserial
```

## Procédure d'essai pas à pas

1. Mettez à jour le logiciel (ZIP de la branche ou de la version principale une fois la PR
   fusionnée, décompressé dans `C:\hackrf-spectra`), puis dans **radioconda Prompt**, une
   commande par ligne :

```bat
cd C:\hackrf-spectra
pip install --force-reinstall --no-deps .
pip install pyserial
hackrf-spectra
```

2. Branchez le Flipper en USB, écran d'accueil affiché. **Fermez qFlipper** (il occupe le port)
   et n'ouvrez pas l'appli Sub-GHz du Flipper.
3. Dans hackrf-spectra, onglet **Flipper Zero (Sub-GHz)** : **Rechercher**. Le port du Flipper
   apparaît (ex. « COM5 »).
4. **Niveau** : Mode « Niveau (RSSI) », fréquence 433,920, **Démarrer la réception**. Appuyez sur
   une télécommande 433 MHz (portail, prise télécommandée) près du Flipper : le niveau monte
   (par exemple de −95 à −40 dBm) et la courbe le montre. **Arrêter**.
5. **Décodage** : Mode « Décodage télécommandes / capteurs », 433,920, **Démarrer la réception**,
   appuyez sur la télécommande : une ligne apparaît avec le protocole et la clé. Si une
   mission est ouverte, la ligne est aussi dans `flipper-subghz.csv` de la mission.

6. **Balayage** : Mode « Balayage Sub-GHz (plusieurs fréquences) », **Démarrer la réception**
   (mode Debug nécessaire). Au bout d'environ 15 s, le tableau contient les 11 fréquences.
   Appuyez sur la télécommande 433 MHz près du Flipper : la ligne 433,920 indique un maximum
   nettement plus haut (par exemple −45 dBm au lieu de −85). **Arrêter**.
7. **Badge RFID** : Mode « Lecture badge RFID 125 kHz », **Démarrer la réception**, posez un
   badge 125 kHz (badge d'immeuble, de parking) contre le dos du Flipper : une ligne
   « Badge 125 kHz : EM4100 … » (ou autre type) apparaît en une ou deux secondes. **Arrêter**.
   Les badges NFC 13,56 MHz (cartes bancaires, Navigo, la plupart des badges récents) ne
   sont pas lus par ce mode.

Si le panneau affiche « Commande inconnue du Flipper », activez le mode Debug (étape 1 de la
préparation) ou fermez l'appli Sub-GHz sur le Flipper.

Essai validé le 15/12/2026 sur le Flipper Zero de Frederic (firmware Momentum, hackrf-spectra
0.8.4, Windows) : niveau (RSSI) et décodage d'une télécommande Nice FloR-S 52bit à 433,92 MHz.
