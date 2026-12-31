; Inno Setup script — builds OrbitDisplayStudio-Setup.exe from dist\OrbitDisplayStudio.exe
; iscc packaging\windows\installer.iss
#define AppName "Orbit Display Studio"
#define AppVersion "1.3.0"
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
VersionInfoVersion=1.3.0.0
VersionInfoCompany=Antor
VersionInfoDescription=Orbit Display Studio Setup
SetupIconFile=orbit.ico
DefaultDirName={autopf}\Orbit Display Studio
DefaultGroupName={#AppName}
OutputBaseFilename=OrbitDisplayStudio-{#AppVersion}-Setup
OutputDir={#SrcDir}
Compression=lzma2
SolidCompression=yes
PrivilegesRequired=admin
WizardStyle=modern
UninstallDisplayIcon={app}\OrbitDisplayStudio.exe
LicenseFile=..\..\LICENSE

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; Flags: unchecked
Name: "autostart"; Description: "Start Orbit in the tray when I sign in (no admin prompt each time)"; Flags: unchecked

[Files]
Source: "{#SrcDir}\OrbitDisplayStudio.exe"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\OrbitDisplayStudio.exe"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\OrbitDisplayStudio.exe"; Tasks: desktopicon

[Run]
; Unticked in a newer setup: remove the task an earlier setup made.
Filename: "{sys}\schtasks.exe"; Parameters: "/Delete /F /TN ""Orbit Display Studio"""; Flags: runhidden; Tasks: not autostart
; Orbit needs admin rights; a scheduled task with highest privileges starts it at sign-in without a UAC prompt.
Filename: "{sys}\schtasks.exe"; Parameters: "/Create /F /RL HIGHEST /SC ONLOGON /DELAY 0000:15 /TN ""Orbit Display Studio"" /TR ""\""{app}\OrbitDisplayStudio.exe\"" --minimized"""; Flags: runhidden; Tasks: autostart
; By default Windows stops scheduled tasks when a laptop is unplugged, and after 3 days.
Filename: "{sys}\WindowsPowerShell\v1.0\powershell.exe"; Parameters: "-NoProfile -NonInteractive -Command ""Set-ScheduledTask -TaskName 'Orbit Display Studio' -Settings (New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit ([TimeSpan]::Zero))"""; Flags: runhidden; Tasks: autostart
Filename: "{app}\OrbitDisplayStudio.exe"; Description: "Launch {#AppName}"; Flags: nowait postinstall skipifsilent

[UninstallRun]
Filename: "{sys}\schtasks.exe"; Parameters: "/Delete /F /TN ""Orbit Display Studio"""; Flags: runhidden; RunOnceId: "RemoveOrbitTask"
