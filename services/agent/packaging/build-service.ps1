<#
.SYNOPSIS
  Freeze the agent service into services\agent\build\dist\raven-agent\raven-agent.exe (one folder, no Python needed).
  PyInstaller runs in a temporary uv environment, so the project's dependencies are unchanged.
#>
$ErrorActionPreference = 'Stop'
$agent = Split-Path -Parent $PSScriptRoot
Push-Location $agent
try {
  $ErrorActionPreference = 'Continue'  # uv and PyInstaller log to stderr; the exit code decides
  uv run --with 'pyinstaller>=6.11' pyinstaller --noconfirm --clean --onedir --name raven-agent `
    --distpath build\dist --workpath build\work --specpath build `
    --collect-data raven_agent --collect-submodules raven_agent `
    --add-data "$agent\src\raven_agent\blender_bridge.py;raven_agent" `
    --add-data "$agent\src\raven_agent\asset_worker.py;raven_agent" `
    --collect-submodules uvicorn `
    --collect-all faster_whisper --collect-all ctranslate2 --collect-all vosk --collect-all sounddevice `
    --copy-metadata keyring --collect-submodules keyring.backends --hidden-import win32ctypes.core `
    --collect-submodules comtypes --exclude-module comtypes.test `
    packaging\raven_agent_entry.py
  if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed ($LASTEXITCODE)." }
} finally { Pop-Location }
