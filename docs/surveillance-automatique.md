# Surveillance automatique (menu « Surveillance »)

Pour les pièces où l'on ne peut pas rester : le matériel est posé discrètement, le
logiciel fait seul une empreinte de référence, puis des balayages de contrôle comparés à
cette référence, à l'heure choisie ou toutes les X heures. On revient chercher le
matériel et on lit les résultats.

Réception seule : rien n'est émis.

## Déroulé

1. Ouvrez (ou créez) la mission, branchez le HackRF, choisissez la source « HackRF One ».
2. Réglez les **gains** (panneau de gauche) comme pour un relevé normal. Ils restent les
   mêmes pour la référence et tous les contrôles : c'est ce qui rend la comparaison valable.
3. Menu **Surveillance > Surveillance automatique…** (Ctrl+Maj+S) :
   - **Pièce (zone)** et **Antenne** : notées dans chaque relevé ;
   - **Bandes** : par défaut toutes les bandes à risque, fiche T6 + complément 4G/5G et
     Wi-Fi 5 GHz (36 fenêtres). La vue d'ensemble 1–6000 MHz va plus vite mais en cases de
     250 kHz, moins sensible aux émetteurs faibles ;
   - **Durée par fenêtre** : 30 s par défaut (durée d'une empreinte de référence dans la
     fiche T6), soit environ 18 minutes par balayage complet. Plus long = plus de chances de
     voir un émetteur qui n'émet que par moments (micro à déclenchement vocal, balise) ;
   - **Référence** : nouvelle empreinte tout de suite, ou celle déjà faite dans la pièce ;
   - **Contrôle après** : délai entre la fin de la référence et le premier contrôle ;
   - **Puis répéter toutes les … h, jusqu'au …** : pour laisser le matériel plusieurs jours ;
   - **Énergie** : voir plus bas.
   - **Mode discret** : PC verrouillé (mot de passe ou PIN pour revoir l'écran) et écran
     éteint 15 s après le départ, capot rabattable sans mise en veille, écran du PortaPack et
     LED USB/RX du HackRF éteints. Détails et limites : `docs/mode-discret.md`.
4. **Démarrer la surveillance**, puis quittez la pièce. La barre d'état et la fenêtre
   indiquent l'heure du prochain balayage.

Au retour :

- chaque balayage est un relevé normal de la mission (liste « Relevés », PNG + CSV), comparé
  à la référence de la pièce : les nouveaux signaux sont en rouge (« NOUVEAU / suspect ») ;
- le journal `surveillance.csv` du dossier de mission donne une ligne par balayage :
  heure, relevé, nombre de signaux, nombre de nouveaux, erreurs éventuelles ;
- **Arrêter** termine la surveillance (le balayage en cours est enregistré).

Si le HackRF ne répond pas (débranché, veille USB), le logiciel réessaie 3 fois à 30 s
d'intervalle, note l'échec au journal et passe au contrôle suivant. Aucune fenêtre
d'erreur ne s'ouvre pendant la surveillance.

Un contrôle manqué (PC resté en veille) est fait dès le réveil ; si plusieurs ont été
manqués, un seul est fait, puis la cadence prévue reprend.

## Énergie : PC et matériel

Entre deux balayages, **le HackRF est fermé** : plus de réception ni de calcul. Il reste
alimenté par l'USB (voir « Consommation »).

Deux choix pour le PC :

| Choix | Comment | Fiabilité |
|---|---|---|
| **PC allumé en continu** (par défaut) | Le logiciel empêche la mise en veille automatique ; Windows éteint l'écran selon ses réglages. | Sûr. Consomme davantage. |
| **PC en veille entre deux balayages** | Après chaque balayage, le logiciel programme un réveil 90 s avant le suivant, puis met le PC en veille au bout de 60 s. | Dépend du PC : **testez d'abord** avec « Tester le réveil ». |

Ce que dit la documentation Microsoft sur la veille programmée :

- le réveil par minuterie n'a lieu que si **« Autoriser les minuteurs de réveil »** est
  activé (Panneau de configuration > Options d'alimentation > Modifier les paramètres du
  mode > Paramètres d'alimentation avancés > Veille) ; sur batterie, ce réglage est
  souvent désactivé ;
- sur les PC récents en **« veille moderne »** (Modern Standby, S0), ce réglage est souvent
  absent et le réveil programmé n'est pas garanti. Pour savoir quel type de veille a votre
  PC, tapez `powercfg /a` dans une invite de commandes : « Veille (S3) » ou « Veille (S0
  Faible consommation) » ;
- après un réveil automatique, Windows se rendort au bout d'environ 2 minutes si aucun
  logiciel ne le retient : HackRF Spectra le retient 3 minutes avant chaque balayage ;
- l'écran ne se rallume pas lors d'un réveil automatique (utile pour la discrétion).

Le bouton **Tester le réveil** met le PC en veille 2 minutes et affiche à quelle heure il
s'est réveillé. Ne touchez à rien pendant le test. Si le PC ne se réveille pas seul,
gardez « PC allumé en continu ».

### Réglages Windows avant de partir

- **Capot** : si l'ordinateur portable reste fermé, réglez « Lorsque je ferme le capot :
  Ne rien faire » (Options d'alimentation), sinon il se met en veille quoi que fasse le
  logiciel.
- **Mises à jour** : Paramètres > Windows Update > « Suspendre les mises à jour » pour la
  durée de la surveillance. Un redémarrage automatique arrêterait la surveillance.
- **Son coupé** et luminosité au minimum, pour la discrétion.
- Laissez HackRF Spectra au premier plan, session ouverte.

## Plusieurs matériels sur un hub USB alimenté

Le HackRF demande **500 mA sous 5 V** sur son port USB ; la documentation Great Scott
Gadgets conseille un **hub USB alimenté** si le PC peine à les fournir. Un port USB 2.0
standard fournit justement 500 mA : un hub non alimenté ne peut pas porter le HackRF et un
autre appareil.

Avec un hub alimenté (bloc secteur ou alimentation USB-C) on peut brancher ensemble le
HackRF (ou H4M), le Flipper Zero et le M5StickC Plus. Le WiFi Pineapple Mark VII demande
au moins 2 A (Hak5) : donnez-lui sa propre alimentation plutôt que le hub.

À savoir :

- **la surveillance automatique ne pilote aujourd'hui que le HackRF**. Le Flipper, le
  M5StickC et le Pineapple peuvent rester branchés mais ne font pas de balayage programmé ;
  les ajouter au cycle est possible dans une version suivante ;
- un hub ne permet pas de couper l'alimentation d'un appareil par logiciel sous Windows :
  le H4M reste allumé entre deux balayages ;
- utilisez des câbles courts et de bonne qualité : un câble trop fin fait chuter la
  tension et le HackRF peut décrocher.

## Accu externe (batterie USB)

Ordres de grandeur sourcés :

- HackRF One : 500 mA sous 5 V nécessaires, soit 2,5 W (documentation HackRF) ;
- PortaPack H2 (proche du H4M) : 250 mA au menu, 550 mA en pointe en réception avec le son
  à fond (wiki du firmware Mayhem). Le H4M n'est pas mesuré dans cette documentation.

Calcul d'autonomie : **heures ≈ capacité en Wh × 0,8 ÷ consommation en W** (le 0,8 tient
compte des pertes de conversion). La capacité en Wh est imprimée sur la batterie
(20 000 mAh à 3,7 V ≈ 74 Wh). Exemple pour le seul HackRF en réception continue :
74 × 0,8 ÷ 2,5 ≈ 24 h.

Points pratiques :

- **le PC consomme bien plus que le HackRF** : sans prise secteur, c'est lui qui limite
  l'autonomie. Mesurez la consommation réelle de votre PC avec `powercfg /batteryreport`
  (rapport HTML dans le dossier courant, section « Battery usage »). Une batterie USB-C
  Power Delivery de 60 W ou plus peut alimenter un portable qui se recharge en USB-C ;
- certaines batteries coupent leur sortie quand le courant appelé est faible : vérifiez
  avant la mission que la batterie reste allumée pendant les longues attentes ;
- une prise secteur discrète (multiprise derrière un meuble) reste la solution la plus sûre
  pour plusieurs jours ;
- **mesurez** la consommation de votre ensemble (PC + H4M + hub) avec un testeur USB pendant
  une surveillance d'essai d'une heure : c'est la seule donnée fiable pour dimensionner
  l'accu.

## Station d'énergie avec prise 220 V (type EcoFlow)

Une station d'énergie (EcoFlow River, Delta…) est une grosse batterie avec prises 220 V,
USB-C et USB-A. Elle peut alimenter le PC, le hub et le HackRF plusieurs jours sans secteur.

Modèles courants (fiches et essais publiés) :

| Modèle | Capacité annoncée | Énergie mesurée en essai | USB-C | Bruit annoncé |
|---|---|---|---|---|
| EcoFlow River 3 | 245 Wh | 210 Wh (StorageReview) | 1 port, 100 W | < 30 dB |
| EcoFlow Delta 3 Plus | 1024 Wh | 910 Wh (StorageReview) | 2 ports, 140 W en tout | 30 dB sous 600 W |
| EcoFlow Delta 3 | 1024 Wh | 870 Wh (OutdoorGearLab) | 2 ports | non indiqué |

Conseils :

- **Alimentez par USB-C (Power Delivery) plutôt que par la prise 220 V.** Par la prise, le
  courant passe deux fois par un convertisseur : batterie → 220 V (onduleur de la station),
  puis 220 V → basse tension (chargeur du PC). L'onduleur consomme aussi à vide : on lit
  souvent une vingtaine de watts pour les stations EcoFlow, chiffre rapporté sans mesure
  détaillée, donc à vérifier sur l'écran de la station. Par USB-C, il n'y a pas
  d'onduleur. Il faut un portable qui se charge en USB-C (logo ou fiche du fabricant) et
  une puissance suffisante (souvent 45 à 65 W pour un portable de bureau).
- **Désactivez les arrêts automatiques** dans l'application EcoFlow, sinon la station se
  coupe pendant les longues attentes. Sur la Delta 2 (manuel de l'application), l'arrêt de
  l'appareil est réglé par défaut à 2 h et celui de la sortie 220 V à 12 h, avec un choix
  « toujours allumé ». Vérifiez les mêmes réglages sur votre modèle.
- **Bruit du ventilateur** : les valeurs annoncées (30 dB) sont faibles, mais l'essai de T3
  sur la Delta 3 Plus note que les ventilateurs tournent presque en permanence dès qu'une
  sortie est allumée, même sans charge. Pour une pose discrète, testez le bruit chez vous
  avec la même charge (PC + hub + H4M), une nuit entière.
- **Ondes émises par la station** : une station qui se pilote par application a souvent du
  Wi-Fi et du Bluetooth, et son onduleur peut ajouter du bruit radio. Faites l'empreinte de
  référence avec la station déjà branchée et allumée, comme pendant les contrôles, pour
  que ses émissions soient dans la référence. Mieux : coupez son Wi-Fi et son Bluetooth
  dans l'application si le modèle le permet, et mettez sa sortie Wi-Fi en liste blanche
  sinon.
- **Poids** : une Delta de 1 kWh pèse environ 12,5 kg ; une River 3 est bien plus facile à
  cacher.

Autonomie : **heures ≈ énergie utilisable (Wh) ÷ consommation de l'ensemble (W)**. Prenez
l'énergie mesurée en essai (ou 85 % de la capacité annoncée), pas la capacité affichée.

Exemple, à refaire avec vos mesures : si l'ensemble PC écran éteint + hub + H4M consomme
15 W par USB-C, une Delta 3 Plus (910 Wh) tient environ 60 h et une River 3 (210 Wh)
environ 14 h. Par la prise 220 V, avec une vingtaine de watts de perte d'onduleur en plus,
la même Delta 3 Plus tomberait à environ 26 h, un peu moins avec les pertes du chargeur du PC. La consommation réelle se lit sur l'écran de la
station (puissance de sortie en W) : notez-la pendant une surveillance d'essai d'une heure.

## Ampli : peut-il éviter de déplacer le matériel ?

En bref : **un ampli ne remplace pas la proximité**. Il aide seulement dans des cas précis.

- Un ampli amplifie le signal ET le bruit qui arrivent à l'antenne. Il améliore la
  sensibilité uniquement tant que le bruit propre du récepteur domine ; au-delà, plus de
  gain n'apporte plus rien. Le HackRF a déjà un ampli interne d'environ 11 dB (documentation
  HackRF, gain variable selon la fréquence), activable dans « Gains ».
- Un ampli large bande devant le HackRF fait aussi monter les signaux forts proches (box
  Wi-Fi, relais 4G, FM). Le HackRF sature alors et fabrique de faux signaux. En surveillance
  par comparaison, un émetteur fort qui varie (téléphone en appel, box plus chargée) peut
  alors créer de fausses alertes « nouveau ».
- L'ampli est vraiment utile **contre la perte d'un câble long** : antenne placée au bon
  endroit, HackRF caché plus loin. L'ampli se met alors côté antenne (la perte du câble
  avant l'ampli s'ajoute au bruit).
- Les murs, dalles et cloisons métalliques affaiblissent le signal de l'émetteur espion
  lui-même : aucun ampli ne le rend plus fort qu'il ne l'est à l'antenne.

Ce qui marche mieux pour couvrir une pièce sans revenir :

1. **placer l'antenne** au centre de la pièce, en hauteur, loin des masses métalliques ;
2. une pièce = un ensemble de mesure si plusieurs pièces sont à surveiller ;
3. **faire un essai de portée** avant de partir : lancez une surveillance d'essai (toutes
   les bandes, 10 s par fenêtre, soit environ 6 minutes par balayage ; contrôle après
   0 h 05), puis pendant tout le contrôle restez en appel avec votre téléphone dans le coin
   le plus éloigné de la pièce. Le contrôle doit montrer l'appel en rouge dans une bande
   mobile montante. S'il ne le voit pas, rapprochez l'antenne ou activez l'ampli interne,
   puis refaites la référence ;
4. si vous essayez l'ampli externe de 20 dB, cochez « Ampli externe 20 dB branché » dans le
   panneau Mission (noté dans les relevés) et faites la référence ET les contrôles avec lui.
   Regardez l'indication « Niveau proche de la saturation » de la barre d'état : si elle
   apparaît, baissez les gains ou retirez l'ampli.

## Sources

- EcoFlow River 3, essai StorageReview : <https://www.storagereview.com/review/ecoflow-river-3-review>
- EcoFlow Delta 3 Plus, essai StorageReview : <https://www.storagereview.com/review/ecoflow-delta-3-plus-review>
- EcoFlow Delta 3 Plus, essai T3 (ventilateurs) : <https://www.t3.com/active/outdoor-tech/ecoflow-delta-3-plus-review>
- EcoFlow Delta 3, essai OutdoorGearLab : <https://www.outdoorgearlab.com/reviews/camping-and-hiking/power-station/ecoflow-delta-3>
- EcoFlow Delta 2, manuel de l'application (arrêts automatiques) : <https://solartown.com/content/EcoFlow%20DELTA%202%20-%20App%20User%20Manual%20V1.0_1693295643575.pdf>
- Consommation à vide de l'onduleur (≈ 20 W, chiffre rapporté) : <https://batteryskills.com/why-your-ecoflow-power-station-wastes-22-watts-on-ac-outlets-idle/>

- HackRF, configuration minimale du PC (500 mA, hub alimenté) :
  <https://hackrf.readthedocs.io/en/latest/hackrf_minimum_requirements.html>
- HackRF, réglage des gains (ampli interne ≈ 11 dB) :
  <https://hackrf.readthedocs.io/en/latest/setting_gain.html>
- Mayhem, alimentation du PortaPack : <https://github.com/portapack-mayhem/mayhem-firmware/wiki/Powering-the-PortaPack>
- Microsoft, `SetWaitableTimer` (paramètre fResume, heure absolue) :
  <https://learn.microsoft.com/windows/win32/api/synchapi/nf-synchapi-setwaitabletimer>
- Microsoft, événements de réveil (rendormissement après ~2 min, écran éteint) :
  <https://learn.microsoft.com/windows/win32/power/system-wake-up-events>
- Microsoft, sources de réveil en veille moderne :
  <https://learn.microsoft.com/windows-hardware/design/device-experiences/modern-standby-wake-sources>
