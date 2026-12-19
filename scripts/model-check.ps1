<#
.SYNOPSIS
  Checks model provider access: whether a key is configured (never printed), credits, the models the key can call,
  then one tiny prompt to each configured model (primary, then fallbacks) with no retries, showing latency and
  who served it. Costs a few tokens per model.

.PARAMETER Provider
  experiential (default) or gemini.
#>
param([ValidateSet('experiential', 'gemini')][string]$Provider = 'experiential')
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
uv run --project (Join-Path $root 'services\agent') python -m raven_agent.check --provider $Provider
exit $LASTEXITCODE
