"""Mode portable, éditions et diagnostic (étape 6, distribution)."""

from __future__ import annotations

import os

import pytest

from hackrf_spectra import app, diagnostic, edition, portable


@pytest.fixture
def key(tmp_path, monkeypatch):
    """Clé simulée : <clé>/HackRF-Spectra/portable.ini."""
    prog = tmp_path / "HackRF-Spectra"
    prog.mkdir()
    (prog / portable.PORTABLE_FILE).write_text("", encoding="utf-8")
    monkeypatch.setenv(portable.ENV_PORTABLE, str(prog))
    return tmp_path


def test_installed_mode_by_default(monkeypatch):
    monkeypatch.delenv(portable.ENV_PORTABLE, raising=False)
    assert not portable.is_portable()
    assert portable.settings_path() is None
    assert str(portable.missions_dir()) == os.path.expanduser("~")


def test_portable_settings_and_missions_on_key(key):
    assert portable.is_portable()
    assert portable.settings_path() == key / "HackRF-Spectra" / "portable.ini"
    assert portable.missions_dir() == key / "Missions"
    assert (key / "Missions").is_dir()
    s = portable.make_settings()
    s.setValue("essai/valeur", 42)
    s.sync()
    assert "valeur=42" in (key / "HackRF-Spectra" / "portable.ini").read_text(encoding="utf-8")


def test_remembered_dir_from_another_pc_falls_back_to_missions(key):
    # Lettre de lecteur d'un autre PC : le dossier retenu n'existe plus.
    assert portable.start_dir(str(key / "absent" / "E")) == str(key / "Missions")
    existing = key / "Missions"
    assert portable.start_dir(str(existing)) == str(existing)
    assert portable.start_dir("") == str(key / "Missions")


def test_frozen_program_dir_is_executable_dir(tmp_path, monkeypatch):
    exe = tmp_path / "HackRF-Spectra" / "hackrf-spectra.exe"
    exe.parent.mkdir()
    exe.write_bytes(b"")
    (exe.parent / "portable.ini").write_text("", encoding="utf-8")
    monkeypatch.delenv(portable.ENV_PORTABLE, raising=False)
    monkeypatch.setattr("sys.frozen", True, raising=False)
    monkeypatch.setattr("sys.executable", str(exe))
    assert portable.program_dir() == exe.parent
    assert portable.portable_dir() == exe.parent


def test_edition_default_and_override(monkeypatch):
    monkeypatch.delenv(edition.ENV_EDITION, raising=False)
    assert edition.current() == edition.COMPLETE
    assert edition.with_intelliris()
    monkeypatch.setenv(edition.ENV_EDITION, "autonome")
    assert edition.current() == edition.AUTONOME
    assert not edition.with_intelliris()
    assert "intelliris" not in edition.label().lower()
    monkeypatch.setenv(edition.ENV_EDITION, "inconnue")
    assert edition.current() == edition.COMPLETE


def test_diagnostic_report_without_device(tmp_path, monkeypatch):
    target = tmp_path / "diag.txt"
    code = diagnostic.run(str(target), with_device=False)
    text = target.read_text(encoding="utf-8")
    assert "Diagnostic HackRF Spectra" in text
    assert "Bibliothèques Python" in text and "libhackrf" in text
    assert "HackRF branché" not in text
    assert code in (0, 1)  # 1 si libhackrf manque sur la machine d'essai


def test_diagnostic_cli(tmp_path):
    target = tmp_path / "d.txt"
    app.main(["--diagnostic", str(target), "--sans-materiel"])
    assert target.is_file()
