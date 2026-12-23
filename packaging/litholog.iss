; One-file installer for LithoLog Studio (Inno Setup 6).
; Build:  ISCC.exe /DAppVersion=6.0.1 packaging\litholog.iss      after PyInstaller has filled dist\LithoLogStudio
#ifndef AppVersion
  #error Give the version: ISCC /DAppVersion=x.y.z packaging\litholog.iss
#endif

[Setup]
AppId={{6E0B6C0E-3B0B-4C55-9C0F-2A9B7A4D61C8}
AppName=LithoLog Studio
AppVersion={#AppVersion}
AppVerName=LithoLog Studio {#AppVersion}
AppPublisher=LithoLog
AppPublisherURL=https://github.com/Geopromilton/litholog
AppSupportURL=https://github.com/Geopromilton/litholog/issues
VersionInfoVersion={#AppVersion}
VersionInfoDescription=LithoLog Studio installer
; For the current user, so no administrator is needed. The first window offers "for all users" too.
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
DefaultDirName={autopf}\LithoLog Studio
DefaultGroupName=LithoLog Studio
DisableProgramGroupPage=yes
DisableDirPage=auto
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
SourceDir=..
OutputDir=dist
OutputBaseFilename=LithoLog-Studio-{#AppVersion}-Setup
Compression=lzma2/max
SolidCompression=yes
LZMANumBlockThreads=4
WizardStyle=modern
SetupIconFile=packaging\litholog.ico
WizardImageFile=packaging\installer_side_100.bmp,packaging\installer_side_150.bmp,packaging\installer_side_200.bmp
WizardSmallImageFile=packaging\installer_corner_100.bmp,packaging\installer_corner_150.bmp,packaging\installer_corner_200.bmp
UninstallDisplayIcon={app}\LithoLogStudio.exe
UninstallDisplayName=LithoLog Studio
CloseApplications=yes
RestartApplications=no

[Tasks]
Name: desktopicon; Description: "Put a shortcut on the desktop"

[InstallDelete]
; An update replaces the program files, so none of an older version stays behind.
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "dist\LithoLogStudio\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "packaging\litholog.ico"; DestDir: "{app}"; Flags: ignoreversion
Source: "docs\LithoLog_Studio_User_Manual.pdf"; DestDir: "{app}"; Flags: ignoreversion
Source: "LICENSE"; DestDir: "{app}"; DestName: "LICENSE.txt"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\LithoLog Studio"; Filename: "{app}\LithoLogStudio.exe"; WorkingDir: "{app}"; IconFilename: "{app}\litholog.ico"; AppUserModelID: "LithoLog.Studio"
Name: "{autodesktop}\LithoLog Studio"; Filename: "{app}\LithoLogStudio.exe"; WorkingDir: "{app}"; IconFilename: "{app}\litholog.ico"; AppUserModelID: "LithoLog.Studio"; Tasks: desktopicon

[Run]
Filename: "{app}\LithoLogStudio.exe"; Description: "Start LithoLog Studio"; Flags: nowait postinstall skipifsilent
