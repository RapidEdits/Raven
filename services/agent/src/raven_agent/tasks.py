"""Task runner: runs requests as background asyncio tasks with pause, stop, resume and restart recovery.

Lifecycle (persisted with reason and timestamp): queued → running → completed | failed | paused |
waiting_for_user | cancelled; paused / waiting_for_user → running (resume); running → recovering (after a
restart) → paused | waiting_for_user.

* Pause stops dispatching new work at the next safe point. A model call in flight is cancelled at once (its
  reply is discarded; nothing outside Raven changed). A browser or document action in flight is allowed to
  finish so its outcome is recorded. The loop then saves a checkpoint and the task becomes ``paused``.
* Stop (cancel) does the same but ends the task as ``cancelled`` and reports which changes had already
  happened. Actions already handed to the browser cannot be undone; the result says so.
* Resume rebuilds the run from the newest checkpoint, revalidates Raven's tab and re-observes. Browser
  element ids from before are never reused.
* Restart recovery: tasks left ``running`` by a crash become ``recovering``. A write-ahead record with no
  outcome is reconciled: document actions are checked against the stored versions (decidable); browser
  actions are marked uncertain and the user is asked before continuing if the action could have submitted
  something. Raven never silently re-sends or re-submits.
* Locks: one active task per chat; one task at a time uses the PC, the rest wait in a visible line the user can
  reorder (``Line``). Background agents use Chrome or files without the PC, so they only wait for Chrome. The lines
  are in memory, so a crash cannot leave them stuck.
"""

from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable

from . import attachments
from .agent import MUTATING, BrowserAgent, TaskCancelled, TaskControl, TaskPaused, TaskWaiting, close_open_calls, messages_from_json, messages_to_json
from .bridge import BrowserBridge
from .config import Settings
from .desktop import EFFECTS as DESKTOP_EFFECTS, DesktopSession
from .doc_tools import ARTIFACT_MUTATIONS, DocumentTools
from .documents.store import DocumentStore
from .providers import build_live
from .providers.base import Message, ModelProvider, ProviderError, ProviderRequest
from .db import utcnow
from .steps import seconds
from .store import NotFound, Store

log = logging.getLogger("raven.tasks")

ACTIVE = ("running",)
RESUMABLE = ("paused", "waiting_for_user")
CONSEQUENTIAL_BROWSER = {"click_element", "desktop_point", "desktop_ae_import", "desktop_ae_trim"} | DESKTOP_EFFECTS


class TaskBusy(Exception):
    pass


class NotResumable(Exception):
    pass


@dataclass
class _Active:
    chat_id: str
    control: TaskControl
    job: asyncio.Task | None = None
    done: asyncio.Event = field(default_factory=asyncio.Event)
    outcome: dict[str, Any] = field(default_factory=dict)
    label: str = "Preparing"
    since: float = field(default_factory=time.monotonic)
    background: bool = False


class Line:
    """A lock whose waiting line can be seen and reordered."""

    def __init__(self) -> None:
        self.held = False
        self.owner = ""
        self.waiting: list[tuple[str, asyncio.Future]] = []

    def locked(self) -> bool:
        return self.held

    async def acquire(self, task_id: str = "") -> None:
        if not self.held and not self.waiting:
            self.held, self.owner = True, task_id
            return
        entry = (task_id, asyncio.get_running_loop().create_future())
        self.waiting.append(entry)
        try:
            await entry[1]  # release() hands the lock over and names the new owner
        except asyncio.CancelledError:
            if entry in self.waiting:
                self.waiting.remove(entry)
            elif entry[1].done() and not entry[1].cancelled():  # handed over in the same moment: pass it on
                self.release()
            raise

    def release(self) -> None:
        self.held, self.owner = False, ""
        while self.waiting:
            task_id, turn = self.waiting.pop(0)
            if not turn.done():
                self.held, self.owner = True, task_id
                turn.set_result(None)
                return

    def order(self) -> list[str]:
        return [task_id for task_id, _ in self.waiting]

    def place(self, task_id: str, position: int) -> bool:
        """Move a waiting task to ``position`` in line, from 1."""
        entry = next((e for e in self.waiting if e[0] == task_id), None)
        if entry is None:
            return False
        self.waiting.remove(entry)
        self.waiting.insert(max(0, position - 1), entry)
        return True

    def first(self, task_id: str) -> bool:
        return self.place(task_id, 1)


class TaskRunner:
    def __init__(self, settings: Settings, store: Store, docs: DocumentStore, bridge: BrowserBridge,
                 provider_fn: Callable[[], ModelProvider | None],
                 pc_provider_fn: Callable[[], ModelProvider | None] | None = None) -> None:
        self.settings = settings
        self.store = store
        self.docs = docs
        self.bridge = bridge
        self.provider_fn = provider_fn
        self.pc_provider_fn = pc_provider_fn  # D097: PC tasks lead with a free model that sees the screen
        self.active: dict[str, _Active] = {}
        self.browser_lease = Line()  # the PC: its mouse, keyboard and screen
        self.chrome = Line()  # Raven's own Chrome tabs, which a background agent may use while another has the PC
        self.feed = None  # the live screen feed of the desktop task that is driving (D083)
        self.feed_task: str | None = None
        self.last_frame: dict[str, Any] | None = None  # what Raven last saw, kept in memory only
        self.activity = lambda task_id, label, desktop: None

    # ---- start / resume ----------------------------------------------------------------------------------

    def chat_busy(self, chat_id: str) -> str | None:
        return next((tid for tid, a in self.active.items() if a.chat_id == chat_id), None)

    def start(self, chat_id: str, text: str, mode: str) -> str:
        """Create the task (persisted) and start running it in the background. Returns the task id."""
        busy = self.chat_busy(chat_id)
        if busy:
            raise TaskBusy(busy)
        agent = self.store.chat_agent(chat_id)
        if agent and mode in ("act", "desktop"):  # the agent decides what it may use, not the caller
            provider = self.provider_fn()
            mode = "desktop" if agent["use_pc"] and self.settings.desktop_control and provider and not provider.simulated else "act"
        history = self.store.desktop_context if mode == "desktop" else self.store.recent_messages
        prior = [Message(role=m["role"], text=m["text"]) for m in history(chat_id, self.settings.history_limit - 1)]
        from .voice.live import STILL_SPEAKING

        task_id, _ = self.store.begin_request(chat_id, text.removesuffix(STILL_SPEAKING), mode)  # raises NotFound for an unknown chat
        if mode in ("act", "desktop") and (agent is None or agent["read_files"]):
            if files := attachments.prompt(self.store.attachments(chat_id)):
                prior.insert(0, Message("user", files))
        self._launch(task_id, chat_id, self._run(task_id, chat_id, prior, text, mode, resume=None))
        return task_id

    def skip(self, task_id: str) -> str:
        """The user will not do the step Raven handed over: continue without it."""
        waiting = (self.store.latest_state(task_id) or {}).get("waiting") or {}
        if self.store.task_status(task_id) != "waiting_for_user" or waiting.get("kind") not in ("approval", "handover"):
            raise NotResumable("nothing_to_skip")
        return self.resume(task_id, "deny" if waiting["kind"] == "approval" else "skip")

    def resume(self, task_id: str, decision: str | None = None) -> str:
        status = self.store.task_status(task_id)
        if status not in RESUMABLE:
            raise NotResumable(status)
        state = self.store.latest_state(task_id)
        waiting = (state or {}).get("waiting") or {}
        if waiting.get("kind") == "approval":
            if decision not in ("approve", "deny"):
                raise NotResumable("approval_pending")
        elif decision == "skip" and waiting.get("kind") == "handover":
            state = {**state, "waiting": {**waiting, "decision": "skip"}}
        elif decision is not None:
            raise NotResumable("no_approval_pending")
        chat_id, text, mode = self.store.user_goal(task_id)
        busy = self.chat_busy(chat_id)
        if busy:
            raise TaskBusy(busy)
        if waiting.get("kind") == "approval":
            state = {**state, "waiting": {**waiting, "decision": decision}}
            summary = (waiting.get("detail") or {}).get("summary", "")
            self.store.log_step(task_id, f"user {'approved' if decision == 'approve' else 'denied'}: {summary}"[:300])
        note = self._resume_note(task_id)
        if mode == "desktop":
            note += " Focus the app again and observe its current state before input. Old control IDs are invalid."
        self.store.transition(task_id, "running", "resumed by user")
        prior = [Message(role=m["role"], text=m["text"]) for m in self.store.history_before(chat_id, task_id, self.settings.history_limit - 1)]
        if mode == "desktop":
            prior = []
        self._launch(task_id, chat_id, self._run(task_id, chat_id, prior, text, mode, resume=state, resume_note=note))
        return task_id

    def _launch(self, task_id: str, chat_id: str, coro: Awaitable[None]) -> None:
        act = _Active(chat_id=chat_id, control=TaskControl())
        self.active[task_id] = act
        act.job = asyncio.ensure_future(coro)

    async def wait(self, task_id: str, timeout: float | None = None) -> dict[str, Any]:
        act = self.active.get(task_id)
        if act is not None:
            await asyncio.wait_for(act.done.wait(), timeout)
        return self.store.get_task(task_id)

    # ---- control -----------------------------------------------------------------------------------------

    def pause(self, task_id: str, reason: str = "paused by user") -> bool:
        act = self.active.get(task_id)
        if act is None:
            return False
        act.control.pause_reason = reason
        act.label = "Pausing"
        self.activity(task_id, "Pausing", False)
        if act.control.phase in ("model", "queue") and act.job is not None:
            act.job.cancel()  # nothing outside Raven changes during a model call: stop it now
        return True

    def finish_sentence(self, task_id: str, text: str) -> None:
        self.store.update_request(task_id, text)

    def steer(self, task_id: str, text: str, redirect: bool = True) -> bool:
        """Give a running task what the user just said. ``redirect``: actions planned before it are not run."""
        act = self.active.get(task_id)
        if act is None or act.control.pause_reason or act.control.cancel_reason:
            return False
        act.control.steer(text, redirect)
        if not text.startswith("The user finished the sentence: "):
            _, goal, _ = self.store.user_goal(task_id)
            self.store.update_request(task_id, f"{goal}\n{text}")
        self.store.log_step(task_id, f"you said: {text}"[:300])
        return True

    def hold(self, task_id: str, seconds: float = 6.0) -> bool:
        """The user started speaking: finish the current action, then wait for their words (0 releases the hold)."""
        act = self.active.get(task_id)
        if act is not None:
            act.control.hold(seconds)
        return act is not None

    def expect(self, task_id: str, seconds: float) -> bool:
        """The request is still being spoken: the task may act on what it has, but not finish within ``seconds``."""
        act = self.active.get(task_id)
        if act is not None:
            act.control.expect(seconds)
        return act is not None

    def cancel(self, task_id: str, reason: str = "stopped by user") -> bool:
        act = self.active.get(task_id)
        if act is None:
            status = self.store.task_status(task_id)
            if status in RESUMABLE:  # stopping a paused task needs no running code
                self.store.transition(task_id, "cancelled", reason, result=self._effects(task_id))
                return True
            return False
        act.control.cancel_reason = reason
        act.label = "Stopping"
        self.activity(task_id, "Stopping", False)
        if act.control.phase in ("model", "queue") and act.job is not None:
            act.job.cancel()
        return True

    async def shutdown(self, grace_s: float = 8.0) -> None:
        """Graceful stop: pause every running task at its next safe point, then cancel what is left."""
        for task_id in list(self.active):
            self.pause(task_id, "service shutting down")
        jobs = [a.job for a in self.active.values() if a.job is not None]
        if jobs:
            _, pending = await asyncio.wait(jobs, timeout=grace_s)
            for j in pending:
                j.cancel()
            if pending:
                await asyncio.wait(pending, timeout=2)

    # ---- the run ------------------------------------------------------------------------------------------

    async def _run(self, task_id: str, chat_id: str, prior: list[Message], text: str, mode: str, *,
                   resume: dict[str, Any] | None, resume_note: str | None = None) -> None:
        act = self.active[task_id]
        lease_held = chrome_held = False
        unwatch = live = None
        saved = self.store.chat_agent(chat_id)

        def report(label: str):
            if not act.control.pause_reason and not act.control.cancel_reason:
                act.label = label
                self.activity(task_id, label, unwatch is not None)

        try:
            act.control.check()
            settings = self.settings  # with the provider: switching models meanwhile is for the next task
            provider = ((self.pc_provider_fn() if self.pc_provider_fn else None) if mode == "desktop" else None) or self.provider_fn()
            if provider is None:
                self._fail(task_id, "provider_config", "Model provider is not configured.", False)
                return
            if mode not in ("act", "desktop"):
                result = await provider.generate(ProviderRequest(
                    system=self.settings.system_prompt, messages=prior + [Message("user", text)],
                    max_output_tokens=self.settings.max_output_tokens, timeout_s=self.settings.provider_timeout_s))
                if result.tool_calls:  # no tools were offered: never execute an unexpected tool call
                    self._fail(task_id, "provider_malformed", "Model requested a tool, but no tools are enabled.", False)
                    return
                self.store.complete_request(chat_id, task_id, text=result.text, provider=result.provider, model=result.model,
                                            simulated=result.simulated, input_tokens=result.input_tokens,
                                            output_tokens=result.output_tokens, result={"browser_steps": 0, "artifacts": []})
                return
            use_desktop = mode == "desktop"
            if use_desktop and (not self.settings.desktop_control or provider.simulated):
                self._fail(task_id, "desktop_unavailable", "Desktop control needs Windows and a live model API.", False)
                return
            report("Preparing")
            chrome = self.bridge.connected and (saved is None or saved["use_chrome"])
            act.background = not use_desktop and (not chrome or bool(saved and saved["background"]))
            if not act.background:
                if self.browser_lease.locked():
                    self.store.log_step(task_id, "waiting for another task to finish using the computer")
                    report("Waiting for computer")
                act.control.phase = "queue"
                await self.browser_lease.acquire(task_id)
                lease_held = True
            if chrome and use_desktop and self.chrome.locked():
                chrome = False  # a background agent has Raven's tabs: this one still works in the browser by sight
            elif chrome:
                if self.chrome.locked():
                    report("Waiting for Chrome")
                act.control.phase = "queue"
                await self.chrome.acquire(task_id)
                chrome_held = True
            act.control.phase = "idle"
            act.control.check()
            act.since = time.monotonic()
            preferences = self.store.preferences()
            if saved:
                preferences = {**preferences, "speed": saved["speed"], "instructions": _instructions(preferences, saved)}
            session = DesktopSession(self.settings.desktop_vision_model) if use_desktop else None
            if session is not None:
                session.screen_vision = self.settings.screen_vision and preferences.get("vision", True)
                session.speed = preferences.get("speed", "balanced")
                session.on_activity = report
                if saved:
                    session.allow = {"apps": saved["apps"], "browser": saved["use_chrome"]}
            if hasattr(session, "watch"):
                loop = asyncio.get_running_loop()
                unwatch = session.watch(
                    lambda: loop.call_soon_threadsafe(self.cancel, task_id, "stopped with Escape"))
                self.feed = getattr(session, "feed", None) if session.screen_vision else None
                self.feed_task = task_id
                if self.feed and preferences.get("live", True):
                    feed = self.feed
                    provider = build_live(settings, provider, lambda: (feed.latest() or (0, None))[1],
                                          lambda line: self.store.log_step(task_id, line))
                    live = getattr(provider, "close", None)
                    session.live = live is not None
            agent = BrowserAgent(
                provider, self.bridge if chrome else None, on_activity=report, instructions=preferences.get("instructions", ""),
                docs=DocumentTools(self.docs, chat_id, task_id),
                desktop_session=session,
                desktop_footage=self.docs.footage(chat_id) if use_desktop else None,
                max_steps=75 if use_desktop else 24, max_seconds=1200 if use_desktop else 300,
                # Reasoning models spend output tokens on hidden reasoning; 2048 proved too tight in the tool loop.
                max_output_tokens=max(self.settings.max_output_tokens, 4096), provider_timeout_s=self.settings.provider_timeout_s,
                on_step=lambda line: self.store.log_step(task_id, line), control=act.control,
                checkpoint=lambda kind, **kw: self.store.add_checkpoint(task_id, kind, **kw))
            outcome = await agent.run(task_id, prior, text, resume=resume, resume_note=resume_note)
            r = outcome.result
            self.store.complete_request(
                chat_id, task_id, text=outcome.text, provider=r.provider, model=r.model, simulated=r.simulated,
                input_tokens=outcome.input_tokens, output_tokens=outcome.output_tokens,
                result={"browser_steps": outcome.browser_steps, "artifacts": outcome.artifacts, "steps": outcome.steps})
        except TaskWaiting as exc:
            if self.store.task_status(task_id) == "running":
                self.store.transition(task_id, "waiting_for_user", exc.reason[:500],
                                      result={"waiting": {"kind": exc.kind, "reason": exc.reason, "detail": exc.detail}})
            tab = (self.store.latest_state(task_id) or {}).get("tab_id")
            if tab and self.bridge.connected and not (act.background and self.browser_lease.locked()) and exc.kind in ("approval", "handover", "payment"):
                try:
                    await self.bridge.call("focus_tab", {"tab_id": tab}, timeout_s=5)
                except Exception:
                    pass
        except TaskPaused as exc:
            self._to_paused(task_id, exc.reason)
        except TaskCancelled as exc:
            self._to_cancelled(task_id, exc.reason)
        except asyncio.CancelledError:
            # Cancelled from outside during a model call or a long action: decide from the control flags.
            ctl = act.control
            if ctl.cancel_reason is not None:
                self._to_cancelled(task_id, ctl.cancel_reason)
            else:
                self._to_paused(task_id, ctl.pause_reason or "interrupted")
        except ProviderError as exc:
            # A model failure after the task already did work must not throw that work away: stop as
            # waiting_for_user (resumable from the last checkpoint). A failure before any step is a plain failure.
            worked = any(c["kind"] == "after_action" for c in self.store.checkpoints(task_id))
            if worked and mode in ("act", "desktop") and self.store.task_status(task_id) == "running":
                self._close_interrupted(task_id, "the model call failed while this action was pending")
                self.store.transition(task_id, "waiting_for_user",
                                      f"model error (provider_{exc.code}): {exc.message} Progress is saved; resume to retry."[:500],
                                      result={"error": {"code": f"provider_{exc.code}", "message": exc.message, "retryable": True}})
            else:
                self._fail(task_id, f"provider_{exc.code}", exc.message, exc.retryable)
        except NotFound:
            self.store.fail_request(task_id, "chat or task disappeared")
        except Exception as exc:  # never leave a task "running" after its code stopped
            log.exception("task %s failed", task_id)
            try:
                self._fail(task_id, "internal_error", f"Unexpected error while running the task ({type(exc).__name__}).", False)
            except Exception:
                pass
        finally:
            if live:
                try:
                    await live()
                except Exception:
                    log.exception("Could not close the live connection")
            try:
                if unwatch:
                    if self.feed and (newest := self.feed.latest()):
                        self.last_frame = {"task_id": task_id, "jpeg": newest[1], "at": utcnow()}
                    self.feed = self.feed_task = None
                    unwatch()
            except Exception:
                log.exception("Could not release desktop watcher")
            self.activity(task_id, None, mode == "desktop")
            if lease_held:
                self.browser_lease.release()
            if chrome_held:
                self.chrome.release()
            self.active.pop(task_id, None)
            act.done.set()

    def _fail(self, task_id: str, code: str, message: str, retryable: bool) -> None:
        if self.store.task_status(task_id) == "running":
            self.store.transition(task_id, "failed", f"{code}: {message}"[:500],
                                  result={"error": {"code": code, "message": message, "retryable": retryable}})

    def _to_paused(self, task_id: str, reason: str) -> None:
        self._close_interrupted(task_id, "the task was paused while this action was running")
        if self.store.task_status(task_id) == "running":
            self.store.transition(task_id, "paused", reason)

    def _to_cancelled(self, task_id: str, reason: str) -> None:
        self._close_interrupted(task_id, "the task was stopped while this action was running")
        if self.store.task_status(task_id) == "running":
            self.store.transition(task_id, "cancelled", reason, result=self._effects(task_id))

    def _close_interrupted(self, task_id: str, why: str) -> list[dict[str, Any]]:
        """Reconcile write-ahead records without outcomes and make the saved conversation well-formed."""
        reconciled = []
        for cp in self.store.open_actions(task_id):
            outcome = self._reconcile(task_id, cp, why)
            self.store.add_checkpoint(task_id, "reconciled", action_id=cp["action_id"], tool=cp["tool"], args=cp["args"], outcome=outcome)
            reconciled.append({"action_id": cp["action_id"], "tool": cp["tool"], **outcome})
        state = self.store.latest_state(task_id)
        if state is not None:
            msgs = messages_from_json(state["messages"])
            first = None
            if reconciled:
                r = reconciled[-1]
                first = {"status": r["status"], "error": {"code": "interrupted", "message": r["note"]}}
            closed = close_open_calls(msgs, {"status": "skipped", "error": {"code": "interrupted", "message": "Not run: the task was interrupted."}}, first=first)
            # An approval is spent on the click attempt (D043). The before_action state still holds it, so an
            # interrupted click must not bring it back on resume: the user approves again if it is still needed.
            spent = bool(reconciled) and bool(state.get("approved"))
            if closed or spent:
                self.store.add_checkpoint(task_id, "paused", state={**state, "messages": messages_to_json(msgs),
                                                                   **({"approved": []} if spent else {})})
        return reconciled

    def _reconcile(self, task_id: str, cp: dict[str, Any], why: str) -> dict[str, Any]:
        tool = cp.get("tool") or ""
        if tool in ARTIFACT_MUTATIONS:
            # Local and transactional: did a version from this task appear after the write-ahead record?
            with self.store._lock:
                row = self.store.conn.execute(
                    "SELECT artifact_id, version FROM artifact_versions WHERE task_id = ? AND created_at >= ? "
                    "ORDER BY created_at DESC LIMIT 1", (task_id, cp["created_at"])).fetchone()
            if row:
                return {"status": "succeeded", "note": f"Checked after the interruption: the artifact was saved "
                                                       f"({row['artifact_id']} v{row['version']})."}
            return {"status": "failed", "note": "Checked after the interruption: the artifact was not saved."}
        consequential = tool in CONSEQUENTIAL_BROWSER
        return {"status": "uncertain", "consequential": consequential,
                "note": f"Outcome unknown: {why}. The page may or may not have changed"
                        f"{' (this click may have submitted something; check before repeating it)' if consequential else ''}."}

    def _effects(self, task_id: str) -> dict[str, Any]:
        """What had already happened when a task was stopped (cancellation does not undo it)."""
        done, uncertain = [], []
        for cp in self.store.checkpoints(task_id):
            if cp["kind"] not in ("after_action", "reconciled") or cp["tool"] not in MUTATING:
                continue
            status = (cp["outcome"] or {}).get("status")
            line = f"{cp['tool']} {(cp['args'] or {}).get('target_id') or (cp['args'] or {}).get('url') or (cp['args'] or {}).get('title') or ''}".strip()
            (uncertain if status in ("partial", "uncertain") else done if status == "succeeded" else []).append(line)
        return {"completed_effects": done, "uncertain_effects": uncertain,
                "note": "Stopping does not undo changes already made in apps, the browser or saved files."}

    def _resume_note(self, task_id: str) -> str:
        notes = [c for c in self.store.checkpoints(task_id) if c["kind"] == "reconciled"]
        if not notes:
            return ""
        last = notes[-1]
        return f"Last interrupted action {last['action_id']} ({last['tool']}): {(last['outcome'] or {}).get('note', '')}"

    # ---- what every agent is doing, for the notch and the Agents screen ------------------------------------

    def overview(self) -> dict[str, Any]:
        line = self.browser_lease.order()
        tabs = self.chrome.order()
        tasks = []
        for t in self.store.work(active=True):
            act = self.active.get(t["id"])
            if act is None:
                state = "needs_you" if t["status"] == "waiting_for_user" else "paused"
            else:
                state = "waiting" if t["id"] in line else "background" if act.background else "using_pc"
            tasks.append({
                "id": t["id"], "chat_id": t["chat_id"], "agent_id": t["agent_id"], "agent_name": t["agent_name"],
                "goal": t["goal"], "mode": t["mode"], "state": state, "updated_at": t["updated_at"],
                "label": act.label if act else t["status_reason"],
                "elapsed_s": round(time.monotonic() - act.since) if act and state != "waiting" else None,
                "position": line.index(t["id"]) + 1 if state == "waiting" else None,
                "steps": t["steps"], "missed": t["missed"],
                # Work is really being done now: not queued, not stopping. The canvas moves only for these.
                "moving": bool(act) and state != "waiting" and t["id"] not in tabs
                          and not act.control.pause_reason and not act.control.cancel_reason,
                "waiting": t["result"].get("waiting") if state == "needs_you" else None})
        tasks.sort(key=lambda item: item["position"] or 0)
        last = next(iter(self.store.work(active=False, limit=1)), None)
        return {"tasks": tasks, "last": last and {
            "id": last["id"], "chat_id": last["chat_id"], "agent_name": last["agent_name"], "goal": last["goal"],
            "status": last["status"], "finished_at": last["updated_at"], "text": last["reply"] or last["status_reason"],
            "artifacts": last["result"].get("artifacts") or []}}

    def finished(self, limit: int = 60) -> list[dict[str, Any]]:
        """The last finished tasks, for the board and each agent's last result."""
        return [{"id": t["id"], "chat_id": t["chat_id"], "agent_id": t["agent_id"], "agent_name": t["agent_name"],
                 "goal": t["goal"], "status": t["status"], "finished_at": t["updated_at"],
                 "seconds": seconds(t["created_at"], t["updated_at"]), "text": t["reply"] or t["status_reason"],
                 "files": len(t["result"].get("artifacts") or [])} for t in self.store.work(active=False, limit=limit)]

    # ---- restart recovery --------------------------------------------------------------------------------

    def recover(self) -> list[dict[str, Any]]:
        """Called at startup: tasks the previous process left running are reconciled and made resumable."""
        report = []
        for t in self.store.tasks_with_status(("running", "recovering")):
            task_id = t["id"]
            if t["status"] == "running":
                self.store.transition(task_id, "recovering", "service restarted while the task was running")
            reconciled = self._close_interrupted(task_id, "Raven stopped (restart or crash) while this action was running")
            needs_user = any(r.get("consequential") for r in reconciled)
            if needs_user:
                last = next(r for r in reconciled if r.get("consequential"))
                self.store.transition(task_id, "waiting_for_user",
                                      f"interrupted during {last['tool']} ({last['action_id']}); the page may have changed. "
                                      "Check it, then resume or stop.")
            else:
                self.store.transition(task_id, "paused", "interrupted by a service restart; resume to continue")
            report.append({"task_id": task_id, "reconciled": reconciled, "needs_user": needs_user})
        return report


def _instructions(preferences: dict[str, Any], agent: dict[str, Any]) -> str:
    """The user's general instructions, then the agent's own, then what it may use (also enforced in code)."""
    parts = [preferences.get("instructions", ""), agent["instructions"]]
    if agent["use_pc"] and agent["apps"]:
        parts.append(f"You may use only these apps: {', '.join(agent['apps'])}"
                     + (" and the web browser" if agent["use_chrome"] else "")
                     + ". If the task needs another app, say which one and stop.")
    elif not agent["use_chrome"]:
        parts.append("You may not use a web browser.")
    return "\n".join(p for p in parts if p)


def checkpoint_contract(store: Store, task_id: str) -> dict[str, Any]:
    """The task's current checkpoint in the shared contract shape (packages/contracts/schemas/checkpoint)."""
    task = store.get_task(task_id)
    cps = store.checkpoints(task_id)
    done = [f"{c['action_id']} {c['tool']}" for c in cps if c["kind"] == "after_action" and (c["outcome"] or {}).get("status") == "succeeded"]
    uncertain = [c["action_id"] for c in cps if c["kind"] == "reconciled" and (c["outcome"] or {}).get("status") == "uncertain"]
    artifacts = sorted({f"{(c['outcome'] or {}).get('document_id')}" for c in cps
                        if c["kind"] == "after_action" and (c["outcome"] or {}).get("document_id")})
    with store._lock:
        goal_row = store.conn.execute("SELECT text FROM messages WHERE task_id = ? AND role = 'user'", (task_id,)).fetchone()
    return {
        "task_id": task_id, "chat_id": task["chat_id"], "status": task["status"],
        "checkpoint_version": max([c["seq"] for c in cps], default=0) or 1,
        "goal": goal_row["text"] if goal_row else task["goal"], "completed_steps": done,
        "next_step": None if task["status"] in ("completed", "failed", "cancelled") else "continue the request (re-observe first)",
        "artifact_refs": artifacts, "profile_revision": 0, "uncertain_action_ids": uncertain,
    }
