# Importer les détections de Kismet (lecture seule)

[Kismet](https://www.kismetwireless.net/) est un logiciel libre qui écoute le Wi-Fi (et d'autres
radios selon le récepteur). Il tourne sur un Raspberry Pi ou un PC Linux. HackRF Spectra lit ses
détections et les ajoute à l'inventaire de la mission : présence pendant un relevé, liste
blanche, chronologie, alertes et export, comme pour le Pineapple.

## Ce qui a été vérifié, et ce qui ne l'a pas été

- **Vérifié le 02/01/2027** sur un vrai serveur Kismet 2026-10-R1 (Linux), nourri de captures
  simulées : fichier `.kismet`, JSON, lecture en direct par l'API, mot de passe refusé, clé d'API
  en lecture seule, traceurs (AirTag, SmartTag, Tile, Google, DULT, Chipolo).
- **Pas essayé** : adaptateur Wi-Fi réel, Raspberry Pi, source Bluetooth de Linux
  (`hci0`, dont les champs ont d'autres noms), autres versions de Kismet.

## Matériel

- Un Raspberry Pi ou un PC démarré sous Linux. Sous Windows, même avec WSL, Kismet
  [ne capture pas le Wi-Fi local](https://www.kismetwireless.net/docs/readme/installing/windows/).
- Un adaptateur USB capable d'écouter (mode « monitor »). L'Alfa AWUS036ACM (puce MT7612U, 2,4 et
  5 GHz) fait partie des [adaptateurs bien pris en charge](https://www.kismetwireless.net/docs/readme/datasources/wifi-linux/).
- Ni GPS ni écran ne sont nécessaires.

## Discrétion radio

- L'écoute Wi-Fi de Kismet est passive. Mais le Wi-Fi et le Bluetooth **intégrés** du Pi peuvent
  émettre : coupez-les (`dtoverlay=disable-wifi` et `dtoverlay=disable-bt` dans
  `/boot/firmware/config.txt`, section `[all]`, puis redémarrez). Pas essayé sur un Pi 5 :
  vérifiez avec `ip link` que `wlan0` a disparu et avec `hciconfig -a` qu'aucun `hci` ne reste.
- Pour le Bluetooth de Linux, la [documentation de Kismet](https://www.kismetwireless.net/docs/readme/datasources/bluetooth-hci-bluetooth/)
  se contredit : elle parle à la fois d'un scan actif et d'un scan passif. Considérez qu'il **peut
  émettre** et ne l'utilisez qu'après le relevé HackRF. Laissez `probe=off`.

## En direct

1. Lancez Kismet et ouvrez une fois `http://adresse-du-pi:2501` dans le navigateur pour choisir
   l'identifiant et le mot de passe. Vérifiez qu'une source est active.
2. Dans HackRF Spectra, mission ouverte : **Matériel > Kismet en direct (Raspberry Pi ou PC
   Linux)…** (ou le bouton du panneau Mission).
3. Adresse, port 2501, identifiants, zone, durée, puis **Lancer l'écoute**.

Le logiciel relève les appareils toutes les 5 secondes et ne garde que ceux entendus **depuis le
début de l'écoute**. Il compare aussi l'heure de Kismet à celle du PC et corrige l'écart. Le relevé
est gardé dans `inventaire/kismet-direct_….json` avec son empreinte SHA-256.

**Sécurité.** Deux adresses de l'API seulement sont appelées (l'heure, la liste des appareils) ;
toute autre est refusée avant l'envoi. Mot de passe et clé d'API ne sont pas enregistrés. La
liaison est en HTTP, donc **non chiffrée** : utilisez un câble Ethernet direct entre le Pi et le PC,
pas le réseau du client. Une clé d'API de rôle `readonly` évite d'envoyer le mot de passe
administrateur.

## Par fichier

- **`.kismet`** (conseillé) : le fichier est créé dans le dossier où Kismet a été lancé. Arrêtez
  Kismet **avant** de le copier. Chaque trame y est datée.
- **JSON ou ekjson** : sortie de `kismetdb_dump_devices` (sans l'option `-j`) ou de l'API. Il ne
  donne que la première et la dernière heure de chaque appareil : un appareil présent entre les deux
  peut manquer dans la corrélation avec un relevé.

Un fichier est rattaché à **une seule** zone : lancez Kismet une fois par pièce. L'écart d'horloge
est à saisir à la main : un Pi sans Internet ni pile d'horloge n'est pas à l'heure.

## Ce que le logiciel écarte

Kismet liste aussi des adresses qui n'émettent pas dans la pièce. Le compte rendu d'import donne
leur nombre :

- appareils **filaires** derrière une box (type « Wi-Fi Bridged ») ;
- adresses **citées** comme destinataires mais jamais reçues par radio (sans niveau de signal) ;
- autres radios suivies par Kismet (capteurs 433 MHz, Zigbee, drones…), que l'inventaire ne sait
  pas encore ranger.

## Limites

- En direct et en JSON, l'heure « vu à » d'un client peut être prolongée par la box qui relaie ses
  trames. Le fichier `.kismet` n'a pas ce défaut : le logiciel y relit chaque trame Wi-Fi.
- Pour les traceurs, Kismet ne rend pas l'annonce brute. Le logiciel la reconstitue à partir des
  champs fournis pour réutiliser ses propres règles de reconnaissance.

## Sources

- API : [appareils](https://www.kismetwireless.net/docs/api/devices/),
  [connexion et clés](https://www.kismetwireless.net/docs/api/login/),
  [champs](https://www.kismetwireless.net/docs/api/command_param/),
  [heure du serveur](https://www.kismetwireless.net/docs/api/system/).
