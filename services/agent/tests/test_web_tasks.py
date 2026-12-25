"""The faults behind the failed web tasks of 2026-12-22 (D085)."""
import json
import types

import comtypes
import pytest

from .conftest import make_client
from raven_agent import takeover
from raven_agent.agent import _uses_words
from raven_agent.config import Settings
from raven_agent.desktop import DesktopSession
from raven_agent.providers.base import ToolCall
from raven_agent.takeover import Notch, Rules
from .test_voice_live import ScriptedProvider, _desktop_client

GONE = comtypes.COMError(-2147220991, "gone", (None,) * 5)


class Chrome:
    """Just enough of a browser: tabs with an address each, and what keys and typing do to them."""

    def __init__(self, monkeypatch, hiccups=0):
        self.tabs, self.front, self.address_focused, self.hiccups, self.sent = {1: "https://user.example"}, 1, False, hiccups, []
        monkeypatch.setattr(DesktopSession, "own_tabs", set())
        monkeypatch.setattr("raven_agent.desktop.time.sleep", lambda s: None)

    def session(self):
        s = object.__new__(DesktopSession)
        s.user = types.SimpleNamespace(GetForegroundWindow=lambda: 1, SetThreadDpiAwarenessContext=lambda x: 0)
        s.selected, s.observed, s.allow = types.SimpleNamespace(handle=1, pid=1, app="Google Chrome"), True, None
        s._in_browser, s._sample, s._settle_input = lambda: True, lambda: None, lambda *a, **k: None
        s._ready, s._recover, s._listed = lambda: None, lambda: {}, lambda w: False
        s._foreground, s._check_input = lambda: s.selected, lambda: None
        s._look = lambda changes: {}
        s._tab, s._key, s._scan_ui, s._send = lambda: (1, self.front), self.key, self.read, lambda items: self.sent.append("char")
        return s

    def key(self, chord):
        self.sent.append(chord)
        if chord == "Ctrl+T":
            self.front = max(self.tabs) + 1
            self.tabs[self.front] = ""
        if chord in ("Ctrl+T", "Ctrl+L"):
            self.address_focused = True
        if chord == "Enter":
            self.tabs[self.front], self.address_focused = "https://loaded.example", False

    def read(self, **kw):
        if self.hiccups:
            self.hiccups -= 1
            raise GONE
        return {"app": "Google Chrome", "editable_focused": self.address_focused, "secret_focused": False, "items": [],
                "focused_name": "address and search bar" if self.address_focused else "",
                "address_empty": not self.tabs[self.front]}


def test_a_brief_read_error_while_the_tab_opens_does_not_fail_the_search(monkeypatch):
    chrome = Chrome(monkeypatch, hiccups=2)
    out = chrome.session().execute("desktop_open_url", {"url": "https://www.google.com/search?q=prime+video"})
    assert out["status"] == "succeeded" and chrome.sent[-1] == "Enter"


def test_sent_input_is_not_called_a_failure_when_only_the_look_after_it_failed(monkeypatch):
    s = Chrome(monkeypatch).session()

    def look(changes):
        raise GONE
    s._look = look
    out = s.execute("desktop_open_url", {"url": "https://example.com"})
    assert out["status"] == "succeeded" and "could not be read" in out["note"]


def test_raven_knows_its_own_tab_after_a_pause_and_in_the_next_task(monkeypatch):
    chrome = Chrome(monkeypatch)
    assert chrome.session().execute("desktop_key", {"keys": "Ctrl+T"})["status"] == "succeeded"
    later = chrome.session()  # a resumed or new task gets a new session
    assert later.execute("desktop_type", {"text": "prime video"})["status"] == "succeeded"


def test_the_users_own_tab_is_still_never_overwritten(monkeypatch):
    chrome = Chrome(monkeypatch)
    s = chrome.session()
    s.execute("desktop_key", {"keys": "Ctrl+T"})
    chrome.front = 1  # the user went back to their tab
    s.execute("desktop_key", {"keys": "Ctrl+L"})
    out = s.execute("desktop_type", {"text": "prime video"})
    assert out["status"] == "failed" and "user's own tab" in out["error"]["message"]
    s.execute("desktop_open_url", {"url": "https://example.com"})
    assert chrome.tabs[1] == "https://user.example"


def test_an_address_uses_the_blank_tab_raven_just_opened_but_never_replaces_a_page(monkeypatch):
    chrome = Chrome(monkeypatch)
    chrome.session().execute("desktop_key", {"keys": "Ctrl+T"})
    chrome.session().execute("desktop_open_url", {"url": "https://one.example"})
    assert len(chrome.tabs) == 2  # no second blank tab
    chrome.session().execute("desktop_open_url", {"url": "https://two.example"})
    assert len(chrome.tabs) == 3


@pytest.mark.parametrize("name,args,uses", [
    ("desktop_open_url", {"url": "https://g.co/?q=prime"}, True), ("navigate", {"url": "https://g.co/?q=prime"}, True),
    ("desktop_plan", {"steps": [{"action": "focus", "app": "Chrome"}, {"action": "open_url", "url": "https://g.co"}]}, True),
    ("desktop_plan", {"steps": [{"action": "focus", "app": "Chrome"}]}, False), ("desktop_launch", {"app": "Chrome"}, False)])
def test_what_counts_as_using_the_users_words(name, args, uses):
    assert _uses_words(ToolCall(name, args)) is uses


def test_a_search_planned_before_the_sentence_ended_is_not_run(tmp_path, monkeypatch):
    """Live: "search for prime" was opened although "video" arrived while the model was still planning."""
    model = ScriptedProvider([[("desktop_open_url", {"url": "https://g.co/?q=prime"})],
                              [("desktop_open_url", {"url": "https://g.co/?q=prime+video"})], "Done."])
    runner, generate = [], model.generate

    async def planning(req):
        out = await generate(req)
        if len(model.requests) == 1:
            r = runner[0]
            r.steer(next(iter(r.active)), "The user finished the sentence: search for prime video", redirect=False)
        return out
    model.generate = planning
    client, _ = _desktop_client(tmp_path, monkeypatch, model, lambda r: None)
    runner.append(client.app.state.runner)
    with client:
        chat = client.post("/chats", json={}).json()["id"]
        client.post(f"/chats/{chat}/messages", json={"text": "search for prime", "mode": "desktop"})
    results = [json.loads(m.text) for m in model.requests[-1].messages if m.role == "tool"]
    assert [r["status"] for r in results] == ["failed", "succeeded"]
    assert results[0]["error"]["code"] == "user_speaking"


def _session(monkeypatch, outcomes):
    class Fake:
        def __init__(self, model):
            pass

        def execute(self, name, args):
            return outcomes.pop(0)
    monkeypatch.setattr("raven_agent.tasks.DesktopSession", Fake)


def _run(tmp_path, model):
    with make_client(Settings(data_dir=tmp_path, desktop_control=True), model) as client:
        chat = client.post("/chats", json={}).json()["id"]
        client.post(f"/chats/{chat}/messages", json={"text": "search for prime video", "mode": "desktop"})
        return client.get(f"/chats/{chat}").json()


FAILED = {"status": "failed", "error": {"code": "desktop_control", "message": "The browser did not open a new tab."}}
OPEN = ("desktop_open_url", {"url": "https://g.co/?q=prime+video"})


def test_success_is_not_claimed_right_after_a_failed_step(tmp_path, monkeypatch):
    _session(monkeypatch, [FAILED, {"status": "succeeded"}])
    model = ScriptedProvider([[OPEN], "I searched for prime video.", [OPEN], "The results are open."])
    _run(tmp_path, model)
    assert "did not open a new tab" in model.requests[2].messages[-1].text and len(model.requests) == 4


def test_the_check_is_made_once_per_failure(tmp_path, monkeypatch):
    _session(monkeypatch, [FAILED])
    model = ScriptedProvider([[OPEN], "I searched.", "I could not open the search."])
    _run(tmp_path, model)
    assert len(model.requests) == 3


def test_typing_with_no_box_focused_points_a_web_search_to_its_address(monkeypatch):
    out = Chrome(monkeypatch).session().execute("desktop_type", {"text": "easy pasta recipes"})
    assert out["status"] == "failed" and "desktop_open_url" in out["error"]["message"]


def test_how_to_start_is_repeated_until_a_step_has_worked(tmp_path, monkeypatch):
    class Seeing:
        def __init__(self, model):
            self.outcomes = [FAILED, {"status": "succeeded"}]

        def execute(self, name, args):
            return self.outcomes.pop(0)

        def view_screen(self):
            return ["aGk="], None, "The screen now."
    monkeypatch.setattr("raven_agent.tasks.DesktopSession", Seeing)
    model = ScriptedProvider([[OPEN], [OPEN], "The results are open."])
    with make_client(Settings(data_dir=tmp_path, desktop_control=True, screen_vision=True), model) as client:
        chat = client.post("/chats", json={}).json()["id"]
        client.post(f"/chats/{chat}/messages", json={"text": "search for prime video", "mode": "desktop"})
    from raven_agent.desktop import START
    assert [START in r.messages[-1].text for r in model.requests] == [True, True, False]


def test_page_tools_appear_only_once_navigate_has_opened_a_tab():
    import asyncio

    from .test_agent_loop import FakeBridge
    from raven_agent.agent import NEEDS_TAB, BrowserAgent

    session = types.SimpleNamespace(execute=lambda name, args: {"status": "succeeded"}, vision=None)
    model = ScriptedProvider([[OPEN], [("navigate", {"url": "https://example.com/"})], "Done."])
    asyncio.run(BrowserAgent(model, FakeBridge(), desktop_session=session).run("t", [], "search for prime video"))
    offered = [{t.name for t in r.tools} for r in model.requests]
    assert all("navigate" in names for names in offered)
    assert [bool(names & NEEDS_TAB) for names in offered] == [False, False, True]


def test_a_resumed_pc_task_is_not_sent_to_a_tab_it_never_had():
    from raven_agent.agent import web_rules
    assert "never desktop input" not in web_rules(True) and "desktop_open_url" in web_rules(True)


def watcher():
    events = []
    return Rules(lambda: events.append("pause"), lambda: events.append("stop"), area=Notch(), later=lambda s, f: None), events


def test_small_bumps_do_not_add_up_to_a_takeover():
    rules, events = watcher()
    for i in range(20):
        rules.mouse(100 + 15 * i, 100, False, now=10.0 + 5 * i)
    assert events == []


def test_a_bump_after_raven_moved_the_pointer_is_measured_from_there():
    rules, events = watcher()
    rules.mouse(100, 100, False, now=10.0)
    rules.mouse(1500, 800, True, now=12.0)
    rules.mouse(1502, 801, False, now=14.0)
    assert events == []
    for i in range(6):
        rules.mouse(1502 + 30 * i, 801, False, now=14.1 + i * 0.02)
    assert events == ["pause"]


def test_leaving_the_resume_button_is_not_a_takeover_but_a_click_or_key_is():
    rules, events = watcher()
    rules.begin(10.0)
    rules.mouse(100, 100, False, now=10.1)
    rules.mouse(600, 500, False, now=10.8)
    assert events == []
    rules.key(0xAF, False, 10.9)  # volume up
    assert events == []
    rules.button(600, 500)
    assert events == ["pause"]
    assert takeover.START_S <= 2
