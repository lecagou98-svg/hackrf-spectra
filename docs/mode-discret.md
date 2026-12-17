# Mode discret de la surveillance automatique

Option **Mode discret** de la fenêtre *Surveillance > Surveillance automatique…*. But : qu'une
personne entrant dans la pièce ne voie ni écran allumé, ni contenu, ni voyant inutile.
Réception seule, comme toute la surveillance : rien n'est émis.

## Ce que fait le logiciel

| Quand | Action | Comment (vérifié) |
| --- | --- | --- |
| Au départ | **Capot rabattable sans mise en veille** : action « Fermeture du capot » du mode d'alimentation actif mise sur « Ne rien faire » (secteur et batterie). L'ancienne valeur est notée au journal et **remise à l'arrêt** de la surveillance | API `PowerWriteACValueIndex` / `PowerWriteDCValueIndex` puis `PowerSetActiveScheme` (Microsoft : sans ce dernier appel, le changement ne s'applique pas). Réglage « Lid switch close action », GUID `5ca83367-6e45-459f-a27b-476b1d01c936`, alias powercfg `LIDACTION` ; 0 = ne rien faire, 1 = veille, 2 = veille prolongée, 3 = arrêt |
| 15 s après « Démarrer » | **Session Windows verrouillée** (comme Windows + L) : il faut le mot de passe ou le code PIN du compte pour revoir l'écran. Le logiciel continue de tourner derrière l'écran de verrouillage | `LockWorkStation` (asynchrone ; Microsoft : la fonction ne marche que pour un utilisateur connecté sur le bureau interactif) |
| 3 s plus tard | **Écran du PC éteint** | Message `WM_SYSCOMMAND / SC_MONITORPOWER` (2 = éteint). S'il ne s'éteint pas, Windows éteint de lui-même l'écran de verrouillage au bout d'environ 1 minute (réglage par défaut) |
| À chaque balayage | **Écran du PortaPack éteint** (rétroéclairage compris) et **LED USB et RX du HackRF éteintes** | `hackrf_set_ui_enable(0)` avant le balayage, `hackrf_set_leds(0)` juste après son démarrage : le firmware HackRF rallume la LED RX à chaque démarrage de réception (`transceiver_startup`) et la LED USB à chaque ouverture. L'écran reste éteint entre deux balayages (état gardé par le firmware jusqu'au débranchement, au bouton RESET ou à la sortie du mode HackRF) |
| À l'arrêt | Réglage du capot remis ; écran du PortaPack et LED USB rallumés au **prochain balayage normal** | |

Les 15 s laissent le temps de rabattre le capot et de sortir. Pendant ce temps la fenêtre de
surveillance est encore visible : vérifiez qu'elle affiche « Référence en cours ».

Le journal de la fenêtre (visible après déverrouillage) note chaque étape et chaque refus
(firmware trop ancien, réglage du capot refusé…). Un refus n'arrête jamais la surveillance.

## Ce qu'AUCUN logiciel ne peut éteindre

Ce sont des témoins câblés sur l'alimentation ou commandés par le firmware de l'appareil :

| Appareil | Voyant | Solution |
| --- | --- | --- |
| PC portable | Voyant d'alimentation, de charge, parfois de verrouillage majuscule ou de micro coupé ; rétroéclairage du clavier | Capot rabattu (cache la plupart d'entre eux) ; **adhésif opaque** (adhésif d'électricien noir, pastilles « anti-LED ») sur ceux qui restent visibles capot fermé ; rétroéclairage clavier coupé avec la touche Fn avant le départ |
| HackRF One / H4M | LED **3V3, 1V8 et RF** (témoins d'alimentation, documentation Great Scott Gadgets : allumées dès que la carte est alimentée) ; tout voyant de charge du H4M | Adhésif opaque, ou H4M posé face cachée / dans un sac non métallique (pas de boîte métallique : elle bloquerait la réception) |
| Flipper Zero branché en USB | Voyant de charge rouge/vert, rallumé par le service d'alimentation du firmware à chaque changement d'état de charge | **Débrancher** : il ne sert pas à la surveillance |
| M5StickC Plus | Le firmware du projet garde déjà l'écran et la LED éteints | Débrancher quand même s'il ne sert pas |
| WiFi Pineapple | Voyants du boîtier | **Débrancher** : il ne sert pas à la surveillance |
| Hub USB, station d'énergie | Voyants et écran | Adhésif, ou les placer hors de vue ; écran de la station en veille dans son application |

Seul le HackRF est piloté pendant la surveillance : tout autre appareil branché ne fait
qu'ajouter des voyants (et des émissions Wi-Fi/Bluetooth à la référence).

## À régler une fois dans Windows

1. **Mot de passe ou code PIN** sur le compte Windows (Paramètres > Comptes > Options de
   connexion). Sans eux, le verrouillage ne protège rien ; le logiciel ne peut pas le vérifier.
2. **Notifications** : Paramètres > Système > Notifications > « Ne pas déranger » activé, et
   « Afficher les notifications sur l'écran de verrouillage » désactivé.
3. **Son** coupé (aucun son de notification si l'écran se rallume).
4. **Windows Update** suspendu pendant la surveillance (un redémarrage l'arrêterait).
5. Si la modification du capot est refusée par une stratégie d'entreprise, réglez-la à la
   main : Panneau de configuration > Options d'alimentation > « Choisir l'action qui suit la
   fermeture du capot » > « Ne rien faire », sur secteur ET sur batterie. Le journal le dira.

## Capot fermé : précautions

- **Chaleur** : capot fermé, le PC refroidit moins bien. Posez-le à plat sur une surface dure,
  aérations dégagées, jamais dans un sac fermé.
- **Veille programmée** (option « PC en veille entre deux balayages ») : refaites le bouton
  *Tester le réveil* **capot fermé**, certains portables ne se réveillent pas capot fermé.
- **Au retour** : ouvrez le capot (ou bougez la souris), entrez le mot de passe ou le PIN :
  la fenêtre de surveillance est là, avec son journal. Cliquez **Arrêter** pour remettre le
  réglage du capot.

## Non vérifié sur matériel

Écrit d'après la documentation Microsoft et le code des firmwares HackRF (Great Scott Gadgets,
v2026.01.1) et PortaPack Mayhem (fork HackRF du dépôt `portapack-mayhem/hackrf`, novembre
2026), **pas encore essayé** sur le PC de terrain ni sur le H4M :

- extinction de l'écran du H4M en mode HackRF par `hackrf_set_ui_enable` ;
- extinction de l'écran du PC alors que la session est déjà verrouillée ;
- écriture du réglage du capot sans droits d'administrateur (Microsoft n'indique aucun droit
  requis ; une stratégie d'entreprise peut l'interdire).

Essai conseillé, 10 minutes : surveillance « vue d'ensemble », 10 s par fenêtre, mode discret
coché ; vérifier verrouillage, écran noir, capot fermé sans veille, H4M sombre, puis Arrêter
et vérifier que le capot a retrouvé son ancien réglage.

## Sources

- Microsoft, *Lid switch close action* : https://learn.microsoft.com/en-us/windows-hardware/customize/power-settings/power-button-and-lid-settings-lid-switch-close-action
- Microsoft, *PowerWriteACValueIndex* : https://learn.microsoft.com/windows/win32/api/powersetting/nf-powersetting-powerwriteacvalueindex
- Microsoft, *LockWorkStation* : https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-lockworkstation
- Great Scott Gadgets, *LED indicators* (HackRF One : 3V3, 1V8, RF, USB, RX, TX) et `hackrf.h` (`hackrf_set_leds`, API USB 0x0107, libhackrf 2023.01.1 et plus ; `hackrf_set_ui_enable`, API USB 0x0104) : https://github.com/greatscottgadgets/hackrf
- PortaPack Mayhem, fork HackRF (`firmware/common/hackrf_ui.c`, `ui_portapack.c`) : https://github.com/portapack-mayhem/hackrf
- Flipper Zero, service d'alimentation (`applications/services/power/power_service/power.c`) : https://github.com/flipperdevices/flipperzero-firmware
