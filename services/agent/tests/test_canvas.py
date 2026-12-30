"""What the canvas, the board and the task details show (D087)."""

import asyncio

from raven_agent.agent import _audit_outcome
from raven_agent.steps import describe
from raven_agent.tasks import Line

from .conftest import make_client
from .test_agents import BASE
from .test_tasks import Gated, setup


def action(tool, args, status="succeeded", at="2026-12-26T09:41:02.000Z", **outcome):
    return {"kind": "after_action", "tool": tool, "args": args, "outcome": {"status": status, **outcome}, "created_at": at}


def test_steps_are_told_in_plain_words():
    rows = describe([
        {"kind": "start", "tool": None, "args": None, "outcome": None, "created_at": "2026-12-26T09:41:00.000Z"},
        action("desktop_plan", {"steps": [{"action": "focus", "app": "Excel"}, {"action": "type", "text": "2,140"}, {"action": "key", "keys": "Enter"}]}),
        action("desktop_observe", {}),
        action("desktop_open_url", {"url": "https://www.google.com/search?q=weather+pune"}),
        action("navigate", {"url": "https://en.wikipedia.org/wiki/Pune"}),
        action("desktop_click", {"target_id": "label:Save"}, "failed", error={"code": "x", "message": "Excel was still loading. Observe again."}),
        action("desktop_click", {"target_id": "label:Save"}),
        action("desktop_plan", {"steps": [{"action": "key", "keys": "f"}]}, "partial"),
        action("desktop_plan", {"_truncated": "x"}),
    ], [{"kind": "step", "reason": "you said: only December", "created_at": "2026-12-26T09:42:00.000Z"},
        {"kind": "step", "reason": "desktop_plan  -> succeeded", "created_at": "2026-12-26T09:42:01.000Z"}])
    assert [(r["text"], r["note"], r["state"]) for r in rows] == [
        ("Switched to Excel, typed “2,140”, pressed Enter", None, "done"),
        ("Searched google.com for “weather pune”", None, "done"),
        ("Opened en.wikipedia.org", None, "done"),
        ("Clicked “Save”", "Excel was still loading.", "missed"),
        ("Clicked “Save” again", "Worked", "done"),
        ("Pressed f", "It was only partly done.", "missed"),
        ("Ran a few steps", None, "done"),
        ("You said “only December”", None, "you"),
    ]


def test_a_partly_done_plan_keeps_its_reason():
    out = {"status": "partial", "steps": [{"status": "succeeded"}, {"status": "failed", "error": "The window closed."}]}
    assert _audit_outcome(out)["why"] == "The window closed."
    assert "why" not in _audit_outcome({"status": "succeeded"})


async def test_a_waiting_task_can_take_any_place():
    line = Line()
    await line.acquire("one")
    jobs = [asyncio.create_task(line.acquire(n)) for n in ("two", "three", "four")]
    await asyncio.sleep(0)
    assert line.place("two", 2) and line.order() == ["three", "two", "four"]
    assert line.place("three", 99) and line.order() == ["two", "four", "three"]
    assert not line.place("gone", 1)
    for job in jobs:
        job.cancel()
    await asyncio.gather(*jobs, return_exceptions=True)


async def test_only_real_work_moves_and_finished_work_is_listed(tmp_path):
    provider = Gated(["All done"], hold_from=0)
    provider.hold.clear()
    runner, store, _, _, chat = setup(tmp_path, provider)
    agent = store.save_agent(None, {**BASE, "use_pc": False, "use_chrome": True})
    mine = store.create_chat("Bills", agent["id"])["id"]
    working, queued = runner.start(chat, "first", "act"), runner.start(mine, "second", "act")
    for _ in range(5):
        await asyncio.sleep(0)
    store.add_checkpoint(working, "after_action", action_id="x1", tool="navigate", args={}, outcome={"status": "failed"})
    store.add_checkpoint(working, "after_action", action_id="x2", tool="observe_page", args={}, outcome={"status": "succeeded"})
    rows = {t["id"]: t for t in runner.overview()["tasks"]}
    assert (rows[working]["moving"], rows[working]["steps"], rows[working]["missed"]) == (True, 1, 1)
    assert (rows[queued]["moving"], rows[queued]["steps"]) == (False, 0)
    runner.pause(working)
    row = next(t for t in runner.overview()["tasks"] if t["id"] == working)
    assert row["moving"] is False
    provider.hold.set()
    await runner.wait(queued, timeout=5)
    done = runner.finished()
    assert [(t["id"], t["agent_id"], t["text"], t["files"]) for t in done] == [(queued, agent["id"], "All done", 0)]


def test_routes_answer_and_refuse_unknown_tasks(settings):
    client = make_client(settings)
    chat = client.post("/chats", json={}).json()["id"]
    task = client.post(f"/chats/{chat}/messages", json={"text": "hello"}).json()["task_id"]
    steps = client.get(f"/tasks/{task}/steps").json()
    assert (steps["goal"], steps["status"], steps["agent_name"], steps["steps"]) == ("hello", "completed", None, [])
    assert [t["id"] for t in client.get("/work/finished").json()] == [task]
    assert client.get("/tasks/none/steps").status_code == 404
    assert client.post(f"/tasks/{task}/place", json={"position": 1}).status_code == 409
    assert client.post(f"/tasks/{task}/place", json={"position": 0}).status_code == 422
    client.headers.pop("Authorization")
    assert client.get("/work/finished").status_code == 401
