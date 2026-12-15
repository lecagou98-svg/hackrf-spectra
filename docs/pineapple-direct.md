# WiFi Pineapple Mark VII en direct (scan Recon, réception seule)

Au lieu d'exporter le JSON du Pineapple puis de l'importer, le bouton
**Pineapple en direct (scan Recon)…** (panneau Mission, section « Appareils Wi-Fi /
Bluetooth ») lance le scan depuis hackrf-spectra et importe les résultats dans la zone
choisie. Le JSON du scan est gardé dans le dossier `inventaire/` de la mission, avec son
empreinte SHA-256, comme pour un import manuel.

## Réception seule

Le logiciel n'appelle que ces adresses de l'API du Pineapple (documentation Hak5,
https://github.com/hak5/mk7-docs) : connexion (`/api/login`), lancement, état, arrêt et
lecture d'un scan Recon (`/api/recon/…`). Toute autre adresse est refusée avant l'envoi :
pas de PineAP, pas de désauthentification, pas de modules. Le scan est lancé avec la
capture automatique des poignées de main désactivée.

Le mot de passe sert seulement à la connexion. Il n'est **pas enregistré**.

## Horloge

À la fin du scan, le logiciel compare l'heure « vu à » des appareils à l'heure du PC. Si
l'horloge du Pineapple avance ou retarde de plus de 2 minutes, l'écart est corrigé
automatiquement et indiqué dans le compte rendu.

## Procédure d'essai pas à pas

1. Mettez à jour le logiciel (ZIP de la branche ou de la version principale une fois la PR
   fusionnée, décompressé dans `C:\hackrf-spectra`), puis dans **radioconda Prompt**, une
   commande par ligne :

```bat
cd C:\hackrf-spectra
pip install --force-reinstall --no-deps .
hackrf-spectra
```

2. Branchez le Pineapple au PC par son câble USB-C et attendez son démarrage (2 à 3 minutes).
   Vérifiez dans le navigateur que `http://172.16.42.1:1471` affiche son interface.
3. Dans hackrf-spectra, ouvrez ou créez une mission (panneau **Mission OSE** à droite), puis
   menu **Matériel > WiFi Pineapple en direct (scan Recon)…** en haut de la fenêtre. (Le même
   bouton se trouve tout en bas du panneau Mission, section **Appareils Wi-Fi / Bluetooth**.)
4. Adresse `172.16.42.1`, port `1471`, identifiant `root`, votre mot de passe du Pineapple,
   zone « Salon », durée 60 s, bandes « 2,4 et 5 GHz ». Cliquez sur **Lancer le scan**.
5. La fenêtre affiche l'avancement, puis le compte rendu : « pineapple-recon_….json importé
   pour « Salon » : N appareil(s) ». Fermez la fenêtre.
6. Comme pour l'import manuel, cliquez sur un relevé de la même zone et du même moment pour
   voir les appareils présents.

Si la fenêtre indique « injoignable », vérifiez l'étape 2. Si elle indique une autre erreur,
envoyez-moi le message exact. La documentation de l'API date du firmware 1.x. Le scan en direct
a été validé le 15/12/2026 sur un Pineapple Mark VII en firmware 2.1.3, avec hackrf-spectra 0.8.3
(Windows).
