"""T-WEB-11..14: waiting_for_user for approvals/handover/payment; approval endpoint."""
import time

import pytest
from fastapi.testclient import TestClient

from raven_agent.app import create_app
from raven_agent.config import Settings
from raven_agent.db import connect, migrate
from raven_agent.documents.store import DocumentStore
from raven_agent.store import Store
from raven_agent.tasks import NotResumable, TaskRunner

from .test_agent_loop import ScriptedProvider
from .test_agent_safety import Bridge
from .test_tasks import setup

APPROVE_TURNS = [[("navigate", {"url": "https://mail.example/"})],
                 [("request_approval", {"summary": "Send reply", "target_id": "e1", "kind": "send"})],
                 [("observe_page", {})], [("click_element", {"target_id": "e1"})], "Sent."]


async def test_request_approval_parks_task_waiting_for_user(tmp_path):
    runner, store, _, _, chat = setup(tmp_path, ScriptedProvider(APPROVE_TURNS), Bridge())
    tid = runner.start(chat, "reply to priya", "act")
    t = await runner.wait(tid, 5)
    assert t["status"] == "waiting_for_user" and t["result"]["waiting"]["kind"] == "approval"
    assert t["result"]["waiting"]["detail"]["summary"] == "Send reply"


async def test_plain_resume_is_refused_while_approval_pending(tmp_path):
    runner, *_, chat = setup(tmp_path, ScriptedProvider(APPROVE_TURNS), Bridge())
    tid = runner.start(chat, "reply", "act")
    await runner.wait(tid, 5)
    with pytest.raises(NotResumable):
        runner.resume(tid)


async def test_approve_resumes_and_click_runs(tmp_path):
    b = Bridge()
    runner, *_, chat = setup(tmp_path, ScriptedProvider(APPROVE_TURNS), b)
    tid = runner.start(chat, "reply", "act")
    await runner.wait(tid, 5)
    runner.resume(tid, decision="approve")
    t = await runner.wait(tid, 5)
    assert t["status"] == "completed" and len([c for c in b.calls if c[0] == "act"]) == 1


async def test_waiting_state_survives_restart(tmp_path):
    runner, store, _, _, chat = setup(tmp_path, ScriptedProvider(APPROVE_TURNS), Bridge())
    tid = runner.start(chat, "reply", "act")
    await runner.wait(tid, 5)
    settings = Settings(data_dir=tmp_path, provider="offline_fixture")
    conn = connect(settings.db_path)
    migrate(conn)
    store2 = Store(conn)
    runner2 = TaskRunner(settings, store2, DocumentStore(store2, tmp_path), Bridge(), lambda: ScriptedProvider(["Sent."]))
    assert store2.get_task(tid)["status"] == "waiting_for_user"
    runner2.resume(tid, decision="deny")
    t = await runner2.wait(tid, 5)
    assert t["status"] == "completed"


async def test_decision_for_non_approval_wait_is_refused(tmp_path):
    runner, store, _, _, chat = setup(tmp_path, ScriptedProvider(["x"]), Bridge())
    tid, _ = store.begin_request(chat, "g", "act")
    store.transition(tid, "paused", "p")
    with pytest.raises(NotResumable):
        runner.resume(tid, decision="approve")


def test_approval_endpoint(tmp_path):
    p = ScriptedProvider(APPROVE_TURNS)
    app = create_app(Settings(data_dir=tmp_path, provider="offline_fixture"), provider=p)
    app.state.runner.bridge = Bridge()
    token = (tmp_path / "service-token").read_text().strip()
    with TestClient(app, headers={"Authorization": f"Bearer {token}"}) as http:
        chat = http.post("/chats", json={}).json()["id"]
        r = http.post(f"/chats/{chat}/messages", json={"text": "reply", "mode": "act", "wait": True})
        assert r.status_code == 202, r.text
        tid = r.json()["task_id"]
        info = http.get(f"/tasks/{tid}").json()
        assert info["status"] == "waiting_for_user" and info["result"]["waiting"]["kind"] == "approval"
        # plain resume is refused with guidance
        pr = http.post(f"/tasks/{tid}/resume")
        assert pr.status_code == 409 and "use Approve or Deny" in pr.json()["error"]["message"]
        assert http.post(f"/tasks/{tid}/approval", json={"decision": "maybe"}).status_code == 422
        ok = http.post(f"/tasks/{tid}/approval", json={"decision": "approve"})
        assert ok.status_code == 202 and ok.json() == {"task_id": tid}
        for _ in range(200):
            if http.get(f"/tasks/{tid}").json()["status"] == "completed":
                break
            time.sleep(0.02)
        assert http.get(f"/tasks/{tid}").json()["status"] == "completed"
        # no longer waiting: 409
        assert http.post(f"/tasks/{tid}/approval", json={"decision": "approve"}).status_code == 409
