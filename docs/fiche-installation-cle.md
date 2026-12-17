# Fiche d'installation de HackRF Spectra et de la clé USB chiffrée

Version 1, décembre 2026, pour HackRF Spectra v0.12.0. Document à imprimer.

Cette fiche remplace l'installation par radioconda et « Download ZIP » : le logiciel est
livré prêt à lancer, avec libhackrf et Zadig. Les textes entre « » sont ceux des boutons
de Windows ou du logiciel.

---

## 1. Les fichiers à télécharger

Sur la page GitHub du dépôt, rubrique **Releases** (colonne de droite), ouvrez la dernière
version et téléchargez ce dont vous avez besoin :

| Fichier | Pour quoi faire |
| --- | --- |
| `HackRF-Spectra-complete-…-windows-portable.zip` | La **clé USB** de vos missions (Windows) |
| `HackRF-Spectra-complete-…-windows-installateur.exe` | Installer le logiciel sur **votre PC** |
| `HackRF-Spectra-complete-…-linux-x86_64-portable.tar.gz` | Clé ou PC sous **Ubuntu** 22.04 ou plus récent |
| `HackRF-Spectra-autonome-…` (mêmes trois formes) | **Édition autonome** : missions en sous-traitance pour un confrère (section 7) |

Avant la première Release, les mêmes fichiers sont dans l'onglet **Actions** > exécution
« Distribution » de la pull request > **Artifacts** (gardés 3 jours) : `windows.zip`
contient les fichiers Windows, `ubuntu.zip` ceux d'Ubuntu.

## 2. Préparer la clé chiffrée (une fois)

Clé de 32 Go ou plus, USB 3 de préférence. Le chiffrement **BitLocker To Go** protège tout
le contenu de la clé : le programme et les données de mission.

1. **Formater la clé en exFAT** (efface tout) : Explorateur > clic droit sur la clé >
    « Formater… » > Système de fichiers « exFAT » > « Démarrer ».
2. **Activer BitLocker** : clic droit sur la clé > « Activer BitLocker ».
    - Cochez « Utiliser un mot de passe pour déverrouiller le lecteur », choisissez un mot
      de passe long (une phrase), « Suivant ».
    - **Clé de récupération** : « Imprimer la clé de récupération » ou « Enregistrer dans un
      fichier » sur un autre support. Rangez-la à part, **jamais sur la clé elle-même** :
      sans elle, un mot de passe oublié = données perdues.
    - « Chiffrer l'intégralité du lecteur », puis « **Mode compatible** » (mode prévu pour
      les lecteurs amovibles), « Démarrer le chiffrement ». Attendez la fin avant de retirer
      la clé.
3. **Copier le logiciel** : clic droit sur le fichier
    `HackRF-Spectra-complete-…-windows-portable.zip`, « Extraire tout… », puis choisissez la **racine de la clé** (par exemple `E:\`).

La clé contient alors :

```text
E:\
  HackRF-Spectra\               le programme (avec portable.ini)
  Missions\                     vos dossiers de mission
  Outils\zadig-2.9.exe          pilote USB du HackRF
  Outils\hackrf\                hackrf_info.exe, hackrf_sweep.exe
  Lancer HackRF Spectra.bat
  Diagnostic.bat
  LISEZ-MOI.txt
  fiche-installation-cle.pdf    cette fiche
  fiche-deroule-ose.pdf         fiche de terrain (édition complète)
```

**Windows Famille (Home)** ne sait pas *activer* BitLocker : faites l'étape 2 depuis un PC
Windows Professionnel. Une clé déjà chiffrée **s'ouvre** ensuite par mot de passe sur
Windows Famille (à vérifier une fois sur votre PC s'il est en édition Famille).

Autre solution, **VeraCrypt** : un conteneur chiffré sur la clé. Il demande d'installer
VeraCrypt ou d'avoir les **droits administrateur** sur chaque PC (y compris en mode
« portable » de VeraCrypt). BitLocker To Go est donc plus simple sur un PC de client.

## 3. Sur un PC Windows, à chaque mission

1. Branchez la clé, tapez le mot de passe BitLocker (fenêtre ou clic sur la clé dans
    l'Explorateur).
2. **Première fois sur ce PC seulement**, pilote du HackRF :
    - branchez le HackRF (PortaPack : appli « HackRF » / mode HackRF) ;
    - lancez `Outils\zadig-2.9.exe` (accepter la demande administrateur) ;
    - « Options » > « List All Devices », choisissez « **HackRF One** », pilote **WinUSB**,
      « Install Driver » (ou « Replace Driver »).
3. Double-cliquez sur **`Lancer HackRF Spectra.bat`**.
    Si Windows affiche « Windows a protégé votre ordinateur » : « Informations
    complémentaires » > « Exécuter quand même » (le programme n'est pas signé). Une fois par
    PC et par version.
4. En fin de mission : fermez le logiciel, puis clic droit sur la clé > « Éjecter ».
    La clé se reverrouille dès qu'elle est retirée.

Les réglages du logiciel sont écrits dans `HackRF-Spectra\portable.ini` sur la clé, pas
dans le PC. Les boîtes « Où créer le dossier de la mission ? » s'ouvrent sur `Missions\`
de la clé, même si la lettre du lecteur change d'un PC à l'autre.

Windows garde malgré tout des traces de passage : nom de la clé dans l'historique des
périphériques USB, raccourcis « Récents ». Elles ne contiennent pas les données de mission.

## 4. En cas de problème : le diagnostic

Double-cliquez sur **`Diagnostic.bat`** : il vérifie le logiciel et ouvre `diagnostic.txt`
(gardé sur la clé). Chaque ligne commence par `[OK]` ou `[ÉCHEC]` :

| Ligne en échec | Que faire |
| --- | --- |
| `libhackrf` | Le dossier `HackRF-Spectra\` est incomplet : recopiez-le depuis le `.zip` |
| `HackRF branché` | Câble, mode HackRF du PortaPack, puis pilote WinUSB avec Zadig (section 3) |
| `Carte son` | Écoute et bip indisponibles ; le reste fonctionne |
| `Ports série` | Seulement utile pour le Flipper Zero et le M5StickC : vérifiez le câble et le pilote |

Contrôle indépendant du logiciel : dans le dossier `Outils\hackrf`, tapez `cmd` dans la
barre d'adresse de l'Explorateur, puis `hackrf_info` : la réponse doit contenir
« Found HackRF ».

## 5. Installer sur votre PC (sans clé)

Lancez `HackRF-Spectra-complete-…-windows-installateur.exe` (droits administrateur).
Cochez « Installer maintenant le pilote USB du HackRF avec Zadig » si le HackRF n'a jamais
été branché sur ce PC. Le logiciel apparaît dans le menu Démarrer, avec « Diagnostic »
(rapport dans `Documents\diagnostic-hackrf-spectra.txt`) et « Pilote USB du HackRF
(Zadig) ». Désinstallation : Paramètres > Applications. Les dossiers de mission ne sont
jamais supprimés.

L'ancienne installation par radioconda peut rester ; elle n'est plus nécessaire.

## 6. Ubuntu (22.04 ou plus récent)

Ouvrir la clé BitLocker : Ubuntu demande le mot de passe en cliquant sur la clé dans
« Fichiers » (prise en charge de BitLocker par udisks ; non essayé sur votre matériel).
Sinon, sur un PC Ubuntu, utilisez une clé non chiffrée par BitLocker.

Dans un terminal, depuis le dossier où le `.tar.gz` a été extrait (clé ou dossier
personnel) :

| Action | Commande |
| --- | --- |
| Extraire l'archive | `tar xzf HackRF-Spectra-complete-*-linux-x86_64-portable.tar.gz` |
| Installer sur ce PC (une fois) | `sh installer-ubuntu.sh` |
| Lancer après installation | `hackrf-spectra` (ou menu des applications) |
| Lancer depuis la clé, sans installer | `sh lancer-hackrf-spectra.sh` |
| Diagnostic | `sh diagnostic.sh` |
| Désinstaller | `sh installer-ubuntu.sh --retirer` |

`installer-ubuntu.sh` installe les paquets `hackrf` (accès USB sans être administrateur),
`libportaudio2` (son) et `libxcb-cursor0` (affichage) : à faire aussi une fois sur un PC où
vous lancez seulement depuis la clé. Débranchez et rebranchez le HackRF ensuite.

## 7. Édition autonome (sous-traitance pour un confrère)

Même logiciel, sans l'échange de fichiers avec votre outil de gestion d'agence :

- pas de création de mission depuis une fiche de l'outil de gestion : « Nouvelle mission… » seulement ;
- « **Exporter les résultats (PNG, CSV, synthèse)** » crée dans le dossier de la mission un
  dossier `export-resultats_AAAA-MM-JJ_HHMMSS` : images PNG des relevés, CSV au format
  `hackrf_sweep`, `synthese-signaux.csv` (s'ouvre dans Excel) et `manifeste.json` avec
  l'empreinte SHA-256 de chaque fichier. C'est ce dossier que vous remettez au confrère ;
- aucun fichier exporté ne mentionne votre outil de gestion ; la fiche de terrain n'est pas
  livrée (elle en parle). Cette fiche-ci n'en cite pas le nom.

Préparez une **clé distincte** pour la sous-traitance (section 2 avec
`HackRF-Spectra-autonome-…-windows-portable.zip`) : les missions de vos clients et celles
du confrère restent séparées. Sur un PC, les deux éditions s'installent côte à côte
(« HackRF Spectra » et « HackRF Spectra autonome »). Le diagnostic indique l'édition sur
sa première ligne.

## 8. Mettre à jour

- **Clé** : supprimez le dossier `HackRF-Spectra\` de la clé, puis extrayez le nouveau
  `.zip` à la racine en acceptant de remplacer les fichiers. `Missions\` est conservé.
  Les réglages repartent des valeurs par défaut.
- **PC** : lancez le nouvel installateur, il remplace l'ancienne version.

## 9. Pour aller plus loin

- La construction est faite par GitHub (workflow « Distribution »). Pour publier une
  version : page du dépôt > « Releases » > « Draft a new release » > « Choose a tag » :
  tapez `vX.Y.Z` (la version du logiciel), « Create new tag », cible `main`, puis
  « Publish release ». Les fichiers s'y ajoutent seuls au bout d'environ 15 minutes.
- Licences : HackRF Spectra GPL-3.0-or-later, libhackrf GPL-2.0-or-later
  (github.com/greatscottgadgets/hackrf), Zadig GPL-3.0 (github.com/pbatard/libwdi).
- Le logiciel reçoit ; il n'émet que la porteuse de réveil du menu Stimulation, dans les
  bandes libres.
