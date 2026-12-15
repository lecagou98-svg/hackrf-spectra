# WiFi Coconut en direct (écoute passive)

Le bouton **Coconut en direct (écoute passive)…** (panneau Mission, section « Appareils
Wi-Fi / Bluetooth ») lance le programme `wifi_coconut` de Hak5 sur le Coconut branché en
USB. Les 14 radios du Coconut écoutent tous les canaux Wi-Fi 2,4 GHz en même temps. La
fenêtre affiche les appareils au fur et à mesure (fabricant, nom, signal) et, à l'arrêt,
importe la capture dans la zone choisie, comme un import manuel.

La capture (`coconut_AAAA-MM-JJ_HHMMSS.pcap`) et le journal du programme (`.log`) sont
enregistrés directement dans le dossier `inventaire/` de la mission.

Le Coconut n'écoute que la bande 2,4 GHz : pour le 5 GHz, utilisez le Pineapple.

## Préparer le PC (une fois, d'après la documentation Hak5)

1. **Pilote** : branchez le Coconut. Ouvrez **Zadig** (celui déjà utilisé pour le HackRF),
   **Options > List All Devices**, choisissez une radio « 802.11n WLAN » (ID USB 148F 5370),
   pilote **WinUSB**, puis **Replace Driver**. Une seule radio suffit : les 14 sont mises à jour.
   Attention : si votre PC a une clé Wi-Fi USB du même type (rt2800), elle cessera de marcher.
2. **Programme** : téléchargez la version « win64 » des outils Coconut sur le portail Hak5
   (downloads.hak5.org/coconut), puis décompressez-la, par exemple dans `C:\coconut`.
3. **Vérification** : dans une invite de commandes, une commande par ligne :

```bat
cd C:\coconut
wifi_coconut.exe --list-coconuts
```

   Le Coconut doit apparaître. Windows peut demander une confirmation (programme non signé).

## Procédure d'essai pas à pas

1. Mettez à jour hackrf-spectra (ZIP de la branche ou de la version principale une fois la PR
   fusionnée, décompressé dans `C:\hackrf-spectra`), puis dans **radioconda Prompt** :

```bat
cd C:\hackrf-spectra
pip install --force-reinstall --no-deps .
hackrf-spectra
```

2. Ouvrez ou créez une mission (panneau **Mission OSE** à droite), puis menu
   **Matériel > WiFi Coconut en direct…** en haut de la fenêtre. (Le même bouton se trouve tout
   en bas du panneau Mission, section **Appareils Wi-Fi / Bluetooth**.)
3. **Programme** : **Parcourir…** et choisissez `C:\coconut\wifi_coconut.exe` (retenu pour la suite).
   Zone : « Salon ».
4. **Démarrer l'écoute**. Après quelques secondes, la liste se remplit : « Wi-Fi (point d'accès)
   …, fabricant, « nom du réseau », −45 dBm ». Le nombre d'appareils et de trames monte.
5. Faites en même temps un relevé avec le HackRF dans la même zone (panneau Mission).
6. **Arrêter et importer** : le compte rendu indique le fichier importé. Fermez la fenêtre, puis
   cliquez sur le relevé pour voir les appareils présents.

Si la fenêtre indique « wifi_coconut s'est arrêté », le message du programme est affiché à la
suite : en général, le pilote WinUSB n'est pas installé (étape 1 de la préparation).
