<#
.SYNOPSIS
  Period-key feasibility spike. Watches ONLY the "." key for a limited time (no other key is inspected or logged).
.PARAMETER Mode
  observe (default): "." always reaches the app; exact: every "." is swallowed; scoped: "." is swallowed only when
  the focused control is not a text field.
.PARAMETER Seconds
  How long to listen (default 90).
#>
param([ValidateSet('observe', 'exact', 'scoped')][string]$Mode = 'observe', [int]$Seconds = 90)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$evidence = Join-Path $root 'tests\evidence'
New-Item -ItemType Directory -Force -Path $evidence | Out-Null
$report = Join-Path $evidence ("period-key-" + $Mode + ".json")
uv run --project (Join-Path $root 'services\agent') python -m raven_agent.spikes.period_key --mode $Mode --seconds $Seconds --report $report
