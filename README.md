# HackRF Spectra

Analyseur de spectre pour PC (Windows et Ubuntu) destiné au HackRF One : fréquence en
abscisse, niveau en dBFS en ordonnée, avec waterfall.

État actuel (v0.1, étape 2) : analyseur de base en mode zoom.

- Spectre et waterfall en temps réel, jusqu'à 20 MHz de large.
- Réglage de la fréquence centrale (1 MHz à 6 GHz), de la largeur, des gains LNA, VGA
  et de l'ampli RF.
- Taille de FFT (512 à 16 384), fenêtre, moyennage, lissage, max-hold.
- Lecture fréquence/niveau sous le curseur, double-clic pour se caler sur un signal.
- Indicateur de saturation, pic affiché en bas de la fenêtre.
- Source simulée (bruit + émetteurs, dont des salves) pour essayer sans HackRF.
- Réglages conservés d'une session à l'autre.

Prévu ensuite : balayage large bande façon Looking Glass, démodulation AM/FM/SSB,
fonctions OSE (enregistrement, comparaison à une référence, suivi de niveau).

Le logiciel ne fait que recevoir : il n'émet jamais.

## Installation sous Ubuntu (22.04 ou plus récent)

```bash
sudo apt install hackrf python3-venv pipx
pipx install git+https://github.com/lecagou98-svg/hackrf-spectra.git
hackrf-spectra
```

`hackrf_info` (installé avec le paquet `hackrf`) permet de vérifier que le HackRF est
bien détecté.

## Installation sous Windows 10/11

1. Installez le pilote WinUSB pour le HackRF avec [Zadig](https://zadig.akeo.ie/)
   (une seule fois) : Options > List All Devices, choisissez « HackRF One », pilote
   WinUSB, puis « Install Driver ». Avec un PortaPack, passez-le d'abord en mode HackRF.
2. Installez [radioconda](https://github.com/ryanvolz/radioconda) : il fournit Python et
   libhackrf (fichier `Library\bin\hackrf-0.dll`). Dans « radioconda Prompt »,
   `hackrf_info` doit afficher « Found HackRF ».
3. Téléchargez le code (bouton Code > Download ZIP), décompressez-le, puis dans
   « radioconda Prompt » :
   ```bat
   cd C:\chemin\vers\hackrf-spectra
   pip install .
   hackrf-spectra
   ```
   Lancez toujours le logiciel depuis « radioconda Prompt » : c'est là qu'il trouve
   libhackrf. Ailleurs, indiquez le chemin complet de la DLL dans la variable
   `HACKRF_SPECTRA_LIBHACKRF`.

Un exécutable Windows autonome (DLL incluses) est prévu dans une étape suivante.

## Essai sans HackRF

```bash
hackrf-spectra --simulation
```

## Développement

```bash
python -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
QT_QPA_PLATFORM=offscreen pytest
```

Organisation du code :

| Dossier | Rôle |
| --- | --- |
| `src/hackrf_spectra/hw/hackrf.py` | Liaison ctypes vers libhackrf (aucune compilation) |
| `src/hackrf_spectra/hw/source.py` | Sources HackRF et simulée, tampon circulaire |
| `src/hackrf_spectra/dsp/spectrum.py` | Fenêtrage, FFT, moyennage, max-hold, dBFS |
| `src/hackrf_spectra/ui/` | Fenêtre PySide6, spectre et waterfall pyqtgraph |

## Notes de mesure

- Les niveaux sont en **dBFS** : 0 dBFS est une porteuse pure à pleine échelle du
  convertisseur 8 bits. Ce ne sont pas des dBm ; le HackRF n'est pas étalonné.
- La raie au centre du spectre (DC) est un défaut connu des récepteurs à conversion
  directe ; l'option de suppression du DC l'atténue.
- En cas de « SATURATION », baissez d'abord le gain LNA, puis le VGA, et coupez l'ampli RF.

## Licence

GPL-3.0-or-later (voir `LICENSE`). libhackrf est distribuée sous GPL-2.0-or-later.
