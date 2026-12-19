"""T-TSK-01 .. T-TSK-12: pause, stop, resume, write-ahead records, crash recovery, locks, shutdown, events."""

import asyncio
import json

import pytest
from fastapi.testclient import TestClient

from raven_agent.app import create_app
from raven_agent.config import Settings
from raven_agent.db import connect, migrate
from raven_agent.documents.model import new_document
from raven_agent.documents.store import DocumentStore
from raven_agent.providers.base import ProviderResult, ToolCall
from raven_agent.store import Store
from raven_agent.tasks import TaskRunner

from .test_agent_loop import FakeBridge, obs


class Gated:
    """Scripted model whose calls can be held open (to pause or crash 'during a model call')."""
    name, model, simulated = "scripted", "scripted-1", False

    def __init__(self, turns, hold_from=None):
        self.turns = list(turns)
        self.requests = []
        self.hold = asyncio.Event()
        self.hold.set()
        self.in_call = asyncio.Event()
        self.hold_from = hold_from  # calls with this index or later wait for `hold` (0-based)

    async def generate(self, req):
        idx = len(self.requests)
        self.requests.append(req)
        if self.hold_from is not None and idx >= self.hold_from:
            self.in_call.set()
            await self.hold.wait()
        elif self.hold_from is None:
            self.in_call.set()
            await self.hold.wait()
        t = self.turns.pop(0) if len(self.turns) > 1 else self.turns[0]
        if isinstance(t, str):
            return ProviderResult(text=t, provider="scripted", model="scripted-1", simulated=False, input_tokens=5, output_tokens=1)
        return ProviderResult(text="", provider="scripted", model="scripted-1", simulated=False,
                              tool_calls=[ToolCall(n, a) for n, a in t], input_tokens=5, output_tokens=1)


class HoldBridge(FakeBridge):
    """Fake browser whose act calls can be held (to stop or crash 'during an action')."""

    def __init__(self):
        super().__init__()
        self.release = asyncio.Event()
        self.release.set()
        self.acting = asyncio.Event()
        self.tabs_alive = True

    async def call(self, method, params, timeout_s=30):
        if method == "tab_info":
            self.calls.append((method, params))
            if not self.tabs_alive:
                from raven_agent.bridge import BridgeError
                raise BridgeError("tab_not_owned", "gone")
            return {"tab_id": params["tab_id"]}
        if method == "act":
            self.acting.set()
            await self.release.wait()
        return await super().call(method, params, timeout_s)


def setup(tmp_path, provider, bridge=None):
    settings = Settings(data_dir=tmp_path, provider="offline_fixture")
    conn = connect(settings.db_path)
    migrate(conn)
    store = Store(conn)
    docs = DocumentStore(store, tmp_path)
    bridge = bridge or HoldBridge()
    runner = TaskRunner(settings, store, docs, bridge, lambda: provider)
    chat = store.create_chat("t")["id"]
    return runner, store, docs, bridge, chat


async def until(pred, timeout=5.0):
    for _ in range(int(timeout / 0.01)):
        if pred():
            return
        await asyncio.sleep(0.01)
    raise AssertionError("condition not reached")


async def test_pause_during_a_model_call_is_immediate_and_resume_finishes(tmp_path):
    p = Gated([[("navigate", {"url": "https://en.wikipedia.org/"})], "All done."])
    runner, store, _, bridge, chat = setup(tmp_path, p)
    p.hold.clear()
    task = runner.start(chat, "look something up", "act")
    await p.in_call.wait()
    assert runner.pause(task)
    await runner.wait(task, timeout=2)
    assert store.task_status(task) == "paused"
    assert bridge.calls == []  # nothing reached the browser
    p.hold.set()
    runner.resume(task)
    await runner.wait(task, timeout=5)
    t = store.get_task(task)
    assert t["status"] == "completed" and t["result"]["browser_steps"] == 1
    resumed = [m for m in p.requests[-2].messages if m.role == "user" and m.text.startswith("[Raven] This task was interrupted")]
    assert resumed, "the resumed run is told it was interrupted"
    assert [c["kind"] for c in store.checkpoints(task)][:2] == ["start", "resumed"]


async def test_pause_between_tool_calls_skips_the_rest_and_keeps_a_valid_conversation(tmp_path):
    p = Gated([[("navigate", {"url": "https://en.wikipedia.org/"})],
               [("fill_element", {"target_id": "e1", "text": "Turing"}), ("observe_page", {})], "ok"])
    runner, store, _, bridge, chat = setup(tmp_path, p)
    bridge.release.clear()  # the fill (an act) will be held in the browser
    task = runner.start(chat, "go", "act")
    await bridge.acting.wait()
    runner.pause(task)
    bridge.release.set()
    await runner.wait(task, timeout=2)
    assert store.task_status(task) == "paused"
    state = store.latest_state(task)
    results = [json.loads(m["text"])["status"] for m in state["messages"] if m["role"] == "tool"]
    assert results == ["succeeded", "succeeded", "skipped"]  # navigate, fill finished; observe skipped
    assert [m for m, _ in bridge.calls] == ["open_tab", "act"]  # observe_page never ran


async def test_stop_lets_the_running_action_finish_and_reports_what_happened(tmp_path):
    p = Gated([[("navigate", {"url": "https://example.org/form"})], [("click_element", {"target_id": "e2"})], "never"])
    runner, store, _, bridge, chat = setup(tmp_path, p)
    bridge.release.clear()  # the click will be held in the browser
    task = runner.start(chat, "submit the form", "act")
    await bridge.acting.wait()
    runner.cancel(task)
    bridge.release.set()
    t = await runner.wait(task, timeout=2)
    assert t["status"] == "cancelled"
    assert t["result"]["completed_effects"] == ["navigate https://example.org/form", "click_element e2"]
    assert "does not undo" in t["result"]["note"]
    assert len(p.requests) == 2  # no model call after the stop


def crash(runner):
    """Simulate the process dying: tasks stay 'running' in the database, nothing reconciles them."""
    for act in runner.active.values():
        act.job.cancel()
    runner.active.clear()


async def test_crash_during_a_click_needs_the_user_and_is_never_repeated(tmp_path):
    p = Gated([[("navigate", {"url": "https://example.org/form"})], [("click_element", {"target_id": "e2"})], "ok"])
    runner, store, docs, bridge, chat = setup(tmp_path, p)
    bridge.release.clear()  # the click will be held in the browser
    task = runner.start(chat, "send it", "act")
    await bridge.acting.wait()
    # The first process is now frozen mid-click, exactly as a crash leaves the database: the task is
    # "running" and the click has a write-ahead record but no outcome. A new process starts on the same DB.
    frozen_job = runner.active[task].job
    assert store.task_status(task) == "running"
    open_ = store.open_actions(task)
    assert [c["tool"] for c in open_] == ["click_element"]

    runner2 = TaskRunner(runner.settings, store, docs, HoldBridge(), lambda: p)
    report = runner2.recover()
    assert report[0]["needs_user"] is True
    t = store.get_task(task)
    assert t["status"] == "waiting_for_user" and "click_element" in t["status_reason"]
    rec = [c for c in store.checkpoints(task) if c["kind"] == "reconciled"][0]
    assert rec["outcome"]["status"] == "uncertain" and "may have submitted" in rec["outcome"]["note"]
    # The saved conversation got a result for the interrupted call, so the model sees it as uncertain.
    last_tool = [m for m in store.latest_state(task)["messages"] if m["role"] == "tool"][-1]
    assert json.loads(last_tool["text"])["status"] == "uncertain"

    # Resume: tab revalidated, browser re-observed by the model, and the click is not repeated by Raven itself.
    p.turns = [[("observe_page", {})], "I checked the page; the form shows it was sent."]
    p.hold.set()
    runner2.resume(task)
    t = await runner2.wait(task, timeout=5)
    assert t["status"] == "completed"
    calls = [m for m, _ in runner2.bridge.calls]
    assert calls[0] == "tab_info" and "act" not in calls
    frozen_job.cancel()  # tidy up the "dead" process's coroutine
    note = [m.text for m in p.requests[-2].messages if m.text.startswith("[Raven] This task was interrupted")][0]
    assert "may have submitted" in note and "observe_page before acting" in note


async def test_crash_during_a_document_edit_is_reconciled_from_saved_versions(tmp_path):
    p = Gated(["x"])
    runner, store, docs, _, chat = setup(tmp_path, p)
    for name, saved in (("task_saved", True), ("task_lost", False)):
        store.conn.execute("INSERT INTO tasks (id, chat_id, goal, status, created_at, updated_at) VALUES (?, ?, 'g', 'running', 'now', 'now')",
                           (name, chat))
        store.add_checkpoint(name, "start", state={"messages": [{"role": "user", "text": "make a doc"}]})
        store.add_checkpoint(name, "before_action", action_id="a1", tool="create_document", args={"title": "T"})
        if saved:
            docs.create(chat, name, new_document("T", [{"columns": [{"key": "a", "name": "A"}], "rows": [{"a": 1}]}]))
    report = {r["task_id"]: r for r in runner.recover()}
    assert report["task_saved"]["reconciled"][0]["status"] == "succeeded"
    assert report["task_lost"]["reconciled"][0]["status"] == "failed"
    assert store.task_status("task_saved") == "paused" and store.task_status("task_lost") == "paused"


async def test_crash_during_an_approved_click_spends_the_approval(tmp_path):
    """Final review: the before_action state still holds the approval; a crash mid-click must not restore it."""
    p = Gated(["x"])
    runner, store, docs, _, chat = setup(tmp_path, p)
    store.conn.execute("INSERT INTO tasks (id, chat_id, goal, status, created_at, updated_at) VALUES ('t_ap', ?, 'g', 'running', 'now', 'now')",
                       (chat,))
    store.add_checkpoint("t_ap", "before_action", action_id="a1", tool="click_element", args={"target_id": "e5"},
                         state={"messages": [{"role": "user", "text": "send it"}], "approved": ["https://mail.google.com/|button|send"]})
    runner.recover()
    assert store.latest_state("t_ap")["approved"] == []


async def test_resume_when_the_tab_is_gone_says_so(tmp_path):
    p = Gated([[("navigate", {"url": "https://en.wikipedia.org/"})], "done"], hold_from=1)
    runner, store, docs, bridge, chat = setup(tmp_path, p)
    p.hold.clear()
    task = runner.start(chat, "x", "act")
    await p.in_call.wait()  # second model call, after the tab was opened
    runner.pause(task)
    await runner.wait(task, timeout=2)
    assert store.task_status(task) == "paused" and store.latest_state(task)["tab_id"] == "42"
    p.hold.set()
    bridge.tabs_alive = False
    p.turns = ["done"]
    runner.resume(task)
    await runner.wait(task, timeout=5)
    note = [m.text for m in p.requests[-1].messages if m.text.startswith("[Raven] This task was interrupted")][0]
    assert "previous tab is gone" in note


async def test_one_task_per_chat_and_graceful_shutdown_pauses(tmp_path):
    from raven_agent.tasks import TaskBusy
    p = Gated(["slow"])
    runner, store, _, _, chat = setup(tmp_path, p)
    p.hold.clear()
    task = runner.start(chat, "first", "act")
    with pytest.raises(TaskBusy):
        runner.start(chat, "second", "act")
    await p.in_call.wait()
    await runner.shutdown(grace_s=1)
    t = store.get_task(task)
    assert t["status"] == "paused" and t["status_reason"] == "service shutting down"


async def test_stop_a_paused_task_without_running_code(tmp_path):
    p = Gated(["slow"])
    runner, store, _, _, chat = setup(tmp_path, p)
    p.hold.clear()
    task = runner.start(chat, "first", "act")
    await p.in_call.wait()
    runner.pause(task)
    await runner.wait(task, timeout=2)
    assert runner.cancel(task) and store.task_status(task) == "cancelled"


# ---- API ---------------------------------------------------------------------------------------------------

def test_api_background_task_events_controls_and_checkpoint_contract(tmp_path):
    from .test_contracts import validator

    p = Gated([[("create_document", {"title": "Quotes", "tables": [{"columns": [{"key": "s", "name": "S"}],
                                                                       "rows": [{"s": {"value": "Acme", "source": "user"}}]}]})],
               "Created Quotes v1."])
    app = create_app(Settings(data_dir=tmp_path, provider="offline_fixture"), provider=p)
    token = (tmp_path / "service-token").read_text().strip()
    with TestClient(app, headers={"Authorization": f"Bearer {token}"}) as http:
        chat = http.post("/chats", json={}).json()["id"]
        r = http.post(f"/chats/{chat}/messages", json={"text": "make a table", "wait": False})
        assert r.status_code == 202 and r.json()["status"] == "running"
        task = r.json()["task_id"]
        seen, last = [], 0
        for _ in range(200):
            ev = http.get("/events", params={"after": last, "task_id": task}).json()
            seen += ev["events"]
            last = ev["last_seq"]
            if any(e["to_status"] == "completed" for e in seen):
                break
        kinds = [e["kind"] for e in seen]
        assert "step" in kinds and "checkpoint" in kinds and seen == sorted(seen, key=lambda e: e["seq"])
        info = http.get(f"/tasks/{task}").json()
        assert info["status"] == "completed" and info["result"]["artifacts"][0]["version"] == 1
        assert [c["kind"] for c in info["checkpoints"]] == ["start", "before_action", "after_action"]
        cp = http.get(f"/tasks/{task}/checkpoint").json()
        assert not list(validator("checkpoint").iter_errors(cp))
        assert cp["completed_steps"] == ["a1 create_document"] and cp["artifact_refs"]
        assert http.post(f"/tasks/{task}/pause").status_code == 409
        assert http.post(f"/tasks/{task}/resume").json()["error"]["code"] == "task_not_resumable"
        assert http.get(f"/chats/{chat}/tasks").json() == []


async def test_a_model_error_after_some_work_keeps_the_task_resumable(tmp_path):
    from raven_agent.providers.base import ProviderError

    class FailsSecond(Gated):
        async def generate(self, req):
            if len(self.requests) == 1:
                self.requests.append(req)
                raise ProviderError("malformed", "Experiential returned an empty response (finish_reason=length).")
            return await super().generate(req)

    p = FailsSecond([[("navigate", {"url": "https://en.wikipedia.org/"})], "done"])
    runner, store, _, _, chat = setup(tmp_path, p)
    task = runner.start(chat, "x", "act")
    t = await runner.wait(task, timeout=5)
    assert t["status"] == "waiting_for_user" and "resume to retry" in t["status_reason"]
    runner.resume(task)
    t = await runner.wait(task, timeout=5)
    assert t["status"] == "completed"

    # A failure on the very first call (nothing done yet) is still a plain failure.
    class FailsFirst(Gated):
        async def generate(self, req):
            raise ProviderError("auth", "bad key")
    runner2, store2, _, _, chat2 = setup(tmp_path / "b", FailsFirst(["x"]))
    t2 = await runner2.wait(runner2.start(chat2, "x", "act"), timeout=5)
    assert t2["status"] == "failed" and t2["result"]["error"]["code"] == "provider_auth"
