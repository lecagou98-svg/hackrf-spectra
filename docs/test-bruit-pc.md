# Test de bruit du PC : le portable pollue-t-il les bandes surveillées ?

Menu « Matériel > Test de bruit du PC (réception seule)… » (fenêtre non modale). Procédure de
terrain : fiche OSE, section 13.5. Code : `src/hackrf_spectra/dsp/pc_noise.py`,
`src/hackrf_spectra/ui/pc_noise_window.py`.

## Pourquoi

Un portable produit du bruit radio : horloges du processeur et de la mémoire, alimentation à
découpage et chargeur, USB 3 (Intel documente une gêne dans la bande 2,4 GHz), écran. Ce bruit
peut masquer un émetteur faible ou créer une fausse alerte. Aucun fabricant ni testeur ne publie
de mesure exploitable dans les bandes surveillées en OSE : il faut la faire sur son propre PC,
avec son propre chargeur et ses accessoires. Réception seule : rien n'est émis.

## Conditions mesurées

Même balayage (1–6000 MHz, cases de 1 MHz), mêmes gains, même endroit, 30 s par condition :

| Condition | Ce qui change par rapport à la référence |
|---|---|
| Référence | HackRF à 1–2 m (câble USB long), PC sur batterie, au repos, mode avion |
| PC sur secteur | chargeur de mission (ou station EcoFlow) branché |
| Processeur chargé | le logiciel fait calculer le PC pendant la mesure (produits de matrices NumPy, un fil par cœur moins un), arrêt automatique |
| HackRF près du PC | HackRF posé contre le portable |
| Accessoires branchés | Flipper, M5StickC, Pineapple, hub… |
| Sans antenne (témoin) | antenne retirée, HackRF près du PC : ce qui reste entre par le câble ou le boîtier |
| Référence (contrôle) | la référence refaite à la fin : variation naturelle du site |

Le nom d'une condition est modifiable (condition libre). L'alimentation détectée (Windows :
`GetSystemPowerStatus` ; Linux : `/sys/class/power_supply`) est notée dans chaque mesure ; le
logiciel prévient si la référence est prise sur secteur.

## Calcul

- Chaque mesure : maximum maintenu et **moyenne en puissance** des balayages (même accumulateur
  que le test d'antennes). La mesure est abandonnée si les gains ou la plage changent.
- Écart case par case : moyenne de la condition − moyenne de la référence. La moyenne sur 30 s
  suit le bruit permanent du PC et lisse les salves des émetteurs ambiants.
- **Variation du site** : si « Référence (contrôle) » est mesurée, |contrôle − référence|, élargie
  de ±2 cases, s'ajoute aux seuils case par case. Sans elle, un avertissement le rappelle.
- **Raie** : cases à au moins 6 dB (+ variation) au-dessus de la référence, regroupées quand elles
  se touchent (un trou d'une case ne coupe pas la raie). Forte à partir de 10 dB.
- **Plancher** d'une bande : médiane des écarts dans la bande, hors cases des raies.
- Verdict par bande surveillée (plan de bandes du logiciel + « HF et VHF basse » 1–87,5 MHz) :
  - **Gênant** : plancher remonté d'au moins 6 dB, ou raie d'au moins 10 dB ;
  - **Léger** : plancher remonté de 2 à 6 dB, ou raie de moins de 10 dB ;
  - **Propre** sinon.
  Le verdict d'une condition est le pire de ses bandes et de ses raies (y compris hors bandes).
- « Vue aussi dans » : autres conditions où une raie tombe à ±1 MHz.

## Fichiers

« Exporter (CSV + image) » écrit dans `tests-bruit-pc/` de la mission ouverte (sinon dans le
dossier choisi) : `test-bruit-pc_<date>.csv` (mesures avec gains, alimentation et charge du
processeur, avertissements, verdict, tableau par bande, liste des raies), une courbe CSV par
condition (fréquence, maximum, moyenne) et l'image de la fenêtre.

## Limites

- Bruit permanent seulement : un bruit de quelques secondes (disque, mise en veille) peut
  échapper à la moyenne. Une raie de moins de 6 dB n'est pas signalée.
- Cases de 1 MHz : une raie étroite est vue, mais sa fréquence est à ±0,5 MHz près. Pour la
  préciser, double-cliquez la raie dans l'onglet « Raies du PC » : elle s'ouvre en mode zoom.
- Le résultat vaut pour ce PC, ce chargeur, ces accessoires et ce câble USB. Refaites-le après un
  changement de matériel.
- Le PC doit être en mode avion : sinon ses émissions Wi-Fi et Bluetooth sont mesurées aussi.
