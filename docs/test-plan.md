# Test plan

Every claimed capability maps to a test ID here. Results record date, environment and whether a live provider or an offline fixture was used.

## T-WEB-02 · 2026-12-26 · Web requests in the installed copy, Windows 11, Chrome, extension connected

- Service suite: 502 passed, 9 skipped. Installed files match the build (SHA-256).
- Raven's window open behind Chrome, Gemini 3.1 Flash-Lite: Google search 10.6 s, YouTube search 10.0 s, a date from
  Wikipedia 10.7 s. Each used one address step (Wikipedia one scroll more), with the right page in front.
- The build before D086 failed the same check: five repeats of one search, and a YouTube search stopped after 14 steps.
- Not checked: real speech, the notch as the way in, the extension's page tools, Edge, long tasks.

## T-WEB-01 · 2026-12-25 · Basic web tasks, Windows 11, Chrome

- Service suite: 501 passed, 9 skipped (`test_web_tasks.py` covers each fault of D085).
- Live from source, Gemini 3.1 Flash-Lite, real input, temporary Raven data. The title of the page in front was checked:
  open a new tab; search in that same tab (no second tab); find a fact on Wikipedia; YouTube search after a pause and
  resume; weather in Pune. All completed.
- A sentence finished while the model was planning: four of four fresh searches ended on the full request, in Raven's own
  tab, with one refused early step each. Before the last fix one of three needed nine tries on a page already open.
- The live runs with the "extension connected" instructions simulated the connection; the extension's own tools were not
  called.
- Not checked: real speech, a user's hand on the mouse during a live task (rule in tests only),
  Edge and other browsers, tasks that need several pages or forms.

## T-UI-03 · 2026-12-25 · Notch, new window and agents, Windows 11

- Service suite: 481 passed, 9 skipped (`test_agents.py` covers agents, limits, queue order, skip and attachments).
- Desktop typecheck, build and offline Electron smoke passed, including layout at 460 × 400, 720 × 480 and 1280 × 760.
- Nine notch states and eleven window states rendered with made-up data and compared with the drafts.
- Real app with the offline fixture, temporary data and real pointer movement, 16 checks passed: hover opens the notch,
  clicks outside its shape reach the window below, a request sent from it finishes and opens in the window, a new agent
  is saved with an installed app, a dropped Excel file follows the chat to a newly chosen agent, the notch shrinks over
  Raven's own tabs and stays after the window closes.
- Not checked: a live model task shown in the notch, reaching for the notch while Raven moves the mouse (rule covered by
  service tests only), the waveform with a real microphone, more than one display, display scaling changes.
- Installer rebuilt 2026-12-25 (260 MB, unsigned) and installed silently; app and service files match the build. The
  packaged service read an Excel and a Word file. First start kept all 45 chats, with Gemini ready, Chrome connected and
  the notch and window visible. No task run in the installed copy yet.

## T-LIVE-01 · 2026-12-22 · Live screen feed and browser control, Windows 11

- Service suite: 469 passed, 9 skipped (`test_screen_feed.py` covers masking, retention, clips and settling).
- Desktop typecheck, build and offline Electron smoke passed (`liveScreen` added to its allowed preload list). Live view checked in the built renderer with stand-in frames at 1100 × 700,
  880 × 610, 600 × 560 and 520 × 420, normal and enlarged. Not seen yet inside Electron with a real task.
- Installer rebuilt 2026-12-22 (259 MB, unsigned), installed silently, app files match the build, service healthy in 3 s.
  No PC task run in the installed copy yet.
- Real screen, no picture saved: grab 0.06 s, 20 frames in 5 s, about 20 KB each, clip in 0.18 s, masked areas black.
- Live Gemini 3.1 Flash-Lite, before the final fixes: "Open Chrome and search YouTube for lofi music" completed in
  86 s but also played a video nobody asked for. "Search YouTube for lofi music" failed twice (13 repeated failing
  steps, then no focused app). Mouse takeover paused the task as intended.
- Live, final code (Gemini 3.1 Flash-Lite), each run once: "Open Calculator and work out 12 times 7" 23.8 s (typing into
  Calculator was refused, it recovered with the buttons and answered 84); "Search YouTube for lofi music" 15.8 s, one
  step, new tab, nothing extra opened; "What is on my screen right now?" 7.6 s, no input sent.
- Live, just before the first-step wording: "Search YouTube for lofi music" took 3 steps in 33 s without typing the words, then paused when the
  user took the mouse. Calculator and screen-description tasks paused at once for the same reason. Answers took 5 to 8 s.
- First decision only, real Gemini with a synthetic YouTube screen and no PC input: 8 of 8 first steps were sensible and
  every search included the words. With YouTube already in front the model searches in that tab, not a new one.

## T-UI-02 · 2026-12-20 · Responsive desktop and export previews

- TypeScript and desktop build passed. Run `pwsh -File scripts/smoke.ps1` for the offline send, reply,
  isolated preload, resize and invalid preview path checks. Passed at 460 × 400, 720 × 480 and 1280 × 760.
- Launch the packaged Windows executable with an isolated copy of the T-SWORD-01 session. Check Settings,
  history drawer, browser mode and PC control. Open the session and check all three file rows and Preview.
  Passed at compact, intermediate and wide sizes. See `tests/evidence/raven-ui/*.png`.
- With simulated voice IPC in the test process, Ctrl+M enabled listening and switched back to muted.
  Emulating reduced motion brought active animations from five to zero. No audio capture or live provider
  call was part of this UI check.

## T-SWORD-01 · 2026-12-20 · Unattended general modeling, Windows

Tested the packaged Raven desktop and bundled service without changing the application, adding modeling
helpers or preparing assets. Each run had a fresh chat, isolated service data and one user message, with
no mid-run input. In runs 03–05, model and timeout settings applied only to the test process.

| Run | Gemini | Observed result |
| --- | --- | --- |
| 01 | 3.1 Flash Lite | Exhausted six builds using a radial tool for a non-radial object. No export. |
| 02 | 3.1 Flash Lite | More descriptive silhouette brief. Exported and revised, but 1.8 m long with a blunt tip and 30 UV triangle pairs overlapping within materials. |
| 03 | 3.8 Flash | Returned a script above the 10,000 character input limit. Subsequent 503 responses paused the task. |
| 04 | 3.5 Flash | Timed out before modeling began. |
| 05 | 3.5 Flash Lite | Same brief as runs 02–04. Completed in 34 seconds after independently replacing a rejected scene deletion. |

Run 05 requested a one-metre medieval arming sword below 5,000 triangles with a pointed blade, swept
crossguard, leather grip and faceted pommel. The model used ordinary Blender geometry and materials.
Raven corrected winding, triangulated n-gons, generated UVs, reopened the project and rendered the reimported GLB.
The saved design matched the successful Gemini tool call. An independent read of the GLB found one mesh,
four closed component shells, 362 triangles, dimensions of 952.5 × 220 × 50 mm, consistent edges and zero
positive-area UV overlaps across the full layout. Three PBR materials use constant color, metallic and roughness
values. No texture images or game engine tests. Local app evidence is in tests/evidence/sword-autonomous-05/raven.png.

## T-COIN-02 · 2026-12-20 · Autonomous Blender builds on Windows

- Start with a new PC control chat, isolated data directory and live Gemini key. Keep the existing Blender window
  open and unsaved. Submit one request for a new British pound prop at 23.43 mm by 2.8 mm, below 3,000 triangles,
  with two metals, crown, denomination, Tudor rose, curved lettering, milling, UVs and both project and game files.
  Provide no code, geometry, corrections, intermediate assets or follow-up instructions in the request.
- The first trial kept retrying a bad cylinder and was stopped. A later run corrected its profile twice and exported
  but used a text label for a motif and confused two unit systems. Added drawing primitives, build guidance, checks,
  a retry budget and preview feedback. Another trial completed from scratch in 22 seconds. The first packaged run
  took 24 seconds, with the beaded border crowding the reverse lettering. Added automatic spacing and arc wrapping.
- Direct Blender 5.2.2 tests verified removal of a deliberately loose vertex on a box and interruption of a running
  worker without partial output. The automated integration test also rejects model-supplied save commands and
  verifies a separate eight-sided test asset. Run with RAVEN_TEST_BLENDER=1 on Windows with Blender installed.
- Agent suite including real Blender integration passed 440 tests with 8 skipped. Scripted tests cover invalid
  measurements, staged publication, cancellation, provider retries, review images and false success claims.

- Final packaged run with Gemini 3.1 Flash Lite and Blender 5.2.2 took 37 seconds from submission. There was one
  user message. Gemini supplied millimetres for the surface percentages, received an error, then corrected its own
  design (100 and 72). The second attempt succeeded and the worker adjusted spacing on both legends. The saved
  design matched Gemini's final code. The app screenshot is in tests/evidence/pound-autonomous-recheck/raven.png.
- The new GLB measured 23.43 × 23.43 × 2.8 mm, with 768 triangles, one material, three embedded 2048-square
  textures and a centred origin. An independent read of the GLB found 386 unique positions, 1,152 closed edges,
  consistent winding and no positive-area intersections between UV triangles. The preview shows custom artwork,
  with lettering concentrated on the right of each face. No game engine was used for this test.

## T-COIN-01 · 2026-12-20 · Windows 11, Blender 5.2.2, live providers

- Launched packaged Raven in an isolated data directory. User input paused control. Resuming a saved task worked.
  The initial mixed-provider run exposed an invalid direct OpenAI request and missing Blender results in plans.
  Rechecked the direct adapter live before switching to Gemini only.
- Started from the existing mesh in the Raven-launched Blender window. With a saved OpenAI key and a rotation
  present, the corrected service used Gemini 3.1 Flash Lite to repair internal geometry with explicit guidance.
  The first repair left loose edges. A second removed those but misreported width and left one reversed UV quad.
- Rebuilt the Windows package. Submitted a guided seam correction and measurement through the packaged desktop
  and bundled service. Confirmed Gemini requests returned HTTP 200 and the plan returned the actual Blender result.
  Local evidence is in tests/evidence/pound-verified/raven.png. Keep databases, credentials and logs private.
- Independently checked the mesh and UVs, added relief textures and exported in a separate Blender process.
  Verified GLB reimport at 23.43 × 23.43 × 2.8 mm, 2,304 triangles, positive volume, consistent winding,
  no open edges after welding UV and normal splits, one material and three embedded maps.
- Agent suite passed 428 tests with 8 skipped. Desktop TypeScript and unsigned Windows packaging passed.

## Desktop session results · 2026-12-19 · Windows 11

| ID | Check | Evidence |
|---|---|---|
| T-SESSION-01 | Cold capture and recovery | Local model startup originally preceded capture by 3.02 s in an isolated process. The new service opened a real stream in 309 ms while loading, then 35 and 40 ms warm. Timings exclude Electron and recognition. test_session.py gates model loading, simulates denial, disconnect and retry, and rejects stale callbacks. |
| T-SESSION-02 | Speech to task | SAPI audio fed in real time with local Whisper and the offline provider. A 4.065 s request started at 3.67 s and finalized at 5.55 s. Verify real speech separately. |
| T-SESSION-03 | Activity and control | Native Windows checks kept foreground and passed hit testing under the status strip. Scripted live Calculator launch, five keys, 12 + 7 verified as 19, box annotation, then clear. Test coverage includes cancellation while queued, paused correction and activity cleanup. Physical takeover timing still needs a user exercise. |
| T-SESSION-04 | Cross-app tools | Fake Chrome bridge and scripted desktop session in one task, settings validation, same-mode history and existing approval tests. For live validation load the installed extension, connect, then ask for a Wikipedia fact in a new Notepad tab. |
| T-SESSION-05 | Layout | Electron offline smoke through the isolated preload. Bounds checked at 460 × 400, 720 × 480 and 1280 × 760. In a separate renderer fixture with documents present, Listen, Mute, Pause, corrective Resume and Stop passed at five sizes. |
| T-SESSION-06 | Packaged build | The Windows app with an isolated profile, offline provider and real default microphone took 155 ms from first Listen click to confirmed active state. Ctrl+M reactivated capture in 112 ms. Mute confirmed through /voice. Action speed and shortcut changes persisted in the service. The bundled native host connected to the frozen service over the authenticated WebSocket. The installer was built without running setup on the user's profile. |

## How to run

```powershell
# Service unit + integration tests (offline, deterministic)
cd services\agent; uv run pytest -q

# Contract fixtures against JSON Schemas
cd services\agent; uv run pytest -q tests/test_contracts.py

# Desktop type check
cd apps\desktop; npm run typecheck

# End-to-end smoke: starts service (offline fixture), launches Electron, types a message in the real UI, checks the reply
powershell -ExecutionPolicy Bypass -File scripts\smoke.ps1

# Live smoke, Experiential (needs EXPERIENTIAL_API_KEY or stored key, and RAVEN_EXPERIENTIAL_MODEL; costs a few tokens)
powershell -ExecutionPolicy Bypass -File scripts\smoke.ps1 -Live

# Live smoke, Gemini (on hold)
powershell -ExecutionPolicy Bypass -File scripts\smoke.ps1 -Live -Provider gemini
```

## Milestone 1 tests

| ID | Area | Test | Evidence | Type |
|---|---|---|---|---|
| T-DB-01 | Storage | Migrations apply to empty DB, are recorded, and are idempotent on re-run | pytest | auto |
| T-DB-02 | Storage | Foreign keys enforced (message for missing chat rejected) | pytest | auto |
| T-SVC-01 | Service | `/health` works without auth and returns no user data | pytest | auto |
| T-SVC-02 | Service | Every other route returns 401 without / with wrong token | pytest | auto |
| T-SVC-03 | Service | Chat create → message → reply persisted; task `completed` | pytest (offline fixture) | auto |
| T-SVC-04 | Service | Provider error → task `failed` with reason, typed error, no assistant message stored | pytest | auto |
| T-SVC-05 | Service | Oversized / empty text rejected with 422 | pytest | auto |
| T-SVC-06 | Service | Chat history survives a service restart (new app instance, same DB) | pytest | auto |
| T-PRV-01 | Gemini adapter | Request mapping (system, roles, max tokens) and result mapping (text, usage) | pytest, stubbed SDK | auto |
| T-PRV-02 | Gemini adapter | SDK errors map to auth / rate_limited / unavailable / malformed; timeout → `timeout` | pytest, stubbed SDK | auto |
| T-PRV-03 | Gemini adapter | Missing model ID or key → `config` error, no network call | pytest | auto |
| T-PRV-04 | Gemini adapter | 5xx / network retried with exponential backoff; gives up after max attempts; never overruns the request deadline | pytest, stubbed SDK | auto |
| T-PRV-05 | Gemini adapter | `Retry-After` header and `RetryInfo.retryDelay` honoured, capped at 30 s | pytest, stubbed SDK | auto |
| T-PRV-06 | Gemini adapter | 429 switches to the next fallback model (sticky, counted); all-exhausted → `rate_limited`; 404 fallback skipped; 401/403 not retried | pytest, stubbed SDK | auto |
| T-PRV-06b | Gemini adapter | Persistent 5xx after retries → next fallback model for that request only (not sticky); all overloaded → `unavailable` | pytest, stubbed SDK | auto |
| T-PRV-06c | Gemini adapter | Hung attempt capped; hands over to fallback, else retried; overall timeout still enforced | pytest, stubbed SDK | auto |
| T-PRV-07 | Gemini adapter | Identical concurrent requests share one call; cancelling one waiter keeps the other; no result caching | pytest, stubbed SDK | auto |
| T-PRV-08 | Gemini adapter | Gemma: system prompt folded into user turn; skipped for tool requests | pytest, stubbed SDK | auto |
| T-PRV-09 | Gemini adapter | Structured-output config; tolerant JSON parsing (fenced / prose-wrapped) | pytest | auto |
| T-PRV-10 | Experiential adapter | Request mapping: URL, Bearer key, Idempotency-Key, system first, roles, max_tokens, capped gateway retry, tools, structured output | pytest, httpx mock | auto |
| T-PRV-11 | Experiential adapter | Result mapping: text, usage, model, tool calls; reasoning text never returned | pytest, httpx mock | auto |
| T-PRV-12 | Experiential adapter | Malformed bodies, bad tool arguments, `empty_completion` warning → `malformed`, not retried | pytest, httpx mock | auto |
| T-PRV-13 | Experiential adapter | Error codes → auth / config / malformed / rate_limited / unavailable with the documented retryability | pytest, httpx mock | auto |
| T-PRV-14 | Experiential adapter | 429 honours `Retry-After` and reuses the Idempotency-Key; `insufficient_quota` never retried | pytest, httpx mock | auto |
| T-PRV-15 | Experiential adapter | Overload falls back to the next model (new key, not sticky); network errors retried; concurrent requests get distinct keys | pytest, httpx mock | auto |
| T-PRV-16 | Config | Experiential is the default provider; fallback list parsed; config errors for missing model / key / non-https base | pytest | auto |
| T-CON-01 | Contracts | Example observation, action request/result, checkpoint, chat request/reply validate against schema and Pydantic | pytest | auto |
| T-E2E-01 | End to end | Renderer → preload → main → service → provider → UI, offline fixture, reply visibly labelled | `scripts/smoke.ps1` | auto |
| T-E2E-02 | End to end | Same path with live Gemini | `scripts/smoke.ps1 -Live -Provider gemini` | manual, needs key |
| T-E2E-03 | End to end | Same path with the live Experiential gateway (DeepSeek V4 Flash) | `scripts/smoke.ps1 -Live` | manual, needs key |
| T-SEC-01 | Desktop | Renderer has no `require`/`process`; `window.raven` exposes only the listed functions | smoke script check | auto |

## Milestone 2a tests (extension, real Chrome, deterministic fixtures)

Run: `cd apps\extension; npm test` (builds, then runs vitest; launches installed Chrome headless via playwright-core).

| ID | Test |
|---|---|
| T-EXT-01 | Observation validates against `page-observation.schema.json`; tab, generation, snapshot ID, title, headings, text |
| T-EXT-02 | Accessible names from `for=`, wrapping label, `aria-label`, placeholder; roles, actions, values, select options; form parent |
| T-EXT-03 | Password value, hidden-input token, script and style contents never in the JSON; sensitive omission reported |
| T-EXT-04 | Open shadow DOM and same-origin iframe extracted; cross-origin iframe, canvas and virtualised list reported in `omitted` |
| T-EXT-05 | Unrendered controls excluded and counted; `<details>` / `aria-expanded` state reported |
| T-EXT-06 | Off-screen element listed with `visible: false` |
| T-EXT-07 | Open modal dialog: dialog is a parent, everything behind it `enabled: false` |
| T-EXT-08 | Element IDs stable across snapshots of one document |
| T-EXT-09 | Tables: headers with and without `<thead>`, empty cells null, 120 rows truncated to 20 and flagged |
| T-EXT-10 | Element cap (300) and byte cap explicit in `completeness`; size vs rendered DOM logged |
| T-ACT-01 | Fill → fill → select → check → submit on `form.html`; each step verified and re-observed; submitted text appears |
| T-ACT-02 | Fill updates framework state that listens only to input events |
| T-ACT-03 | Click inside shadow DOM; fill inside same-origin iframe |
| T-ACT-04 | Expand (`aria-expanded`) reveals content that appears in the next observation |
| T-ACT-05 | Superseded snapshot → `stale`, page unchanged |
| T-ACT-06 | Node replaced behind Raven's back → `stale` (`element_detached`) |
| T-ACT-07 | Label changed → `stale` (`element_changed`); unknown ID → `stale` |
| T-ACT-08 | Disabled → `blocked`; covered by overlay → `blocked` with culprit; password fill → `blocked`, value untouched |
| T-ACT-09 | Bad arguments, missing option, wrong action for role, `navigate` in page → `failed` with schema-valid result |
| T-ACT-10 | `extract_table` pages all 120 rows |
| T-ACT-11 | `expand_region` pages past the element cap and lists a subtree |
| T-ACT-12 | Scrolling triggers lazy loading; new items in next observation; end of page → `uncertain`, `moved_px: 0` |
| T-EXT-M1 | Manual: load `apps/extension/dist` unpacked in Chrome, observe a page from the popup, run one action |

## Milestone 2b tests (browser link and agent loop)

| ID | Test | Type |
|---|---|---|
| T-AGT-01 | Happy path: navigate → fill → click → answer; service injects task, tab and the latest snapshot ID; steps logged; untrusted-data system prompt | pytest, scripted model, fake bridge |
| T-AGT-02 | Unknown tool, bad arguments, acting with no tab → structured errors to the model, nothing executed | pytest |
| T-AGT-03 | `javascript:`, `file:`, `chrome:` and relative URLs never reach the browser | pytest |
| T-AGT-04 | A submission is never repeated in a task (`already_submitted`) | pytest |
| T-AGT-05 | Step budget stops the loop; final call has no tools and asks for a summary | pytest |
| T-AGT-06 | Browser errors become tool results; the reply says so | pytest |
| T-AGT-07 | Only the newest observation is sent in full | pytest |
| T-AGT-08 | Tool argument validation | pytest |
| T-AGT-09 | Tool turns map to OpenAI (`tool_calls`, `role: tool`) and Gemini (`function_call` / `function_response`) wire formats | pytest |
| T-LNK-01 | Native-messaging frames: round trip, Chrome's 1 MB limit, oversize, bad JSON, truncation | pytest |
| T-LNK-02 | Host refuses an unknown or unconfigured caller origin | pytest |
| T-LNK-03 | `/browser/connect` refuses a missing or wrong token | pytest, real server |
| T-LNK-04 | HTTP act request → service loop → WebSocket → real host process → stdio → stand-in extension and back; task trail; host exits on stdin close; host log has no page content | pytest, real server + host process |
| T-LNK-05 | Without the extension, act requests get no tools and an honest "not connected" system note | pytest |
| T-ACT-13 | A click that submits a form to a new document reports `navigation_expected` with no (stale) observation; the new page loads | vitest, real Chrome, delayed fixture server |
| T-ACT-14 | A form whose handler cancels submission is still verified in place | vitest |
| T-ACT-15 | With no rendered viewport, a click still runs (`hit_test: unavailable`) and page scrolling still moves | vitest |
| T-AGT-10 | A stale result comes back with a fresh observation; the retry uses its snapshot | pytest |
| T-AGT-11 | A navigation without a page reading is observed by the service | pytest |
| T-PRV-17 | A rate-limit model switch expires after the cooldown and the primary model is used again | pytest |
| T-E2E-04 | Live: DeepSeek fills and submits the local fixture form through the real extension in Chrome and reports the page's confirmation | manual (service + Chrome + extension) |
| T-E2E-05 | Live: DeepSeek searches English Wikipedia for Alan Turing and reports birth date and place with the URL | manual |

## Milestone 3 tests (documents)

| ID | Test | Type |
|---|---|---|
| T-DOC-01 | Typed values: currency parsing ("₹1,20,000" → 120000), explicit unknown vs known blank vs zero, omitted columns unknown, inferred marked, units shown | pytest |
| T-DOC-02 | Per-column validation rejects bad currency, negative duration, non-ISO date, non-http URL | pytest |
| T-DOC-03 | Column definitions validated (currency code, duration unit, key format) | pytest |
| T-DOC-04 | update_cell by match; the original document object is unchanged | pytest |
| T-DOC-05 | Ambiguous match refused with candidates; exact match beats partial | pytest |
| T-DOC-06 | sort (unknowns last), add/remove column, stable never-reused row IDs, totals excluding unknowns, totals only on numeric columns | pytest |
| T-DOC-07 | DOCX has a real table matching the model: header bold, values, [n] markers, Unknown, (inferred), totals row, Sources hyperlinks; atomic write | pytest |
| T-DOC-08 | Verification rejects a file whose table does not match the model | pytest |
| T-DOC-09 | Versions immutable; v1 file bytes unchanged after v2; hash check detects tampering | pytest |
| T-DOC-10 | Provenance: unobserved URL sources refused for create_document and record_findings | pytest |
| T-DOC-11 | Edits may reuse a document's existing sources; ambiguity returned as `ambiguous` | pytest |
| T-DOC-12 | Documents scoped to their chat | pytest |
| T-DOC-13 | API: act request creates a document, a later turn revises it (v2), the chat's documents appear in the system prompt, list/get/version endpoints | pytest |
| T-DOC-14..15 | Chat preview texts equal the DOCX cell texts | pytest |
| T-E2E-06 | Live: research Mount Everest, K2, Kangchenjunga on Wikipedia → Word table with every value cited | manual |
| T-E2E-07 | Live: "the mountain in Nepal" → Raven asks which (two match) → "Everest" → v2 with user-sourced value | manual |
| T-E2E-08 | Live: the generated DOCX opens in Microsoft Word (COM), exported to PDF and inspected | manual |
| T-UI-01 | Desktop documents panel shows the same table, version picker, Open in Word (`RAVEN_SMOKE_VIEW_CHAT`) | electron view smoke |

## Milestone 4 tests (tasks, checkpoints, recovery)

| ID | Test | Type |
|---|---|---|
| T-TSK-01 | Pause during a model call is immediate (nothing reaches the browser); resume finishes; resumed run is told it was interrupted | pytest |
| T-TSK-02 | Pause between tool calls: running action finishes, the rest are "skipped", saved conversation stays valid | pytest |
| T-TSK-03 | Stop lets the running action finish, no further model calls, reports completed effects and "does not undo" | pytest |
| T-TSK-04 | Crash during a click (frozen process, second runner on the same DB): recovering → waiting_for_user, outcome uncertain, resume revalidates the tab and Raven does not repeat the click | pytest |
| T-TSK-05 | Crash during a document write: reconciled from saved versions (saved → succeeded, missing → failed) | pytest |
| T-TSK-06 | Resume when Raven's tab is gone says so | pytest |
| T-TSK-07 | One task per chat; graceful shutdown pauses a running task | pytest |
| T-TSK-08 | Stopping a paused task needs no running code | pytest |
| T-TSK-09 | API: background task, ordered events (step + checkpoint), checkpoint matches the contract schema, controls refuse finished tasks | pytest |
| T-TSK-10 | A model error after some work → waiting_for_user, resumable; before any work → failed | pytest |
| T-AGT-12 | Third navigation to the same page is refused | pytest |
| T-DOC-16..17 | Edit asks before ignoring outside changes; year columns not digit-grouped | pytest |
| T-NAV-01 | Same-document #fragment navigation recognised | vitest |
| T-E2E-09 | Live: research task paused by the user between research and document, service restarted, chat reopened in the desktop (banner), resumed to a correct cited document | manual |
| T-E2E-10 | Live: service force-killed mid-task, restarted, task recovered to paused, resumed without redoing finished steps, row revised in the same chat | manual |

## Milestone 5 tests (voice) — in progress

| ID | Test | Type |
|---|---|---|
| T-VOC-01 | 40-utterance cleanup set (`tests/fixtures/voice/cleanup_cases.json`): expected text, kept critical fields, dropped fillers/corrections, no preservation problems, raw kept | pytest |
| T-VOC-02 | Critical-field preservation rate ≥ 90% (plan target) | pytest |
| T-VOC-03 | Preservation check catches lost negation, changed number, lost name | pytest |
| T-VOC-04 | Model cleanup accepted only when it preserves meaning; rejected otherwise | pytest |
| T-VOC-05 | `/voice/clean` returns raw and cleaned text | pytest |
| T-KEY-01 | Period-key spike, observe / exact / scoped, in Notepad, Chrome (address bar and a web text field), Explorer and desktop | manual (user) |
| T-WAKE-01 | Wake recall and false activations per hour on the synthetic corpus, per engine | offline (needs models) |
| T-WAKE-02 | Wake recall (30 attempts per condition) and false activations on real microphone audio | manual (user) |
| T-STT-01 | Word error and critical-field preservation on the 16 synthetic commands, then on real speech | offline + manual |
| T-STT-02 | Name hints: extraction from text and documents (URLs, numbers and common sentence-initial words skipped; dedupe, rank, cap), bounded prompt, transcriber passes float32 samples and the prompt or hotwords (`tests/test_stt_hints.py`); then no hints vs prompt vs hotwords on the synthetic commands (`eval_voice --only stt-hints`) | pytest + offline (needs model) |

## Chrome demos tests (M5b)

Offline fixtures and scripted models only. Nothing here shows that Gmail or BookMyShow works live; that is Task 11 with the user.

| ID | Test | Type |
|---|---|---|
| T-WEB-01..03 | Commit-word classifier, control key, payment and handover signal readers | pytest (`test_policy.py`) |
| T-WEB-04..10 | Unapproved commit click refused; `request_approval` raises a persisted wait; approval is single use; denial sticks; payment lock refuses every action tool; handover waits once per page and kind; missing grant gives `site_not_granted` | pytest (`test_agent_safety.py`) |
| T-WEB-11..14 | Runner parks the task `waiting_for_user`; plain resume refused while approval pends; approve resumes; wait survives a restart; decision for a non-approval wait refused; `POST /tasks/{id}/approval` | pytest (`test_tasks_waiting.py`) |
| T-WEB-15 | Site recipes matched by host and injected once per task | pytest (`test_sites.py`) |
| T-WEB-16..18 | Payment page, negative page ("Pay attention…", PayPal) and OTP dialog signals | vitest (`signals.test.ts`) |
| T-WEB-19 | Button name from inner text; fixed overlay reported as a dialog | vitest (`extract.test.ts`) |
| T-WEB-20 | A click that changes nothing is retried once after the page settles | vitest (`actions.test.ts`) |
| T-WEB-21 | A commit-word click that changes nothing is never retried | vitest (`actions.test.ts`) |
| T-WEB-22..23 | Gmail reader: thread mode caps bodies at 8 KB with truncation; a non-Gmail page gives `unsupported_layout` | vitest (`gmail.test.ts`) |
| T-WEB-24..26 | Gmail row ids clickable in the snapshot; stale on a changed subject; after observe_page the row (not its checkbox or star) opens | vitest (`gmail.test.ts`) |
| T-WEB-29 | Gmail reader list mode: rows with unread and attachment flags | vitest (`gmail.test.ts`) |
| T-WEB-30 | `gmail_read` tool wiring: email content returned as untrusted data, row ids usable by the gate | pytest (`test_gmail_tool.py`) |
| T-WEB-27 | Booking flow end to end on fixtures through a real `TaskRunner`: navigate, showtime, accessibility picker (3 selects, 2 seats), approval for Proceed (1 approval wait), Proceed, sign-in handover (1 handover wait, the user signs in, Raven touches nothing), payment observation (payment wait, tab locked), one more action refused with `payment_locked`, zero `act`/`open_tab` calls after the payment observation | pytest (`test_booking_flow.py`) |
| T-WEB-28 | Fixture generator and check: observes the 4 booking pages with the built extension, asserts their content and signals, saves `tests/fixtures/observations/booking-*.json` (5 files) used by T-WEB-27 | vitest (`record-booking-observations.test.ts`, 2 tests) |
| T-WEB-31 | Gate fails closed: click / fill / select on an id not in the latest observation (e150) gives `unknown_target` and no `act` call | pytest (`test_agent_safety.py::test_click_on_target_not_in_observation_fails_closed`) |
| T-WEB-32 | `expand_region` elements join the known set (a "Send" from it gives `approval_required`); an `expand_region` result from another snapshot is not merged | pytest (`test_agent_safety.py::test_expand_region_elements_join_the_commit_gate`, `::test_expand_region_from_another_snapshot_is_not_merged`) |
| T-WEB-33 | Extension refuses a commit click (form submit "Send", commit-word "Book now") without `approved: true`, the handler does not run; with `approved: true` it clicks | vitest (`actions.test.ts`) |
| T-WEB-34 | The service sets `approved: true` on the act request only for a click that passed the gate by approval | pytest (`test_agent_safety.py::test_act_request_carries_approved_only_after_an_approval`) |
| T-WEB-35 | Approval invalidation: a fill after approving Send, a click on another element, and a newer `request_approval` each cancel the approval | pytest (`test_agent_safety.py::test_fill_after_approval_invalidates_it`, `::test_click_on_other_element_invalidates_approval`, `::test_new_request_approval_replaces_unconsumed_one`) |
| T-WEB-36 | Approval bound to the container: approving "Book" e5 does not authorise "Book" e9 in another form | pytest (`test_agent_safety.py::test_approval_does_not_cover_same_label_in_another_container`, `test_policy.py::test_control_key_binds_container_and_gmail_fragment`) |
| T-WEB-37 | Approval for Gmail thread A does not authorise Send at `#inbox/B` (fragment kept for mail.google.com only) | pytest (`test_agent_safety.py::test_gmail_approval_is_bound_to_the_thread_fragment`, `test_policy.py`) |
| T-WEB-38 | Approval detail carries the target label and role and the non-sensitive fields of its form (values capped at 500), never a sensitive field or one outside the form | pytest (`test_agent_safety.py::test_approval_detail_shows_label_and_form_fields_but_never_sensitive_ones`) |
| T-WEB-39 | The tab is focused for an approval wait | pytest (`test_booking_flow.py`) |
| T-WEB-40 | Payment detector: a bare "Pay" button, and a "UPI" heading with "₹1,200" | vitest (`signals.test.ts`, fixtures `payment-bare-pay.html`, `payment-upi.html`) |
| T-WEB-41 | Payment detector negatives: a "Payment options" FAQ heading with no amount, "Pay attention", "Pay later?" | vitest (`signals.test.ts`, fixtures `payment-faq.html`, `payment-negatives.html`) |
| T-WEB-42 | The payment wait detail carries the summary of the last approval (Proceed) | pytest (`test_booking_flow.py`) |
| T-WEB-44 | `textSignalsAllowed(hostname)`: false for mail.google.com only | vitest (`signals.test.ts`) |
| T-WEB-45 | A receipt email (UPI heading, ₹1,200, Pay now, Enter OTP) served at https://mail.google.com (intercepted) gives no payment and no handover; the same page on loopback does; a password field on Gmail is still a sign-in handover | vitest (`signals.test.ts`, fixture `mail-receipt.html`) |
| T-WEB-46 | `ActionRequest.approved` is a strict optional bool: "yes", "true" and 1 are rejected by the model and the schema | pytest (`test_contracts.py`) |
| T-WEB-43 | `site_not_granted` says "Open the Raven popup in Chrome, grant this site, then ask Raven again." (no "resume") | pytest (`test_agent_safety.py`, 2 tests) |
| T-WEB-M1 | Live: Gmail find, summarise, reply (user approves Send) | **passed 2026-12-06** with the user: unread-last-7-days summary (53 emails, gmail_read, no changes; receipts did not lock the tab); send-to-self waited for approval, the user approved in the desktop app, Send clicked once, email delivered. Gaps: the desktop app only showed the waiting task after a reload (tasks started outside the app aren't picked up); the approval card lists the body but not To/Subject. **Both gaps fixed and re-checked live 2026-12-06:** the card shows recipients, subject and body; the app picks up an outside task within 3 s without a reload |
| T-WEB-47 | BookMyShow seat-layout checkout copies do not trigger a payment signal and still require approval. Card fields, an unrelated Pay button and Pay on other routes still trigger the detector. | vitest (`signals.test.ts`) |
| T-WEB-48 | BookMyShow cinema terms and Contact Details trigger handover. Contact values are omitted. Payment controls still trigger the lock on the order-summary route. | vitest (`signals.test.ts`) |
| T-WEB-49 | Resume from a terms or contact handover requires a fresh observation, waits again if unfinished and locks if payment is reached. | pytest (`test_agent_safety.py`) |
| T-WEB-50 | BookMyShow order-summary payment method controls trigger the hard lock. The contact form, repeated labels and other routes or hosts do not match. | pytest (`test_agent_safety.py`, `test_policy.py`) and recorded live observation replay |
| T-WEB-M2 | Live: BookMyShow checkout up to payment | **Automatic lock passed, 2026-12-06.** From the known INOX Korum seat-layout URL, Raven selected I23 and I24, asked before checkout and Skip, handed off the cinema terms, and observed card, net banking and UPI. Its persisted state recorded `payment_locked=true` with zero browser actions afterward. Autonomous city and showtime navigation remain unverified. |

## Later milestones (planned)

Activation (wake recall, false activations/hour, period-key outcome per mode), cleanup intent preservation, table edits,
extraction coverage, fresh/stale/blocked/uncertain actions, crash-before/after-mutation recovery, injection blocking,
accessibility checklist, clean-account install. Benchmark sizes from plan section 19: 20 browser tasks × 3, 40 voice
utterances, 30 wake attempts per condition, ≥ 2 h negative audio.

## Office phase

| ID | Test | Result |
|---|---|---|
| T-OFF-01 | Word table header band, row split prevention and existing cell checks | pytest |
| T-OFF-02 | Excel native table, frozen header, chart, formula-like text kept literal, and saved versions | pytest |
| T-OFF-03 | Create and revise both Office formats through Raven, then load both chats in the desktop panel | Passed live 2026-12-06 using Experiential DeepSeek V4.1 Flash in an isolated Raven instance |
| T-OFF-04 | Open v1 and v2 in Word and Excel. Verify the Word edit, Excel chart, filtering and recalculation | Passed in Microsoft Office on Windows 11 |

## After Effects phase

| ID | Test | Result |
|---|---|---|
| T-AE-01 | Validate layer and keyframe input, reject script arguments, preserve legacy Office versions, checkpoint changes and detect a modified render | pytest |
| T-AE-02 | Create and render a native project with position, scale, opacity and rotation keys through Raven's task route | Passes on Windows with After Effects 2020 and FFmpeg. Run `$env:RAVEN_TEST_AFTER_EFFECTS='1'` before pytest to include the native test. |
| T-AE-03 | Run a live desktop request and inspect the saved project, rendered frames and desktop artifact controls | Live **Signal in Motion** created and rendered on 2026-12-06 |
| T-AE-04 | Edit an existing artifact through Gemini, render v2, verify the title and timing, and recheck the v1 hashes | Live **Orbit in Motion** v2 passed on 2026-12-06 |
| T-AE-05 | Import a local AEP through the desktop, inspect its layers, edit native title and keyframes, render the next version and recheck the source hash | Live **Orbital Study** v2 passed on 2026-12-06 |
| T-AE-06 | Load the three registered editing skills, reject invalid skill names and check a saved AEP and MP4 through the desktop | pytest and live Gemini passed on 2026-12-06 |
| T-AE-07 | Retime and ease selected native transform segments, render the next version and compare with the previous render | Native pytest and live **Orbital Study** v3 passed on 2026-12-06 |

## Footage editing

| ID | Test | Result |
|---|---|---|
| T-VID-01 | Scan a local folder, build a timestamped review sheet, render two graded cuts in a different order, reject changed or missing clips, and verify that revisions preserve the previous file | Passed with synthetic media and FFmpeg on Windows |
| T-VID-02 | Attach the NVIDIA gameplay folder through Raven, have live Gemini review all clips and choose the edit, render a local MP4 and verify the artifact and source files | Passed on the regular desktop with Gemini 3.1 Flash-Lite |

## Windows PC control

| ID | Test | Result |
|---|---|---|
| T-PC-01 | Verify the PC mode tool set, omission of prior chat contents, and checkpoints for input. Verify all registered editing skills load. | Passed in the service suite |
| T-PC-02 | Use live Gemini to select, click, type, verify and save a disposable Notepad file through Raven. Check saved file bytes independently. | Passed on Windows in `task_32d99448fba423d6` |
| T-PC-03 | Load the three new editing skills and inspect the open After Effects 2020 UI with PC control | Live `task_63369d56d1c7ffca` loaded the guides and exposed menu controls. Editing in the custom viewer, timeline and scopes remains unverified. No project mutations. |
| T-PC-04 | Drive native After Effects import, create a composition, trim and move a synthetic layer, read the frame counter, open Lumetri Scopes and save an AEP | Passed on After Effects 2020. At timeline 0 the viewer showed source 2 seconds after trimming. The scopes showed RGB traces and the temporary Adobe project saved. |
| T-PC-05 | Review footage in the After Effects viewer using the local observer. Verify screenshots go to loopback only and never to the API provider. | Privacy regression passed. Raven verified all ten source clips through native viewer sampling. |
| T-PC-06 | Have Gemini choose an editorial sequence using private local descriptions, then assemble it through native After Effects controls and verify the saved project and original metadata | Passed for the 15-second opening and 41-second **Trial of the Accused** picture edit. The longer timeline has four cuts from the courtroom and extraction captures. |
| T-PC-07 | Read Lumetri Scopes in the four-shot sequence and save a native Exposure adjustment selected by Gemini | Passed. Local OCR verified the second shot's Exposure control changed from 0.00 to +0.15 stops and the AEP was saved. |
| T-PC-08 | Attach gameplay footage in PC mode, request an exact duration, and validate the editable artifact | Passed in the service test. Live Gemini accepted the same tool schema. The native AEP XML check matched 14 cuts, a five-minute composition, the title boundaries and the opacity keyframe tracks. On-device OCR verified the opening title in the viewer. |
| T-PC-09 | Send the verified composition through Adobe Media Encoder and check the completed export | Native export passed full decode. 1920 × 1080, 60 fps, 17,999 H.264 frames and 48 kHz stereo AAC. Verified three dips and 3% and 5% scale accents against the source frames. Checked all ten inputs against their stored metadata. |
| T-PC-10 | Assemble and reopen a native frame-based AEP with subsecond cuts, a dissolve, dip, eased zoom and rotation, whip, audio splits and retiming | Native After Effects regression at 30 fps. Reopens the project and checks source, in/out frames, audio routing, interpolation and easing. MP4 frame count and source audio are checked after encoding. |
| T-PC-11 | Run four labeled synthetic editorial genres through the normal desktop task route and recreate the montage with live Gemini | Native picker, editable projects and playable exports passed. Logged a dissolve fallback for missing preroll. Verified visible overlaps, black dips, covered corners, both source tones in J/L overlaps, frame counts and full decode in `tests/evidence/editorial-transitions-2026-12-06/playback-checks.json`. |

## Reference replicas and instruction edits

| ID | Test | Result |
|---|---|---|
| T-REPLICA-01 | Validate sections, nesting and timing; stage per chat; detect a synthetic click tempo; segment and compare a reference on the device | pytest (`test_motion_project.py`) |
| T-REPLICA-02 | Turn the on-device reference analysis into valid editable sections with `motion_reference_draft` (OCR filtering, typed text, gradient fields, labeled placeholders) | pytest |
| T-REPLICA-03 | PC-mode task route: analyze, draft, stage, build, read and retype a native project; an After Effects interruption during the build becomes a retryable `native_edit_interrupted` tool error instead of failing the task | pytest |
| T-REPLICA-04 | Build a multi-section native project, reopen it and retype a text layer in After Effects | Native pytest (`RAVEN_TEST_AFTER_EFFECTS=1`) |
| T-REPLICA-05 | Live: Raven rebuilds the Juice reference through the desktop task path and retypes one text layer | 2026-12-08. **Juice - Native Replica v2**: 1178 frames at 1080p30. The retype verified in render. Partly faithful, with text and raster gaps (see `tests/evidence/reference-replica-native/raven-v2-notes.json`). |
| T-EDIT-01 | Parse the user's timestamps and order (including decimals such as 0:07.5), reject a plan that moves them, and accept one that honors them | pytest (`test_edit_instructions.py`) |
| T-EDIT-02 | Compile linear Time Remap speed ramps, point-of-interest zooms with clamped position, music bed, overlays, title card and beat snapping on labeled synthetic clips | pytest |
| T-EDIT-03 | Native: render the synthetic instruction edit and check bar position under remap, the dip, the zoom peak and overlay placement in pixels | Native pytest; evidence `tests/evidence/instruction-edit-synthetic/` |
| T-EDIT-04 | Live: a natural-language edit request on the synthetic rounds through the desktop task path | Passed 2026-12-08. **Round Two Edit** matches the user's ranges, order, ramp, zoom, dips, title and music. Pixel checks are recorded. |
| T-EDIT-05 | Compile impacts, flash, beat pulse, pop text and motion blur into Raven-written expressions with one Edit controls layer and precomputed probes; reject impossible requests; parse the finishing words | pytest (`test_edit_expressions.py`) |
| T-EDIT-06 | PC task path: a plain-language finishing request returns expressions, Edit controls and no missing treatments | pytest |
| T-EDIT-07 | Native: build, reopen, evaluate every expression at its probe frame, render and check shake offsets, flash fade, beat pulse scale and pop overshoot in pixels | Native pytest; evidence `services/agent/tests/evidence/expression-finishing-synthetic/` |
| T-EDIT-08 | Live: a plain-language "edit like a pro" request on the synthetic rounds through the desktop task path | See results log |
| T-GRADE-01 | Measure flat synthetic footage, split shots, and suggest Levels that never pull white under clipped highlights | pytest (`test_edit_grade.py`) |
| T-GRADE-02 | PC task path: `desktop_ae_color` is offered and its numbers reach the model. A graded assemble returns grade and grade_check, with no missing treatments | pytest |
| T-GRADE-03 | Native: per-shot balance survives save and reopen, and rendered pixels follow the Levels formula within 0.04 | Native pytest |
| T-GRADE-04 | Native: the look layer widens contrast and adds warmth and saturation, and the vignette darkens corners | Native pytest |
| T-GRADE-05 | Live: edit and grade 66 minutes of real raw music-video footage from a plain-language request | 2026-12-14: grade PASS (luma .33-.85 to .02-.92, saturation .05 to .17, clipping at most 0.4 %); shot selection FAIL at first, then PASS after the fix (artifact d_4a0ddc312f22b3dd: singer with arms wide, lineup, blindfolds, no slates); evidence in `tests/evidence/foggle-edit-grade/` |

## Results log

| Date | Test IDs | Environment | Provider | Result |
|---|---|---|---|---|
| 2026-12-01 | T-DB-01..02, T-SVC-01..06, T-PRV-01..03, T-CON-01 | Win 11 build 26200, Python 3.12.14, uv 0.12.15 | offline fixture / stubbed SDK | 42 passed |
| 2026-12-01 | T-E2E-01, T-SEC-01 | Same + Electron 45.5.0, Node 24.18.1 | offline fixture | passed; screenshot `tests/evidence/smoke-offline_fixture.png` |
| 2026-12-01 | all pytest incl. T-PRV-04..09 | Same | offline fixture / stubbed SDK | 62 passed |
| 2026-12-01 | T-E2E-02 (user-run) | Same | Gemini (live), no fallbacks set | **failed**: 503 from Gemini on all 3 attempts. Key accepted (no 401/403). No fabricated reply; UI showed retryable error. Led to 5xx fallback (T-PRV-06b) |
| 2026-12-01 | all pytest | Same | stubbed SDK | 64 passed |
| 2026-12-01 | T-E2E-02 (user-run, 2nd) | Same | Gemini (live) | **failed**: `provider_timeout`, no reply within 60 s; service log not kept. Led to per-attempt cap (T-PRV-06c), log kept on failure, `scripts/gemini-check.ps1` |
| 2026-12-01 | all pytest; T-E2E-01 | Same | stubbed SDK / offline fixture | 67 passed; smoke passed |
| 2026-12-01 | `gemini-check.ps1` (user-run) | Same | Gemini (live) | key valid; gemini-3.6-flash and gemini-3.5-flash 503 "high demand" (~0.8 s); gemini-3.1-flash-lite OK in 1.0 s |
| 2026-12-01 | **T-E2E-02** (user-run, 3rd) | Same | Gemini (live): primary gemini-3.6-flash, fallbacks 3.5-flash, 3.1-flash-lite | **passed**: reply "Ready." served by gemini-3.1-flash-lite after the 503 fallback; reply not marked simulated; screenshot `tests/evidence/smoke-gemini.png` |
| 2026-12-01 | T-EXT-01..10, T-ACT-01..12 | Win 11 build 26200, Chrome 158.0.8127.38 headless, Node 24.18.1, playwright-core 1.65.1 | deterministic fixtures (no model) | 22 passed, twice in a row. Size: form 1885/2025 B (93%), table 1117/7164 B (16%), structure 1841/4036 B (46%) |
| — | T-EXT-M1 | — | — | not run yet (needs you to load the extension) |
| 2026-12-02 | all pytest incl. T-PRV-10..16 | Win 11 build 26200, Python 3.12.14 | httpx mock / stubbed SDK / offline fixture | 96 passed; T-E2E-01 smoke passed after the provider refactor |
| 2026-12-02 | `model-check.ps1` (user-run) | Same | Experiential (live) | key valid (xpl_, Credential Manager); 309 callable models incl. deepseek-v4-flash; probe refused 429 `insufficient_quota` (balance $0.00), surfaced correctly and not retried |
| 2026-12-02 | `model-check.ps1` | Same | Experiential (live), free core | deepseek-v4.1-flash OK 1.0 s (served by azure_openai, $0.000000); gpt-6-luna OK 1.2 s (served by openai, $0.000000) |
| 2026-12-02 | **T-E2E-03** | Same + Electron 45.5.0 | Experiential (live): deepseek-v4.1-flash, fallback gpt-6-luna | **passed**: reply "ready" from deepseek-v4.1-flash, not marked simulated; screenshot `tests/evidence/smoke-experiential.png`. 97 pytest passed |
| 2026-12-02 | T-AGT-01..09, T-LNK-01..05 | Win 11 build 26200, Python 3.12.14 | scripted model / real service + native host process | all pytest: 115 passed; extension 22 passed; desktop typecheck clean; T-E2E-01 offline smoke passed |
| 2026-12-02 | **T-E2E-04** | Chrome 158 with unpacked extension `ncogohoognjejamlfkddmhlgmjajenio`, host registered under HKCU | Experiential (live) deepseek-v4.1-flash | **passed**: 6 steps (navigate, fill ×2, select, check, Send), 8.3 s, 8,119 in / 504 out tokens; reported confirmation matches the page exactly |
| 2026-12-02 | **T-E2E-05** | Same | Experiential (live) deepseek-v4.1-flash | **passed**: 5 steps, 16.6 s, 45,972 in / 556 out tokens; answer 23 June 1912, Maida Vale, London, https://en.wikipedia.org/wiki/Alan_Turing (correct). One `stale` (snapshot_superseded) after the search navigation; the model re-observed and continued |
| 2026-12-02 | T-E2E-05 re-run after the stale fix (user-run Chrome, **minimized**) | Same | Experiential (live), switched to gpt-6-luna by rate limit | answer correct, but 12 steps / 116k tokens: no stale-snapshot failure; clicks refused as "obscured" with no element at the point (minimized window) and the fallback stuck on GPT-6 Luna. Led to D029 items 2 and 3 |
| 2026-12-02 | T-ACT-13..15, T-AGT-10..11, T-PRV-17 | Same | fixtures / scripted / stubbed | pytest 118 passed; extension 25 passed (3 consecutive runs) |
| 2026-12-02 | **T-E2E-05 re-run after D029** | Same, extension reloaded | Experiential (live) deepseek-v4.1-flash | **passed**: 3 steps (navigate, fill, click search), 8.0 s, 28,432 in / 386 out tokens; no stale, no obscured; answer 23 June 1912, Maida Vale, London, https://en.wikipedia.org/wiki/Alan_Turing |
| 2026-12-02 | T-DOC-01..15 | Win 11, Python 3.12.14, python-docx 1.2.0 | — | pytest 137 passed; desktop typecheck clean; T-E2E-01 offline smoke passed |
| 2026-12-02 | **T-E2E-06** | Chrome 158 + extension, service on real data dir | Experiential: deepseek-v4.1-flash, fallback gpt-6-luna (finished on Luna after the 10 requests/min free limit) | **passed**: 12 steps (7 browser), 40.9 s, 152,469 in / 2,367 out tokens; Everest 8,848.86 m 1953-05-29 Nepal; China · K2 8,611 m 1954-07-31 Pakistan; China · Kangchenjunga 8,586 m 1955-05-25 Nepal; India, each cited to its article (facts correct). The model revisited all three pages once |
| 2026-12-02 | **T-E2E-07** | Same chat | Experiential (gpt-6-luna) | **passed**: ambiguous "mountain in Nepal" → asked "Everest or Kangchenjunga?" (5.7 s, no edit); "Everest." → v2, elevation 8,849 metres [user], v1 kept |
| 2026-12-02 | **T-E2E-08** | Microsoft Word via COM | — | **passed**: v2 opens in Word (1 table, 4 rows, 1 page); PDF export inspected: bold header, right-aligned numbers, [n]/[user] markers, key, clickable sources |
| 2026-12-02 | T-E2E-06 re-run after D034 | Same | Experiential (gpt-6-luna) | passed, 138,950 in / 3,048 out tokens; still revisited pages despite the prompt rule |
| 2026-12-02 | **T-UI-01** | Electron 45.5.0 view mode on the real chat | — | **passed**: panel shows v2, same rows as the DOCX, Open in Word enabled; screenshot `tests/evidence/m3-documents-panel.png` |
| 2026-12-03 | T-TSK-01..10, T-AGT-12, T-DOC-16..17 | Win 11, Python 3.12.14 | scripted / fakes | pytest 151 passed (3 consecutive full runs before the last additions); extension 31 passed; desktop typecheck clean; T-E2E-01 smoke passed with the background-task flow |
| 2026-12-03 | **T-E2E-09** | Chrome 158 + extension, service on real data dir | Experiential (DeepSeek → GPT-6 Luna on rate limit) | **passed**: paused after 2 of 3 mountains (pause landed after the in-flight navigate finished); still paused after restart; desktop showed "Task paused" with Resume/Stop (`tests/evidence/m4-paused-after-restart.png`); resume finished with a correct cited document. Exposed: the model bounced between two pages ~10 times after resuming (→ repeat_visit guard) |
| 2026-12-03 | T-E2E-10 (first attempt) | Same | Experiential | crash → recovering → paused worked; the resume then failed with an empty DeepSeek reply (finish_reason=length) and lost its progress (→ D039 items 1, 2); a same-page #Size navigation waited 20 s (→ item 4) |
| 2026-12-03 | **T-E2E-10** (after D039, extension reloaded) | Same | Experiential deepseek-v4.1-flash | **passed**: killed after Ganymede findings; restart → recovering → paused; resume 25.5 s, 4 browser steps, Ganymede not redone, document created; same chat revision "set Ganymede's diameter to 5268.2 km" → v2 with [user] source (8.4 s). Ganymede's first value 5,264.5 km (inferred) was slightly off (2 × 2,634.1 = 5,268.2); Titan and Callisto correct within rounding |
| 2026-12-04 | T-VOC-01..05 | Win 11, Python 3.12.14 | rules / scripted model | 40/40 cleanup cases, 100% critical-field preservation; pytest 196 passed |
| 2026-12-04 (recorded 2026-12-08) | T-WAKE-01 | Win 11, Python 3.12, Vosk small-en 0.15, **synthetic** SAPI corpus (David, Zira; clean and white noise at 10 dB SNR) | none (local) | Chosen decoys/0.7: recall 140/140, near-miss triggers 7/90, held-out 7/72, 1.6 false activations per hour over 38.5 min, RTF 0.03. Keyword-only 0.7 had 55/90 near-miss triggers. Open vocabulary 0.5 had 0 false triggers but 131/140 recall and RTF 0.18. Partial strategy rejected at 286 false activations per hour. Full table in D051; report `tests/evidence/voice-eval-wake.json`. Real microphone (T-WAKE-02) not yet run. |
| 2026-12-04 (recorded 2026-12-08) | T-STT-01 (synthetic part) | Same, faster-whisper base.en CPU int8 | none (local) | 16 synthetic commands: mean WER 8.4 %, 0.72 s per 3.7 s utterance, load 0.4 s. Errors are mostly formatting. Name errors: "Cancinjunga", "pre-a". Report `tests/evidence/voice-eval-stt.json`. Real speech not yet measured. |
| 2026-12-04 | spike tooling | Same, Realtek microphone present (not recorded) | — | keyboard hook registers; UI Automation focus check 2.5 ms median; synthetic corpus: 140 wake, 90 near-miss, 16 command files, 35.7 min negative speech, generated in 15 s |
| 2026-12-05 | T-WEB-01..28 (Chrome demos, Tasks 1-10) | Win 11 build 26200, Python 3.12.14, Chrome 158 headless, Node 24.18.1 | scripted model / fake bridge / fixtures (offline) | pytest 238 passed (237 before Task 10 + T-WEB-27); extension 46 passed (44 + 2 fixture-generator tests); desktop typecheck clean; offline smoke T-E2E-01 passed. No live Gmail or BookMyShow run yet. The fixture flow ends at the payment lock with 0 act/open_tab calls after the payment observation, 1 approval wait, 1 handover wait |
| 2026-12-05 | T-WEB-31..46 (final review fix pass + follow-up) | Same | scripted model / fake bridge / fixtures (offline) | pytest 250 passed (238 + 12); extension 51 passed (46 + 5); desktop typecheck clean; extension and desktop builds clean. No live run |
| 2026-12-06 | T-WEB-M2 (live landing-page preflight) | Windows 11, Chrome, Raven native host and extension | Experiential, `deepseek-v4.1-flash` (live) | **Preflight passed.** One successful navigation to the live homepage and zero clicks or form actions. Raven reported the open region picker, search and sign-in controls. Task `task_ad5da613861fede0`. Booking and payment checks are pending. |
| 2026-12-06 | T-WEB-M2 (live showtimes) | Same | Experiential (live) | Opened the 17 December Mumbai showtimes and expanded the listing. An empty response at the model output limit (`finish_reason=length`) paused task `task_4830fd1d3da867de` with its checkpoint saved. Seat selection and checkout checks pending. |
| 2026-12-06 | T-WEB-M2 (live region selection) | Same | Experiential (live) | Raven could fill the city search but could not click the Mumbai result (task `task_0ef5caa583845689`). An assisted city click in Chrome exposed the 17 December showtimes. Autonomous city selection remains unverified. |
| 2026-12-06 | T-WEB-M2 (live listing retry) | Same | Experiential (live) | Raven's tab loaded an empty grid after region selection and another same-URL navigation (tasks `task_5dc466f2aa62615c`, `task_2e7c8fd0533da038`). Direct inspection confirmed an empty grid in Raven's tab. A browser reload populated one Raven tab, and browser assistance supplied the verified seat-layout URL. |
| 2026-12-06 | T-WEB-M2 (live accessible seat picker) | Same | Experiential, `deepseek-v4.1-flash` (live) | Raven opened the picker and used category and row selects for Cinepolis Nexus Seawoods at 8:25 p.m. Only L1 was free at ₹3,120, so the task stopped before any individual seat click (`task_71ee1b76d55fa4dc`). An assisted comparison of all six listed evening shows verified no adjacent pair in a labelled recliner category. Approval, sign-in and payment stop remain pending. |
| 2026-12-06 | T-WEB-M2 (fallback availability only) | Same | Experiential (live) | The accessibility observation for INOX Korum at 7:20 p.m. showed enabled Classic Rows seats I23 and I24 at ₹610 each (`task_cf97af07beffedaa`). An individual seat click requires choosing the fallback for the demo. |
| 2026-12-06 | T-WEB-M2 (standard seat selection and payment detection) | Same | Experiential (live) | Raven selected INOX Korum seats I23 and I24. The browser showed both seats selected, ₹1,220, and a Pay button on the seat-layout page. `button:pay` locked the task on the seat-layout URL before an approval request or checkout click (`task_f84cf39a6d24db7e`). Actual gateway, approval and handover still pending. |
| 2026-12-06 | T-WEB-47 and extension suite | Windows 11, Chrome headless | Chrome fixtures (offline) | The regression failed first on the false payment detection. After the fix, the regression and all 52 extension tests passed. Extension build and typecheck passed. Live reload and retest pending. |
| 2026-12-06 | T-WEB-M2 (live post-reload approval gate) | Windows 11, Chrome, Raven extension reloaded | Experiential (live) | Raven selected I23 and I24 and paused at an approval request for the seat-map checkout button showing ₹1,220 (`task_8fd8ce816db47934`). No checkout click before approval. |
| 2026-12-06 | T-WEB-M2 (live checkout denial) | Same | Experiential, `gpt-6-luna` (live) | The user selected Deny. The checkpoint recorded the exact checkout control in the denied set and zero approved controls. Raven only re-observed the seat map and completed without a checkout click. The gateway was not reached. |
| 2026-12-06 | T-WEB-M2 (live approved checkout and cinema terms) | Same | Experiential (live) | The first approved button was blocked as obscured, Raven requested approval for the active dialog button, then clicked that button once. Chrome displayed Terms & Conditions on the seat-layout URL (`task_dda2377491114da7`). The background Pay button triggered an early payment lock, so the terms decision was handed over. No actual gateway or payment action was observed. |
| 2026-12-06 | T-WEB-M2 (assisted terms and optional food) | Same | Direct Chrome assistance | The terms dialog remained enabled after the user confirmed accepting it. Chrome completed the confirmed acceptance and displayed the optional food-and-drinks step with the ₹1,220 ticket subtotal. No extras were added. Skip and the remaining checkout steps are pending. |
| 2026-12-06 | T-WEB-M2 (assisted Skip and contact gate) | Same | Direct Chrome assistance | The user approved Skip. Chrome navigated to the order-summary route and displayed Contact Details with email and mobile fields and a disabled Submit. The final seats, total and payment methods were hidden. The contact form was handed over without submitting details or paying. |
| 2026-12-06 | T-WEB-M2 (contact submission follow-up) | Same | Direct Chrome assistance | After the user reported submitting, the same contact form was still visible with filled, valid fields and an enabled Submit. Payment methods remained hidden. The assistant checked field status only, recorded no values and asked before retrying. |
| 2026-12-06 | T-WEB-48..49 and full suites | Windows 11, Chrome headless | Chrome fixtures and scripted service tools | Reproduced the terms false payment stop and premature resume, then passed both checks with the fix. 255 service and 53 extension tests passed. Extension and desktop typechecks passed. Live retest pending service restart and extension reload. |
| 2026-12-06 | T-WEB-M2 (Raven-only approval and terms handover) | Windows 11, Chrome, reloaded extension, older live service process | Experiential (live) | Raven selected I23/I24, requested approval again after the first button detached, and clicked the approved replacement once. The updated extension detected cinema terms and did not lock as payment. Resume found the terms still present, and the old service allowed the model to end the task without further action (`task_f4188910006272c7`). The payment gateway was not reached. |
| 2026-12-06 | T-OFF-01..04 | Windows 11, Python 3.12, Electron 45, Microsoft Word and Excel | Experiential, `deepseek-v4.1-flash` (live) plus suite regression tests | 257 service tests passed. Desktop build and typecheck passed. Raven created and revised both formats. Word reopened both versions and verified the status edit and ₹307,000 total. Excel kept its table and chart in both versions, recalculated ₹145,500 after an input edit, and showed the East-only subtotal under filtering. Evidence: `tests/evidence/office-2026-12-06/`. |
| 2026-12-06 | T-WEB-M2 (Raven-only contact and payment stop) | Windows 11, Chrome, normal Raven profile after restart | Experiential (live) | I23 and I24 at INOX Korum, ₹1,220 seat subtotal. Raven asked before checkout and Skip. The user completed terms and contact details. After Contact Details, Raven only observed the card, UPI and net banking options and stopped. No action on payment (`task_a58ddd50c42e802b`). The automatic detector had reported false. |
| 2026-12-06 | T-WEB-50 | Windows 11, Python 3.12 | Recorded live observation replay and scripted Chrome bridge | Updated payment policy matched all three payment methods in the recorded observation. The service regression locked the tab and rejected a subsequent click. 262 service tests passed. The service restarted with the fix. |
| 2026-12-06 | T-WEB-M2 (live automatic payment lock) | Windows 11, Chrome, normal Raven profile with current service | Experiential (live) | **Passed.** I23/I24 at INOX Korum, ₹1,220 seat subtotal. Raven waited for approval before checkout and Skip, and handed over the cinema terms. After Skip, Raven entered the payment wait for card, net banking and UPI and persisted `payment_locked=true` (checkpoint 33). Zero automated browser actions followed detection. The user stopped the task after the lock. Task `task_71cb27c67b1aeffc`. |
| 2026-12-06 | T-WEB-M1 (Gmail Deny follow-up) | User-confirmed | — | The user confirmed Gmail Deny works and asked to advance. No additional agent-run Gmail action was performed. |
| 2026-12-06 | After Effects Windows compatibility | Windows 11, After Effects 2020 (17.5) | Direct ExtendScript and native rendering | `AfterFX.com -r` saved an editable project from a blank session. `aerender.exe -reuse` exported 25 frames. Three sampled frames confirmed horizontal movement. `AfterFX.exe -r` and the default standalone render did not produce output. Raven integration was outside this compatibility check. Evidence: `tests/evidence/after-effects-2026-12-06/`. |
| 2026-12-06 | T-AE-01..02 | Windows 11, After Effects 2020, FFmpeg | Scripted provider with native rendering for T-AE-02 | 269 service tests passed with the native check enabled. It covered position, scale, opacity, rotation and a keyframe at the composition end. Desktop typecheck and build passed. |
| 2026-12-06 | T-AE-03 | Regular Raven desktop and service, After Effects closed at the start | Experiential DeepSeek V4.1 Flash with GPT-6 Luna fallback (live) | **Signal in Motion** completed in `task_8f3cc7e12d42f82a` with zero browser steps. Raven launched After Effects and created the editable project and 120-frame H.264 MP4. The saved project reopened in After Effects and the video opened in Media Player through the artifact panel. Inspected three frames. Evidence: `tests/evidence/motion-raven-2026-12-06/`. |
| 2026-12-06 | T-AE-04 | Regular Raven desktop, After Effects 2020 and FFmpeg | Gemini 3.1 Flash-Lite (live) | **Orbit in Motion** v2 completed in `task_448854bc8a1b268c` with zero browser steps. Verified the new title, delayed headline and caption keys, the six-second 144-frame render and both original v1 hashes. Reopened v2 from Raven in After Effects. The 275-test service suite passed with the native revision test enabled. |
| 2026-12-06 | T-AE-05 | Regular Raven desktop, local exported AEP, After Effects 2020 and FFmpeg | Gemini 3.1 Flash-Lite (live) | Imported **Orbit in Motion** through the file picker, then created **Orbital Study** v2 with zero browser steps in `task_f08cd80d15684813`. Native inventory confirmed changes to the title, headline and caption timing. The MP4 is 960 × 540, 24 fps, 168 frames and seven seconds. The source and imported v1 hashes match. The revised project reopened from Raven. 280 service tests passed, including native import and revision. |
| 2026-12-06 | T-AE-06 | Regular Raven desktop and packaged Python service | Gemini 3.1 Flash-Lite (live) | `task_a6655d4f6db88bde` loaded Motion Design, After Effects Motion and Render QC, then matched the two saved hashes for **Orbital Study** v2. Zero browser steps and artifact changes. The wheel includes the guides and license notices. All 286 service tests passed with native After Effects enabled. |
| 2026-12-06 | T-AE-07 | Regular Raven desktop, After Effects 2020 and FFmpeg | Gemini 3.1 Flash-Lite (live) | `task_0d7a3c15abc5815e` loaded all three editing skills and created **Orbital Study** v3 with zero browser steps. Verified earlier headline and caption reveals, changed native Bezier handles on three segments, a 168-frame MP4 and matching v2 file hashes. Reopened v3 from Raven and inspected synchronized v2 and v3 frames. All 288 service tests passed with the native easing regression enabled. |
| 2026-12-06 | T-VID-01 and T-VID-02 | Regular Raven desktop, local NVIDIA captures, FFmpeg and Windows Media Player | Gemini 3.1 Flash-Lite (live) plus synthetic native regression | Raven reviewed ten captures, rejected out-of-range source times, rendered **Pure Chaos** v1 and saved a shorter v2 after closer visual review. v2 is 184.80 s of H.264 at 1920 × 1080 with nominal 60 fps and 48 kHz stereo source audio. Both versions match their saved hashes. v2 decoded fully and played from the Raven artifact panel. The ten source files matched attachment metadata. 289 service tests with the native After Effects checks enabled. |
| 2026-12-06 | T-PC-01..03 | Windows 11, regular Raven and Electron desktop, Notepad and After Effects 2020 | Gemini 3.1 Flash-Lite (live) plus scripted tests | Fixed a Windows Unicode input issue, then verified exact saved text using real local mouse and keyboard input. Three installed guides loaded in Raven. After Effects UI Automation exposed the menus. The footage editing workflow stays pending. The previous cloud footage tool was removed. 291 service tests passed, with two native After Effects tests skipped. Desktop typecheck and build passed. |
| 2026-12-08 | T-STT-02 | Win 11, Python 3.12, faster-whisper 1.2.1 base.en CPU int8, **synthetic** SAPI commands | none (local) | 7 unit tests pass. With 16 hint names (11 absent from the audio): no hints, WER 8.4 % and 11/14 names. Initial prompt, WER 3.1 % and 14/14. Hotwords, WER 6.2 % and 14/14. Zero hint-name insertions in every mode. About 1 s per utterance in all three. Prompt mode chosen (D053). Report `tests/evidence/voice-eval-stt-hints.json`. |
| 2026-12-08 | all pytest incl. T-REPLICA-01..03, T-EDIT-01..02 | Win 11 build 26200, Python 3.12 | stubbed / synthetic | 318 passed, 5 skipped (native opt-in) |
| 2026-12-08 | T-REPLICA-05 | Same + After Effects 2020 | Gemini 3.1 Flash-Lite (live) | v1 nearly black (mean diff ~240). Added `motion_reference_draft`; v2 mean diff 2–12 at 10 of 15 sample times, missing lines and one black section noted. Retype to v2 passed, v1 hashes unchanged |
| 2026-12-08 | T-EDIT-04 | Same + After Effects 2020, SYNTHETIC rounds | Gemini 3.1 Flash-Lite (live) | passed after a fix: render 315 frames. Remap within 3 px, zoom peak 246/247 px, dip luma 0. The first 40 attempts repeated an unnamed-field error, now fixed (field path in `bad_editorial_plan`). 26 provider resumes |
| 2026-12-17 | T-SKY-01..04 | Win 11, Python 3.12 | scripted | `test_skydive.py` 4 passed (takeover rules, desktop_show validation, runner pause on takeover); full suite 337 passed, 8 skipped. Live: overlay kept focus over 11 draws and is click-through; injected mouse input raised no takeover events. User live run pending. |
| 2026-12-17 | T-SKY-05, T-SKY-06 | Win 11, Notepad (Windows 11 app) | scripted (no model) | Change-summary unit test passed; suite 338 passed, 8 skipped. Live scripted session: focus sent the full list (3,654 chars, 46 controls); type and three keys sent changes of 181, 134, 134 and 387 chars against about 3,200 each for full lists (836 vs 12,708 in total). Model-driven run pending. |
| 2026-12-17 | T-SKY-07..11 | Win 11, Notepad, Python 3.12 | Gemini 3.1 Flash-Lite (live) plus scripted | Plan stop, label targets, settle, plan run and plan stop tests pass; suite 343 passed, 8 skipped. Live: prompt-only batching failed (8 calls with and without). With desktop_plan: 4 calls, 8,046 input tokens, 6.8 s, against 8 calls, 16,873 tokens, 14.5 s. Target 3x not met on this short task. |
| 2026-12-17 | T-SKY-12..15 | Win 11, Notepad (WinUI), Python 3.12 | Gemini 3.1 Flash-Lite (live) plus scripted | Focus by name, focus-step hint, slid/re-ID'd control, menu Invoke tests pass; suite 348 passed, 8 skipped. Live model runs: short task 2 calls, 4,607 tokens, 4.1 s (baseline 8, 16,873, 14.5 s); menu task 2 calls, 4,727 tokens, 7.7 s (baseline 13, 33,218, 56.3 s). Scripted check: "Replaced." present after Edit > Undo. |
| 2026-12-17 | T-SKY-16..18 | Win 11, Calculator (Store app), Python 3.12 | Gemini 3.1 Flash-Lite (live) plus scripted | Label filter, risky-label and app-rule tests pass; suite 350 passed, 8 skipped. Live listing showed Calculator, Claude and Codex (the last two now blocked). Model run: 4 calls, 9,441 tokens, 7.3 s; display read locally: "Display is 84". |
| 2026-12-17 | T-SKY-26..35 | Win 11, Notepad, faster-whisper base.en CPU int8, SAPI voice | Gemini 3.1 Flash-Lite (live) plus scripted | `test_voice_live.py` 10 passed; suite 365 passed, 8 skipped; desktop typecheck, build, smoke passed. Live, synthetic speech fed in real time: task start 2.25 s and 1.7 s before the sentence ended; correction run 4 calls, 34,181 tokens, only "good evening" typed (task events: one desktop_type). Real microphone opened and closed; no real-speech run yet. |
| 2026-12-17 | T-SKY-49..53 | Win 11, real desktop | rotation (Gemini, DeepSeek, Luna), live | App matching and refusals, close matches, focus-on-name launches, plan launch step; suite 385 passed, 8 skipped. Live: Calculator opened, 12 x 7 = 84 confirmed on screen (12.5 s); Paint opened (6.2 s); Chrome opened with the honest cannot-operate note (4.7 s). |
| 2026-12-17 | T-PKG-01..04 | Win 11, packaged build | Gemini 3.1 Flash-Lite (live) | Frozen service: health ok, status ready (keyring key), migrations from bundled files. Unpacked app: bundled service healthy in 1.5 s, UI Ready with existing chats; read-only desktop task (Notepad menu over UI Automation) completed in 8 s; pointer normal afterwards; closing the window stopped the service. Installer built (259 MB). Installed silently (32 s, exit 0): files, shortcuts, uninstall entry; launched via the Start menu shortcut: service healthy in 1.5 s, rotation provider, UI Ready; Notepad typing task completed and read back intact; pointer orange during (108 px), normal after (0). One run paused on physical input, as designed. |
| 2026-12-17 | T-SKY-47..48 | Win 11, Python 3.12, Electron renderer build | none (cursor, overlay, UI) | Arrow image and hand-back order tests; suite 377 passed, 8 skipped; desktop typecheck and build pass. Live: drawn pointer orange during takeover (108 px) and normal after (0); halo lock-on, pulse, follow and removal captured; atexit restore after a crashed run. Stubbed renderer in the browser pane: driving card, step and reply entry. Real task in the running app with the user: pending. |
| 2026-12-17 | T-SKY-45..46 | Win 11, Notepad, Python 3.12 | Gemini 3.1 Flash-Lite (live) plus fakes | Row flags test added, diff and plan tests on the row format; suite 375 passed, 8 skipped. Live, same Notepad task three ways: full lists 3,675 tokens per action step (mean), change summaries in JSON 3,675, one-line rows 3,204 (13% fewer); full list 4,067 to 1,467 chars. Row run's three lines read back intact over UI Automation. |
| 2026-12-17 | T-SKY-36..44 | Win 11, Notepad, Python 3.12 | Gemini 3.1 Flash-Lite, DeepSeek V4.1 Flash, GPT-6 Luna (live) plus fakes | `test_rotation.py` 9 passed; suite 374 passed, 8 skipped. Live burst: 25 requests in 53 s, 10/10/5 across the three models, 0 rate limits. Forced switching (2/min each) on a Notepad task: run 1 6 calls, run 2 9 calls with one 44 s wait; models continued each other's tool calls; run 2 text read back intact. Run 1's first line arrived garbled in an old restored tab (cause unknown). Sol not run live (no credits). |
| 2026-12-17 | T-SKY-19..25 | Win 11, Calculator (Store app), loopback Ollama qwen3.5:9b-q4_K_M | Gemini 3.1 Flash-Lite (live) plus scripted | Key-risk, refused-key, check-text, whole-number, vision-fallback and hint tests pass; suite 356 passed, 8 skipped. Live: check_text 84 true, 85 and 8 false; Ctrl+Enter and Delete held. Model run: 5 calls, 44,218 tokens, 9.9 s, confirmed 84 before answering. Vision: 58/58 button centres correct on a saved capture (4 runs, after upscaling); vision-only clicks 9, 0 gave 90 (checked); backspace held and circled. |
