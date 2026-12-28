; HX Edit Unbound's setup file (docs/INSTALLER.md). Built by src/build-windows.py, which gives Version, Numbers and Stage.
; Installs for this user only (no administrator), a new folder per version; current.txt is written last, so a setup that
; stops half-way leaves the version before it as it was. The same file is the first install and every update.
#ifndef Version
  #error Build this with src/build-windows.py
#endif
#ifndef Compression
  #define Compression "lzma2/max"
#endif
#define Name "HX Edit Unbound"

[Setup]
AppId={{6B0E5B0C-7C1D-4F0B-9C39-0D5C1B7C2E55}
AppName={#Name}
AppVersion={#Version}
AppVerName={#Name} {#Version}
AppPublisher=HX Unbound
AppPublisherURL=https://github.com/Suddl3/hx-edit-unbound
VersionInfoVersion={#Numbers}.0
DefaultDirName={localappdata}\Programs\{#Name}
DisableDirPage=yes
DisableProgramGroupPage=yes
UsePreviousAppDir=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
OutputBaseFilename=HX-Edit-Unbound-Setup-{#Version}
SetupIconFile=..\src\hx-edit-unbound.ico
UninstallDisplayIcon={app}\{#Name}.exe
UninstallDisplayName={#Name}
WizardStyle=modern
Compression={#Compression}
SolidCompression=yes
CloseApplications=no
RestartApplications=no

[Tasks]
Name: desktopicon; Description: "Put a shortcut on the desktop"

[InstallDelete]
; (this version again, over itself: a repair starts clean)
Type: filesandordirs; Name: "{app}\versions\{#Version}"

[Files]
Source: "{#Stage}\versions\{#Version}\*"; DestDir: "{app}\versions\{#Version}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "{#Stage}\{#Name}.exe"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\{#Name}\{#Name}"; Filename: "{app}\{#Name}.exe"
Name: "{autoprograms}\{#Name}\Go back to the previous version"; Filename: "{app}\{#Name}.exe"; Parameters: "--go-back"
Name: "{autodesktop}\{#Name}"; Filename: "{app}\{#Name}.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\{#Name}.exe"; Description: "Start {#Name}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
; (only what this setup and the editor put here; captures and settings are in HX Edit NAM and stay)
Type: filesandordirs; Name: "{app}\versions"
Type: files; Name: "{app}\current.txt"
Type: files; Name: "{app}\previous.txt"
Type: dirifempty; Name: "{app}"

[Code]
const
  Launch = 'Local\HXEditUnboundLauncher';     { start-hx-edit-nam.pyw LAUNCH_LOCK: held while the editor runs }

var
  Done: Boolean;

{ An update starts this file as the editor's last act, so its lock is about to go: up to four minutes (the launcher's
  own work with the Floor at the close can take three). Started by hand, the player is asked to close the editor. }
function EditorClosed(Silent: Boolean): Boolean;
var
  Waited: Integer;
begin
  Waited := 0;
  while CheckForMutexes(Launch) do
  begin
    if Silent then
    begin
      if Waited >= 240000 then begin Result := False; exit; end;
      Sleep(250);
      Waited := Waited + 250;
    end
    else if MsgBox('HX Edit Unbound is open. Close it, then press Retry.', mbInformation, MB_RETRYCANCEL) <> IDRETRY then
    begin
      Result := False;
      exit;
    end;
  end;
  Result := True;
end;

function InitializeSetup: Boolean;
begin
  Result := EditorClosed(WizardSilent);
end;

function InitializeUninstall: Boolean;
begin
  Result := EditorClosed(UninstallSilent);
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  Before: AnsiString;
begin
  if CurStep <> ssPostInstall then exit;
  { the version before this one is kept to go back to; the same version again changes nothing }
  if LoadStringFromFile(ExpandConstant('{app}\current.txt'), Before) and (Trim(String(Before)) <> '{#Version}') then
    SaveStringToFile(ExpandConstant('{app}\previous.txt'), Before, False);
  if not SaveStringToFile(ExpandConstant('{app}\current.txt'), '{#Version}', False) then
    RaiseException('Could not finish the installation in ' + ExpandConstant('{app}') + '.');
  Done := True;
end;

{ An update opens the editor again: the new version, or the one before when this setup did not finish. }
procedure DeinitializeSetup;
var
  Code: Integer;
  Folder: String;
begin
  if ExpandConstant('{param:RELAUNCH|0}') <> '1' then exit;
  if CheckForMutexes(Launch) then exit;
  if Done then Folder := ExpandConstant('{app}') else Folder := ExpandConstant('{param:DIR|}');
  if (Folder <> '') and FileExists(Folder + '\{#Name}.exe') then
    Exec(Folder + '\{#Name}.exe', '', Folder, SW_SHOWNORMAL, ewNoWait, Code);
end;
