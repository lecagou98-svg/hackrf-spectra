# Contrôle précédent, profils d'antenne et liste de contrôle par pièce

Trois aides au déroulé d'une mission OSE (version 0.16.0). Réception seule : rien n'est émis.

## 1. Comparer avec le contrôle précédent chez le même client

La méthode OSE garde l'empreinte de chaque pièce au dossier client pour le contrôle suivant.
Panneau « Mission OSE », section « Contrôle précédent chez ce client » :

- **Client / site** : rempli d'office (le « bien » de la fiche Intelliris, sinon le nom de la
  mission sans la date). Le logiciel cherche, **dans le même dossier « Missions »**, la mission
  du même client (majuscules et accents ignorés) la plus récente créée avant celle-ci, avec au
  moins un relevé. « Choisir… » permet d'indiquer un autre dossier (`mission.json`).
- **Comparer au contrôle précédent** : tableau par pièce, écrit aussi dans
  `comparaison-controle-precedent.csv` (tableur, séparateur « ; »).
- **Référence : relevé du contrôle précédent pour cette zone** : la courbe verte devient le
  relevé de la même pièce lors du contrôle précédent ; le balayage en cours est comparé à lui.
- Après chaque relevé, le résumé de la pièce (« 2 signaux RF et 1 appareil nouveaux depuis le
  contrôle du 12/06/2026 ») s'affiche sous le bouton « Démarrer le relevé ».

Ce qui est comparé, pièce par pièce (pièces rapprochées par leur nom) :

| Élément | Maintenant | Avant | « Nouveau » si |
| --- | --- | --- | --- |
| Signaux RF | dernière empreinte de référence (à défaut contrôle, puis final) | dernier balayage final (à défaut référence, puis contrôle) : l'état laissé au client | hors liste blanche (actuelle ou précédente) et plus fort qu'avant de la marge « Nouveau si » (6 dB) |
| Signaux disparus | | | signal d'avant plus faible aujourd'hui de la marge (information) |
| Appareils Wi-Fi / Bluetooth | inventaire de la pièce | inventaire de la pièce | adresse jamais vue dans la pièce la dernière fois ; adresses qui changent souvent (téléphones) laissées de côté |
| Pièces | | | pièce nouvelle, ou pièce d'avant pas encore contrôlée |
| Liste blanche | | | émetteur légitime d'avant absent de la liste actuelle (à reprendre) |

Les écarts de réglages (LNA, VGA, amplis, largeur de case) sont signalés « Attention ». Les
niveaux d'avant sont corrigés de l'écart de gain entre antennes quand les deux antennes ont un
profil (section 2).

Limites : une mission rangée ailleurs que dans le même dossier « Missions » n'est pas trouvée
seule (« Choisir… »). « Nouveau » ne veut pas dire « micro » : c'est une piste à vérifier
(nouvelle box, nouveau voisin, téléphone oublié).

## 2. Profils d'antenne

Le même émetteur ne donne pas le même niveau selon l'antenne : plus de 10 dB d'écart selon la
bande. Menu « Matériel > Profils d'antenne (gain par bande)… » ou bouton « Profils… » à côté
de « Antenne ».

- **Saisie** : une bande par ligne, en MHz, « début-fin gain » (`2400-2500 3`). Gains en dBi du
  constructeur, ou relatifs à une antenne de référence qui vaut 0 dB. **Une seule convention
  pour tous les profils** : seule la différence entre deux antennes sert.
- **Étalonnage** : deux relevés faits l'un après l'autre, au même endroit, avec les mêmes gains,
  l'un avec l'antenne de référence, l'autre avec l'antenne à étalonner, sur une plage large
  (FM, TV, relais GSM, Wi-Fi). Pour chaque bande de 100 MHz, l'écart médian des cases à plus de
  10 dB au-dessus du bruit dans les deux relevés donne le gain (au moins 3 cases). Précision :
  quelques dB (réflexions, émetteurs qui varient). La dispersion est affichée.
- **Utilisation** : chaque relevé garde une copie du profil de son antenne (dans `mission.json`).
  Quand la référence affichée a été faite avec une autre antenne que celle choisie, la courbe
  verte est corrigée de l'écart de gain ; sans profil pour l'une des deux, le logiciel le
  signale en rouge (« Comparaison faussée »). Hors des bandes d'un profil, rien n'est corrigé.
- Fichier : `profils-antennes.json`, à côté de `portable.ini` sur la clé en mode portable,
  sinon dans le dossier de données de l'utilisateur (`%APPDATA%` sous Windows).

## 3. Liste de contrôle par pièce

Panneau « Liste de contrôle » (onglet à côté de Mission OSE, menu Affichage). Pour chaque pièce,
les étapes de la fiche OSE :

| Étape | Se coche seule si |
| --- | --- |
| Pièce préparée (téléphones en mode avion, antenne au centre) | à la main |
| Empreinte de référence HackRF | un relevé « Empreinte de référence » de la pièce existe |
| Émetteurs légitimes identifiés (liste blanche) | à la main |
| Balayage de contrôle HackRF | un relevé « Balayage de contrôle » de la pièce existe |
| Inventaire Wi-Fi / Bluetooth | un fichier Pineapple, M5StickC, Coconut ou WiGLE a été importé pour la pièce |
| Sub-GHz au Flipper Zero | une ligne de la pièce dans `flipper-subghz.csv` ou `flipper-balayage.csv` |
| Provocation (son, porteuse, lumière, mouvement) | une ligne de la pièce dans `stimulations.csv` (ou à la main) |
| Fouille physique (NLJD, thermique, optique, prises, mobilier) | à la main (hors logiciel) |
| Signaux nouveaux traités | le dernier contrôle ou balayage final de la pièce n'a aucun signal nouveau (sinon à la main, avec une note) |
| Balayage final HackRF | un relevé « Balayage final » de la pièce existe |

Boutons « Fait », « Sans objet », « À faire », « Note… » ; double-clic sur une étape manuelle
pour la cocher. Une étape prouvée par un fichier ne se décoche pas. Le titre de l'onglet donne
l'avancement de la mission (%). « Écrire liste-controle.csv » produit le tableau pour le rapport.
Les coches manuelles sont rangées dans `mission.json`.
