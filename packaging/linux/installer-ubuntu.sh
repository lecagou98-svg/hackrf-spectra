#!/bin/sh
# Installe HackRF Spectra pour l'utilisateur courant (Ubuntu 22.04 ou plus récent).
#
#   sh installer-ubuntu.sh            installe les paquets système puis le programme
#   sh installer-ubuntu.sh --retirer  désinstalle le programme (les missions restent)
#
# Paquets système (mot de passe administrateur demandé une fois) :
#   hackrf         libhackrf, hackrf_info / hackrf_sweep et règles udev (accès USB sans root)
#   libportaudio2  son (écoute, bip de niveau)
#   libxcb-cursor0 affichage Qt sous X11
set -eu
SRC=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)/HackRF-Spectra
DEST="$HOME/.local/share/hackrf-spectra"
BIN="$HOME/.local/bin"
DESKTOP="$HOME/.local/share/applications/hackrf-spectra.desktop"

if [ "${1:-}" = "--retirer" ]; then
    rm -rf "$DEST" "$BIN/hackrf-spectra" "$DESKTOP"
    echo "HackRF Spectra désinstallé (les dossiers de mission n'ont pas été touchés)."
    exit 0
fi

echo "1/3 Paquets système (hackrf, libportaudio2, libxcb-cursor0)…"
sudo apt-get install -y hackrf libportaudio2 libxcb-cursor0

echo "2/3 Copie du programme dans $DEST…"
rm -rf "$DEST"
mkdir -p "$DEST" "$BIN" "$(dirname "$DESKTOP")"
cp -a "$SRC/." "$DEST/"
rm -f "$DEST/portable.ini"   # installé : réglages dans ~/.config, pas en mode portable
ln -sf "$DEST/hackrf-spectra" "$BIN/hackrf-spectra"

echo "3/3 Raccourci dans le menu des applications…"
cat > "$DESKTOP" <<DESK
[Desktop Entry]
Type=Application
Name=HackRF Spectra
Comment=Analyseur de spectre pour HackRF One
Exec=$DEST/hackrf-spectra
Terminal=false
Categories=Utility;HamRadio;
DESK

echo
echo "Installé. Débranchez puis rebranchez le HackRF (règles udev), puis lancez"
echo "« HackRF Spectra » depuis le menu, ou tapez : hackrf-spectra"
echo "Vérification : hackrf-spectra --diagnostic"
