# Traceurs Bluetooth, caméras Wi-Fi et voies montantes (v0.17.0)

Trois aides à l'identification, toutes en **réception seule**. Aucune ne rend un appareil
légitime : seule la liste blanche, remplie à la main, le fait.

## 1. Traceurs Bluetooth (M5StickC Plus)

Le firmware `m5stick-scanner` version 2 envoie l'annonce BLE complète (`"adv"`, 31 octets au
plus, scan passif). Le logiciel y reconnaît (`src/hackrf_spectra/inventory/pistes.py`) :

| Annonce | Piste | Source |
| --- | --- | --- |
| Données fabricant Apple 0x004C, type 0x12, longueur 25 | Réseau Localiser d'Apple, **séparé** du propriétaire ; bits 5-4 de l'octet d'état : 1 AirTag, 2 accessoire d'une autre marque, 3 écouteurs, 0 appareil Apple | Heinrich et al., « AirGuard », 2022 (arXiv:2202.11813), tableaux 1 et 3 |
| Même type, annonce courte | Localiser d'Apple, près du propriétaire | idem |
| Service 0xFD5A / 0xFD59 / 0xFD69 | SmartTag enregistré / non enregistré / téléphone Samsung en mode perdu | Yu et al., arXiv:2210.14702 ; Bluetooth SIG member_uuids |
| Service 0xFEED / 0xFEEC | Tile activé / non activé | arXiv:2510.00350 ; Bluetooth SIG |
| Données de service 0xFEAA, trame 0x40 / 0x41 | Réseau Localiser de Google ; 0x41 = mode protection contre le pistage (séparé) | Google, « Find Hub Network Accessory Specification » |
| Données de service 0xFCB2, octet 1 bit 0 = 0 | Protocole commun Apple/Google, séparé | IETF draft-ietf-dult-accessory-protocol |
| Services 0xFE33, 0xFE65 | Chipolo | Bluetooth SIG member_uuids |

Effets : traceur en tête de liste dans la fenêtre du scanner ; mention « ⚠ Traceur : … » dans
l'inventaire, la chronologie et l'export ; un traceur **séparé** (AirTag, accessoire Localiser
d'une autre marque, Google en mode protection, DULT séparé) lève l'alerte « traceur » dans la
chronologie même sans référence et passe SUSPECT dans l'export Intelliris, sauf liste blanche.

Limites : SmartTag et Tile ne disent pas s'ils sont séparés ; les écouteurs et appareils Apple
hors ligne ne sont pas des traceurs (piste sans alerte) ; un traceur dont l'annonce n'est pas
reçue (hors de portée, éteint) n'apparaît pas. Les journaux de l'ancien firmware (sans `adv`)
restent lisibles, sans reconnaissance de traceurs.

## 2. Caméras et modules Wi-Fi (Pineapple, M5StickC, Coconut, WiGLE)

D'après le préfixe MAC (liste IEEE embarquée), pour les adresses publiques seulement :
fabricants de caméras (Hikvision, Ezviz, Dahua, Imou/Huacheng, Uniview, Axis, Reolink, Wyze,
Arlo, Ring, Blink, Netatmo, Hanwha, Mobotix, GeoVision, Milesight, Lorex, Swann, TVT, Imilab,
Yi, Jooan…), modules Wi-Fi d'objets connectés (Espressif, Tuya, Beken, Bouffalo, LB-Link,
Gaoshengda, AI-Link, Fn-Link, AzureWave, Ai-Thinker, Winner Micro, Coolkit, Ingenic, SigmaStar,
Goke) et modules cellulaires (Quectel, SIMCom, Fibocom, u-blox, Sierra Wireless). Chaque nom a
été vérifié dans la liste embarquée (test `tests/test_pistes.py`). Un nom de réseau contenant
« cam », « IPC », « V380 », « EZVIZ », « HIK », « SmartLife », « ESP_ »… donne une piste faible.

Colonne « Piste (indicatif) » ajoutée à `inventaire-appareils.csv`.

## 3. Voies montantes 2G/3G/4G/5G (HackRF, Flipper)

`src/hackrf_spectra/dsp/uplink.py`. Bandes (Arcep, attributions en métropole) : 703–733,
832–862, 880–915, 1710–1785, 1920–1980, 2500–2570 MHz, plus GSM-R 876–880 MHz. Seuls les
terminaux y émettent. La 5G 3,5 GHz (TDD) est exclue : relais et terminaux y partagent la bande.

- Case **« Pièce sans téléphone actif »** (onglet Chronologie) : enregistre l'heure dans
  `mission.json` (`piecesSansTelephone`). Ensuite, tout signal HackRF (ou niveau Flipper) dans
  une voie montante, hors liste blanche, lève l'alerte « téléphone », même s'il existait à la
  référence ; la liste du balayage colore la ligne en orange.
- Plan **« Voies montantes 2G/3G/4G/5G (17 fenêtres) »** dans le balayage et la surveillance
  automatique.

Limites : un téléphone voisin peut déclencher l'alerte (comparer les niveaux dans et hors de la
pièce) ; un terminal en veille n'émet que rarement : rester plusieurs minutes par fenêtre.

## Non essayé sur matériel

Rien de cette version n'a encore été essayé sur le H4M, le M5StickC ou le Pineapple. À faire :
recharger le firmware du M5StickC, vérifier qu'un AirTag éloigné de son iPhone depuis plus de
15 à 30 minutes apparaît « séparé », et qu'un téléphone qu'on sort du mode avion déclenche
l'alerte « téléphone ».
