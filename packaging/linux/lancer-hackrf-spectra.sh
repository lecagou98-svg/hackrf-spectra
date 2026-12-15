#!/bin/sh
# Lance HackRF Spectra depuis la clé (mode portable : réglages et missions sur la clé).
DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
exec "$DIR/HackRF-Spectra/hackrf-spectra" "$@"
