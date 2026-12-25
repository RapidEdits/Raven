# Raven

Voice-assisted desktop agent: final-year college project. Windows 11 + Chrome only.
Plan: `Raven_Project_Plan.docx`. Build prompt: `Raven_Master_Development_Prompt.md`. Status: `docs/requirements.md`.

**Windows desktop agent.** Point at the notch at the top of the screen, or open the window, then type a task or press
Talk. PC control works with a live model and can also use
the connected Raven Chrome extension. While it works, Raven shares live video of the screen with the provider,
with password managers, terminals and security windows blacked out. Settings can disable it. See the [capability comparison and limitations](docs/skydive-goal.md).

Agents are saved ways of working with their own instructions, apps and permissions. One uses the PC at a time; the rest
queue or work in the background. Drop Word, PDF or Excel files on the notch or the window to attach them.

Ctrl+Alt+R opens the notch, or the window when the notch is off. Ctrl+M toggles the microphone in Raven. Enter sends a
request or correction. Closing the window keeps Raven in the tray. Move the mouse or press a key to pause PC control, then Resume when ready. Press Escape twice within
600 ms to stop PC control. Mute ends listening. Stop ends the task.

## Layout

```
apps/desktop        Electron + React + TypeScript workspace
apps/extension      Chrome MV3 extension: observation, element registry, actions (M2a)
services/agent      Python 3.12 FastAPI orchestration service, SQLite, provider adapters
packages/contracts  Canonical JSON Schemas + TS mirror + shared examples
native-host         Chrome native messaging shim (M2)
tests/              fixtures, integration tests, evidence (screenshots from smoke runs)
docs/               requirements, architecture, decisions, test plan, known limitations
scripts/            dev.ps1, smoke.ps1, set-gemini-key.ps1
```

## Prerequisites

- Node.js 24+, npm
- [uv](https://docs.astral.sh/uv/) (installs Python 3.12 for the service automatically)

## Setup

```powershell
cd services\agent; uv sync; cd ..\..
cd apps\desktop; npm install; cd ..\..
cd apps\extension; npm install; npm run build; cd ..\..
```

## Configure the model provider

Default provider: **Experiential Labs gateway** (OpenAI-compatible, https://docs.experientiallabs.ai/docs),
used with its free models DeepSeek V4.1 Flash and GPT-6 Luna (card-verified accounts). Set `RAVEN_PROVIDER=gemini` and `RAVEN_GEMINI_MODEL` to use the Gemini key exclusively, even with a saved OpenAI key or a model rotation.

```powershell
powershell -ExecutionPolicy Bypass -File scripts\set-experiential-key.ps1   # stores the xpl_ key in Windows Credential Manager
$env:RAVEN_EXPERIENTIAL_MODEL = "deepseek-v4.1-flash"                     # required; free core model (D024)
$env:RAVEN_EXPERIENTIAL_FALLBACK_MODELS = "gpt-6-luna"                     # optional; also free
powershell -ExecutionPolicy Bypass -File scripts\model-check.ps1           # key, credits, models, one probe per model
```

`EXPERIENTIAL_API_KEY` as an environment variable also works. Never put a key in the repo.
For Gemini: `scripts\set-gemini-key.ps1`, `RAVEN_GEMINI_MODEL`, `RAVEN_PROVIDER=gemini`.

## Build a Blender asset

In PC control mode, ask for a new game prop and specify the dimensions, materials and triangle budget.
Raven uses a fresh background Blender process on Windows. A successful build creates a unique folder under
`%USERPROFILE%\Documents\Raven\Models` containing `model.blend`, `model.glb`, `preview.png`, the model's
`design.py` and measured `checks.json`. The design uses Raven's modeling helpers and runs inside the worker.
With screen vision enabled, Raven sends a reduced version of the rendered preview to the selected provider
for visual review. The existing live Blender tool remains available for edits to an open scene.

## Run

```powershell
powershell -ExecutionPolicy Bypass -File scripts\dev.ps1            # Gemini
powershell -ExecutionPolicy Bypass -File scripts\dev.ps1 -Offline   # labelled offline fixture, no network
```

## Build the installer

```powershell
.\scripts\package.ps1            # freeze the service, build the app, make the installer
.\scripts\package.ps1 -SkipService   # reuse the last frozen service (only the app changed)
```

Output: `apps\desktop\release\Raven-Setup-<version>.exe` (per-user install, Start menu and desktop shortcuts).
The service is frozen with PyInstaller (`services\agent\packaging\build-service.ps1`), so users need no Python
or uv. The installed app starts its bundled service (unless one already runs, e.g. from `dev.ps1`), logs it to
`%LOCALAPPDATA%\Raven\logs\service.log`, and stops it on quit. Data, keys and model settings are the same as in dev
runs: `%LOCALAPPDATA%\Raven`, Windows Credential Manager, and the user's environment variables.
`apps\desktop\release\win-unpacked\Raven.exe` runs the same build without installing.

## Test

```powershell
cd services\agent; uv run pytest -q                                # 151 unit/integration tests
cd apps\desktop; npm run typecheck
powershell -ExecutionPolicy Bypass -File scripts\smoke.ps1          # real UI end to end, offline fixture
powershell -ExecutionPolicy Bypass -File scripts\smoke.ps1 -Live    # same, live model (Experiential; -Provider gemini for Gemini)
powershell -ExecutionPolicy Bypass -File scripts\model-check.ps1      # per-model reachability, latency, credits
cd apps\extension; npm test                                         # 31 extension tests in installed Chrome (headless)
```

## Environment variables

| Variable | Default | Meaning |
|---|---|---|
| `RAVEN_PROVIDER` | `experiential` | `experiential`, `gemini` or `offline_fixture` |
| `RAVEN_EXPERIENTIAL_MODEL` | *(none)* | Model slug from the gateway's `GET /v1/models`, e.g. `deepseek-v4-flash`; required for `experiential` |
| `RAVEN_EXPERIENTIAL_FALLBACK_MODELS` | *(none)* | Comma-separated slugs tried in order on rate limit, overload or hang |
| `RAVEN_EXPERIENTIAL_BASE_URL` | `https://api.experientiallabs.ai/v1` | Must be https |
| `EXPERIENTIAL_API_KEY` | *(none)* | Overrides the key stored in Credential Manager |
| `RAVEN_ATTEMPT_TIMEOUT_S` | `45` (experiential), `20` (gemini) | Cap per model call before retrying or moving to a fallback model |
| `RAVEN_GEMINI_MODEL` | *(none)* | Gemini model ID; required for `gemini` |
| `RAVEN_GEMINI_FALLBACK_MODELS` | *(none)* | Comma-separated Gemini models tried in order when the active one hits a rate limit or quota |
| `GEMINI_API_KEY` | *(none)* | Overrides the Gemini key stored in Credential Manager |
| `RAVEN_DATA_DIR` | `%LOCALAPPDATA%\Raven` | DB, service token, artifacts |
| `RAVEN_PORT` | `47821` | Loopback port |
| `RAVEN_PROVIDER_TIMEOUT_S` | `60` | Per-request model timeout |
| `RAVEN_HISTORY_LIMIT` | `20` | Messages of chat history sent as context |

## Connect Chrome (browser control)

For the Windows installer, open `chrome://extensions`, enable Developer mode and load the unpacked
`resources/extension` directory from Raven's installation folder. The installer registers the bundled host if
there is no existing registry entry. For a development checkout use these steps instead.

1. Build and load the extension: `cd apps\extension; npm run build`, then in `chrome://extensions` turn on
   **Developer mode**, **Load unpacked** → `E:\Raven\apps\extension\dist`. The ID must be `ncogohoognjejamlfkddmhlgmjajenio`.
2. Register the native host (one HKCU registry value + two files under `%LOCALAPPDATA%\Raven\native-host`):
   `powershell -ExecutionPolicy Bypass -File scripts\install-native-host.ps1` (undo: `scripts\uninstall-native-host.ps1`).
3. Start Raven (`scripts\dev.ps1`). The extension popup should say **Connected to the Raven service**, and the desktop
   Settings show **Chrome is connected**.
4. Ask for a browser task in the desktop app, e.g. "Search Wikipedia for Alan Turing and tell me his date of birth".
   Raven opens its own tab and works only there. Sites other than Wikipedia and localhost need **Allow Raven on all sites…** in the popup.

The popup can also observe the active tab and run single actions by hand (developer view).

## Documents

Ask in the desktop app, for example: "Compare Mount Everest, K2 and Kangchenjunga using their Wikipedia articles. Make a
Word document with a table: mountain, elevation in metres, first ascent date, countries." Raven reads the pages, records
each fact with its URL, and saves a `.docx` under `%LOCALAPPDATA%\Raven\artifacts`. The Documents panel shows the table,
lets you pick earlier versions and opens the file in Word. Later turns can revise it ("change Everest's elevation to 8849");
every edit is a new version and older ones are kept. Values not found are shown as **Unknown**, estimates as **(inferred)**.

## Voice

Talk uses the default microphone and local faster-whisper. Only transcripts enter the task path. The separate
wake-word experiment uses Vosk.
Models (about 220 MB) live in `%LOCALAPPDATA%\Raven\models` (not in the repo):
`vosk-model-small-en-us-0.15` (alphacephei.com, Apache 2.0) and `faster-whisper-base.en` (Hugging Face
`Systran/faster-whisper-base.en`, MIT).

```powershell
powershell -ExecutionPolicy Bypass -File scripts\spike-voice.ps1 -Minutes 5             # say "Raven, <command>"; prints raw + cleaned text
powershell -ExecutionPolicy Bypass -File scripts\spike-period-key.ps1 -Mode observe     # watches only the "." key; also exact / scoped
```

Both write a JSON report to `tests\evidence`. The voice script saves no audio unless `-SaveAudio` is given.

