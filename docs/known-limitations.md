# Known limitations

Kept current with each milestone. Anything not listed in `docs/requirements.md` as *done (verified)* should be assumed unavailable.

## Current (milestones 1–4)

- **Recovery is per process, not per machine.** Tasks survive a service restart or crash; the Chrome tab survives only if Chrome kept running. The desktop does not yet start or restart the service itself (supervision comes with packaging).
- **A resumed task re-reads pages.** Element ids never survive a checkpoint by design, so resuming costs at least one fresh observation.
- **Inferred values can be wrong.** The model marks estimates as (inferred), as required, but in T-E2E-10 one inferred diameter was 0.07% off.
- **One browser task at a time;** a second waits for the browser lease.

- **Office files are generated from Raven's typed tables.** The Word renderer supports titles, summaries, tables, notes and sources. Excel supports editable tables, filters, subtotal formulas and native charts. Imported DOCX/XLSX changes, arbitrary Excel formulas, pivot tables and drag-and-drop are outside the current workflow.
- **Excel interactivity lives in Excel.** Raven's preview shows the saved model at the selected version. Filtering and recalculation are available after opening the workbook. If an Office file is edited externally, Raven asks before starting a new version from its saved model.
- **Motion graphics use the installed After Effects and FFmpeg.** Raven creates projects and imports local native AEPs up to 64 MiB. Imported revisions cover composition titles, duration, static text, transform keyframe times and Bezier easing between editable adjacent keys. Linked footage in the selected composition must resolve on the machine. The renderer starts from a blank project. After Effects 2020 is verified on Windows.
- **Blender (D076).** Raven scripts only a Blender it opened itself (with its bridge); a Blender the user opened
  is driven by sight only, which is unreliable with Flash-Lite. The script sandbox is a guard rail, not a security
  boundary. Files, imports/exports and add-ons are refused, so Raven cannot save or render to disk in Blender yet.
- **PC control sends the driven window's picture to the model (D075, 2026-12-19).** One window, never the whole desktop, newest frame only; blocked apps never appear. Turn it off with `RAVEN_SCREEN_VISION=0`. Anything visible in that window (documents, messages) reaches the model provider. Verified live on Notepad only.
- **PC control (older note, before D075) sees Windows accessibility controls.** It operates supported open apps and stops input if the selected app loses foreground focus. The API receives the typed prompt and sanitized interface metadata. Video pixels, screenshots and document contents stay on the PC. After Effects exposed its menus in the readiness check. Its viewer and timeline still need an observation method that keeps footage local.
- **Skydive mode is partial.** Teach overlay, takeover, change summaries and multi-step plans are built (S1-S4). Raven
  still observes after each step instead of continuously (`docs/skydive-goal.md`). Any app except a blocklist can be
  controlled through accessibility. Apps with few accessible controls fall back to local vision (roles, labels and
  positions only, about 40 s per look, tried on Calculator only). The model cannot read app output; it can only ask
  whether a given word or number is shown (true or false, one bit per call). Risky buttons and common send and delete
  shortcuts are left to the user; app-specific shortcuts outside that list are not known, and Calculator's Delete
  (Clear Entry) is held too.
  Multi-step plans cut model calls 4-6.5x on measured Notepad tasks. Windows 11 menu items are chosen through
  accessibility (Invoke), not a mouse click. Measured on Notepad only so far.
  Any key press during a desktop task pauses it, including typing in the Raven app itself.
- **Voice (Skydive S6) is checked with synthetic speech only.** Real-microphone use, noisy rooms and accents are
  untested. While Listen is on, any speech is taken as meant for Raven: it holds and steers a running task.
  Live transcription does not use the chat's name hints yet. There is no wake word or hotkey, only the Listen button.
- **Research tasks are token-heavy.** About 140,000–150,000 input tokens for three Wikipedia articles, and the model sometimes revisits pages it already recorded. The free tier's 10 requests a minute per model means a three-item research task finishes on the fallback model.
- **"user" sources are taken on trust.** The service verifies URL sources against pages Raven observed, but cannot verify that the user really stated a value marked "user".
- **Chat messages show raw Markdown** (e.g. `**bold**`); the documents panel is formatted.
- **Rendered-output check depends on Microsoft Word.** Each DOCX is reopened and compared with the model automatically; visual inspection used Word's PDF export and is a manual step.

- **Model access runs on the gateway's free allowance** (D024): DeepSeek V4.1 Flash with GPT-6 Luna as fallback, 10 requests per minute per model and 1 million tokens per day shared. Heavy use (long browser tasks) can hit `free_limit_reached` until the window resets. Experiential was verified live once (T-E2E-03); retries, `Retry-After` and quota handling are tested only against a mock transport.
- **Model rotation (D070) is opt-in.** With `RAVEN_MODEL_ROTATION` set, Raven spreads calls over several free
  models and stays under 10 requests a minute each; without it, the old behaviour (fallback only after a 429) applies.
  Models differ in skill, so a task that switches models mid-way may change approach. Sol (`@0`) is tested only
  with a fake; the account has no credits. The 1 million tokens a day shared allowance is not tracked by Raven.
  Typing into an old restored Notepad tab once produced garbled text during a live rotation run; cause unknown.
  A model in the rotation gets one attempt per request: when every listed model fails at once (a 429 or 503 on a
  one-model rotation), the request fails instead of retrying.
- **Launching apps (D074).** Raven opens apps listed in the Start menu only (not arbitrary .exe files). It can open
  Chrome but not operate it in PC control yet. The app list is read once per task (about 2 s).
- **Installer (D073).** Unsigned, so Windows SmartScreen warns on first run ("More info", "Run anyway"). 259 MB,
  mostly the speech libraries. Browser tasks in the installed app still need the dev Chrome setup: the native host
  (`scripts\install-native-host.ps1`) runs from the repo's Python environment. Closing the window quits the app and
  stops its service; running tasks pause and resume at the next start. Speech models are not bundled; they load
  from `%LOCALAPPDATA%\Raven` as in dev runs.
- **Takeover cursor (D072).** While a desktop task runs, Raven replaces the system pointer. If the service is killed
  hard mid-task, the orange pointer stays until the service starts again or the user signs out (or reapplies their
  pointer scheme in Settings). Screenshots never include the pointer, so the overlay halo is the visible proof in
  captures.
- **Gemini is active** (D049). Gemini 3.1 Flash-Lite passed the live motion revision. The automatic adapter tests use a stubbed SDK and the live check uses the stored key.
- **Only the 503 fallback has been seen live.** Real 429 (quota) handling, `Retry-After` values and the per-attempt hang cap are verified only against a stubbed SDK.
- **Voice needs the Listen button.** Wake word and the period key are not implemented (see Voice below).
- **No notch.** The desktop is a plain workspace window.
- **Browser control is verified on one real site (English Wikipedia) and the local fixtures.** Other sites need the user to grant access from the popup and are untested. Raven acts only in tabs it opens itself.
- **Submissions are allowed when the user's request asks for them, with no approval prompt yet.** The approval UI is milestone 7. Until then, the system prompt forbids unrequested submissions and the service blocks repeating one.
- **Navigation detection relies on `submit` events and the browser's navigation events.** Single-page apps that change content without loading a document are handled by settling and re-observing; a page that navigates long after a click (more than about 250 ms, via a timer) may still be observed before it leaves, and the service then re-observes on the stale result.
- **Clicks in a minimized window skip the covered-element check** (no rendered viewport to test against); the result records `hit_test: unavailable`.
- **Token use per task can be large.** Wikipedia tasks used 28,000–116,000 input tokens (long article observations). The free allowance is 1 million tokens a day and 250,000 input tokens a minute per model; bursts switch to the fallback model for 2 minutes.
- **Setup is a development install.** The native host runs from this checkout's Python environment (`scripts/install-native-host.ps1`); the service must be running for the link to work; one browser link at a time.
- **Automated tests do not load the extension itself.** Branded Chrome ignores `--load-extension`, so the tests inject the built content bundle into Chrome 158 (main world rather than the extension's isolated world, and no `chrome.dom`, so closed shadow roots are untested). Loading the unpacked extension is a manual check.
- **Clicks and typing use synthetic DOM events** (`isTrusted = false`), followed by `element.click()` and `execCommand('insertText')`. A site that ignores untrusted events will not respond; trusted input through `chrome.debugger` is deferred.
- **Navigation access is limited to activeTab.** After the user opens the popup, Raven can read only the current page. Once the tab navigates, observing the new page needs host permission, which is not requested yet.
- **Not handled yet:** cross-origin iframes (reported, not read), canvas (reported, no visual fallback), virtualised lists (detected only through `aria-setsize`/`aria-rowcount`), custom dropdown widgets (`select_option` refuses them, so use clicks), and file uploads.
- **The observation-to-DOM size ratio has only been measured on small fixtures** (16–93%). It has not been measured on real sites.
- **The model's only tools are the 8 browser tools**, and only in `act` mode with the extension connected.
- **No event stream, pause, resume or cancel.** Requests are synchronous; a long provider call blocks until its timeout (default 60 s).
- **Service is started manually** (`scripts/dev.ps1` or `uv run raven-agent`). The desktop does not supervise or restart it.
- **Context is the last N messages** (default 20) of the chat; no summaries or retrieval yet.
- **Windows 11 only.** Paths and the credential store assume Windows. Nothing has been tested on macOS or Linux.
- **Not packaged.** Runs from a development checkout only.

## Chrome demos (milestone 5b)

- **Live verification is partial.** Gmail passed its live approval flow. BookMyShow's homepage and accessibility seat picker were checked live. See `test-plan.md` T-WEB-M1 and T-WEB-M2.
- **The popup "Grant this site" button, `focus_tab` and the extension's `granted` check have no automated tests.** The desktop approval banner and approval round trip were checked live with Gmail.
- **Gmail selectors are brittle.** Gmail's markup changes often; the selector table in `gmail.ts` is the single place to fix, and a failure returns `unsupported_layout`. The fixtures only mimic Gmail's structure.
- **BookMyShow's automatic lock passed live from a known seat-layout URL.** Raven handed over cinema terms and automatically locked on the combination of card, net banking and UPI controls at the order summary. A payment page whose only signal is a `/payment-xyz` path is not detected.
- **BookMyShow city selection and showtime navigation required assistance.** The Mumbai result had no clickable ID in Raven's DOM observation, and the cinema grid could remain empty in a Raven-opened tab. Raven used the live accessibility seat picker after opening a seat-layout URL verified in Chrome.
- **Free tier: 10 requests a minute per model.** A booking run makes many model calls, so it will likely switch to the fallback model (D029) and may be slow.
- **Approval is spent on the click attempt.** If that click comes back stale, the user must approve again. Approval details do not include the snapshot id.
- **Raven never signs in or enters one-time codes.** The user does this during a handover and the page must then show the next step. Signals do not pierce shadow roots or same-origin frames.
- **Every click now waits at least 500 ms** (settling), and the late-click retry is skipped for commit-word controls.

## Reference replicas and instruction edits (2026-12-08)

- **Raster artwork is a placeholder.** Photos, 3D renders and illustrations in a reference (the citrus art, orange sphere, mascot montage and stickers in the Juice reference) become labeled gradient placeholders with matching colours and timing. They are not redrawn.
- **The draft is only as good as the measurements.** OCR misreads letters, splits or merges lines and cannot see fonts, so fonts default to SF Pro Medium. The segmenter samples 4 frames a second, so a long segment can hold several visual beats. Fine motion such as word convergence, the camera push and cursor clicks is not measured. The model, or a later pass, has to add it.
- **Fidelity depends on the free model.** Gemini 3.1 Flash-Lite makes coarse plans and is often overloaded (503). Raven saves progress at every step, so a paused task resumes, but a long replica can take several resumes.
- **One draft per chat.** `motion_reference_draft` replaces the chat's staged sections. The stored section spec is not updated when a layer is retyped through `edit_motion_graphic`. The native project and its inventory are.
- **Speed-ramped audio is time-stretched.** Time Remap changes the pitch of a ramped shot's audio, and ramp edges are linear, with no eased speed curves. Retimed shots cannot use dissolves or J/L cuts.
- **Beat sync needs an attached clip with audio** as the music bed. Audio-only files are not attachable footage yet. Snapping moves only unlocked, unretimed outgoing cut points within the tolerance. Beat detection uses spectral-flux onsets, which suit percussive music and are less reliable on ambient or rubato tracks.
- **Instruction parsing is pattern-based.** It reads "clip N" with mm:ss or second ranges, start/end/before ordering and a quoted title. It does not resolve "the second kill" or other event descriptions. The model chooses those, and Raven only checks the treatments the user named.

- Live replica v2 (Juice) is only partly faithful. Short OCR lines ("The slop is!", "Juicing", "Meet yours") and the end wordmark were dropped by the draft's text filter. A section the model added by hand rendered black around 16 s. Raster art remains labeled placeholders.
- Gemini 3.1 Flash-Lite needs many resumes on long editorial tasks (503, 429, malformed function calls). One live instruction edit used about 990k input tokens across 26 resumes and 45 plan attempts.

## Voice (milestone 5)

- **Measured on synthetic speech only.** Wake-word (D051) and speech-to-text (D052, D053) numbers come from Windows SAPI voices. Real-microphone recall and false activations (T-WAKE-02) and real-speech word error rate are not measured yet.
- **Wake near-misses.** With decoys at 0.7, "raisin", "ray when", "driven", "maven" and "reverend" can still trigger the wake word.
- **Name hints are heuristic.** Capitalised title words such as "Laptop" can pass as names, and a name the chat has never seen gets no help. Ordinals ("the 15th, no, the 18th") are not corrected by cleanup.
- **Voice is wired for tasks only (S6).** Microphone capture and live transcription start and steer tasks. Wake word, dictate and rewrite modes are not wired. The "." key decision (O03) waits on the user-run spike.

## Expression finishing (2026-12-14)
- Raven applies only its own expression templates (shake, flash, beat pulse, pop text). Custom user expressions are not exposed in edits; native motion projects still accept checked property-math expressions (D054).
- Shake is a deterministic decaying sine, not `wiggle`, so its look is consistent rather than random. The beat pulse follows the detected beat grid, not live audio amplitude (no Convert Audio to Keyframes).
- Motion blur is verified as a project and layer flag after reopening. Its rendered look is not pixel-tested, because blur smears the synthetic position marker.
- Speed ramps change rate instantly at the ramp edges. Eased ramps are not implemented.

## Colour grading (2026-12-14)
- Grading uses built-in After Effects effects (Levels (Individual Controls), Vibrance, Brightness & Contrast, a masked solid). Curves, Lumetri, LUTs and secondary (hue-qualified) corrections are not exposed.
- `desktop_ae_color` measures whole-frame statistics and splits shots by frame difference. It does not recognize content: slates and faces are inferred only from brightness, clipping and motion, and a gradual camera move into a new scene can stay one "shot".
- The comp runs at integer fps. A 23.976 fps source in a 24 fps comp repeats about one frame every 42 seconds of output.
- Without the local vision model, Gemini chooses footage from measurements and the user's description, not from pictures.

