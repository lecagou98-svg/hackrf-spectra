"""Construit l'exécutable autonome et les versions portables (clé USB) des deux éditions.

À lancer sur le système visé (Windows pour Windows, Ubuntu pour Linux), depuis la
racine du dépôt, avec le logiciel et PyInstaller installés :

    pip install . pyinstaller pefile
    python packaging/construire.py --libdir <dossier de libhackrf> [--zadig zadig-2.9.exe]

Windows : ``--libdir`` = ``Library\\bin`` d'un environnement conda-forge contenant le
paquet ``hackrf`` (hackrf-0.dll, libusb-1.0.dll, hackrf_info.exe…).
Ubuntu : ``--libdir /usr/lib/x86_64-linux-gnu`` (paquet libhackrf0).

Résultat dans ``dist/`` :

- ``<edition>/app/`` : le programme (dossier PyInstaller) de chaque édition, utilisé par
  l'installateur Windows (``packaging/windows/hackrf-spectra.iss``) ;
- ``HackRF-Spectra-<edition>-<version>-<système>-portable.zip`` (Windows) ou ``.tar.gz``
  (Linux) : le contenu à copier à la racine de la clé USB chiffrée.

Les deux éditions sont le même programme : seule change le fichier
``hackrf_spectra/edition.txt`` du dossier livré (« complete » ou « autonome »).
"""

from __future__ import annotations

import argparse
import os
import platform
import shutil
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACKAGING = ROOT / "packaging"
EDITIONS = ("complete", "autonome")
WINDOWS = sys.platform == "win32"
APP_NAME = "hackrf-spectra"
PROGRAM_DIR = "HackRF-Spectra"
HACKRF_TOOLS = ("hackrf_info", "hackrf_sweep")


def version() -> str:
    for line in (ROOT / "src/hackrf_spectra/__init__.py").read_text(encoding="utf-8").splitlines():
        if line.startswith("__version__"):
            return line.split("=")[1].strip().strip("\"'")
    raise SystemExit("version introuvable")


# -- bibliothèques natives -----------------------------------------------------------------
def dll_closure(start: list[Path], libdir: Path) -> list[Path]:
    """DLL de ``libdir`` dont dépendent ``start`` (récursivement). Les DLL du système
    (KERNEL32, api-ms-win-*, ucrt…) ne sont pas dans ``libdir`` et restent dehors."""
    import pefile

    local = {p.name.lower(): p for p in libdir.iterdir() if p.suffix.lower() == ".dll"}
    seen: dict[str, Path] = {}
    todo = list(start)
    while todo:
        path = todo.pop()
        pe = pefile.PE(str(path), fast_load=True)
        pe.parse_data_directories(directories=[pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_IMPORT"],
                                               pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_DELAY_IMPORT"]])
        imports = list(getattr(pe, "DIRECTORY_ENTRY_IMPORT", [])) + list(getattr(pe, "DIRECTORY_ENTRY_DELAY_IMPORT", []))
        for entry in imports:
            name = entry.dll.decode(errors="replace").lower()
            if name in local and name not in seen:
                seen[name] = local[name]
                todo.append(local[name])
        pe.close()
    return sorted(seen.values())


def native_libraries(libdir: Path) -> list[Path]:
    """libhackrf et ses dépendances à livrer à côté du programme."""
    if WINDOWS:
        main = next((libdir / n for n in ("hackrf-0.dll", "hackrf.dll") if (libdir / n).is_file()), None)
        if main is None:
            raise SystemExit(f"hackrf-0.dll introuvable dans {libdir}")
        return [main] + [p for p in dll_closure([main], libdir) if p != main]
    libs = sorted(libdir.glob("libhackrf.so.0*"))
    if not libs:
        raise SystemExit(f"libhackrf.so.0 introuvable dans {libdir}")
    return [libs[0]]


def hackrf_tools(libdir: Path) -> list[Path]:
    """hackrf_info / hackrf_sweep (diagnostic et relevés de comparaison) et leurs DLL."""
    if not WINDOWS:
        return []  # Ubuntu : paquet « hackrf »
    exes = [libdir / f"{t}.exe" for t in HACKRF_TOOLS if (libdir / f"{t}.exe").is_file()]
    return exes + dll_closure(exes, libdir) if exes else []


# -- PyInstaller ---------------------------------------------------------------------------
def run_pyinstaller(libs: list[Path], work: Path) -> Path:
    sep = ";" if WINDOWS else ":"
    cmd = [
        sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--onedir",
        "--name", APP_NAME,
        "--distpath", str(work / "dist"), "--workpath", str(work / "build"), "--specpath", str(work),
        "--collect-data", "hackrf_spectra",
        "--collect-submodules", "hackrf_spectra",
        "--exclude-module", "tkinter",
        "--exclude-module", "pytest",
    ]

    if WINDOWS:
        cmd.append("--windowed")  # pas de fenêtre de console
    for lib in libs:
        cmd += ["--add-binary", f"{lib}{sep}."]
    cmd.append(str(PACKAGING / "lanceur.py"))
    print(" ".join(cmd), flush=True)
    subprocess.run(cmd, check=True, cwd=ROOT)
    return work / "dist" / APP_NAME


def set_edition(app: Path, edition: str) -> None:
    """Écrit edition.txt dans le paquet livré (données collectées par PyInstaller)."""
    pkg = next((p for p in app.rglob("hackrf_spectra") if p.is_dir()), None)
    if pkg is None:
        raise SystemExit(f"dossier hackrf_spectra introuvable dans {app}")
    (pkg / "edition.txt").write_text(edition + "\n", encoding="utf-8")
    if edition == "autonome":
        # Fiche de terrain du menu Aide : elle parle d'Intelliris, pas dans cette édition.
        (pkg / "docs" / "fiche-deroule-ose.pdf").unlink(missing_ok=True)


# -- versions portables --------------------------------------------------------------------
def copy_tree(src: Path, dst: Path) -> None:
    shutil.copytree(src, dst, symlinks=True, dirs_exist_ok=True)


def portable_layout(app: Path, edition: str, out: Path, tools: list[Path], zadig: Path | None) -> Path:
    """Arborescence de la clé : programme, Missions, Outils, lanceurs, fiche."""
    root = out / "cle"
    if root.exists():
        shutil.rmtree(root)
    prog = root / PROGRAM_DIR
    copy_tree(app, prog)
    (prog / "portable.ini").write_text("", encoding="utf-8")  # active le mode portable
    (root / "Missions").mkdir()
    cle = PACKAGING / "cle"
    shutil.copy2(cle / "LISEZ-MOI.txt", root / "LISEZ-MOI.txt")
    if WINDOWS:
        for name in ("Lancer HackRF Spectra.bat", "Diagnostic.bat"):
            shutil.copy2(cle / name, root / name)
        outils = root / "Outils"
        outils.mkdir()
        if zadig:
            shutil.copy2(zadig, outils / zadig.name)
        if tools:
            (outils / "hackrf").mkdir()
            for t in tools:
                shutil.copy2(t, outils / "hackrf" / t.name)
    else:
        for name in ("lancer-hackrf-spectra.sh", "diagnostic.sh", "installer-ubuntu.sh"):
            shutil.copy2(PACKAGING / "linux" / name, root / name)
            os.chmod(root / name, 0o755)
    fiche = ROOT / "docs" / "fiche-installation-cle.pdf"
    if fiche.is_file():
        shutil.copy2(fiche, root / fiche.name)
    if edition == "complete":
        # Fiche de terrain (elle parle d'Intelliris : pas dans l'édition autonome).
        terrain = ROOT / "docs" / "fiche-deroule-ose.pdf"
        if terrain.is_file():
            shutil.copy2(terrain, root / terrain.name)
    shutil.copy2(ROOT / "LICENSE", prog / "LICENSE.txt")
    return root


def archive(root: Path, name: str, out: Path) -> Path:
    if WINDOWS:
        target = out / f"{name}.zip"
        with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
            for p in sorted(root.rglob("*")):
                z.write(p, p.relative_to(root).as_posix())
    else:  # tar.gz : garde les droits d'exécution
        target = out / f"{name}.tar.gz"
        with tarfile.open(target, "w:gz") as t:
            for p in sorted(root.iterdir()):
                t.add(p, arcname=p.name)
    return target


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--libdir", required=True, type=Path, help="dossier de libhackrf (et des outils hackrf)")
    parser.add_argument("--zadig", type=Path, help="zadig-x.y.exe à mettre sur la clé et dans l'installateur")
    parser.add_argument("--sortie", type=Path, default=ROOT / "dist")
    args = parser.parse_args()

    out = args.sortie.resolve()
    out.mkdir(parents=True, exist_ok=True)
    work = out / "pyinstaller"
    libs = native_libraries(args.libdir)
    print("Bibliothèques livrées :", ", ".join(p.name for p in libs), flush=True)
    app = run_pyinstaller(libs, work)
    tools = hackrf_tools(args.libdir)
    system = "windows" if WINDOWS else f"linux-{platform.machine()}"
    for edition in EDITIONS:
        ed_dir = out / edition
        if ed_dir.exists():
            shutil.rmtree(ed_dir)
        ed_app = ed_dir / "app"
        copy_tree(app, ed_app)
        set_edition(ed_app, edition)
        if WINDOWS:
            outils = ed_dir / "outils"
            outils.mkdir()
            if args.zadig:
                shutil.copy2(args.zadig, outils / args.zadig.name)
            for t in tools:
                (outils / "hackrf").mkdir(exist_ok=True)
                shutil.copy2(t, outils / "hackrf" / t.name)
        root = portable_layout(ed_app, edition, ed_dir, tools, args.zadig)
        print("Version portable :", archive(root, f"HackRF-Spectra-{edition}-{version()}-{system}-portable", out),
              flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
