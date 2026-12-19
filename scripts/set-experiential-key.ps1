<#
.SYNOPSIS
  Stores the Experiential Labs API key (xpl_...) in Windows Credential Manager (service "raven", user "experiential_api_key").
  The key is read from a hidden prompt and never echoed, written to disk in the repo, or logged.
#>
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$secure = Read-Host -AsSecureString 'Experiential API key (xpl_...)'
$plain = [Runtime.InteropServices.Marshal]::PtrToStringAuto([Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure))
if (-not $plain) { throw 'No key entered.' }
$plain | uv run --project (Join-Path $root 'services\agent') python -c "import sys, keyring; keyring.set_password('raven', 'experiential_api_key', sys.stdin.read().strip()); print('Stored in Windows Credential Manager.')"
$plain = $null
