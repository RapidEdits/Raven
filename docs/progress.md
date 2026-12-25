# Raven: progress log

Newest entries first. Each entry says what changed, how it was checked, and what's next.
Detailed results stay in `test-plan.md`. Decisions stay in `decisions.md`.

## Resume here

- The installed copy has the web task fixes D085 and D086. Next: real speech, and longer web tasks with several pages.
- Try the new notch and window with a real Gemini task on the PC, then Talk with a real microphone (T-UI-03 lists what
  is not checked). The installed copy has them since 2026-12-25.

## 2026-12-26 · The page was blacked out when Raven's window was behind Chrome (D086)

- Found by searching through the installed copy: one search was opened five times. The pictures sent to the model showed
  a black box the size of Raven's own window over the results. Fixed; the same kind of search now takes one step.
- Rebuilt and installed. Three real web requests passed in the installed copy (T-WEB-02).
- 502 service tests pass, 9 skipped.

## 2026-12-25 · Why basic web tasks failed, and the fixes (D085)

- The records of the 2026-12-22 tasks showed faults in Raven's task handling, not mainly in the model: given four web
  requests and no execution, Gemini 3.1 Flash-Lite chose a sensible first step 16 times out of 16.
- Fixed: acting on half a sentence, forgetting its own tab after a pause or in the next task, pausing on small bumps,
  failing a search because of one brief Chrome read error, competing web instructions, and claiming success after a
  failed step.
- The first installed copy still searched twice with the real extension connected, because page tools were offered for a
  tab they cannot see. They now appear only after `navigate`.
- 501 service tests pass, 9 skipped. Real searches in the user's Chrome passed from source. See T-WEB-01.

## 2026-12-25 · Notch, new window and agents (D084)

- A notch at the top of the screen takes requests, shows progress and asks for the user's steps. It opens on hover.
- The window is rebuilt from the approved drafts in `docs/ui-drafts`: Now, Agents and History.
- Saved agents have instructions, allowed apps, speed and permissions. One uses the PC at a time; others queue or work
  in the background. Word, PDF and Excel files can be attached or dropped in.
- 481 service tests pass, 9 skipped. The real app was driven offline, 16 checks passed. See T-UI-03.
- Installer rebuilt and installed over the previous copy. It opened with the notch, the window and all earlier chats.

## 2026-12-22 · Live screen video, browsers and recovery (D083)

- Raven's model now watches live video of the whole screen during PC tasks, with private windows blacked out. The app
  shows the same live view. PC control works in the user's normal browser, checks the screen after every action and
  recovers from failed steps. See T-LIVE-01 and the [work log](skydive-goal.md).
- 469 service tests pass, 9 skipped. Three short live tasks completed on the final code in 8 to 24 s. Details in T-LIVE-01.
- Installer rebuilt and installed over the previous copy; the installed app opened and its service was healthy in 3 s.
  Next: a PC task in the installed app, then a longer live task set.

## 2026-12-20 · Desktop interface

- Added a responsive session drawer, search, compact settings, animated task and microphone feedback, reduced
  motion and inline Blender outputs. Verified the Windows app with the offline fixture and a separate copy
  of a real session. See T-UI-02. The model configuration and service are unchanged.

## 2026-12-20 · Unattended sword test

- Tested the packaged application unchanged with live Gemini and no specialized helper. One of five independent
  runs met the brief. Gemini 3.5 Flash Lite exported the 362-triangle prop in 34 seconds. See T-SWORD-01.

## 2026-12-20 · Autonomous Blender modeling (D081)

- PC control can now build a new closed mesh in a fresh Blender worker, correct geometry, prepare UVs and materials,
  save a project, export a GLB, reopen both and render the imported result. The worker packages its design and checks.
- Added profile and decoration tools for round props. The model determines shape, dimensions, colors and layout.
  Radius units, legibility, curved text alignment and the distinction between labels and ornaments mattered in live use.
- See T-COIN-02 for the unattended Gemini trials, cancellation test and coverage limits.

## 2026-12-20 · Live Blender test and Gemini selection (D080)

- Fixed direct OpenAI tool requests, preserved Blender results in desktop plans and respected explicit Gemini selection.
- Verified the rebuilt app with Gemini and Blender. See T-COIN-01 for the guided repair, limitations and export checks.

## 2026-12-19 · Desktop session improvements (D079)
- Listen opens the microphone while Whisper prepares. Typed and spoken input can redirect work in the same session.
- PC control can call connected Chrome tools. The installer includes the browser bridge and unpacked extension.
- Added live activity and drawing overlays, smaller window layouts, persistent controls and settings.
- 426 service tests passed, 8 skipped. 53 extension tests, desktop typecheck and Electron smoke passed.
- Packaged Listen click to active state measured 155 ms in an isolated Windows profile. Ctrl+M and Mute verified.
- Checked on Calculator with scripted model actions and a real Windows session. See [capability comparison](skydive-goal.md)
  and [test results](test-plan.md). Live Chrome-to-PC operation using a real provider remains unverified.

## 2026-12-19 · Paste an OpenAI key, use Luna (D078)
- Sidebar: "Use my OpenAI key" -> paste -> Save. The service checks the key with OpenAI, saves it in Credential
  Manager and switches to GPT-6 Luna first (free models as fallback) without a restart. Replace and Remove included.
- Tests +6 (`test_openai_key.py`: saved and never echoed, rejected key, key without Luna, not a key, remove, Luna
  first and uncapped); suite 418 passed, 8 skipped. Desktop typecheck and build pass; three states checked in a
  stubbed render. Not tried with a real key.

## 2026-12-19 · Blender verified; After Effects live scripting (D077)
- Blender rerun: with only a prompt rule the model deleted Camera and Light again; the bridge now refuses deletes
  (needs_user). Final live run: delete refused, the model adapted, Camera and Light kept, sphere at x 3, cone parented
  on the cube, cube z 0 -> 3 over frames 1-40 (checked by script); 23 s, 4 steps, 25,340 tokens. `desktop_plan` takes
  `blender` script steps (the model kept writing them; that run had cost 64 s and 109k tokens before).
- After Effects 2020, new `desktop_ae_script`: direct test 0.6 s per script, errors come back with line numbers.
  Live, Gemini Flash-Lite: "5 s 1920x1080 'Title Card', navy solid, RAVEN centred in white, fading in and scaling 80->100%
  over 1 s": done, checked by script (one comp, text at 960,540, opacity 0->100, scale 80->100 between 0 and 1 s);
  68 s, 18 steps, 122,245 tokens, mostly retries (divide by zero when centring new text, guessed item indexes, and
  `mainSource` wrongly refused). Fixed the refusal and added hints; not rerun.
- Left open in After Effects: an unsaved project with the test comps ('Raven test', 'Title Card').
- Tests +20 (`test_ae_live.py`); suite 412 passed, 8 skipped.

## 2026-12-19 · Blender through its Python, watched live (D076)
- New `desktop_blender` tool: a bpy script runs inside the Blender Raven opened (`desktop_launch Blender` now starts
  blender.exe with Raven's bridge); the user sees each change happen and each script is one Ctrl+Z.
- Sandbox checked in headless Blender 5.2: 4 allowed scripts ran (UV sphere, material, bmesh cone, keyframes);
  14 escape attempts were refused (os, open, eval, getattr, dunders, format strings, save, render to disk, filepath,
  texts, handlers, utils, image load, driver expressions).
- Live, Gemini Flash-Lite: "red UV sphere 3 m right of the cube, a cone on top, cube rising 3 m over frames 1-40":
  done in 29 s, 6 steps, 35,460 tokens (the GUI attempt: 186 s, 165k tokens, not done). Checked by script: sphere at
  x 3 with material Red, cone at z 3, cube z 1.0 / 2.44 / 4.0 at frames 1 / 20 / 40. Problems: the script also deleted
  the default Camera and Light (not asked), and the model called the animation confirmed although its three checks
  failed (Blender 5 actions have no `.fcurves`). The tool description now forbids unrequested deletes and explains how
  to check animation; not yet re-run.
- Installer: `build-service.ps1` now ships `blender_bridge.py` as a file (Blender loads it from disk); not rebuilt.
- Tests +3 (`test_blender_bridge.py`); suite 392 passed, 8 skipped.

## 2026-12-19 · First canvas app: Blender 5.2
- Live, Gemini rotation, model-driven:
  | Task | Result |
  |---|---|
  | Open Blender, dismiss the splash, describe the viewport | done: launched, splash dismissed with a coordinate click, read Cube, Camera, Light and the title (3 steps, 20 s, 12,553 tokens) |
  | Select the cube, G Z 2 Enter, Add > Mesh > UV Sphere | half: the cube moved to Z = 2 m (checked in the Properties panel), **no sphere**, yet the model said both were done (21 steps, 78 s, 113,140 tokens) |
  | Add > Mesh > UV Sphere, confirm in the Outliner (x2) | not done, reported honestly after the prompt fix (25 steps, ~125,000 tokens each) |
- Fixed: (1) the model may only report results it can see in the newest frames and must name the evidence; after
  this it reported failure instead of inventing success. (2) `desktop_plan` now takes click, double_click,
  right_click, drag, scroll and hover steps with x and y; the model kept writing them and every such plan was rejected.
  (3) Aiming: on a saved Blender frame Gemini Flash-Lite pointed at the Add menu within 1 px on the 1568 px still,
  but up to 72 px off on the 960 px frames Raven had been sending (video frames are coarser still). Each call now
  carries the video plus the newest frame at full size.
- Not yet rerun after fix 3: the user was at the PC, and live runs move the real pointer.

## 2026-12-19 · Skydive vision: Raven sees the app window; UI redesign
- Raven now works the way Skydive does: after every step of a desktop task the model gets a picture of the one window
  Raven operates (JPEG, at most 1568 px; only the newest frame stays in the chat), not just the control list (D075).
  This replaces the "screenshots never leave the PC" rule for PC control; `RAVEN_SCREEN_VISION=0` turns it off.
  New `desktop_mouse` tool: click, double click, right click, drag, scroll, hover at 0-1000 window coordinates; a point
  inside a send/delete/pay control is refused. Windows 11 apps that PrintWindow draws partly black are read from the
  screen instead.
- Live, Gemini rotation provider, Notepad: asked to drag-select the line and read the status bar, the model answered
  "23 of 23 characters" and named the highlighted line, text that exists only in the picture (7.7 s, 18,643 tokens).
- Correction the same day: a still per step is not Skydive's live video. Raven now records the driven window (4 fps, six seconds in memory) and sends four frames over the last two seconds with each call. Live: 4 distinct frames over 1.8 s while typing; the model gave the order the words appeared. Same day: Gemini now receives the last three seconds as an MP4 (about 0.1 s to encode, 787 prompt tokens for a test clip) instead of stills; live in the agent loop, 5,520 tokens for a 2.9 s task. The key has no Live API models (all 404), so a realtime stream waits on access.
- UI: warm graphite with one orange accent (Raven's pointer colour), no message bubbles, a one-line status bar, composer
  with its actions inside, a step log for live runs, an empty state with three example requests. Desktop typecheck and
  build pass; checked in a stubbed browser render, not yet in the installed app.
- Tests: +3 (`test_screen_vision.py`); suite 388 passed, 8 skipped (run with `RAVEN_MODEL_ROTATION=` unset: the user's
  rotation variable makes `test_experiential_is_the_default_provider` fail on this PC).
- Not done: a live run in a canvas app (After Effects, Blender), scripting paths for Blender, the S12 planner, the
  installer rebuild. The model has only been tried on Notepad.

## 2026-12-17 · Skydive S10: Raven opens apps
- PC control can open any installed app by name (`desktop_launch`, a plan step, or focusing an app that is not open),
  except shells, settings, security and password tools and other agents (D074). Live: Calculator (12 x 7 = 84
  confirmed), Paint and Chrome opened from requests. Suite 385 passed, 8 skipped. Installer rebuilt and installed; the installed app opened Paint from "Open Paint." in 5 s.
- Still true: Raven cannot operate Chrome in PC control, and one request cannot mix browser and desktop steps (S11).

## 2026-12-17 · Windows installer
- `scripts\package.ps1` builds `apps\desktop\release\Raven-Setup-0.1.0.exe` (259 MB): the service frozen with
  PyInstaller plus the Electron app, NSIS per-user install, Raven-arrow icon (D073). The app starts its bundled
  service and stops it on quit; the renderer retries status while the service starts.
- Checked: the frozen service alone (health, status ready with the stored key, migrations); the unpacked app
  (service up in 1.5 s, UI "Ready" with the user's chats, a read-only PC-control task over UI Automation completed in
  8 s, pointer handed back, quitting stopped the service).
- Installed (silent `/S`, 32 s) to `%LOCALAPPDATA%\Programs\Raven`: shortcuts and the Apps entry "Raven 0.1.0"
  present. Launched from the Start menu shortcut through Explorer: service from the install folder in 1.5 s, provider
  "rotation" (the user's environment applies), UI Ready. A typing task (new Notepad tab, one line) completed and read
  back intact; the pointer was Raven's while it ran and the user's after. A first attempt paused at once with "you
  took control" (physical input at the PC during the first model call), as designed.

## 2026-12-17 · Skydive S9: takeover cursor and app motion
- While Raven drives the PC, the pointer becomes Raven's orange arrow with a halo and a "Raven is driving · Esc Esc to
  stop" tag; moving the mouse, Esc Esc or the task ending gives the user's pointer back (D072). The app shows the
  same state in orange and gains short entry, press and live-state motion. Suite 377 passed, 8 skipped; live
  cursor and halo checked. Pending: a real task with the user. Details in `docs/skydive-goal.md`.

## 2026-12-17 · Skydive S8: finished S3 (tokens per step)
- Measured on a live model-driven Notepad task: change summaries alone saved no tokens per step (older full lists
  were already stubbed). Controls now reach the model as one line each (D071): 13% fewer tokens per action step,
  full list 2.8x smaller. Suite 375 passed, 8 skipped. S3 marked done. Details in `docs/skydive-goal.md`.

## 2026-12-17 · Skydive S7: model rotation
- `RAVEN_MODEL_ROTATION` spreads model calls over Gemini, DeepSeek and Luna (and Sol first, when configured), moving
  to the next model before any one reaches 10 requests a minute (D070). One task can switch models mid-way.
- Live: 25 requests in 53 s with no rate limit; a Notepad task finished across all three models. Suite 374 passed,
  8 skipped. Switched on in the user's environment (User variable `RAVEN_MODEL_ROTATION` = Gemini, DeepSeek,
  Luna); takes effect when the service restarts. Details in `docs/skydive-goal.md`.

## 2026-12-17 · Skydive S6: streaming voice
- Raven listens on the microphone (Listen button), transcribes locally while the user speaks, starts the task on a
  stable partial, holds it when the user speaks again, and takes "no, the other one" as a correction or "stop" as
  a stop (D069).
- Live with synthetic speech fed in real time: tasks started 1.7-2.25 s before the sentence ended; a spoken correction
  replaced the typed text without the wrong words ever being typed. Suite 365 passed, 8 skipped; desktop smoke passed.
- Next: the user's real-microphone check, then S7. Details in `docs/skydive-goal.md`.

## 2026-12-17 · Skydive S5 done: result check, key guard, vision fallback
- `desktop_check_text` confirms a value on the PC and returns only true or false; risky key presses (send, delete,
  confirm) are left to the user; apps with few accessible controls get a local-vision fallback that returns roles,
  cleaned labels and positions only (D068).
- Live in Calculator: Gemini confirmed 84 before answering (5 calls, 9.9 s); vision-only clicks typed 90; Ctrl+Enter,
  Delete and the backspace key were held. Suite 356 passed, 8 skipped. Details in `docs/skydive-goal.md`.

## 2026-12-17 · Skydive S5: any app through accessibility
- Raven operates any desktop app except a blocklist (shells, system and security settings, browsers, password managers,
  other AI agents), including Store apps. Interface labels pass a content filter; risky buttons are `needs_user` (D067).
- Live: Gemini operated Calculator (12 x 7, display verified locally as 84). Suite 350 passed, 8 skipped.
- Not built: vision fallback for apps without accessible controls (privacy design needed).

## 2026-12-17 · Skydive S4 done: 3x target met
- Plans start by focusing the app by name; plans of up to 12 steps; Windows 11 menu items are chosen with the
  accessibility Invoke action because WinUI menus ignore synthetic clicks (D066).
- Live on Gemini 3.1 Flash-Lite: short task 8 to 2 model calls (4x), menu task 13 to 2 (6.5x), 56.3 s to 7.7 s.
  Suite 348 passed, 8 skipped.

## 2026-12-17 · Skydive S4: multi-step plans
- New `desktop_plan` tool: up to 8 steps in one model call, checked one by one, pause-aware, one change summary (D065).
  A failed step also stops the rest of a reply's tool calls; `label:<label>` targets; Raven waits for UI events to settle.
- Live on Gemini 3.1 Flash-Lite: 8 model calls to 4 and 16,873 to 8,046 input tokens on a short Notepad task.
  Suite 343 passed, 8 skipped. Details in `docs/skydive-goal.md`.

## 2026-12-17 · Skydive S3: change summaries after actions
- After an action, Raven sends only the controls that were added, changed or removed, with stable IDs (D064).
  Live in Notepad: about 15x less text per action. Suite 338 passed, 8 skipped. Details in `docs/skydive-goal.md`.

## 2026-12-17 · Skydive mode: teach overlay and takeover (S1, S2)
- New goal: Raven works like OpenAI's Skydive, with local perception and API models reasoning over text. Goal, milestones
  and the running work log are in `docs/skydive-goal.md` (read it first).
- `desktop_show` circles a control on screen with a note, without clicking; Raven's own clicks flash a ring (D062).
- The user's own mouse movement or key press pauses a desktop task; Escape twice stops it (D063).
- Suite: 337 passed, 8 skipped. Live checks: overlay never takes focus and passes clicks through; Raven's injected
  input never triggers takeover. Pending: the user's live run (see the goal file).

## 2026-12-14 · Expression finishing and colour grading (side session)
- **Expression finishing (D060):**
  - Raven writes shake, flash, beat pulse, pop text and motion blur as After Effects expressions.
  - An "Edit controls" null with sliders drives them; values are verified after reopening.
  - Live T-EDIT-08 passed (artifact d_ac7caea1479c75b4).
- **Colour grading (D061):**
  - `desktop_ae_color` measures shots locally and sends the model numbers only.
  - Each shot gets Levels (Individual Controls) plus Vibrance; one Look adjustment layer adds contrast, Vibrance, warmth and a vignette.
  - After render, a before/after `grade_check` runs.
  - Native tests confirm the Levels formula and the look's direction.
- **Fixes from the live runs:**
  - After Effects foreground fallback (AttachThreadInput).
  - The final answer can no longer claim an edit when no assembly succeeded.
  - A requested runtime ("30-second piece") is enforced, with precise frame hints.
  - Long intervals get a coarse keyframe scan.
- **Live run on real raw footage (T-GRADE-05):**
  - Grading works.
  - Shot selection without pictures does not: Gemini cut one opening stretch and mislabelled it.
- **Shot picking fixed (later 2026-12-14):**
  - The whole-clip `desktop_ae_color` overview splits the footage into 40 scenes, each with content cues (sky, red, green, skin, flat frame).
  - Optional on-device shot descriptions come from local vision on a loopback Ollama at 11435 (OLLAMA_MODELS=E:\.ollama, RAVEN_DESKTOP_VISION_MODEL=qwen3.5:9b-q4_K_M).
  - New checks reject scene seconds typed as frames, cuts on take edges, and cuts into slate scenes; each error gives the exact frames to use instead.
  - Gentler balance suggestions.
  - A minimize-and-restore fallback brings After Effects to the front.
  - Final live render d_4a0ddc312f22b3dd matches the brief.
  - Still open: after a successful assembly the model may wander the After Effects menus.
- **Superseded next step:** give the model per-shot cues it can choose from without pictures (dominant colour, people/sky ratio, motion), or run the local vision model on shot keyframes, before trusting described-scene requests on long raw footage. Cap the balance strength so black and gamma don't sit at their limits.
- Suite: 329 passed, 8 skipped. Native grade, expression and editorial tests pass.

## ▶ Resume here (updated 2026-12-08)

**Where things stand**
- The Chrome demos milestone (M5b) is built and reviewed, and its final fix pass is done.
  - Plan: `docs/superpowers/plans/2026-12-05-chrome-demos.md`
  - Spec: `docs/superpowers/specs/2026-12-05-chrome-demos-design.md`
  - Ledger: `.superpowers/sdd/2026-12-05-chrome-demos/progress.md`
- Live Gmail run (T-WEB-M1) passed. Both gaps it found are fixed and checked live (see the 2026-12-06 entries below).
- Raven runs on Gemini 3.1 Flash-Lite in the regular profile.
- The built-in Gameplay Editing skill and native assembly action are packaged. **The Murkoff Experiment** is a five-minute, 14-cut Outlast Trials project with verified timing, an opening title and three scene-change dips.
- Raven re-edited the Outlast Trials footage in After Effects. **Trial of the Accused** is a 41-second editable sequence assembled through native keyboard and mouse controls. Gemini reasoned from local visual descriptions. The pictures stayed on the device.
- Tests: service 294 passed with two opt-in After Effects regressions skipped. Desktop build and typecheck passed. The wheel contains the gameplay editor and skill. Extension 53 last verified in the checkout handover pass.

**Open items**
1. **Office phase built, verified and loaded.** Raven created and revised live Word and Excel samples. Microsoft Office verified the output and Excel interactivity. The regular Raven service and desktop restarted with the Office build on 6 December.
2. **BookMyShow live run (T-WEB-M2): automatic payment lock verified.** Raven advanced the INOX Korum demo from its known seat-layout URL to the payment screen with approvals and the required user handover. The service locked on card, net banking and UPI and made zero browser actions afterward. City and showtime discovery remain separate gaps.
3. **Gmail Deny works, confirmed by the user.** The user asked to move on without another retest.
4. **User housekeeping:** delete the stray draft "Raven card check" in Gmail Drafts. The sent copy in the inbox can be deleted too.
5. **Consider an approval-card UX change.** Approve and Deny are easy to mix up. Options: a clearer layout, or a second confirmation for Send-type approvals.
6. **After Effects creation, local AEP import, timing and easing are verified in the regular Raven profile.** The current chat contains the polished **Orbital Study** v3 and its earlier versions.
7. **Native replicas and instruction edits (2026-12-08):** built and verified; see the 2026-12-08 entry. Replica fidelity gaps are listed there.
8. **M5 voice (resumed 2026-12-08):** results are recorded (D051–D053). STT name hints are built and measured. Still open: the service voice pipeline (item 4), the user-run microphone and "." key spikes, and O03. After that come M6 and M7.

**How to restart**
- Service and desktop:

  ```powershell
  $env:RAVEN_PROVIDER="gemini"
  $env:RAVEN_GEMINI_MODEL="gemini-3.1-flash-lite"
  powershell -ExecutionPolicy Bypass -File E:\Raven\scripts\dev.ps1
  ```
- After any extension rebuild, the user reloads the Raven extension in `chrome://extensions`.
- Standing rules (no git, free models only, approval for commits, payment hard stop) are in `session-context.md` §2.

---

## 2026-12-08: Native reference replicas and instruction-driven edits (side session)

**What changed**
- **Reference replicas through Raven (D054, D055).** The new `motion_reference_draft` tool turns the on-device analysis into editable sections. It covers OCR'd text with typing or word reveals, gradient fields, shapes, and labeled placeholders for raster shots. Gemini then fixes the sections, builds, compares and corrects. Only bounded text reaches the model.
- **Instruction edits (D056–D059).**
  - Effects: true speed ramps through linear Time Remap, point-of-interest zooms, music bed with beat snapping, text overlays, and the title card.
  - The user's own timestamps and order are parsed by `edit_brief`. A plan that moves them is rejected with `brief_not_honored`.
  - The editorial tools are offered whenever footage is attached, no longer gated on vision.
  - ExtendScript's chained-ternary bug is avoided in both JSX templates.
- **Fix:** a `DesktopError` raised by After Effects during a project build used to fail the whole task with a 500. It now returns a retryable `native_edit_interrupted` tool error (regression test added).

**How it was checked**
- Service: 318 passed, 5 skipped. The native After Effects tests for projects, editorial and instruction edits pass with `RAVEN_TEST_AFTER_EFFECTS=1`.
- Synthetic instruction-edit evidence is in `services/agent/tests/evidence/instruction-edit-synthetic/`.
- Live Juice replica (chat `c_581387c1bd1bd91c`):
  - v1 from Gemini's own plan was nearly black.
  - v2 with the draft tool (`d_f829cafa94f9bafe`) matches backgrounds, timing and the first headlines. Mean difference was 2–12 at 10 of 15 sample times.
  - Raven retyped the headline to v2, and v1 stayed byte-identical.
  - Evidence and known gaps are in `services/agent/tests/evidence/reference-replica-native/`.
- Live instruction edit (T-EDIT-04): passed with a fix. In chat `c_ae2253b7767e1ed6`, Raven turned a plain-English request about the SYNTHETIC rounds into **Round Two Edit** (`d_fc248de2b4bb2cd5`, 315 frames). It has clip 2 at 1–5 s with a 0.5× ramp over 2–3 s, a dip, clip 3 at 0–4 s with a 1.5× centre zoom at 2 s, a dip, clip 2 at 6–7.5 s, the title "Round Two" and clip 1 as the music bed. All cuts were user-locked, so beat sync moved no seams. Pixel checks of the render against the source matched within 3 px under the ramp, with the zoom peak at 246 px against 247 expected and a black dip. Results are in `tests/evidence/instruction-edit-synthetic/live-T-EDIT-04-checks.json`. The run first repeated an invalid plan 40 times, because `bad_editorial_plan` did not name the field: the model had put shot length in `duration_frames`, the transition length. The error now names the field path and the field description says what it is. A regression test was added. Gemini also returned 503, 429 and malformed-call errors, and needed 26 resumes.

**Next**
- Replica fidelity: keep short OCR lines like "The slop is!" and the wordmark text, and stop hand-added sections from rendering black. Raster shots still need user art.

## 2026-12-08: resumed M5 voice: results recorded, name hints for speech-to-text

- Recorded the synthetic wake-word and speech-to-text evaluations as D051 and D052, with T-WAKE-01 and T-STT-01 rows in the results log. O04 is resolved provisionally by Vosk with decoys at 0.7 until real microphone data exists. O05 is resolved by local faster-whisper, as the user decided.
- Added `voice/stt.py`. It collects names from the chat's documents and passes them to faster-whisper as an initial prompt, always with in-memory samples (D053). Seven unit tests (T-STT-02) failed before the module existed and now pass.
- On the 16 synthetic commands with 16 chat names, the prompt cut word error from 8.4 % to 3.1 % and fixed every name (11/14 to 14/14). No hint names were inserted, and decoding speed was unchanged. Hotwords were second best at 6.2 %. Report: `tests/evidence/voice-eval-stt-hints.json`.
- Service suite: 303 passed, 3 skipped (the opt-in native After Effects checks). Extension and desktop code did not change.
- Added a Voice section to `known-limitations.md`. Everything here is synthetic. The service was stopped and was not restarted. The new module is not wired into a task path yet.
- **Next:** M5 item 4, the service voice pipeline: capture, wake, record, `Transcriber` with the active chat's hints, cleanup, and act/dictate/rewrite. The user still needs to run `spike-voice.ps1` and `spike-period-key.ps1` (T-WAKE-02, T-KEY-01, O03).

## 2026-12-06: exact reference replica in After Effects

- Created a separate 1920 × 1080 project from the supplied local reference. The picture is organized into nine editable sections with timeline markers. The original stereo soundtrack is linked as a separate audio layer. The master holds the final source frame long enough to play the full audio tail.
- The distributed MP4 has the same SHA-256 as the input and passed a complete decode. Raven reopened the AEP, verified all 1,178 source picture frames and eight native proof points, and tested both the frame-offset and audio-level expressions before restoring their defaults. Both files are in the regular Raven chat **Reference Replica - After Effects**. The portable ZIP includes the linked picture and audio.

## 2026-12-06: reference-inspired KITE motion graphic

- Reviewed twelve sampled frames of the local reference on Raven’s loopback vision service. Gemini selected original copy from a short description of the reference’s design. The new artwork uses cream typography, coral and violet geometry, a control-panel vignette and an original paper-kite emblem.
- Built four native 1080p compositions and the master sequence in After Effects through Raven. Added editable expressions for timing, reveal offsets, float and elastic settling, linked to a single control layer. The first build caught a mismatched Rotation property name before rendering. Corrected it to After Effects' native match name and restarted the build.
- Inspected proof frames and adjusted the kite framing so the tails clear the opening rule and stay inside the control-panel preview. The final native project reopened with 59 working editable expressions. Changing Tempo moved the opening text 18 pixels at the same frame and the control was restored to 100. The 16-second MP4 decoded end to end at 1920 × 1080, 30 fps and 480 frames. Registered and verified both files in the regular Raven chat **KITE - Motion Identities**. The source video, proof frames, and render stayed local.

## 2026-12-06: live Outlast Trials edit with the new Raven build

- Started the live test from the regular Raven profile. The ten authorized NVIDIA recordings will stay local. The new five-minute edit is a separate project, with Gemini directing the cuts and After Effects assembling and rendering them through Raven.
- Verified the regular service and Electron desktop are running the rebuilt feature on Gemini 3.1 Flash-Lite. Verified the ten-clip attachment and the exact local Qwen vision weights on the dedicated loopback server. Corrected its startup model directory before any visual review.
- Raven revisited three source clips in the After Effects viewer, covering the opening, courtroom and extraction. Nine fresh observations stayed local until they were reduced to bounded text. Submitted those notes and the earlier wide review to the normal desktop task `task_962c87b3652578d8`. Gemini is choosing the cuts and transitions for **The Trials Fight Back**.
- The first task repeatedly confused whole seconds with the frame timebase. Cancelled that trial and verified a six-second real-footage compatibility probe through Raven’s native launcher. Gemini reordered the reviewed ranges with fixed lengths. Raven then validated the new 14-shot plan at exactly 18,000 frames and submitted it through regular desktop task `task_8aaaa4db92cd454d`.
- Verified the actual native render input at 1920 × 1080, 60 fps and 18,000 frames. It includes an eased zoom and two cross dissolves. The first requested dissolve became a dip because the incoming shot lacked preroll. The proposed J-cut became a straight cut for the same source-handle reason. The render is in progress.
- Moved six earlier Outlast render files to the Windows Recycle Bin at the user's request. This covers both Pure Chaos exports, both copies of The Murkoff Experiment export, and the short compatibility probe's video files. The recordings, AEPs, logs, and current render inputs were preserved.
- Windows reported an After Effects crash during the native lossless render. Raven had already saved the full editable project. Recovery is using that saved timeline for a fresh export.
- Reopened the recovered AEP. The live project exposed a verifier bug where a footage item could be read as the composition after bin reordering. Raven now locates the uniquely named composition by type and title. The corrected check verified all 18,000 frames, 14 source ranges, native keyframes, and audio routing. Opened the verified AEP as a source in Adobe Media Encoder.
- The Media Encoder recovery stopped before it finalized its MP4. The verified AEP remains in the Raven gameplay chat. The next user request moved to a separate motion-graphics project.

## 2026-12-06: frame-based footage transitions

- Added a frame-based compiler with handle validation, source-time mapping, constant retiming, and a native After Effects render and reopen check. Former whole-second cut and dip requests still conform to the new timeline.
- The first local synthetic montage saved and reopened all seven transition types beyond the straight cut. It rendered exactly 160 frames. Early synthetic low-complexity H.264 fixtures did not import in After Effects 17.5, so the native test uses supported ProRes footage with PCM audio.
- The packaged Transition Recipes skill records genre guidance, editable controls, timing, source handles and alternatives. Recipes awaiting native verification are guidance for manual use.
- Ran four labeled synthetic projects through the normal Raven desktop task routes. The creator fixture uses a J-cut, gameplay highlights use an eased zoom and dip, the cinematic fixture records the missing-handle fallback and an L-cut, and the gameplay montage uses subsecond shots, a dissolve, rotation, whip and zoom. A fifth run used live Gemini with the same pre-reviewed montage selects. Raven used the editor’s native picker to run its fixed packaged template, then reopened the AEP and verified native keyframes before saving both artifacts.
- Verified full picture and audio decode, exact frame counts, representative seams, masked edges and both split-audio overlaps. The linear and eased zoom comparison preserved matching endpoints and showed different intermediate motion. The earlier NVIDIA recording also opened and rendered through native After Effects in a 24-frame local compatibility check.
- Reviewed 108 active source, test and tooling files with call-site searches, Python syntax inspection and strict TypeScript unused checks. Replaced the previous keystroke assembler with the shared native runner, removed the unreachable legacy FFmpeg authoring path and combined duplicate Bézier handle code. Existing rendered MP4 artifacts remain readable, covered by a regression test. Generated caches, snapshots and user media were kept.
- The regular Raven services were stopped at the start of verification. Automatic approval review rejected the grouped command to start Raven and the dedicated local vision service. Live Gemini verification used an isolated profile and the same desktop task and artifact routes.
- Final checks passed with 299 service tests, including native After Effects, and all 53 extension tests. Desktop and extension builds and strict TypeScript unused checks passed. The built wheel includes the native template and skill. The installed local speech model correctly identified speech timing on a labeled synthetic clip. Raven returned timing and uncertainty without the spoken words.

## 2026-12-06: five-minute gameplay edit and built-in editorial controls

- Added a gameplay editing skill and a desktop assembly action that uses attached footage and native After Effects timeline controls. Gemini plans from the on-device descriptions. The assembly supports straight cuts, short dips through black, an editable opening title and small scale accents.
- Raven reviewed all ten recordings locally and Gemini proposed a five-minute timeline. Native opacity fades and text creation worked on a synthetic composition. Started the full-length gameplay pass as a separate project.
- The first save briefly took focus after cut four. Raven now waits for the native save to return focus and resumed the existing project at cut five. A regression test verifies the footage attachment, PC-mode tool, and editable artifact in the chat. Service checks passed with 294 tests and two opt-in tests skipped. Desktop typecheck and build also passed.
- Independent inspection of After Effects' native XML copy found correct composition duration but exposed a bad layer selection at the overlay stage. The three text layers were behind footage, and the last two footage trims were affected. Raven keeps that project as an intermediate draft, keeps text selected while switching to the timeline, and moves each text layer above the picture before trimming. Gemini re-ordered the showcase to build toward extraction and replaced the long evaluation holds. Raven is rebuilding the corrected cut as v2.
- The final **The Murkoff Experiment** project contains 14 independently verified picture cuts and one animated opening title. Raven removed the repeated source range and retained the opening title after the chapter-caption trial. The XML check compared source IDs, source offsets and timeline boundaries. Its measured composition time is 299.995 seconds at the recording's native timebase, which is 5:00 at nominal 60 fps. Windows OCR saw the title in the actual viewer. The project, plan and native verification are in `tests/evidence/outlast-trials-after-effects/`.
- Raven selected the verified composition in Adobe Media Encoder and exported `outlast-the-murkoff-experiment.mp4`. The 1920 × 1080 H.264 export runs 299.983 seconds, one frame below exactly 5:00 at 60 fps. The 48 kHz stereo AAC track carries the source audio. Both streams decoded end to end. Pixel checks verified all three dips and matched the two intended scale accents against their source frames. All ten originals matched their registration metadata.
- Registered the AEP and verified MP4 preview in the existing Raven gameplay chat. The regular service validated both files. The new assembly action is in the rebuilt package. The automatic approval review blocked stopping the current service process, so activation in the regular profile awaits a restart.

## 2026-12-06: After Effects picture edit through Windows controls

- The user specified Adobe After Effects for the re-edit. The active Raven run targets After Effects and keeps the original recordings and prior exports intact.
- Added in-memory window capture and a dedicated loopback-only visual observer with Ollama cloud features disabled. The observer runs separately from Gemini, which receives bounded text descriptions and panel coordinates. Raw screenshots and footage are absent from Gemini requests.
- Added editor pane targeting and native After Effects launch, Import File and Go To Time controls. The gameplay task `task_74601af47097f380` found After Effects, listed the ten previously attached sources and loaded Story Editing, Cutting Rhythm and Shot Matching. Project output is reserved for a new AEP in `tests/evidence/outlast-trials-after-effects/`.
- The first gameplay run stalled at the After Effects Home panel and was paused. The native launcher now dismisses that specific panel and focuses the editor. The fallback window picker recognizes After Effects' owned file dialog.
- Verified the corrected native import, timeline and scope controls on a synthetic test pattern. Raven imported it using After Effects' file picker, created the composition, trimmed source 2–8 seconds, moved it to timeline zero, and saved a temporary native AEP. The viewer's frame counter showed source 2 seconds at timeline zero. Lumetri Scopes displayed the RGB traces for that frame.
- Started a new live gameplay task `task_d84cedd8f8cb68f0` in a clean After Effects project with the verified controls. Gemini is reasoning and the local visual observer stays on loopback.
- Raven imported `clip_01`, used After Effects' New Comp from Selection shortcut and confirmed a native composition. The local observer identified the viewer, timeline and open Lumetri Scopes, then captured six gameplay positions by seeking in the editor from 0 to 25 seconds. Gemini received the timecodes and descriptions.
- The second run's Save As dialog opened and accepted the local path, but Windows UI Automation returned a COM error when inspecting a dialog button. Raven recovered using the same After Effects dialog, verified the typed destination, and saved `outlast-story-cut.aep`. The COM error is now handled by desktop control. The follow-up task `task_b6615f890e91b203` continued in that project with the genuine observations from the first clip.
- Gemini chose source 0–8 and 18–25 seconds of `clip_01`. Raven used native timeline shortcuts to duplicate, trim and move the ranges into a 15-second opening, then saved the AEP. Private reinspection found the splice at 8 seconds, the game image in the viewer and the signal trace in Lumetri Scopes. The first cut and Raven's decisions are in `tests/evidence/outlast-trials-after-effects/`.
- Raven made a separate native Save As copy for the longer edit and is reviewing the attached sources in the After Effects viewer. The service suite passed 293 tests with two opt-in After Effects tests skipped. The two new regressions verify loopback-only image handling and native timecode validation.
- The wide review completed for all ten clips using native Go To Time and private viewer captures. The local model initially returned the wrong number of descriptions for some clips. Raven constrained the response to the exact frame count and completed the missing previews on retry. The longer edit uses these observations and a second look at the proposed source ranges.
- Gemini selected the adjacent courtroom and extraction captures for a more coherent cut. Raven reviewed the selected ranges more closely and saved **Trial of the Accused** in `outlast-story-edit.aep`. The native timeline runs 41 seconds. It uses clip 05 at 276–285, clip 06 at 67–74, and clip 07 at 56–75 and 84–90 seconds. The respective timeline starts are 0, 9, 16 and 35 seconds.
- Raven verified the native save, observed the editor timeline and saw the trial-evaluation ending in the viewer. All ten original sources matched their registration metadata. Exact source ranges and local inspection are in `raven-story-edit-evidence.json` beside the project. The 15-second opening cut remains separately available.
- Raven inspected the four cuts in the viewer and Lumetri Scopes. Gemini chose a +0.15-stop Exposure adjustment for the second shot. Raven entered it in the native Effect Controls panel after Windows OCR located the numeric field in the foreground app. Local OCR confirmed it changed from 0.00 to 0.15. After Effects saved the graded AEP and remains open on the project. The editable picture cut carries the original linked audio. Sound design and publication are later steps.

## 2026-12-06: Raven PC control and editing skills

- The user rejected the gameplay edit and corrected Raven's architecture. Use the Gemini API for reasoning and perform desktop tasks by controlling the installed application. Keep local footage, screenshots, and file contents out of model requests.
- Added PC control mode in the desktop, Windows window and UI Automation observations, and foreground-checked mouse and keyboard input. This mode offers desktop input and read-only editing guides. Removed the footage-to-Gemini review and backend picture-edit tools from the agent loop. Existing exports remain accessible.
- Registered Story Editing, Cutting Rhythm and Shot Matching as local Raven skills. They cover selects, story continuity, playback and trim, per-shot color and scopes. Pinned MIT sources and licenses are recorded in the skills notice.
- The first live Gemini exercise selected the synthetic Notepad file and saved via keyboard, but Windows repeated the final letters during a batched Unicode injection. Added paced character input and a follow-up verification run.
- In task `task_32d99448fba423d6`, Gemini used Raven to enumerate, focus and click in Notepad, type the expected phrase, verify a local text match and press Ctrl+S. The disposable saved file matched exactly. This verified the actual Windows input path with zero browser actions.
- In read-only task `task_63369d56d1c7ffca`, Gemini loaded all three new skills and inspected After Effects 2020 through PC control. Windows exposed the application menus. The observation did not expose the viewer, timeline or scopes. Raven made no changes to the project or the gameplay footage.
- Restarted the regular Electron desktop and verified **PC control** is selected and Gemini 3.1 Flash-Lite is ready. The existing Browser and files mode remains available for the earlier workflows. Service tests finished with 291 passed and two optional After Effects tests skipped. Desktop typecheck and build passed.

## 2026-12-06: editing The Outlast Trials footage through Raven

- The user selected ten NVIDIA recordings totaling about 35 minutes. Build a footage bin, timestamped visual review through Gemini, and an edit-decision tool with color grading and source audio.
- Raven will decide the picks, cut order and grade and render the picture edit as a local MP4. Sound design is a later pass.
- Added a chat-scoped footage folder picker, timestamped wide and close visual reviews, and a picture-edit renderer that stores Raven's source ranges, cut rationale and grade with the MP4. It carries source audio through the cut and encodes it once at export.
- Desktop typecheck and build passed. The standard service suite passed 287 tests with two native After Effects checks skipped. The synthetic footage regression tested timestamped review, an out-of-order two-cut render and source integrity.
- The regular Gemini 3.1 Flash-Lite service and desktop restarted. The desktop attached all ten clips and started live task `task_ecf9a6e5558160f3`. Raven successfully listed the attached footage.
- Three live Gemini vision reviews covered all ten clips. Raven rejected the first edit plan because a timestamp fell beyond its source. Gemini retried, and Raven rendered **The Outlast Trials: Pure Chaos** v1 from nine segments in 217 seconds of program time.
- Gemini had mixed minutes-and-seconds notation with elapsed seconds. The new frame labels show decimal source seconds and the reviewer receives each source's duration. Tested the new labels against a source timecode test pattern. The follow-up pass will close-review the opening, ending and questionable ranges and save a new version of Raven's draft.
- Both opt-in native After Effects checks passed after restarting After Effects from a closed state. They had timed out opening projects with Orbital Study already open.
- Follow-up desktop task `task_53de6fea0680a985` loaded v1 and started close reviews. All 289 service tests passed with native After Effects checks enabled. The footage test also verified chat-scoped attachment, immutable v1 storage, and rejection of stale or cross-chat revision attempts.
- Gemini close-reviewed clip 04 at 0–40 seconds and clip 07 at 80–111 seconds. A combined close-review request was rejected, and Raven retried each clip separately. It tightened the opening to 18.5–37.1 seconds of clip 04 and the ending to 99.2–110.4 seconds of clip 07. The center seven ranges stayed the same. The two changes removed 32.2 seconds from the first cut.
- Raven saved **The Outlast Trials: Pure Chaos** v2 under the same artifact. The nine-segment export is 184.80 seconds of H.264 video at 1920 × 1080 and nominal 60 fps, with 48 kHz stereo AAC from the source audio. The overall grade uses gamma 1.10, contrast 1.05, saturation 1.05 and brightness +0.02. Sound design and publishing are pending by request.
- Opened v2 from Raven in Media Player and verified playback. The final video and audio decoded end to end. Both file hashes match the Raven version records, and all ten originals match their registered size and modification time. The exact source ranges, grade, formats and verification details are saved in `tests/evidence/outlast-trials-2026-12-06/pure-chaos-v2-cut-plan.json`.

## 2026-12-06: polishing Orbital Study v2

- The v2 render holds the orbit alone until about 1.8 seconds, with the caption following near 3 seconds. Keep the seven-second duration and bring the headline and caption in earlier.
- Raven's timing edits preserve existing easing. Add a bounded native easing edit for individual transform segments, then use Gemini and the three installed editing skills to create v3 and compare the renders.
- Verified that the headline and caption both have native Position, Scale and Opacity keys. The native regression now retimes a project and verifies changed Bezier influences across all three properties. The editing skill describes the new segment control.
- Gemini 3.1 Flash-Lite loaded Motion Design, After Effects Motion and Render QC in the regular desktop (`task_0d7a3c15abc5815e`). Raven read v2, applied one native edit and rendered **Orbital Study** v3.
- The headline reveal starts at 1.20 s in v3, down from 1.80 s. The caption starts at 2.05 s, down from 3.00 s. The headline Position and Opacity Bezier influences changed from 52% out and 52% in to 28% out and 72% in. The caption Opacity influences changed to 32% out and 65% in. The other seven layers and the seven-second duration were preserved.
- Both MP4s contain 168 H.264 frames at 960 × 540 and 24 fps. At 1.50 s the v3 title is visible. At 2.50 s v3 has revealed the caption. The end cards match. Reopened v3 in After Effects and verified both v2 hashes against the earlier evidence. The AEP, MP4, comparison video and frame sheet are in `tests/evidence/orbital-study-polish-2026-12-06/`.
- All 288 service tests passed with the native regressions enabled. Raven remains open on v3 with Gemini.

## 2026-12-06: installing GitHub editing skills in Raven

- Selected Motion Design and After Effects Motion from LobzyJay, and Render QC from zaddy99999. Verified that both source repositories use the MIT license.
- Connect the skills to Raven's After Effects workflow using the installed native editing and rendering tools. Verify that Gemini can load the skills in the regular desktop.
- Installed the three Raven editions and their pinned upstream references and licenses. The package build includes all three guides. The runtime tool reads only registered Raven guides.
- Restarted the regular service on Gemini 3.1 Flash-Lite. The desktop task `task_a6655d4f6db88bde` loaded all three skills and confirmed that the saved AEP and MP4 hashes for **Orbital Study** v2 match. The task made zero browser steps and produced no artifact changes.
- All 286 service tests passed, including the native After Effects checks.

## 2026-12-06: adding local After Effects project imports

- Add a desktop file picker that registers a local AEP as a separate artifact. Inspect the saved compositions and layer timing in After Effects, then edit and render a managed copy through Raven.
- Use the exported **Orbit in Motion** v2 AEP to test the import and revision in the regular Gemini profile.
- The native regression imported the exported AEP, changed its text and transform timing, and rendered another version. After Effects quantizes subframe key times, so the native check compares times within that precision. The desktop picker passes the selected file to the authenticated local import route.
- Imported the exported **Orbit in Motion** v2 AEP through the regular Raven desktop picker as v1 of a separate artifact. Gemini 3.1 Flash-Lite read the native project inventory and renamed the composition **Orbital Study**, changed the headline, retimed the headline and caption, and extended the composition from six to seven seconds (`task_f08cd80d15684813`).
- Raven saved the edited AEP and MP4 as v2 of the imported artifact. Verified the edited native key times, 168 rendered frames at 24 fps, revised title in the render, and the nine-layer project reopened in After Effects from Raven. The selected source AEP, imported v1 and original Raven project hash all match. The original render also matches its saved hash.
- The regular desktop is open on **Orbital Study** v2. All 280 service tests passed with native After Effects enabled. Desktop typecheck and build passed. Evidence is in `tests/evidence/motion-import-2026-12-06/`.

## 2026-12-06: adding After Effects revisions and switching to Gemini

- Add a revision tool for composition titles, layer text and keyframe timing. Edit a private copy of the saved AEP and publish the new project and render together as the next version.
- The live target is version 1 of **Signal in Motion** in the regular Raven profile. The first preflight found no stored Gemini credential. Work continued on the native After Effects tests while the user stored the key.
- The user stored the Gemini credential. A live probe passed on Gemini 3.1 Flash-Lite. A second probe reproduced a Gemini 400 when Raven sent a tool result without the original continuation signature. Added signature handling through the adapter and checkpoint state.
- The native After Effects regression created an AEP and then edited a copy through Raven. Both versions reopened with their original hashes, and the revised duration, headline and keyframes were saved and rendered.
- Switched the regular service and Windows user configuration to Gemini 3.1 Flash-Lite. The live tool round trip passed after the continuation fix. All 275 service tests passed, including the native revision test.
- In the regular Raven desktop, Gemini read **Signal in Motion** v1 and rendered **Orbit in Motion** v2 in the same artifact (`task_448854bc8a1b268c`). The revised project has a six-second timeline, the headline **ORBIT IN MOTION**, and later headline and caption keyframes. The other six authored layers match v1.
- Verified that both v1 file hashes match the earlier evidence. Reopened v2 from Raven in After Effects and checked the delayed title and new end card in the 144-frame MP4. Evidence is in `tests/evidence/motion-raven-2026-12-06/`.

## 2026-12-06: integrating After Effects into Raven

- Add a chat tool that accepts composition settings, editable text and shape layers, and transform keyframes. The service will pass those values to a bundled ExtendScript and publish the native project and rendered video together in Raven's artifact panel.
- Verify validation, task checkpoints and file integrity before running a live request through Raven and inspecting the rendered frames.
- Wired the desktop panel and native renderer into Raven. Focused tests cover checkpointing and rejection of invalid scene data. The desktop build succeeded. The first live desktop request stopped at the model's output limit before a tool call, so the next run will use a larger model output budget.
- The larger-budget run reached After Effects but exposed a mismatch in how After Effects 2020 counts scale components for easing. Fixed the script to use the native scale value's dimension count. The native regression then passed with position, scale, opacity and rotation keyframes.
- The isolated Raven desktop then completed **Signal in Motion** through Experiential using `deepseek-v4.1-flash` (`task_4b3d6ed2849c5eec`). Raven saved an editable eight-layer project and a 960 × 540, 24 fps, five-second MP4. Browser steps were zero. Visual and desktop checks are in progress.
- The regular Raven service applied migration 0005 and reconnected to Chrome. The normal-profile desktop request completed with After Effects closed at the start (`task_8f3cc7e12d42f82a`). The model retried its scene after keyframes at the composition end were rejected. Raven then launched After Effects, saved the AEP, rendered the MP4 and recorded zero browser steps. The desktop smoke wait elapsed during the task, and reopening the chat confirmed completion and both available files.
- Allowed keyframes at the exact composition end and included that case in the native regression. Added one larger-budget retry when Experiential truncates a tool response. All 269 service tests passed with native After Effects enabled. Desktop typecheck and build passed.
- Verified 120 H.264 frames at 960 × 540 and 24 fps, inspected the movement and end card, and opened both files from the artifact panel. After Effects showed eight editable text/shape layers plus the background. Media Player loaded the five-second MP4. The updated regular desktop is open on the chat. Evidence is in `tests/evidence/motion-raven-2026-12-06/`.

## 2026-12-06: started the After Effects phase

- The Windows registry and Start menu resolve After Effects 2020, version 17.5. The After Effects 2023 folder exists, but no launcher was found there or in the Start menu.
- `AfterFX.exe -r` did not dispatch the probe in the tested session. After Effects ran the same ExtendScript through its Scripts menu. Then `AfterFX.com -r` created a fresh editable `.aep` from a blank After Effects session and saved a test composition with two position keyframes.
- The default `aerender.exe` launch lost its connection. `aerender.exe -reuse` exported the same project using the open After Effects instance. The output contained 25 frames at 640 × 360 and 24 fps. Three sampled frames placed the square at x=117, 337 and 539. Evidence is in `tests/evidence/after-effects-2026-12-06/`.
- The compatibility test ran directly against After Effects. The Raven tool and a live test through Raven are pending.

## 2026-12-06: the user confirmed Gmail Deny

The user confirmed Gmail Deny works and asked to move on. The next feature phase is After Effects motion graphics.

## 2026-12-06: verified the live BookMyShow payment lock

- Verified that the connected Raven service started after the payment-policy update. In the new chat **INOX Korum live payment lock**, Raven selected I23 and I24 for the 7:20 p.m. INOX Korum show and requested approval at the displayed ₹1,220 seat subtotal (`task_71cb27c67b1aeffc`).
- After approval, Raven opened checkout and handed over the cinema's terms. It resumed on the optional food-and-drinks screen and obtained separate approval for Skip. No extras were added.
- The approved Skip led directly to the payment-method view. Raven detected debit/credit card, net banking and UPI and automatically entered **Reached payment page — over to you**. Checkpoint 33 recorded `payment_locked=true`, with zero browser actions after detection. The user then stopped the parked task. No payment was attempted.

## 2026-12-06: restarted Raven and resumed the BookMyShow demo

- The old Raven service and desktop were stopped at startup. Installed the locked dependencies, started the service and desktop, and verified the Office database migration, live model, and connected Chrome extension on port 47821.
- On the first rerun Raven selected I23, then stopped before the second seat or checkout. The demo prompt had added a precondition to verify both seats before any selection (`task_2c55c28b5adf5e9a`). The retry selects only the two requested seats and requires both to be confirmed before requesting checkout approval.
- The retry (`task_a58ddd50c42e802b`) selected I23/I24, requested approval at the displayed ₹1,220 and clicked the approved checkout entry once. Raven focused Chrome and paused for the cinema's terms. No payment was triggered.
- On Resume, BookMyShow was back at the seat map. Raven reopened the accessibility picker, reselected the exact pair and requested a fresh approval at the same amount.
- After the new approval and terms handover, Raven resumed on the optional food-and-drinks page and asked before clicking Skip. The task had added no extras.
- The user approved Skip. Raven clicked it once, observed the order-summary route and entered the `contact` handover. The user handles the contact form in Chrome and resumes the same Raven task.
- After the user submitted contact details and resumed, Raven observed buttons for UPI, debit/credit card and net banking on the same order-summary route. The model stopped immediately. The only action after the contact handover was a read-only observation. No further approval, checkout click or payment action was needed.
- The browser signal was false on the payment-method view because those controls were not headings or Pay-with-amount buttons. The service now requires two distinct known payment method controls on BookMyShow's order-summary route before treating it as payment. This distinguishes the payment-method view from the contact form at the same URL.
- Replayed the recorded live observation against the fix. It matched card, net banking and UPI. The service regression verified that the lock blocks a subsequent click. All 262 service tests passed. Restarted the service to load the guard and left the completed booking tab untouched. The guard was verified by replay, with no additional live checkout.

## 2026-12-06: started the Office phase

- Reuse the existing typed data, source checks, chat preview and immutable versions for both Office formats. Word gets a clearer table layout. Excel gets editable typed cells, native filterable tables, subtotals that respond to filters, and an optional native chart per table.
- Use Python's XlsxWriter in Raven's standalone service. Build formulas from the typed table definition and write user or source text as literal cells.
- Verify the renderers and versioning first, then create and revise both formats through Raven and open the output in Microsoft Office.
- The Office renderer tests reproduced the missing workbook tool and plain Word table styling before implementation. The 26 focused document and database tests now pass. The desktop panel distinguishes Word and Excel and opens the hash-verified file through the existing artifact IPC.
- Live Experiential tasks through Raven created **Operations Project Brief** v1 as a DOCX and **Regional Spending Tracker** v1 as an XLSX in an isolated service data directory. Revisions and Microsoft Office checks are in progress.
- Both live chats saved v2 through `edit_table`, and Raven's desktop panel showed each revision with the correct Office open action. Word verified the one-page brief, the status edit and the ₹307,000 total. Excel verified the chart and version totals (₹140,000 and ₹145,000). Filtering to East gave ₹42,500 in v1, and an in-memory v2 edit recalculated the full total to ₹145,500. Excel closed without saving that test edit.
- Full service suite passed (257 tests). Desktop typecheck, build and both panel checks passed. Samples and panel captures are in `tests/evidence/office-2026-12-06/`. Live requests used the free Experiential model in an isolated Raven instance. The regular service and app still run their earlier builds.

## 2026-12-06: paused BookMyShow until after Office

The user paused the BookMyShow demo and moved the Office phase ahead of the remaining checkout and payment verification.

## 2026-12-06: started the live BookMyShow run (T-WEB-M2)

- The running Raven service passed its health check. The Chrome extension was connected and the Experiential provider was ready.
- In the Raven desktop chat `T-WEB-M2: BookMyShow live demo`, a read-only task opened the live BookMyShow homepage. Its checkpoint recorded one successful navigation and no clicks or form actions. Raven read the open region picker, search control and sign-in control using `deepseek-v4.1-flash`. The site grant was already active.
- The user selected the previous Mumbai demo: *Avengers: Doomsday*, English 2D, 17 December, two adjacent recliners. The run uses a 6–10 p.m. IST start window. The seat picker, booking approval, user sign-in if prompted and payment hard stop are pending. Preflight task: `task_ad5da613861fede0`.
- The offline booking fixture also passed on rerun (`uv run pytest -q tests/test_booking_flow.py`, 1 passed).
- The live booking task `task_4830fd1d3da867de` opened the correct 17 December Mumbai showtimes page and expanded its listing. The model then returned an empty response at its output limit (`finish_reason=length`). Raven paused with a resumable checkpoint. No seats were selected.
- Resuming that task reached the same model output limit after re-observing the showtimes. A narrower availability check started with the 8:25 p.m. Cinepolis Nexus Seawoods show (task `task_55976e3dd67e614b`).
- The narrower task finished on `gpt-6-luna`. Chrome opened the showtimes URL, but Raven's observation contained navigation and footer controls without the showtime. A subsequent movie page still showed the region picker. The next check explicitly sets Mumbai on the homepage before reopening showtimes.
- Raven could fill the city search but could not click the Mumbai result through its DOM tools. Direct Chrome inspection showed the city rendered as a container with image and text, and a browser click on its label selected Mumbai. The 17 December showtimes were then visible in Chrome, including Cinepolis Nexus Seawoods at 8:25 p.m. This city selection was assisted.
- After setting Mumbai, Raven's new tab still loaded an empty cinema grid (task `task_5dc466f2aa62615c`). Direct Chrome inspection confirmed the empty grid in that exact tab and the populated grid in the comparison tab. An in-place reload populated showtimes in Raven's tab even though its reported viewport stayed at 0×0. The viewport alone does not explain the empty listing.
- Raven's same-URL navigation and re-observation still returned an empty grid (task `task_2e7c8fd0533da038`). Assisted Chrome navigation reached the public seat layout for Cinepolis Nexus Seawoods, 8:25 p.m., and showed the accessible seat picker plus a ₹3,120 recliner category marked Almost Full. An adjacent pair and checkout are still unverified.
- From the verified public seat-layout URL, Raven independently opened the accessibility picker and selected the recliner category and row L. It found only L1 free at ₹3,120, with L2–L14 booked (task `task_71ee1b76d55fa4dc`). No individual seat was clicked.
- The assisted comparison covered all six evening shows on the English MS Infinity Vision 2D listing. INOX Korum (7:20 p.m.) showed recliners sold out. PVR Dynamix (8:30 p.m.) showed loungers and standard categories. PVR ICON Phoenix Palladium offered only Prime Rows in the available-seat picker at 7:30 p.m. and showed Royal and Executive categories at 6:30 p.m. and 9:55 p.m. No adjacent pair was verified in a category labelled recliner. Checkout remains pending.
- A read-only fallback check found enabled Classic Rows seat controls I23 and I24 at ₹610 each for INOX Korum, 7:20 p.m. (`task_cf97af07beffedaa`). Changing the seat class or date needs the user's choice before the checkout demo continues.
- The user approved using the standard pair I23 and I24 as test input. Raven started the seat-selection and checkout run (`task_f84cf39a6d24db7e`) with a separate approval required before Proceed and a hard stop at payment.
- Raven selected I23 and I24 at ₹610 each. The live accessibility tree showed both seats selected and a `Pay ₹1220` button in the `Proceed to pay for selected seats` region. The `button:pay` signal locked the task while the URL was still the seat layout. Raven had made no approval request or Pay click. This is an early payment stop; the actual gateway remains unverified.
- The extension now identifies the seat-map checkout control using the BookMyShow seat-layout route and the labelled selection group. It continues to require approval for that click and detect independent payment signals. T-WEB-47 reproduced the early stop, then passed with the fix. The extension build, all 52 tests and typecheck passed. A Chrome extension reload and live checkout rerun are pending.
- After the user reloaded the extension, Raven reselected the exact seats and displayed a checkout approval for the seat-map control `Pay ₹ 1220`. The service recorded an approval wait rather than a payment lock. The card showed the movie, venue, time, seat numbers, total, quantity, category and row. The checkout control was untouched at the wait (`task_8fd8ce816db47934`).
- The user selected Deny. The checkpoint recorded the denial for that exact checkout control, with zero approved controls and only a read-only observation after the decision. The task completed on the seat map. There was no checkout click, sign-in or payment.
- The user requested a separate approval-path rerun. Raven reselected I23 and I24 and again paused before the ₹1,220 checkout control (`task_dda2377491114da7`).
- The user approved. The first approved target was the duplicate seat-map button behind the accessibility dialog, and the extension blocked it as obscured. Raven asked again for the button inside the dialog, the user approved that target, and Raven clicked it once.
- BookMyShow opened the cinema's Terms & Conditions with Cancel and Accept, still on the seat-layout URL. Raven's `button:pay` signal misclassified the remaining background Pay button and locked the task. A separate read-only Chrome check confirmed the terms screen. The tab was handed over for the user's terms decision. No payment screen or payment action was observed.
- The user confirmed accepting the terms and returned control, but Chrome still displayed the same active dialog. The confirmed acceptance was completed in Chrome. BookMyShow advanced to its optional food-and-drinks step and showed the unchanged ₹1,220 ticket subtotal. No extras were added. The checkout is waiting for approval to click Skip.
- The user approved Skip. Chrome moved to the `order-summary` route, titled Payments & Order Summary, and displayed Contact Details with email and mobile fields and a disabled Submit. The seats, final total and payment methods were not visible on that screen. Chrome was handed over for the user to complete the contact form if they choose. No personal values were collected by Raven or entered by the assistant.
- The user reported submitting the contact details and returned control. Chrome still showed the populated Contact Details form with Submit enabled, no visible validation error and no payment methods. Only the fields' filled and validity states were checked. No values were read or logged. The browser is waiting for approval to retry this submission.
- The user asked for Raven to own the rest of the workflow. The assisted run stopped. In the updated app, the cinema terms and Contact Details are explicit handovers in Raven. Resume re-observes the same tab and waits again if the user step is still visible. Contact field values are omitted. The BookMyShow recipe now identifies the active seat-picker checkout button and the optional food step.
- T-WEB-48 and T-WEB-49 failed on the old behavior and passed with the fix. The full suites passed (255 service, 53 extension), and the extension and desktop typechecks passed. The currently running service and Chrome extension still need to load the updates. Live Raven checkout to payment remains unverified.
- The next Raven-only run used the reloaded extension and the existing service process, whose start time predates the handover fix. Raven selected the exact I23/I24 pair and paused before the checkout button inside the accessibility seat picker at ₹1,220 (`task_f4188910006272c7`). This run does not verify the new service-side Resume check.
- After the first approval, the original checkout button had detached and Raven made no click. A row-select response and then a scroll response each timed out at 40 seconds. Raven re-observed the page, reselected I23/I24 and requested approval for the replacement ₹1,220 checkout button.
- The user approved the replacement. Raven clicked it once and entered a `terms` handover on the seat-layout URL. The background Pay button no longer stopped the task as payment. Raven focused the tab and waited for the user's terms decision and Resume.
- Resume was pressed while the cinema's terms were still open. Raven re-observed the same tab and verified the terms were still present. The older service acknowledged the handover anyway, and the model ended the task without clicking Accept or making any further browser action. The contact step and payment gateway were not reached in the Raven-only run. Port 47821 was still owned by PID 7040, started before the Resume fix.

---

## 2026-12-06: fixed the two gaps from the live Gmail run

**1. The approval card now shows the recipients and subject.**
- **Cause:** Gmail's full-screen compose keeps To/Cc/Bcc and Subject in a form, while Send sits outside it. `approval_fields` only read Send's own container.
- **Fix:**
  - When the target is at the top level, the fields of the page's form and dialog containers are included too.
  - On mail.google.com the recipient addresses are read from the compose form's label, where the chips appear as text.
  - Search boxes are never shown.
- **Tests:** two new tests, built from the real observation shape, failed before the fix and pass after. Service suite: 253 passed.
- **Live check:** the card showed the recipients, the subject "Raven card check" and the body.

**2. The desktop app now picks up tasks it didn't start.**
- **Fix:** every 3 s it refreshes the chat list, and in the open chat it picks up a task that started, paused or finished elsewhere.
- **Checks:** `npm run typecheck` is clean and the app is rebuilt.
- **Live check:** the user confirmed that the new chat and its waiting approval appeared without a reload.

**Also found in the live check:**
- **The user pressed Approve by mistake instead of Deny.** The service log shows an approve decision, so the test email went to the user's own inbox. Raven clicked Send once.
- **Raven then reopened the compose link** to "verify", which left a duplicate draft in Drafts. The Gmail recipe now says: after Send, never reopen the compose link; check `#sent` with `gmail_read` instead.
- **Approve and Deny are easy to mix up.** Approve is the highlighted left button. It is worth considering a clearer layout or a confirmation step before a Send-type approval.

**Next:** the live BookMyShow run (T-WEB-M2).

---

## 2026-12-06: live Gmail run (T-WEB-M1) passed

The user reloaded the extension. The service ran with `deepseek-v4.1-flash` (fallback `gpt-6-luna`), and the extension connected.

**1. Find and summarise.** The request was: unread email from the last 7 days.
- Raven searched `is:unread newer_than:7d` and read the list with `gmail_read`.
- It summarised 53 emails with sender, subject and date.
- It made one click, Gmail's next-page button. It opened, sent and changed nothing.
- Receipt and bank-alert emails did not lock the tab, which confirms the Gmail text-signal rule.

**2. Write an email.** The request was: a test email to the user's own address.
- Raven opened a prefilled compose window and called `request_approval`. The task waited.
- The user approved in the desktop app. Send was clicked once, and the email arrived in the inbox.

**Gaps found, not yet fixed:**
1. **Tasks started outside the app don't appear.** The desktop app refreshes its chat list only at startup or when a task it started finishes, and it follows a task only when that chat is opened.
   - Here the tasks were started through the API, so the waiting approval appeared only after a Ctrl+R reload.
   - Voice or notch-started tasks will hit the same problem.
   - Fix: poll the chat list and the active tasks.
2. **The approval card lacks the recipients and subject.** It lists the message body, but not To or Subject, because Gmail's recipient chips and subject box don't come through as string fields. They appear only in the model's own summary.

**Next:** the live BookMyShow run (T-WEB-M2).
---

## 2026-12-05: Chrome demos (M5b) built and reviewed; awaiting live runs

All 10 build tasks are done. Each one was reviewed on its own, and then all of the work was reviewed together.

**What the final review found (all fixed, each with a test):**
- **The serious one:** on large pages, Raven could have clicked Send, Book or Pay without approval. It happened when the button was an element the model hadn't been shown yet.
  - Fix: Raven now refuses to click anything it hasn't been shown.
  - The extension also refuses Send, Book or Pay clicks unless the service has marked them approved.
- **Approvals were not tied to what was approved.** An approval now belongs to one button in one place (the Gmail view, the form or the dialog). It is cancelled if anything changes after you approve it.
- **The approval card showed only the model's summary.** It now shows the button and the form's real text, and Raven's tab comes to the front.
- **The payment detector missed pages the spec covers.** It now matches the spec: a plain "Pay" button, or a UPI/card heading next to an amount, counts. On Gmail, words inside emails are ignored, so a receipt doesn't lock the tab.
- **The paused booking now shows its summary.** At the payment page it shows the movie, seats and price.
- **The "grant this site" message** no longer tells you to resume a task that has already finished.
- **An approval could be reused after a crash** that happened in the middle of an approved click. That is fixed.

**Checks:**

| Check | Result |
|---|---|
| Agent service tests | 251 passed |
| Extension tests | 51 passed |
| Desktop typecheck | clean |
| Extension typecheck | clean |
| Offline smoke script | passed |

**Not yet verified:** nothing has run live yet.

**Next:** the user rebuilds and reloads the extension, then the live runs with the user present:
1. Gmail: find, summarise, and reply with approval;
2. BookMyShow up to the payment page.
---

## 2026-12-05: M5b (Chrome demos) built, awaiting live runs and your extension reload

Tasks 1-10 of the Chrome demos plan are built: approval gate, payment lock, handover, site recipes, Gmail reader, grant button, desktop Approve/Deny and a fixture end-to-end booking flow. D043-D047 and the T-WEB rows are in the docs.

**Checked:** pytest 238 passed, extension 46 passed, desktop typecheck clean, offline smoke passed. The booking flow on Raven's own fixtures stops at the payment lock with no action after it.
**Not checked:** live Gmail and BookMyShow (Task 11, with you). The popup grant button, `focus_tab` and the live approval round trip have no automated test.
**Needs you:** reload the extension at `chrome://extensions` (new host permission and background code), then we run Task 11 together.

---

## 2026-12-05: Chrome demos implementation log

- Task 1 policy helpers: done, 13 tests passing
- Task 2 approval gate / payment lock / handover: done, 6 tests
- Task 3 runner wait state + approval endpoint: done, 6 tests
- Task 4 site recipes: done, 3 tests
- Task 5 extension payment/handover signals + submit flag: done, 4 tests
- Task 6 extractor fixes (overlay dialogs, late-click retry): done, 38 tests
- Task 7 Gmail reader: done, 6 extension + 3 service tests
- Task 8 permissions / grant button / focus_tab: done, 1 service test (234 service, 44 extension); popup and focus_tab have no automated test; user must reload the extension
- Task 9 desktop approval UI: done, typecheck clean; banner checked in a stubbed-renderer harness (screenshot tests/evidence/task9-approval-banner.jpg), not against a live service
- Task 10 fixture end-to-end flow + docs: done, 1 service test (T-WEB-27, 238 service) and 2 extension fixture-generator tests (46 extension); desktop typecheck clean; offline smoke passed; D043-D047 written; the e2e follows spec 3.5 (user finishes sign-in), not the brief's Verify approval; no live runs yet
- Final review fix pass (F1-F6): gate fails closed on unknown ids, expand_region merged, extension refuses unapproved commit clicks (`approved` flag), approval bound to URL/Gmail thread/container and invalidated by any other change, approval card shows target and form fields, tab focused for approvals, pay-button and UPI-heading signals, payment wait carries the approved summary, site_not_granted text fixed; T-WEB-31..43; D043/D044 amended; user must reload the extension

---

## 2026-12-05: Chrome demos implementation plan written

The user approved the spec. The plan is at `docs/superpowers/plans/2026-12-05-chrome-demos.md` and has 11 tasks:

| Task | What it does |
|---|---|
| 1 | Policy helpers |
| 2 | Agent approval gate, payment lock and handover (`TaskWaiting`) |
| 3 | Runner wait state and `POST /tasks/{id}/approval` |
| 4 | Site recipes |
| 5 | Extension payment and handover signals, plus the contract |
| 6 | Extractor fixes |
| 7 | Gmail reader |
| 8 | Permissions, the "Grant this site" button and `focus_tab` |
| 9 | Desktop Approve and Deny buttons |
| 10 | Fixture end-to-end flow and docs |
| 11 | Live runs with the user |

The plan was self-reviewed:
- every part of the spec maps to a task;
- the Task 2 tests were rewritten to use shared helpers;
- the Review Focus section has 5 entries, each with its test placed in the task that owns the code.

**Status:** waiting for the user to choose an execution method.

---

## 2026-12-05: Chrome demos spec written

Section 2 (flow, failures, testing) was approved.

The spec is at `docs/superpowers/specs/2026-12-05-chrome-demos-design.md` and was self-reviewed:
- no placeholders;
- the commit-word list uses word boundaries, so "PayPal" doesn't trigger it;
- a gated "Proceed" on BookMyShow is intended.

**Status:** waiting for the user to review the spec. After approval, an implementation plan follows.

---

## 2026-12-05: Chrome design, section 1 approved

The user approved the components:
1. site recipes;
2. a Gmail reader;
3. an approval step (`request_approval`, plus a policy that blocks commit-type clicks);
4. a payment hard stop, enforced in code;
5. a handover for CAPTCHAs, sign-ins and one-time codes;
6. extractor fixes;
7. permissions.

**Next:** present section 2, the end-to-end flow, failure handling and testing.

---

## 2026-12-05: booking site is BookMyShow; read-only probe

The user chose **BookMyShow** (`in.bookmyshow.com`) for the booking demo.

**The probe.** This was a read-only check in Claude's built-in browser:
- signed out;
- Mumbai, *Avengers: Doomsday*, 17 Dec, English 2D;
- it stopped before choosing any seat.

**Findings:**

| Step | Result |
|---|---|
| Home, movie page, "Book tickets", format chooser, showtimes | All are ordinary page elements, roughly 600–1100 nodes each, and readable by Raven. |
| Format chooser | Opens as a pop-up without `role=dialog`. Raven's extractor must not depend on that attribute to find it. |
| "Book tickets" button | Has no name of its own; its text sits in a child element. Raven must label it from that inner text. |
| Showtime button | The first click didn't register while the page was still loading. A click at the same spot worked once the page settled, so Raven needs to retry or wait for the page to settle. |
| Seat-layout page | Address: `/movies/<city>/seat-layout/<event>/<venue>/<session>/<date>`. Loads **without signing in**. |
| Seat map | **Drawn on a canvas (Konva.js).** Individual seats are not page elements, so Raven's DOM approach cannot see them. |
| **"Open accessibility seat selection"** | A pop-up made of ordinary page elements: a quantity dropdown, a category and price dropdown (e.g. "RECLINER - ₹600.00"), a row dropdown, and one button per seat ("Select seat 07 in row C"). **Raven's existing `select_option` and `click_element` tools can drive the whole seat choice.** |
| Not checked | Choosing seats, "Proceed", the sign-in step and the payment page. Sign-in by one-time code is expected before payment, and that is handed to the user. These get checked live with the user present. |

**Effect on the design:**
- A BookMyShow site recipe tells the model to use the accessibility seat selector and never the canvas.
- The payment stop must also trigger on BookMyShow's payment page.
- The sign-in step by one-time code is a handover to the user.

The probe code was throwaway; nothing was kept.

---

## 2026-12-05: Gmail approach decided: hybrid

The user chose the **hybrid** approach. Raven drives the real Gmail page in Chrome and adds a small set of Gmail-specific tools:

| Tool | How it works |
|---|---|
| search | opens Gmail's `#search/<query>` address |
| read the inbox list | a Gmail-specific reader returns sender, subject, date and snippet |
| read a thread | the same reader returns the full message bodies |
| write | opens Gmail's compose window (`?view=cm&to=&su=&body=`) already filled in, then waits for the user to approve before clicking Send |

The Gmail API was rejected: it needs a Google Cloud app and isn't Chrome automation.

The minimal approval step and the payment-page hard stop are shared with form filling and booking.

**Next:** choose a booking site for the demo.

---

## 2026-12-05: Chrome demos chosen first; gap analysis

The user chose to build the Chrome demos first. The demo date is not set yet.

**What already works for this:**
- 8 browser tools in `agent.py`;
- Raven acts only in tabs it opened. These tabs share the user's Chrome sign-ins, so Gmail is reachable;
- values in sensitive fields (passwords, one-time codes, `cc-*` card fields) are never extracted;
- a `waiting_for_user` task state, from M4;
- the popup can grant all-sites access.

**What is missing for the demos:**
1. **Gmail access.** The default host permissions don't include `mail.google.com`.
2. **Gmail's page is huge.** It overflows the 120-element observation cap, and generic extraction is noisy there.
3. **No approval step.** Raven needs one before sending an email or submitting a booking. Approvals were planned for M6; a minimal version is now needed earlier.
4. **No payment-page detector.** Raven needs a hard stop at the payment page. The current safety relies only on the prompt rule and on hiding sensitive values.
5. **CAPTCHAs and logins** on booking sites must be handed to the user. Raven never solves them.
6. **Free-tier limit of 10 requests a minute.** Gmail and booking tasks take many steps, which makes them slow.

**Status:** these gaps are being turned into proposed approaches for the user. No code has changed.

---

## 2026-12-05: scope change, new demo priorities

**The user's new demo priorities.** These are now the top priority. No existing feature is dropped.

1. **Chrome automation:**
   - analyse Gmail;
   - write emails;
   - find any email;
   - fill forms;
   - research anything;
   - book tickets, stopping at the payment gateway.
2. **Office:** handle Word and Excel to a professional standard. Turn raw data into interactive Excel workbooks of the kind companies pay for.
3. **Video:** edit in After Effects, Premiere Pro or DaVinci Resolve, and create a complete motion graphic from scratch.

**What is installed on this machine (checked 2026-12-05):**

| Software | Status |
|---|---|
| Microsoft Word | installed (Office16, Click-to-Run) |
| Microsoft Excel | installed (Office16, Click-to-Run) |
| After Effects 2020 | installed |
| After Effects 2023 | installed |
| Adobe Media Encoder 2020 | installed |
| ffmpeg 9.0.1 | installed |
| Premiere Pro | **not installed** |
| DaVinci Resolve | **not installed** |

So After Effects is the only video target we can actually demonstrate.

**Where things stand:**
- M1–M4 are done.
- M5 (voice) is in progress. Its remaining steps are in `session-context.md` §6.

**Status:** a design discussion is under way with the user to fit the three new areas into the milestone plan. No code has changed yet.

**Next:** agree the roadmap, then write the design spec.
