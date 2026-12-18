"""Identification des protocoles Sub-GHz décodés par le Flipper (code tournant / fixe / capteur)."""

from hackrf_spectra.hw.subghz_id import CAPTEUR, FIXE, INCONNU, ROULANT, classify, kind_label


def test_rolling_code_protocols():
    for proto in ("Nice FloR-S 52bit", "KeeLoq 64bit", "Beninca KeeLoq", "Somfy Telis 80bit",
                  "Somfy Keytis 80bit", "CAME Atomo", "FAAC SLH 64bit", "Alutech AT-4N",
                  "Security+ 2.0", "Security+ 1.0", "Hormann BiSecur", "Nice Smilo", "Nice One"):
        assert classify(proto).famille == ROULANT, proto
        assert classify(proto).is_rolling


def test_fixed_code_protocols():
    for proto in ("Princeton 24bit", "CAME 12bit", "Nice Flo 12bit", "Holtek HT12", "Linear 10bit",
                  "BFT Mitto", "DoorHan 64bit", "Ansonic 12bit", "Gate TX 24bit"):
        assert classify(proto).famille == FIXE, proto


def test_sensor_protocols():
    for proto in ("LaCrosse-TX", "Nexus-TH", "Acurite 592TXR", "Oregon-v3", "GT-WT-02", "Inkbird"):
        assert classify(proto).famille == CAPTEUR, proto


def test_nice_flo_vs_flor_s():
    # Flo (sans « R ») = code fixe ; FloR-S = code tournant : ne pas confondre.
    assert classify("Nice Flo 12bit").famille == FIXE
    assert classify("Nice FloR-S 52bit").famille == ROULANT


def test_came_atomo_is_rolling_but_came_12bit_is_fixed():
    assert classify("CAME Atomo").famille == ROULANT
    assert classify("CAME 12bit").famille == FIXE


def test_unknown_and_empty():
    assert classify("Protocole bidon 99bit").famille == INCONNU
    assert classify("").famille == INCONNU
    assert classify("  ").label() == ""


def test_label_and_kind():
    info = classify("Nice FloR-S 52bit")
    assert info.label().startswith("code tournant")
    assert kind_label("Nice FloR-S 52bit") == "Télécommande (code tournant)"
    assert kind_label("Princeton 24bit") == "Télécommande (code fixe)"
    assert kind_label("LaCrosse-TX") == "Capteur Sub-GHz"
    assert kind_label("Protocole bidon") == "Sub-GHz décodé"


def test_identification_is_case_insensitive():
    assert classify("nice flor-s 52bit").famille == ROULANT
    assert classify("KEELOQ 64BIT").famille == ROULANT
