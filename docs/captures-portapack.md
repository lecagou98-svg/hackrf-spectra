# Relire une capture IQ du PortaPack (v0.7)

Sur le terrain, l'appli **Capture** du PortaPack (firmware Mayhem) enregistre un morceau
de spectre sur la carte SD, sans PC. De retour au bureau, hackrf-spectra rejoue ce fichier
comme si le HackRF recevait : spectre, waterfall, mesure de niveau et écoute (AM, FM, BLU).
Le fichier n'est jamais modifié.

## Ce que le PortaPack enregistre

Dans le dossier `CAPTURES` de la carte SD, chaque capture fait deux fichiers de même nom :

- `BBD_0001.C16` (ou `.C8`) : les échantillons I/Q ;
- `BBD_0001.TXT` : la fréquence centrale et le débit (`center_frequency=…`, `sample_rate=…`).

**Copiez toujours les deux fichiers.** Sans le `.TXT`, le logiciel ne connaît ni la
fréquence ni le débit, et refuse le fichier.

Rappel : la loi interdit d'écouter le contenu des communications d'autrui. Pour une
recherche d'émetteurs, le niveau et la forme du signal suffisent.

## Procédure d'essai pas à pas

### 1. Enregistrer une capture avec le PortaPack

1. Sur le H4M (sans le PC) : **Receive > Capture**.
2. Réglez la fréquence sur un émetteur connu, par exemple une radio FM (ex. 100,0 MHz),
   débit (**Rate**) 500k, format **C16**.
3. Appuyez sur le bouton d'enregistrement, attendez 10 secondes, puis arrêtez.

### 2. Copier la capture sur le PC

1. Éteignez le H4M, retirez la carte microSD et insérez-la dans le PC (lecteur de cartes).
2. Ouvrez le dossier `CAPTURES` et copiez `BBD_0001.C16` **et** `BBD_0001.TXT` dans un dossier
   du PC, par exemple `C:\captures`.

### 3. Mettre à jour le logiciel

Téléchargez le ZIP de la branche (ou de la version principale une fois la PR fusionnée),
décompressez-le dans `C:\hackrf-spectra`, puis dans **radioconda Prompt**, une commande par ligne :

```bat
cd C:\hackrf-spectra
pip install --force-reinstall --no-deps .
hackrf-spectra
```

### 4. Rejouer la capture

1. **Source** : « Capture IQ (carte SD du PortaPack) ».
2. **Choisir la capture (.C16 / .C8)…** : sélectionnez `C:\captures\BBD_0001.C16`. Le logiciel
   affiche la fréquence, le débit et la durée lus dans le `.TXT`.
3. **Mode** : « Zoom ». Cliquez sur **Démarrer**.

### 5. Ce que vous devez voir

- Le spectre et le waterfall de la capture, centrés sur la fréquence enregistrée. La fréquence
  centrale et la largeur sont grisées : ce sont celles du fichier.
- En bas de la fenêtre : « Relecture 3,2 s / 10,0 s ». Arrivée à la fin, la lecture recommence
  au début.
- L'écoute et la mesure de niveau fonctionnent comme en direct (cliquez sur le signal).

Le mode balayage ne s'applique pas à une capture : le logiciel le signale.
