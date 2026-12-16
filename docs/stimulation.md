# Stimulation : réveiller les objets dormants

Menu « Stimulation » de HackRF Spectra (version 0.11.0 et suivantes).

Un objet caché peut rester silencieux pendant tout le contrôle : il n'émet que lorsqu'il
« entend » quelque chose. La stimulation provoque ce réveil pendant que le balayage tourne,
pour que l'émission apparaisse en rouge dans la comparaison avec l'empreinte de référence.

| Déclencheur de l'objet | Exemple | Ce qui le réveille | Outil |
| --- | --- | --- | --- |
| Son (VOX) | Micro espion à déclenchement par la voix, dictaphone émetteur | Parole, bruit | **Stimulation acoustique** |
| Énergie radio sur sa fréquence | Récepteur de réveil qui sort de veille dès qu'il capte un signal | Porteuse courte | **Porteuse de réveil HackRF** |
| Commande codée | Micro télécommandé (code 433 MHz, SMS) | Seulement son propre code | Aucun des deux |
| Appel GSM/4G | Micro GSM qui décroche sur appel | Un appel vers sa carte SIM | Aucun des deux |
| Mouvement, lumière | Caméra à détection | Bouger, allumer la lumière | Fiche OSE, étape 6 |

La porteuse ne réveille donc qu'une partie des objets : elle complète la stimulation
acoustique, elle ne la remplace pas.

---

## 1. Stimulation acoustique (micros VOX)

Elle fonctionne **en même temps** que la réception : la carte son et le HackRF sont indépendants.

1. Lancez le balayage de contrôle de la pièce (« Nouveau relevé », type CONTROLE), sur les
   fenêtres de la cible : micros analogiques 30–500 MHz, 433 et 868 MHz, DECT, 2,4 GHz,
   bandes 2G/4G (fiche OSE, section 6).
2. Menu « Stimulation » > « Stimulation acoustique (micros VOX)… ».
3. Choisissez le son :
   - **Brouhaha de parole** (par défaut) : bruit limité à 200–4000 Hz et modulé à environ
     4 syllabes par seconde, comme une conversation. C'est le plus proche de ce qu'un VOX
     attend.
   - **Tonalité fixe** : une seule fréquence (1000 Hz par défaut).
   - **Sirène** : balayage aller-retour 300 → 3400 Hz en 4 s, toute la bande téléphonique.
   - **Bruit rose** : large bande.
   - **Fichier WAV** : votre voix enregistrée, une émission de radio, de la musique. Format
     WAV seulement (Audacity : Fichier > Exporter > Exporter en WAV).
4. Volume : celui d'une conversation ou un peu plus fort. Le volume Windows s'applique aussi.
   Posez le PC ou une enceinte au centre de la pièce.
5. Rythme : **par salves** (par défaut 10 s de son, 20 s de silence) ou en continu. Les salves
   laissent le micro se rendormir puis le réveillent : son émission apparaît et disparaît au
   même rythme, ce qui la distingue d'un émetteur permanent.
6. « Jouer ». Regardez la liste des signaux pendant toute la durée (2 min par défaut).
7. À la fin, ou avec « Arrêter le son », la séance est notée dans `stimulations.csv`.

---

## 2. Porteuse de réveil HackRF (bandes libres)

### Ce que fait le logiciel

Une porteuse est une raie radio pure, sans modulation. Le logiciel l'émet quelques secondes
sur la fréquence choisie, puis relance la réception pour voir si un objet s'est mis à émettre.
**Le HackRF ne peut pas recevoir et émettre en même temps** : le logiciel arrête la réception,
émet, puis la relance (case « Relancer la réception juste après l'émission »).

Avec la source « Simulé », rien n'est émis : utile pour s'entraîner.

### Garde-fous (dans le code, pas seulement à l'écran)

- Désactivée à chaque ouverture du logiciel : il faut cocher la case d'avertissement.
- Fréquence **uniquement dans les bandes du tableau ci-dessous**, avec une marge aux bords
  (au moins 25 kHz, ou 30 ppm de la fréquence, pour la tolérance du quartz du HackRF).
  Toute autre fréquence est refusée.
- **Ampli RF toujours coupé** ; gain d'émission limité à 30 dB sur les 47 dB du HackRF.
  Puissance estimée **au plus −13 dBm (0,05 mW)**, par défaut −28 dBm (0,002 mW).
  Estimation tirée de la puissance maximale typique publiée par Great Scott Gadgets
  (15 dBm au plus jusqu'à 2,74 GHz, ampli allumé et gain 47 dB), moins 11 dB d'ampli et
  l'écart de gain : c'est une borne haute, pas une mesure.
- **30 s au plus par émission**, 5 s par défaut, arrêt automatique.
- **Temps d'émission par heure** : le logiciel additionne vos émissions de la dernière
  heure dans chaque bande (même après une fermeture du logiciel) et refuse une émission qui
  dépasserait le coefficient d'utilisation autorisé.
- Une seule raie : ce n'est pas un brouilleur.

### Bandes autorisées

Dispositifs à courte portée non spécifiques, décision Arcep n° 2014-1263 modifiée par la
décision n° 2021-1589 (reprend la recommandation CEPT ERC/REC 70-03). Le coefficient
d'utilisation est compté sur toute période continue d'une heure.

| Bande | Limite | Temps d'émission | Par heure |
| --- | --- | --- | --- |
| 433,050–434,790 MHz | 10 mW PAR | 10 % | 360 s |
| 434,040–434,790 MHz | 10 mW PAR | 100 % (canal ≤ 25 kHz) | sans limite |
| 868,000–868,600 MHz | 25 mW PAR | 1 % | 36 s |
| 869,400–869,650 MHz | 500 mW PAR | 10 % | 360 s |
| 869,700–870,000 MHz | 25 mW PAR | 1 % | 36 s |
| 2400–2483,5 MHz | 10 mW PIRE | pas de limite | sans limite |

Le logiciel n'utilise pas la variante « techniques d'accès au spectre » (écoute avant
émission), il s'en tient donc au coefficient d'utilisation.

### Procédure

1. Faites d'abord l'empreinte de référence et le balayage de contrôle de la pièce (fiche OSE,
   étapes 3 à 5), en mode balayage, avec la plage qui couvre la bande stimulée
   (par exemple 420–440 MHz pour 433 MHz).
2. Lancez un relevé CONTROLE dans la zone.
3. Menu « Stimulation » > « Porteuse de réveil HackRF (bandes libres)… ».
4. Lisez l'avertissement, cochez la case.
5. Choisissez la bande ; la fréquence par défaut est au milieu (433,920 MHz pour 433).
   Durée 5 s, gain 15 dB pour commencer. Si rien ne réagit, montez le gain par pas de 5 dB
   jusqu'à 30 dB.
6. « Émettre la porteuse ». La réception s'arrête, la porteuse part, la réception reprend.
7. Regardez ce qui apparaît **juste après** la reprise : une nouvelle raie rouge, absente de
   la référence, qui apparaît à chaque émission, est suspecte. Votre propre porteuse ne
   reste pas : elle s'arrête avant la reprise.
8. Recommencez 2 ou 3 fois pour confirmer que la réaction suit vos émissions.

### À ne pas faire

- Pas d'émission sans l'accord écrit du client (lettre de mission).
- Pas d'émission près d'un équipement médical, ni quand l'alarme du client est en service
  (ses capteurs travaillent en 433 ou 868 MHz).
- Arrêtez si un appareil du client réagit (portail, volet, alarme) : notez-le, c'est un
  émetteur légitime à mettre en liste blanche.

---

## 3. Traçabilité

Chaque stimulation est ajoutée à `stimulations.csv` dans le dossier de mission (séparateur
« ; », s'ouvre dans Excel) : date et heure, zone, type (Acoustique ou Porteuse HackRF),
détail (son, volume, rythme ; ou fréquence, gain, bande) et durée réelle.

---

## Sources

- Arcep, décision n° 2021-1589 du 29 juillet 2021 modifiant la décision n° 2014-1263
  (conditions d'utilisation des fréquences par les dispositifs à courte portée), annexe :
  bandes, puissances, coefficient d'utilisation et définition (Tobs = une heure) :
  https://www.arcep.fr/uploads/tx_gsavis/21-1589.pdf
- Arcep, consultation publique de septembre 2026 sur le projet de décision suivant : les
  valeurs de ces bandes y sont inchangées :
  https://www.arcep.fr/uploads/tx_gspublication/consultation-projdec-condition-utilisation-frequences-dispositifs-courte-portee-sept2026.pdf
- CEPT, recommandation ERC/REC 70-03 (édition de juin 2024), annexe 1.
- Great Scott Gadgets, documentation HackRF One, « Typical maximum transmit power » et
  « Setting Gain Controls » (ampli RF environ 11 dB, gain IF d'émission 0–47 dB) :
  https://hackrf.readthedocs.io
