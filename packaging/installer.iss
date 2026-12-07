; Inno Setup script: makes RestaurantManager-Setup.exe from the PyInstaller folder.
; Build the folder first (pyinstaller packaging/restaurant-manager.spec), then: iscc packaging/installer.iss
#define AppVersion "0.1.0"

[Setup]
AppName=Restaurant Manager
AppVersion={#AppVersion}
AppPublisher=Restaurant Manager
DefaultDirName={autopf}\Restaurant Manager
DefaultGroupName=Restaurant Manager
OutputDir=..\dist
OutputBaseFilename=RestaurantManager-Setup-{#AppVersion}
Compression=lzma2
SolidCompression=yes
PrivilegesRequired=lowest
SetupIconFile=icon.ico
UninstallDisplayIcon={app}\RestaurantManager.exe

[Files]
Source: "..\dist\RestaurantManager\*"; DestDir: "{app}"; Flags: recursesubdirs

[Icons]
Name: "{group}\Restaurant Manager"; Filename: "{app}\RestaurantManager.exe"
Name: "{group}\Restaurant Manager (demo data)"; Filename: "{app}\RestaurantManager.exe"; Parameters: "--demo"
Name: "{autodesktop}\Restaurant Manager"; Filename: "{app}\RestaurantManager.exe"

[Run]
Filename: "{app}\RestaurantManager.exe"; Description: "Start Restaurant Manager"; Flags: nowait postinstall skipifsilent
