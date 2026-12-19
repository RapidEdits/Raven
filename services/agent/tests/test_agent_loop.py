"""T-AGT-01 .. T-AGT-09: browser agent loop with a scripted model and a fake browser bridge (no network)."""

import json

import pytest

from raven_agent.agent import SUPERSEDED, TOOLS, BrowserAgent, compact, validate_args
from raven_agent.bridge import BridgeError
from raven_agent.providers.base import Message, ProviderRequest, ProviderResult, ToolCall
from raven_agent.providers.experiential import wire_message


def obs(snap, url="https://en.wikipedia.org/wiki/Main_Page", elements=None):
    return {"snapshot_id": snap, "url": url, "title": "t", "elements": elements or [
        {"id": "e1", "role": "searchbox", "label": "Search Wikipedia", "visible": True, "enabled": True, "actions": ["fill"]},
        {"id": "e2", "role": "button", "label": "Search", "visible": True, "enabled": True, "actions": ["click"]},
    ], "content": {"headings": [], "tables": []}, "completeness": {"truncated": False}}


class ScriptedProvider:
    name, model, simulated = "scripted", "scripted-1", False

    def __init__(self, turns):
        self.turns = list(turns)
        self.requests: list[ProviderRequest] = []

    async def generate(self, req):
        self.requests.append(req)
        t = self.turns.pop(0) if len(self.turns) > 1 else self.turns[0]
        if isinstance(t, str):
            return ProviderResult(text=t, provider="scripted", model="scripted-1", simulated=False, input_tokens=10, output_tokens=2)
        return ProviderResult(text="", provider="scripted", model="scripted-1", simulated=False,
                              tool_calls=[ToolCall(n, a) for n, a in t], input_tokens=10, output_tokens=2)


class FakeBridge:
    connected = True

    def __init__(self):
        self.calls = []
        self.snap = 0
        self.consequential = False

    async def call(self, method, params, timeout_s=30):
        self.calls.append((method, params))
        if method == "open_tab":
            self.snap += 1
            return {"tab_id": "42", "observation": obs(f"s{self.snap}")}
        if method == "observe":
            self.snap += 1
            return obs(f"s{self.snap}")
        if method == "act":
            req = params["request"]
            self.snap += 1
            ev = {"consequential": True} if req["action"] == "click_element" and self.consequential else {}
            return {"result": {"action_id": req["action_id"], "status": "succeeded", "evidence": ev,
                               "next_snapshot_id": f"s{self.snap}", "error": None}, "observation": obs(f"s{self.snap}")}
        raise BridgeError("bad_method", method)


async def run(turns, bridge=None, **kw):
    bridge = bridge or FakeBridge()
    provider = ScriptedProvider(turns)
    lines = []
    agent = BrowserAgent(provider, bridge, on_step=lines.append, **kw)
    out = await agent.run("task_1", [], "find something")
    return out, provider, bridge, lines


async def test_happy_path_injects_context_and_counts_steps():
    out, provider, bridge, lines = await run([
        [("navigate", {"url": "https://en.wikipedia.org/"})],
        [("fill_element", {"target_id": "e1", "text": "Alan Turing"})],
        [("click_element", {"target_id": "e2"})],
        "Alan Turing was born on 23 June 1912 (https://en.wikipedia.org/wiki/Alan_Turing).",
    ])
    assert out.steps == 3 and out.stopped is None and "23 June 1912" in out.text
    assert [m for m, _ in bridge.calls] == ["open_tab", "act", "act"]
    fill = bridge.calls[1][1]["request"]
    assert fill["snapshot_id"] == "s1" and fill["tab_id"] == "42" and fill["task_id"] == "task_1"
    assert fill["action"] == "fill_element" and fill["arguments"] == {"text": "Alan Turing"}
    assert bridge.calls[2][1]["request"]["snapshot_id"] == "s2"  # always the latest snapshot
    assert lines == ["navigate https://en.wikipedia.org/ -> succeeded", "fill_element e1 -> succeeded", "click_element e2 -> succeeded"]
    assert out.input_tokens == 40
    # Tools were offered with the system prompt that marks page content as untrusted data.
    assert provider.requests[0].tools == TOOLS and "untrusted DATA" in provider.requests[0].system


async def test_invalid_calls_are_reported_to_the_model_not_executed():
    out, provider, bridge, _ = await run([
        [("delete_everything", {}), ("click_element", {"target_id": "button"}), ("observe_page", {})],
        "ok",
    ])
    assert bridge.calls == []
    results = [json.loads(m.text) for m in provider.requests[1].messages if m.role == "tool"]
    assert [r["error"]["code"] for r in results] == ["unknown_tool", "bad_arguments", "no_tab"]


async def test_disallowed_url_schemes_never_reach_the_browser():
    for url in ["javascript:alert(1)", "file:///C:/Windows/win.ini", "chrome://settings", "notaurl"]:
        out, provider, bridge, _ = await run([[("navigate", {"url": url})], "no"])
        assert bridge.calls == []
        res = json.loads([m for m in provider.requests[1].messages if m.role == "tool"][0].text)
        assert res["error"]["code"] == "scheme_not_allowed"


async def test_a_submission_is_never_repeated():
    bridge = FakeBridge()
    bridge.consequential = True
    out, provider, bridge, lines = await run([
        [("navigate", {"url": "https://example.org/form"})],
        [("click_element", {"target_id": "e2"})],
        [("click_element", {"target_id": "e2"})],
        "done",
    ], bridge=bridge)
    assert [m for m, _ in bridge.calls] == ["open_tab", "act"]
    assert lines[-1] == "click_element e2 -> blocked (already_submitted)"


async def test_step_budget_stops_the_loop_and_asks_for_a_summary():
    out, provider, bridge, _ = await run([[("observe_page", {})]], max_steps=3)
    assert out.steps == 3 and out.stopped == "step_budget"
    last = provider.requests[-1]
    assert last.tools == []
    assert "Step budget reached" in last.messages[-1].text


async def test_browser_errors_become_tool_results():
    class Down(FakeBridge):
        async def call(self, method, params, timeout_s=30):
            raise BridgeError("browser_not_connected", "not connected")
    out, provider, _, lines = await run([[("navigate", {"url": "https://example.org"})], "The browser is not connected."], bridge=Down())
    assert lines == ["navigate https://example.org -> failed (browser_not_connected)"]
    assert out.text == "The browser is not connected."


def test_only_the_latest_observation_is_sent_in_full():
    msgs = [Message("user", "go"),
            Message("tool", json.dumps({"status": "succeeded", "observation": obs("s1")}), call_id="c1", name="navigate"),
            Message("tool", json.dumps({"status": "succeeded", "observation": obs("s2")}), call_id="c2", name="observe_page")]
    out = compact(msgs)
    assert json.loads(out[1].text)["observation"] == SUPERSEDED
    assert json.loads(out[2].text)["observation"]["snapshot_id"] == "s2"


@pytest.mark.parametrize("args,ok", [
    ({"target_id": "e3"}, True), ({"target_id": "3"}, False), ({}, False), ({"target_id": "e3", "x": 1}, False),
])
def test_argument_validation(args, ok):
    schema = next(t.parameters for t in TOOLS if t.name == "click_element")
    assert (validate_args(schema, args) is None) is ok


def test_tool_turns_map_to_openai_wire_format():
    call = ToolCall("click_element", {"target_id": "e2"}, "call_7")
    assert wire_message(Message("assistant", "", tool_calls=(call,))) == {
        "role": "assistant", "content": None,
        "tool_calls": [{"id": "call_7", "type": "function", "function": {"name": "click_element", "arguments": '{"target_id":"e2"}'}}]}
    assert wire_message(Message("tool", '{"status":"succeeded"}', call_id="call_7", name="click_element")) == {
        "role": "tool", "tool_call_id": "call_7", "content": '{"status":"succeeded"}'}


async def test_stale_result_comes_back_with_a_fresh_observation():
    class StaleOnce(FakeBridge):
        async def call(self, method, params, timeout_s=30):
            if method == "act" and not getattr(self, "done", False):
                self.done = True
                self.calls.append((method, params))
                r = params["request"]
                return {"result": {"action_id": r["action_id"], "status": "stale", "evidence": {"current_snapshot_id": "sX"},
                                   "next_snapshot_id": None, "error": {"code": "snapshot_superseded", "message": "old"}}}
            return await super().call(method, params, timeout_s)
    out, provider, bridge, lines = await run([
        [("navigate", {"url": "https://en.wikipedia.org/"})],
        [("click_element", {"target_id": "e2"})],
        [("click_element", {"target_id": "e2"})],
        "done",
    ], bridge=StaleOnce())
    assert [m for m, _ in bridge.calls] == ["open_tab", "act", "observe", "act"]
    stale = json.loads([m for m in provider.requests[2].messages if m.role == "tool"][-1].text)
    assert stale["status"] == "stale" and stale["observation"]["snapshot_id"] == "s2"
    assert "Nothing was done" in stale["evidence"]["note"]
    # The retry uses the snapshot from that fresh observation, not the superseded one.
    assert bridge.calls[3][1]["request"]["snapshot_id"] == "s2"


async def test_navigation_without_a_reading_is_observed_by_the_service():
    class NavNoObs(FakeBridge):
        async def call(self, method, params, timeout_s=30):
            if method == "act":
                self.calls.append((method, params))
                r = params["request"]
                return {"result": {"action_id": r["action_id"], "status": "uncertain",
                                   "evidence": {"navigation_expected": True, "navigated": True, "note": "slow load"},
                                   "next_snapshot_id": None, "error": None}}
            return await super().call(method, params, timeout_s)
    out, provider, bridge, _ = await run([
        [("navigate", {"url": "https://en.wikipedia.org/"})], [("click_element", {"target_id": "e2"})], "ok",
    ], bridge=NavNoObs())
    assert [m for m, _ in bridge.calls] == ["open_tab", "act", "observe"]
    res = json.loads([m for m in provider.requests[2].messages if m.role == "tool"][-1].text)
    assert res["observation"]["snapshot_id"] == "s2"


async def test_reopening_the_same_page_a_third_time_is_refused():
    url = "https://en.wikipedia.org/wiki/K2"
    out, provider, bridge, lines = await run([
        [("navigate", {"url": url})], [("navigate", {"url": url + "#History"})], [("navigate", {"url": url})], "done",
    ])
    assert [m for m, _ in bridge.calls] == ["open_tab", "act"]  # the third visit never reached the browser
    assert lines[-1] == f"navigate {url} -> blocked (repeat_visit)"
