# Decision log

Format: ID · date · decision · rationale · status. Open decisions list who must decide and what blocks on them.

## Made

**D086 · 2026-12-26 · Chrome and Edge windows count as solid in the screen feed.** The feed treats windows drawn with
NOREDIRECTIONBITMAP as possibly see-through and blacks out private windows behind them. Chrome uses that style, so Raven's
own window behind Chrome painted most of the page black, and the model repeated searches it could not see. Ordinary
Chrome and Edge windows now hide what is behind them; every other window of that kind is still treated as see-through,
and a private window in front is still black. Status: built.

**D085 · 2026-12-25 · Web tasks: own tabs, whole sentences, calmer takeover, checked endings.**
Raven recognises the tabs it opened by the browser's own tab ID, kept in memory until the service stops, so a resumed or
later task may go on in them. The user's tabs are still never overwritten through the address bar. `desktop_open_url`
uses up Raven's own empty tab first and otherwise opens a new one. Text and addresses planned before the end of a spoken
sentence are refused and planned again. Takeover needs a move of 60 px (was 25) within one gesture; a rest of 0.5 s
starts a new one, the first 1.5 s after a start or resume are free, and volume and media keys do not count. Clicks and
other keys pause at once, as before. Web steps have one way in, `desktop_open_url`; the Chrome tools serve only a tab
opened with `navigate`, and all but `navigate` and `gmail_read` are offered only once that tab exists. A final answer right after a failed step is checked against the screen once, which costs one
more model call. Status: built.

**D084 · 2026-12-25 · Notch, agents and a queue for the PC.**
Approved by the user from the Figma drafts. The notch replaces the floating status label. It is a separate transparent
window that lets clicks through outside its shape and is kept out of Raven's own screen recording. Moving the mouse to
it does not count as taking over; moving anywhere else still pauses the task. It shrinks to a thin line when an app
fills the screen or when Raven's own window is under it. An agent is a saved set of instructions, apps, speed and
permissions, checked by the service, not only described to the model. A chat belongs to one agent, so choosing another
starts a new chat. One task holds the mouse and keyboard at a time; the user can reorder the queue. Agents that control
the PC cannot also work in the background. Passwords, payments, sending and deleting are never offered as permissions.
The Act or PC mode picker is gone: "Any agent" uses the PC when it is available, and the built-in "Browser and files"
agent never does. Closing the window keeps Raven in the tray. Status: built.

**D083 · 2026-12-22 · Whole-screen live video, browsers by sight, free Gemini kept.**
Three choices by the user. (1) The model watches the whole screen, not only the driven window (supersedes that part
of D075). One recorder runs for the task: 4 fps, last 10 s, in memory only. Password managers, terminals, security
windows and programs that cannot be identified are painted black, and no frame is kept when the window list cannot be
read. Other visible windows, such as chats or email, do reach the provider. Coordinates are still measured on a
separate sharp picture of the driven window. (2) PC control may click and type in the user's own browser (supersedes
the browser block in D074). New pages open in a new tab. Password fields, payment, send and delete controls stay with
the user. (3) PC tasks stay on the configured free Gemini model; the saved OpenAI key is not used (D080 unchanged).
Clips are capped at 12 changed frames because 24 took 3 to 7.4 s per answer, against 1.1 to 3.3 s for 12.
Failed inputs now return the current state, an identical call is refused after two failures, and a task stops after
ten failures without a success. Status: built.

**D082 · 2026-12-20 · Desktop shell and local file actions.**
Keep the composer and live controls in the main pane. Collapse history and documents into drawers when space
is limited. Respect the system motion preference. Render reply formatting as React elements and keep original
text available through Copy reply. Only the Electron main process may resolve Blender file actions. It checks
the export directory, generated names and actual file location before revealing a file or reading a preview.

**D081 · 2026-12-20 · Autonomous builds for new Blender assets.**
Use a factory-startup Blender worker and the existing restricted script runner. The live bridge retains its file
restrictions. A trusted worker owns the fixed save and export operations. The service publishes one uniquely
named folder only after the Blender project reopens, the GLB round-trips and a preview renders. This separates
new builds from the user's working scene. Generated code still runs on the user's machine under the existing
bridge restrictions. A separate process provides scene isolation and cancellation, not a security sandbox.
For suitable solids, expose a profile generator, vector ornaments and material baking as tools the model can
compose. Check dimensions and triangle limits when specified in recognized forms. Return errors for revision.
When screen vision is enabled, include the two-view render in the provider's next request. As with screen
frames, JPEG bytes are omitted from the checkpoint. The PNG is a local project deliverable.

**D080 · 2026-12-20 · Explicit Gemini model selection overrides rotation.**
When both RAVEN_PROVIDER=gemini and RAVEN_GEMINI_MODEL are set, use the Gemini adapter directly.
A saved OpenAI key remains available for other configurations. This supersedes D078's key priority for this case.
The desktop displays the active model separately from stored credentials. The offline fixture still takes precedence.

**D079 · 2026-12-19 · Desktop sessions, input ownership and voice startup.**
One microphone session belongs to a chat and mode. The decoder warms separately, and the listener buffers speech
until it is ready. A closed listener cannot deliver a command. PC control may use connected Chrome tools through
the existing leased, approval-aware bridge. A resumed PC task must focus and observe again. Completed PC turns
supply follow-up context within that chat. Windows input takeover requires explicit resume. The Tk overlay shows
fixed activity names and step counts, so commands and page data stay out of its status text. The agent settings
row stores instructions, input speed, shortcut and screen sharing. The service environment can disable vision.


**D001 · 2026-12-01 · Target Windows 11 + current stable Chrome only.**
Plan assumption; dev machine is Windows 11 Home build 26200 with Chrome installed. Status: assumed, awaiting explicit confirmation.

**D002 · 2026-12-01 · Python 3.12 for the agent service, managed by uv.**
Machine default is Python 3.14; wake-word and audio dependencies (onnxruntime, etc.) are likely to lag on 3.14. uv pins the interpreter per project (`services/agent/.python-version`). Revisit when the wake spike confirms what 3.13/3.14 support exists.

**D003 · 2026-12-01 · Electron main process owns the service token; renderer never sees it.**
Renderer talks only to a minimal preload API. Prevents untrusted renderer content from calling the service directly.

**D004 · 2026-12-01 · Local HTTP on 127.0.0.1 with Bearer per-install secret; `/health` is the only unauthenticated route and returns no user data.**
Plan section 14. CORS is not relied on; the service sends no CORS headers, so browser pages cannot read responses.

**D005 · 2026-12-01 · Gemini via the `google-genai` SDK; model ID required from `RAVEN_GEMINI_MODEL`.**
No default model is hardcoded (plan section 15). Service refuses to start the Gemini provider without it.

**D006 · 2026-12-01 · API key from `GEMINI_API_KEY` env var, else Windows Credential Manager (`keyring`, service `raven`, user `gemini_api_key`).**
Never written to the repo, renderer, logs or SQLite.

**D007 · 2026-12-01 · Labelled offline provider `offline_fixture` for tests and network-failure demos.**
Every reply is prefixed `[OFFLINE FIXTURE]` and stored with `simulated = 1`. It is never selected implicitly: `RAVEN_PROVIDER` must be set explicitly.

**D008 · 2026-12-01 · JSON Schema files are the canonical contracts; Pydantic and TS types mirror them and are checked by tests.**

**D009 · 2026-12-01 · Hand-written SQL migrations, applied in order and recorded in `schema_migrations`.**
Small, auditable, no ORM dependency. Each migration runs in a transaction.

**D010 · 2026-12-01 · Milestone 1 desktop is a plain workspace window, not the notch.**
Proves the request path first; notch is milestone 7. Service is started separately in dev (`scripts/dev.ps1`); desktop-managed supervision comes with packaging.

**D011 · 2026-12-01 · No git yet (user instruction).** `.gitignore` is prepared for when the repo is initialised.

**D012 · 2026-12-01 · Pinned versions for milestone 1.**
Desktop: Electron 45.5.0, React 19.3.1, Vite 8.4.0, TypeScript 5.9.3 (the 7.x native compiler port was skipped for stability; revisit later).
Service: FastAPI 0.165.0, uvicorn 0.55.0, Pydantic 2.14.4, google-genai 3.6.1, keyring 25.7.0; exact versions in `services/agent/uv.lock`.

**D013 · 2026-12-01 · Electron main and preload are bundled by Vite as CommonJS; `tsc --noEmit` type-checks.**
Lets main, preload and renderer import the shared contract types without TypeScript `rootDir` problems. The preload bundle requires only `electron` (sandboxed preloads cannot load local chunks); this was checked on the build output.

**D014 · 2026-12-01 · The IPC handlers only accept calls from the bundled renderer URL (`file://…/dist/renderer/index.html`).**
Every IPC argument is validated in main (ID regex, text length 1–8000) before it reaches the service.

**D015 · 2026-12-01 · Gemini request policy ported from the JP Browser project (`E:\JPBrowser\src\ai`).**
Reimplemented in Python for `google-genai` (the JP Browser code is TypeScript over raw REST):
retry 5xx / network errors with 0.8 s · 2ⁿ backoff (3 attempts), honouring `Retry-After` or Gemini `RetryInfo.retryDelay`, capped at 30 s;
on 429 switch to the next model in `RAVEN_GEMINI_FALLBACK_MODELS` (sticky for the process, logged, counted), and back off only when no fallback remains;
after 3 failed 5xx attempts (e.g. 503 overloaded) hand that request to the next fallback model, not sticky (added after the first live run hit a persistent 503); cap each attempt at `RAVEN_GEMINI_ATTEMPT_TIMEOUT_S` (default 20 s) and hand a hung request to the next fallback model at once (added after the second live run timed out at 60 s on one call); skip a fallback model that returns 404; dedupe identical concurrent requests; expose counters on `/status`; Gemma models get the system prompt folded into the user turn and are skipped for tool requests;
optional structured output (`response_schema`) plus a tolerant `parse_json_object`.
Differences from JP Browser, on purpose: a 429 falls back immediately instead of after three backoff retries (lower voice latency);
the fallback pool is configuration, not a hardcoded model list (plan section 15); the whole sequence stays inside the per-request timeout;
no result cache, because chat replies depend on live conversation state. The SDK's own retry is off by default (checked in 3.6.1), so retries are not doubled.

**D016 · 2026-12-01 · Milestone 2 split into 2a and 2b.**
2a (done): MV3 extension with extractor, element registry and the page actions, verified on deterministic fixtures, plus a developer popup. 2b: native-messaging host, authenticated link to the service, Gemini tool loop, and one supported real site. Each half can be verified on its own.

**D017 · 2026-12-01 · Extension tests inject the built bundle into installed Chrome through `playwright-core`.**
Branded Chrome (158 here) ignores `--load-extension`, and downloading a Chromium build was avoided. The same `__raven.handle` the extension's message listener calls is driven directly. Trade-off: main world instead of isolated world. The unpacked extension is loaded and checked by hand.

**D018 · 2026-12-01 · Element IDs are stable per document; only the latest snapshot is actionable.**
A WeakMap numbers each node once (`e<n>`, tables `t<n>`). Each action must cite the current `snapshot_id`; a detached node or a changed role/label/tag fingerprint makes the action `stale`. A new document means a new content-script instance, so old IDs can never resolve.

**D019 · 2026-12-01 · Page input uses DOM events, verified by read-back.**
Fill uses `execCommand('insertText')`, falling back to the native value setter plus `input`/`change` events, so framework state updates (T-ACT-02). Click dispatches pointer/mouse events, then calls `element.click()` after checking that the target is not covered (hit test at its centre). Every mutation settles (no DOM changes for 200 ms, at most 2 s), re-observes, and reports `succeeded` only when a change was observed, otherwise `uncertain`. Nothing is retried. Trusted CDP input is deferred.

**D020 · 2026-12-01 · Sensitive fields: values never extracted, fill refused.**
Password inputs, password / one-time-code / card `autocomplete` values, and names like pass, cvv, otp, ssn or pin. Matches the plan's exclusion of password and payment handling.

**D021 · 2026-12-01 · M2a permissions: `activeTab`, `scripting`, `webNavigation`, `storage`; no host permissions.**
Least privilege until the agent loop needs to follow navigations (M2b decides optional host permissions per origin).

**D022 · 2026-12-02 · Default provider is the Experiential Labs gateway with DeepSeek V4 Flash; Gemini on hold.**
User decision. Experiential is OpenAI Chat Completions compatible (`https://api.experientiallabs.ai/v1`, `xpl_` key, `Authorization: Bearer`).
The Gemini adapter stays, is tested, and is selectable with `RAVEN_PROVIDER=gemini`. The model slug is still configuration (`RAVEN_EXPERIENTIAL_MODEL`), not code.
Data note: in the gateway catalog (2026-12-02) the slug `deepseek-v4-flash` is marked retention `not_zdr`, while `deepseek-v4-flash-0731` is `zdr_enforceable`; account-wide zero data retention can be switched on in the gateway.

**D023 · 2026-12-02 · Shared retry policy (`providers/resilient.py`); Experiential adapter over plain httpx.**
The retry / fallback / hang-cap / dedup loop moved out of the Gemini adapter into `ResilientProvider`; both adapters subclass it (Gemini tests unchanged and passing).
The Experiential adapter uses `httpx` (already installed) rather than the OpenAI SDK: no new dependency and no second hidden retry layer.
Following the gateway's docs: errors are classified by `error.code`, `Retry-After` is honoured, `insufficient_quota` and 4xx are never retried, a 200 with `x-gateway-warning: empty_completion` is a non-retryable empty answer, and each logical request sends one `Idempotency-Key` (reused across its retries, new per model) so a retry cannot bill twice.
The gateway's own route failover for one model is kept but capped (`gateway.retry = {max_attempts_per_route: 1, max_total_attempts: 3}`) so the two layers do not multiply.
Per-attempt cap is 45 s for Experiential (reasoning models), 20 s for Gemini; `RAVEN_ATTEMPT_TIMEOUT_S` overrides both.

**D024 · 2026-12-02 · Use the gateway's free core models: DeepSeek V4.1 Flash, fallback GPT-6 Luna.**
User asked for strong free models after the account showed $0.00 credits. The gateway's "Free core" allowance (card-verified accounts) covers GPT-6 Luna, DeepSeek V4.1 Flash and Clef: 10 requests and 250,000 input tokens per minute per model, 1 million tokens per day shared, reset 00:00 UTC. Both models answered live at cost $0.00 (Clef is not callable with this key).
Configuration: `RAVEN_EXPERIENTIAL_MODEL=deepseek-v4.1-flash`, `RAVEN_EXPERIENTIAL_FALLBACK_MODELS=gpt-6-luna`. On `free_limit_reached` Raven switches to the fallback model and passes on the gateway's reset time.
Caveat: the docs say core free use "continues on credits at list price" once the allowance is spent. With a $0 balance nothing can be charged; if credits are added later, use beyond the free window would be billed.

**D025 · 2026-12-02 · Browser link: Chrome native messaging → Python host relay → authenticated local WebSocket.**
The extension keeps one `connectNative("com.raven.host")` port open (it also keeps the MV3 worker alive). The host (`raven_agent.native_host`) is a bounded relay: 4-byte framed JSON on stdio, frames from Chrome capped at 4 MB, to Chrome at Chrome's 1 MB; it re-checks the caller origin, never logs payloads, reconnects to the service with backoff, and exits when Chrome closes the port. The service side (`/browser/connect`) needs the same per-install Bearer token as every route, so a web page cannot use it. Requests are correlated (`id`) and time-limited; one link at a time.
Registration (`scripts/install-native-host.ps1`): a launcher `.cmd` and the host manifest under `%LOCALAPPDATA%\Raven\native-host`, plus one `HKCU\Software\Google\Chrome\NativeMessagingHosts\com.raven.host` value; `uninstall-native-host.ps1` removes them. The extension ID is fixed by a public `key` in the manifest (`ncogohoognjejamlfkddmhlgmjajenio`); no private key was kept (not needed for an unpacked extension).

**D026 · 2026-12-02 · Raven acts only in tabs it opened; host permissions are minimal by default.**
`open_tab` creates the task's tab and records it as owned (kept in `storage.session` across worker restarts); `observe`/`act`/`close_tab` refuse any other tab (`tab_not_owned`). Host permissions: `https://*.wikipedia.org/*`, `http://127.0.0.1/*`, `http://localhost/*`; broader http(s) access is optional and only granted by the user from the popup. No `tabs` permission (it would expose every tab's URL).

**D027 · 2026-12-02 · Agent loop policy (service-side).**
The model gets 8 tools (navigate, observe_page, fill_element, click_element, select_option, scroll_page, extract_table, expand_region) and never supplies task, action, tab or snapshot IDs: the service fills them in, always with the latest snapshot. Arguments are validated against each tool's schema; navigate accepts only absolute http(s) URLs; a click that the page reports as a submission is never repeated within a task (`already_submitted`); budgets are 15 browser steps and 240 s, after which the model must summarise without tools. The system prompt marks pages and tool results as untrusted data and forbids passwords, payments and unrequested submissions. Only the newest observation is sent in full (older ones become a stub), and observations for the model are capped at 150 elements / 40 kB. Each step is appended to `task_events` (kind `step`). Tools are offered only for `mode: act` when the extension is connected; otherwise the model is told the browser is unavailable.

**D028 · 2026-12-02 · First supported real site: English Wikipedia (resolves O06 for M2b).**
Stable, no login, no consequential actions; host permission granted in the manifest.

**D029 · 2026-12-02 · Fixes from the live Wikipedia runs (stale snapshot, false "obscured", sticky fallback).**
1. *Root cause of the stale action in T-E2E-05:* Wikipedia's search button submits a form, which loads a new document. The click code only expected navigation from links, so it waited 200 ms, observed the OLD page and returned that snapshot; the next action cited it in the new document and was rejected. Fix: the page listens for the `submit` event during the click (window, bubble phase, checked after all handlers ran); an uncancelled submission that loads a new top-level document returns `navigation_expected` at once with no observation. The background also records top-frame navigation start/finish per tab from `webNavigation` and, after any click, fill or select, treats a navigation the page did not predict (script-driven) the same way; waiting uses those records, so a load that finishes before the wait starts is not missed. The service observes the page itself whenever an action returns stale or without an observation, so the model never plans on an old snapshot.
2. *False "obscured" when Chrome is minimized:* with no rendered viewport, `elementFromPoint` returns null, which was treated as "covered". Now only a different element on top blocks a click; a null hit test proceeds and is recorded as `hit_test: unavailable (…)`. Page scrolling uses a fixed screenful when the viewport height is under 100 px (it previously scrolled 0 px). Confirmed by the user: Chrome was minimized during the failing runs.
3. *Fallback model stuck for the process:* DeepSeek's free tier allows 250,000 input tokens a minute, which a few observations can use up, and the rate-limit switch to GPT-6 Luna was sticky until restart. The switch now expires after 120 s (`switch_cooldown_s`).

**D030 · 2026-12-02 · Canonical document model with typed tables; DOCX and the chat preview are renderings of it.**
`documents/model.py`: Document (title, summary, tables, notes) → Table (typed columns, rows with stable never-reused IDs, totals) → Cell (value, status known/unknown/inferred, source URL or "user", note). Column types: text, number (optional unit), currency (ISO code required), duration (unit required), date (ISO), url. Values are validated and normalised per column ("₹1,20,000" → 120000). Unknown is explicit and never rendered as blank or zero; omitted columns become unknown. Bounded edits: add_row, update_cell, remove_row, sort (unknowns last), add_column, remove_column, set_totals. Row selection by match must be unique; several matches return the candidates so the assistant asks. Headings beyond the title/table titles, free paragraphs and lists are not modelled yet (summary and notes only).

**D031 · 2026-12-02 · Provenance is enforced by the service.**
A cell, or a `record_findings` entry, may cite a URL only if Raven observed that page in the current task, or the URL is already a source of the document being edited; otherwise the tool call fails with `unverified_source`. Values the user states use source "user" (trusted to the model; not verifiable). The model gets `record_findings` because only the newest page observation stays in its context.

**D032 · 2026-12-02 · Artifacts and immutable versions (migration 0002).**
`artifacts` and `artifact_versions` (model JSON, relative file path, SHA-256, task, change summary). DOCX files live under `<data dir>/artifacts/<id>/<slug>-v<n>.docx`. Each write renders to a temp file, reopens it with python-docx and compares every table cell with the model, then `os.replace`s it into place; a failed check never replaces anything. Every edit is a new version; older versions and files are never modified (originals preserved). The desktop opens files only under `<data dir>/artifacts`, only `.docx`, and only when the hash still matches.

**D033 · 2026-12-02 · The chat preview is built by the service from the same formatter as the DOCX.**
`GET /documents/{id}` returns `preview` (cell texts, statuses, source numbers) produced by the same `display()` used for Word, so the panel and the file cannot disagree (T-DOC-15). The renderer never receives filesystem paths.

**D034 · 2026-12-02 · Model-facing observations reduced to 120 elements / 30 kB.**
Token cost per research task was 150k; the free tier allows 10 requests a minute per model, which a 3-item research task exceeds, so the fallback model finishes it.

**D035 · 2026-12-03 · Tasks run in the background under a task runner (`tasks.py`).**
`POST /chats/{id}/messages` with `wait: false` returns 202 and a task id; with `wait: true` (default) it answers when the task ends or pauses. One active task per chat (`task_in_progress`), one browser-using task at a time; both are in-memory leases, so a crash cannot leave them stuck. The desktop follows tasks through `GET /events?task_id=&after=<seq>` (sequence numbers, so a reconnecting client misses nothing); polling every 600 ms only while a task runs, nothing while idle.

**D036 · 2026-12-03 · Write-ahead action records and resumable state (migration 0003, `task_checkpoints`).**
Before every mutating tool (navigate, fill, click, select, create_document, edit_table) a `before_action` record is written; the outcome follows as `after_action`. Every step saves the compacted conversation, owned tab, visited URLs, visit counts and counters as the resumable state (only the newest row keeps it). `GET /tasks/{id}/checkpoint` returns the shared checkpoint contract.

**D037 · 2026-12-03 · Pause, stop and resume semantics.**
Checked in code at safe points (before each model call and each tool call), never by the model. A model call in flight is cancelled at once (nothing outside Raven changes during it); a browser or document action in flight is allowed to finish so its outcome is recorded. Pause → `paused` with a checkpoint; tool calls not yet run get a synthetic "skipped" result so the saved conversation stays valid. Stop → `cancelled`, with `completed_effects`, `uncertain_effects` and the note that stopping does not undo them. Resume revalidates Raven's tab (`tab_info`), never reuses element ids, and tells the model what was interrupted. Graceful shutdown pauses running tasks.

**D038 · 2026-12-03 · Restart reconciliation.**
At startup, tasks left `running` become `recovering`. A write-ahead record without an outcome is reconciled: document actions are decided from the saved versions (local and transactional); browser actions are marked uncertain. An interrupted click (could have submitted) puts the task in `waiting_for_user`; otherwise `paused`. Raven never re-sends or re-submits by itself.

**D039 · 2026-12-03 · Fixes from the live M4 runs.**
(1) A model error after the task already did work leaves it `waiting_for_user` (resumable) instead of `failed`. (2) Tool-loop output budget raised to 4,096 tokens (DeepSeek spent 2,048 on hidden reasoning and returned nothing). (3) A third navigation to the same page in one task is refused (`repeat_visit`), after a resumed run bounced between two pages ten times. (4) Same-page `#fragment` navigation no longer waits 20 s for a load that never happens. (5) New `year` column type so years are not shown as "1,610". (6) An edit to a document whose Word file was changed outside Raven returns `needs_confirmation` first; the changed file is kept.

**D040 · 2026-12-04 · Transcript cleanup: deterministic rules first, model optional and checked.**
`voice/cleanup.py`. Rules remove fillers (standalone um/uh/er/hmm…; meaningful words such as "like" are kept), stutters ("I I", "w- want") and self-corrections where a correction cue (no, sorry, I mean, actually, wait, make that, nahi…) joins two values of the same kind (weekday, month, number with unit, clock time, capitalised name), searching up to five words back ("5 baje rakho, nahi nahi, 6 baje" → "6 baje rakho"). A cue without same-kind values on both sides is meaning and stays ("No, don't delete"). `check_preserved` verifies that every number, negation and capitalised name of the raw transcript survives except values a recognised correction replaced. An optional model pass is accepted only if it passes that check; otherwise the rules result is used and the rejection recorded. The raw transcript is always returned so the user can restore it. Not handled yet: ordinals ("the 15th, no, the 18th" is left unchanged).

**D041 · 2026-12-04 · Engine candidates for wake word and speech-to-text (licences checked on PyPI, 2026-12-04).**
Wake: Vosk 0.3.45 (Apache 2.0, offline; "Raven" as a grammar-restricted keyword, no training) is the first candidate; openWakeWord 0.6.0 (Apache 2.0 code, but its pretrained models are CC BY-NC-SA, and a custom "Raven" model needs a training run) second; Porcupine 4.0.3 needs a Picovoice account key and is proprietary for custom words, so it is not preferred. Speech-to-text: faster-whisper 1.2.1 (MIT; models MIT), local. Audio capture: sounddevice 0.5.6 (MIT). Nothing has been downloaded beyond PyPI packages for capture.

**D042 · 2026-12-04 · Feasibility tooling before integration.**
`scripts/spike-period-key.ps1` (low-level keyboard hook that reads only the "." key; observe / exact / scoped modes; UI Automation decides "editable"; JSON report) and a synthetic SAPI corpus (`raven_agent.spikes.synth_corpus`, 248 files, labelled synthetic) for offline wake and STT comparisons. Real-microphone and real-typing measurements need the user.

**D043 · 2026-12-05 · Approvals: a commit-word gate in code, single-use, persisted as a wait.**
A `click_element` is a commit click when its role is button, link or menuitem and its label matches `\b(send|submit|book|pay|proceed|confirm|place order|buy|checkout)\b` (case-insensitive), or when the control is a form submit button (`submit: true`, added by the extractor for `input[type=submit|image]` and for `<button>` with a missing or submit type inside a form). Such a click is refused with `approval_required` unless the user approved that exact control (key = normalised URL + role + lower-cased label) in this task. `request_approval(summary, target_id, kind)` raises `TaskWaiting`, the task becomes `waiting_for_user`, and `POST /tasks/{id}/approval {decision}` resumes it. Approval is single use: it is consumed on the click attempt, so a stale or already-submitted result spends it and the user must approve again (fails safe). A denial is remembered and the same control stays refused. Plain Resume is refused while an approval is pending. The wait is checkpointed with the existing kind `paused` (the migration 0003 CHECK constraint allows no `waiting` kind), and the details travel in `state["waiting"]`, so a restart brings the task back still waiting. The user-role "[Raven]" note is used for resume notes instead of a system message, because the system prompt is built once per run.
*Amended 2026-12-05 (final review fix pass).* (1) The gate fails closed: `click_element`, `fill_element` and `select_option` on an id that is not in the latest observation (or merged from an `expand_region` result of the same snapshot) are refused with `unknown_target` and never reach the browser. (2) The approval key is bound to what the user saw: normalised URL (the fragment is kept for `mail.google.com`, where the open thread lives) + role + label + the element's container (`parent`: its form or dialog id) when present. (3) Invalidation: any mutating call other than the approved click (`fill_element`, `select_option`, `navigate`, a click on another element) clears unconsumed approvals, and a new `request_approval` replaces an earlier one. (4) The approval card shows the target ("Button: Send") and up to 10 non-sensitive fields of the same container (values capped at 500 characters; fields the extension reports with a null value, i.e. sensitive, are never shown), and the tab is brought to the front. (5) Defence in depth: the extension refuses a click on a commit control (button/link/menuitem with a commit-word label, or a form submit control) with `approval_required` unless the act request carries `approved: true`, which the service sets only for a click that passed the gate because of an approval. `approved` is an optional boolean in the action-request contract.

**D044 · 2026-12-05 · Payment hard stop.**
The extension reports `signals.payment{detected, signals[]}` on every observation: card-type fields (`autocomplete` cc-*, or card number / CVV / expiry labels), an iframe from a payment provider host (stripe.com, razorpay.com, payu.in, paytm.in, juspay.in, cashfree.com, billdesk.com, ccavenue.com, phonepe.com, subdomains included), a payment URL, or a primary "Pay" button. The URL pattern was narrowed to `/payments?` followed by `/`, `.` or the end, plus `checkout/pay` and `/pay/`, because the first pattern matched the negative fixture "Pay attention…". A path such as `/payment-xyz` with no other signal is therefore not detected (live check in Task 11). When the service sees `detected: true` the tab is `payment_locked` for the task: navigate, fill, click, select and scroll are refused with `payment_locked` (reading tools stay allowed), the task waits with kind `payment` and the reason "Reached payment page — over to you", and the tab is brought to the front. A detection is never undone within the task. False positives stop safely. `T-WEB-27` shows zero `act` or `open_tab` calls after the payment observation.
*Amended 2026-12-05 (final review fix pass), to spec 3.4.* Pay buttons: the whole text is "Pay", or "Pay " followed by ₹, Rs, INR, a digit, "now", "securely", "with", "using" or "via" ("Pay attention" and "Pay later?" stay negative). New signal `heading:<word>`: a visible h1-h4 or `role=heading` matching UPI, credit/debit card, card details, net banking or payment option(s), together with a rupee amount (`₹ 1`, `Rs. 1`, `INR 1`) anywhere on the page; a "Payment options" FAQ without an amount is not a payment page. The payment wait now carries `detail.summary`: the most recent approval the user granted (persisted across resumes), shown under "Reached payment page — over to you". On `mail.google.com` the text-based signals (pay-button text, heading + amount, "enter/verify OTP" text) are skipped, because email bodies are other people's text; structural signals (card fields, provider and captcha iframes, visible password or one-time-code inputs) still apply there.
*Amended 2026-12-06 (live BookMyShow seat selection).* On the BookMyShow seat-layout route, the button in the "Proceed to pay for selected seats" group and its matching duplicate open checkout. The detector skips the button-only payment signal for these controls. Both still require approval under D043, and all independent signals (payment URL, provider iframe, card fields, or payment heading and amount) still lock the task. Verified offline in T-WEB-47.
*Amended 2026-12-06 (live BookMyShow payment methods).* The service also locks on the BookMyShow order-summary route when the observation contains at least two distinct recognized payment-method buttons. Contact Details shares this route and does not match on its own. T-WEB-50 covers the recorded live observation and the next-click refusal.

**D045 · 2026-12-05 · Handover for sign-in, one-time codes and CAPTCHAs.**
`signals.handover{detected, kind, reason}` covers visible password or one-time-code fields, reCAPTCHA and hCaptcha iframes, and a sign-in or OTP dialog. The task waits with kind `handover` and the tab is focused (`focus_tab`, best effort). The wait is acknowledged once per page and kind: after the user resumes, the same page and kind do not raise a second wait. Raven never fills or clicks anything on such a page, including a "Verify" button; the user finishes it. "Verify" is not a commit word, and the plan's step "Verify needs its own approval" was dropped for that reason (spec 3.5). In the fixture flow the user signs in during the handover, the resumed observation is the payment page, and the lock follows (T-WEB-27). A missing grant is reported as a tool error `site_not_granted`, emitted only when the extension reports `granted:false` (from `chrome.permissions.contains`); a page that simply cannot be read stays `observe_failed`, so a DNS or error page does not mislead the user into granting access.

**D046 · 2026-12-05 · Site recipes and the Gmail reader.**
`sites/gmail.md` and `sites/bookmyshow.md` hold short how-to rules. When Raven's tab reaches a matching host the loop adds the recipe once per task as a "[Raven]" user note. The `gmail_read` tool returns the inbox or search list (at most 50 rows with sender, subject, snippet, date, unread and attachment flags) or the open thread (8 KB per message, 30 KB in total, with truncation flags). Row ids are clickable element ids of the current snapshot and carry a fingerprint, so a changed row gives `stale` instead of opening another email. The output is marked `untrusted_email_content`. Selectors sit in one table (`gmail.ts`); when they fail the tool returns `unsupported_layout` and the model falls back to the generic tools. `gmail_read` is on the bridge method allowlist (a Task 8 fix: it had been rejected as `bad_method` on the real bridge while fake bridges hid it).

**D047 · 2026-12-05 · BookMyShow uses the accessibility seat picker, and the extractor handles late and overlaid controls.**
The seat map is a canvas, so the recipe tells the model to open "Open accessibility seat selection" and use the quantity, category and row dropdowns plus one button per seat. Extractor changes from the probe: a fixed, high-z-index element covering most of the viewport is reported as a dialog; buttons with no accessible name take their inner text; a click that changes nothing is retried once after the page settles (500 ms quiet, 3 s cap, spec 3.6). The retry is skipped when the target label is a commit word, so an approved Proceed or Book click is never repeated. Every click now waits at least 500 ms. Everything on BookMyShow after the seat picker (Proceed, sign-in, the payment page) is unverified; the fixture flow proves Raven's logic, not the site.

**D048 · 2026-12-06 · Word and Excel share the typed table model and artifact history.**

Store the Office format with the artifact, defaulting older records to DOCX. Excel uses native tables, filter-aware subtotal formulas and optional native charts. Model-supplied text is written literally, and only the renderer creates subtotal formulas. Both formats use the existing bounded edit tools, provenance checks, file hashes and immutable versions.

**D049 · 2026-12-06 · Use Gemini 3.1 Flash-Lite in the regular Raven profile.**

The user requested the provider switch. Raven keeps the model and provider configurable and preserves Gemini continuation signatures during tool calls and checkpoint recovery.

**D050 · 2026-12-06 · Revise a verified copy of the native After Effects project.**

Raven edits titles, text, duration and keyframe times in a staged AEP. A successful render publishes the two files as the next version of the same artifact. The previous project and video keep their own paths and hashes.

**D051 · 2026-12-04 (recorded 2026-12-08) · Wake word: Vosk with decoy vocabulary, final results, confidence 0.7. Provisional until real microphone data.**
`voice/wake.py` limits Vosk small-en to a grammar of "raven" plus decoy words that sound alike (haven, heaven, raisin, ravine, robin and others), so near-misses resolve to a decoy rather than to "raven". A detection counts only on a final result at confidence ≥ 0.7. On the synthetic SAPI corpus (140 wake samples, 90 near-misses, 72 held-out near-misses, 38.5 minutes of negative speech; `tests/evidence/voice-eval-wake.json`):

| Vocabulary, threshold | Recall | Near-miss triggers | Held-out triggers | False activations per hour | Real-time factor |
|---|---|---|---|---|---|
| keyword only, 0.7 | 140/140 | 55/90 | 17/72 | 1.6 | 0.027 |
| decoys, 0.5 | 140/140 | 8/90 | 8/72 | 1.6 | 0.030 |
| **decoys, 0.7 (chosen)** | **140/140** | **7/90** | **7/72** | **1.6** | **0.030** |
| decoys, 0.9 | 137/140 | 7/90 | 5/72 | 0 | 0.030 |
| open vocabulary, 0.5 | 131/140 | 0/90 | 0/72 | 0 | 0.18 |
| open vocabulary, 0.7 | 128/140 | 0/90 | 0/72 | 0 | 0.18 |

Decoys cut near-miss triggers from 55 to 7 at no recall cost. 0.9 loses three noisy wake samples to save one false activation in 38.5 minutes. The open vocabulary is the cleanest but misses 6–9 % of wakes and costs six times the CPU. Partial-result triggering was rejected (286 false activations per hour). Remaining near-miss triggers: "raisin", "ray when", "driven", "maven", "reverend". A two-stage check (decoys, then confirm with the open vocabulary) is a later option if real-microphone false activations are too high. openWakeWord (D041) is not pursued: its pretrained models are non-commercial and a custom word needs training. This choice is revisited after T-WAKE-02 (real microphone, user-run).

**D052 · 2026-12-04 (recorded 2026-12-08) · Speech-to-text: local faster-whisper base.en, CPU int8.**
The user chose local recognition (resolves O05), so audio never leaves the device. On 16 synthetic commands (`tests/evidence/voice-eval-stt.json`) the mean word error rate is 8.4 %, mostly formatting ("4 pm"/"4pm", "rupees"/"Rs"). It takes 0.72 s per 3.7 s utterance, and the model loads in 0.4 s. The real errors are names: Kangchenjunga became "Cancinjunga", and Priya became "pre-a" in one voice. The planned mitigation is to pass names from the chat's documents and entities as `hotwords` or `initial_prompt`. Audio is passed as numpy samples, because faster-whisper's file decoder fails with the installed PyAV (`metadata_errors` TypeError).

**D053 · 2026-12-08 · Speech-to-text gets name hints from the chat's documents as an initial prompt.**
`voice/stt.py`. `document_hints` collects name-like phrases from document titles, table titles and text-column cells. It skips URLs, plain numbers, and common words that are capitalised only because they start a sentence. Phrases are ranked by frequency and capped at 30. `Transcriber` passes them to faster-whisper as `initial_prompt` ("Names: …", at most 200 characters). Audio is always passed as samples. On the 16 synthetic commands with 16 plausible chat names, 11 of which never occur in the audio (`tests/evidence/voice-eval-stt-hints.json`):

| Mode | Mean WER | Names correct | Hint names inserted | Seconds per utterance |
|---|---|---|---|---|
| no hints | 8.4 % | 11/14 | 0 | 0.99 |
| **initial prompt (chosen)** | **3.1 %** | **14/14** | **0** | **0.97** |
| hotwords | 6.2 % | 14/14 | 0 | 1.00 |

The prompt fixed "Cancinjunga" and "pre-a" without slowing decoding. Hotwords fixed the names too, but left more formatting errors. Title words such as "Laptop" can still pass as names. They were harmless here. The service integration (M5 item 4) will call `Transcriber` with the hints of the active chat.

**D054 · 2026-12-08 · Reference replicas are native multi-section projects driven by local analysis.**
`motion_project.py`, `after_effects_project.jsx`, `reference_analysis.py`, `windows_ocr.ps1`. Raven stages typed sections (`motion_section`). Each becomes its own composition of live text, shapes, solids, gradients, masks, track mattes, text animators, expressions and nested precomps. `motion_project_build` builds them into a master, renders, reopens and inventories the project, so every text layer stays retypable through `edit_motion_graphic`. The reference is analyzed on the device. FFmpeg samples frames for segments, colours and content boxes. Windows OCR reads on-screen text with timing, position, size and colour. A spectral-flux detector finds onsets, tempo and a beat grid. Only that bounded text goes to the model. The reference picture appears only as a hidden, non-rendering guide layer, and its soundtrack only as a linked audio layer. Raster artwork (photos, 3D renders, illustrations) cannot be redrawn natively, so it becomes a labeled placeholder.

**D055 · 2026-12-08 · A deterministic draft turns the analysis into sections before the model edits them.**
`reference_draft.py`, tool `motion_reference_draft`. In the first live run, Gemini 3.1 Flash-Lite turned the 17 KB analysis into 6 one-layer sections with wrong timings and OCR noise copied in. The draft now stages one section per measured segment. It adds live OCR text at the measured box, size, colour and timing (typewriter for typed lines, word reveal otherwise), measured shapes with eased box motion, corner-colour gradient fields and labeled raster placeholders. OCR fragments are de-duplicated against the fullest overlapping reading, and lone icon letters are stripped. The model then fixes spelling, fonts and motion. Rejected alternative: a larger paid model (the standing rule is free models only).

**D056 · 2026-12-08 · The user's explicit edit instructions are parsed by Raven and enforced, not left to the model.**
`edit_brief.py`. Clip timestamps ("clip 2 from 0:01 to 0:04"), first and last clips, "clip A before clip B" and quoted title text are parsed deterministically from the task goal. They are listed in the system prompt as fixed points. `desktop_ae_assemble` rejects a plan that changes them (`brief_not_honored`, tolerance ±2 frames), so the model cannot substitute its own picks. Named treatments (slow-mo, speed ramp, zoom, dip to black, beat sync, title, captions) that the assembled edit lacks are returned as `requested_treatments_missing`, so they cannot be claimed.

**D057 · 2026-12-08 · Speed ramps, point zooms and beat sync are compiled to native keys.**
`editorial.py`, `after_effects_editorial.jsx`. A shot's `speed` ranges compile to linear Time Remap keys mapping output frames to source frames, and the compiler counts the output frames. Retimed shots never get handle transitions: dissolves fall back to a dip and J/L cuts to a cut. `zoom` keeps the point of interest where it sits on screen, eases in, holds and eases out, and clamps Position so the frame stays covered. It refuses to overlap a transition's Scale/Position keys. `music` lays an attached clip's audio under the edit with a gain. `beat_sync` detects that audio's beats locally and moves only unlocked, unretimed outgoing shot ends to the nearest beat within the tolerance. Locked user ranges never move. Text overlays and the opening title are live text layers. The verifier checks remap keys, overlay text and placement, and the music layer after reopening.

**D058 · 2026-12-08 · No chained ternaries in Raven's ExtendScript.**
After Effects 2020's ExtendScript evaluated `a === "top" ? .14 : a === "center" ? .5 : .86` as 0.5 for "top". This put a "top" overlay in the centre, and the verifier used the same expression, so it agreed. Overlay placement, text justification anchors and animator units now use lookup tables or explicit branches. The native test checks the overlay's pixels.

**D059 · 2026-12-08 · Native assembly is offered without the local vision model.**
`desktop_ae_assemble` and `desktop_ae_audio` only need attached footage. Visual review tools are still added when the loopback vision server runs. An instruction edit with the user's own timestamps does not need pictures.

**D060 · 2026-12-14 · Professional finishing uses Raven-written After Effects expressions behind one controls layer.**
`editorial.py`, `after_effects_editorial.jsx`. Raven supports camera shake and flashes on impacts, a beat pulse from the detected music grid, elastic pop-in text and motion blur. These are named treatments with numeric parameters, and Raven compiles them into expressions. The model never writes expression code: a small model writes unreliable expressions, and fixed templates keep the code safe and checkable.
- **Shake:** a decaying sum of sines, not `wiggle`. Its value at each frame can be computed in advance and checked.
- **Edit controls:** every strength reads a slider on one null, with Shake amount %, Beat pulse % and Flash %, the way an editor rigs a project for quick retuning.
- **Verification after reopening:** the saved project must keep each expression enabled with no expression error. Each expression is also evaluated at a probe frame, and the result must match the value Raven computed in Python. The native test also checks the rendered pixels.
- **Not done:** speed ramps stay linear Time Remap for frame-exact timing.

**D061 · 2026-12-14 · Colour grading is a per-shot balance plus one look layer, measured on the device before and after.**
`editorial.py`, `after_effects_editorial.jsx`, `agent.py`.
- **Measurement:** `desktop_ae_color` decodes small frames locally and splits an interval into shots. For each shot it returns luma black, mid and white points, saturation, warmth, clipped highlights, motion and a `suggested_correct`. The model gets numbers only, which also lets Gemini pick shots in raw footage without pictures.
- **Grade structure:** each shot gets primary balance on its own layer: Levels (Individual Controls) for black, white and gamma, and Vibrance for saturation. One "Look" adjustment layer adds contrast (Brightness & Contrast), saturation (Vibrance), warmth (red and blue gamma in Levels (Individual Controls)), and a feathered inverted-mask vignette.
- **Verification:** after reopening, every effect value is re-read. After rendering, Raven measures each shot's middle frame in the source and in the render (`grade_check`).
- **Effects avoided:** in After Effects 2020, scripted values on basic Levels and Hue/Saturation did not survive a save, so neither is used.
- **Formula confirmed:** the native test checks Levels output against ((v − black) / (white − black))^(1/gamma).

## Open (need a project decision)

| ID | Question | Blocks | Owner |
|---|---|---|---|
| O01 | Team size and submission date | Schedule depth (8-week plan vs reduced scope) | Project team |
| O02 | Experiential credits / spend limit and zero-data-retention setting | Experiential provider policy | Project team |
| O03 | Period key in exact mode: consume or pass through? | Activation adapter (M6) | Project team, after spike |
| ~~O04~~ | ~~Wake engine and custom "Raven" model path~~ | **Resolved (provisional) by D051:** Vosk with decoys, 0.7; recheck after T-WAKE-02 | — |
| ~~O05~~ | ~~Speech-to-text service (local vs cloud)~~ | **Resolved by D052:** local faster-whisper base.en (user decision) | — |
| O06 | Further supported real sites for the browser benchmark (Wikipedia chosen for M2b, D028) | Evaluation | Project team |
| O07 | Document editing boundary for imported DOCX (Raven-generated documents are editable since M3) | Attachments milestone | Project team |
| O08 | College report format and rubric | Final report | Project team |

**D062 · 2026-12-17 · Teach overlay is a Tk window in the service, not an Electron window.**
The service owns the UI Automation rectangles in physical pixels; drawing in the same process avoids DPI translation
and IPC. Tk (stdlib) activates its window once at creation, so the overlay starts with the desktop session and returns
the foreground immediately; later draws never change focus (checked live). Click-through comes from WS_EX_TRANSPARENT.

**D063 · 2026-12-17 · Takeover uses low-level hooks and ignores injected input.**
Physical mouse movement over 25 px or any key pauses a desktop task; Escape twice within 0.6 s stops it. Raven's
SendInput is flagged injected and SetCursorPos does not reach WH_MOUSE_LL (both checked live), so no time-window
heuristics are needed. Callbacks reach the runner through `call_soon_threadsafe`.

**D064 · 2026-12-17 · After an action, send what changed, keyed by stable control IDs.**
A control keeps its ID while its UI Automation runtime ID lives in the same window, so a moved control keeps its ID and
its click uses the current rectangle. Change summaries use the key `desktop_changes`, which `compact()` does not stub,
so the newest full list stays as the baseline. Full lists are sent on focus, observe, a window change, after
`desktop_see`, or when more than half the controls are new or changed. Event listening is deferred to S4.

**D065 · 2026-12-17 · Multi-step plans use one `desktop_plan` tool, not parallel tool calls.**
Live, Gemini 3.1 Flash-Lite ignored a prompt asking for several tool calls per reply. A single tool whose argument is a
list of 1-8 steps is filled reliably. Steps run in order with the existing per-action checks; the plan stops at the
first failure, at a focus change, or when the user pauses or stops (checked between steps). The result carries one
change summary against the screen before the plan. Fixed 0.15 s waits after input became a WinEvent quiet period
(0.12 s, at most 1 s). `label:<label>` targets resolve at run time and must match exactly one clickable control.

**D066 · 2026-12-17 · Plans start with focus by app name; menu items use UI Automation Invoke.**
Asking the model to list windows and focus separately cost two model calls per task, so a plan's first step can focus
an app by name (its frontmost window, from EnumWindows order). Windows 11 WinUI menus ignored synthetic clicks at the
right coordinates (also after a pointer move and a hover pause, both tried live), and their items change runtime ID on
every read. Menu items are therefore chosen with the InvokePattern, and an identical rectangle identifies the same
control. Other controls keep real mouse input with the cover check.

**D067 · 2026-12-17 · Any app with a blocklist; label filter by role; risky buttons for the user.**
Desktop control accepts any visible app window except blocked executables (shells, system and security settings,
UAC and credential prompts, browsers, password managers, Raven, other AI agents). Store apps resolve to their CoreWindow
process. Control names reach the model when the role is an interface control and the text passes a content filter
(short, no addresses, paths, quotes or long numbers); content-bearing roles keep the old allowlist. Because the old
allowlist was also what kept send and delete buttons out of reach, labels matching irreversible actions are marked
`needs_user` and are not clickable. The video-editor vision tools are not extended to general apps.

**D068 · 2026-12-17 · App output is checked, not read; risky keys are the user's; vision finds controls only.**
The model still never receives app content. It can ask whether a whole word or number is shown
(`desktop_check_text`), and Raven answers true or false after searching accessible names and values locally.
Key presses that commonly send, delete or confirm are refused with `needs_user` instead of being filtered by app,
because shortcuts differ per app: Raven's known apps (APPS) keep their shortcuts and are checked only for activating a
focused risky button. For apps with few accessible controls, the local vision model returns controls (role, label,
box), never descriptions; labels pass the accessibility label filter and risky ones stay with the user. This
supersedes D067's last sentence: `desktop_see(window)` works in any allowed app, while panel descriptions remain
limited to video editors. When PrintWindow returns black (Store and WinUI apps), Raven reads the app's screen pixels
only after checking that it is in front and uncovered, with its own overlay cleared.

**D078 · 2026-12-19 · The user's own OpenAI key: paste it once, Raven uses GPT-6 Luna first.**
The sidebar takes the key; the service checks it against OpenAI's model list before saving (a wrong key or one without
Luna is refused with the reason, and the models the key can use), stores key and chosen model in Windows Credential
Manager, and rebuilds the provider at once (no restart). With a key saved, the rotation is `openai:<luna>@0` (paid: no
per-minute cap) followed by the free models as fallback. `/status` says only whether a key is saved and which model;
the key never returns to the app. OpenAI's API uses the same Chat Completions format as the Experiential gateway, so
the same adapter serves it. Model ID is configuration (`RAVEN_OPENAI_MODEL`, default gpt-6-luna). Status: built; not yet
tried with the user's real key.

**D077 · 2026-12-19 · After Effects: live ExtendScript in the open window, checked before it runs.**
Same idea as D076: `desktop_ae_script` sends the model's ExtendScript to the running After Effects (`AfterFX.com -r`)
inside one undo group; only Raven's wrapper writes a file (the result, in its temp folder). The check refuses names
that reach files, the shell (`system.callSystem`), sockets, eval/Function, `$`, `#include`, saving, rendering, imports,
preferences, `this`/`constructor`/`prototype`, and bracket access built from strings. `.remove()` is left to the user
(needs_user). A word check is a guard rail, not a security boundary. Status: built; live on After Effects 2020.
D076 update: Blender scripts that delete objects or data (`delete`, `remove`, `unlink`, `clear`...) are refused as
needs_user; bmesh geometry edits stay allowed. A prompt rule alone did not stop the model deleting Camera and Light.

**D076 · 2026-12-19 · Blender: 3D work through Blender's Python, watched live; the GUI only for looking and pointing.**
Driving Blender's GUI by sight failed with Gemini 3.1 Flash-Lite (wrong menu clicks, a changed editor, 110-165k tokens
per failed run); Gemini 3.7 Flash answered but took 73 s for one word that day. Raven now opens Blender with a small
bridge (`blender_bridge.py`, loaded with `--python`) that listens on loopback with a per-launch token and runs the
model's bpy scripts on Blender's main thread, each as one undo step. Scripts get only bpy, bmesh, mathutils, math and
random, with safe builtins; an AST check refuses other imports, eval/exec/open/getattr and similar, underscore
attributes and strings, and the bpy areas that reach files, other code, add-ons or preferences (wm, script, utils, app,
texts, filepath, load, open, write_still and more). A Python sandbox is not airtight: this narrows what a confused or
manipulated model can do, it is not a security boundary against a determined attacker. Status: built; live.

**D075 · 2026-12-19 · Screen vision: the driven window's picture goes to the model (supersedes the 2026-12-17 "screenshots never leave the PC" rule for PC control).**
The user asked for Raven to work "exactly like" OpenAI's Skydive, which streams the screen to one multimodal model; control lists alone
cannot operate canvases, timelines or 3D viewports. After every step of a desktop task Raven now attaches one JPEG (at most 1568 px) of the
one window it operates, never the whole desktop; only the newest frame stays in the conversation. Blocked apps (browsers, shells,
password managers, other agents) can never be the selected window, so they never appear. `RAVEN_SCREEN_VISION=0` turns it off. New
`desktop_mouse` (click, double click, right click, drag, scroll, hover at 0-1000 window coordinates); a point inside a needs_user control
is refused. Update 2026-12-19: stills were not enough (Skydive watches video). While a desktop task runs Raven records the window at 4 frames a second into a six-second in-memory buffer (never to disk; covered or minimised windows are skipped) and each model call gets up to four frames spread over the last two seconds. This is video as seen by a chat model, not a true live stream. Gemini gets the last three seconds as an MP4 (ffmpeg, about 0.1 s to encode, 4 fps); other models get the still frames. A realtime session is not possible yet: the user's key lists no Live-capable model (every Live connection returned 404, 2026-12-19).
Status: built; live on Notepad.

**D074 · 2026-12-17 · Raven opens apps from the Start menu's list, by name.**
`Get-StartApps` plus `shell:AppsFolder` covers classic and Store apps without paths or a shell. The same kinds of
tools Raven never operates are never opened. Browsers may be opened but not operated in PC control until S11.
Status: done (S10).

**D073 · 2026-12-17 · Windows installer: PyInstaller service inside an electron-builder NSIS app.**
The service is frozen one-folder (fast start, about 1.5 s) and shipped as an extra resource; the app starts it if
nothing answers on the service port and stops only the copy it started. Per-user NSIS install, unsigned, user data
untouched on uninstall. The Chrome native host stays a dev-registered script for now. Status: done.

**D072 · 2026-12-17 · While Raven drives the PC, the system pointer is Raven's.**
The user chose a real cursor swap (SetSystemCursor) plus an overlay halo over a halo alone. The risk, a pointer left
changed after a crash, is covered by restoring the user's scheme at service start, shutdown and process exit. The
pointer comes back before a pause or stop takes effect, so "my pointer" always means "my control". Status: built (S9).

**D071 · 2026-12-17 · Desktop controls reach the model as one line each.**
`"id role: label"` plus `(focused)`, `(needs_user)` or `(not clickable)` when they apply, instead of a JSON object
with the same four keys every time. Measured live: change summaries alone saved nothing per step because `compact()`
already stubs older full lists; the row format cut tokens per action step by 13% and the full list 2.8x. Internal
state is unchanged. Status: done (S8).

**D070 · 2026-12-17 · Model rotation counts requests per model and moves on before the limit.**
One `RotatingProvider` over single-model members from any provider, in order of preference, with a 60 s sliding
window per model (default 10, the free tiers' limit; `@0` uncaps a paid model such as Sol). Rotating before the
429, not after, avoids the failed call and the gateway's penalty. Members get one attempt each so the rotation alone
decides what follows a failure (no nested retries). The old per-provider fallback stays for single-provider setups.
Gemini needs a placeholder thought signature on calls another model made; Google documents one for this case.

**D069 · 2026-12-17 · Streaming voice: early start on stable partials; speech steers the running task.**
The service captures and transcribes the microphone itself (sounddevice, faster-whisper base.en, D052), so audio
stays on the PC; the app only toggles listening. Utterances are cut by loudness, not a wake word or key, while
Listen is on. A task starts on a partial once it has three words and whisper stopped revising them; it is told the
request is unfinished, and Raven refuses typing until the sentence ends, because the model typed partial words
despite the prompt. New speech during a task holds it at the next safe point; the finished words are a redirect, and
actions planned before them are skipped. The stop words cancel. Task control (`steer`, `hold`, `expect`) lives in
`TaskControl`, so typed steering can use it later.
