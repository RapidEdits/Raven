# Raven Skydive mode: goal and work log

**Every agent working on this: read this file first, re-read the Goal before each step, and add a log entry when you finish a step.**
If a step does not move Raven toward the Goal, do not do it.

## Goal

Raven works on Windows the way OpenAI's Skydive works on macOS: you talk (or type), and Raven operates your desktop
apps live while you watch. It can teach you by pointing on screen instead of clicking. You can take over or stop it at
any moment. Sending and deleting still wait for your approval.

**Raven's version of this, decided by the user on 2026-12-17:** the screen is seen *locally*: Windows accessibility
controls, Windows OCR, and the local vision model. Only text (the request plus short screen-change summaries) goes to
API models (Gemini, GPT-6 Luna, DeepSeek; GPT-6 Sol when credits exist). Screenshots never leave the PC.

**Changed by the user on 2026-12-19 (D075):** "make Raven exactly like Skydive". The model now watches the one
window Raven drives: Gemini gets the last three seconds as video plus the newest frame at full size; other models get
still frames. Never the whole desktop; `RAVEN_SCREEN_VISION=0` turns it off. Blender's 3D work goes through its own
Python (D076).

**Changed by the user on 2026-12-22 (D083):** the model watches the *whole screen* live, with password managers,
terminals and security windows blacked out. PC control may operate the user's own browser, except passwords, payments,
send and delete. PC tasks stay on free Gemini.

## Non-negotiables

- ~~Pixels, screenshots and document contents stay on the PC~~ superseded by D075 and D083: the whole screen with
  private windows blacked out, newest frames only, frames held in memory and never written to disk.
- Model IDs are configuration, never hardcoded. Free-tier models by default.
- The user's input always wins over Raven's. Approvals for send, delete and payment stay as they are.
- Never present a mock as working. Label simulated or offline output.
- No git (user rule). Keep `progress.md`, `decisions.md`, `test-plan.md` and `known-limitations.md` current.
- Ponytail: the smallest change that fully works. Reuse `desktop.py`, `tasks.py` and the agent loop.

## Milestones (done criteria in brackets)

- [~] **S1 Teach overlay.** *(built 2026-12-17; live app check pending)* A click-through, never-focused overlay on top of all windows. It circles a control and shows
      a note without clicking; it marks each click Raven makes. [the `desktop_show` tool works on a live app; the overlay
      never takes focus and never blocks clicks; unit tests pass]
- [~] **S2 Takeover and stop.** *(built 2026-12-17; live user check pending)* During a desktop task, physical mouse movement or a key press pauses the task. Escape
      pressed twice stops it. Raven's own injected input is ignored. [live check: moving the mouse pauses a running task;
      Esc Esc cancels it; unit tests pass]
- [x] **S3 Event-driven screen state.** *(done 2026-12-17 as S8: one-line control rows, 13% fewer tokens per step on a live model-driven task; WinEvent settle built in S4)* Raven watches UI Automation focus and structure events and sends the model a
      short diff of what changed instead of the full control list. [fewer tokens per step, measured on one live task]
- [x] **S4 Multi-step plans.** *(done 2026-12-17: 4x fewer model calls on a short task, 6.5x on a menu task, live)* One model call returns several actions. Raven runs them, checks each locally, and calls
      the model again only on a mismatch. [model calls per task drop by at least 3x on a measured live task]
- [x] **S5 Any app.** *(done 2026-12-17: any-app control, result check, key guard and vision fallback, all live in Calculator)* Accessibility-based control for any foreground app, with label cleaning; the local vision model
      for apps that expose no controls. [one app outside the current list operated live]
- [~] **S6 Streaming voice.** *(built 2026-12-17; live with synthetic speech, real-microphone check pending)* Partial transcripts start planning early, and "no, the other one" interrupts a running
      task. [live voice task starts before the sentence ends]
- [x] **S7 Model rotation.** *(done 2026-12-17: 25 live requests in 53 s across three models, no 429; Sol tested with a fake only, no credits)* Rotate between free models to stay within 10 requests a minute; use Sol when configured.
- [x] **S8 Finish S3.** *(user's choice 2026-12-17; done the same day)* Measure tokens per step on a live
      model-driven task and cut them. [fewer input tokens per action step than full lists, same task, same model]
- [x] **S10 Launch apps.** *(done 2026-12-17, live: Calculator sum, Paint and Chrome opened from a request)* Open any
      installed app by name, so a request never stalls on "please open it". [three apps opened live by the model]
- [~] **S11 One mode for everything.** Connected Chrome tools in PC tasks and packaged bridge implemented. Installed cross-app live validation pending. Browser steps and desktop steps in one request; Chrome connected in the
      installed app (native host bundled). [a request spanning Chrome and a desktop app, live, installed build]
- [ ] **S12 Planner for long tasks.** A stronger model plans and checks progress; the free model does the steps.
- [~] **S9 Takeover cursor and app motion.** *(built 2026-12-17; live check with a real task and the user pending)*
      While Raven drives, the Windows pointer is Raven's arrow with a halo; the user's first move gives theirs back.
      The desktop app shows the same state and gains purposeful motion. [cursor swaps and restores live; user check]

## Capability comparison · 2026-12-19

Sources checked against the implementation on Windows 11. [OpenAI announcement](https://openai.com/index/meet-skydive/)
and [Skydive help](https://help.openai.com/en/articles/20001745-using-skydive-on-mac-and-windows).

| Skydive workflow | Raven before this pass | Raven now and verification boundary |
|---|---|---|
| Start from a shortcut, type or talk | Electron required a chat before Listen or Send. | Start directly, Ctrl+Alt+R toggles the running window, Ctrl+M toggles capture. Alternate shortcut choices in Settings. A notch at the top of the screen since D084; it cannot be dragged elsewhere. |
| Act during speech and switch input | Local Whisper partials could start work. Cold loading blocked the microphone. A typed task could miss spoken Stop. | Capture overlaps warm-up, speech follows the active chat task, final words replace provisional text. Synthetic speech verified. Whisper works on local English segments. No direct audio-token stream. |
| Watch and work across apps | Windows UI Automation, short window recordings, mouse, typing and plans already existed. Browser tools were exclusive to another mode. | PC tasks can also use the connected extension in Raven-owned Chrome tabs. Launch, keys and verification exercised on Windows Calculator. Mixed Chrome/PC path tested with a scripted provider and fake bridge. Chrome extension loading and permissions require user setup. |
| Guide with notes and drawings | Circles, captions and click marks. | Arrow and box tool with window-relative coordinates. Ask to clear marks or use Clear annotations. The overlay passes clicks through, so dismissal lives in Raven. |
| Monitor and interrupt | Pointer halo and step log. Stop could be offscreen. First Escape could remove the second key's listener. | Click-through activity strip shows planning, actions and plan steps. Pinned actions. Mouse or keyboard pauses PC control, double Escape stops within 600 ms. Explicit resume protects the user's takeover. In-flight app and browser work may finish. |
| Correct or continue | Typed input locked during tasks. PC control discarded earlier turns. | Update while running, or submit a correction with Resume after taking control. PC turns reuse completed PC history from the same chat. Other modes stay out of that context. |
| Preferences and speed | Environment configuration and model key. | SQLite settings for instructions, shortcut, window sharing and deliberate/balanced/fast PC input. Provider throughput still depends on the configured API. No Skydive model-speed or usage plan integration. |
| Privacy and confirmations | D075 sends the driven app window when enabled. Chrome uses structured observations. | Settings can disable shared frames for future starts and resumes. The environment switch remains an upper bound. Browser approval, handover and payment checks still apply. Protected Windows surfaces remain excluded. |

## Work log (newest first)

### 2026-12-22 · Live screen feed, browsers by sight, recovery (D083)
- `screen.py` records the screen for the whole task. Gemini gets the changes since its last look as video plus one
  sharp still, every turn including the first. The app shows the same frames in a live view while Raven drives.
- Each input reports whether the screen visibly changed. Failed inputs return the current state instead of only an
  error. Repeated failures are cut off.
- `desktop_open_url` opens an address in a new tab of the user's browser. Chrome no longer needs the extension for
  PC control.
- Live on the final code: Calculator sum, YouTube search and a screen description all completed (T-LIVE-01). Longer
  tasks are not yet tested, and each step waits 3 to 7 s for the free model.

### 2026-12-20 · Desktop interface (D082)
- Updated the Windows shell, session history, task controls, activity feedback and local Blender results.
  Verified compact and wide layouts in Electron with a copy of the sword session. See T-UI-02.

### 2026-12-20 · T-SWORD-01, general Blender workflow
- Retested the unmodified package with a complex prop. Gemini 3.5 Flash Lite successfully recovered from a blocked
  script and exported the sword from one prompt. Other runs exposed UV and shape validation gaps, a script length
  limit and provider failures. The configured default model was left unchanged.

### 2026-12-20 · Independent Blender asset workflow (D081)
- Added fresh background Blender builds with model-authored geometry and artwork, UVs, PBR baking, automatic
  cleanup, saved project checks, GLB reimport, preview and visual review. The live bridge remains restricted.
- Unattended trials exposed repeated primitive scripts, radius unit confusion and text used as a substitute for
  an illustration. Added radial design guidance, measurement and artwork checks, reusable motifs and retry limits.
- The final packaged Gemini run corrected its own material error and delivered both files from one prompt in 37 s.
  See T-COIN-02 in test-plan.md for the final Windows run and remaining limitations.

### 2026-12-20 · Live model and Blender exercise
- Corrected the direct OpenAI tool payload and returned Blender measurements from multi-step plans.
- Honoured explicit Gemini selection (D080). Verified the packaged app could focus Blender, update an existing
  mesh and report measurements with Gemini 3.1 Flash Lite. See T-COIN-01 for manual guidance and separate export.

### 2026-12-19 · D079 desktop sessions
- Traced cold audio startup, separated capture from decoding, added device failure recovery and obsolete callback checks.
- Added the native activity strip, annotation tools, mixed Chrome and PC dispatch, follow-up context, typed corrections,
  queue cancellation, takeover fixes, responsive controls, preferences and installer bridge. See the comparison above.
- Checks and pending manual validations are in T-SESSION-01 through T-SESSION-06 in test-plan.md.


### 2026-12-19 · Screen video, coordinate actions, UI, Blender scripting (D075, D076)
- Vision: window recording at 4 fps in memory; Gemini gets an MP4 of the last 3 s plus the newest frame at 1568 px.
  Live Gemini sessions are not available on the user's key (404). `desktop_mouse` and x/y steps in `desktop_plan`.
- Blender by sight failed (aim off by tens of pixels on small frames; wrong menus); by script it worked in 29 s.
- Honesty rule: report only what the newest frames show, naming the evidence.
- App redesign (graphite, one orange accent, no bubbles, step log).
- Next: rerun Blender with the new delete rule; After Effects through ExtendScript the same way; S12 planner.

### 2026-12-17 · S10 launch apps
- Why: the user asked the installed app to "open chrome" and Raven could only ask them to do it. PC control could
  operate open windows but never start one, and the Start menu and search are blocked surfaces. Honest gap list given
  to the user: no app launch, browsers blocked in PC control and the native host not bundled, one mode per request,
  text-only perception, a weak planner. The user chose to start with launching.
- New `desktop_launch(app)` and plan step `{"action": "launch"}`; a focus step on an app name that is not open now
  opens it. Raven reads the Start menu's list (`Get-StartApps`, about 1.8 s, cached per task), picks the exact name,
  else the shortest name starting with or containing the words ("chrome" is Google Chrome), and opens it through
  `shell:AppsFolder\<AppID>` (classic and Store apps alike). It waits up to 20 s for the new window (or, for apps
  that reuse one, the app's window in front) and focuses it, returning the full control list.
- Refused by name (`NO_LAUNCH`) and by executable (BLOCKED): shells, settings, security and password tools, other
  agents, Raven. Browsers may be opened; the result says Raven cannot operate them in PC control yet (S11).
- Live, rotation provider, real desktop: "Open Calculator and work out 12 times 7": launched, clicked, 84 confirmed
  on screen, 12.5 s. "Open Paint": 6.2 s. "Open Chrome": opened, 4.7 s, with the honest browser note. Wobble: the model
  sent a plan that launched Calculator again and guessed a button ID before observing; the step failed and it
  re-planned. Test windows were closed afterwards (Chrome left open).
- Tests: +9 (matching, refusals, close matches, focus fallback, plan step), 1 updated; suite 385 passed, 8 skipped.
  Installer rebuilt with the new service.
- Next: S11.

### 2026-12-17 · S9 takeover cursor and app motion
- User's choices: Raven's own cursor plus a halo (not halo only); polish and motion for the app, not a redesign.
- `cursor.py`: the arrow is drawn in code (Pillow, 4x supersampled: orange body, dark edge, light rim so it reads on
  light and dark apps, a small dark "eye"), sized to Windows' pointer size for the DPI. `take()` swaps the normal,
  text, busy, cross, link and background-work pointers (SetSystemCursor); `release()` reloads the user's scheme
  (SPI_SETCURSORS). Restored at service start (`app.py` lifespan, a crash may have left it on), at shutdown and at
  process exit (`atexit`). Thread-safe, idempotent.
- `overlay.py` `driving(on)`: a halo that follows the pointer at about 60 fps: a ring that closes in on the pointer
  in 220 ms (ease-out), a soft expanding pulse every 1.6 s (off when Windows animations are off), and a tag "Raven is
  driving · Esc Esc to stop" that flips side at screen edges. `clear()` hides it for 0.6 s so Raven's own vision
  screenshots never contain it.
- `DesktopSession.watch`: takes the pointer and shows the halo when a desktop task starts watching; the pause (user
  moved or pressed a key), Escape-Escape and end-of-task paths all release both *before* the task reacts.
- App (`App.tsx`, `styles.css`): new messages (yours as you send it, Raven's reply) rise in 280 ms; history does not
  animate. Live steps slide in (stable keys, so only new steps mount). The working card has a live dot and shimmer;
  in PC control it turns orange, says "Raven is driving your PC" and how to take over. Banners and errors ease in;
  buttons scale to 0.97 on press; hover only on real pointers; the Listen button breathes while listening.
  Reduced motion keeps fades and drops movement, pulses and shimmer.
- Checks: tests +2 (arrow image, hand-back order); suite 377 passed, 8 skipped; desktop typecheck and build pass.
  Live on the desktop: the pointer Windows drew was Raven's (108 orange pixels in a 64 px capture) during, and the
  normal one after (0); halo captured locking on, pulsing, following a 40-step glide, and gone after release. A
  crashed check run left no Raven pointer (atexit restored it). App: built renderer with a stubbed service in the
  browser pane: the driving card, streamed steps and the reply's entry shown; history did not animate.
- **Still to check with the user:** a real desktop task in the running app (pointer swaps, moving the mouse gives
  it back and pauses, resume takes it again).

### 2026-12-17 · S8 finish S3 (tokens per step)
- Measured first: the same Notepad task (Ctrl+N, three lines, one tool call per action), Gemini 3.1 Flash-Lite,
  scratch script that logs input tokens per call. Change summaries alone saved **nothing per step**: `compact()`
  already reduces older full lists to a stub, so every call carried exactly one full list either way.
  The cost per step was that one list (about 1,350 tokens of JSON objects with repeated keys) plus the fixed prompt
  and tool schemas (about 1,900).
- Fix (`desktop.py` `_row`): each control is now one line, `"id role: label"` plus `(focused)`, `(needs_user)` or
  `(not clickable)` only when they apply, in full observations and in change summaries. Internal state, IDs, the
  `label:` lookup and the key guard are unchanged; the prompt explains the format.
- Live, input tokens per model call for the same six action steps (type, Enter, type, Enter, type, answer):
  | Screen state sent | Tokens per action step | Full list |
  |---|---|---|
  | Full list after every action | 3,571-3,797 (mean 3,675) | 4,067 chars |
  | Change summaries, JSON objects | 3,477-3,844 (mean 3,675) | 4,067 chars |
  | Change summaries, one-line rows | 3,019-3,366 (mean 3,204) | 1,467 chars |
  13% fewer tokens per step, step for step about 470 fewer; the full list is 2.8x smaller. All three runs finished;
  run 3's text was read back over UI Automation: "s3rows one", "two", "three" on three lines.
- Not S3 but seen: in two runs Gemini pressed Ctrl+N before focusing Notepad (refused, it then focused), so total
  calls varied (9, 13, 15); per-step tokens are the fair comparison. A one-model rotation failed outright on one 429
  and one 503 (members get one attempt; with nothing to rotate to there is no retry); reran after a short wait.
- Tests: `test_skydive.py` +1 (row flags), plan and diff tests updated; suite 375 passed, 8 skipped.
- Next: the remaining fixed cost is the prompt and tool schemas (about 1,900 tokens a call); the user's live checks
  for S1, S2 and S6.

### 2026-12-17 · S7 model rotation
- New `providers/rotation.py`. `RAVEN_MODEL_ROTATION` lists models in order of preference as `provider:model[@rpm]`,
  across providers (Gemini and Experiential). Each request goes to the first model with fewer than `rpm` requests in
  the last 60 s (default `RAVEN_MODEL_RPM`, 10), so Raven moves on *before* the free limit instead of after a 429.
  Empty = the old single-provider behaviour (unchanged).
- Sol: list it first with `@0` (no Raven cap), e.g. `experiential:gpt-6-sol@0, gemini:...`. A 402 (no credits) or
  model-not-granted rests it for 10 minutes and the request goes to the free models.
- A 429 rests that model for `Retry-After` (else 60 s); 5xx or a timeout moves the request on without resting; all
  at cap = wait for the oldest slot, within the request's timeout. Bad requests still end the request.
- Members are one model, one attempt each; a provider with no key is skipped at startup.
- Mixing models in one task: Gemini 3 rejects function calls without a thought signature, and calls made by DeepSeek
  or Luna have none. The Gemini adapter now marks the first call of such a turn with Google's documented placeholder
  (`skip_thought_signature_validator`). Turns Gemini made itself are untouched.
- Live:
  | Run | Rotation | Result |
  |---|---|---|
  | 25 one-word requests back to back | Gemini Flash-Lite, DeepSeek V4.1 Flash, Luna, 10/min each | 53 s (28/min); 10 / 10 / 5; 0 rate limits |
  | Notepad, type two lines + Ctrl+A | DeepSeek, Gemini, Luna at 2/min each (forced switching) | run 1: 6 calls, 2 per model, done; run 2: 9 calls over all three, one 44 s wait when all were at cap, both lines confirmed by `desktop_check_text` and read back over UI Automation |
  Gemini continued DeepSeek's tool calls and Luna continued Gemini's with no error.
- **Open:** in run 1 the first line appeared as "rotation       eee" in an old restored Notepad tab that already held
  garbled test text from before S7 ("Raven aaanning eest"). Run 1's typed arguments were not logged; in run 2 every
  model sent the exact text and it arrived intact. Cause unknown (Notepad autocorrect on restored tabs is a guess).
- Tests: `test_rotation.py` (9: parsing, spill-over and return, wait, timeout, 429 rest, Sol first and 402,
  overload vs bad request, missing key, Gemini placeholder); suite 374 passed, 8 skipped.
- **Switched on (same day, user's request):** User variable `RAVEN_MODEL_ROTATION` = Gemini Flash-Lite, DeepSeek
  V4.1 Flash, Luna; applies after a service restart.
- Next: the user's live checks for S1, S2 and S6; then S3's token measurement on a model-driven task.

### 2026-12-17 · S6 streaming voice built
- Voice was never wired into the service (M5 item 4 was open), so S6 includes the basic path. The service listens
  on the microphone (`POST /voice/start`, `/voice/stop`, `GET /voice`; Listen button beside Send in the app). Audio is
  cut into utterances by loudness (0.7 s pause ends one) and transcribed by local faster-whisper base.en; the growing
  utterance is re-transcribed every 0.6 s. Audio never leaves the PC.
- `voice/live.py` `VoiceDriver`: a partial of 3+ words whose words whisper no longer revises starts the task, marked
  as unfinished; the finished sentence follows as a note. Speech during a task holds it before its next action; the
  finished words redirect it; "stop", "cancel" or "never mind" cancels it. Noise transcripts ("Thank you.") release
  the hold.
- Steering in the agent (`TaskControl`): `steer` (a note, optionally a redirect), `hold` (the user is speaking: skip
  actions already planned and wait up to 6 s for the words), `expect` (the request is still being spoken: keep acting
  but do not finish, and refuse typing until the sentence ends). Skipped calls get `user_spoke`; refused typing gets
  `user_speaking`. `runner.steer`, `runner.hold` and `runner.expect` expose them.
- Found live and fixed:
  1. Gemini typed the "[still speaking]" marker into Notepad. The marker is now marked as Raven's text, and typing is
     refused in code while the sentence is unfinished (Gemini typed partial words despite the prompt).
  2. Cutting audio waited behind transcription, so a new utterance was noticed 0.8 s late. Cutting and transcription
     now run in separate threads (0.1 s).
  3. The end-of-sentence note cleared a hold that newer speech had set. Only redirects clear a hold now.
  4. faster-whisper looked only in the Hugging Face cache; Raven's approved model is in `<data_dir>\models`.
- Live, Gemini 3.1 Flash-Lite, **synthetic SAPI speech fed at real-time pace** through segmenter, local whisper and
  the task runner (only the microphone bypassed), Notepad:
  | Run | Speech | Task started | Result |
  |---|---|---|---|
  | "Open Notepad and type hello from Raven, then press Enter." | 0.51-5.64 s | 3.39 s (2.25 s before the end) | typed, verified; 5 model calls |
  | "Open Notepad and type good morning everyone." + 0.3 s + "No, type good evening instead." | 0.50-4.50 s, 4.81-7.83 s | 2.84 s (1.7 s before the end) | first plan focused Notepad only; held during the correction; typed only "good evening"; 4 model calls, 34,181 tokens |
- Real microphone: `/voice/start` opened the Realtek microphone and `/voice/stop` closed it (quiet room, no speech).
- Tests: `test_voice_live.py` (10: segmenter, driver policy, steering through the runner, no typing mid-sentence,
  hold ordering); suite 365 passed, 8 skipped. Desktop typecheck, build and smoke passed.
- **Still to check with the user:** restart the service and the app, press Listen in a chat, say "Open Notepad and
  type hello", then during a task "no, type goodbye instead", then "stop".
- Not done: name hints from the chat's documents are not passed to live transcription yet; no wake word or hotkey
  (Listen button only); the mic stays open while listening, and speech not meant for Raven holds and steers a running
  task.
- Next: S7 model rotation.

### 2026-12-17 · S5 gaps closed
- **Reading app output:** new `desktop_check_text(expected)` searches the foreground app's accessible names and values
  on the PC and returns only true or false. "84" matches "Display is 84" but not "184", "63,084" or "84.5". The prompt
  says to confirm a value before reporting it. Live: 84 true, 85 false, 8 false. Gemini, "In Calculator, calculate
  12 multiplied by 7 and tell me the result": 5 model calls, 44,218 input tokens, 9.9 s; it called
  `desktop_check_text("84")` (true) before answering. One more call than before, now grounded in the screen.
- **Keyboard shortcuts:** `_key_risk` runs on a fresh UI read before every model-requested key. Held for the user
  (`needs_user` error, nothing sent, observation kept): Enter or Space on a focused needs_user or "yes" button (all
  apps); in apps outside APPS also Ctrl/Alt+Enter, Alt+S, Ctrl+D, Shift/Ctrl+Delete, Delete when no text field is
  focused, and a bare Enter in a text field when the window shows a send, submit, post or reply button. Shift+Enter
  (new line) passes. Live: Ctrl+Enter and Delete were held in Calculator.
- **Vision fallback (design: roles, labels, positions only).** When an app exposes fewer than 3 useful controls, the
  observation carries a hint. `desktop_see(window)` in a non-editor app asks the local model for controls only:
  role, a label and a box. Labels go through the same `_clean_label` filter as accessibility labels; risky ones are
  `needs_user`, refused by `desktop_point` and can be circled with `desktop_show`. Panel descriptions
  (`desktop_see(viewer)` and the rest) stay limited to video editors.
- Found live and fixed along the way:
  1. Store and WinUI apps capture black with PrintWindow. If the capture is all black and the app is in front and
     uncovered (three hit tests), Raven reads those pixels from the screen instead, after clearing its own overlay
     (the click ring stays up 0.7 s and confused the next look).
  2. 520 output tokens truncated the control list. The controls call allows 2,400.
  3. At Calculator's 320x533 size boxes were off by up to a whole button. Small windows are scaled up to fill
     1280x900 first; then 58 of 58 button centres landed in the right button over 4 runs.
  4. One malformed box failed the whole list; now it drops only that control.
- Live, qwen3.5:9b-q4_K_M on the loopback Ollama (port 11435, cloud off): 33-34 controls in about 40 s per look.
  Clicking 9 then 0 using only vision-found controls: `desktop_check_text("90")` true. The backspace key came back
  labelled "delete": held, and `desktop_show` circled it exactly.
- Limits: 40 s per look is slow; only Calculator was tried, which has accessibility controls anyway (a truly
  control-less app is still untested). A yes/no text check reveals one bit per call, bounded by the task's step limit.
  Calculator's Delete key (Clear Entry) is held too: a safe false positive.
- Tests: 25 in `test_skydive.py`; suite 356 passed, 8 skipped.
- Next: S6 streaming voice.

### 2026-12-17 · S5 any app (accessibility)
- `_window` now accepts any visible, titled, uncloaked, non-tool window, named by its exe's FileDescription
  ("Calculator"). Listed apps keep the trusted-folder rule. `BLOCKED`: shells and terminals, registry, MMC,
  Task Manager, Settings and Control Panel, Windows Security, UAC and credential prompts, browsers (Chrome goes through
  the extension), password managers, Raven and Python, Windows shell surfaces, and other AI agents (Claude, Codex,
  Cursor: their permission prompts are the user's to answer; found live, the listing showed them).
- Store apps (Calculator, Photos) are drawn by ApplicationFrameHost in a child CoreWindow from another process; Raven
  now uses that child's process, or its control filter would drop every control.
- Labels: names pass for interface roles (button, menu item, tab, checkbox, radio, combobox, slider, toolbar, edit)
  when at most 40 characters and 6 words, with no @, path, colon, quotes or 3+ digits. Lists, trees, data items,
  links and documents still pass only allow-listed words, because their names are often content.
- **Safety rail replaced:** the old label allowlist also meant Raven could never see a Send or Delete button. Now
  labels matching send, delete, remove, pay, buy, order, submit, confirm, sign out, publish, post, share and similar are
  marked `needs_user` and are never clickable; the prompt tells the model to point at them and ask the user.
- Live, Gemini 3.1 Flash-Lite: "In Calculator, calculate 12 multiplied by 7": 4 model calls, 9,441 tokens, 7.3 s. The
  first plan guessed IDs ("1", "multiply") and failed cleanly; after one observation a 5-click plan succeeded.
  Calculator's display, read locally afterwards: "Display is 84".
- **Not built: vision fallback for apps with no accessible controls.** The local vision tools are designed for video
  editors (viewer, timeline, scopes), and general descriptions of arbitrary apps could carry document content to the
  cloud model. Needs its own design (layout and regions only, no content descriptions).
- **Gap found:** the model cannot read app output such as Calculator's display (content stays local), so it reported
  "84" from its own arithmetic, not from the screen.
- Keyboard shortcuts can still trigger risky actions (Ctrl+Enter sends in some mail apps); `needs_user` covers buttons only.
- Tests: 17 in `test_skydive.py`; suite 350 passed, 8 skipped.
- Next: decide the vision fallback and output reading with the user, or go on to S6 streaming voice.

### 2026-12-17 · S4 3x gap closed
- Traced every plan live. Three causes, all fixed:
  1. The base prompt still told the model to list windows and focus first, so it planned without focus and failed.
     Now: the first call is a `desktop_plan` starting with `{"action": "focus", "app": "<app>"}`; `desktop_focus` and
     the focus step accept an app name (its frontmost window). A plan with no focused app fails with that exact fix.
  2. A 9-step plan hit the 8-step limit. Now 12.
  3. **Windows 11 (WinUI) menus ignore synthetic mouse clicks.** The click landed inside Undo's rectangle and nothing
     happened; a 1-pixel pointer move and a hover pause did not help either (both tried live, reverted). Their items
     also get a new UI Automation runtime ID on every read. Fix: menu items are chosen with the accessibility Invoke
     action (as screen readers do), and a control at the exact same rectangle counts as the same control.
- Live, Gemini 3.1 Flash-Lite, model-driven:
  | Task | One action per reply | desktop_plan |
  |---|---|---|
  | Short (type, Enter, type, Ctrl+A) | 8 calls, 16,873 tokens, 14.5 s | 2 calls, 4,607 tokens, 4.1 s |
  | Menu (3 lines, Edit > Undo, type) | 13 calls, 33,218 tokens, 56.3 s | 2 calls, 4,727 tokens, 7.7 s |
  A scripted check confirmed the menu plan's result: "Replaced." is in the editor after Undo.
- Side effect: Windows 11 Notepad restores unsaved tabs of force-closed instances, so the test text persists in
  Notepad's session. Tests now type into those restored tabs. The user should close them without saving.
- Tests: 15 in `test_skydive.py`; suite 348 passed, 8 skipped.
- Next: S5 any app.

### 2026-12-17 · S4 multi-step plans built
- First attempt: the prompt asked the model to send predictable steps as several tool calls in one reply. **Live it
  failed:** Gemini 3.1 Flash-Lite still sent one call per reply (8 model calls with or without the prompt).
- Fix: a `desktop_plan` tool takes 1-8 steps (click, key, type, show) in one call. `DesktopSession._plan` runs them in
  order, checks the agent's pause and stop flags between steps (`should_stop`), stops at the first failure or focus
  change, and returns the step statuses plus one change summary against the screen before the plan. It is a mutating
  action, so it gets before and after checkpoints.
- New in `agent.py`: in a desktop plan, the first step that fails or moves focus to another app stops the plan.
  Later calls get `plan_stopped` ("re-plan from the latest observation"), so nothing acts on a screen the model never saw.
- New in `desktop.py`: `target_id` may be `label:<label>`, resolved when the step runs, for a control an earlier step
  reveals (File menu, then `label:open`). It must match exactly one clickable control, or the step fails and the plan stops.
- From S3: after an input action, Raven waits until the app has raised no WinEvents (the events UI Automation uses) for
  0.12 s, at most 1 s, instead of a fixed 0.15 s. One hook thread per service; caret and pointer events are ignored.
- Tests: 5 new in `test_skydive.py` (10 in total); suite 343 passed, 8 skipped.
- Live, Gemini 3.1 Flash-Lite, Notepad, task "type a line, Enter, a second line, Ctrl+A": one action per reply took
  8 model calls, 16,873 input tokens, 14.5 s (one run also lost 20 s to a model timeout). With `desktop_plan`: 4 calls
  (windows, focus, one plan, answer), 8,046 tokens, 6.8 s. **2x, not the 3x target**: on a short task the fixed calls
  (list, focus, final answer) dominate. Longer tasks should do better; not yet measured.
- Gotcha: Windows 11 Notepad runs in a different process than the one `subprocess` starts, so the script's cleanup
  missed it. The three leftover test Notepads were closed by ID after checking their start times.
- Ideas for the 3x target: let `desktop_focus` take an app name so listing windows is not a separate call; measure a
  longer task (for example a menu-driven Save As).
- Next: decide with the user between closing the 3x gap or moving to S5 (any app).

### 2026-12-17 · S3 change summaries built
- Control IDs now stay the same while a control's UI Automation runtime ID lives (same window). After an action,
  `desktop.py` returns `desktop_changes` (added, changed, removed IDs, unchanged count) instead of the full list.
  Focus, observe, a new window, or a mostly new screen still return the full `desktop_observation`.
- `compact()` already keeps the newest full observation, and change summaries use another key, so the baseline the
  model applies them to stays in its context. `desktop_see` resets the baseline (its panel list supersedes controls).
- Live, scripted Notepad session (not a model-driven task): after-action results were 836 characters for four actions,
  against 12,708 for full lists (about 15x less). Per action: 134-387 against about 3,200 characters.
- **Deviation:** listening to UI Automation events is moved to S4. It matters for speed (act as soon as the UI
  settles instead of a fixed 0.15 s wait), and S4 is where Raven runs several actions per model call.
- Tests: 5 in `test_skydive.py`; suite 338 passed, 8 skipped.
- Still to check: a model-driven live task, to confirm Gemini applies the changes correctly.
- Next: S4 multi-step plans.

### 2026-12-17 · S1 teach overlay and S2 takeover built
- `overlay.py`: Tk window over the whole virtual desktop, transparent colour key, styles NOACTIVATE, LAYERED,
  TOOLWINDOW, TRANSPARENT and topmost. Per-monitor DPI aware, so UI Automation rectangles line up.
  Gotcha: Tk activates its window once at creation whatever the styles, so the overlay starts once per desktop session
  (in `DesktopSession.__init__`, before any focus) and hands the foreground straight back.
  Live: focus kept across 11 draws; `WindowFromPoint` passes through it.
- New tool `desktop_show(target_id, note)`: circles an observed control and shows a note, without clicking. The prompt
  says: when asked to show or teach, point, don't click. Every Raven click flashes a ring (`overlay.mark`).
- `takeover.py`: low-level mouse and keyboard hooks. Live finding: Raven's SendInput carries the injected flag and
  SetCursorPos never reaches the hook, so only the user's own input counts. A move of more than 25 px (60 px in one gesture since D085) or any key
  pauses the task ("you took control"); Escape twice within 0.6 s stops it. `tasks.py` starts it for desktop tasks
  (`session.watch`) and stops it when the task ends.
- Tests: `tests/test_skydive.py` (4). Suite 337 passed, 8 skipped. Live: injected moves raised no events.
- **Still to check with the user:** restart the service, run "show me how to open a file in Notepad" (circles,
  no clicks), then grab the mouse during a task (pauses) and press Escape twice (stops).
- Next: S3 event-driven screen state.

### 2026-12-17 · Setup
- Read the Skydive announcement (14 Dec 2026). Raven's gap is continuous perception and speed, not features.
- The user chose local perception with API models doing the reasoning.
- Installed the ponytail skills (MIT, `skills/` folder only; plugin hooks not installed) to `~/.claude/skills/`.
- Next: S1 teach overlay, then S2 takeover.
