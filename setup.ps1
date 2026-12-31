<#
.SYNOPSIS
  Sets up HX Edit Unbound on this PC, once. Safe to run again: it skips what is already done.

.DESCRIPTION
  Checks Windows (64-bit), the official HX Edit 3.82, Python 3.10+ (64-bit) and Git; puts the converter
  (andreidevs/helix-lt-nam, a fixed commit) next to this folder; makes the Python environment (.venv) with the
  packages the editor needs; offers the sharper gear pictures; asks once for your TONE3000 Publishable Key.
  Puts the Floor tools (Suddl3/hx-unbound-floor, the commit this editor was tested with) next to this folder, and
  the link bridge file for the live look in link-bridge\ (used only when the live look is turned on).
  HX Edit itself is never copied or changed here: each launch makes its own copy from your install.

.PARAMETER Art
  yes / no: download the art pack without asking. Default: ask.
.PARAMETER ArtTag
  The release the art pack comes from. Default: gear-art-2026-11-22.
.PARAMETER Key
  Your TONE3000 Publishable Key (starts with t3k_pub_), saved without asking. "skip" leaves it out. Default: ask.
.PARAMETER LinkBridge
  yes / no: download the link bridge file (WinUSB.dll, about 80 KB) for the live look. It is used only when the
  live look is turned on (docs\FLOOR-SETUP.md, "Live look"). Default: yes.

.EXAMPLE
  .\setup.ps1
.EXAMPLE
  .\setup.ps1 -Art no -Key skip
#>
[CmdletBinding()]
param(
  [ValidateSet('ask', 'yes', 'no')][string]$Art = 'ask',
  [string]$ArtTag = 'gear-art-2026-11-22',
  [string]$Key = '',
  [ValidateSet('yes', 'no')][string]$LinkBridge = 'yes'
)

# (each step checks its own outcome: with 'Stop', Windows PowerShell 5.1 turns anything a program writes to its error
# output into a failure, even when it is redirected and the program succeeds)
$ErrorActionPreference = 'Continue'
$Here = Split-Path -Parent $MyInvocation.MyCommand.Path
$HxEditHash = 'f7faac4996164f9039c9ae3ca8d85cd135c5bceae8a511c8921a1244046cab66'   # HX Edit 3.82 (src\nam_catalog.py)
$ConverterRepo = 'https://github.com/andreidevs/helix-lt-nam.git'
$ConverterCommit = 'c94834768546393420692794fdbb27c9cc31d718'
$Packages = @('frida==17.5.2', 'msgpack==1.2.4', 'numpy', 'pillow==13.0.0', 'sounddevice==0.5.6', 'soundfile==0.14.0',
              'pyusb==1.3.1', 'libusb-package==1.0.30.1', 'truststore==0.10.5')
$FloorToolsRepo = 'https://github.com/Suddl3/hx-unbound-floor.git'   # Send to Floor's tools (helix-floor/floor/auto)
# The Floor tools this editor was tested with: a commit on hx-unbound-floor main. A release changes only this line.
# A new checkout is put on it, an older one is brought up to it, a newer one is left as it is (step 5b).
$FloorToolsCommit = '83c44fd8aaee01d3dd557f4a5e81b4c13079922b'
# The release whose WinUSB.dll is the link bridge (step 5c); the file must have src\link_proxy.py's PINNED SHA-256.
$LinkBridgeTag = 'link-bridge-2026-12-07'
$ArtRepo = 'https://github.com/Suddl3/hx-edit-unbound'
$ArtPacks = @('helix-gear-art', 'nam-gear-art', 'focus-backgrounds')
$ArtFolders = @('helix-gear-art\full', 'nam-gear-art\full', 'focus-backgrounds\sources')
$SettingsFolder = Join-Path $env:LOCALAPPDATA 'HX Edit NAM'
$KeyFile = Join-Path $SettingsFolder 'tone3000-publishable-key'

function Say([string]$text) { Write-Host $text }
function Done([string]$text) { Write-Host "  OK  $text" -ForegroundColor Green }
function Skip([string]$text) { Write-Host "  --  $text" -ForegroundColor DarkGray }
function Stop-Setup([string]$text) {
  Write-Host ''
  Write-Host $text -ForegroundColor Yellow
  Write-Host 'Nothing else was changed. Run .\setup.ps1 again once that is done.'
  exit 1
}
# A file's SHA-256, through .NET rather than Get-FileHash: Windows PowerShell started from PowerShell 7 inherits 7's
# PSModulePath, whose first Microsoft.PowerShell.Utility is 7's own, and Get-FileHash (a function of 5.1's copy of that
# module) is then not found.
function Get-Sha256([string]$path) {
  $full = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($path)
  $sha = [System.Security.Cryptography.SHA256]::Create()
  $stream = [System.IO.File]::OpenRead($full)
  try { return [BitConverter]::ToString($sha.ComputeHash($stream)).Replace('-', '').ToLowerInvariant() }
  finally { $stream.Dispose(); $sha.Dispose() }
}
function Ask-YesNo([string]$question) {
  $answer = Read-Host "$question [y/N]"
  return $answer -match '^(y|yes)$'
}

Say 'Setting up HX Edit Unbound'
Say ''

# 1. Windows, 64-bit
if (-not [Environment]::Is64BitOperatingSystem) {
  Stop-Setup 'HX Edit Unbound needs 64-bit Windows 10 or 11.'
}
Done 'Windows is 64-bit'

# 2. The official HX Edit 3.82, in its default folder (or HX_EDIT_SOURCE_DIRECTORY)
$ProgramFiles86 = ${env:ProgramFiles(x86)}
if (-not $ProgramFiles86) { $ProgramFiles86 = 'C:\Program Files (x86)' }
$HxEditFolder = Join-Path $ProgramFiles86 'Line6\HX Edit'
if ($env:HX_EDIT_SOURCE_DIRECTORY) { $HxEditFolder = $env:HX_EDIT_SOURCE_DIRECTORY }
$HxEditExe = Join-Path $HxEditFolder 'HX Edit.exe'
if (-not (Test-Path -LiteralPath $HxEditExe)) {
  Stop-Setup ("HX Edit was not found in $HxEditFolder. Install the official Line 6 HX Edit 3.82 " +
              '(line6.com/software) in its default folder, then run setup again.')
}
$found = Get-Sha256 $HxEditExe
if ($found -ne $HxEditHash) {
  Stop-Setup ("The HX Edit in $HxEditFolder is not version 3.82. HX Edit Unbound works only with HX Edit 3.82: " +
              'install that version from line6.com/software, then run setup again.')
}
Done "HX Edit 3.82 found in $HxEditFolder"

# 3. Python 3.10 or newer, 64-bit, through the Python launcher "py"
$py = Get-Command py -ErrorAction SilentlyContinue
if (-not $py) {
  Stop-Setup ('Python was not found. Install Python 3.10 or newer (64-bit) from https://www.python.org/downloads/windows/ ' +
              '(keep "py launcher" ticked), then run setup again.')
}
$pyInfo = & py -3 -c "import struct, sys; print('%d.%d %d' % (sys.version_info[0], sys.version_info[1], struct.calcsize('P') * 8))" 2>$null
if ($LASTEXITCODE -ne 0 -or -not $pyInfo) {
  Stop-Setup 'Python 3 did not start. Install Python 3.10 or newer (64-bit) from https://www.python.org/downloads/windows/.'
}
$version, $bits = ($pyInfo | Select-Object -Last 1).Trim().Split(' ')
$major, $minor = $version.Split('.') | ForEach-Object { [int]$_ }
if ($major -lt 3 -or ($major -eq 3 -and $minor -lt 10) -or $bits -ne '64') {
  Stop-Setup ("Python $version ($bits-bit) is too old or not 64-bit. Install Python 3.10 or newer (64-bit) from " +
              'https://www.python.org/downloads/windows/, then run setup again.')
}
Done "Python $version (64-bit)"

# 4. Git
if (-not (Get-Command git -ErrorAction SilentlyContinue)) {
  Stop-Setup 'Git was not found. Install Git from https://git-scm.com/download/win, then run setup again.'
}
Done 'Git found'

# 5. The converter: andreidevs/helix-lt-nam next to this folder, at the commit this editor is made for
$Converter = Join-Path (Split-Path -Parent $Here) 'helix-lt-nam'
if (Test-Path -LiteralPath (Join-Path $Converter '.git')) {
  $at = (& git -C $Converter rev-parse HEAD 2>$null)
  if ($at -eq $ConverterCommit) { Skip "The converter is already there ($Converter, commit $($at.Substring(0, 7)))" }
  else {
    Skip ("The converter is already there ($Converter) on commit $at; left as it is. " +
          "This editor is made for commit $($ConverterCommit.Substring(0, 7)).")
  }
} elseif (Test-Path -LiteralPath $Converter) {
  Stop-Setup "There is a folder $Converter that is not a Git checkout. Move it away, then run setup again."
} else {
  Say "  ..  Getting the converter (helix-lt-nam) into $Converter"
  & git clone --quiet $ConverterRepo $Converter
  if ($LASTEXITCODE -ne 0) { Stop-Setup 'Getting helix-lt-nam from GitHub failed. Check the internet connection.' }
  & git -C $Converter -c advice.detachedHead=false checkout --quiet $ConverterCommit
  if ($LASTEXITCODE -ne 0) { Stop-Setup "helix-lt-nam has no commit $ConverterCommit." }
  Done "The converter is in $Converter (commit $($ConverterCommit.Substring(0, 7)))"
}

# 5b. The Floor tools: Suddl3/hx-unbound-floor next to this folder (Send to Floor and the live look; floor_send.py finds
# it there), at $FloorToolsCommit or newer. (The editor asks the tools' own contract, helix-floor/floor/store_input.py
# CONTRACT, before each use and leaves out what older tools can't do, so a checkout that can't be brought up to date
# still works as far as it can.)
$FloorTools = Join-Path (Split-Path -Parent $Here) 'hx-unbound-floor'
$FloorToolsShort = $FloorToolsCommit.Substring(0, 7)
$FloorToolsContract = 7          # the highest store_input.py CONTRACT this editor uses (src/floor_send.py BLOCKS_CONTRACT)
function Test-FloorToolsPin {
  & git -C $FloorTools merge-base --is-ancestor $FloorToolsCommit HEAD 2>$null
  return $LASTEXITCODE -eq 0
}
function Test-FloorToolsHavePin {
  & git -C $FloorTools cat-file -e "$FloorToolsCommit^{commit}" 2>$null
  return $LASTEXITCODE -eq 0
}
function Get-FloorToolsContract {
  $file = Join-Path $FloorTools 'helix-floor\floor\store_input.py'
  $found = Select-String -LiteralPath $file -Pattern '^CONTRACT = (\d+)' -ErrorAction SilentlyContinue | Select-Object -First 1
  if ($found) { return [int]$found.Matches[0].Groups[1].Value }
  return 0
}
if (Test-Path -LiteralPath (Join-Path $FloorTools '.git')) {
  # (setup before v0.9.0 cloned with --depth 1. A shallow checkout lacks the history between its tip and the pin, so it
  # can't tell older from newer until that history is fetched)
  if (-not (Test-FloorToolsPin) -and (& git -C $FloorTools rev-parse --is-shallow-repository 2>$null) -eq 'true') {
    Say "  ..  Getting the history of the Floor tools in $FloorTools, to compare them with commit $FloorToolsShort"
    & git -C $FloorTools fetch --quiet --unshallow origin 2>$null
  }
  if (Test-FloorToolsPin) {
    $at = (& git -C $FloorTools rev-parse HEAD 2>$null)
    if ($at -eq $FloorToolsCommit) { Skip "The Floor tools are already there ($FloorTools, commit $FloorToolsShort)" }
    else {
      Skip ("The Floor tools are already there ($FloorTools) on commit $($at.Substring(0, 7)), newer than this " +
            "editor's $FloorToolsShort; left as they are.")
    }
  } else {
    Say "  ..  Bringing the Floor tools in $FloorTools up to commit $FloorToolsShort"
    & git -C $FloorTools fetch --quiet origin 2>$null
    if (-not (Test-FloorToolsHavePin)) {
      Say ("  !!  Could not get commit $FloorToolsShort of the Floor tools from GitHub (no internet?), so $FloorTools " +
           "was left as it is. Its tools are contract $(Get-FloorToolsContract); this editor uses up to " +
           "$FloorToolsContract and leaves out what they can't do. Run setup again when online.")
    } else {
      $branch = (& git -C $FloorTools symbolic-ref --quiet --short HEAD 2>$null)
      if ($branch) { & git -C $FloorTools merge --quiet --ff-only $FloorToolsCommit 2>$null }
      else { & git -C $FloorTools -c advice.detachedHead=false checkout --quiet $FloorToolsCommit 2>$null }
      if ($LASTEXITCODE -eq 0 -and (Test-FloorToolsPin)) {
        Done "The Floor tools are up to date ($FloorTools, commit $FloorToolsShort)"
      } else {
        Say ("  !!  Could not bring $FloorTools to commit ${FloorToolsShort}: it has commits or changes of its own, or " +
             "is on another branch. It was left as it is. Its tools are contract $(Get-FloorToolsContract); this " +
             "editor uses up to $FloorToolsContract and leaves out what they can't do.")
      }
    }
  }
} elseif (Test-Path -LiteralPath $FloorTools) {
  Say "  !!  There is a folder $FloorTools that is not a Git checkout; Send to Floor will not find its tools there."
} else {
  Say "  ..  Getting the Floor tools (hx-unbound-floor) into $FloorTools"
  & git clone --quiet --filter=blob:none $FloorToolsRepo $FloorTools 2>$null
  if ($LASTEXITCODE -eq 0) { & git -C $FloorTools -c advice.detachedHead=false checkout --quiet $FloorToolsCommit 2>$null }
  if ($LASTEXITCODE -ne 0) { Say '  !!  Getting hx-unbound-floor failed: Send to Floor will not work until setup runs again.' }
  else { Done "The Floor tools are in $FloorTools (commit $FloorToolsShort)" }
}

# 5c. The link bridge file, link-bridge\WinUSB.dll, for the live look (docs\FLOOR-SETUP.md, "Live look"). A launch uses
# it only when settings.json "linkBridge" is true, and only this exact build: its SHA-256 must be src\link_proxy.py's
# PINNED, checked here and again at each launch. Without it everything else works as before.
$LinkBridgeFile = Join-Path $Here 'link-bridge\WinUSB.dll'
$LinkBridgeHash = $null
$pinned = Select-String -LiteralPath (Join-Path $Here 'src\link_proxy.py') -Pattern "^PINNED = '([0-9a-f]{64})'" -ErrorAction SilentlyContinue |
  Select-Object -First 1
if ($pinned) { $LinkBridgeHash = $pinned.Matches[0].Groups[1].Value }
if ($LinkBridge -eq 'no') { Skip 'No link bridge file (-LinkBridge no): the live look stays off' }
elseif (-not $LinkBridgeHash) { Say '  !!  src\link_proxy.py names no link bridge build: the live look stays off.' }
elseif ((Test-Path -LiteralPath $LinkBridgeFile) -and (Get-Sha256 $LinkBridgeFile) -eq $LinkBridgeHash) {
  Skip 'The link bridge file is already there'
} else {
  New-Item -ItemType Directory -Force -Path (Split-Path -Parent $LinkBridgeFile) | Out-Null
  $download = "$LinkBridgeFile.download"
  $previous = $ProgressPreference; $ProgressPreference = 'SilentlyContinue'
  try {
    Say "  ..  Downloading the link bridge file (WinUSB.dll, $LinkBridgeTag)"
    Invoke-WebRequest -UseBasicParsing "$ArtRepo/releases/download/$LinkBridgeTag/WinUSB.dll" -OutFile $download -ErrorAction Stop
    $got = Get-Sha256 $download
    if ($got -ne $LinkBridgeHash) { throw "its SHA-256 is $got, not the expected $LinkBridgeHash" }
    Move-Item -Force -LiteralPath $download -Destination $LinkBridgeFile -ErrorAction Stop
    Done "The link bridge file is in $LinkBridgeFile (used only when the live look is turned on)"
  } catch {
    Say ("  !!  The link bridge file was not kept ($($_.Exception.Message)). Everything else works; the live look " +
         'stays off until setup runs again.')
  } finally {
    $ProgressPreference = $previous
    Remove-Item -LiteralPath $download -Force -ErrorAction SilentlyContinue
  }
}

# 6. The Python environment (.venv) and its packages
$Venv = Join-Path $Here '.venv'
$VenvPython = Join-Path $Venv 'Scripts\python.exe'
if (-not (Test-Path -LiteralPath $VenvPython)) {
  Say '  ..  Making the Python environment (.venv)'
  & py -3 -m venv $Venv
  if ($LASTEXITCODE -ne 0) { Stop-Setup 'Python could not make the environment in .venv.' }
}
& $VenvPython -c "import frida, msgpack, numpy, PIL, sounddevice, soundfile, usb, libusb_package; assert frida.__version__ == '17.5.2'" 2>$null
if ($LASTEXITCODE -eq 0) { Skip 'The Python packages are already installed' }
else {
  Say '  ..  Installing the Python packages (a minute or two)'
  & $VenvPython -m pip install --quiet --disable-pip-version-check @Packages
  if ($LASTEXITCODE -ne 0) { Stop-Setup 'Installing the Python packages failed. Check the internet connection.' }
  Done 'Python packages installed'
}

# 7. The art pack (optional: without it the Workbench uses the smaller pictures that come with the editor)
$ArtRoot = Join-Path $Here 'art'
$haveArt = $true
foreach ($folder in $ArtFolders) { if (-not (Test-Path -LiteralPath (Join-Path $ArtRoot $folder))) { $haveArt = $false } }
if ($haveArt) { Skip 'The art pack is already there' }
else {
  $want = $Art -eq 'yes'
  if ($Art -eq 'ask') { $want = Ask-YesNo 'Download the sharper gear pictures and scenes (about 210 MB)?' }
  if ($want) {
    New-Item -ItemType Directory -Force -Path $ArtRoot | Out-Null
    $previous = $ProgressPreference; $ProgressPreference = 'SilentlyContinue'
    try {
      foreach ($pack in $ArtPacks) {
        $zip = Join-Path $env:TEMP "$pack.zip"
        Say "  ..  Downloading $pack"
        Invoke-WebRequest -UseBasicParsing "$ArtRepo/releases/download/$ArtTag/$pack.zip" -OutFile $zip -ErrorAction Stop
        Expand-Archive -LiteralPath $zip -DestinationPath $ArtRoot -Force -ErrorAction Stop
        Remove-Item -LiteralPath $zip -Force -ErrorAction SilentlyContinue
      }
    } catch {
      Stop-Setup "The art pack could not be downloaded ($($_.Exception.Message)). The editor works without it."
    } finally { $ProgressPreference = $previous }
    Done "Art pack ($ArtTag) in $ArtRoot"
  } else { Skip 'No art pack (run setup again to get it later)' }
}

# 8. The TONE3000 Publishable Key, saved once (T3K_PUBLISHABLE_KEY still wins when it is set)
function Test-PublishableKey([string]$value) { return $value -match '^t3k_pub_\S+$' }
if ($Key -eq 'skip') { Skip 'TONE3000 key left out' }
elseif ($Key) {
  if (-not (Test-PublishableKey $Key)) { Stop-Setup 'That is not a TONE3000 Publishable Key: it starts with t3k_pub_. Never use a Secret Key.' }
  New-Item -ItemType Directory -Force -Path $SettingsFolder | Out-Null
  [IO.File]::WriteAllText($KeyFile, $Key, (New-Object Text.UTF8Encoding $false))
  Done 'TONE3000 key saved'
} elseif (Test-Path -LiteralPath $KeyFile) { Skip 'A TONE3000 key is already saved' }
else {
  Say ''
  Say 'TONE3000 (optional): to browse and preview tones from TONE3000, paste your own Publishable Key.'
  Say 'It is on tone3000.com under Settings > API Keys and starts with t3k_pub_. Never paste a Secret Key.'
  while ($true) {
    $entered = (Read-Host 'Publishable Key (press Enter to skip)').Trim()
    if (-not $entered) { Skip 'TONE3000 key left out (run setup again to add it)'; break }
    if (Test-PublishableKey $entered) {
      New-Item -ItemType Directory -Force -Path $SettingsFolder | Out-Null
      [IO.File]::WriteAllText($KeyFile, $entered, (New-Object Text.UTF8Encoding $false))
      Done 'TONE3000 key saved'
      break
    }
    Say 'That is not a Publishable Key (it starts with t3k_pub_). Try again, or press Enter to skip.'
  }
}

Say ''
Say 'Setup is done. Start HX Edit Unbound with:  .\start.ps1'
