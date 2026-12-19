<#
.SYNOPSIS
  Build the Windows installer: apps\desktop\release\Raven-Setup-<version>.exe.
  1. Freezes the agent service (services\agent\packaging\build-service.ps1), so users need no Python or uv.
  2. Builds the desktop app and wraps both with electron-builder (NSIS, per-user install, Start menu + desktop shortcut).
  The installed app starts its bundled service and stops it on quit. Settings and data stay in %LOCALAPPDATA%\Raven;
  model and key settings come from the user's environment and Windows Credential Manager, as in dev runs.

.PARAMETER SkipService
  Reuse the last frozen service build (faster when only the app changed).
#>
param([switch]$SkipService)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
if (-not $SkipService) { & (Join-Path $root 'services\agent\packaging\build-service.ps1') }
if (-not (Test-Path (Join-Path $root 'services\agent\build\dist\raven-agent\raven-agent.exe'))) {
  throw 'No frozen service found. Run without -SkipService first.'
}
Push-Location (Join-Path $root 'apps\desktop')
try {
  $ErrorActionPreference = 'Continue'  # npm logs to stderr; the exit code decides
  npm run dist
  if ($LASTEXITCODE -ne 0) { throw "electron-builder failed ($LASTEXITCODE)." }
} finally { Pop-Location }
Get-ChildItem (Join-Path $root 'apps\desktop\release\*.exe') | Select-Object Name, @{n='MB';e={[math]::Round($_.Length/1MB)}}
