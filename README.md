# Raven

Voice-assisted desktop agent: final-year college project. Windows 11 + Chrome only.
Plan: `Raven_Project_Plan.docx`. Build prompt: `Raven_Master_Development_Prompt.md`. Status: `docs/requirements.md`.

**Status: milestones 1–4 done.** Typed chat with a live model (Experiential gateway, DeepSeek V4.1 Flash, GPT-6 Luna
fallback); the model drives Chrome through the Raven extension; and it produces Word documents with typed, sourced
tables, revisable in later turns with every version kept. Verified live: Wikipedia research → Word table → revision.
Tasks run in the background with live steps, Pause, Stop and Resume, and survive a restart or crash.
No voice or notch yet; see `docs/known-limitations.md`.

## Layout

```
apps/desktop        Electron + React + TypeScript workspace (notch comes in M7)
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
used with its free models DeepSeek V4.1 Flash and GPT-6 Luna (card-verified accounts). Gemini is still supported but on hold (`RAVEN_PROVIDER=gemini`).

```powershell
powershell -ExecutionPolicy Bypass -File scripts\set-experiential-key.ps1   # stores the xpl_ key in Windows Credential Manager
$env:RAVEN_EXPERIENTIAL_MODEL = "deepseek-v4.1-flash"                     # required; free core model (D024)
$env:RAVEN_EXPERIENTIAL_FALLBACK_MODELS = "gpt-6-luna"                     # optional; also free
powershell -ExecutionPolicy Bypass -File scripts\model-check.ps1           # key, credits, models, one probe per model
```

`EXPERIENTIAL_API_KEY` as an environment variable also works. Never put a key in the repo.
For Gemini: `scripts\set-gemini-key.ps1`, `RAVEN_GEMINI_MODEL`, `RAVEN_PROVIDER=gemini`.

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
| `RAVEN_PROVIDER` | `experiential` | `experiential`, `gemini` (on hold) or `offline_fixture` |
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

1. Build and load the extension: `cd apps\extension; npm run build`, then in `chrome://extensions` turn on
   **Developer mode**, **Load unpacked** → `E:\Raven\apps\extension\dist`. The ID must be `ncogohoognjejamlfkddmhlgmjajenio`.
2. Register the native host (one HKCU registry value + two files under `%LOCALAPPDATA%\Raven\native-host`):
   `powershell -ExecutionPolicy Bypass -File scripts\install-native-host.ps1` (undo: `scripts\uninstall-native-host.ps1`).
3. Start Raven (`scripts\dev.ps1`). The extension popup should say **Connected to the Raven service**, and the desktop
   header shows **Browser: connected**.
4. Ask for a browser task in the desktop app, e.g. "Search Wikipedia for Alan Turing and tell me his date of birth".
   Raven opens its own tab and works only there. Sites other than Wikipedia and localhost need **Allow Raven on all sites…** in the popup.

The popup can also observe the active tab and run single actions by hand (developer view).

## Documents

Ask in the desktop app, for example: "Compare Mount Everest, K2 and Kangchenjunga using their Wikipedia articles. Make a
Word document with a table: mountain, elevation in metres, first ascent date, countries." Raven reads the pages, records
each fact with its URL, and saves a `.docx` under `%LOCALAPPDATA%\Raven\artifacts`. The Documents panel shows the table,
lets you pick earlier versions and opens the file in Word. Later turns can revise it ("change Everest's elevation to 8849");
every edit is a new version and older ones are kept. Values not found are shown as **Unknown**, estimates as **(inferred)**.

## Voice (milestone 5, feasibility stage)

Speech runs locally: Vosk listens for "Raven" and faster-whisper transcribes the command; audio never leaves the PC.
Models (about 220 MB) live in `%LOCALAPPDATA%\Raven\models` (not in the repo):
`vosk-model-small-en-us-0.15` (alphacephei.com, Apache 2.0) and `faster-whisper-base.en` (Hugging Face
`Systran/faster-whisper-base.en`, MIT).

```powershell
powershell -ExecutionPolicy Bypass -File scripts\spike-voice.ps1 -Minutes 5             # say "Raven, <command>"; prints raw + cleaned text
powershell -ExecutionPolicy Bypass -File scripts\spike-period-key.ps1 -Mode observe     # watches only the "." key; also exact / scoped
```

Both write a JSON report to `tests\evidence`. The voice script saves no audio unless `-SaveAudio` is given.

