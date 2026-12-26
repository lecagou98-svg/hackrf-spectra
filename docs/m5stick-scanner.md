# Scanner Wi-Fi / BLE passif sur M5StickC Plus

> **Et en 5 GHz ?** Une carte ESP32-C5 avec `firmware/esp32c5-scanner` s'utilise dans la même
> fenêtre et voit aussi les points d'accès 5 GHz : fiche OSE, section 9.9.

Le M5StickC Plus devient un petit scanner **en réception seule** : il écoute les balises des
points d'accès Wi-Fi (2,4 GHz) et les annonces Bluetooth basse consommation (BLE) autour de
lui, puis envoie la liste au PC par le câble USB. hackrf-spectra l'affiche en direct et
l'ajoute à l'inventaire de la mission à l'arrêt, comme un fichier WiGLE ou Pineapple.

Le firmware se trouve dans `firmware/m5stick-scanner/m5stick-scanner.ino`. Il est écrit pour
ce logiciel et ne contient **aucune** fonction d'émission :

- Wi-Fi : scan passif (pas de demande de sondage), aucune connexion, aucun point d'accès créé ;
- BLE : scan passif (pas de « scan request »), aucune connexion, aucune annonce émise ;
- le logiciel ne fait que **lire** le port USB du boîtier ; il ne lui envoie rien.

N'utilisez pas Marauder pour cet usage : il contient des fonctions d'attaque (désauthentification,
faux points d'accès).

**Version 2 du firmware (hackrf-spectra 0.17.0)** : chaque ligne BLE porte aussi l'annonce
complète en hexadécimal (`"adv"`), lue par le logiciel pour reconnaître les traceurs (AirTag,
SmartTag, Tile, réseau Localiser de Google…, voir `docs/traceurs-cameras-montantes.md`).
Rechargez le firmware pour en profiter ; l'ancien reste lisible, sans reconnaissance de traceurs.

## Ce que le scanner voit, et ce qu'il ne voit pas

- Il voit les **points d'accès** Wi-Fi 2,4 GHz (caméras Wi-Fi, box, points d'accès mobiles) avec
  leur canal et leur niveau. L'ESP32 ne capte pas le 5 GHz, ni les téléphones clients : pour eux,
  utilisez le Pineapple ou le Coconut.
- Il voit les appareils **BLE** qui s'annoncent (balises, traceurs type Tile ou AirTag, montres…).
  Pour chacun, il donne le **type exact d'adresse** (publique ou aléatoire), ce que WiGLE ne donne
  pas : le logiciel n'affiche donc un fabricant d'après la MAC que si l'adresse est publique.
- Il ne voit pas le Bluetooth « classique » (oreillettes anciennes), ni la 4G/5G.
- Un cycle dure environ 8 s (Wi-Fi sur 13 canaux, puis 4 s de BLE). L'écran et la LED restent
  éteints : seul le moniteur série (ou hackrf-spectra) montre que le boîtier travaille.

## 1. Installer le firmware (une seule fois)

À faire sur le PC Windows, avec le M5StickC Plus branché en USB.

1. Téléchargez et installez **Arduino IDE 2** depuis le site arduino.cc.
2. Ouvrez Arduino IDE, menu **File > Preferences** (Fichier > Préférences). Dans
   « Additional boards manager URLs », collez :
   `https://espressif.github.io/arduino-esp32/package_esp32_index.json`
   puis cliquez **OK**.
3. Menu **Tools > Board > Boards Manager** (Outils > Carte > Gestionnaire de cartes). Cherchez
   **esp32**, choisissez **esp32 by Espressif Systems**, sélectionnez une version **3.3.x**
   (pas 4.x) et cliquez **Install**.
4. Ouvrez le fichier `C:\hackrf-spectra\firmware\m5stick-scanner\m5stick-scanner.ino`
   (**File > Open**).
5. Menu **Tools > Board > esp32 > M5StickCPlus**.
6. Menu **Tools > Port** : choisissez le port COM du boîtier (par exemple `COM5`). S'il n'y a
   aucun port, installez le pilote **FTDI** indiqué sur la page « M5StickC Plus » du site
   docs.m5stack.com, débranchez et rebranchez le boîtier (la documentation M5Stack précise qu'il
   faut parfois installer ce pilote deux fois).
7. Cliquez sur la flèche **Upload** (Téléverser). Attendez « Done uploading ».
8. Pour vérifier : menu **Tools > Serial Monitor**, vitesse **115200** (liste en bas à droite
   du moniteur), puis appuyez une fois sur le bouton de reset du boîtier (petit bouton sur le
   côté gauche) pour revoir le démarrage. Vous devez lire :

   ```
   m5stick-scanner : demarrage
   m5stick-scanner : cause du dernier redemarrage = mise sous tension
   m5stick-scanner : memoire libre = ... octets
   m5stick-scanner : Wi-Fi pret (scan passif)
   m5stick-scanner : Bluetooth pret (scan passif)
   m5stick-scanner : memoire libre = ... octets
   m5stick-scanner : pret, premier cycle Wi-Fi puis BLE (environ 8 s)
   {"format":"hackrf-spectra-scanner","version":1,"materiel":"M5StickC Plus"}
   ```

   puis des lignes `{"type":"wifi",...}`, `{"type":"ble",...}` et `{"type":"cycle","n":1}`.
   **Fermez ensuite le moniteur série** (sinon hackrf-spectra ne pourra pas ouvrir le port),
   puis fermez Arduino IDE.

   En cas de problème : si les lignes `m5stick-scanner : demarrage` reviennent sans cesse, le
   boîtier redémarre en boucle ; la ligne « cause du dernier redemarrage » dit pourquoi
   (PLANTAGE, BAISSE DE TENSION…). Notez la dernière ligne lisible avant le redémarrage.
   Si le moniteur n'affiche que des carrés, vérifiez la vitesse 115200 et que la carte choisie
   est bien **M5StickCPlus**.

Pour revenir au firmware d'origine plus tard, suivez la page « restore factory » du M5StickC
Plus sur docs.m5stack.com.

## 2. Mettre à jour hackrf-spectra

1. Sur la page GitHub du dépôt, ouvrez la branche de la PR, puis **Code > Download ZIP**.
2. Décompressez le ZIP dans `C:\hackrf-spectra` (remplacez l'ancien contenu).
3. Ouvrez **radioconda Prompt**, puis tapez une commande par ligne :

```bat
cd C:\hackrf-spectra
pip install pyserial
pip install --force-reinstall --no-deps .
hackrf-spectra
```

`pip install pyserial` n'est à faire qu'une fois (déjà fait si vous avez installé la PR Flipper).

## 3. Procédure d'essai

1. Dans hackrf-spectra, ouvrez ou créez une mission (panneau **Mission**).
2. Choisissez la zone (par exemple « Bureau »).
3. Menu **Matériel > Scanner M5StickC Plus en direct…** en haut de la fenêtre. (Le même bouton
   se trouve tout en bas du panneau Mission, section **Appareils Wi-Fi / Bluetooth**.)
4. Dans la fenêtre, choisissez le port USB du boîtier (bouton **Rechercher** si la liste est
   vide), vérifiez la zone, puis cliquez **Démarrer l'écoute**.
5. Après une dizaine de secondes, la liste se remplit : type, MAC, fabricant ou nature de
   l'adresse, nom, niveau en dBm. Allumez un appareil connu (téléphone en partage de connexion,
   montre, écouteurs BLE) : il doit apparaître.
6. Pendant l'écoute, vous pouvez faire votre relevé avec le HackRF.
7. Cliquez **Arrêter et importer**. Le message indique le nombre d'appareils importés ; ils
   apparaissent dans l'inventaire de la mission et dans les commentaires des signaux du relevé
   fait au même moment.

Le journal brut est enregistré dans le dossier de mission, sous-dossier `inventaire\`, avec un
nom du type `m5stick_2026-12-14_101500.jsonl`. Il peut être ré-importé avec le bouton
**Importer un fichier…** dans une autre mission. L'heure de chaque ligne est celle du PC à la
réception : il n'y a pas de décalage d'horloge à régler.

## En cas de problème

| Symptôme | Cause probable |
|---|---|
| « port COMx inaccessible » | Le moniteur série d'Arduino IDE est encore ouvert : fermez-le. |
| Aucun port dans la liste | Pilote FTDI absent, câble de charge seule, ou pyserial non installé. |
| « Écoute en cours… » sans appareil après 15 s | Le firmware n'est pas installé (étape 1) ou mauvais port. |
| Seulement du Wi-Fi, aucun BLE | Pièce sans appareil BLE actif ; essayez avec une montre ou un traceur. |
