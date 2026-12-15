@echo off
rem Verifie l installation et ouvre le rapport (dans le dossier Documents).
echo Diagnostic en cours (quelques secondes)...
set RAPPORT=%USERPROFILE%\Documents\diagnostic-hackrf-spectra.txt
start "" /wait "%~dp0hackrf-spectra.exe" --diagnostic "%RAPPORT%"
start "" notepad "%RAPPORT%"
