"""Fonctions de mission sans interface : fiche Intelliris, comparaison, relevé, export."""

import datetime as dt
import hashlib
import json

import numpy as np
import pytest

from hackrf_spectra.dsp.sweep import SweepPlan
from hackrf_spectra.io.sweep_csv import read_sweep_csv
from hackrf_spectra.mission.compare import (INCONNU, LEGITIME, SUSPECT, WhitelistEntry, classify,
                                            reference_level, whitelist_tolerance)
from hackrf_spectra.mission.intelliris import (MANIFEST_NAME, MissionFileError, parse_mission_sheet,
                                               read_mission_sheet, validate_manifest)
from hackrf_spectra.mission.model import Mission, Survey, gains_text, iso_now, slug
from hackrf_spectra.mission.recorder import SurveyRecorder

# Exemple de docs/RELEVES-RF.md (Intelliris, PR 30).
SHEET = {
    "format": "intelliris-fiche-mission-rf",
    "version": 1,
    "creeLe": "2026-12-14T08:00:00.000Z",
    "dossier": "2026-0007",
    "fiche": "cmabc123",
    "bien": "Bureaux, 2e étage",
    "lieu": "Lyon",
    "zones": ["Bureau de direction", "Salle de réunion", "bureau de direction "],
}


def test_read_mission_sheet_with_bom(tmp_path):
    p = tmp_path / "fiche-mission-2026-0007.json"
    p.write_text("﻿" + json.dumps(SHEET), encoding="utf-8")
    s = read_mission_sheet(p)
    assert (s.dossier, s.fiche, s.lieu) == ("2026-0007", "cmabc123", "Lyon")
    assert s.zones == ["Bureau de direction", "Salle de réunion"]  # doublon retiré


def test_mission_sheet_null_place_and_no_zone():
    s = parse_mission_sheet({**SHEET, "lieu": None, "zones": []})
    assert s.lieu is None and s.zones == []


@pytest.mark.parametrize("change, message", [
    ({"format": "autre"}, "pas une fiche de mission"),
    ({"version": 2}, "version"),
    ({"dossier": ""}, "dossier"),
    ({"zones": "Bureau"}, "zones"),
])
def test_mission_sheet_rejected(change, message):
    with pytest.raises(MissionFileError, match=message):
        parse_mission_sheet({**SHEET, **change})


def test_unreadable_sheet(tmp_path):
    p = tmp_path / "x.json"
    p.write_text("{pas du json", encoding="utf-8")
    with pytest.raises(MissionFileError):
        read_mission_sheet(p)


def test_names_follow_guide(tmp_path):
    m = Mission.create(tmp_path, parse_mission_sheet(SHEET), today=dt.date(2026, 12, 14))
    assert m.folder.name == "2026-12-14_2026-0007"
    when = dt.datetime(2026, 12, 14, 9, 30, 12)
    g = gains_text(16, 20, False, 20)
    assert g == "L16-G20-A0-E20"
    name = m.base_name("Bureau de direction", "Télescopique 40 MHz–6 GHz", g, "REFERENCE", when)
    assert name == "2026-12-14_bureau-de-direction_telescopique-40-mhz-6-ghz_L16-G20-A0-E20_REF_093012"
    (m.surveys_dir / f"{name}.png").write_bytes(b"x")
    assert m.base_name("Bureau de direction", "Télescopique 40 MHz–6 GHz", g, "REFERENCE", when).endswith("-2")
    assert slug("Salle « réunion » n°2") == "salle-reunion-n-2"
    # Deuxième mission le même jour : dossier distinct.
    assert Mission.create(tmp_path, parse_mission_sheet(SHEET), today=dt.date(2026, 12, 14)).folder.name.endswith("-2")


def test_iso_dates_have_timezone():
    s = iso_now(1765701000.0)
    assert s[-6] in "+-" and s[-3] == ":" and "T" in s


def test_classify_whitelist_reference_and_margin():
    wl = [WhitelistEntry(2437e6, 10e6, "Box Wi-Fi du client")]
    ref_f = np.arange(2400e6, 2500e6, 100e3) + 50e3
    ref_d = np.full(ref_f.size, -80.0)
    ref_d[np.argmin(abs(ref_f - 2462e6))] = -40.0
    assert classify(2440e6, -30, 20e6, wl, ref_f, ref_d) == (LEGITIME, "Box Wi-Fi du client")
    status, comment = classify(2420e6, -50, 100e3, wl, ref_f, ref_d)
    assert status == SUSPECT and "+30,0 dB" in comment
    assert classify(2462e6, -38, 100e3, wl, ref_f, ref_d)[0] == INCONNU  # déjà dans la référence
    assert classify(2462e6, -30, 100e3, wl, ref_f, ref_d, margin_db=6)[0] == SUSPECT  # +10 dB
    assert classify(900e6, -30, 100e3, wl, ref_f, ref_d) == (INCONNU, "hors de la plage de la référence")
    assert classify(2420e6, -50, 100e3, wl) == (INCONNU, "")
    assert reference_level(ref_f, ref_d, 2462.05e6, 50e3) == -40.0
    assert whitelist_tolerance(20e6) == 10e6 and whitelist_tolerance(10e3) == 50e3


def test_recorder_keeps_peak_and_writes_hackrf_sweep_csv(tmp_path):
    plan = SweepPlan.create([(2400, 2420)], 1_000_000)
    n = plan.bins_per_segment
    rec = SurveyRecorder(tmp_path / "brut.csv", plan)
    a = np.full(n, -80.0, np.float32)
    b = a.copy()
    b[1] = -30.0
    rec.write_segments(1.0, 2400_000_000, a, a)
    rec.write_segments(2.0, 2400_000_000, b, a)
    rec.write_segments(2.5, 2405_000_000, a, a)
    rec.close()
    assert rec.passes == 2
    assert rec.frequency_range() == (2400_000_000, 2420_000_000)
    freqs, peak, mean = rec.spectrum()
    assert freqs.size == 4 * n and peak.max() == -30.0
    assert mean[1] < -30.0  # moyenne en puissance : plus bas que la crête
    rec.write_peak_csv(tmp_path / "crete.csv", 3.0)
    back = read_sweep_csv(tmp_path / "crete.csv")
    assert back.lines == 4 and back.max_db.max() == pytest.approx(-30.0)
    assert np.allclose(back.freqs, freqs)
    assert read_sweep_csv(tmp_path / "brut.csv").lines == 6


def _survey(m, name, zone="Bureau de direction", kind="REFERENCE", signals=()):
    (m.surveys_dir / f"{name}.png").write_bytes(b"\x89PNG fictif " + name.encode())
    (m.surveys_dir / f"{name}.csv").write_text("2026-12-14, 09:30:00.000000, 2400000000, 2405000000, 1000000.00, 20, -80.00\n")
    return Survey(name=name, zone=zone, type=kind, debut="2026-12-14T09:30:00+01:00", fin="2026-12-14T09:34:00+01:00",
                  frequenceMinHz=2_400_000_000, frequenceMaxHz=2_500_000_000, resolutionHz=1e6,
                  reglages={"antenne": "Télescopique", "gainLnaDb": 16, "gainVgaDb": 20, "ampliHackrf": False},
                  signaux=list(signals), image=f"{name}.png", donnees=f"{name}.csv", reference="ref.csv")


def test_mission_save_open_and_summary(tmp_path):
    m = Mission.create(tmp_path, parse_mission_sheet(SHEET))
    m.whitelist.append(WhitelistEntry(2437e6, 10e6, "Box"))
    m.add_survey(_survey(m, "a", signals=[{"frequenceHz": 433920000, "niveau": -42.0, "statut": "SUSPECT",
                                          "commentaire": "nouveau"}]))
    m.add_zone("Couloir")
    again = Mission.open(m.folder / "mission.json")
    assert again.sheet.dossier == "2026-0007"
    assert again.zones == ["Bureau de direction", "Salle de réunion", "Couloir"]
    assert again.whitelist[0].label == "Box" and again.surveys[0].suspects == 1
    assert again.reference_for("bureau de direction").name == "a"
    text = (m.folder / "synthese-signaux.csv").read_text(encoding="utf-8-sig")
    assert "433,9200" in text and "SUSPECT" in text


def test_export_package_matches_intelliris_rules(tmp_path):
    m = Mission.create(tmp_path, parse_mission_sheet(SHEET))
    many = [{"frequenceHz": 100_000_000 + k, "niveau": -50.0 - k % 7, "statut": "INCONNU"} for k in range(250)]
    many.append({"frequenceHz": 433920000, "niveau": -90.0, "statut": "SUSPECT", "commentaire": "nouveau"})
    m.add_survey(_survey(m, "a", signals=many))
    m.add_survey(_survey(m, "b", kind="FINAL"))
    folders = m.export(software_version="0.5.0", device={"modele": "HackRF One", "numeroSerie": "-", "firmware": "x"},
                       when=dt.datetime(2026, 12, 14, 12, 0, 0))
    assert [f.name for f in folders] == ["paquet-intelliris_2026-12-14_120000"]
    pkg = folders[0]
    manifest = json.loads((pkg / MANIFEST_NAME).read_text(encoding="utf-8"))
    assert validate_manifest(manifest) == []
    assert manifest["mission"] == {"dossier": "2026-0007", "fiche": "cmabc123"}
    assert manifest["materiel"] == {"modele": "HackRF One", "firmware": "x"}  # « - » retiré
    r = manifest["releves"][0]
    assert len(r["signaux"]) == 200 and r["signaux"][0]["statut"] == "SUSPECT"  # suspects gardés en premier
    assert r["note"] == "Comparé à : ref.csv"
    for rel in manifest["releves"]:
        for f in rel["fichiers"]:
            assert hashlib.sha256((pkg / f["nom"]).read_bytes()).hexdigest() == f["sha256"]
        assert [f["role"] for f in rel["fichiers"]] == ["IMAGE", "DONNEES"]
    assert sorted(p.name for p in pkg.iterdir()) == sorted(["manifeste.json", "a.png", "a.csv", "b.png", "b.csv"])


def test_export_without_sheet_has_no_mission_block(tmp_path):
    m = Mission.create(tmp_path, name="Essai labo")
    m.add_survey(_survey(m, "a"))
    manifest = json.loads((m.export(software_version="0.5.0")[0] / MANIFEST_NAME).read_text(encoding="utf-8"))
    assert "mission" not in manifest and validate_manifest(manifest) == []


def test_validator_catches_errors():
    good = {"format": "hackrf-spectra-releves", "version": 1, "releves": [{
        "zone": "B", "type": "CONTROLE", "debut": "2026-12-14T09:00:00+01:00", "frequenceMinHz": 1, "frequenceMaxHz": 2,
        "unite": "dB", "fichiers": [{"nom": "a.png", "role": "IMAGE", "sha256": "a" * 64}]}]}
    assert validate_manifest(good) == []
    bad = json.loads(json.dumps(good))
    bad["releves"][0]["debut"] = "2026-12-14T09:00:00"
    bad["releves"][0]["fichiers"][0]["nom"] = "dossier/a.png"
    assert len(validate_manifest(bad)) == 2
