#!/bin/sh
# Vérifie l'installation et écrit diagnostic.txt à côté de ce script.
DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
"$DIR/HackRF-Spectra/hackrf-spectra" --diagnostic "$DIR/diagnostic.txt"
cat "$DIR/diagnostic.txt"
