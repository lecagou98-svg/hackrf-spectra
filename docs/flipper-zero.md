# Flipper Zero par USB : niveau Sub-GHz et décodage (réception seule)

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

## Réception seule

Le logiciel n'envoie au Flipper que deux commandes de sa ligne de commande :
`subghz rx_carrier <fréquence>` et `subghz rx <fréquence> 0`, plus Ctrl+C pour les arrêter.
Toute autre commande est refusée par le logiciel avant d'atteindre le port USB : aucune
émission n'est possible depuis hackrf-spectra.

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

Si le panneau affiche « Commande inconnue du Flipper », activez le mode Debug (étape 1 de la
préparation) ou fermez l'appli Sub-GHz sur le Flipper.

Essai validé le 15/12/2026 sur le Flipper Zero de Frederic (firmware Momentum, hackrf-spectra
0.8.4, Windows) : niveau (RSSI) et décodage d'une télécommande Nice FloR-S 52bit à 433,92 MHz.
