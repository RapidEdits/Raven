<#
.SYNOPSIS
  Removes the Raven native-messaging host registration (registry value and %LOCALAPPDATA%\Raven\native-host).
#>
$key = 'HKCU:\Software\Google\Chrome\NativeMessagingHosts\com.raven.host'
if (Test-Path $key) { Remove-Item -Path $key -Force; Write-Host "Removed $key" }
$hostDir = Join-Path $env:LOCALAPPDATA 'Raven\native-host'
if (Test-Path $hostDir) { Remove-Item -Recurse -Force $hostDir; Write-Host "Removed $hostDir" }
