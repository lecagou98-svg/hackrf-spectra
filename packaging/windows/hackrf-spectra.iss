; Installateur Windows de HackRF Spectra (Inno Setup 6).
; Compilé par .github/workflows/distribution.yml après packaging/construire.py :
;   ISCC /DEdition=complete /DVersion=0.10.0 /DDist=<racine>\dist packaging\windows\hackrf-spectra.iss
; Les deux éditions s'installent côte à côte (identifiants et dossiers différents).

#ifndef Edition
  #define Edition "complete"
#endif
#ifndef Version
  #define Version "0.0.0"
#endif
#ifndef Dist
  #define Dist "..\..\dist"
#endif

#if Edition == "autonome"
  #define AppName "HackRF Spectra autonome"
  #define AppId "{{6B3E2A41-7C1D-4F0B-9B7E-0D2C5E8A9F12}"
  #define DirName "HackRF Spectra autonome"
#else
  #define AppName "HackRF Spectra"
  #define AppId "{{3F9A6C20-5E4B-4D8A-A1C7-8B2D4E6F0A31}"
  #define DirName "HackRF Spectra"
#endif

[Setup]
AppId={#AppId}
AppName={#AppName}
AppVersion={#Version}
AppPublisher=HackRF Spectra
AppComments=Analyseur de spectre pour HackRF One (réception seule)
DefaultDirName={autopf}\{#DirName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
OutputDir={#Dist}
OutputBaseFilename=HackRF-Spectra-{#Edition}-{#Version}-windows-installateur
Compression=lzma2/max
SolidCompression=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
PrivilegesRequired=admin
LicenseFile=..\..\LICENSE
UninstallDisplayIcon={app}\hackrf-spectra.exe
WizardStyle=modern

[Languages]
Name: "fr"; MessagesFile: "compiler:Languages\French.isl"

[Tasks]
Name: "desktopicon"; Description: "Créer une icône sur le Bureau"; GroupDescription: "Raccourcis :"
Name: "zadig"; Description: "Installer maintenant le pilote USB du HackRF avec Zadig (première installation sur ce PC, HackRF branché)"; GroupDescription: "Pilote :"; Flags: unchecked

[Files]
Source: "{#Dist}\{#Edition}\app\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "{#Dist}\{#Edition}\outils\*"; DestDir: "{app}\Outils"; Flags: ignoreversion recursesubdirs createallsubdirs skipifsourcedoesntexist
Source: "..\..\LICENSE"; DestDir: "{app}"; DestName: "LICENSE.txt"
Source: "diagnostic-installe.bat"; DestDir: "{app}"; DestName: "Diagnostic.bat"
Source: "..\..\docs\fiche-installation-cle.pdf"; DestDir: "{app}\Documentation"; Flags: skipifsourcedoesntexist
#if Edition == "complete"
Source: "..\..\docs\fiche-deroule-ose.pdf"; DestDir: "{app}\Documentation"; Flags: skipifsourcedoesntexist
#endif

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\hackrf-spectra.exe"
Name: "{group}\Diagnostic {#AppName}"; Filename: "{app}\Diagnostic.bat"
Name: "{group}\Pilote USB du HackRF (Zadig)"; Filename: "{app}\Outils\zadig-2.9.exe"; Check: FileExists(ExpandConstant('{app}\Outils\zadig-2.9.exe'))
Name: "{group}\Documentation"; Filename: "{app}\Documentation"
Name: "{group}\Désinstaller {#AppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\hackrf-spectra.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\Outils\zadig-2.9.exe"; Description: "Pilote USB (Zadig)"; Flags: shellexec waituntilterminated skipifdoesntexist; Tasks: zadig
Filename: "{app}\hackrf-spectra.exe"; Description: "Lancer {#AppName}"; Flags: nowait postinstall skipifsilent
