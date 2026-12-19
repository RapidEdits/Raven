<#
.SYNOPSIS
  Stores the development Gemini API key in Windows Credential Manager (service "raven", user "gemini_api_key").
  The key is read from a hidden prompt and never echoed, written to disk in the repo, or logged.
#>
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$secure = Read-Host -AsSecureString 'Gemini API key'
$plain = [Runtime.InteropServices.Marshal]::PtrToStringAuto([Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure))
if (-not $plain) { throw 'No key entered.' }
$plain | uv run --project (Join-Path $root 'services\agent') python -c "import sys, keyring; keyring.set_password('raven', 'gemini_api_key', sys.stdin.read().strip()); print('Stored in Windows Credential Manager.')"
$plain = $null
