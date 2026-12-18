# Objets test du kit : mise en évidence sur la cascade

Menu **Matériel > Objets test du kit (déclarer avant le balayage)…** ; interrupteur dans
**Affichage > Faire ressortir les objets test repérés (magenta)**.

## Principe

Les objets apportés pour les essais (fiche OSE, section 14 : balise ESP32 / M5StickC
`OSE-TEST-xxxx`, Tile Mate, caméra Tapo C100, talkies PMR446, télécommande) sont **déclarés au
départ**, avant le balayage. Quand l'un d'eux est repéré, il ressort à l'écran :

- bande magenta (clignotante ou fixe) sur le spectre et sur la cascade, à sa fréquence ;
- étiquette « ★ nom » en haut de la cascade ;
- bandeau « OBJET TEST REPÉRÉ » sous la cascade : nom, source, fréquence, niveau ou nom vu ;
- en mode balayage, ligne du signal en magenta dans la liste, colonne « Ressemble à » :
  « ★ Objet test : nom » (objets déclarés par fréquence seulement).

Le magenta n'existe pas dans la palette de la cascade (« inferno », du noir au jaune) : il ne se
confond pas avec un signal. Sur la cascade, la bande n'a pas de trait central : la trace du
signal reste visible ; le clignotement (0,5 s) la découvre aussi.

## Déclarer un objet

| Moyen | Pour | Repéré quand |
|---|---|---|
| Identifiant = adresse MAC (« Depuis l'inventaire… ») | Tile, caméra Tapo, tout appareil Wi-Fi / BLE | cette adresse est observée |
| Identifiant = morceau de nom (insensible à la casse) | balise `OSE-TEST`, réseau d'essai | un SSID / nom BLE le contient |
| Identifiant = protocole ou numéro Flipper (`Princeton`, `Sn:0x1A2B`) | télécommande décodée | une ligne de `flipper-subghz.csv` le contient |
| Fréquence + largeur (« Modèle du kit », « Signal sélectionné ») | talkies, télécommande, tout signal HackRF | un signal HackRF détecté recouvre la plage |

Un objet peut avoir à la fois un identifiant et une fréquence. Sans l'un ni l'autre, la fenêtre
refuse de valider (l'objet ne pourrait jamais être repéré).

Durées : un signal HackRF reste marqué 5 s après sa dernière détection ; une observation Wi-Fi,
BLE ou Flipper compte pendant 10 min. Le scanner M5StickC est lu **en direct** (avant l'import
à l'arrêt) ; le Pineapple compte une fois son scan importé.

Placement : fréquence déclarée si elle existe ; sinon canal observé (Wi-Fi 20 MHz, BLE 2 MHz) ;
BLE sans canal connu : les trois canaux d'annonce 2402, 2426 et 2480 MHz ; Wi-Fi sans canal :
bandeau seulement.

La liste est gardée dans les réglages du logiciel (pas dans la mission) : le kit se déclare une
fois et sert pour tous les essais.

## Limites

- **Visuel seulement** : ni statut, ni liste blanche, ni alerte, ni rapport ne changent. Un objet
  test oublié dans la pièce reste un émetteur comme un autre : retirez-le, ou décochez-le, avant
  le contrôle réel.
- Une plage déclarée par fréquence marque tout signal qui y tombe (talkie du voisin compris).
- Un canal Wi-Fi est partagé : un objet reconnu par son adresse est marqué sur son canal, mais
  la liste des signaux HackRF ne le reporte pas (le signal du canal peut venir d'un autre
  appareil).
