@echo off
rem Verifie l installation et ouvre le rapport diagnostic.txt (a cote de ce fichier).
echo Diagnostic en cours (quelques secondes)...
start "" /wait "%~dp0HackRF-Spectra\hackrf-spectra.exe" --diagnostic "%~dp0diagnostic.txt"
start "" notepad "%~dp0diagnostic.txt"
