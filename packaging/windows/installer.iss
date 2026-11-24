; Inno Setup script — builds OrbitDisplayStudio-Setup.exe from dist\OrbitDisplayStudio.exe
; iscc packaging\windows\installer.iss
#define AppName "Orbit Display Studio"
#define AppVersion "1.0.0"
#ifndef SrcDir
  #define SrcDir "..\..\dist"
#endif

[Setup]
AppId={{7B1E2A44-5C1D-4E8B-9F3A-0D6C0B7A1F21}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher=Antor
AppPublisherURL=https://github.com/ItzmeAntor/orbit-display-studio
AppSupportURL=https://github.com/ItzmeAntor/orbit-display-studio/issues
AppUpdatesURL=https://github.com/ItzmeAntor/orbit-display-studio/releases
AppCopyright=Copyright (C) 2026 Antor
VersionInfoVersion=1.0.0.0
VersionInfoCompany=Antor
VersionInfoDescription=Orbit Display Studio Setup
SetupIconFile=orbit.ico
DefaultDirName={autopf}\Orbit Display Studio
DefaultGroupName={#AppName}
OutputBaseFilename=OrbitDisplayStudio-{#AppVersion}-Setup
OutputDir={#SrcDir}
Compression=lzma2
SolidCompression=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
WizardStyle=modern
UninstallDisplayIcon={app}\OrbitDisplayStudio.exe
LicenseFile=..\..\LICENSE

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; Flags: unchecked
Name: "autostart"; Description: "Start Orbit in the tray when I sign in"; Flags: unchecked

[Files]
Source: "{#SrcDir}\OrbitDisplayStudio.exe"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\OrbitDisplayStudio.exe"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\OrbitDisplayStudio.exe"; Tasks: desktopicon
Name: "{userstartup}\{#AppName}"; Filename: "{app}\OrbitDisplayStudio.exe"; Parameters: "--minimized"; Tasks: autostart

[Run]
Filename: "{app}\OrbitDisplayStudio.exe"; Description: "Launch {#AppName}"; Flags: nowait postinstall skipifsilent
