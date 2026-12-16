# Mode localisation (jauge et bip)

Fiche T8, localisation par approche : on choisit un émetteur, puis on se déplace avec
l'antenne en suivant une grande jauge et un bip. Réception seule, comme le reste du logiciel.

Ouverture : menu **Matériel > Mode localisation (jauge et bip)…** ou **Ctrl+L**. La fenêtre
reste ouverte à côté de la fenêtre principale.

## Le bip

| Niveau par rapport au seuil | Bip |
|---|---|
| sous le seuil, ou plus de mesure récente | silence |
| au seuil | un bip grave (400 Hz) par seconde |
| +20 dB | bips plus aigus (1500 Hz) environ 3,5 fois par seconde |
| +40 dB et plus | bips aigus (2600 Hz) toutes les 80 ms, presque continus |

Le bouton **Seuil sous le niveau actuel** place le seuil 3 dB sous la mesure : au départ,
on entend un bip lent ; il accélère quand on s'approche et se tait quand on s'éloigne.
Le refaire à chaque palier pour garder de la marge.

La jauge est orange au-dessus du seuil, bleue en dessous, grise quand la mesure est
périmée. La tendance (▲ / ▼) compare au niveau d'il y a 2 s, ou à la mesure précédente
pour les sources lentes. Le maximum se remet à zéro par son bouton.

## Les sources

### HackRF (fréquence d'écoute du mode zoom)

Le niveau du canal (dBFS) à la fréquence d'écoute, une dizaine de mesures par seconde,
lissé sur 0,3 s. Le bouton **Passer en zoom et activer l'écoute** prépare tout.
Le bip est celui de l'écoute (case « Bip de niveau »), réglé depuis cette fenêtre :
le seuil et le volume sont partagés, et le bip est coupé à la fermeture de la fenêtre.
Le bip de l'écoute suit désormais aussi la cadence (avant : hauteur seule).

Conseil : baisser les gains (ou retirer l'ampli) quand on est près de l'émetteur, sinon
le niveau plafonne et la jauge ne bouge plus.

### M5StickC Plus (Wi-Fi ou BLE)

Le RSSI (dBm) d'un point d'accès Wi-Fi ou d'un appareil BLE choisi dans la liste (triée du
plus fort au plus faible, filtrable par MAC, nom ou fabricant). Firmware `m5stick-scanner`,
port USB en lecture seule. **Une mesure par cycle, soit environ toutes les 8 s** : avancer,
s'arrêter, attendre la mesure suivante. Le bip se tait au-delà de 20 s sans mesure.
Fermer la fenêtre « Scanner M5StickC » avant : un seul programme peut lire le port.

Limite : un téléphone en BLE change d'adresse MAC régulièrement (adresse aléatoire) ;
l'appareil suivi peut alors disparaître de la liste et revenir sous une autre adresse.
Le Wi-Fi du firmware ne voit que les points d'accès (pas les clients).

### WiFi Pineapple (point d'accès)

Le signal (dBm) d'un point d'accès, relu toutes les 2 s pendant un scan Recon de 10 min
relancé tant que la fenêtre tourne. Mêmes appels que « Pineapple en direct » (Recon
seulement, ni PineAP ni désauthentification). Le Pineapple ne donne pas de signal pour
les clients : seuls les points d'accès sont suivis. Une mesure n'est comptée que si le
« vu à » du point d'accès a changé.

**À vérifier sur le matériel** : la documentation Hak5 ne dit pas si les résultats d'un scan
se lisent pendant qu'il tourne, ni si `signal` est la dernière valeur ou la meilleure.
Si la jauge ne bouge pas en déplaçant le Pineapple, c'est cette limite.

## Essai rapide

1. HackRF : une télécommande 433 MHz ou un babyphone. Mode zoom, clic sur le signal,
   Ctrl+L, bouton d'activation, « Seuil sous le niveau actuel », cocher Bip, s'approcher.
2. M5StickC : votre téléphone en partage de connexion (point d'accès). Source M5StickC,
   Démarrer, filtrer sur le nom du partage, Bip, s'éloigner puis revenir.
3. Pineapple : même partage de connexion, source Pineapple, mot de passe, Démarrer.
