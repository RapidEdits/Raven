# Raven requirements

Source of truth: `Raven_Project_Plan.docx` (v1, 1 Dec 2026) and `Raven_Master_Development_Prompt.md`.
This file maps each confirmed requirement to its implementation area, acceptance evidence and current status.

Status values: **not started**, **in progress**, **done (verified)**, **done (offline fixture only)**, **deferred**.
A requirement is only marked *done (verified)* when the evidence listed is reproducible from `docs/test-plan.md`.

## Confirmed requirements

| ID | Requirement | Release treatment | Implementation area | Acceptance evidence | Status |
|---|---|---|---|---|---|
| R01 | Wake word is exactly "Raven" | Required | Activation adapter (local wake engine) | Wake recall / false activations per hour measured | not started (spike pending) |
| R02 | Period key "." activates the assistant | Required, explicit conflict handling | Activation adapter (exact global + scoped modes) | Activation and punctuation outcome per mode | not started (spike pending) |
| R03 | Natural voice cleanup and reframing | Required, intent preserved | Speech pipeline (dictate / rewrite / act) | Names, quantities, negation preserved on test set | in progress: cleanup done on the 40-utterance transcript set (100% preserved, T-VOC-01..05); speech-to-text pending |
| R04 | Create and modify tables by voice | Required for supported structures | Typed table model + DOCX renderer | Row edit reflected in structured data and DOCX | done (verified) for typed requests: T-DOC-01..16, live revision T-E2E-07; by voice waits for speech (M6) |
| R05 | Extract webpage structure into JSON | Core contribution | Chrome MV3 extension extractor | Valid snapshots on fixtures; size vs raw DOM | done (verified): fixtures T-EXT-01..10 (16–93% of rendered DOM); real site Wikipedia live (T-E2E-05) |
| R06 | Execute tasks against observed elements | Required, verified results | Executor + policy + verifier | Fresh / stale / blocked / uncertain cases | done (verified): fixtures T-ACT-01..12; model-driven loop T-AGT, T-LNK; live fill/click/verify with DeepSeek on the fixture form (T-E2E-04) and Wikipedia (T-E2E-05) |
| R07 | Persistent configurable agent infrastructure | Background service + editable profiles | Python service, agent profiles | Profile edit persists; policy still applies | in progress (service scaffold M1) |
| R08 | Chat memory behaves like a revisitable book | Persistent messages and checkpoints | SQLite store + checkpoints | Reopen chat after process restart | done (verified): pause → restart → reopen → resume (T-E2E-09), hard crash → recovery → resume (T-E2E-10), with write-ahead reconciliation |
| R09 | Interactive notch with waveform | Collapsed + expanded UI | Electron renderer | Waveform shown only during real capture | built (T-UI-03); live microphone not checked |
| R10 | Drag and drop documents | Chat attachment + preview | Attachment ingestion | Validated file drop with provenance | built for .docx, .pdf and .xlsx (T-UI-03) |
| R11 | Gemini API during development (on hold, D022) | Provider adapter, configurable model | `providers/gemini.py` | Live Gemini round trip (T-E2E-02) | done (verified): live round trip T-E2E-02 passed 2026-12-01, including live overload fallback |
| R11a | Experiential Labs gateway (DeepSeek V4 Flash) as the default provider (user decision, D022) | Provider adapter, configurable model | `providers/experiential.py` | Live round trip (T-E2E-03) | done (verified): T-E2E-03 passed 2026-12-02 with free deepseek-v4.1-flash (D024) |
| R12 | GPT / Claude may be added later | Architecture support only | Provider-neutral contracts | Adapter boundary documented | in progress (boundary in M1) |
| R13 | Subscription monetization later | Deferred | Roadmap | Billing absent from critical path | deferred |
| R14 | Desktop assistant handles daily tasks | Bounded supported tool set | Integrated workflow | Research-to-DOCX task completed | done (verified) typed: live research of 3 items → sourced Word table (T-E2E-06), revision with ambiguity question (T-E2E-07), opened in Microsoft Word (T-E2E-08); voice and restart parts pending (M5, M6) |
| R15 | Gmail demo: find, summarise and reply to email in the user's own Chrome (Dec 2026 priority reset) | Required for the demo; Gmail API is a non-goal | `sites/gmail.md`, `gmail.ts`, `gmail_read`, approval gate (D043, D046) | Fixtures T-WEB-21..26; live run T-WEB-M1 | live run passed 2026-12-06 (find, summarise, send-to-self with approval) |
| R16 | Fill forms on a granted site; final submission needs approval | Required for the demo | Commit gate, `submit` flag, popup grant (D043, D045) | T-WEB-04..14; live run with the user | built, awaiting live runs (offline fixtures only) |
| R17 | BookMyShow checkout up to the payment page with user handovers and approvals | Required for the demo | Recipes, accessibility picker, handover, payment lock (D044, D045, D047) | T-WEB-27 on fixtures, T-WEB-50 replay, live run T-WEB-M2 | live automatic payment lock verified from a known INOX Korum seat-layout URL. Autonomous city and showtime navigation remain pending |
| R18 | Create and revise professional Word table documents and interactive Excel workbooks | Office phase | Shared typed table model, DOCX and XLSX renderers, versioned artifacts | T-OFF-01..04 | verified through live typed requests in Raven and in Microsoft Word and Excel |
| R19 | Create, import, revise and render editable After Effects projects through Raven | Motion graphics phase | Validated scenes and edits, local AEP picker, native inspection and rendering, versioned AEP and MP4 | T-AE-01..05 | creation, import and revision verified live in After Effects 2020 through Raven |
| R20 | Use the model API for reasoning and operate desktop applications through Windows input | PC control phase | Window-scoped UI Automation observations, foreground-verified mouse and keyboard input, and per-action checkpoints | T-PC-01..02 | Local input verified with live Gemini in Notepad. Timeline and viewer control are pending. |

## Non-functional requirements (from plan sections 3, 10, 14)

| ID | Requirement | Status |
|---|---|---|
| N01 | Local service binds to loopback only and authenticates every non-health request with a per-install secret | done in M1 (see test-plan T-SVC-02) |
| N02 | Renderer has context isolation, sandbox, no Node integration; only validated preload APIs | done in M1 |
| N03 | API keys never in renderer, extension bundle, repository or logs | done in M1 (env var or Windows Credential Manager); same for the Experiential key |
| N04 | Model IDs configured, never hardcoded | done (`RAVEN_EXPERIENTIAL_MODEL` / `RAVEN_GEMINI_MODEL` required) |
| N05 | Provider failures never produce a fabricated success | done in M1 (task marked failed, error surfaced) |
| N06 | Schema migrations, foreign keys, transactions | done in M1 |
| N07 | Offline / simulated output is labelled | done in M1 (`offline_fixture` provider labels every reply) |
| N08 | Task lifecycle states persisted with reason and timestamp | done (M4): all eight states, transitions checked, events with sequence numbers |
| N09 | Keep screenshots, footage, application file contents and previous messages out of new PC control model requests | PC control sends the current prompt, tool results limited to supported interface metadata, and installed guidance. Text verification returns a boolean. |

## Explicit exclusions for the academic release

Password handling, payment execution, CAPTCHA solving, autonomous software installation, unrestricted shell execution, arbitrary complex Word editing, macOS / Linux support.
