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
; the Workbench's look: one Install page, the progress, the end (InitializeWizard below lays them out)
WizardStyle=modern dark hidebevels
WizardBackColor=#0c0d10
WizardBackImageFile=..\src\unbound-backdrop.png
WizardImageFile=
WizardSmallImageFile=
DefaultDialogFontName=Bahnschrift
DisableWelcomePage=no
DisableReadyPage=yes
Compression={#Compression}
SolidCompression=yes
CloseApplications=no
RestartApplications=no

[LangOptions]
WelcomeFontName=Bahnschrift
WelcomeFontSize=17

[Messages]
SetupAppTitle={#Name}
SetupWindowTitle={#Name}
UninstallAppTitle={#Name}
UninstallAppFullTitle=Uninstall {#Name}
WelcomeLabel1=Install {#Name}
WelcomeLabel2=Version {#Version}%n%nNAM captures, TONE3000 and a new layout for HX Edit and your Helix Floor.%n%nIt needs Line 6 HX Edit 3.82, which stays as it is. Your presets and the Floor's firmware are not changed.
FinishedHeadingLabel={#Name} is ready
FinishedLabel=Open it from the Start menu whenever you like.%n%nWhen a newer version is out, the editor shows it and updates when you press Update.
FinishedLabelNoIcons=Open it from the Start menu whenever you like.
ClickNext=
ClickFinish=

[InstallDelete]
; (this version again, over itself: a repair starts clean)
Type: filesandordirs; Name: "{app}\versions\{#Version}"

[Files]
Source: "{#Stage}\versions\{#Version}\*"; DestDir: "{app}\versions\{#Version}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "{#Stage}\{#Name}.exe"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\{#Name}\{#Name}"; Filename: "{app}\{#Name}.exe"
Name: "{autoprograms}\{#Name}\Go back to the previous version"; Filename: "{app}\{#Name}.exe"; Parameters: "--go-back"
Name: "{autodesktop}\{#Name}"; Filename: "{app}\{#Name}.exe"; Check: WantShortcut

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
  Shortcut: TNewCheckBox;
  Heading, Percent: TNewStaticText;
  Track, Fill: TPanel;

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

{ ---- the look: the backdrop's left side is the picture, everything else sits to the right of it ---- }

function Mix(A, B, Part, Whole: Integer): Integer;
begin
  Result := A + (B - A) * Part div Whole;
end;

{ The logo's colours from left to right: violet, blue, teal }
procedure Paint(Picture: TBitmapImage);
var
  X, Half: Integer;
begin
  Picture.Bitmap.Width := Picture.Width;
  Picture.Bitmap.Height := Picture.Height;
  Half := Picture.Width div 2;
  for X := 0 to Picture.Width - 1 do
  begin
    if X < Half then
      Picture.Bitmap.Canvas.Pen.Color := Mix($9b, $5f, X, Half) + Mix($84, $a8, X, Half) * $100 + Mix($f6, $f2, X, Half) * $10000
    else
      Picture.Bitmap.Canvas.Pen.Color := Mix($5f, $3f, X - Half, Half + 1) + Mix($a8, $d3, X - Half, Half + 1) * $100 + Mix($f2, $c8, X - Half, Half + 1) * $10000;
    Picture.Bitmap.Canvas.MoveTo(X, 0);
    Picture.Bitmap.Canvas.LineTo(X, Picture.Height);
  end;
end;

function Bar(Parent: TWinControl; Left, Top, Width, Color: Integer): TPanel;
begin
  Result := TPanel.Create(WizardForm);
  Result.Parent := Parent;
  Result.StyleElements := [];
  Result.ParentBackground := False;
  Result.BevelOuter := bvNone;
  Result.Color := Color;
  Result.SetBounds(Left, Top, Width, ScaleY(6));
end;

procedure Dim(Words: TNewStaticText);
begin
  Words.StyleElements := [seClient, seBorder];
  Words.Font.Color := $aea39d;
end;

{ Windows 11 takes a colour for the title bar and the window's edge (src/window_frame.py); Windows 10 says no, quietly }
function DwmSetWindowAttribute(Window: HWND; Attribute: Cardinal; var Value: Integer; Size: Cardinal): Integer;
external 'DwmSetWindowAttribute@dwmapi.dll stdcall delayload';

procedure Frame(Window: HWND);
var
  Color: Integer;
begin
  try
    Color := $1b1614;
    DwmSetWindowAttribute(Window, 35, Color, 4);
    Color := $382e2a;
    DwmSetWindowAttribute(Window, 34, Color, 4);
  except
  end;
end;

procedure InitializeUninstallProgressForm;
begin
  Frame(UninstallProgressForm.Handle);
end;

{ The desktop shortcut's box is on the first page, and not one of Inno's own tasks: those are not there yet on that page.
  Without a window (an update): only where the shortcut was asked for and still is, so a deleted one does not come back.
  /SHORTCUT=1 or 0 says it on the command line. }
function ShortcutAtStart: Boolean;
var
  Said, Before: String;
begin
  Said := ExpandConstant('{param:SHORTCUT|}');
  Before := GetPreviousData('Shortcut', '');
  if Said <> '' then Result := Said = '1'
  else if WizardSilent then Result := (Before = '1') and FileExists(ExpandConstant('{autodesktop}\{#Name}.lnk'))
  else Result := Before <> '0';
end;

procedure InitializeWizard;
var
  Left, Width, Top: Integer;
  Colours: TBitmapImage;
begin
  Frame(WizardForm.Handle);
  Left := ScaleX(202 + 30);
  Width := WizardForm.ClientWidth - Left - ScaleX(26);
  Top := ScaleY(82);

  WizardForm.WelcomeLabel1.SetBounds(Left, Top, Width, ScaleY(30));
  WizardForm.WelcomeLabel2.SetBounds(Left, Top + ScaleY(38), Width, ScaleY(150));
  Shortcut := TNewCheckBox.Create(WizardForm);
  Shortcut.Parent := WizardForm.WelcomePage;
  Shortcut.Caption := 'Put a shortcut on the desktop';
  Shortcut.SetBounds(Left, Top + ScaleY(196), Width, ScaleY(20));
  Shortcut.Checked := ShortcutAtStart;

  WizardForm.MainPanel.Hide;
  WizardForm.InnerNotebook.SetBounds(Left, Top, Width, ScaleY(220));
  Heading := TNewStaticText.Create(WizardForm);
  Heading.Parent := WizardForm.InstallingPage;
  Heading.Font.Assign(WizardForm.WelcomeLabel1.Font);
  if ExpandConstant('{param:RELAUNCH|0}') = '1' then Heading.Caption := 'Updating to {#Version}' else Heading.Caption := 'Installing';
  WizardForm.StatusLabel.SetBounds(0, ScaleY(40), Width - ScaleX(50), ScaleY(18));
  Percent := TNewStaticText.Create(WizardForm);
  Percent.Parent := WizardForm.InstallingPage;
  Percent.Top := ScaleY(40);
  WizardForm.FilenameLabel.Hide;
  WizardForm.ProgressGauge.Hide;
  Track := Bar(WizardForm.InstallingPage, 0, ScaleY(66), Width, $26201c);
  Fill := Bar(Track, 0, 0, 0, $26201c);
  Colours := TBitmapImage.Create(WizardForm);
  Colours.Parent := Fill;
  Colours.SetBounds(0, 0, Width, ScaleY(6));
  Paint(Colours);

  WizardForm.FinishedHeadingLabel.SetBounds(Left, Top, Width, ScaleY(30));
  WizardForm.FinishedLabel.SetBounds(Left, Top + ScaleY(42), Width, ScaleY(90));
  Dim(WizardForm.WelcomeLabel2);
  Dim(WizardForm.StatusLabel);
  Dim(Percent);
  Dim(WizardForm.FinishedLabel);
end;

procedure CurInstallProgressChanged(Cur, Max: Integer);
begin
  if Max <= 0 then exit;
  { (whole numbers divide to a whole number here: 1.0 first) }
  Fill.Width := Round(1.0 * Track.Width * Cur / Max);
  Percent.Caption := IntToStr(Round(100.0 * Cur / Max)) + '%';
  Percent.Left := Track.Width - Percent.Width;
end;

function WantShortcut: Boolean;
begin
  Result := Shortcut.Checked;
end;

procedure RegisterPreviousData(PreviousDataKey: Integer);
begin
  if Shortcut.Checked then SetPreviousData(PreviousDataKey, 'Shortcut', '1') else SetPreviousData(PreviousDataKey, 'Shortcut', '0');
end;

procedure CurPageChanged(CurPageID: Integer);
begin
  if CurPageID = wpWelcome then
  begin
    WizardForm.NextButton.Caption := '&Install';
    if not WizardSilent then WizardForm.ActiveControl := WizardForm.NextButton;
  end
  else if CurPageID = wpFinished then
  begin
    { (the setup places these itself when the page comes up) }
    WizardForm.FinishedLabel.Top := WizardForm.FinishedHeadingLabel.Top + ScaleY(38);
    WizardForm.RunList.SetBounds(WizardForm.FinishedLabel.Left - ScaleX(4), WizardForm.FinishedHeadingLabel.Top + ScaleY(130), WizardForm.FinishedLabel.Width, ScaleY(30));
    WizardForm.NextButton.Left := WizardForm.CancelButton.Left;
    if not WizardSilent then WizardForm.ActiveControl := WizardForm.NextButton;
  end;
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
