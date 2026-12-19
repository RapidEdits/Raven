# Raven: session context and handover

A complete summary of the build sessions so far (1–5 Dec 2026), so work can resume in a new chat without
re-reading the conversation. For any detail, the docs in this folder are the source of truth:
`requirements.md`, `architecture.md`, `decisions.md` (D001–D042, open questions O01–O08), `test-plan.md` (every
test ID and a dated results log, including failed attempts), `known-limitations.md`.

**To resume in a new chat:** "Read `docs/session-context.md`, then continue milestone 5 from *What is left*."

---

## 0. Latest status (read first)

As of 2026-12-06, the current state and next steps are in the **"Resume here"** section at the top of `docs/progress.md`. In short:
- Chrome demos (M5b) are done.
- Live Gmail passed, and its two gaps are fixed.
- The Office phase is verified in Raven and Microsoft Office, and the regular service and desktop have loaded it. T-WEB-M2 verified the automatic payment lock live. Raven selected the INOX Korum pair from its seat-layout URL, waited for approvals, handed over the cinema terms, and locked on card, net banking and UPI. See `progress.md` for the current handoff.
- The user confirmed Gmail Deny works and asked to move on to the next phase.
- Raven creates, imports and revises editable After Effects projects. Gemini used the installed skills to retime and ease **Orbital Study** v3, rendered it and verified the preserved v2 files. See `progress.md` and `test-plan.md` for evidence.
- Motion Design, After Effects Motion and Render QC are installed as local guidance in Raven. The regular Gemini desktop loaded all three in a read-only check.
- The user rejected **Pure Chaos** v2 and specified an edit controlled by Raven in Adobe After Effects. Raven opened the editor and reviewed all ten recordings through local desktop vision, then followed Gemini's cut decisions to create the 41-second **Trial of the Accused** picture edit. The editable native project and its evidence are under `tests/evidence/outlast-trials-after-effects/`. Raven made the native Exposure adjustment in the second shot and carried the linked source audio through for sound design. Only prompts, editor metadata and text observations went to Gemini.
- The built-in Gameplay Editing skill and native assembly tool now cover footage attached in PC mode. The five-minute **The Murkoff Experiment** showcase uses three scene-change dips, two scale accents and an animated opening title. The native project check matched all 14 cuts to Gemini's plan. The progress and test logs record the assembly and export separately.
- The updated assembler uses integer frames, validates source handles, and saves editable dissolves, dips, eased zooms and rotations, horizontal whips, and J/L-cuts. The regular startup still needs to be verified. Labeled local demonstrations and playback checks are in `tests/evidence/editorial-transitions-2026-12-06/`.

## 1. The project

Raven is a college final-year project: a voice-assisted desktop agent for **Windows 11 + Chrome only**.

The specification lives in two files in the repo root:
- `Raven_Master_Development_Prompt.md`: how to build it.
- `Raven_Project_Plan.docx`: what to build.

The required features are:
- the wake word "Raven", plus the "." key as an activation key;
- speech cleanup, with separate dictate, rewrite and act modes;
- a Chrome extension that turns pages into JSON, and validated browser actions;
- typed tables in Word (DOCX) files;
- chats that work like a book, with checkpoints and restart recovery;
- an Electron notch UI with a waveform;
- drag-and-drop files;
- configurable agents, approvals, and pause/stop.

### Delivery rules from the specification

- Build **one milestone at a time**, and report the changed files and how each was verified.
- **Keep all five docs current** as the work goes.
- **Never present a mock as a working integration.** Offline fixtures and simulated output are always labelled as such.
- **Model IDs are configuration, never hardcoded.**
- **Keys are never stored** in the renderer, the extension, git, or logs.

### The demo the plan asks for

1. Request a sourced comparison of three items by voice.
2. Research them in Chrome.
3. Produce a Word table.
4. Pause, restart, and reopen the chat.
5. Revise one row by voice.

## 2. User preferences and instructions (keep following these)

- **No git.** The user said "leave git for now"; there is no repository yet. `.gitignore` is prepared for later.
- **Active model provider is Gemini.** Use `RAVEN_PROVIDER=gemini` and the free-tier `gemini-3.1-flash-lite` model. Both values are set in Windows user configuration.
- **Experiential Labs gateway remains selectable** with its existing free models:
  - main model `deepseek-v4.1-flash`;
  - fallback `gpt-6-luna`.
- **Experiential account limits:** the account has **$0 in credits**. Free-tier limits are **10 requests a minute per model** and **1 million tokens a day**.
- **Speech:** speech-to-text is **local** (user decision O05). The user approved downloading two speech models: Vosk small-en and faster-whisper base.en.
- **The user does hands-on steps when asked:**
  - reloading the extension in `chrome://extensions`;
  - storing keys;
  - running the spike scripts.

  Chrome was **minimized** during some runs; Raven now handles that.
- **Retry policy came from JP Browser.** The user pointed at `E:\JPBrowser\src\ai` for Gemini retry handling. It was ported as decision D015, then generalised in `providers/resilient.py`.

## 3. Environment

- **Machine:** Windows 11 build 26200, Chrome 158, Node 24.18.1.
- **Python:** 3.12 via uv (the system default is 3.14; see D002).
- **Built-in microphone:** Realtek. It is the default input device (index 1 in sounddevice).
- **Keys** are stored in Windows Credential Manager under service `raven`:
  - `experiential_api_key`: set and working;
  - `gemini_api_key`: set and verified live.
- **Data directory:** `%LOCALAPPDATA%\Raven`. It holds:
  - `raven.db`
  - `service-token`
  - `service.json`
  - `artifacts\`
  - `models\` (vosk-model-small-en-us-0.15 and faster-whisper-base.en, about 220 MB)
  - `eval\voice\` (synthetic corpus)
  - `native-host\`
  - `native-host.log`
- **Chrome extension:** loaded unpacked from `E:\Raven\apps\extension\dist`, with the fixed ID **`ncogohoognjejamlfkddmhlgmjajenio`**. The ID is fixed by a public `key` in the manifest; no private key exists.
- **Native host:** registered at `HKCU\Software\Google\Chrome\NativeMessagingHosts\com.raven.host`. The installer is `scripts\install-native-host.ps1`; the uninstaller is `scripts\uninstall-native-host.ps1`.

### Start the service

The model must be set in the same PowerShell window:

```powershell
$env:RAVEN_PROVIDER = "gemini"
$env:RAVEN_GEMINI_MODEL = "gemini-3.1-flash-lite"
powershell -ExecutionPolicy Bypass -File E:\Raven\scripts\dev.ps1     # service + desktop app
```

To start only the service, run `uv run --project services/agent raven-agent` from the workspace root. It listens on port 47821.

**The service is currently STOPPED.** It was stopped to install packages and has not been restarted.

## 4. Repository layout

```
apps/desktop        Electron 45 + React 19 + Vite 8 + TS 5.9
                    main owns the service token; validated IPC; documents panel; live task steps;
                    Pause / Stop / Resume; smoke.ts
apps/extension      MV3 extension (src/content/{extract,actions,registry,index}.ts, src/background.ts,
                    src/nav.ts, src/popup.ts)
                    vitest + playwright-core inject the built content.js into installed Chrome
services/agent      FastAPI service (src/raven_agent/)
  app.py            routes
  agent.py          tool loop, pause/checkpoint hooks
  tasks.py          TaskRunner: background tasks, pause/stop/resume, recovery
  bridge.py         WebSocket to the native host
  native_host.py    Chrome native messaging relay
  doc_tools.py      document tools and provenance rule
  documents/        model.py, docx_render.py, store.py
  providers/        base, resilient, experiential, gemini, offline
  voice/            cleanup.py, wake.py
  spikes/           period_key.py, synth_corpus.py, eval_voice.py, live_voice.py
  migrations/       0001_initial, 0002_documents, 0003_checkpoints
  store.py, contracts.py, config.py, check.py
packages/contracts  JSON Schemas (canonical) + TS mirror + examples
                    chat-request/reply, error, page-observation, action-request/result, checkpoint, task-state
tests/fixtures      pages/ (form, framework, table, structure, search, slow-result HTML)
                    voice/cleanup_cases.json (40 utterances)
tests/evidence      screenshots and JSON reports (gitignored)
scripts             dev, smoke (-Live, -Provider), model-check, gemini-check, set-*-key,
                    install/uninstall-native-host, spike-voice, spike-period-key
```

### Tests (latest)

| Suite | Result | Command |
|---|---|---|
| Service | **200 passed** | `cd services\agent; uv run pytest -q` |
| Extension | **31 passed** | `cd apps\extension; npm test` |
| Desktop | type check clean | `npm run typecheck` |
| End to end | offline smoke passes | `scripts\smoke.ps1`; live with `-Live` |

## 5. Milestones: status and key results

**M1: scaffold and typed request end to end. Done.**
- Typed chat runs end to end: service, desktop app, contracts, SQLite, provider adapters.
- Live verification passed: first with Gemini, then with Experiential and DeepSeek V4.1 Flash on the free tier.

**M2a: extension observation and actions on local fixtures. Done.**
- Extracts page JSON: roles, labels, values (sensitive values are never extracted), forms and dialogs, shadow DOM, same-origin iframes, tables, and explicit omissions.
- Actions: fill, click, select, scroll, extract_table and expand_region.
- Each action carries stale, blocked and verified checks.

**M2b: the model drives Chrome. Done.**
- The chain runs: native host → authenticated WebSocket → agent loop with 8 browser tools.
- Raven acts only in tabs it opened.
- Host permissions cover Wikipedia and localhost only; the popup can grant more.
- Verified live: the fixture form, and a Wikipedia search for Alan Turing (3 steps, 8 seconds, after fixes).
- Fixes from the live runs (D029):
  - a form-submit navigation produced a stale snapshot;
  - the "obscured" check failed falsely when Chrome was minimized;
  - the fallback model switch was sticky.

**M3: Word documents. Done.**
- Typed tables with these column types: text, number, currency (ISO code), duration (unit), date, url, year.
- Unknown, inferred and blank values stay distinct; row IDs are stable.
- Bounded edits are supported. Edits that match ambiguous rows are refused, with the candidates listed.
- Provenance rule: a URL source is accepted only for a page actually observed in the task.
- DOCX writes are atomic and verified by reopening the file; every version is kept, never overwritten.
- The desktop documents panel shows the same text as the DOCX.
- Verified live:
  - Everest, K2 and Kangchenjunga research produced a correct, cited table;
  - an ambiguous "mountain in Nepal" made Raven ask which one;
  - version 2 was saved with the value marked `[user]`;
  - the file opened in Microsoft Word.

**M4: tasks, checkpoints and recovery. Done.**
- Tasks run in the background.
- Raven writes a write-ahead `before_action` record and an `after_action` record for every change it makes, and saves resumable state.
- Pause, Stop and Resume work from both code and the UI. They take effect at safe points: a model call in flight is cancelled at once; a browser action in flight finishes first.
- Restart recovery:
  - tasks that were running go to `recovering`, then `paused`;
  - an interrupted click goes to `waiting_for_user`;
  - document actions are reconciled from the saved versions.
- Events carry sequence numbers.
- Verified live:
  - pause, restart, reopen (banner shown), resume;
  - force-kill mid-task, recover, resume without redoing steps, then revise a row.
- Fixes from the live runs (D039):
  - a model error after work had started now leaves the task `waiting_for_user`;
  - the output budget is 4096 tokens;
  - opening the same page a third time is refused;
  - `#fragment` navigation no longer hangs;
  - a `year` column type was added;
  - Raven asks before overwriting a DOCX that was edited outside Raven.

**M5: voice. IN PROGRESS.** Details are in section 6.

**M5b: Chrome demos (Gmail, forms, BookMyShow to payment). Status: built, live verification in progress.**
- Tasks 1-10 are built and verified offline (pytest 238, extension 46, desktop typecheck, offline smoke). Spec: `docs/superpowers/specs/2026-12-05-chrome-demos-design.md`; decisions D043-D047; tests T-WEB-01..28.
- Task 11: the live Gmail run passed. The BookMyShow run reached the accessible seat picker with assisted navigation. Booking approval, sign-in handover and the payment stop are pending.
- The fixture flow (T-WEB-27) follows spec 3.5: the user, not Raven, signs in and clicks Verify during the handover.
- Limits are in `known-limitations.md` (section "Chrome demos").
- The ledger for these tasks is `.superpowers/sdd/2026-12-05-chrome-demos/progress.md`.

**Remaining milestones** (master prompt order):
- **M6:** notch UI, waveform, attachments, configurable agents, approvals, pause/stop in the notch. The activation integration (wake word and "." key) also lands here.
- **M7:** packaging, testing on a clean account, evaluation, report and demo.

Note: the prompt numbers steps 1–8; this build's M1–M5 correspond to steps 2–6.

## 6. Milestone 5 so far (not yet fully written into the docs)

D040–D042 and the T-VOC rows are in the docs. **Update 2026-12-08:** the evaluation results below are now D051 and D052, and O04 and O05 are resolved. STT name hints are D053 and T-STT-02. Items 1 and 3 of "What is left" are done.

### Done

**Transcript cleanup** (`voice/cleanup.py`):
- Rules remove fillers, stutters and same-kind self-corrections; the correction may be up to 5 words back.
- A preservation check covers numbers, negations and names.
- An optional model pass is accepted only if it passes that check.
- The `/voice/clean` endpoint returns both the raw and the cleaned text.
- Results: 40 of 40 cases pass, with 100% of critical fields preserved.
- Not handled: ordinals ("15th").
- The last fix allowed `.` or `?` before the correction cue ("Tuesday. No, Wednesday"). Two tests were added and pass.

**Wake word** (`voice/wake.py`, Vosk):
- Uses a grammar-restricted vocabulary plus **decoy words**.
- The default is `vocab="decoys"`, `min_conf=0.7`, strategy `final`.
- The **partial** strategy was rejected: 286 false activations per hour.

Wake evaluation on the **SYNTHETIC** SAPI corpus (140 wake samples, 90 near-misses, 72 held-out near-misses, 38.5 minutes of negative speech). Full numbers are in `tests/evidence/voice-eval-wake.json`.

| Vocabulary, threshold | Recall | Near-miss triggers | Held-out triggers | False activations per hour | Real-time factor |
|---|---|---|---|---|---|
| keyword, 0.7 | 140/140 | 55/90 | 17/72 | 1.6 | 0.027 |
| **decoys, 0.7 (chosen)** | **140/140** | **7/90** | **7/72** | **1.6** | **0.03** |
| decoys, 0.9 | 137/140 | 7/90 | 5/72 | 0 | 0.03 |
| open vocabulary, 0.5 | 131/140 | 0/90 | 0/72 | 0 | 0.18 |

Optional idea: a two-stage check (decoys, then confirming with the open vocabulary) would cut false triggers, but costs recall.

**Speech-to-text:** faster-whisper base.en on CPU (int8), measured on 16 synthetic commands (`tests/evidence/voice-eval-stt.json`):
- mean word error rate **8.4%**, mostly formatting (4pm/4 pm, Rs/rupees);
- **0.72 seconds per 3.7-second utterance**; the model loads in 0.4 seconds;
- the real errors are names: Kangchenjunga became "Cancinjunga", and Priya became "pre-a" in one voice.

Next idea: pass the chat's entity names as `hotwords` or `initial_prompt`.

**PyAV gotcha:** faster-whisper's file decoder fails with the installed PyAV (`metadata_errors` TypeError). **Always pass numpy samples, not a file path.**

**Feasibility scripts, ready for the user to run:**
- `scripts\spike-voice.ps1 -Minutes 5 [-SaveAudio]` runs wake → record → STT → cleanup live, and saves no audio by default. The plan asks for 30 wake attempts per condition, plus false-alarm listening time.
- `scripts\spike-period-key.ps1 -Mode observe|exact|scoped` uses a low-level hook that reads only the "." key, with UI Automation deciding "editable". The hook registers, and the UI Automation poll takes 2.5 ms.

Both scripts write JSON reports to `tests\evidence`.

**Synthetic corpus generator:** `python -m raven_agent.spikes.synth_corpus --out %LOCALAPPDATA%\Raven\eval\voice --repo E:\Raven` uses Windows SAPI voices David and Zira.

**Evaluation:** `python -m raven_agent.spikes.eval_voice --corpus ... --models ... --report ... [--only wake|stt]`. The wake evaluation takes about 23 minutes.

### What is left in M5

1. Write the wake and STT evaluation results, and the decoys/0.7 choice, into `decisions.md` and `test-plan.md` (D043+). Mark O04 and O05 resolved: O04 by Vosk with decoys (provisional until mic data), O05 by local faster-whisper.
2. **The user runs** `spike-voice.ps1` (30× "Raven, <command>", plus a false-alarm session) and `spike-period-key.ps1` in observe, exact and scoped modes, in Notepad, Chrome (address bar and a web text field) and Explorer. Then:
   - analyse the reports;
   - decide **O03** (consume or pass through the "." key in exact mode).
3. Improve name accuracy in STT with hotwords or a prompt built from the chat's documents and entities.
4. Integrate voice into the service: microphone capture → wake → record → STT → cleanup → act task (dictate and rewrite modes are separate). Expose the microphone state to the desktop app: disabled / armed / listening / transcribing. Activation UI and notch belong to M6.
5. Restart the service. Rerun all suites and the offline smoke test.

## 7. Gotchas learned the hard way

- **Bash heredocs with Python mangle backslashes.** `\b` became a literal backspace, `\n` became a real newline, `\a` became a bell. Avoid escape-heavy code in `python - <<'EOF'`. Use the Write or Edit tools, or a script file in the scratchpad, and check for control characters afterwards.
- **The running service locks the virtual environment.** `uv add` fails (raven-agent.exe in use) until the service is stopped. Stop it, install, then restart it.
- **The extension needs a manual reload after a rebuild.** After changing `apps/extension/src` and running `npm run build`, the user must click reload at `chrome://extensions`. The background code and content script are not picked up otherwise.
- **The service started by Claude stops when the background job is killed.** One instance also exited on its own about 2 hours later (exit code 4); always check `/health`.
- **Minimized Chrome means no viewport.** Clicks proceed with `hit_test: unavailable`, and scrolling uses a fixed screenful.
- **Free-tier limits bite.** The tool loop makes about 13 calls per research task, which exceeds DeepSeek's 10 requests a minute; Raven switches to GPT-6 Luna for 120 seconds, then returns to DeepSeek. Research tasks use 30k–150k tokens.
- **Model behaviours seen live:**
  - revisiting pages (now capped);
  - an empty reply when reasoning used up the output budget;
  - computing values and marking them inferred (one was slightly wrong);
  - calling Wikipedia API URLs.
- **The documents in the database come from demos.** These chats exist: "M3 research: mountains", "M4 demo A: pause", "M4 demo B2: crash" and others. Two artifacts:
  - mountains (`d_234744c0bd51d747`, v2);
  - moons (`d_8c99bd0f0351730b`, v2).
