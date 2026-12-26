# Plans de bandes par région

Relevé de décembre 2026. Plans **indicatifs** : ils servent à nommer un signal et à choisir les
fenêtres à balayer. Avant de citer une attribution dans un rapport, vérifiez-la auprès du
régulateur du pays.

## Choisir la région

Menu **Région** du logiciel. Le choix est gardé d'une session à l'autre et affiché en bas de la fenêtre.
Il change :

- le nom de bande de chaque signal et la colonne « Ressemble à » ;
- les préréglages et les trois plans automatiques (base T6, complément 4G/5G, voies montantes),
  aussi en surveillance automatique ;
- les bandes où une émission déclenche l'alerte « téléphone en émission » d'une pièce déclarée sans
  téléphone ;
- les bandes du test d'antennes et du test de bruit du PC.

Il ne change ni la réception, ni les niveaux, ni la comparaison à une référence.

La région est enregistrée dans la mission. Une mission créée avant la version 0.26 est considérée
comme française. Si la mission ouverte et le logiciel ne sont pas sur la même région, le panneau
Mission le signale. La région ne peut pas être changée pendant un relevé, une surveillance ou une
émission.

## Émission radio : France seulement

Les bandes libres, puissances et durées du menu « Stimulation » viennent des décisions de l'Arcep.
Dans toute autre région, **Europe comprise**, le logiciel refuse d'émettre avec le HackRF, le
Flipper et la balise M5StickC / ESP32. Les sons (stimulation acoustique, séquence) restent
disponibles. Le logiciel ne sait pas où il se trouve : à l'étranger, c'est à vous de choisir la
région, et le blocage n'existe que si vous l'avez fait.

## Pièges en passant d'une région à l'autre

| Fréquence | France | États-Unis | Japon | Chine | Corée du Sud |
| --- | --- | --- | --- | --- | --- |
| 868 MHz | objets connectés | relais mobiles | relais mobiles | clés, portails | rien de listé |
| 902–928 MHz | téléphones, puis relais | objets connectés | téléphones, puis objets connectés | téléphones, puis RFID | téléphones, objets, micros |
| 1880–1900 MHz | DECT | téléphones mobiles | DECT japonais | 4G/5G | rien de listé |
| 1920–1930 MHz | téléphones mobiles | DECT américain | téléphones mobiles | téléphones mobiles | téléphones mobiles |
| Clés, portails | 433 MHz | 315 et 433 MHz | 315 et 433 MHz | 315, 430 et 433 MHz | 424, 433 et 447 MHz |

## France

Plan par défaut (ANFR, Arcep). Seule région où le menu « Stimulation » peut émettre.

| Plage (MHz) | Bande | Ce qu'on y trouve |
| --- | --- | --- |
| 87,5–108 | Radio FM | micros-émetteurs « classiques » souvent dans ou près de la bande |
| 118–137 | Aéronautique VHF (AM) | — |
| 138–174 | VHF professionnelle | liaisons professionnelles, micros VHF |
| 144–146 | Radioamateurs 2 m | — |
| 156–162,05 | VHF marine | — |
| 174–240 | DAB+ (bande III) | radio numérique, multiplex de 1,5 MHz |
| 380–400 | Réseaux radio sécurité (TETRA / INPT) | — |
| 430–440 | Radioamateurs 70 cm | — |
| 433,05–434,79 | ISM 433 MHz | télécommandes, micros-émetteurs ISM bon marché |
| 446–446,2 | PMR446 | talkies-walkies grand public |
| 470–694 | TNT | télévision numérique terrestre |
| 703–733 | LTE 700 montant (B28) | téléphones / modules 4G en émission |
| 758–788 | LTE 700 descendant (B28) | relais |
| 791–821 | LTE 800 descendant (B20) | relais |
| 832–862 | LTE 800 montant (B20) | téléphones / modules 4G en émission |
| 863–870 | SRD 868 MHz | objets connectés, LoRa, Sigfox, alarmes |
| 880–915 | GSM 900 montant (E-GSM) | salves de 0,58 ms des téléphones et balises GSM |
| 925–960 | GSM 900 descendant | relais |
| 1164–1215 | GNSS L5 / E5 | — |
| 1559–1610 | GNSS L1 (GPS 1575,42 MHz) | réception seule : un traceur GPS émet ailleurs (GSM/LTE) |
| 1710–1785 | DCS 1800 / LTE 1800 montant | téléphones / modules en émission |
| 1805–1880 | DCS 1800 / LTE 1800 descendant | relais |
| 1880–1900 | DECT | téléphones sans fil, babyphones, micros DECT |
| 1920–1980 | UMTS / LTE 2100 montant | téléphones en émission |
| 2110–2170 | UMTS / LTE 2100 descendant | relais |
| 2400–2483,5 | ISM 2,4 GHz (Wi-Fi, Bluetooth) | caméras et micros Wi-Fi, balises BLE |
| 2500–2570 | LTE 2600 montant (B7) | téléphones en émission |
| 2620–2690 | LTE 2600 descendant (B7) | relais |
| 3400–3800 | 5G 3,5 GHz (n78) | — |
| 5150–5350 | Wi-Fi 5 GHz (bas) | caméras Wi-Fi 5 GHz |
| 5470–5725 | Wi-Fi 5 GHz (haut) | caméras Wi-Fi 5 GHz |
| 5725–5875 | ISM / SRD 5,8 GHz | émetteurs vidéo analogiques, FPV |
| 5945–6425 | Wi-Fi 6E (UE) | limite haute du HackRF : 6 GHz |

**Voies montantes** (seuls les téléphones et modules émettent) : 703–733, 832–862, 876–880, 880–915, 1710–1785, 1920–1980, 2500–2570 MHz.

**Plan « Fiche T6 (22 fenêtres) »** : FM 88–108 ; VHF professionnelle 138–178 ; UHF (TETRA, PMR446, 433) 380–480 ; ISM 868 863–883 ; GSM 900 montant 880–920 ; DCS 1800 montant 1710–1790 ; DECT 1880–1900 ; 2,4 GHz 2400–2500 ; FPV Detect (5,6–5,9 GHz) 5600–5900 MHz.

**Plan « Complément 4G/5G et Wi-Fi 5 GHz (14 fenêtres) »** : 700 MHz montant (4G/5G) 700–740 ; 800 MHz montant (4G) 832–872 ; 2,1 GHz montant (3G/4G/5G) 1920–1980 ; 2,6 GHz montant (4G) 2500–2580 ; 5G 3,5 GHz (TDD) 3400–3800 ; Wi-Fi 5 GHz bas 5150–5350 ; Wi-Fi 5 GHz haut 5470–5730 MHz.

**Plan « Voies montantes 2G/3G/4G/5G (17 fenêtres) »** : 700 MHz montant (B28) 703–743 ; 800 MHz montant (B20) 832–872 ; 900 MHz montant (B8) et GSM-R 876–916 ; 1800 MHz montant (B3) 1710–1790 ; 2,1 GHz montant (B1) 1920–1980 ; 2,6 GHz montant (B7) 2500–2580 MHz.

## Europe (CEPT)

Tronc commun CEPT : chaque pays garde ses exceptions (870 et 915 MHz, 2,3 GHz, 2,6 GHz TDD, dates d'arrêt de la 2G et de la 3G).

| Plage (MHz) | Bande | Ce qu'on y trouve |
| --- | --- | --- |
| 87,5–108 | Radio FM | micros-émetteurs « classiques » souvent dans ou près de la bande |
| 118–137 | Aéronautique VHF (AM) | — |
| 138–174 | VHF professionnelle | liaisons professionnelles, micros VHF |
| 144–146 | Radioamateurs 2 m | — |
| 156–162,05 | VHF marine | — |
| 169,4–169,8125 | SRD 169 MHz | compteurs, aides auditives, traceurs selon le pays |
| 174–240 | DAB+ (bande III) | radio numérique, multiplex de 1,5 MHz |
| 380–400 | Réseaux radio sécurité (TETRA) | — |
| 430–440 | Radioamateurs 70 cm | — |
| 433,05–434,79 | ISM 433 MHz | télécommandes, micros-émetteurs ISM bon marché |
| 446–446,2 | PMR446 | talkies-walkies grand public |
| 470–694 | Télévision numérique (TNT) | télévision numérique terrestre |
| 703–733 | LTE 700 montant (B28) | téléphones / modules 4G en émission |
| 758–788 | LTE 700 descendant (B28) | relais |
| 791–821 | LTE 800 descendant (B20) | relais |
| 832–862 | LTE 800 montant (B20) | téléphones / modules 4G en émission |
| 862–863 | SRD 862 MHz | objets connectés, selon le pays |
| 863–870 | SRD 868 MHz | objets connectés, LoRa, Sigfox, alarmes |
| 870–874,4 | SRD 870 MHz | objets connectés, selon le pays |
| 880–915 | GSM 900 montant (E-GSM) | salves de 0,58 ms des téléphones et balises GSM |
| 915–919,4 | SRD / RFID 915 MHz | lecteurs RFID et objets connectés, selon le pays |
| 925–960 | GSM 900 descendant | relais |
| 1164–1215 | GNSS L5 / E5 | — |
| 1559–1610 | GNSS L1 (GPS 1575,42 MHz) | réception seule : un traceur GPS émet ailleurs (GSM/LTE) |
| 1710–1785 | DCS 1800 / LTE 1800 montant | téléphones / modules en émission |
| 1805–1880 | DCS 1800 / LTE 1800 descendant | relais |
| 1880–1900 | DECT | téléphones sans fil, babyphones, micros DECT |
| 1920–1980 | UMTS / LTE 2100 montant | téléphones en émission |
| 2110–2170 | UMTS / LTE 2100 descendant | relais |
| 2300–2400 | LTE 2300 TDD (B40) | relais et terminaux dans la même bande, selon le pays |
| 2400–2483,5 | ISM 2,4 GHz (Wi-Fi, Bluetooth) | caméras et micros Wi-Fi, balises BLE |
| 2500–2570 | LTE 2600 montant (B7) | téléphones en émission |
| 2570–2620 | LTE 2600 TDD (B38) | relais et terminaux dans la même bande, selon le pays |
| 2620–2690 | LTE 2600 descendant (B7) | relais |
| 3400–3800 | 5G 3,5 GHz (n78) | — |
| 5150–5350 | Wi-Fi 5 GHz (bas) | caméras Wi-Fi 5 GHz |
| 5470–5725 | Wi-Fi 5 GHz (haut) | caméras Wi-Fi 5 GHz |
| 5725–5875 | ISM / SRD 5,8 GHz | émetteurs vidéo analogiques, FPV |
| 5945–6425 | Wi-Fi 6E (UE) | limite haute du HackRF : 6 GHz |

**Voies montantes** (seuls les téléphones et modules émettent) : 703–733, 832–862, 876–880, 880–915, 1710–1785, 1920–1980, 2500–2570 MHz.

**Plan « Base T6 adaptée, Europe (CEPT) (23 fenêtres) »** : FM 88–108 ; VHF professionnelle 138–178 ; UHF (TETRA, PMR446, 433) 380–480 ; SRD 862–874 MHz 862–882 ; 900 MHz montant et SRD 915 876–936 ; 1800 MHz montant 1710–1790 ; DECT 1880–1900 ; 2,4 GHz 2400–2500 ; Vidéo 5,6–5,9 GHz 5600–5900 MHz.

**Plan « Complément 4G/5G et Wi-Fi 5 GHz, Europe (CEPT) (16 fenêtres) »** : 700 MHz montant 703–743 ; 800 MHz montant 832–872 ; 2,1 GHz montant 1920–1980 ; 2,3 GHz (TDD, selon le pays) 2300–2400 ; 2,6 GHz montant 2500–2580 ; 2,6 GHz TDD (selon le pays) 2570–2620 ; 5G 3,5 GHz (TDD) 3400–3800 ; Wi-Fi 5 GHz bas 5150–5350 ; Wi-Fi 5 GHz haut 5470–5730 MHz.

**Plan « Voies montantes, Europe (CEPT) (17 fenêtres) »** : 700 MHz montant (B28) 703–743 ; 800 MHz montant (B20) 832–872 ; GSM-R montant (ferroviaire) + 900 MHz montant (B8) 876–916 ; 1800 MHz montant (B3) 1710–1790 ; 2,1 GHz montant (B1) 1920–1980 ; 2,6 GHz montant (B7) 2500–2580 MHz.

## États-Unis

Le DECT est à 1920–1930 MHz et les objets connectés à 902–928 MHz : 868 et 1880–1900 MHz n'y ont pas le sens européen. La bande 1995–2020 MHz est en cours de réorganisation.

| Plage (MHz) | Bande | Ce qu'on y trouve |
| --- | --- | --- |
| 54–72 | TV VHF basse (canaux 2–4) | — |
| 76–88 | TV VHF basse (canaux 5–6) | — |
| 88–108 | Radio FM | micros-émetteurs « classiques » souvent dans ou près de la bande |
| 118–137 | Aéronautique VHF (AM) | — |
| 144–148 | Radioamateurs 2 m | — |
| 150–174 | VHF professionnelle | liaisons professionnelles, micros VHF |
| 151,82–154,6 | MURS (talkies sans licence) | 5 canaux : 151,82 / 151,88 / 151,94 / 154,57 / 154,60 |
| 156–162,05 | VHF marine | — |
| 174–216 | TV VHF haute (canaux 7–13) | aussi micros sans fil |
| 314–316 | Télécommandes 315 MHz | clés de voiture, portails, alarmes ; usage courant |
| 420–450 | Radioamateurs 70 cm | — |
| 433,05–434,79 | Télécommandes 433 MHz | capteurs et télécommandes, micros-émetteurs importés |
| 450–470 | UHF professionnelle | — |
| 462,55–462,725 | FRS / GMRS (talkies) | talkies-walkies grand public |
| 467,55–467,725 | FRS / GMRS (talkies, 467 MHz) | talkies-walkies grand public |
| 470–608 | Télévision UHF (canaux 14–36) | aussi micros sans fil |
| 617–652 | 600 MHz descendant (B71) | relais |
| 652–663 | Micros sans fil 653–663 MHz | écart duplex de la bande 600 |
| 663–698 | 600 MHz montant (B71) | téléphones / modules cellulaires en émission |
| 698–716 | 700 MHz bas montant (B12/B17) | téléphones / modules cellulaires en émission |
| 716–746 | 700 MHz bas descendant (B12/B17/B29) | relais |
| 746–757 | 700 MHz haut descendant (B13) | relais |
| 758–768 | FirstNet descendant (B14) | relais |
| 769–775 | Sécurité publique 700 (relais) | — |
| 776–787 | 700 MHz haut montant (B13) | téléphones / modules cellulaires en émission |
| 788–798 | FirstNet montant (B14) | téléphones / modules cellulaires en émission |
| 799–805 | Sécurité publique 700 (portatifs) | — |
| 806–817 | Radio professionnelle 800 (portatifs) | — |
| 817–824 | 800 MHz étendu montant (B26) | téléphones / modules cellulaires en émission |
| 824–849 | Cellular 850 montant (B5) | téléphones / modules cellulaires en émission |
| 851–862 | Radio professionnelle 800 (relais) | — |
| 862–869 | 800 MHz étendu descendant (B26) | relais |
| 869–894 | Cellular 850 descendant (B5) | relais |
| 897,5–900,5 | 900 MHz privé montant | téléphones / modules cellulaires en émission |
| 902–928 | ISM 915 MHz | LoRa, compteurs, domotique, téléphones sans fil, micros |
| 936,5–939,5 | 900 MHz privé descendant | relais |
| 1164–1215 | GNSS L5 / E5 | — |
| 1435–1525 | Micros sans fil 1,4 GHz (licence) | — |
| 1559–1610 | GNSS L1 (GPS 1575,42 MHz) | réception seule : un traceur GPS émet ailleurs |
| 1695–1710 | AWS-3 montant (B70) | téléphones / modules cellulaires en émission |
| 1710–1780 | AWS montant (B4/B66) | téléphones / modules cellulaires en émission |
| 1850–1920 | PCS 1900 montant (B2/B25, bloc H) | téléphones / modules cellulaires en émission |
| 1920–1930 | DECT américain (UPCS) | téléphones sans fil, babyphones, micros DECT |
| 1930–1995 | PCS 1900 descendant (B2/B25) | relais |
| 1995–2020 | Bloc H et AWS-4 | sens d'émission à vérifier : bande en cours de réorganisation |
| 2110–2200 | AWS descendant (B4/B66) | relais |
| 2305–2315 | WCS 2,3 GHz montant (B30) | téléphones / modules cellulaires en émission |
| 2350–2360 | WCS 2,3 GHz descendant (B30) | relais |
| 2400–2483,5 | ISM 2,4 GHz (Wi-Fi, Bluetooth) | caméras et micros Wi-Fi, balises BLE |
| 2496–2690 | 4G/5G 2,5 GHz (B41/n41) | relais et terminaux dans la même bande |
| 3450–3550 | 5G 3,45 GHz | relais et terminaux dans la même bande |
| 3550–3700 | CBRS 3,5 GHz (B48) | relais et terminaux dans la même bande ; réseaux privés d'entreprise |
| 3700–3980 | 5G bande C (n77) | relais et terminaux dans la même bande |
| 3980–4140 | Bande C haute | prévue pour la 5G, attribution par enchères à venir |
| 5150–5350 | Wi-Fi 5 GHz (bas) | caméras Wi-Fi 5 GHz |
| 5470–5725 | Wi-Fi 5 GHz (haut) | caméras Wi-Fi 5 GHz |
| 5725–5895 | Wi-Fi / ISM 5,8 GHz | Wi-Fi, émetteurs vidéo analogiques, FPV |
| 5925–7125 | Wi-Fi 6E / 7 | limite haute du HackRF : 6 GHz |

**Voies montantes** (seuls les téléphones et modules émettent) : 663–698, 698–716, 776–787, 788–798, 817–824, 824–849, 897,5–900,5, 1695–1710, 1710–1780, 1850–1920, 2305–2315 MHz.

**Plan « Base T6 adaptée, États-Unis (21 fenêtres) »** : FM 88–108 ; VHF professionnelle et MURS 150–190 ; Télécommandes 315 MHz 305–325 ; UHF (433, FRS/GMRS) 420–480 ; Cellular 850 montant 817–857 ; ISM 915 MHz 897–937 ; PCS 1900 montant et DECT américain 1850–1930 ; 2,4 GHz 2400–2500 ; Vidéo 5,6–5,9 GHz 5600–5900 MHz.

**Plan « Complément 4G/5G et Wi-Fi 5 GHz, États-Unis (15 fenêtres) »** : 600 et 700 MHz montants 663–723 ; 700 MHz haut et FirstNet montants 776–816 ; AWS montant 1695–1795 ; WCS 2,3 GHz montant 2300–2320 ; 4G/5G 2,5 GHz (TDD) 2496–2690 ; 5G 3,45–3,98 GHz (TDD) 3450–3980 ; Wi-Fi 5 GHz bas 5150–5350 ; Wi-Fi 5 GHz haut 5470–5895 MHz.

**Plan « Voies montantes, États-Unis (18 fenêtres) »** : 600 MHz montant (B71) + 700 MHz bas montant (B12/B17) 663–723 ; 700 MHz haut montant (B13) + FirstNet montant (B14) 776–816 ; 800 MHz étendu montant (B26) + Cellular 850 montant (B5) 817–857 ; 900 MHz privé montant 897–917 ; AWS-3 montant (B70) + AWS montant (B4/B66) 1695–1795 ; PCS 1900 montant (B2/B25, bloc H) 1850–1930 ; WCS 2,3 GHz montant (B30) 2305–2325 MHz.

## Japon

La radio FM s'arrête à 95 MHz, le DECT est vers 1,9 GHz et les objets connectés à 920 MHz. La bande 5,8 GHz n'est pas ouverte au Wi-Fi ordinaire.

| Plage (MHz) | Bande | Ce qu'on y trouve |
| --- | --- | --- |
| 76–95 | Radio FM | bande japonaise : s'arrête à 95 MHz |
| 118–137 | Aéronautique VHF (AM) | — |
| 144–146 | Radioamateurs 2 m | — |
| 156–162,05 | VHF marine | — |
| 169,4125–169,7875 | Micros d'aide auditive 169 MHz | — |
| 253,8–255 | Téléphones sans fil analogiques (combiné ou base, 254 MHz) | — |
| 312–315,25 | Télécommandes 315 MHz | clés de voiture, capteurs de pneus |
| 322–322,4 | Micros sans fil 322 MHz | — |
| 380,2–381,3 | Téléphones sans fil analogiques (combiné ou base, 381 MHz) | — |
| 413,7–414,15 | Radio faible puissance 414 MHz | talkies 1 mW |
| 421,5–422,3 | Talkies faible puissance 422 MHz | talkies sans licence |
| 426–426,15 | Télémesure 426 MHz | — |
| 429,17–429,93 | Télémesure 429 MHz | télécommandes industrielles |
| 430–440 | Radioamateurs 70 cm | — |
| 433,05–434,79 | Clés et pneus 433 MHz | autorisé dans cette largeur depuis juillet 2026 |
| 440–440,4 | Talkies faible puissance 440 MHz | talkies sans licence |
| 470–710 | Télévision UHF (canaux 13–52) | aussi micros sans fil sous licence |
| 715–748 | 700 MHz montant (B28) | téléphones / modules cellulaires en émission |
| 770–803 | 700 MHz descendant (B28) | relais |
| 806–810 | Micros sans fil 806–810 MHz | micros sans licence, courants en salle de réunion |
| 815–845 | 800 MHz montant (B18/B19) | téléphones / modules cellulaires en émission |
| 860–890 | 800 MHz descendant (B18/B19) | relais |
| 900–915 | 900 MHz montant (B8) | téléphones / modules cellulaires en émission |
| 915,9–929,7 | Objets connectés 920 MHz | LoRa, RFID, compteurs, domotique |
| 945–960 | 900 MHz descendant (B8) | relais |
| 1164–1215 | GNSS L5 / E5 | — |
| 1216–1217 | Télémesure 1,2 GHz | — |
| 1252–1253 | Télémesure 1,2 GHz (2) | — |
| 1427,9–1462,9 | 1,5 GHz montant (B11/B21) | téléphones / modules cellulaires en émission |
| 1475,9–1510,9 | 1,5 GHz descendant (B11/B21) | relais |
| 1559–1610 | GNSS L1 (GPS 1575,42 MHz) | réception seule : un traceur GPS émet ailleurs |
| 1710–1785 | 1,7 GHz montant (B3) | téléphones / modules cellulaires en émission |
| 1805–1880 | 1,7 GHz descendant (B3) | relais |
| 1884,5–1915,7 | DECT japonais et téléphones sans fil 1,9 GHz | babyphones, micros DECT |
| 1920–1980 | 2 GHz montant (B1) | téléphones / modules cellulaires en émission |
| 2110–2170 | 2 GHz descendant (B1) | relais |
| 2400–2483,5 | ISM 2,4 GHz (Wi-Fi, Bluetooth) | caméras et micros Wi-Fi, balises BLE |
| 2483,5–2497 | Wi-Fi 2,4 GHz canal 14 | — |
| 2545–2645 | 4G/5G 2,5 GHz (B41) | relais et terminaux dans la même bande |
| 3400–3600 | 4G/5G 3,5 GHz (B42) | relais et terminaux dans la même bande |
| 3600–4100 | 5G 3,7 GHz (n77/n78) | relais et terminaux dans la même bande |
| 4500–4600 | 5G 4,5 GHz (n79) | relais et terminaux dans la même bande |
| 4600–4900 | 5G locale (réseaux privés) | relais et terminaux dans la même bande |
| 5150–5350 | Wi-Fi 5 GHz (bas) | caméras Wi-Fi 5 GHz |
| 5470–5730 | Wi-Fi 5 GHz (haut) | caméras Wi-Fi 5 GHz |
| 5925–6425 | Wi-Fi 6E | limite haute du HackRF : 6 GHz |

**Voies montantes** (seuls les téléphones et modules émettent) : 715–748, 815–845, 900–915, 1427,9–1462,9, 1710–1785, 1920–1980 MHz.

**Plan « Base T6 adaptée, Japon (25 fenêtres) »** : FM 76–96 ; VHF 142–174 MHz 142–182 ; Téléphones analogiques 254 MHz 250–270 ; Télécommandes et micros 312–323 MHz 312–332 ; UHF (381, talkies, télémesure, 433) 380–460 ; Micros 806 et 800 MHz montant 806–846 ; 900 MHz montant et objets 920 900–940 ; 1,7 GHz montant 1710–1790 ; DECT japonais 1884–1924 ; 2,4 GHz 2400–2500 ; Vidéo 5,6–5,9 GHz 5600–5900 MHz.

**Plan « Complément 4G/5G et Wi-Fi 5 GHz, Japon (12 fenêtres) »** : 700 MHz montant 715–755 ; 1,5 GHz montant 1427–1467 ; 2 GHz montant 1920–1980 ; 4G/5G 2,5 GHz (TDD) 2545–2645 ; 4G/5G 3,4–4,1 GHz (TDD) 3400–4100 ; 5G 4,5–4,9 GHz (TDD) 4500–4900 ; Wi-Fi 5 GHz bas 5150–5350 ; Wi-Fi 5 GHz haut 5470–5730 MHz.

**Plan « Voies montantes, Japon (14 fenêtres) »** : 700 MHz montant (B28) 715–755 ; 800 MHz montant (B18/B19) 815–855 ; 900 MHz montant (B8) 900–920 ; 1,5 GHz montant (B11/B21) 1427–1467 ; 1,7 GHz montant (B3) 1710–1790 ; 2 GHz montant (B1) 1920–1980 MHz.

## Chine continentale

Chine continentale seulement (Hong Kong, Macao et Taïwan ont d'autres plans). Pas de DECT à 1,9 GHz ; compteurs et objets connectés à 470–510 MHz ; pas de Wi-Fi à 5470–5725 MHz.

| Plage (MHz) | Bande | Ce qu'on y trouve |
| --- | --- | --- |
| 75,4–76 | Micros sans fil 75 MHz | — |
| 84–87 | Micros sans fil 84–87 MHz | — |
| 87–108 | Radio FM | aussi micros sans fil très faible puissance |
| 118–137 | Aéronautique VHF (AM) | — |
| 137–167 | VHF professionnelle | — |
| 156–162,05 | VHF marine | — |
| 189,9–223 | Micros sans fil 190–223 MHz | — |
| 314–316 | Télécommandes 315 MHz | clés de voiture, portails, alarmes |
| 401–423,5 | UHF professionnelle | — |
| 406,2125–407,7 | Talkies partagés 406–407 MHz | — |
| 409,75–409,9875 | Talkies publics 409 MHz | 20 canaux, équivalent du PMR446 |
| 430–432 | Télécommandes 430–432 MHz | — |
| 433,05–434,79 | Télécommandes 433 MHz | micros-émetteurs bon marché |
| 470–510 | Compteurs et micros 470–510 MHz | compteurs, LoRa, micros sans fil |
| 470–702 | Télévision UHF | aussi télécommandes et micros sans fil |
| 703–733 | 700 MHz montant (n28) | téléphones / modules cellulaires en émission |
| 758–788 | 700 MHz descendant (n28) | relais |
| 824–835 | 800 MHz montant (B5) | téléphones / modules cellulaires en émission |
| 840–845 | RFID 840 MHz (ancienne) | plus autorisée pour les nouveaux appareils depuis 2024 |
| 868–868,6 | Télécommandes 868 MHz | — |
| 869–880 | 800 MHz descendant (B5) | relais |
| 889–915 | 900 MHz montant (B8) | téléphones / modules cellulaires en émission |
| 920–925 | RFID 920 MHz | — |
| 934–960 | 900 MHz descendant (B8) | relais |
| 1164–1215 | GNSS L5 / E5 | — |
| 1559–1610 | GNSS L1 (GPS 1575,42 MHz) | réception seule : un traceur GPS émet ailleurs |
| 1710–1785 | 1,8 GHz montant (B3) | téléphones / modules cellulaires en émission |
| 1805–1880 | 1,8 GHz descendant (B3) | relais |
| 1885–1915 | 4G/5G 1,9 GHz (B39) | relais et terminaux dans la même bande ; pas de DECT ici |
| 1920–1965 | 2,1 GHz montant (B1) | téléphones / modules cellulaires en émission |
| 2010–2025 | 4G/5G 2 GHz (B34) | relais et terminaux dans la même bande |
| 2110–2155 | 2,1 GHz descendant (B1) | relais |
| 2300–2370 | 4G/5G 2,3 GHz (B40) | relais et terminaux dans la même bande, en intérieur |
| 2400–2483,5 | ISM 2,4 GHz (Wi-Fi, Bluetooth) | caméras et micros Wi-Fi, balises BLE |
| 2515–2675 | 4G/5G 2,6 GHz (B41/n41) | relais et terminaux dans la même bande |
| 3300–3600 | 5G 3,5 GHz (n78) | relais et terminaux dans la même bande |
| 4800–4960 | 5G 4,9 GHz (n79) | relais et terminaux dans la même bande |
| 5150–5350 | Wi-Fi 5 GHz (bas) | caméras Wi-Fi 5 GHz |
| 5725–5850 | Wi-Fi / ISM 5,8 GHz | Wi-Fi, vidéo, télépéage |

**Voies montantes** (seuls les téléphones et modules émettent) : 703–733, 824–835, 889–915, 1710–1785, 1920–1965 MHz.

**Plan « Base T6 adaptée, Chine continentale (28 fenêtres) »** : Micros et FM 84–124 ; VHF professionnelle 137–177 ; Micros 190–223 MHz 189–229 ; Télécommandes 315 MHz 305–325 ; UHF (talkies, 433) 400–440 ; Compteurs et micros 470–510 MHz 470–510 ; Micros 630–698 MHz 630–710 ; Télécommandes 868 MHz 860–880 ; 900 MHz montant et RFID 889–929 ; 1,8 GHz montant 1710–1790 ; 2,4 GHz 2400–2500 ; Vidéo 5,6–5,9 GHz 5600–5900 MHz.

**Plan « Complément 4G/5G et Wi-Fi 5 GHz, Chine continentale (12 fenêtres) »** : 700 MHz montant 703–743 ; 800 MHz montant 824–844 ; 2,1 GHz montant 1920–1980 ; 4G/5G 1,9–2,0 GHz (TDD) 1880–2025 ; 4G/5G 2,3 GHz (TDD) 2300–2370 ; 4G/5G 2,6 GHz (TDD) 2515–2675 ; 5G 3,5 GHz (TDD) 3300–3600 ; 5G 4,9 GHz (TDD) 4800–4960 ; Wi-Fi 5 GHz bas 5150–5350 MHz.

**Plan « Voies montantes, Chine continentale (12 fenêtres) »** : 700 MHz montant (n28) 703–743 ; 800 MHz montant (B5) 824–844 ; 900 MHz montant (B8) 889–929 ; 1,8 GHz montant (B3) 1710–1790 ; 2,1 GHz montant (B1) 1920–1980 MHz.

## Corée du Sud

Les téléphones sans fil sont à 1786,75–1791,95 MHz et non à 1,9 GHz ; les micros sans fil à 925–937,5 MHz. Les licences mobiles ont été réattribuées fin 2026 : les largeurs par opérateur peuvent changer.

| Plage (MHz) | Bande | Ce qu'on y trouve |
| --- | --- | --- |
| 88–108 | Radio FM | micros-émetteurs « classiques » souvent dans ou près de la bande |
| 118–137 | Aéronautique VHF (AM) | — |
| 144–146 | Radioamateurs 2 m | — |
| 156–162,05 | VHF marine | — |
| 173,02–174 | Données et micros 173 MHz | — |
| 174–216 | Télévision mobile et radio numérique (T-DMB) | — |
| 216–225 | Micros sans fil 216–225 MHz | plusieurs sous-bandes |
| 311–311,2 | Données faible puissance 311 MHz | — |
| 424,7–424,95 | Données faible puissance 424 MHz | télécommandes, capteurs |
| 430–440 | Radioamateurs 70 cm | — |
| 433,67–434,17 | Clés, pneus et RFID 433 MHz | micros-émetteurs importés |
| 447,26–447,99 | Alarmes et audio 447 MHz | alarmes puis voix et micros faible puissance |
| 448,73–449,27 | Talkies grand public 448–449 MHz | équivalent du PMR446 |
| 470–698 | Télévision UHF | — |
| 718–728 | Réseau de secours montant (B28) | téléphones / modules cellulaires en émission |
| 773–783 | Réseau de secours descendant (B28) | relais |
| 824–849 | 800 MHz montant (B5) | téléphones / modules cellulaires en émission |
| 869–894 | 800 MHz descendant (B5) | relais |
| 904–915 | 900 MHz montant (B8) | téléphones / modules cellulaires en émission |
| 917–923,5 | Objets connectés 920 MHz | LoRa, RFID |
| 925–937,5 | Micros sans fil 925–937 MHz | courants en salle de réunion |
| 949–960 | 900 MHz descendant (B8) | relais |
| 1164–1215 | GNSS L5 / E5 | — |
| 1559–1610 | GNSS L1 (GPS 1575,42 MHz) | réception seule : un traceur GPS émet ailleurs |
| 1710–1785 | 1,8 GHz montant (B3) | téléphones / modules cellulaires en émission |
| 1786,75–1791,95 | Téléphones sans fil 1,79 GHz | babyphones, micros ; pas de DECT à 1,9 GHz |
| 1805–1880 | 1,8 GHz descendant (B3) | relais |
| 1920–1980 | 2,1 GHz montant (B1) | téléphones / modules cellulaires en émission |
| 2110–2170 | 2,1 GHz descendant (B1) | relais |
| 2400–2483,5 | ISM 2,4 GHz (Wi-Fi, Bluetooth) | caméras et micros Wi-Fi, balises BLE |
| 2500–2570 | 2,6 GHz montant (B7) | téléphones / modules cellulaires en émission |
| 2620–2690 | 2,6 GHz descendant (B7) | relais |
| 3400–3700 | 5G 3,5 GHz (n78) | relais et terminaux dans la même bande |
| 5150–5350 | Wi-Fi 5 GHz (bas) | caméras Wi-Fi 5 GHz |
| 5470–5725 | Wi-Fi 5 GHz (haut) | caméras Wi-Fi 5 GHz |
| 5725–5850 | Wi-Fi / ISM 5,8 GHz | Wi-Fi, vidéo |
| 5925–7125 | Wi-Fi 6E / 7 | limite haute du HackRF : 6 GHz |

**Voies montantes** (seuls les téléphones et modules émettent) : 718–728, 824–849, 904–915, 1710–1785, 1920–1980, 2500–2570 MHz.

**Plan « Base T6 adaptée, Corée du Sud (22 fenêtres) »** : FM 88–108 ; VHF professionnelle et 173 MHz 138–178 ; Micros 216–225 MHz 210–230 ; Données 311 MHz 302–322 ; UHF (424, 433, 447, talkies) 420–460 ; 800 MHz montant 824–864 ; 900 MHz montant, 920 MHz et micros 904–944 ; 1,8 GHz montant et téléphones sans fil 1710–1810 ; 2,4 GHz 2400–2500 ; Vidéo 5,6–5,9 GHz 5600–5900 MHz.

**Plan « Complément 4G/5G et Wi-Fi 5 GHz, Corée du Sud (11 fenêtres) »** : Réseau de secours montant 713–733 ; 2,1 GHz montant 1920–1980 ; 2,6 GHz montant 2500–2580 ; 5G 3,5 GHz (TDD) 3400–3700 ; Wi-Fi 5 GHz bas 5150–5350 ; Wi-Fi 5 GHz haut 5470–5850 MHz.

**Plan « Voies montantes, Corée du Sud (15 fenêtres) »** : Réseau de secours montant (B28) 718–738 ; 800 MHz montant (B5) 824–864 ; 900 MHz montant (B8) 904–924 ; 1,8 GHz montant (B3) 1710–1790 ; 2,1 GHz montant (B1) 1920–1980 ; 2,6 GHz montant (B7) 2500–2580 MHz.

## Singapour

Plan proche de l'Europe, avec des objets connectés aussi à 920–925 MHz.

| Plage (MHz) | Bande | Ce qu'on y trouve |
| --- | --- | --- |
| 88–108 | Radio FM | aussi micros sans fil très faible puissance |
| 118–137 | Aéronautique VHF (AM) | — |
| 137–174 | VHF professionnelle | — |
| 156–162,05 | VHF marine | — |
| 169,4–175 | Micros et aides auditives 169–175 MHz | — |
| 174–230 | Radiodiffusion numérique VHF | — |
| 312–316 | Télécommandes 315 MHz | clés de voiture, portails, alarmes |
| 400–450 | UHF professionnelle | — |
| 433,05–434,79 | Télécommandes 433 MHz | micros-émetteurs bon marché |
| 444,4–444,8 | Faible puissance 444 MHz | — |
| 470–694 | Télévision UHF | aussi micros sans fil |
| 703–748 | 700 MHz montant (B28) | téléphones / modules cellulaires en émission |
| 758–803 | 700 MHz descendant (B28) | relais |
| 866–869 | Objets connectés 868 MHz | LoRa, RFID, alarmes |
| 880–915 | 900 MHz montant (B8) | téléphones / modules cellulaires en émission |
| 920–925 | Objets connectés 920 MHz | LoRa, RFID |
| 925–960 | 900 MHz descendant (B8) | relais |
| 1164–1215 | GNSS L5 / E5 | — |
| 1559–1610 | GNSS L1 (GPS 1575,42 MHz) | réception seule : un traceur GPS émet ailleurs |
| 1710–1785 | 1,8 GHz montant (B3) | téléphones / modules cellulaires en émission |
| 1805–1880 | 1,8 GHz descendant (B3) | relais |
| 1880–1900 | DECT | téléphones sans fil, babyphones, micros DECT |
| 1920–1980 | 2,1 GHz montant (B1) | téléphones / modules cellulaires en émission |
| 2110–2170 | 2,1 GHz descendant (B1) | relais |
| 2300–2340 | 4G/5G 2,3 GHz (B40) | relais et terminaux dans la même bande |
| 2400–2483,5 | ISM 2,4 GHz (Wi-Fi, Bluetooth) | caméras et micros Wi-Fi, balises BLE |
| 2500–2570 | 2,6 GHz montant (B7) | téléphones / modules cellulaires en émission |
| 2570–2615 | 4G/5G 2,6 GHz TDD (B38) | relais et terminaux dans la même bande |
| 2620–2690 | 2,6 GHz descendant (B7) | relais |
| 3450–3650 | 5G 3,5 GHz (n78) | relais et terminaux dans la même bande |
| 5150–5350 | Wi-Fi 5 GHz (bas) | caméras Wi-Fi 5 GHz |
| 5470–5725 | Wi-Fi 5 GHz (haut) | caméras Wi-Fi 5 GHz |
| 5725–5850 | Wi-Fi / ISM 5,8 GHz | Wi-Fi, vidéo |

**Voies montantes** (seuls les téléphones et modules émettent) : 703–748, 880–915, 1710–1785, 1920–1980, 2500–2570 MHz.

**Plan « Base T6 adaptée, Singapour (23 fenêtres) »** : FM 88–108 ; VHF professionnelle et micros 137–177 ; Micros 180–200 MHz 180–200 ; Télécommandes 315 MHz 305–325 ; UHF (433, 444) 400–460 ; Objets 868 MHz 860–880 ; 900 MHz montant et objets 920 880–940 ; 1,8 GHz montant 1710–1790 ; DECT 1880–1900 ; 2,4 GHz 2400–2500 ; Vidéo 5,6–5,9 GHz 5600–5900 MHz.

**Plan « Complément 4G/5G et Wi-Fi 5 GHz, Singapour (15 fenêtres) »** : 700 MHz montant 703–763 ; 2,1 GHz montant 1920–1980 ; 4G/5G 2,3 GHz (TDD) 2300–2340 ; 2,6 GHz montant 2500–2580 ; 4G/5G 2,6 GHz (TDD) 2570–2615 ; 5G 3,5 GHz (TDD) 3450–3650 ; Wi-Fi 5 GHz bas 5150–5350 ; Wi-Fi 5 GHz haut 5470–5850 MHz.

**Plan « Voies montantes, Singapour (16 fenêtres) »** : 700 MHz montant (B28) 703–763 ; 900 MHz montant (B8) 880–920 ; 1,8 GHz montant (B3) 1710–1790 ; 2,1 GHz montant (B1) 1920–1980 ; 2,6 GHz montant (B7) 2500–2580 MHz.

## Sources

Consultées en décembre 2026.

**Europe (CEPT)**

- ERC/REC 70-03, appareils à courte portée, édition de février 2025 : <https://docdb.cept.org/download/4635>
- Bandes mobiles : bandes 3GPP B1, B3, B7, B8, B20, B28 (celles du plan français).

**États-Unis**

- 47 CFR 27.5, bandes 600, 700, AWS, WCS, 2,5, 3,45 et 3,7 GHz :
  <https://www.ecfr.gov/current/title-47/chapter-I/subchapter-B/part-27/subpart-A/section-27.5>
- 47 CFR 90.531, sécurité publique 700 MHz : <https://www.law.cornell.edu/cfr/text/47/90.531>
- FCC, service cellulaire 824–849 / 869–894 MHz :
  <https://www.fcc.gov/wireless/bureau-divisions/mobility-division/cellular-service>
- FCC, micros sans fil : <https://www.fcc.gov/sites/default/files/operation_of_wireless_microphones.pdf>
- FCC, talkies FRS : <https://www.fcc.gov/general/family-radio-service-frs>
- 47 CFR 15.231 (télécommandes) et 15.407 (Wi-Fi 5 et 6 GHz) :
  <https://www.law.cornell.edu/cfr/text/47/15.231>, <https://www.law.cornell.edu/cfr/text/47/15.407>
- Bloc H, 1915–1920 MHz réservé aux mobiles :
  <https://www.govinfo.gov/content/pkg/FR-2013-08-16/html/2013-19779.htm>
- UIT-R SM.2153-10 (juin 2026), règles FCC partie 15 et règles chinoises :
  <https://www.itu.int/dms_pub/itu-r/opb/rep/R-REP-SM.2153-10-2026-PDF-E.pdf>
- Sens montant / descendant des bandes : 3GPP TS 38.101-1, tableau 5.2-1 :
  <https://itecspec.com/spec/3gpp-38-101-1-5-2-operating-bands>

**Japon**

- Ministère des Affaires intérieures et des Communications (MIC), blocs par opérateur :
  <https://www.soumu.go.jp/main_content/000720962.pdf>
- MIC, attribution 700 MHz à Rakuten (octobre 2023) : <https://www.soumu.go.jp/menu_news/s-news/01kiban14_02000621.html>
- MIC, appareils faible puissance, micros et téléphones sans fil : <https://www.soumu.go.jp/main_content/000959596.pdf>
- Bandes 315 et 920 MHz (ARIB STD-T93, T108) : <https://www.cdt21.com/japan2/>
- Ouverture de 433,05–434,79 MHz le 24 juillet 2026 :
  <https://www.gmalabs.com/post/japan-433-mhz-tpms-keyless-entry-band-expansion-mic-2026>

**Chine continentale**

- Appareils faible puissance : UIT-R SM.2153-10, ci-dessus.
- Talkies, avis n° 1 de 2025 :
  <https://www.beijing.gov.cn/zhengce/zhengcefagui/qtwj/202505/W020250508533710250422.pdf>
- Wi-Fi, avis MIIT n° 129 de 2021 :
  <https://incompliancemag.com/chinas-latest-regulation-on-2-4-ghz-and-5-ghz-equipment/>
- RFID, avis MIIT n° 76 de 2024 :
  <https://www.tuvsud.com/en/knowledge-hub/technical-updates/consumer-products-and-retail-essentials/china-announcement-no-76-2024-of-radio-management-regulations-for-900-mhz-frequency>
- Blocs mobiles par opérateur : **compilation non officielle** citant le MIIT :
  <https://gitcode.csdn.net/6aa0d6a91a35784c842059cf.html>

**Corée du Sud**

- Appareils utilisables sans déclaration : <https://www.law.go.kr/LSW/flDownload.do?flSeq=161548805>
- Blocs mobiles par opérateur : **compilation du forum IAFI** pour l'Asie-Pacifique :
  <https://iafi.in/system/static/uploads/pdf/IAFI-OPERATOR-FREQ-AWG-33.pdf>
- Réseau de secours 718–728 / 773–783 MHz : <https://arxiv.org/html/1809.09617v1>
- Talkies : notice Motorola T82 coréenne :
  <https://aem-cloud-prod-cdn.motorolasolutions.com/content/dam/msi/docs/ko_kr/T82_T82_Extreme_manuals.pdf>

**Singapour**

- IMDA, spécification des appareils à courte portée (édition de 2013) :
  <https://imda.gov.sg/-/media/imda/files/regulation-licensing-and-consultations/ict-standards/telecommunication-standards/radio-comms/tssrd.pdf>
- IMDA, manuel de gestion du spectre (juin 2022) :
  <https://www.imda.gov.sg/assets/8a86155c-71af-42fe-93cf-95adf12a90c7.pdf>
- Décision de 2016 (700, 900, 2300 et 2500 MHz) :
  <https://www.imda.gov.sg/-/media/imda/files/inner/pcdg/consultations/20150707_secondpublicconsultation/decision.pdf>
- Décision 5G, bande 3450–3650 MHz :
  <https://www.imda.gov.sg/-/media/imda/files/regulation-licensing-and-consultations/consultations/consultation-papers/second-public-consultation-on-5g-mobile-services-and-networks/5g-second-consultation-decision.pdf>
- 1800, 2100 et 2600 MHz : compilation IAFI, ci-dessus.

## Points non confirmés par un texte officiel

- **États-Unis :** les limites exactes des bandes professionnelles VHF et UHF (150–174, 450–470, 806–817 /
  851–862 MHz) et de la radio FM sont les valeurs usuelles, non relues dans le règlement. 315 MHz est un
  usage courant, pas une bande réservée. Le sens d'émission de 1995–2020 MHz reste à vérifier.
- **Chine :** les blocs mobiles viennent d'une compilation, qui se contredit pour China Telecom à
  3,4–3,6 GHz ; la limite haute de la télévision (702 MHz) est la valeur usuelle.
- **Corée du Sud :** radio FM et T-DMB aux valeurs usuelles. Les licences mobiles de la compilation
  arrivaient à échéance en 2026 et ont été réattribuées depuis.
- **Japon :** la limite basse de 715 MHz est déduite du bloc de relais 770–773 MHz de Rakuten. Les
  bandes de radio professionnelle ne sont pas listées, et 4900–5000 MHz non plus.
- **Singapour :** le texte sur les appareils à courte portée date de 2013. Le Wi-Fi 6 GHz n'est pas listé.
- **Tous pays :** les plans n'ont pas été essayés sur place avec le HackRF.
- **Pays absents :** Inde, Hong Kong, Taïwan, Thaïlande, Émirats, Canada, etc. Ne prenez pas le plan
  d'un pays voisin pour eux.
