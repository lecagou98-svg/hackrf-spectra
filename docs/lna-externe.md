# Mode amplificateur faible bruit (LNA externe)

Depuis la version 0.24.0. Réception seule. Procédure de terrain : fiche OSE, section 13.6.

## Principe

Un amplificateur faible bruit (LNA, ici 20 dB, 50 MHz–6 GHz, alimenté en USB) se branche entre
l'antenne et le port ANTENNA du HackRF. Il relève tous les signaux de son gain avant que le
HackRF n'ajoute son propre bruit : le bruit de fond baisse par rapport aux signaux, et des
émetteurs faibles deviennent visibles.

Case « LNA externe en amont (mode faible bruit) » (section « Gains ») ou « Ampli externe (LNA)
20 dB branché » (panneau Mission) : c'est le même réglage.

## Ce que fait le logiciel quand le mode est coché

| Point | Comportement |
| --- | --- |
| Niveaux | Le gain du LNA est retranché dès la réception (assembleur du balayage, spectre du zoom). Tout ce qui suit (affichage, détection, relevés, CSV, comparaison à la référence, export Intelliris, émetteurs intermittents) voit les niveaux ramenés à l'antenne. L'axe indique « (LNA déduit) ». |
| Gain | 20 dB par défaut, réglable de 1 à 40 dB. « Par bande… » : gain mesuré par bande (« 50-1000 22 »), le gain unique s'applique ailleurs. |
| Gains internes | À l'activation : ampli RF interne coupé, gain LNA (IF) baissé de 16 dB (multiple de 8). À la désactivation : gain IF d'avant rétabli, ampli RF laissé coupé. |
| Saturation | Jugée sur le niveau brut (avant déduction) : en balayage, crête au-dessus de −10 dB (échelle hackrf_sweep) ; en zoom, échantillons à pleine échelle. Message dédié au LNA. |
| Limite d'entrée | Le HackRF One supporte −5 dBm au plus (documentation Great Scott Gadgets) ; avec 20 dB devant, −25 dBm à l'antenne suffisent. Rappelé sous la case. |
| Relevés | `ampliExterneDb` (gain arrondi), `lnaExterneGainDb`, `niveauxRamenesAntenne` et, s'il y a lieu, `lnaExterneBandes` dans les réglages du relevé ; `-E20` dans le nom des fichiers. Valeurs simples : le manifeste Intelliris reste valide. |
| Comparaison | Si la référence a été faite avec un autre gain de LNA (ou sans), l'avertissement « Comparaison faussée » le dit : le gain est déduit, mais le bruit de fond diffère. |
| Pendant un relevé | Changement de mode refusé (niveaux corrigés et non corrigés mélangés sinon). |
| Démarrage | Le mode n'est jamais réactivé seul (le gain et les bandes sont gardés). |
| Émission | Porteuse, balayage de porteuses et signal de test du HackRF refusés tant que le mode est coché : un LNA ne laisse passer le signal que de l'antenne vers le HackRF, et une émission dans sa sortie pourrait l'abîmer. Les émissions du Flipper et des balises ne passent pas par le HackRF et restent possibles. |
| Simulation | La source simulée ajoute le gain du LNA quand le mode est coché (comme si le LNA était branché). |

## Limites

- Le gain d'un LNA large bande varie avec la fréquence et la température : sans mesure par bande,
  la correction est approximative (quelques dB).
- Le LNA ne sert à rien près d'émetteurs forts : il sature (lui ou le HackRF) et crée des
  produits d'intermodulation, de faux signaux.
- Son alimentation USB peut ajouter des raies : à vérifier à l'essai (fiche 13.6, étape 5).
- L'alimentation d'antenne du HackRF n'est jamais activée par HackRF Spectra ; elle doit rester
  coupée dans les autres logiciels et sur le PortaPack tant que le LNA est branché.

## Sources

- Great Scott Gadgets, « HackRF One » (puissance d'entrée maximale −5 dBm ; alimentation
  d'antenne 3,0–3,3 V, 50 mA au plus) : https://hackrf.readthedocs.io/en/latest/hackrf_one.html
- Great Scott Gadgets, « Setting Gain Controls for RX » :
  https://hackrf.readthedocs.io/en/latest/setting_gain.html
