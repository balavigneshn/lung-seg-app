; Inno Setup script: makes dist\LungDensitySeg-Setup-<version>.exe from the PyInstaller build.
; build_windows.bat runs it automatically when Inno Setup 6 is installed.
; Installs for the current user only (no admin rights), with desktop and Start-menu shortcuts.

#define AppName "Lung Density Segmentation"
#ifndef AppVersion
  #define AppVersion "0.3.1"
#endif

[Setup]
AppId={{E4756803-3886-482D-9A8B-24AE0BD572A7}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher=Lung Density Segmentation (research use only)
DefaultDirName={localappdata}\Programs\LungDensitySeg
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=dist
OutputBaseFilename=LungDensitySeg-Setup-{#AppVersion}
SetupIconFile=assets\logo.ico
UninstallDisplayIcon={app}\LungDensitySeg.exe
UninstallDisplayName={#AppName}
Compression=lzma2/fast
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible

[Tasks]
; Ticked by default; the person installing can untick it.
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Shortcuts:"

[Files]
Source: "dist\LungDensitySeg\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[InstallDelete]
; Remove files of an older version before installing the new one.
Type: filesandordirs; Name: "{app}\_internal"

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\LungDensitySeg.exe"; IconFilename: "{app}\LungDensitySeg.exe"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\LungDensitySeg.exe"; IconFilename: "{app}\LungDensitySeg.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\LungDensitySeg.exe"; Description: "Start {#AppName} now"; Flags: nowait postinstall skipifsilent
