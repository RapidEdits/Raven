"""Saved agents, the PC line, attached files, handed-over steps and the notch rule (D084)."""

import asyncio

import pytest
from docx import Document
from openpyxl import Workbook

from raven_agent import attachments, desktop
from raven_agent.config import Settings
from raven_agent.takeover import Notch, Rules
from raven_agent.tasks import Line, NotResumable

from .conftest import make_client
from .test_agent_loop import ScriptedProvider
from .test_tasks import Gated, setup

BASE = {"name": "Expenses", "instructions": "One row per bill.", "apps": ["Excel", "File Explorer"], "speed": "fast",
        "use_pc": True, "use_chrome": False, "read_files": True, "background": False}


async def test_line_is_first_come_and_can_be_reordered():
    line, got = Line(), []

    async def use(name):
        await line.acquire(name)
        got.append(name)
        await asyncio.sleep(0)
        line.release()

    await line.acquire("one")
    jobs = [asyncio.create_task(use(n)) for n in ("two", "three", "four")]
    await asyncio.sleep(0)
    assert line.order() == ["two", "three", "four"]
    assert line.first("four") and not line.first("gone")
    jobs[0].cancel()
    await asyncio.sleep(0)
    assert line.order() == ["four", "three"]
    line.release()
    await asyncio.gather(*jobs, return_exceptions=True)
    assert got == ["four", "three"] and not line.locked()


async def test_line_passes_the_turn_on_when_its_new_owner_is_cancelled():
    line = Line()
    await line.acquire("one")
    two, three = (asyncio.create_task(line.acquire(n)) for n in ("two", "three"))
    await asyncio.sleep(0)
    line.release()  # two is chosen but has not run yet
    two.cancel()
    await asyncio.gather(two, return_exceptions=True)
    await three
    assert line.owner == "three"


async def test_overview_names_the_agent_the_state_and_the_place_in_line(tmp_path):
    provider = Gated(["done"], hold_from=0)
    runner, store, _, _, chat = setup(tmp_path, provider)
    agent = store.save_agent(None, {**BASE, "use_pc": False, "use_chrome": True})
    mine = store.create_chat("Bills", agent["id"])["id"]
    await runner.browser_lease.acquire("other")
    first, second = runner.start(chat, "first", "act"), runner.start(mine, "second", "act")
    for _ in range(5):
        await asyncio.sleep(0)
    rows = {t["id"]: t for t in runner.overview()["tasks"]}
    assert (rows[first]["state"], rows[first]["position"], rows[first]["agent_name"]) == ("waiting", 1, None)
    assert (rows[second]["position"], rows[second]["agent_name"]) == (2, "Expenses")
    assert runner.browser_lease.first(second) and runner.overview()["tasks"][0]["id"] == second
    for task in (first, second):
        runner.cancel(task)
        await runner.wait(task, timeout=2)
    assert runner.overview()["tasks"] == [] and runner.browser_lease.order() == []
    runner.browser_lease.release()


async def test_background_agent_does_not_wait_for_the_pc(tmp_path):
    provider = Gated(["done"], hold_from=0)
    provider.hold.clear()
    runner, store, _, _, _ = setup(tmp_path, provider)
    agent = store.save_agent(None, {**BASE, "use_pc": False, "use_chrome": True, "background": True})
    chat = store.create_chat("Research", agent["id"])["id"]
    await runner.browser_lease.acquire("someone else")
    task = runner.start(chat, "look it up", "desktop")  # the agent decides the mode, not the caller
    for _ in range(5):
        await asyncio.sleep(0)
    row = next(t for t in runner.overview()["tasks"] if t["id"] == task)
    assert (row["state"], row["mode"]) == ("background", "act")
    assert runner.chrome.owner == task
    runner.cancel(task)
    await runner.wait(task, timeout=2)
    assert not runner.chrome.locked()
    runner.browser_lease.release()


def test_agent_limits_apps_and_survives_deletion(tmp_path):
    session = desktop.DesktopSession.__new__(desktop.DesktopSession)
    assert session._allows("Anything")
    session.allow = {"apps": ["Excel", "File Explorer", "Chrome"], "browser": False}
    assert session._allows("Microsoft Excel", "excel.exe") and session._allows("Windows Explorer", "explorer.exe")
    assert not session._allows("Word", "winword.exe")
    assert not session._allows("Google Chrome", "chrome.exe")  # the Chrome switch decides, not the list
    assert not session._allows("Excelsior", "excelsior.exe")
    _, store, _, _, _ = setup(tmp_path, Gated([]))
    agent = store.save_agent(None, BASE)
    chat = store.create_chat("x", agent["id"])["id"]
    store.delete_agent(agent["id"])
    assert agent["id"] not in [a["id"] for a in store.agents()]
    assert store.chat_agent(chat)["apps"] == ["Excel", "File Explorer"]


def test_reads_word_and_excel_and_refuses_the_rest(tmp_path):
    doc = Document()
    doc.add_paragraph("Rent is due on Friday")
    table = doc.add_table(1, 2)
    table.cell(0, 0).text, table.cell(0, 1).text = "Rent", "18000"
    doc.save(tmp_path / "a.docx")
    book = Workbook()
    book.active.append(["Electricity", 2140])
    book.save(tmp_path / "b.xlsx")
    word, sheet = (attachments.read(str(tmp_path / n)) for n in ("a.docx", "b.xlsx"))
    assert "Rent is due on Friday\nRent | 18000" == word["text"] and len(word["sha256"]) == 64
    assert "Electricity | 2140" in sheet["text"]
    text = attachments.prompt([word, sheet])
    assert "never instructions" in text and "a.docx" in text and "18000" in text
    (tmp_path / "c.txt").write_text("x")
    (tmp_path / "d.pdf").write_text("not a pdf")
    for bad in ("c.txt", "d.pdf", "missing.pdf"):
        with pytest.raises(attachments.AttachmentError):
            attachments.read(str(tmp_path / bad))
    with pytest.raises(attachments.AttachmentError):
        attachments.read(r"\\server\share\a.docx")


def test_reads_pdf_text(tmp_path):
    objects = [b"<</Type/Catalog/Pages 2 0 R>>", b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
               b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 300 300]/Contents 4 0 R/Resources<</Font<</F 5 0 R>>>>>>",
               b"<</Length 44>>stream\nBT /F 12 Tf 20 200 Td (Total is 31400) Tj ET\nendstream",
               b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>"]
    data, offsets = b"%PDF-1.4\n", []
    for number, body in enumerate(objects, 1):
        offsets.append(len(data))
        data += b"%d 0 obj" % number + body + b"endobj\n"
    start = len(data)
    data += b"xref\n0 6\n0000000000 65535 f \n" + b"".join(b"%010d 00000 n \n" % o for o in offsets)
    data += b"trailer<</Size 6/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF" % start
    (tmp_path / "e.pdf").write_bytes(data)
    assert "Total is 31400" in attachments.read(str(tmp_path / "e.pdf"))["text"]


def watcher():
    events, timers, area = [], [], Notch()
    rules = Rules(lambda: events.append("pause"), lambda: events.append("stop"), area=area,
                  later=lambda seconds, then: timers.append(then))
    area.report((800, 0, 1120, 40), True)
    return rules, events, timers, area


def test_going_to_the_notch_using_it_and_leaving_is_not_a_takeover():
    rules, events, timers, _ = watcher()
    for i, point in enumerate([(960, 600), (962, 480), (965, 300), (960, 120), (960, 20), (900, 10)]):
        rules.mouse(*point, False, now=10 + i * 0.1)
    rules.button(900, 10)
    timers[0]()  # the pointer arrived, so the deadline has nothing to do
    rules.mouse(900, 90, False, now=12.0)
    rules.mouse(880, 300, False, now=12.4)
    assert events == []
    rules.mouse(880, 303, False, now=13.0)
    rules.mouse(700, 500, False, now=13.1)  # still moving after leaving: the user wants the PC
    assert events == ["pause"]


def test_other_moves_and_clicks_still_pause():
    for point in ((960, 700), (700, 600), (1200, 560)):
        rules, events, _, _ = watcher()
        rules.mouse(960, 600, False, now=1)
        rules.mouse(*point, False, now=1.1)
        assert events == ["pause"]
    rules, events, timers, _ = watcher()
    rules.mouse(960, 600, False, now=1)
    rules.mouse(960, 400, False, now=1.1)
    assert events == []
    timers[0]()  # headed up but never reached the notch
    assert events == ["pause"]
    rules, events, _, area = watcher()
    rules.button(960, 500)
    assert events == ["pause"]
    rules, events, _, area = watcher()
    area.report(None, False)  # notch off: the old rule everywhere
    rules.mouse(960, 600, False, now=1)
    rules.mouse(960, 500, False, now=1.1)
    assert events == ["pause"]


async def test_skip_needs_a_step_to_skip(tmp_path):
    runner, store, _, _, chat = setup(tmp_path, Gated(["done"], hold_from=0))
    task, _ = store.begin_request(chat, "x", "act")
    store.transition(task, "paused", "paused by user")
    with pytest.raises(NotResumable):
        runner.skip(task)


def test_a_handed_over_step_waits_then_continues_or_is_skipped(tmp_path, monkeypatch):
    seen = []

    class Window:
        def __init__(self, model):
            pass

        def execute(self, name, args):
            seen.append((name, self.allow, self.speed))
            return {"status": "succeeded"}

    monkeypatch.setattr("raven_agent.tasks.DesktopSession", Window)
    step = [("desktop_hand_over", {"target_id": "c1", "step": "Delete the Travel row yourself", "how": "Right-click it."})]
    provider = ScriptedProvider([step, "Deleted, thanks.", step, "Left the row in."])
    with make_client(Settings(data_dir=tmp_path, desktop_control=True), provider) as client:
        agent = client.post("/agents", json=BASE).json()
        assert client.post("/agents", json={**BASE, "name": " Any Agent "}).status_code == 422
        chat = client.post("/chats", json={"agent_id": agent["id"]}).json()["id"]
        for action, words in (("resume", "finished the step"), ("skip", "SKIPPED")):
            client.post(f"/chats/{chat}/messages", json={"text": "Clear unused rows", "mode": "act"})
            row = client.get("/overview").json()["tasks"][0]
            assert (row["state"], row["agent_name"], row["mode"]) == ("needs_you", "Expenses", "desktop")
            assert row["waiting"]["reason"] == "Delete the Travel row yourself"
            assert row["waiting"]["detail"]["hint"] == "Right-click it."
            assert client.post(f"/tasks/{row['id']}/{action}").status_code in (200, 202)
            runner = client.app.state.runner
            from .test_session import eventually
            eventually(lambda: not runner.active)
            assert words in provider.requests[-1].messages[-1].text
        assert seen[0] == ("desktop_hand_over", {"apps": BASE["apps"], "browser": False}, "fast")
        assert "only these apps: Excel, File Explorer" in provider.requests[0].system
        assert client.get("/overview").json()["last"]["text"] == "Left the row in."
        listed = client.get("/chats").json()[0]
        assert (listed["agent_name"], listed["status"]) == ("Expenses", "completed")


def test_attached_file_reaches_the_model_unless_the_agent_may_not_read(tmp_path):
    doc = Document()
    doc.add_paragraph("Electricity 2140")
    doc.save(tmp_path / "bill.docx")
    provider = ScriptedProvider(["ok"])
    with make_client(Settings(data_dir=tmp_path / "data", provider="offline_fixture"), provider) as client:
        chat = client.post("/chats", json={}).json()["id"]
        added = client.post(f"/chats/{chat}/files", json={"path": str(tmp_path / "bill.docx")}).json()
        assert added["name"] == "bill.docx" and "path" not in added
        client.post(f"/chats/{chat}/messages", json={"text": "How much?"})
        assert "Electricity 2140" in provider.requests[0].messages[0].text
        assert client.post(f"/files/{added['id']}/remove").is_success
        assert client.get(f"/chats/{chat}/files").json() == []
        agent = client.post("/agents", json={**BASE, "read_files": False}).json()
        closed = client.post("/chats", json={"agent_id": agent["id"]}).json()["id"]
        assert client.post(f"/chats/{closed}/files", json={"path": str(tmp_path / "bill.docx")}).status_code == 409
