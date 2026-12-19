<#
.SYNOPSIS
  Gemini access check (Gemini is on hold; see decision D022). Same as: model-check.ps1 -Provider gemini
#>
& (Join-Path $PSScriptRoot 'model-check.ps1') -Provider gemini
exit $LASTEXITCODE
