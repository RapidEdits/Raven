<#
.SYNOPSIS
  Development run: starts the agent service in a new window, then builds and launches the desktop app.
  Uses the real data dir (%LOCALAPPDATA%\Raven) unless RAVEN_DATA_DIR is set.

.PARAMETER Offline
  Use the labelled offline fixture provider instead of the configured model provider (RAVEN_PROVIDER, default experiential).
#>
param([switch]$Offline)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot

if ($Offline) { $env:RAVEN_PROVIDER = 'offline_fixture' }
else {
  $provider = if ($env:RAVEN_PROVIDER) { $env:RAVEN_PROVIDER } else { 'experiential' }
  $modelVar = if ($provider -eq 'gemini') { 'RAVEN_GEMINI_MODEL' } else { 'RAVEN_EXPERIENTIAL_MODEL' }
  if (-not [Environment]::GetEnvironmentVariable($modelVar)) {
    Write-Warning "$modelVar is not set. The service will start but report ""Not ready"" until it is configured."
  }
}

$port = if ($env:RAVEN_PORT) { $env:RAVEN_PORT } else { '47821' }
$healthy = $false
try { $healthy = (Invoke-RestMethod "http://127.0.0.1:$port/health" -TimeoutSec 1).status -eq 'ok' } catch {}

if (-not $healthy) {
  Write-Host "Starting Raven agent service on 127.0.0.1:$port ..."
  Start-Process -FilePath 'uv' -ArgumentList @('run', '--project', (Join-Path $root 'services\agent'), 'raven-agent') | Out-Null
  $deadline = (Get-Date).AddSeconds(60)
  while (-not $healthy -and (Get-Date) -lt $deadline) {
    Start-Sleep -Milliseconds 400
    try { $healthy = (Invoke-RestMethod "http://127.0.0.1:$port/health" -TimeoutSec 1).status -eq 'ok' } catch {}
  }
  if (-not $healthy) { throw 'Service did not become healthy within 60 s. Check its window for errors.' }
} else {
  Write-Host "Service already running on port $port."
}

Push-Location (Join-Path $root 'apps\desktop')
try { npm run dev } finally { Pop-Location }
