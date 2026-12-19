# Raven architecture

Target: Windows 11, current stable Chrome. Nothing here claims macOS or Linux support.

## Process boundaries

```
 ┌──────────────────────────── Electron desktop (apps/desktop) ───────────────────────────┐
 │  Renderer (React, sandboxed)  ──window.raven.*──▶  Preload  ──ipc (validated)──▶  Main  │
 │  no Node, no token, CSP                            minimal API                  holds   │
 └──────────────────────────────────────────────────────────────────────────────── token ─┘
                                                                                     │
                                       HTTP 127.0.0.1 + Bearer per-install secret    ▼
 ┌──────────────────────────── Python service (services/agent, FastAPI) ──────────────────┐
 │  API ─▶ Coordinator ─▶ Policy check ─▶ Executor ─▶ Verifier                             │
 │            │                                                                           │
 │            └─▶ Provider adapter (Experiential | Gemini | offline_fixture)                │
 │  SQLite (migrations, WAL, FKs)   +   managed file store (artifacts, attachments)        │
 └───────────────────────────────────────────────▲────────────────────────────────────────┘
                                                 │ WebSocket /browser/connect + Bearer token (M2b)
 ┌── Chrome MV3 extension (apps/extension) ──▶ native messaging ──▶ native-host shim ─────┘
     content script extracts JSON observation; worker relays correlated messages
```

| Component | Owns | Boundary |
|---|---|---|
| Desktop main | Window lifecycle, service connection, platform integration | Validated IPC; only process that reads the service token |
| Renderer + preload | Workspace / notch presentation | `contextIsolation`, `sandbox`, no `nodeIntegration`, CSP, navigation blocked |
| Agent service | Chats, tasks, tool execution, persistence | Loopback bind, Bearer auth on all routes except `/health` |
| Provider adapter | Provider wire format, provider session state | No OS authority; returns neutral `ProviderResult` |
| Chrome extension | Observations and browser actions | Acts only in tabs it opened; host permissions Wikipedia + localhost (more only if the user grants); content script accepts messages only from its own extension |
| Native host shim | Framed stdio ↔ WebSocket relay (`raven_agent.native_host`) | Registered extension ID only; size caps; no payload logging |
| Office adapters | Structured content → DOCX and XLSX versions | Hash-verified artifacts under the store root |
| After Effects adapter | Typed layers and keyframes → AEP and MP4 | Bundled ExtendScript, native render queue and FFmpeg |

## Contracts

`packages/contracts/schemas/*.schema.json` (JSON Schema 2020-12) are the canonical, versioned contracts.
Python mirrors them with Pydantic models (`raven_agent/contracts.py`); TypeScript mirrors them in
`packages/contracts/src/index.ts`. A test (`tests/test_contracts.py`) validates the example fixtures in
`packages/contracts/examples/` against both the JSON Schema and the Pydantic models so the two cannot drift silently.

Current contracts: `chat-request`, `chat-reply`, `error`, `page-observation`, `action-request`, `action-result`, `checkpoint`.

## Provider-neutral model interface

```
ProviderRequest  { system, messages[{role, text}], tools[], max_output_tokens, timeout_s, temperature?, response_schema? }
ProviderResult   { text, tool_calls[], usage{input_tokens, output_tokens}, finish_reason, provider, model, simulated }
ProviderError    { code: auth|rate_limited|timeout|unavailable|malformed|cancelled|config, retryable, message }
```

Adapters: `experiential.py` (default; OpenAI Chat Completions over httpx), `gemini.py` (on hold; google-genai), `offline.py`.
Both remote adapters subclass `resilient.ResilientProvider` (retry, fallback pool, per-attempt cap, in-flight dedup, counters; see D015, D023).
Provider-specific state stays inside the adapter. Switching provider rebuilds context from canonical chat history.
`simulated: true` is set by the offline fixture provider and is persisted with the message and shown in the UI.

## Service data layout

Data dir: `%LOCALAPPDATA%\Raven` (override with `RAVEN_DATA_DIR`).

```
raven.db            SQLite (WAL)
service-token       per-install secret, 32 random bytes hex, created on first start
service.json        {port, pid, started_at} so the desktop can find the running service
artifacts/          generated files (M4)
attachments/        managed copies of dropped files (M10)
```

## Request flow (milestone 1)

1. Renderer calls `window.raven.sendMessage(chatId, text)`.
2. Main validates arguments (string, length ≤ 8000), adds the Bearer token, `POST /chats/{id}/messages`.
3. Service stores the user message and creates a task (`running`) in one transaction.
4. Coordinator builds a `ProviderRequest` from recent chat history (bounded), calls the provider with a timeout.
5. On success: assistant message + task `completed`. On error: task `failed` with reason; the API returns a typed error. No assistant text is invented.
6. Main returns the reply to the renderer, which shows provider, model and whether output is simulated.

## Browser observation and actions (milestone 2a)

```
popup ──runtime msg──▶ background (service worker)
                         ├─ injects content.js into the tab (once per document)
                         ├─ tracks document_generation per tab (webNavigation.onCommitted)
                         ├─ performs navigate; verifies clicks that left the document
                         └─ tabs.sendMessage ──▶ content.js
                                                  ├─ extract.ts   live DOM → PageObservation
                                                  ├─ registry.ts  e<n>/t<n> → WeakRef(node) + fingerprint, MutationObserver
                                                  └─ actions.ts   validate → act → settle → re-observe → verify
```

- **Extraction** walks the rendered DOM (open shadow roots; closed ones via `chrome.dom` where available; same-origin iframes inline). Controls get role, accessible name, value (never for sensitive fields), viewport visibility, enabled state (`:disabled`, `aria-disabled`, `inert`, behind a modal) and allowed actions. Forms and dialogs become parents. Headings, short text blocks and tables go in `content`. Caps: 300 elements per observation (more via `expand_region`), 20 rows per table (more via `extract_table`), 200 kB. Everything dropped is listed in `completeness.omitted`.
- **Actions** require the current `snapshot_id`, re-check the target (attached, same fingerprint, rendered, enabled, not covered), act with DOM events, wait for the page to settle, re-observe and report `succeeded`, `uncertain`, `stale`, `blocked` or `failed` with evidence. A click that leaves the document returns `uncertain` from the page; the background then confirms the new URL.

## Agent loop (milestone 2b)

```
desktop ─POST /chats/{id}/messages {mode: act}─▶ service
  BrowserAgent (agent.py): loop ≤ 15 steps / 240 s
    model ◀─ system prompt + history + compacted tool results ── tools: navigate, observe_page, fill_element,
    │                                                             click_element, select_option, scroll_page,
    │ tool_calls                                                  extract_table, expand_region
    ▼
  validate args → policy (http(s) only, no repeated submission, budgets) → add task/tab/snapshot IDs
    ▼
  BrowserBridge ─WS─▶ native host ─stdio─▶ extension background (owned tabs only) ─▶ content script
                                                                     act → settle → re-observe → verify
  result + fresh observation ─▶ tool message ─▶ model … final text ─▶ reply {browser_steps}
  every step → task_events (kind "step")
```

## Office artifacts

```
agent loop ── record_findings / create_document / create_workbook / edit_table / read_document ──▶ doc_tools.DocumentTools
   provenance: URL sources must be pages observed in this task (or already in the document)
        ▼
documents/model.py   Document → Table (typed columns, stable row ids) → Cell (value, known|unknown|inferred, source)
        │  bounded ops: add_row, update_cell, remove_row, sort, add/remove_column, set_totals (ambiguity → ask)
        ▼
documents/docx_render.py   python-docx → temp file → reopen + compare every cell → os.replace
documents/xlsx_render.py   XlsxWriter → typed cells, filterable tables, subtotal formulas, optional native chart
documents/store.py         artifacts (format) + artifact_versions (model JSON, path, SHA-256, task, summary)
        ▼
GET /chats/{id}/documents · GET /documents/{id}?version=  (preview built with the same formatter as the DOCX)
        ▼
desktop documents panel: table preview, version picker, Open in Word / Open in Excel (path and extension checked in main)
```

## Motion graphics artifacts

`create_motion_graphic` validates the composition settings, colors, layers and ordered keyframes. The service passes
JSON values to a bundled ExtendScript through `AfterFX.com -r`. The script checks for a blank project, builds editable
layers, and renders to private staging through the native render queue. FFmpeg encodes the MP4 and checks frame count.
The artifact store records the AEP and MP4 with separate SHA-256 hashes in one version transaction. The desktop uses
the existing artifact IPC to open the project or play the render after checking the corresponding file.

`edit_motion_graphic` checks the requested base version, copies the hash-verified AEP into staging and opens that copy.
It changes the composition title, duration, text or keyframe times and renders it. An optimistic version check at
publication protects concurrent revisions. The AEP and MP4 share one new history entry alongside previous versions.

The desktop's **Import AEP** picker sends the selected local file to the authenticated service as binary data.
After Effects inspects a staging copy and writes its composition, text and transform-key inventory into a separate
native inspection save. Raven registers the original bytes as version 1. Editing an imported artifact opens a
staged copy, applies the selected composition edits in After Effects, and records the resulting native inventory
alongside the new AEP and MP4. The file picker and service control paths stay outside the model's tools.
Imported transform segments support explicit outgoing and incoming Bezier influence. After Effects verifies the
handle values at adjacent keys after retiming and records the before and after influences in the saved inventory.

The `read_editing_skill` tool loads the registered Raven editions of Motion Design, After Effects Motion and Render QC
from packaged Markdown. Their pinned upstream references and MIT license notices ship alongside them. Render QC uses
the existing render result and the saved file hashes returned by `read_document`.

## Tasks, checkpoints and recovery (milestone 4)

```
POST /chats/{id}/messages {wait:false} ─▶ TaskRunner.start ─▶ asyncio task (one per chat; browser lease)
   BrowserAgent loop:   control.check() ─ model call ─ for each tool: control.check()
                        before_action (write-ahead, mutations) ─ tool ─ after_action (+ resumable state)
POST /tasks/{id}/pause|cancel  → flags; a model call in flight is cancelled, a tool action finishes first
POST /tasks/{id}/resume        → latest state + tab_info revalidation + "interrupted" note → loop continues
GET  /events?after=<seq>       → step / checkpoint / status events (desktop follows only while a task runs)
startup: running → recovering → reconcile open write-ahead records → paused | waiting_for_user
shutdown: pause running tasks at their next safe point
```

## Safety layer and the Chrome demo tools (milestone 5b)

```
extension observation  ── signals{payment, handover}, element.submit ──▶ BrowserAgent._remember (agent.py)
   payment detected  → st.payment_locked = True, wait kind "payment"; navigate/fill/click/select/scroll → payment_locked
   handover detected → wait kind "handover" (acknowledged once per normalised URL + kind)
model tool call ─▶ validate args ─▶ payment lock ─▶ request_approval? ─▶ commit gate (policy.is_commit_control)
   click_element on a commit control: refused (approval_required) unless approved[key]; approval is used once
   request_approval → TaskWaiting(kind "approval") ─▶ TaskRunner: status waiting_for_user, result.waiting, focus_tab (handover/payment)
POST /tasks/{id}/approval {approve|deny} ─▶ TaskRunner.resume(decision) ─▶ agent.run(resume=state) with the decision note
sites/*.md recipe (gmail, bookmyshow) ─▶ one "[Raven]" note per task when the tab reaches the host
gmail_read ─▶ bridge ─▶ content script gmail.ts (selector table) ─▶ list rows / thread bodies, marked untrusted
popup "Grant this site" ─▶ chrome.permissions.request(origin); act/open_tab report granted:false ─▶ site_not_granted
desktop: task banner shows Approve / Deny for an approval wait (approveTask IPC); handover and payment show the reason
```

Wait state is persisted in the resumable checkpoint (`state["waiting"]`, `payment_locked`, `handover_ack`, `approved`, `denied`), written with the existing checkpoint kind `paused`. Pure helpers live in `policy.py`. New tools: `request_approval`, `gmail_read`; the bridge method allowlist gained `focus_tab` and `gmail_read`.

## Planned (not yet built)

Event stream with sequence IDs (`GET /events`), task pause / resume / cancel, checkpoints, extension + native host,
document model, activation adapters, notch UI. See `docs/decisions.md` for open decisions.
