# Chronologie par pièce et alertes « nouvel émetteur »

Panneau **Chronologie par pièce** : onglet à côté de « Mission OSE » (ou menu
**Affichage > Chronologie par pièce (alertes)**). Il faut une mission ouverte.

## Ce qui est réuni

Pour la pièce choisie, dans l'ordre chronologique :

| Source | Ce qui apparaît | D'où ça vient |
|---|---|---|
| HackRF | chaque signal des relevés enregistrés | `mission.json` |
| HackRF (relevé en cours) | signaux vus au moins 2 fois pendant le relevé en cours | balayage en direct |
| Pineapple, M5StickC, Coconut, WiGLE | chaque appareil Wi-Fi / Bluetooth, une ligne par passage (deux observations à plus de 15 min d'écart font deux lignes) | inventaire de la mission |
| Flipper (décodage) | chaque protocole + identifiant décodé | `flipper-subghz.csv` |
| Flipper (balayage) | niveau par fréquence | `flipper-balayage.csv` |

Le M5StickC et le Pineapple apparaissent quand leurs résultats sont importés (arrêt de
l'écoute M5StickC, fin du scan Recon). Le Flipper apparaît pendant l'écoute (journal relu
toutes les 2 s). Le mode « Niveau (RSSI) » et la lecture de badge du Flipper ne sont pas
dans la chronologie (rien de comparable à une référence).

## Règle d'alerte

Un émetteur est **NOUVEAU** s'il n'est pas dans la liste blanche et s'il était absent
pendant la **période de référence** de la pièce : du début de la mission jusqu'à la fin du
dernier relevé HackRF de type « Référence » de cette pièce, plus la marge « Présent si vu »
(2 min par défaut). Tout ce qu'un outil a vu dans la pièce pendant cette période fait
partie de l'empreinte.

- **HackRF** : statut du relevé (« NOUVEAU / suspect » = absent de la référence ou au moins
  6 dB au-dessus, réglage « Nouveau si »). La liste blanche actuelle est réappliquée.
  Un signal plus fort que la référence sur une fréquence déjà présente est une alerte à part.
- **Wi-Fi / Bluetooth** : adresse MAC jamais vue dans la pièce pendant la période de référence.
- **Flipper, décodage** : protocole et identifiant jamais décodés pendant la période de référence.
- **Flipper, balayage** : niveau au moins 6 dB au-dessus du maximum mesuré sur la même
  fréquence pendant la période de référence. Fréquence non mesurée pendant la référence :
  « Non comparé ».

**Sans relevé de référence pour la pièce, rien n'est comparé et aucune alerte n'est levée**
(le panneau l'indique). Faites l'empreinte de référence HackRF en premier, et lancez le
Pineapple / M5StickC / Flipper pendant ou juste après, pour qu'ils entrent dans l'empreinte.

L'alerte n'est levée qu'**une fois par émetteur** (première apparition), dans toutes les
pièces de la mission, même celle qui n'est pas affichée : bip (si coché), bandeau rouge
dans le panneau, message dans la barre d'état, et nombre d'alertes dans le titre de
l'onglet. **Alerte vue** efface le bandeau. À l'ouverture d'une mission, les émetteurs
nouveaux déjà enregistrés sont listés sans bip.

### Adresses changeantes

Les téléphones changent régulièrement d'adresse Wi-Fi (client à MAC privée) et Bluetooth
(BLE « privée aléatoire ») : chaque changement ressemble à un nouvel appareil. Par défaut,
ces adresses restent dans la chronologie avec le statut NOUVEAU mais ne déclenchent pas
d'alerte. Cochez « Alerter aussi sur les adresses Wi-Fi / BLE changeantes » pour les
inclure (plus de bruit). Les adresses BLE statiques et les MAC publiques alertent toujours.

## Liste blanche depuis la chronologie

Sélectionnez une ligne puis **Liste blanche : émetteur sélectionné…** :

- appareil Wi-Fi / Bluetooth : ajouté par son adresse MAC (liste blanche des appareils) ;
- décodage Flipper : ajouté par son protocole et identifiant (liste blanche des appareils,
  par nom) ;
- signal HackRF ou balayage Flipper : ajouté par sa fréquence (liste blanche des émetteurs,
  ± 50 kHz au moins).

## Export

**Exporter (CSV)** écrit `chronologie_<piece>.csv` dans le dossier de mission
(séparateur « ; », s'ouvre dans Excel) : début, fin, source, type, émetteur, niveau,
statut, première apparition, détail.

## Limites

- L'heure de chaque outil compte : le Pineapple est recalé automatiquement, le M5StickC et
  le Flipper sont datés par le PC ; pour un fichier importé à la main, renseignez le
  décalage d'horloge à l'import.
- « Absent de la référence » ne veut pas dire « malveillant » : un téléphone de visiteur,
  une box rallumée, une télécommande utilisée dans la rue apparaissent aussi.
- Un émetteur qui n'émet qu'en 4G (traceur) n'est vu ni par le Pineapple ni par le
  M5StickC : seul le HackRF peut le voir, s'il émet pendant un relevé.
