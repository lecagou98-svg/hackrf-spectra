"""Plans de bandes hors de France (données seulement ; logique dans ``regions.py``).

Relevé de décembre 2026. INDICATIF : à vérifier auprès du régulateur du pays avant de citer une
attribution dans un rapport. Sources, dates et points non confirmés : docs/regions.md.
"""

from __future__ import annotations

from dataclasses import replace

from .bandplan import FRENCH_BANDS, Band, Preset
from .signatures import SIGNATURES, Signature
from .uplink import UplinkBand

DAB = Band(174.0, 240.0, "DAB+ (bande III)", "radio numérique, multiplex de 1,5 MHz")

FRENCH_AMBIENT = (
    "Radio FM", "DAB+ (bande III)", "TNT", "LTE 700 descendant (B28)", "LTE 800 descendant (B20)",
    "GSM 900 descendant", "DCS 1800 / LTE 1800 descendant", "DECT", "UMTS / LTE 2100 descendant",
    "ISM 2,4 GHz (Wi-Fi, Bluetooth)", "LTE 2600 descendant (B7)", "5G 3,5 GHz (n78)", "Wi-Fi 5 GHz (bas)",
    "Wi-Fi 5 GHz (haut)")

_PHONE = "téléphones / modules cellulaires en émission"
_RELAY = "relais"
_TDD = "relais et terminaux dans la même bande"

# Bandes identiques partout (attributions mondiales du Règlement des radiocommunications).
_WORLD = (
    Band(118.0, 137.0, "Aéronautique VHF (AM)"),
    Band(156.0, 162.05, "VHF marine"),
    Band(1164.0, 1215.0, "GNSS L5 / E5"),
    Band(1559.0, 1610.0, "GNSS L1 (GPS 1575,42 MHz)", "réception seule : un traceur GPS émet ailleurs"),
    Band(2400.0, 2483.5, "ISM 2,4 GHz (Wi-Fi, Bluetooth)", "caméras et micros Wi-Fi, balises BLE"),
)

_COMMON_PRESETS = (
    Preset("Vue d'ensemble 1–6000 MHz", 1, 6000, 1_000_000),
    Preset("600 MHz – 4,2 GHz (mobiles, 2,4 GHz)", 600, 4200, 250_000),
    Preset("Sub-GHz 30–1000 MHz", 30, 1000, 100_000),
    Preset("2,4 GHz (2400–2500)", 2400, 2500, 100_000),
    Preset("5 GHz Wi-Fi et vidéo (5150–5900)", 5150, 5900, 500_000),
)


# -- signatures ------------------------------------------------------------------------------------
_BY_KEY = {s.key: s for s in SIGNATURES}
_ISM = "UIT, Règlement des radiocommunications (bandes ISM)"


def _sig(key: str, source: str, *ranges: tuple[float, float], **changes) -> Signature:
    """Signature française du même nom, avec les plages et la source de la région."""
    base = _BY_KEY[key]
    return replace(base, ranges_mhz=tuple(ranges) or base.ranges_mhz, source=source, **changes)


def _common_signatures(regulator: str, fm: tuple[float, float], wifi5: tuple[tuple[float, float], ...],
                       video58: tuple[float, float], up: tuple[UplinkBand, ...],
                       down: tuple[tuple[float, float], ...], tdd: tuple[tuple[float, float], ...],
                       ) -> tuple[Signature, ...]:
    mobile = f"{regulator}, 3GPP TS 36.101 / 38.101"
    return (
        _sig("cibi-40", _ISM),
        _sig("fm", f"{regulator}, radiodiffusion FM", fm,
             vigilance="Une station FM et un micro-émetteur FM se ressemblent : comparer aux stations locales et "
                       "chercher un niveau anormalement fort dans la pièce."),
        _sig("lte-up", mobile, *((b.low_mhz, b.high_mhz) for b in up),
             name="Téléphone ou module cellulaire en émission (voie montante)"),
        _sig("lte-down", mobile, *down, name="Relais cellulaire (voie descendante)"),
        _sig("nr-35", mobile, *tdd, name="4G/5G en TDD (relais ou terminal)", width_khz=(5000, 100000)),
        _sig("bluetooth", f"{regulator}, Bluetooth Core"),
        _sig("ism-24-continu", _ISM),
        _sig("wifi-24", f"{regulator}, IEEE 802.11"),
        _sig("video-24", _ISM),
        _sig("wifi-5", f"{regulator}, IEEE 802.11", *wifi5),
        _sig("video-58", _ISM, video58),
    )


def _remote(source: str, name: str, *ranges: tuple[float, float]) -> tuple[Signature, Signature]:
    """Télécommandes et capteurs : salves normales, porteuse continue suspecte."""
    return (
        _sig("ism-433", source, *ranges, name=f"Télécommande ou capteur {name}",
             vigilance="Télécommandes, capteurs, alarmes. Une émission CONTINUE ici évoque un micro-émetteur."),
        _sig("ism-433-continu", source, *ranges, name=f"Émetteur continu {name} (micro-émetteur possible)",
             vigilance="Télécommandes et capteurs émettent par salves : une porteuse continue est à localiser."),
    )


def _objects(source: str, name: str, *ranges: tuple[float, float]) -> Signature:
    return _sig("srd-868", source, *ranges, name=name,
                vigilance="Capteurs, compteurs, lecteurs RFID, alarmes. Un traceur peut aussi utiliser LoRa ici.",
                width_khz=(0.1, 500))


def _mics(source: str, *ranges: tuple[float, float]) -> Signature:
    return _sig("pmse-uhf", source, *ranges, name="Micro sans fil ou retour audio",
                vigilance="Un émetteur étroit et continu dans une salle de réunion doit correspondre à un "
                          "équipement identifié.")


def _talkie(source: str, name: str, *ranges: tuple[float, float]) -> Signature:
    return _sig("pmr446", source, *ranges, name=name,
                vigilance="Talkies grand public ; aussi utilisable par des babyphones et des micros d'écoute.")


def _tv(source: str, name: str, width_khz: tuple[float, float], *ranges: tuple[float, float]) -> Signature:
    return _sig("tnt", source, *ranges, name=name, width_khz=width_khz)


def _cordless(source: str, name: str, *ranges: tuple[float, float]) -> Signature:
    return _sig("dect", source, *ranges, name=name, width_khz=(200, 2000),
                vigilance="Base et combinés de téléphone sans fil, babyphones, micros : identifier la base.")


def _gsm(source: str, up: tuple[tuple[float, float], ...], down: tuple[tuple[float, float], ...],
         ) -> tuple[Signature, Signature]:
    return _sig("gsm-up", source, *up), _sig("gsm-down", source, *down)


# -- Europe (CEPT), hors particularités nationales ---------------------------------------------------
_CEPT = "CEPT ERC/REC 70-03 (février 2025)"
_EU_UP = (
    UplinkBand(703.0, 733.0, "700 MHz montant (B28)", "4G/5G"),
    UplinkBand(832.0, 862.0, "800 MHz montant (B20)", "4G/5G"),
    UplinkBand(876.0, 880.0, "GSM-R montant (ferroviaire)", "GSM-R"),
    UplinkBand(880.0, 915.0, "900 MHz montant (B8)", "2G/3G/4G/5G"),
    UplinkBand(1710.0, 1785.0, "1800 MHz montant (B3)", "2G/4G/5G"),
    UplinkBand(1920.0, 1980.0, "2,1 GHz montant (B1)", "3G/4G/5G"),
    UplinkBand(2500.0, 2570.0, "2,6 GHz montant (B7)", "4G/5G"),
)
_EU_RENAMED = {
    "Réseaux radio sécurité (TETRA / INPT)": "Réseaux radio sécurité (TETRA)",
    "TNT": "Télévision numérique (TNT)",
}
_EUROPE = dict(
    key="EU", name="Europe (CEPT)", group="Europe",
    bands=tuple(replace(b, name=_EU_RENAMED.get(b.name, b.name)) for b in FRENCH_BANDS) + (
        DAB,
        Band(169.4, 169.8125, "SRD 169 MHz", "compteurs, aides auditives, traceurs selon le pays"),
        Band(862.0, 863.0, "SRD 862 MHz", "objets connectés, selon le pays"),
        Band(870.0, 874.4, "SRD 870 MHz", "objets connectés, selon le pays"),
        Band(915.0, 919.4, "SRD / RFID 915 MHz", "lecteurs RFID et objets connectés, selon le pays"),
        Band(2570.0, 2620.0, "LTE 2600 TDD (B38)", _TDD + ", selon le pays"),
        Band(2300.0, 2400.0, "LTE 2300 TDD (B40)", _TDD + ", selon le pays"),
    ),
    uplinks=_EU_UP,
    signatures=_common_signatures(
        "CEPT", (87.5, 108.0), ((5150.0, 5350.0), (5470.0, 5725.0)), (5725.0, 5875.0), _EU_UP,
        ((758.0, 788.0), (791.0, 821.0), (925.0, 960.0), (1805.0, 1880.0), (2110.0, 2170.0), (2620.0, 2690.0)),
        ((2300.0, 2400.0), (2570.0, 2620.0), (3400.0, 3800.0)))
    + _gsm("3GPP TS 45.005", ((880.0, 915.0), (1710.0, 1785.0)), ((925.0, 960.0), (1805.0, 1880.0)))
    + (_BY_KEY["dab"], _sig("pmse-vhf", _CEPT, (174.0, 216.0)), _BY_KEY["pmr446"], _BY_KEY["dect"],
       _sig("tetra", "ETSI EN 300 392", name="Radio professionnelle TETRA"),
       _sig("telereleve-169", _CEPT, (169.4, 169.8125), name="Objet connecté 169 MHz (compteur, aide auditive)",
            vigilance="Usages variables selon le pays ; un émetteur continu ici est à identifier."),
       _sig("ism-433", _CEPT), _sig("ism-433-continu", _CEPT), _sig("audio-863", _CEPT),
       _tv("CEPT", "Télévision numérique (canal de 8 MHz)", (6000, 8500), (470.0, 694.0)),
       _mics(_CEPT, (470.0, 694.0), (823.0, 832.0), (1785.0, 1805.0)),
       _objects(_CEPT, "Objet connecté 868 / 915 MHz (LoRa, Sigfox, RFID, alarme)", (862.0, 874.4), (915.0, 919.4)),
       _sig("wifi-6e", "CEPT, IEEE 802.11")),
    ambient=("Radio FM", "DAB+ (bande III)", "Télévision numérique (TNT)", "LTE 700 descendant (B28)",
             "LTE 800 descendant (B20)", "GSM 900 descendant", "DCS 1800 / LTE 1800 descendant", "DECT",
             "UMTS / LTE 2100 descendant", "ISM 2,4 GHz (Wi-Fi, Bluetooth)", "LTE 2600 descendant (B7)",
             "5G 3,5 GHz (n78)", "Wi-Fi 5 GHz (bas)", "Wi-Fi 5 GHz (haut)"),
    presets=_COMMON_PRESETS + (
        Preset("Radio FM 88–108 MHz", 88, 108, 25_000),
        Preset("UHF 380–470 MHz (TETRA, 433, PMR446)", 380, 470, 25_000),
        Preset("SRD 862–920 MHz", 862, 920, 25_000),
        Preset("DECT (1880–1900)", 1880, 1900, 50_000),
    ),
    note="Tronc commun CEPT : chaque pays garde ses exceptions (870 et 915 MHz, 2,3 GHz, 2,6 GHz TDD, dates "
         "d'arrêt de la 2G et de la 3G).",
    base_plan=(
        ("FM", 88, 108, 1), ("VHF professionnelle", 138, 174, 2), ("UHF (TETRA, PMR446, 433)", 380, 470, 5),
        ("SRD 862–874 MHz", 862, 874.4, 1), ("900 MHz montant et SRD 915", 876, 919.4, 3),
        ("1800 MHz montant", 1710, 1785, 4), ("DECT", 1880, 1900, 1), ("2,4 GHz", 2400, 2483.5, 5),
        ("Vidéo 5,6–5,9 GHz", 5600, 5900, None)),
    complement=(
        ("700 MHz montant", 703, 733, 2), ("800 MHz montant", 832, 862, 2), ("2,1 GHz montant", 1920, 1980, 3),
        ("2,3 GHz (TDD, selon le pays)", 2300, 2400, None), ("2,6 GHz montant", 2500, 2570, 4),
        ("2,6 GHz TDD (selon le pays)", 2570, 2620, None), ("5G 3,5 GHz (TDD)", 3400, 3800, None),
        ("Wi-Fi 5 GHz bas", 5150, 5350, None), ("Wi-Fi 5 GHz haut", 5470, 5730, None)),
)

# -- États-Unis --------------------------------------------------------------------------------------
_FCC = "FCC, 47 CFR"
_US_UP = (
    UplinkBand(663.0, 698.0, "600 MHz montant (B71)", "4G/5G"),
    UplinkBand(698.0, 716.0, "700 MHz bas montant (B12/B17)", "4G/5G"),
    UplinkBand(776.0, 787.0, "700 MHz haut montant (B13)", "4G/5G"),
    UplinkBand(788.0, 798.0, "FirstNet montant (B14)", "4G/5G"),
    UplinkBand(817.0, 824.0, "800 MHz étendu montant (B26)", "4G/5G"),
    UplinkBand(824.0, 849.0, "Cellular 850 montant (B5)", "4G/5G"),
    UplinkBand(897.5, 900.5, "900 MHz privé montant", "4G privée"),
    UplinkBand(1695.0, 1710.0, "AWS-3 montant (B70)", "4G/5G"),
    UplinkBand(1710.0, 1780.0, "AWS montant (B4/B66)", "4G/5G"),
    UplinkBand(1850.0, 1920.0, "PCS 1900 montant (B2/B25, bloc H)", "2G/4G/5G"),
    UplinkBand(2305.0, 2315.0, "WCS 2,3 GHz montant (B30)", "4G"),
)
_US = dict(
    key="US", name="États-Unis", group="Amérique du Nord",
    bands=_WORLD + (
        Band(54.0, 72.0, "TV VHF basse (canaux 2–4)"),
        Band(76.0, 88.0, "TV VHF basse (canaux 5–6)"),
        Band(88.0, 108.0, "Radio FM", "micros-émetteurs « classiques » souvent dans ou près de la bande"),
        Band(144.0, 148.0, "Radioamateurs 2 m"),
        Band(150.0, 174.0, "VHF professionnelle", "liaisons professionnelles, micros VHF"),
        Band(151.82, 154.6, "MURS (talkies sans licence)", "5 canaux : 151,82 / 151,88 / 151,94 / 154,57 / 154,60"),
        Band(174.0, 216.0, "TV VHF haute (canaux 7–13)", "aussi micros sans fil"),
        Band(314.0, 316.0, "Télécommandes 315 MHz", "clés de voiture, portails, alarmes ; usage courant"),
        Band(420.0, 450.0, "Radioamateurs 70 cm"),
        Band(433.05, 434.79, "Télécommandes 433 MHz", "capteurs et télécommandes, micros-émetteurs importés"),
        Band(450.0, 470.0, "UHF professionnelle"),
        Band(462.55, 462.725, "FRS / GMRS (talkies)", "talkies-walkies grand public"),
        Band(467.55, 467.725, "FRS / GMRS (talkies, 467 MHz)", "talkies-walkies grand public"),
        Band(470.0, 608.0, "Télévision UHF (canaux 14–36)", "aussi micros sans fil"),
        Band(617.0, 652.0, "600 MHz descendant (B71)", _RELAY),
        Band(652.0, 663.0, "Micros sans fil 653–663 MHz", "écart duplex de la bande 600"),
        Band(663.0, 698.0, "600 MHz montant (B71)", _PHONE),
        Band(698.0, 716.0, "700 MHz bas montant (B12/B17)", _PHONE),
        Band(716.0, 746.0, "700 MHz bas descendant (B12/B17/B29)", _RELAY),
        Band(746.0, 757.0, "700 MHz haut descendant (B13)", _RELAY),
        Band(758.0, 768.0, "FirstNet descendant (B14)", _RELAY),
        Band(769.0, 775.0, "Sécurité publique 700 (relais)"),
        Band(776.0, 787.0, "700 MHz haut montant (B13)", _PHONE),
        Band(788.0, 798.0, "FirstNet montant (B14)", _PHONE),
        Band(799.0, 805.0, "Sécurité publique 700 (portatifs)"),
        Band(806.0, 817.0, "Radio professionnelle 800 (portatifs)"),
        Band(817.0, 824.0, "800 MHz étendu montant (B26)", _PHONE),
        Band(824.0, 849.0, "Cellular 850 montant (B5)", _PHONE),
        Band(851.0, 862.0, "Radio professionnelle 800 (relais)"),
        Band(862.0, 869.0, "800 MHz étendu descendant (B26)", _RELAY),
        Band(869.0, 894.0, "Cellular 850 descendant (B5)", _RELAY),
        Band(897.5, 900.5, "900 MHz privé montant", _PHONE),
        Band(902.0, 928.0, "ISM 915 MHz", "LoRa, compteurs, domotique, téléphones sans fil, micros"),
        Band(936.5, 939.5, "900 MHz privé descendant", _RELAY),
        Band(1435.0, 1525.0, "Micros sans fil 1,4 GHz (licence)"),
        Band(1695.0, 1710.0, "AWS-3 montant (B70)", _PHONE),
        Band(1710.0, 1780.0, "AWS montant (B4/B66)", _PHONE),
        Band(1850.0, 1920.0, "PCS 1900 montant (B2/B25, bloc H)", _PHONE),
        Band(1920.0, 1930.0, "DECT américain (UPCS)", "téléphones sans fil, babyphones, micros DECT"),
        Band(1930.0, 1995.0, "PCS 1900 descendant (B2/B25)", _RELAY),
        Band(1995.0, 2020.0, "Bloc H et AWS-4", "sens d'émission à vérifier : bande en cours de réorganisation"),
        Band(2110.0, 2200.0, "AWS descendant (B4/B66)", _RELAY),
        Band(2305.0, 2315.0, "WCS 2,3 GHz montant (B30)", _PHONE),
        Band(2350.0, 2360.0, "WCS 2,3 GHz descendant (B30)", _RELAY),
        Band(2496.0, 2690.0, "4G/5G 2,5 GHz (B41/n41)", _TDD),
        Band(3450.0, 3550.0, "5G 3,45 GHz", _TDD),
        Band(3550.0, 3700.0, "CBRS 3,5 GHz (B48)", _TDD + " ; réseaux privés d'entreprise"),
        Band(3700.0, 3980.0, "5G bande C (n77)", _TDD),
        Band(3980.0, 4140.0, "Bande C haute", "prévue pour la 5G, attribution par enchères à venir"),
        Band(5150.0, 5350.0, "Wi-Fi 5 GHz (bas)", "caméras Wi-Fi 5 GHz"),
        Band(5470.0, 5725.0, "Wi-Fi 5 GHz (haut)", "caméras Wi-Fi 5 GHz"),
        Band(5725.0, 5895.0, "Wi-Fi / ISM 5,8 GHz", "Wi-Fi, émetteurs vidéo analogiques, FPV"),
        Band(5925.0, 7125.0, "Wi-Fi 6E / 7", "limite haute du HackRF : 6 GHz"),
    ),
    uplinks=_US_UP,
    signatures=_common_signatures(
        "FCC", (88.0, 108.0), ((5150.0, 5350.0), (5470.0, 5895.0)), (5650.0, 5925.0), _US_UP,
        ((617.0, 652.0), (716.0, 757.0), (758.0, 768.0), (862.0, 894.0), (936.5, 939.5), (1930.0, 1995.0),
         (2110.0, 2200.0), (2350.0, 2360.0)),
        ((2496.0, 2690.0), (3450.0, 3980.0)))
    + _remote(f"{_FCC} 15.231", "315 / 433 MHz", (314.0, 316.0), (433.05, 434.79))
    + (_objects(f"{_FCC} 15.247 et 15.249", "Objet connecté 915 MHz (LoRa, compteur, domotique)", (902.0, 928.0)),
       _mics(f"{_FCC} 15.236, FCC « Operation of wireless microphones »", (174.0, 216.0), (470.0, 608.0),
             (614.0, 616.0), (653.0, 663.0), (902.0, 928.0), (1435.0, 1525.0)),
       _talkie(f"{_FCC} partie 95", "Talkie-walkie FRS / GMRS / MURS", (151.82, 154.6), (462.55, 462.725),
               (467.55, 467.725)),
       _tv("FCC", "Télévision numérique (canal de 6 MHz)", (4500, 6500), (54.0, 72.0), (76.0, 88.0), (174.0, 216.0),
           (470.0, 608.0)),
       _cordless(f"{_FCC} 15.319", "DECT américain (téléphone sans fil, babyphone, micro)", (1920.0, 1930.0)),
       _sig("wifi-6e", f"{_FCC} 15.407", (5925.0, 6000.0))),
    ambient=("Radio FM", "TV VHF haute (canaux 7–13)", "Télévision UHF (canaux 14–36)", "600 MHz descendant (B71)",
             "700 MHz bas descendant (B12/B17/B29)", "700 MHz haut descendant (B13)", "Cellular 850 descendant (B5)",
             "PCS 1900 descendant (B2/B25)", "AWS descendant (B4/B66)", "ISM 2,4 GHz (Wi-Fi, Bluetooth)",
             "4G/5G 2,5 GHz (B41/n41)", "5G bande C (n77)", "Wi-Fi 5 GHz (bas)"),
    presets=_COMMON_PRESETS + (
        Preset("Radio FM 88–108 MHz", 88, 108, 25_000),
        Preset("VHF professionnelle et MURS (150–174)", 150, 174, 25_000),
        Preset("Télécommandes 315 MHz (305–325)", 305, 325, 25_000),
        Preset("UHF 420–470 MHz (433, FRS/GMRS)", 420, 470, 25_000),
        Preset("ISM 915 MHz (902–928)", 902, 928, 25_000),
        Preset("Cellular 850 montant (817–849)", 817, 849, 100_000),
        Preset("AWS et PCS montants (1695–1930)", 1695, 1930, 100_000),
        Preset("DECT américain (1920–1930)", 1920, 1940, 50_000),
    ),
    note="Le DECT est à 1920–1930 MHz et les objets connectés à 902–928 MHz : 868 et 1880–1900 MHz n'y ont pas le "
         "sens européen. La bande 1995–2020 MHz est en cours de réorganisation.",
    base_plan=(
        ("FM", 88, 108, 1), ("VHF professionnelle et MURS", 150, 174, 2), ("Télécommandes 315 MHz", 305, 325, 1),
        ("UHF (433, FRS/GMRS)", 420, 470, 3), ("Cellular 850 montant", 817, 849, 2), ("ISM 915 MHz", 897, 928, 2),
        ("PCS 1900 montant et DECT américain", 1850, 1930, 4), ("2,4 GHz", 2400, 2483.5, 5),
        ("Vidéo 5,6–5,9 GHz", 5600, 5900, None)),
    complement=(
        ("600 et 700 MHz montants", 663, 716, 3), ("700 MHz haut et FirstNet montants", 776, 798, 2),
        ("AWS montant", 1695, 1780, 5), ("WCS 2,3 GHz montant", 2300, 2320, 1),
        ("4G/5G 2,5 GHz (TDD)", 2496, 2690, None), ("5G 3,45–3,98 GHz (TDD)", 3450, 3980, None),
        ("Wi-Fi 5 GHz bas", 5150, 5350, None), ("Wi-Fi 5 GHz haut", 5470, 5895, None)),
)

# -- Japon -------------------------------------------------------------------------------------------
_MIC = "MIC (Japon)"
_JP_UP = (
    UplinkBand(715.0, 748.0, "700 MHz montant (B28)", "4G/5G"),
    UplinkBand(815.0, 845.0, "800 MHz montant (B18/B19)", "4G/5G"),
    UplinkBand(900.0, 915.0, "900 MHz montant (B8)", "4G/5G"),
    UplinkBand(1427.9, 1462.9, "1,5 GHz montant (B11/B21)", "4G"),
    UplinkBand(1710.0, 1785.0, "1,7 GHz montant (B3)", "4G/5G"),
    UplinkBand(1920.0, 1980.0, "2 GHz montant (B1)", "4G/5G"),
)
_JP = dict(
    key="JP", name="Japon", group="Asie",
    bands=_WORLD + (
        Band(76.0, 95.0, "Radio FM", "bande japonaise : s'arrête à 95 MHz"),
        Band(144.0, 146.0, "Radioamateurs 2 m"),
        Band(169.4125, 169.7875, "Micros d'aide auditive 169 MHz"),
        Band(253.8, 255.0, "Téléphones sans fil analogiques (combiné ou base, 254 MHz)"),
        Band(312.0, 315.25, "Télécommandes 315 MHz", "clés de voiture, capteurs de pneus"),
        Band(322.0, 322.4, "Micros sans fil 322 MHz"),
        Band(380.2, 381.3, "Téléphones sans fil analogiques (combiné ou base, 381 MHz)"),
        Band(413.7, 414.15, "Radio faible puissance 414 MHz", "talkies 1 mW"),
        Band(421.5, 422.3, "Talkies faible puissance 422 MHz", "talkies sans licence"),
        Band(426.0, 426.15, "Télémesure 426 MHz"),
        Band(429.17, 429.93, "Télémesure 429 MHz", "télécommandes industrielles"),
        Band(430.0, 440.0, "Radioamateurs 70 cm"),
        Band(433.05, 434.79, "Clés et pneus 433 MHz", "autorisé dans cette largeur depuis juillet 2026"),
        Band(440.0, 440.4, "Talkies faible puissance 440 MHz", "talkies sans licence"),
        Band(470.0, 710.0, "Télévision UHF (canaux 13–52)", "aussi micros sans fil sous licence"),
        Band(715.0, 748.0, "700 MHz montant (B28)", _PHONE),
        Band(770.0, 803.0, "700 MHz descendant (B28)", _RELAY),
        Band(806.0, 810.0, "Micros sans fil 806–810 MHz", "micros sans licence, courants en salle de réunion"),
        Band(815.0, 845.0, "800 MHz montant (B18/B19)", _PHONE),
        Band(860.0, 890.0, "800 MHz descendant (B18/B19)", _RELAY),
        Band(900.0, 915.0, "900 MHz montant (B8)", _PHONE),
        Band(915.9, 929.7, "Objets connectés 920 MHz", "LoRa, RFID, compteurs, domotique"),
        Band(945.0, 960.0, "900 MHz descendant (B8)", _RELAY),
        Band(1216.0, 1217.0, "Télémesure 1,2 GHz"),
        Band(1252.0, 1253.0, "Télémesure 1,2 GHz (2)"),
        Band(1427.9, 1462.9, "1,5 GHz montant (B11/B21)", _PHONE),
        Band(1475.9, 1510.9, "1,5 GHz descendant (B11/B21)", _RELAY),
        Band(1710.0, 1785.0, "1,7 GHz montant (B3)", _PHONE),
        Band(1805.0, 1880.0, "1,7 GHz descendant (B3)", _RELAY),
        Band(1884.5, 1915.7, "DECT japonais et téléphones sans fil 1,9 GHz", "babyphones, micros DECT"),
        Band(1920.0, 1980.0, "2 GHz montant (B1)", _PHONE),
        Band(2110.0, 2170.0, "2 GHz descendant (B1)", _RELAY),
        Band(2483.5, 2497.0, "Wi-Fi 2,4 GHz canal 14"),
        Band(2545.0, 2645.0, "4G/5G 2,5 GHz (B41)", _TDD),
        Band(3400.0, 3600.0, "4G/5G 3,5 GHz (B42)", _TDD),
        Band(3600.0, 4100.0, "5G 3,7 GHz (n77/n78)", _TDD),
        Band(4500.0, 4600.0, "5G 4,5 GHz (n79)", _TDD),
        Band(4600.0, 4900.0, "5G locale (réseaux privés)", _TDD),
        Band(5150.0, 5350.0, "Wi-Fi 5 GHz (bas)", "caméras Wi-Fi 5 GHz"),
        Band(5470.0, 5730.0, "Wi-Fi 5 GHz (haut)", "caméras Wi-Fi 5 GHz"),
        Band(5925.0, 6425.0, "Wi-Fi 6E", "limite haute du HackRF : 6 GHz"),
    ),
    uplinks=_JP_UP,
    signatures=_common_signatures(
        _MIC, (76.0, 95.0), ((5150.0, 5350.0), (5470.0, 5730.0)), (5650.0, 5925.0), _JP_UP,
        ((770.0, 803.0), (860.0, 890.0), (945.0, 960.0), (1475.9, 1510.9), (1805.0, 1880.0), (2110.0, 2170.0)),
        ((2545.0, 2645.0), (3400.0, 4100.0), (4500.0, 4900.0)))
    + _remote(f"{_MIC}, ARIB STD-T93", "315 / 433 MHz", (312.0, 315.25), (433.05, 434.79))
    + (_sig("telereleve-169", f"{_MIC}, ARIB STD-T67", (426.0, 426.15), (429.17, 429.93), (1216.0, 1217.0),
            (1252.0, 1253.0), name="Télémesure ou télécommande industrielle",
            vigilance="Télécommandes d'engins et capteurs : salves ; un émetteur continu est à identifier."),
       _objects(f"{_MIC}, ARIB STD-T108", "Objet connecté 920 MHz (LoRa, RFID, compteur)", (915.9, 929.7)),
       _mics(_MIC, (322.0, 322.4), (470.0, 710.0), (806.0, 810.0)),
       _talkie(_MIC, "Talkie-walkie faible puissance", (413.7, 414.15), (421.5, 422.3), (440.0, 440.4)),
       _tv(_MIC, "Télévision numérique (canal de 6 MHz)", (4500, 6500), (470.0, 710.0)),
       _cordless(_MIC, "Téléphone sans fil 1,9 GHz (DECT japonais, babyphone, micro)", (1884.5, 1915.7)),
       _sig("wifi-6e", f"{_MIC}, IEEE 802.11", (5925.0, 6000.0))),
    ambient=("Radio FM", "Télévision UHF (canaux 13–52)", "700 MHz descendant (B28)", "800 MHz descendant (B18/B19)",
             "900 MHz descendant (B8)", "1,5 GHz descendant (B11/B21)", "1,7 GHz descendant (B3)",
             "2 GHz descendant (B1)", "ISM 2,4 GHz (Wi-Fi, Bluetooth)", "4G/5G 2,5 GHz (B41)",
             "4G/5G 3,5 GHz (B42)", "5G 3,7 GHz (n77/n78)", "Wi-Fi 5 GHz (bas)", "Wi-Fi 5 GHz (haut)"),
    presets=_COMMON_PRESETS + (
        Preset("Radio FM japonaise 76–96 MHz", 76, 96, 25_000),
        Preset("Télécommandes et micros 312–332 MHz", 312, 332, 25_000),
        Preset("UHF 410–450 MHz (talkies, télémesure, 433)", 410, 450, 25_000),
        Preset("Micros 806–810 et 800 MHz montant", 806, 846, 25_000),
        Preset("Objets connectés 920 MHz (910–930)", 910, 930, 25_000),
        Preset("DECT japonais (1884–1916)", 1880, 1920, 50_000),
    ),
    note="La radio FM s'arrête à 95 MHz, le DECT est vers 1,9 GHz et les objets connectés à 920 MHz. La bande "
         "5,8 GHz n'est pas ouverte au Wi-Fi ordinaire.",
    base_plan=(
        ("FM", 76, 95, 1), ("VHF 142–174 MHz", 142, 174, 2), ("Téléphones analogiques 254 MHz", 250, 270, 1),
        ("Télécommandes et micros 312–323 MHz", 312, 323, 1), ("UHF (381, talkies, télémesure, 433)", 380, 450, 4),
        ("Micros 806 et 800 MHz montant", 806, 845, 2), ("900 MHz montant et objets 920", 900, 930, 2),
        ("1,7 GHz montant", 1710, 1785, 4), ("DECT japonais", 1884, 1916, 2), ("2,4 GHz", 2400, 2497, 5),
        ("Vidéo 5,6–5,9 GHz", 5600, 5900, None)),
    complement=(
        ("700 MHz montant", 715, 748, 2), ("1,5 GHz montant", 1427, 1463, 2), ("2 GHz montant", 1920, 1980, 3),
        ("4G/5G 2,5 GHz (TDD)", 2545, 2645, None), ("4G/5G 3,4–4,1 GHz (TDD)", 3400, 4100, None),
        ("5G 4,5–4,9 GHz (TDD)", 4500, 4900, None), ("Wi-Fi 5 GHz bas", 5150, 5350, None),
        ("Wi-Fi 5 GHz haut", 5470, 5730, None)),
)

# -- Chine continentale -------------------------------------------------------------------------------
_MIIT = "MIIT (Chine)"
_CN_SRD = "MIIT (Chine), via UIT-R SM.2153-10"
_CN_UP = (
    UplinkBand(703.0, 733.0, "700 MHz montant (n28)", "5G"),
    UplinkBand(824.0, 835.0, "800 MHz montant (B5)", "4G/5G"),
    UplinkBand(889.0, 915.0, "900 MHz montant (B8)", "2G/4G/5G"),
    UplinkBand(1710.0, 1785.0, "1,8 GHz montant (B3)", "2G/4G/5G"),
    UplinkBand(1920.0, 1965.0, "2,1 GHz montant (B1)", "3G/4G/5G"),
)
_CN = dict(
    key="CN", name="Chine continentale", group="Asie",
    bands=_WORLD + (
        Band(75.4, 76.0, "Micros sans fil 75 MHz"),
        Band(84.0, 87.0, "Micros sans fil 84–87 MHz"),
        Band(87.0, 108.0, "Radio FM", "aussi micros sans fil très faible puissance"),
        Band(137.0, 167.0, "VHF professionnelle"),
        Band(189.9, 223.0, "Micros sans fil 190–223 MHz"),
        Band(314.0, 316.0, "Télécommandes 315 MHz", "clés de voiture, portails, alarmes"),
        Band(401.0, 423.5, "UHF professionnelle"),
        Band(406.2125, 407.7, "Talkies partagés 406–407 MHz"),
        Band(409.75, 409.9875, "Talkies publics 409 MHz", "20 canaux, équivalent du PMR446"),
        Band(430.0, 432.0, "Télécommandes 430–432 MHz"),
        Band(433.05, 434.79, "Télécommandes 433 MHz", "micros-émetteurs bon marché"),
        Band(470.0, 510.0, "Compteurs et micros 470–510 MHz", "compteurs, LoRa, micros sans fil"),
        Band(470.0, 702.0, "Télévision UHF", "aussi télécommandes et micros sans fil"),
        Band(703.0, 733.0, "700 MHz montant (n28)", _PHONE),
        Band(758.0, 788.0, "700 MHz descendant (n28)", _RELAY),
        Band(824.0, 835.0, "800 MHz montant (B5)", _PHONE),
        Band(840.0, 845.0, "RFID 840 MHz (ancienne)", "plus autorisée pour les nouveaux appareils depuis 2024"),
        Band(868.0, 868.6, "Télécommandes 868 MHz"),
        Band(869.0, 880.0, "800 MHz descendant (B5)", _RELAY),
        Band(889.0, 915.0, "900 MHz montant (B8)", _PHONE),
        Band(920.0, 925.0, "RFID 920 MHz"),
        Band(934.0, 960.0, "900 MHz descendant (B8)", _RELAY),
        Band(1710.0, 1785.0, "1,8 GHz montant (B3)", _PHONE),
        Band(1805.0, 1880.0, "1,8 GHz descendant (B3)", _RELAY),
        Band(1885.0, 1915.0, "4G/5G 1,9 GHz (B39)", _TDD + " ; pas de DECT ici"),
        Band(1920.0, 1965.0, "2,1 GHz montant (B1)", _PHONE),
        Band(2010.0, 2025.0, "4G/5G 2 GHz (B34)", _TDD),
        Band(2110.0, 2155.0, "2,1 GHz descendant (B1)", _RELAY),
        Band(2300.0, 2370.0, "4G/5G 2,3 GHz (B40)", _TDD + ", en intérieur"),
        Band(2515.0, 2675.0, "4G/5G 2,6 GHz (B41/n41)", _TDD),
        Band(3300.0, 3600.0, "5G 3,5 GHz (n78)", _TDD),
        Band(4800.0, 4960.0, "5G 4,9 GHz (n79)", _TDD),
        Band(5150.0, 5350.0, "Wi-Fi 5 GHz (bas)", "caméras Wi-Fi 5 GHz"),
        Band(5725.0, 5850.0, "Wi-Fi / ISM 5,8 GHz", "Wi-Fi, vidéo, télépéage"),
    ),
    uplinks=_CN_UP,
    signatures=_common_signatures(
        _MIIT, (87.0, 108.0), ((5150.0, 5350.0), (5725.0, 5850.0)), (5650.0, 5925.0), _CN_UP,
        ((758.0, 788.0), (869.0, 880.0), (934.0, 960.0), (1805.0, 1880.0), (2110.0, 2155.0)),
        ((1885.0, 1915.0), (2010.0, 2025.0), (2300.0, 2370.0), (2515.0, 2675.0), (3300.0, 3600.0), (4800.0, 4960.0)))
    + _gsm(_MIIT, ((889.0, 915.0), (1710.0, 1785.0)), ((934.0, 960.0), (1805.0, 1880.0)))
    + _remote(_CN_SRD, "315 / 433 MHz", (314.0, 316.0), (430.0, 432.0), (433.05, 434.79), (868.0, 868.6))
    + (_objects(_CN_SRD, "Compteur ou objet connecté 470–510 MHz, RFID 920 MHz", (470.0, 510.0), (920.0, 925.0)),
       _mics(_CN_SRD, (75.4, 76.0), (84.0, 108.0), (189.9, 223.0), (470.0, 510.0), (630.0, 698.0)),
       _talkie(_MIIT, "Talkie-walkie 406–410 MHz", (406.2125, 407.7), (409.75, 409.9875)),
       _tv(_MIIT, "Télévision numérique (canal de 8 MHz)", (6000, 8500), (470.0, 702.0)),
       _sig("dect", _CN_SRD, (2400.0, 2483.5), name="Téléphone sans fil 2,4 GHz",
            vigilance="La Chine place ses téléphones sans fil à 2,4 GHz : identifier la base.")),
    ambient=("Radio FM", "Télévision UHF", "700 MHz descendant (n28)", "800 MHz descendant (B5)",
             "900 MHz descendant (B8)", "1,8 GHz descendant (B3)", "4G/5G 1,9 GHz (B39)", "2,1 GHz descendant (B1)",
             "ISM 2,4 GHz (Wi-Fi, Bluetooth)", "4G/5G 2,6 GHz (B41/n41)", "5G 3,5 GHz (n78)", "Wi-Fi 5 GHz (bas)",
             "Wi-Fi / ISM 5,8 GHz"),
    presets=_COMMON_PRESETS + (
        Preset("Radio FM et micros 84–108 MHz", 84, 108, 25_000),
        Preset("Télécommandes 315 MHz (305–325)", 305, 325, 25_000),
        Preset("UHF 400–440 MHz (talkies, 433)", 400, 440, 25_000),
        Preset("Compteurs et micros 470–510 MHz", 470, 510, 25_000),
        Preset("900 MHz montant et RFID (885–925)", 885, 925, 25_000),
    ),
    note="Chine continentale seulement (Hong Kong, Macao et Taïwan ont d'autres plans). Pas de DECT à 1,9 GHz ; "
         "compteurs et objets connectés à 470–510 MHz ; pas de Wi-Fi à 5470–5725 MHz.",
    base_plan=(
        ("Micros et FM", 84, 108, 2), ("VHF professionnelle", 137, 167, 2), ("Micros 190–223 MHz", 189, 223, 2),
        ("Télécommandes 315 MHz", 305, 325, 1), ("UHF (talkies, 433)", 400, 440, 2),
        ("Compteurs et micros 470–510 MHz", 470, 510, 2), ("Micros 630–698 MHz", 630, 698, 4),
        ("Télécommandes 868 MHz", 860, 880, 1), ("900 MHz montant et RFID", 889, 925, 2),
        ("1,8 GHz montant", 1710, 1785, 4), ("2,4 GHz", 2400, 2483.5, 5), ("Vidéo 5,6–5,9 GHz", 5600, 5900, None)),
    complement=(
        ("700 MHz montant", 703, 733, 2), ("800 MHz montant", 824, 835, 1), ("2,1 GHz montant", 1920, 1965, 3),
        ("4G/5G 1,9–2,0 GHz (TDD)", 1880, 2025, None), ("4G/5G 2,3 GHz (TDD)", 2300, 2370, None),
        ("4G/5G 2,6 GHz (TDD)", 2515, 2675, None), ("5G 3,5 GHz (TDD)", 3300, 3600, None),
        ("5G 4,9 GHz (TDD)", 4800, 4960, None), ("Wi-Fi 5 GHz bas", 5150, 5350, None)),
)

# -- Corée du Sud --------------------------------------------------------------------------------------
_MSIT = "MSIT (Corée du Sud)"
_KR_SRD = "MSIT (Corée du Sud), appareils sans déclaration"
_KR_UP = (
    UplinkBand(718.0, 728.0, "Réseau de secours montant (B28)", "4G"),
    UplinkBand(824.0, 849.0, "800 MHz montant (B5)", "4G/5G"),
    UplinkBand(904.0, 915.0, "900 MHz montant (B8)", "4G"),
    UplinkBand(1710.0, 1785.0, "1,8 GHz montant (B3)", "4G/5G"),
    UplinkBand(1920.0, 1980.0, "2,1 GHz montant (B1)", "3G/4G/5G"),
    UplinkBand(2500.0, 2570.0, "2,6 GHz montant (B7)", "4G/5G"),
)
_KR = dict(
    key="KR", name="Corée du Sud", group="Asie",
    bands=_WORLD + (
        Band(88.0, 108.0, "Radio FM", "micros-émetteurs « classiques » souvent dans ou près de la bande"),
        Band(144.0, 146.0, "Radioamateurs 2 m"),
        Band(173.02, 174.0, "Données et micros 173 MHz"),
        Band(174.0, 216.0, "Télévision mobile et radio numérique (T-DMB)"),
        Band(216.0, 225.0, "Micros sans fil 216–225 MHz", "plusieurs sous-bandes"),
        Band(311.0, 311.2, "Données faible puissance 311 MHz"),
        Band(424.7, 424.95, "Données faible puissance 424 MHz", "télécommandes, capteurs"),
        Band(430.0, 440.0, "Radioamateurs 70 cm"),
        Band(433.67, 434.17, "Clés, pneus et RFID 433 MHz", "micros-émetteurs importés"),
        Band(447.26, 447.99, "Alarmes et audio 447 MHz", "alarmes puis voix et micros faible puissance"),
        Band(448.73, 449.27, "Talkies grand public 448–449 MHz", "équivalent du PMR446"),
        Band(470.0, 698.0, "Télévision UHF"),
        Band(718.0, 728.0, "Réseau de secours montant (B28)", _PHONE),
        Band(773.0, 783.0, "Réseau de secours descendant (B28)", _RELAY),
        Band(824.0, 849.0, "800 MHz montant (B5)", _PHONE),
        Band(869.0, 894.0, "800 MHz descendant (B5)", _RELAY),
        Band(904.0, 915.0, "900 MHz montant (B8)", _PHONE),
        Band(917.0, 923.5, "Objets connectés 920 MHz", "LoRa, RFID"),
        Band(925.0, 937.5, "Micros sans fil 925–937 MHz", "courants en salle de réunion"),
        Band(949.0, 960.0, "900 MHz descendant (B8)", _RELAY),
        Band(1710.0, 1785.0, "1,8 GHz montant (B3)", _PHONE),
        Band(1786.75, 1791.95, "Téléphones sans fil 1,79 GHz", "babyphones, micros ; pas de DECT à 1,9 GHz"),
        Band(1805.0, 1880.0, "1,8 GHz descendant (B3)", _RELAY),
        Band(1920.0, 1980.0, "2,1 GHz montant (B1)", _PHONE),
        Band(2110.0, 2170.0, "2,1 GHz descendant (B1)", _RELAY),
        Band(2500.0, 2570.0, "2,6 GHz montant (B7)", _PHONE),
        Band(2620.0, 2690.0, "2,6 GHz descendant (B7)", _RELAY),
        Band(3400.0, 3700.0, "5G 3,5 GHz (n78)", _TDD),
        Band(5150.0, 5350.0, "Wi-Fi 5 GHz (bas)", "caméras Wi-Fi 5 GHz"),
        Band(5470.0, 5725.0, "Wi-Fi 5 GHz (haut)", "caméras Wi-Fi 5 GHz"),
        Band(5725.0, 5850.0, "Wi-Fi / ISM 5,8 GHz", "Wi-Fi, vidéo"),
        Band(5925.0, 7125.0, "Wi-Fi 6E / 7", "limite haute du HackRF : 6 GHz"),
    ),
    uplinks=_KR_UP,
    signatures=_common_signatures(
        _MSIT, (88.0, 108.0), ((5150.0, 5350.0), (5470.0, 5850.0)), (5650.0, 5925.0), _KR_UP,
        ((773.0, 783.0), (869.0, 894.0), (949.0, 960.0), (1805.0, 1880.0), (2110.0, 2170.0), (2620.0, 2690.0)),
        ((3400.0, 3700.0),))
    + _remote(_KR_SRD, "311 / 424 / 433 / 447 MHz", (173.02, 173.8), (311.0, 311.2), (424.7, 424.95),
              (433.67, 434.17), (447.26, 447.57))
    + (_objects(_KR_SRD, "Objet connecté 920 MHz (LoRa, RFID)", (917.0, 923.5)),
       _mics(_KR_SRD, (173.02, 174.0), (216.0, 225.0), (447.6, 447.99), (925.0, 937.5)),
       _talkie("Motorola T82, notice coréenne", "Talkie-walkie 448–449 MHz", (448.73, 449.27)),
       _tv(_MSIT, "Télévision numérique (canal de 6 MHz)", (4500, 6500), (470.0, 698.0)),
       _cordless(_KR_SRD, "Téléphone sans fil 1,79 GHz (babyphone, micro)", (1786.75, 1791.95)),
       _sig("wifi-6e", _KR_SRD, (5925.0, 6000.0))),
    ambient=("Radio FM", "Télévision mobile et radio numérique (T-DMB)", "Télévision UHF", "800 MHz descendant (B5)",
             "900 MHz descendant (B8)", "1,8 GHz descendant (B3)", "2,1 GHz descendant (B1)",
             "ISM 2,4 GHz (Wi-Fi, Bluetooth)", "2,6 GHz descendant (B7)", "5G 3,5 GHz (n78)", "Wi-Fi 5 GHz (bas)",
             "Wi-Fi 5 GHz (haut)"),
    presets=_COMMON_PRESETS + (
        Preset("Radio FM 88–108 MHz", 88, 108, 25_000),
        Preset("VHF et micros 138–228 MHz", 138, 228, 25_000),
        Preset("UHF 420–460 MHz (424, 433, 447, talkies)", 420, 460, 25_000),
        Preset("Objets connectés et micros 904–944 MHz", 904, 944, 25_000),
        Preset("Téléphones sans fil 1,79 GHz (1780–1800)", 1780, 1800, 50_000),
    ),
    note="Les téléphones sans fil sont à 1786,75–1791,95 MHz et non à 1,9 GHz ; les micros sans fil à 925–937,5 MHz. "
         "Les licences mobiles ont été réattribuées fin 2026 : les largeurs par opérateur peuvent changer.",
    base_plan=(
        ("FM", 88, 108, 1), ("VHF professionnelle et 173 MHz", 138, 174, 2), ("Micros 216–225 MHz", 210, 230, 1),
        ("Données 311 MHz", 302, 322, 1), ("UHF (424, 433, 447, talkies)", 420, 460, 2),
        ("800 MHz montant", 824, 849, 2), ("900 MHz montant, 920 MHz et micros", 904, 937.5, 2),
        ("1,8 GHz montant et téléphones sans fil", 1710, 1792, 5), ("2,4 GHz", 2400, 2483.5, 5),
        ("Vidéo 5,6–5,9 GHz", 5600, 5900, None)),
    complement=(
        ("Réseau de secours montant", 713, 733, 1), ("2,1 GHz montant", 1920, 1980, 3),
        ("2,6 GHz montant", 2500, 2570, 4), ("5G 3,5 GHz (TDD)", 3400, 3700, None),
        ("Wi-Fi 5 GHz bas", 5150, 5350, None), ("Wi-Fi 5 GHz haut", 5470, 5850, None)),
)

# -- Singapour -----------------------------------------------------------------------------------------
_IMDA = "IMDA (Singapour)"
_SG_SRD = "IMDA TS SRD (Singapour)"
_SG_UP = (
    UplinkBand(703.0, 748.0, "700 MHz montant (B28)", "4G/5G"),
    UplinkBand(880.0, 915.0, "900 MHz montant (B8)", "4G/5G"),
    UplinkBand(1710.0, 1785.0, "1,8 GHz montant (B3)", "4G/5G"),
    UplinkBand(1920.0, 1980.0, "2,1 GHz montant (B1)", "4G/5G"),
    UplinkBand(2500.0, 2570.0, "2,6 GHz montant (B7)", "4G/5G"),
)
_SG = dict(
    key="SG", name="Singapour", group="Asie",
    bands=_WORLD + (
        Band(88.0, 108.0, "Radio FM", "aussi micros sans fil très faible puissance"),
        Band(137.0, 174.0, "VHF professionnelle"),
        Band(169.4, 175.0, "Micros et aides auditives 169–175 MHz"),
        Band(174.0, 230.0, "Radiodiffusion numérique VHF"),
        Band(312.0, 316.0, "Télécommandes 315 MHz", "clés de voiture, portails, alarmes"),
        Band(400.0, 450.0, "UHF professionnelle"),
        Band(433.05, 434.79, "Télécommandes 433 MHz", "micros-émetteurs bon marché"),
        Band(444.4, 444.8, "Faible puissance 444 MHz"),
        Band(470.0, 694.0, "Télévision UHF", "aussi micros sans fil"),
        Band(703.0, 748.0, "700 MHz montant (B28)", _PHONE),
        Band(758.0, 803.0, "700 MHz descendant (B28)", _RELAY),
        Band(866.0, 869.0, "Objets connectés 868 MHz", "LoRa, RFID, alarmes"),
        Band(880.0, 915.0, "900 MHz montant (B8)", _PHONE),
        Band(920.0, 925.0, "Objets connectés 920 MHz", "LoRa, RFID"),
        Band(925.0, 960.0, "900 MHz descendant (B8)", _RELAY),
        Band(1710.0, 1785.0, "1,8 GHz montant (B3)", _PHONE),
        Band(1805.0, 1880.0, "1,8 GHz descendant (B3)", _RELAY),
        Band(1880.0, 1900.0, "DECT", "téléphones sans fil, babyphones, micros DECT"),
        Band(1920.0, 1980.0, "2,1 GHz montant (B1)", _PHONE),
        Band(2110.0, 2170.0, "2,1 GHz descendant (B1)", _RELAY),
        Band(2300.0, 2340.0, "4G/5G 2,3 GHz (B40)", _TDD),
        Band(2500.0, 2570.0, "2,6 GHz montant (B7)", _PHONE),
        Band(2570.0, 2615.0, "4G/5G 2,6 GHz TDD (B38)", _TDD),
        Band(2620.0, 2690.0, "2,6 GHz descendant (B7)", _RELAY),
        Band(3450.0, 3650.0, "5G 3,5 GHz (n78)", _TDD),
        Band(5150.0, 5350.0, "Wi-Fi 5 GHz (bas)", "caméras Wi-Fi 5 GHz"),
        Band(5470.0, 5725.0, "Wi-Fi 5 GHz (haut)", "caméras Wi-Fi 5 GHz"),
        Band(5725.0, 5850.0, "Wi-Fi / ISM 5,8 GHz", "Wi-Fi, vidéo"),
    ),
    uplinks=_SG_UP,
    signatures=_common_signatures(
        _IMDA, (88.0, 108.0), ((5150.0, 5350.0), (5470.0, 5850.0)), (5650.0, 5925.0), _SG_UP,
        ((758.0, 803.0), (925.0, 960.0), (1805.0, 1880.0), (2110.0, 2170.0), (2620.0, 2690.0)),
        ((2300.0, 2340.0), (2570.0, 2615.0), (3450.0, 3650.0)))
    + _remote(_SG_SRD, "315 / 433 MHz", (312.0, 316.0), (433.05, 434.79), (444.4, 444.8))
    + (_objects(_SG_SRD, "Objet connecté 868 / 920 MHz (LoRa, RFID, alarme)", (866.0, 869.0), (920.0, 925.0)),
       _mics(_SG_SRD, (169.4, 175.0), (180.0, 200.0), (470.0, 694.0)),
       _tv(_IMDA, "Télévision numérique (canal de 8 MHz)", (6000, 8500), (470.0, 694.0)),
       _cordless(_IMDA, "DECT (téléphone sans fil, babyphone, micro DECT)", (1880.0, 1900.0))),
    ambient=("Radio FM", "Télévision UHF", "700 MHz descendant (B28)", "900 MHz descendant (B8)",
             "1,8 GHz descendant (B3)", "DECT", "2,1 GHz descendant (B1)", "ISM 2,4 GHz (Wi-Fi, Bluetooth)",
             "2,6 GHz descendant (B7)", "5G 3,5 GHz (n78)", "Wi-Fi 5 GHz (bas)", "Wi-Fi 5 GHz (haut)"),
    presets=_COMMON_PRESETS + (
        Preset("Radio FM 88–108 MHz", 88, 108, 25_000),
        Preset("VHF 137–177 MHz", 137, 177, 25_000),
        Preset("Télécommandes 315 MHz (305–325)", 305, 325, 25_000),
        Preset("UHF 400–460 MHz (433, 444)", 400, 460, 25_000),
        Preset("Objets connectés 860–930 MHz", 860, 930, 25_000),
        Preset("DECT (1880–1900)", 1880, 1900, 50_000),
    ),
    note="Plan proche de l'Europe, avec des objets connectés aussi à 920–925 MHz.",
    base_plan=(
        ("FM", 88, 108, 1), ("VHF professionnelle et micros", 137, 175, 2), ("Micros 180–200 MHz", 180, 200, 1),
        ("Télécommandes 315 MHz", 305, 325, 1), ("UHF (433, 444)", 400, 450, 3), ("Objets 868 MHz", 860, 880, 1),
        ("900 MHz montant et objets 920", 880, 925, 3), ("1,8 GHz montant", 1710, 1785, 4), ("DECT", 1880, 1900, 1),
        ("2,4 GHz", 2400, 2483.5, 5), ("Vidéo 5,6–5,9 GHz", 5600, 5900, None)),
    complement=(
        ("700 MHz montant", 703, 748, 3), ("2,1 GHz montant", 1920, 1980, 3), ("4G/5G 2,3 GHz (TDD)", 2300, 2340, None),
        ("2,6 GHz montant", 2500, 2570, 4), ("4G/5G 2,6 GHz (TDD)", 2570, 2615, None),
        ("5G 3,5 GHz (TDD)", 3450, 3650, None), ("Wi-Fi 5 GHz bas", 5150, 5350, None),
        ("Wi-Fi 5 GHz haut", 5470, 5850, None)),
)

FOREIGN: tuple[dict, ...] = (_EUROPE, _US, _JP, _CN, _KR, _SG)
