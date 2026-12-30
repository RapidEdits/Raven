<#
.SYNOPSIS
  End-to-end smoke test (T-E2E-01 / T-E2E-02 / T-SEC-01).
  Starts the agent service in an isolated temp data dir, launches the real Electron app in smoke mode,
  types a message into the UI, and checks the reply that comes back through preload -> main -> service -> provider.

.PARAMETER Live
  Use a real model provider instead of the offline fixture. Costs a few tokens.

.PARAMETER Provider
  With -Live: 'experiential' (default; needs EXPERIENTIAL_API_KEY or a stored key, and RAVEN_EXPERIENTIAL_MODEL)
  or 'gemini' (on hold; needs GEMINI_API_KEY or a stored key, and RAVEN_GEMINI_MODEL).
#>
param([switch]$Live, [ValidateSet('experiential', 'gemini')][string]$Provider = 'experiential', [int]$Port = 47899)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$dataDir = Join-Path ([IO.Path]::GetTempPath()) ("raven-smoke-" + [Guid]::NewGuid().ToString('N').Substring(0, 8))
New-Item -ItemType Directory -Path $dataDir | Out-Null

$env:RAVEN_DATA_DIR = $dataDir
$env:RAVEN_PORT = "$Port"
if ($Live) {
  $env:RAVEN_PROVIDER = $Provider
  $modelVar = if ($Provider -eq 'gemini') { 'RAVEN_GEMINI_MODEL' } else { 'RAVEN_EXPERIENTIAL_MODEL' }
  if (-not [Environment]::GetEnvironmentVariable($modelVar)) { throw "Set $modelVar to the model ID to test." }
} else {
  $env:RAVEN_PROVIDER = 'offline_fixture'
}

Write-Host "Building desktop..."
Push-Location (Join-Path $root 'apps\desktop')
npm run build --silent | Out-Null
if ($LASTEXITCODE -ne 0) { Pop-Location; throw 'desktop build failed' }
Pop-Location

Write-Host "Starting service ($($env:RAVEN_PROVIDER)) on 127.0.0.1:$Port with data dir $dataDir"
$svcLog = Join-Path $dataDir 'service.log'
$passed = $false
$svc = Start-Process -FilePath 'uv' -ArgumentList @('run', '--project', (Join-Path $root 'services\agent'), 'raven-agent') `
  -RedirectStandardError $svcLog -RedirectStandardOutput (Join-Path $dataDir 'service.out') -PassThru -NoNewWindow

try {
  $deadline = (Get-Date).AddSeconds(60)
  while ($true) {
    try { if ((Invoke-RestMethod "http://127.0.0.1:$Port/health" -TimeoutSec 2).status -eq 'ok') { break } } catch {}
    if ($svc.HasExited) { Get-Content $svcLog; throw 'service exited during startup' }
    if ((Get-Date) -gt $deadline) { Get-Content $svcLog; throw 'service did not become healthy' }
    Start-Sleep -Milliseconds 300
  }

  Write-Host "Launching Electron in smoke mode..."
  $env:RAVEN_SMOKE = '1'
  $evidence = Join-Path $root 'tests\evidence'
  New-Item -ItemType Directory -Force -Path $evidence | Out-Null
  $env:RAVEN_SMOKE_SCREENSHOT = Join-Path $evidence ("smoke-" + $env:RAVEN_PROVIDER + ".png")
  $electron = Join-Path $root 'apps\desktop\node_modules\electron\dist\electron.exe'
  # Windows PowerShell turns any stderr line (a Chromium cache warning) into a fatal error under 'Stop'.
  # The result line and the exit code below decide.
  $ErrorActionPreference = 'Continue'
  $out = & $electron (Join-Path $root 'apps\desktop') 2>&1 | Out-String
  $code = $LASTEXITCODE
  $ErrorActionPreference = 'Stop'
  $line = ($out -split "`n" | Where-Object { $_ -like 'RAVEN_SMOKE_RESULT *' } | Select-Object -Last 1)
  if (-not $line) { Write-Host $out; throw 'no smoke result line from Electron' }
  $result = $line.Substring('RAVEN_SMOKE_RESULT '.Length) | ConvertFrom-Json
  $result | ConvertTo-Json -Depth 6 | Write-Host

  if ($code -ne 0) { throw "SMOKE FAILED (exit $code)" }
  if (-not $Live -and -not $result.result.text.StartsWith('[OFFLINE FIXTURE]')) { throw 'offline reply not labelled' }
  if ($Live -and $result.result.badge) { throw 'live reply was marked simulated' }
  Write-Host "SMOKE PASSED ($($env:RAVEN_PROVIDER))" -ForegroundColor Green
  $passed = $true
}
finally {
  Remove-Item Env:RAVEN_SMOKE, Env:RAVEN_SMOKE_SCREENSHOT -ErrorAction SilentlyContinue
  if (-not $svc.HasExited) { Stop-Process -Id $svc.Id -Force -ErrorAction SilentlyContinue }
  # uv spawns the Python child; stop anything still listening on the smoke port.
  Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue |
    ForEach-Object { Stop-Process -Id $_.OwningProcess -Force -ErrorAction SilentlyContinue }
  Start-Sleep -Milliseconds 300
  if ($passed) {
    Remove-Item -Recurse -Force $dataDir -ErrorAction SilentlyContinue
  } else {
    # Keep the evidence. The log never contains the API key (it is sent in a header, not the URL).
    Write-Host "`n--- service log (last 40 lines): $svcLog ---" -ForegroundColor Yellow
    if (Test-Path $svcLog) { Get-Content $svcLog -Tail 40 | Write-Host }
  }
}
