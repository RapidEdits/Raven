<#
.SYNOPSIS
  Registers the Raven native-messaging host with Google Chrome for the current Windows user.
  Writes, under %LOCALAPPDATA%\Raven\native-host:
    raven-native-host.cmd   launcher Chrome runs (starts services\agent's Python with raven_agent.native_host)
    com.raven.host.json     host manifest; allowed_origins = the Raven extension ID only
  and one registry value:
    HKCU\Software\Google\Chrome\NativeMessagingHosts\com.raven.host  (default) = path to the manifest
  Undo with scripts\uninstall-native-host.ps1. Needs `uv sync` in services\agent first.
#>
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$extId = (Get-Content (Join-Path $root 'apps\extension\extension-id.txt') -Raw).Trim()
if ($extId -notmatch '^[a-p]{32}$') { throw "Bad extension ID '$extId' in apps\extension\extension-id.txt" }
$python = Join-Path $root 'services\agent\.venv\Scripts\python.exe'
if (-not (Test-Path $python)) { throw "Python environment missing: run 'uv sync' in services\agent first." }
& $python -c "import raven_agent.native_host" ; if ($LASTEXITCODE -ne 0) { throw 'raven_agent is not importable from the venv.' }

$hostDir = Join-Path $env:LOCALAPPDATA 'Raven\native-host'
New-Item -ItemType Directory -Force -Path $hostDir | Out-Null
$cmd = Join-Path $hostDir 'raven-native-host.cmd'
# ASCII, no BOM: cmd.exe would echo a BOM. @echo off keeps stdout clean for Chrome's framed protocol.
$lines = @('@echo off', "`"$python`" -m raven_agent.native_host --allowed $extId %*")
[IO.File]::WriteAllLines($cmd, $lines, [Text.Encoding]::ASCII)

$manifest = [ordered]@{
  name            = 'com.raven.host'
  description     = 'Raven browser bridge (native messaging host)'
  path            = $cmd
  type            = 'stdio'
  allowed_origins = @("chrome-extension://$extId/")
}
$manifestPath = Join-Path $hostDir 'com.raven.host.json'
[IO.File]::WriteAllText($manifestPath, ($manifest | ConvertTo-Json), (New-Object Text.UTF8Encoding $false))

$key = 'HKCU:\Software\Google\Chrome\NativeMessagingHosts\com.raven.host'
New-Item -Path $key -Force | Out-Null
Set-Item -Path $key -Value $manifestPath
Write-Host "Registered com.raven.host for extension $extId"
Write-Host "  manifest: $manifestPath"
Write-Host "  launcher: $cmd"
Write-Host "Reload the Raven extension in chrome://extensions so it reconnects."
