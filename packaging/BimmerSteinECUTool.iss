#ifndef AppVersion
  #define AppVersion "0.1.0b22"
#endif
#ifndef AppDisplayVersion
  #define AppDisplayVersion "0.1.0 Beta 22"
#endif
#ifndef AppNumericVersion
  #define AppNumericVersion "0.1.0.22"
#endif
#ifndef SourceDir
  #define SourceDir "..\release\BimmerStein-ECU-Tool-0.1.0b22-Windows-x64"
#endif
#ifndef OutputDir
  #define OutputDir "..\release"
#endif
#ifndef Architecture
  #define Architecture "x64"
#endif
#define SetupAppName "BimmerStein ECU Tool"
; Keep the existing public application's identity and saved install location.
#define SetupAppId "{{2FB57080-7F5F-4C36-B723-55377DC11A55}"
#define SetupInstallDirName "BimmerStein ECU Tool"
#define InstallerDescription "BimmerStein ECU Tool Installer"

[Setup]
AppId={#SetupAppId}
AppName={#SetupAppName}
AppVersion={#AppVersion}
AppVerName={#SetupAppName} {#AppDisplayVersion}
AppPublisher=CAATZ
AppPublisherURL=https://github.com/CAATZ/BimmerStein-ECU-Tool
AppSupportURL=https://github.com/CAATZ/BimmerStein-ECU-Tool/issues
AppUpdatesURL=https://github.com/CAATZ/BimmerStein-ECU-Tool/releases
VersionInfoVersion={#AppNumericVersion}
VersionInfoCompany=CAATZ
VersionInfoDescription={#InstallerDescription}
VersionInfoProductName={#SetupAppName}
VersionInfoProductVersion={#AppNumericVersion}
DefaultDirName={localappdata}\Programs\{#SetupInstallDirName}
DefaultGroupName={#SetupAppName}
PrivilegesRequired=lowest
MinVersion=10.0
#if Architecture == "x64"
ArchitecturesAllowed=x64compatible
#else
ArchitecturesAllowed=x86compatible
#endif
ArchitecturesInstallIn64BitMode=x64compatible
DisableProgramGroupPage=yes
OutputDir={#OutputDir}
OutputBaseFilename=BimmerStein-ECU-Tool-{#AppVersion}-Windows-{#Architecture}-Setup
SetupIconFile=..\assets\bimmerstein_ecu_tool.ico
UninstallDisplayIcon={app}\BimmerStein ECU Tool.ico
LicenseFile={#SourceDir}\LICENSE.txt
ShowLanguageDialog=yes
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern
AppMutex=Global\BimmerSteinECUToolRunning
CloseApplications=no
RestartApplications=no
SetupLogging=yes

[Languages]
Name: "en"; MessagesFile: "compiler:Default.isl"; InfoBeforeFile: "{#SourceDir}\RELEASE_NOTES.md"
Name: "esMX"; MessagesFile: "compiler:Languages\Spanish.isl"; InfoBeforeFile: "{#SourceDir}\languages\es-MX\RELEASE_NOTES.md"
Name: "frFR"; MessagesFile: "compiler:Languages\French.isl"; InfoBeforeFile: "{#SourceDir}\languages\fr-FR\RELEASE_NOTES.md"

[LangOptions]
esMX.LanguageName=Spanish
esMX.LanguageID=$080A
frFR.LanguageName=French
frFR.LanguageID=$040C

[CustomMessages]
en.DesktopShortcut=Create a desktop shortcut
esMX.DesktopShortcut=Crear un acceso directo en el escritorio
frFR.DesktopShortcut=Créer un raccourci sur le bureau
en.AdditionalShortcuts=Additional shortcuts:
esMX.AdditionalShortcuts=Accesos directos adicionales:
frFR.AdditionalShortcuts=Raccourcis supplémentaires :
en.LaunchTool=Launch %1
esMX.LaunchTool=Abrir %1
frFR.LaunchTool=Lancer %1

[Tasks]
Name: "desktopicon"; Description: "{cm:DesktopShortcut}"; GroupDescription: "{cm:AdditionalShortcuts}"; Flags: unchecked

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\assets\bimmerstein_ecu_tool.ico"; DestDir: "{app}"; DestName: "BimmerStein ECU Tool.ico"; Flags: ignoreversion

[Icons]
Name: "{group}\{#SetupAppName}"; Filename: "{app}\BimmerStein ECU Tool.exe"; WorkingDir: "{app}"; IconFilename: "{app}\BimmerStein ECU Tool.ico"
Name: "{autodesktop}\{#SetupAppName}"; Filename: "{app}\BimmerStein ECU Tool.exe"; WorkingDir: "{app}"; IconFilename: "{app}\BimmerStein ECU Tool.ico"; Tasks: desktopicon

[UninstallDelete]
Type: filesandordirs; Name: "{app}\plugins\__pycache__"

[Run]
Filename: "{app}\BimmerStein ECU Tool.exe"; Description: "{cm:LaunchTool,{#SetupAppName}}"; Flags: nowait postinstall skipifsilent

[Code]
var
  InstallGuard: THandle;

function CreateMutexW(Attributes: Integer; InitialOwner: Boolean; Name: string): THandle;
  external 'CreateMutexW@kernel32.dll stdcall';
function CloseHandle(Handle: THandle): Boolean;
  external 'CloseHandle@kernel32.dll stdcall';

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  Result := '';
  if InstallGuard = 0 then
    InstallGuard := CreateMutexW(0, False, 'Global\BimmerSteinECUToolInstalling');
  if (InstallGuard = 0) or CheckForMutexes('Global\BimmerSteinECUToolRunning') then
    Result := 'Close BimmerStein ECU Tool before installing.';
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if (CurStep = ssPostInstall) and (InstallGuard <> 0) then begin
    CloseHandle(InstallGuard);
    InstallGuard := 0;
  end;
end;
