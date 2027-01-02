# Inventaire des appareils Wi-Fi et Bluetooth (v0.6)

Le logiciel lit les fichiers enregistrés par vos autres outils, puis indique pour chaque
signal d'un relevé les appareils Wi-Fi et Bluetooth vus **dans la même pièce, au même
moment**. Il ne fait que lire ces fichiers : il n'émet rien, ne déconnecte personne et ne
crée aucun faux point d'accès.

## Ce que l'inventaire peut dire, et ce qu'il ne peut pas dire

- Il donne l'**adresse MAC**, le **fabricant** quand le préfixe de l'adresse est enregistré
  (liste de l'IEEE embarquée, sans Internet), le **nom** (SSID, nom Bluetooth) et le
  fabricant annoncé par un appareil BLE (liste du Bluetooth SIG).
- Une **MAC privée** (aléatoire), courante sur les téléphones et ordinateurs récents, ne
  désigne aucun fabricant. Elle est signalée comme telle et peut changer d'un jour à
  l'autre : pour la liste blanche, retenez plutôt le **nom** de l'appareil.
- En Bluetooth basse consommation (BLE), l'appli WiGLE ne dit pas si l'adresse est
  publique ou aléatoire. Le fabricant tiré du préfixe est donc affiché « (si MAC publique) ».
- « Présent » veut dire « vu dans la même zone pendant le relevé, à la marge près ». Cela
  **ne prouve pas** que l'appareil est la source du signal. Un traceur qui n'utilise que
  le réseau mobile (2G/4G) n'apparaît ni en Wi-Fi ni en Bluetooth.
- L'IMEI d'un téléphone ou d'un traceur n'est jamais visible : il n'est pas émis en clair,
  et le capter serait illégal.
- Les lignes « antennes-relais » (LTE, NR, GSM…) du fichier WiGLE sont les antennes de
  l'opérateur que voit votre téléphone. Elles sont comptées puis écartées.

## Récupérer les fichiers de vos outils

| Outil | Fichier | Comment l'obtenir |
|---|---|---|
| WiFi Pineapple Mark VII | JSON du scan Recon | Interface web, page **Recon** : lancez un scan dans la pièce, puis téléchargez les résultats du scan au format JSON |
| WiFi Coconut | pcap | Dans une invite de commandes, depuis le dossier du logiciel Coconut : `wifi_coconut --pcap=bureau.pcap` (Ctrl+C pour arrêter) |
| Appli WiGLE (Android) | CSV | Onglet **Base de données** > **Exporter le parcours vers CSV**, puis copiez le fichier du téléphone vers le PC (câble USB) |
| Pineapple Pager | CSV WiGLE | Seulement avec un GPS USB branché (commandes `WIGLE_START` / `WIGLE_STOP`), fichiers dans `/root/loot/wigle/` |
| Kismet | `.kismet` ou JSON | Fichier `.kismet` créé dans le dossier où Kismet a été lancé, copié **après** son arrêt. Voir [kismet.md](kismet.md) |
| Flipper Zero | aucun | Pas de scan Bluetooth exportable : notez à la main les fréquences Sub-GHz relevées |

Un fichier pcapng (format récent de Wireshark) doit d'abord être enregistré en pcap :
Wireshark > Fichier > Enregistrer sous > « Wireshark/tcpdump - pcap ».

### Les horloges

La corrélation se fait à l'heure. Au début de la mission, comparez l'heure de chaque outil
à celle du PC. Si un outil avance (ou retarde), indiquez l'écart à l'import, en secondes
(négatif s'il retarde). Exemple : le Pineapple affiche 10 h 32 quand le PC affiche
10 h 30, il avance de 120 s.

L'appli WiGLE écrit ses heures en temps universel (UTC) : le logiciel en tient compte, il
n'y a pas d'écart à saisir pour un téléphone à l'heure.

## Procédure d'essai pas à pas

À faire chez vous, sur le PC Windows, avec le H4M et l'appli WiGLE (le Pineapple et le
Coconut en option).

### 1. Mettre à jour le logiciel

1. Sur la page GitHub du dépôt, ouvrez la branche de la PR, puis **Code > Download ZIP**.
2. Décompressez le ZIP dans `C:\hackrf-spectra` (remplacez l'ancien contenu).
3. Ouvrez **radioconda Prompt**, puis tapez une commande par ligne :

```bat
cd C:\hackrf-spectra
pip install --force-reinstall --no-deps .
hackrf-spectra
```

Aucune nouvelle dépendance n'est nécessaire.

### 2. Enregistrer les appareils de la pièce

1. Sur le téléphone, ouvrez WiGLE, activez la localisation et le Bluetooth, puis lancez
   l'enregistrement (bouton de scan) dans la pièce d'essai.
2. Allumez dans la pièce un appareil Wi-Fi ou Bluetooth connu (une enceinte, un casque,
   un téléphone en partage de connexion).
3. En option : lancez un scan Recon sur le Pineapple, et/ou `wifi_coconut --pcap=essai.pcap`.

### 3. Faire un relevé avec le HackRF pendant ce temps

1. Dans hackrf-spectra : **Mission > Nouvelle mission sans fiche…**, nom « Essai inventaire ».
2. Zone : tapez « Salon » (ou le nom de la pièce).
3. Mode balayage, plan T6 ou plage 2400–2500 MHz, puis **Démarrer le relevé**.
4. Attendez 2 à 3 minutes, puis **Arrêter le relevé**.

### 4. Importer les fichiers

1. Dans WiGLE : **Base de données > Exporter le parcours vers CSV**. Copiez le fichier sur le PC.
2. Dans hackrf-spectra, section **Appareils Wi-Fi / Bluetooth** : **Importer un fichier…**,
   choisissez le CSV, zone « Salon », écart 0 s, **OK**.
3. Le compte rendu indique le nombre d'appareils, et les antennes-relais écartées.
4. Recommencez avec le JSON du Pineapple et/ou le pcap du Coconut si vous les avez.

### 5. Vérifier le résultat

1. Cliquez sur le relevé dans **Relevés de la mission**. La liste des appareils présents
   se remplit, avec en rouge ceux de la même bande ou du même canal que le signal le plus fort.
2. Vérifiez que l'appareil allumé à l'étape 2 y figure, avec son fabricant ou « MAC privée ».
3. Sélectionnez-le, puis **Liste blanche : appareil sélectionné…** : il disparaît de la liste.
4. **Voir l'inventaire complet** ouvre `inventaire-appareils.csv` (un appareil par ligne).
5. **Exporter le paquet pour Intelliris**, puis importez-le dans Intelliris comme d'habitude :
   les appareils présents apparaissent dans le commentaire des signaux, et chaque appareil
   de l'inventaire figure dans la section « Détections Wi-Fi, Bluetooth et Sub-GHz » de la
   fiche de contrôle (et de son PDF).

Si un fichier est refusé, notez le message exact et envoyez-moi le fichier (ou ses
premières lignes) : les exports peuvent varier d'une version de firmware à l'autre.

## Où sont rangées les données

Dans le dossier de la mission :

- `inventaire/` : copie de chaque fichier importé et `inventaire.json` (observations) ;
- `inventaire-appareils.csv` : l'inventaire, un appareil par ligne ;
- `synthese-signaux.csv` : nouvelle colonne « Appareils Wi-Fi / Bluetooth présents ».

Avec des détections, le paquet est en version 2 du format d'échange : il faut un Intelliris
à jour. Pour un Intelliris ancien, décochez « Inclure les détections Wi-Fi, Bluetooth et
Sub-GHz » avant l'export : le paquet reste en version 1 (relevés spectraux seulement).

## Sources des formats

- Pineapple Mark VII, schéma Recon (`APResults`, `UnassociatedClientResults`…) :
  <https://github.com/hak5/mk7-docs/blob/master/docs/rest/recon/recon.md>
- WiFi Coconut, options `--pcap` et `--plain-dot11` : <https://www.kali.org/tools/hak5-wifi-coconut/>
- WiGLE, en-tête `WigleWifi-1.6`, colonnes et heures en UTC :
  <https://github.com/wiglenet/wigle-wifi-wardriving> (`ObservationUploader.java`, `NetworkType.java`)
- Préfixes MAC : fichier `manuf-data.c` de Wireshark (listes de l'IEEE) ; fabricants
  Bluetooth : `company_identifiers.yaml` du Bluetooth SIG. Pour les rafraîchir :
  `python tools/make_vendor_data.py manuf-data.c company_identifiers.yaml`.
