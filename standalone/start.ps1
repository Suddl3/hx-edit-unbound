<#
.SYNOPSIS
  Starts the standalone editor from this folder.

.PARAMETER Fake
  A folder of presets (0_000.bin ...): no Floor and no USB, a made-up one.

.PARAMETER AppArguments
  Anything else is given to Electron.

.PARAMETER DryRun
  Only show what would be run.

.EXAMPLE
  .\start.ps1
.EXAMPLE
  .\start.ps1 -Fake C:\presets
#>
[CmdletBinding()]
param([string]$Fake, [switch]$DryRun, [Parameter(ValueFromRemainingArguments)][string[]]$AppArguments)

$ErrorActionPreference = 'Stop'
$Here = Split-Path -Parent $MyInvocation.MyCommand.Path
$AppFolder = Join-Path $Here 'app'
$HostScript = Join-Path $Here 'hxhost\main.py'

function Test-Python($exe) {
  if (-not $exe -or -not (Get-Command $exe -ErrorAction SilentlyContinue)) { return $false }
  & $exe -c 'import msgpack, usb.core' 2>$null | Out-Null
  return $LASTEXITCODE -eq 0
}

# HXU_PYTHON, then a .venv here or in a folder above, then PATH: the first that has the host's packages.
function Find-Python {
  $candidates = @($env:HXU_PYTHON)
  for ($at = $Here; $at; $at = Split-Path -Parent $at) { $candidates += Join-Path $at '.venv\Scripts\python.exe' }
  $candidates += 'python'
  foreach ($candidate in $candidates) {
    if (Test-Python $candidate) { return (Get-Command $candidate).Source }
  }
}

$Python = Find-Python
if (-not $Python) {
  Write-Host 'No Python with msgpack and pyusb was found. Set HXU_PYTHON to one that has them.' -ForegroundColor Yellow
  exit 1
}
$Command = @($Python, $HostScript)
if ($Fake) { $Command += @('--fake', (Resolve-Path -LiteralPath $Fake).Path) }
$Electron = Join-Path $AppFolder 'node_modules\electron\dist\electron.exe'

if ($DryRun) {
  Write-Host "Python: $Python"
  Write-Host "Would start: $Electron $AppFolder with the host $($Command -join ' ')"
  exit 0
}
if (-not (Test-Path -LiteralPath $Electron)) {
  if (-not (Get-Command npm -ErrorAction SilentlyContinue)) {
    Write-Host 'Node.js is needed once, to fetch the window (npm). Install it, then run this again.' -ForegroundColor Yellow
    exit 1
  }
  Push-Location $AppFolder
  try { npm ci --no-audit --no-fund; if ($LASTEXITCODE) { exit $LASTEXITCODE } } finally { Pop-Location }
}
$env:HXU_HOST = ConvertTo-Json -Compress -InputObject @($Command)
Remove-Item Env:ELECTRON_RUN_AS_NODE -ErrorAction SilentlyContinue
& $Electron $AppFolder @AppArguments
