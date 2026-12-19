<#
.SYNOPSIS
  Live microphone spike: wake word "Raven" -> record the command -> local speech-to-text -> cleanup.
  Everything runs on this PC. Audio is not saved unless -SaveAudio is given.
.PARAMETER Minutes
  How long to listen (default 5).
.PARAMETER SaveAudio
  Also save each spoken command as a WAV (for later evaluation) under %LOCALAPPDATA%\Raven\eval\mic.
#>
param([double]$Minutes = 5, [switch]$SaveAudio)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$evidence = Join-Path $root 'tests\evidence'
New-Item -ItemType Directory -Force -Path $evidence | Out-Null
$report = Join-Path $evidence ("voice-live-" + (Get-Date -Format 'yyyyMMdd-HHmmss') + ".json")
$models = Join-Path $env:LOCALAPPDATA 'Raven\models'
$extra = @()
if ($SaveAudio) { $extra = @('--save-audio', (Join-Path $env:LOCALAPPDATA 'Raven\eval\mic')) }
uv run --project (Join-Path $root 'services\agent') python -m raven_agent.spikes.live_voice --models $models --minutes $Minutes --report $report @extra
