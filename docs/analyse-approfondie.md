# Analyser un signal suspect en profondeur

Deux outils, en réception seule, pour aller plus loin qu'une raie rouge dans la comparaison :

1. **Test de corrélation acoustique** (menu « Stimulation ») : prouver qu'un émetteur
   retransmet le son de la pièce, donc qu'il s'agit d'un micro.
2. **Émetteurs intermittents** (menu « Affichage ») : maintien du maximum et taux
   d'occupation sur une longue durée, pour attraper ce qui n'émet que par rafales.

---

## 1. Test de corrélation acoustique

### À quoi il sert

Un signal inconnu est trouvé, par exemple une porteuse FM étroite à 433,9 MHz absente de la
référence. Est-ce un micro, ou une télécommande, un capteur, un relais ? Le test répond à la
question : **le son joué dans la pièce se retrouve-t-il dans ce signal ?** Si oui, l'appareil
a un micro et le transmet : micro espion, babyphone analogique, talkie-walkie en VOX,
interphone sans fil.

### Comment il marche

1. Le PC joue un son (brouhaha de parole par défaut) **haché** : allumé ou éteint par
   éléments de 0,5 s, selon un motif tiré au hasard à chaque test (suite binaire de longueur
   maximale, 31 ou 63 éléments, soit 16 ou 32 s).
2. L'écoute démodule le signal (FM étroite, FM large, AM ou BLU, comme réglé dans le panneau
   d'écoute). Le logiciel ne garde que **l'énergie** du son démodulé, par tranches de 20 ms,
   entre 300 et 3400 Hz.
3. Il compare cette énergie au motif joué, pour tous les retards de −0,5 s à « Retard
   maximal » (2 s par défaut, jusqu'à 10 s) : un micro numérique peut retarder le son.
4. Il refait le même calcul avec 300 motifs tirés au hasard qui n'ont pas été joués. La
   **probabilité de hasard** est la part de ces motifs qui ressemblent autant au signal que
   le vrai motif.

Le même calcul est fait sur le **niveau radio** du canal : un émetteur numérique (que le
logiciel ne sait pas démoduler) qui ne s'allume, ou n'augmente son débit, que quand il
entend du son (VOX) suit lui aussi le motif. En mode « Niveau seul », seul ce calcul est fait.

### Le verdict

| Verdict | Condition | Lecture |
| --- | --- | --- |
| **Corrélé** (rouge) | probabilité de hasard < 1 % et corrélation ≥ 0,5 | L'émetteur retransmet le son de la pièce. Noter le retard : quelques ms = analogique ; une seconde ou plus = numérique avec mémoire tampon |
| **Douteux** (orange) | probabilité < 5 % et corrélation ≥ 0,25 | Refaire plus près de l'objet supposé, plus fort, ou avec 63 éléments |
| **Non corrélé** (vert) | sinon | Le son de la pièce ne passe pas par ce signal… dans les conditions du test (voir limites) |
| Pas de son démodulé | énergie quasi nulle | Mauvais mode ou mauvaise fréquence |

Le graphique montre l'énergie reçue (bleu) et le motif joué recalé au meilleur retard
(rouge) : quand c'est corrélé, les deux courbes montent et descendent ensemble. C'est une
image parlante pour le rapport.

Chaque test est noté dans `correlations.csv` du dossier de mission (date, zone, fréquence,
mode, son joué, verdict, corrélation, retard et probabilité, pour le son et pour le niveau).

### Mode opératoire

1. Mode zoom, centré sur le signal (double-clic dans la liste du balayage).
2. Panneau d'écoute : « Activer », mode **FM étroite** pour un micro VHF/UHF ou un babyphone
   analogique, FM large pour un émetteur sur la bande FM, AM ou BLU si le signal l'impose ;
   bande passante ajustée à la largeur de la raie.
3. Menu « Stimulation » > « Test de corrélation acoustique (preuve d'un micro)… ».
4. Haut-parleur du PC ou enceinte au centre de la pièce, volume d'une conversation ou plus.
5. « Lancer le test » ; ne pas parler, ne pas bouger l'antenne pendant 20 à 35 s.
6. **Témoin** : refaire le test sur une station de radio FM ou un signal connu : il doit
   sortir « Non corrélé ». Pour s'entraîner, un talkie-walkie PMR446 en VOX ou un babyphone
   analogique posé dans la pièce doit sortir « Corrélé ».

Pendant le test, le son démodulé **n'est pas envoyé au haut-parleur** (il se mélangerait au
son de test et fausserait le résultat par effet Larsen), et il n'est **pas enregistré** :
seules les énergies par tranches de 20 ms sont gardées le temps du calcul, puis oubliées.
Le test reste une interception du contenu d'une émission : à faire avec l'accord écrit du
client, comme l'écoute.

### Limites

- **Modulations démodulables seulement** pour le son : FM, AM, BLU analogiques. Un micro
  numérique (DECT, Wi-Fi, Bluetooth, GSM/4G, chiffré) ne peut être testé que par son niveau
  radio, et seulement s'il réagit au son (VOX, débit variable). Un micro GSM/4G qui attend un
  appel ne réagit pas.
- Micro **hors de portée du son** (autre pièce, gaine technique) : pas de corrélation. Un
  « Non corrélé » ne prouve donc pas l'innocence d'un appareil.
- Micro **très en retard** (enregistre puis émet par rafales plus tard) : au-delà du
  « Retard maximal », il faut l'outil « Émetteurs intermittents » et la stimulation par salves.
- Bruit de fond fort (ventilation, rue) : il dilue le motif ; monter le volume, passer à 63
  éléments.

---

## 2. Émetteurs intermittents (maintien du maximum et taux d'occupation)

### À quoi il sert

Certains micros n'émettent pas en continu : ils stockent le son et l'envoient par rafales
(toutes les quelques minutes, ou quand la mémoire est pleine), ou ne se réveillent que sur
un événement. Un coup d'œil de quelques secondes les manque. Il faut laisser tourner la
réception longtemps et regarder **ce qui est apparu au moins une fois**, et **combien de
temps** chaque fréquence a été occupée.

### Ce que le panneau affiche

Menu « Affichage » > « Émetteurs intermittents (occupation, maximum) » (onglet à côté du
panneau Mission), bouton **« Observer »** :

- **Maximum** (courbe rouge) : le plus haut niveau vu sur chaque fréquence depuis le début
  de l'observation (max hold) ;
- **Occupation** (courbe orange) : pour chaque fréquence, la part des images où elle
  dépassait le bruit du seuil choisi (10 dB par défaut ; en balayage, le seuil anti-bruit du
  panneau de détection s'applique s'il est plus haut) ;
- **liste des émetteurs**, classés :

| Classement | Règle | Exemples |
| --- | --- | --- |
| **Salve unique** (rouge) | vu une seule fois, moins de 90 % du temps | événement isolé : télécommande, rafale d'un micro à mémoire, balise |
| **Intermittent** (orange) | plusieurs rafales, à intervalles irréguliers | micro VOX, téléphone, objet connecté |
| **Intermittent périodique** (jaune) | au moins 3 rafales, intervalles réguliers (écart-type < 25 % de la moyenne) | capteur météo, compteur, balise, émetteur programmé |
| Continu (gris) | présent au moins 90 % du temps | radio, relais, Wi-Fi actif, micro analogique allumé |
| Observation trop courte | moins de 30 s d'observation | attendre |

Pour chaque émetteur : fréquence, occupation (%), nombre de rafales, durée moyenne d'une
rafale, intervalle moyen entre deux débuts de rafale, niveau maximal, largeur, première et
dernière apparition. Double-clic : zoom sur l'émetteur (puis test de corrélation si besoin).
« Exporter CSV » écrit `intermittents_<zone>_<date>.csv` dans le dossier de mission.

Deux apparitions séparées par moins de « Fusion des absences » (2 s par défaut) comptent
comme une seule rafale : avec un plan de balayage large, qui ne repasse sur une fréquence
que toutes les secondes, augmentez cette valeur.

### Mode opératoire

1. Après la référence et le contrôle, choisir les fenêtres de la cible (plan T6, ou une plage
   plus étroite : plus elle est étroite, plus chaque fréquence est revue souvent et plus une
   rafale courte a de chances d'être vue).
2. Démarrer, puis « Observer ». PC et antenne **immobiles**, opérateur hors de la pièce si
   possible (son téléphone éteint ou en mode avion).
3. Laisser tourner **15 min au minimum**, 1 h si un micro à rafales est soupçonné. Une
   stimulation acoustique par salves (menu « Stimulation ») pendant l'observation aide les
   micros VOX à se déclarer.
4. Regarder d'abord les lignes rouges et orange absentes de la référence et de la liste
   blanche, puis les localiser (section 7 de la fiche).

### Limites

- Une rafale plus courte que le temps de passage du balayage sur sa fréquence peut être
  manquée : le panneau de balayage affiche la probabilité d'interception (« POI »). En zoom
  (10 MHz), chaque fréquence est vue en permanence.
- Classement **indicatif** : de très nombreux appareils légitimes émettent par rafales. Le
  recoupement avec la référence, la liste blanche, l'inventaire Wi-Fi/Bluetooth et la
  localisation reste indispensable.
- Les émetteurs à saut de fréquence (Bluetooth, certains DECT) apparaissent comme beaucoup
  d'émetteurs courts et proches : ils se reconnaissent à leur bande (voir la colonne
  « Ressemble à » du balayage).
