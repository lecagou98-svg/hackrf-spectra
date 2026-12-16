from hackrf_spectra.dsp.signatures import (FAIBLE, FORTE, MOYENNE, SIGNATURES, best_label, describe,
                                           resemblances)


def keys(found):
    return [r.signature.key for r in found]


def test_dect_carrier_is_strong_match():
    found = resemblances(1888.7e6, 1.6e6, occupancy=0.9, frames=50, bin_hz=100e3)
    assert found[0].signature.key == "dect"
    assert found[0].confidence == FORTE


def test_continuous_wide_24ghz_carrier_points_to_analog_video_before_wifi():
    found = resemblances(2437e6, 18e6, occupancy=1.0, frames=100, bin_hz=250e3)
    assert keys(found)[:2] == ["video-24", "wifi-24"]


def test_bursty_wifi_does_not_favour_video():
    found = resemblances(2437e6, 18e6, occupancy=0.2, frames=100, bin_hz=250e3)
    assert found[0].signature.key == "wifi-24"
    video = next(r for r in found if r.signature.key == "video-24")
    assert video.score < found[0].score


def test_narrow_burst_in_24ghz_is_bluetooth():
    found = resemblances(2426e6, 1e6, occupancy=0.05, frames=100, bin_hz=100e3)
    assert found[0].signature.key == "bluetooth"


def test_gsm_burst_versus_lte_by_width():
    gsm = resemblances(897.4e6, 200e3, occupancy=0.1, frames=50, bin_hz=25e3)
    assert gsm[0].signature.key in ("gsm-up", "lte-up")
    assert {"gsm-up", "lte-up"} <= set(keys(gsm))
    lte = resemblances(897.4e6, 10e6, occupancy=0.1, frames=50, bin_hz=25e3)
    assert lte[0].signature.key == "lte-up"
    assert next(r for r in lte if r.signature.key == "gsm-up").confidence == FAIBLE


def test_continuous_433_flags_possible_bug():
    found = resemblances(433.92e6, 20e3, occupancy=1.0, frames=40, bin_hz=10e3)
    assert found[0].signature.key == "ism-433-continu"
    assert "micro" in found[0].signature.name


def test_width_not_checkable_at_coarse_resolution():
    found = resemblances(446.1e6, 12e3, bin_hz=1e6)
    assert found[0].signature.key == "pmr446"
    assert "non vérifiable" in " ".join(found[0].reasons)
    assert found[0].confidence == MOYENNE


def test_behaviour_needs_enough_frames():
    a = resemblances(433.92e6, 20e3, occupancy=1.0, frames=3, bin_hz=10e3)
    assert all("émission" not in " ".join(r.reasons) for r in a)


def test_outside_library_and_texts():
    assert resemblances(7e6, 10e3) == []
    assert best_label([]) == ""
    assert "examiner" in describe([])
    text = describe(resemblances(1890e6, 1.7e6))
    assert "jamais une preuve de légitimité" in text


def test_library_is_consistent():
    seen = set()
    for s in SIGNATURES:
        assert s.key not in seen
        seen.add(s.key)
        assert s.width_khz[0] <= s.width_khz[1]
        assert s.source and s.vigilance
        for lo, hi in s.ranges_mhz:
            assert 1 <= lo < hi <= 6000
        # aucune signature ne se présente comme « légitime »
        assert "légitime" not in s.name.lower()


def test_continuous_narrow_24ghz_carrier_is_not_called_bluetooth():
    found = resemblances(2437e6, 300e3, occupancy=1.0, frames=100, bin_hz=100e3)
    assert found[0].signature.key == "ism-24-continu"
    bt = next(r for r in found if r.signature.key == "bluetooth")
    assert bt.confidence == FAIBLE
