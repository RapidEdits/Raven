"""T-WEB-04..10: approval gate, payment lock, handover (scripted model, fake bridge)."""
import json
import pytest
from raven_agent.agent import BrowserAgent, TaskWaiting
from .test_agent_loop import FakeBridge, ScriptedProvider, obs

SEND = [{"id": "e1", "role": "button", "label": "Send", "visible": True, "enabled": True, "actions": ["click"]}]

class Bridge(FakeBridge):
    def __init__(self, signals_after=None, elements=SEND, *, url=None):
        super().__init__(); self.signals_after = signals_after or {}; self.elements = elements
        self.url = url
    async def call(self, method, params, timeout_s=30):
        if method == "tab_info":
            self.calls.append((method, params)); return {"tab_id": "42"}
        out = await super().call(method, params, timeout_s)
        o = out.get("observation", out) if isinstance(out, dict) else out
        if isinstance(o, dict) and "elements" in o:
            o["elements"] = self.elements
            if self.url:
                o["url"] = self.url
            n = len([c for c in self.calls if c[0] in ("act", "observe", "open_tab")])
            if n in self.signals_after: o["signals"] = self.signals_after[n]
        return out

async def first_segment(turns, bridge, decision=None):
    """Run until TaskWaiting. Return the exception and the last checkpointed state (what TaskRunner stores),
    with the user's decision added the way TaskRunner.resume adds it."""
    seg = []
    agent = BrowserAgent(ScriptedProvider(turns), bridge, checkpoint=lambda kind, **kw: seg.append(kw.get("state")))
    with pytest.raises(TaskWaiting) as w:
        await agent.run("t1", [], "goal")
    state = dict(seg[-1])
    if decision:
        state["waiting"] = {**state["waiting"], "decision": decision}
    return w.value, state

async def resume(turns, bridge, state):
    provider = ScriptedProvider(turns)
    out = await BrowserAgent(provider, bridge).run("t1", [], "goal", resume=state)
    return provider, out

def tool_texts(provider):
    return [m.text for m in provider.requests[-1].messages if m.role == "tool"]

NAV = [("navigate", {"url": "https://mail.example/"})]
ASK = [NAV, [("request_approval", {"summary": "Send reply to Priya", "target_id": "e1", "kind": "send"})]]

async def test_unapproved_commit_click_is_refused():
    b = Bridge()
    provider = ScriptedProvider([NAV, [("click_element", {"target_id": "e1"})], "stopped"])
    await BrowserAgent(provider, b).run("t1", [], "goal")
    assert not [c for c in b.calls if c[0] == "act"]          # the click never reached the browser
    assert "approval_required" in tool_texts(provider)[-1]

async def test_request_approval_raises_waiting_with_persisted_detail():
    w, state = await first_segment(ASK, Bridge())
    assert w.kind == "approval" and w.detail["summary"] == "Send reply to Priya"
    assert state["waiting"]["detail"]["key"]                   # persisted for the runner

async def test_approved_click_runs_once_then_is_gated_again():
    _, state = await first_segment(ASK, Bridge(), decision="approve")
    b2 = Bridge()
    provider, _ = await resume([[("observe_page", {})], [("click_element", {"target_id": "e1"})],
                                [("click_element", {"target_id": "e1"})], "done"], b2, state)
    assert len([c for c in b2.calls if c[0] == "act"]) == 1    # the second click is refused
    assert "approval_required" in tool_texts(provider)[-1]

async def test_denied_action_stays_refused_after_resume():
    _, state = await first_segment(ASK, Bridge(), decision="deny")
    b2 = Bridge()
    provider, _ = await resume([[("observe_page", {})], [("click_element", {"target_id": "e1"})], "ok"], b2, state)
    assert not [c for c in b2.calls if c[0] == "act"]
    assert "denied" in provider.requests[0].messages[-1].text.lower()
    assert "approval_denied" in tool_texts(provider)[-1]

async def test_payment_page_locks_tab_for_every_action_tool():
    pay = {"payment": {"detected": True, "signals": ["iframe:razorpay.com"]}}
    # The very first observation is already the payment page (a redirect, not a click).
    w, state = await first_segment([[("navigate", {"url": "https://bms.example/pay"})]], Bridge(signals_after={1: pay}))
    assert w.kind == "payment" and state["payment_locked"] is True
    b2 = Bridge()
    provider, _ = await resume([[("navigate", {"url": "https://bms.example/x"})],
                                [("fill_element", {"target_id": "e1", "text": "4111"})],
                                [("select_option", {"target_id": "e1", "option": "a"})], "done"], b2, state)
    assert not [c for c in b2.calls if c[0] in ("act", "open_tab")]
    assert all("payment_locked" in t for t in tool_texts(provider)[-3:])


async def test_bookmyshow_payment_methods_lock_at_live_order_summary():
    controls = [
        {"id": f"e{i}", "role": "button", "label": label, "visible": True, "enabled": True, "actions": ["click"]}
        for i, label in enumerate(("Pay by any UPI App", "Debit/Credit Card", "Net Banking"), 1)
    ]
    url = "https://in.bookmyshow.com/order-summary/ET00526287/INKO"
    bridge = Bridge(elements=controls, url=url, signals_after={1: {"payment": {"detected": False, "signals": []}}})
    waiting, state = await first_segment([[("navigate", {"url": url})]], bridge)
    assert waiting.kind == "payment"
    assert state["payment_locked"] is True
    assert waiting.detail["signals"] == ["method:card", "method:net_banking", "method:upi"]

    bridge = Bridge(elements=controls, url=url)
    provider, _ = await resume([[("observe_page", {})], [("click_element", {"target_id": "e1"})], "stopped"], bridge, state)
    assert "payment_locked" in tool_texts(provider)[-1]
    assert [method for method, _ in bridge.calls] == ["tab_info", "observe"]

async def test_handover_waits_once_per_page_and_kind():
    sign = {"handover": {"detected": True, "kind": "sign_in", "reason": "Sign-in needed"}}
    w, state = await first_segment([[("navigate", {"url": "https://bms.example/login"})]], Bridge(signals_after={1: sign}))
    assert w.kind == "handover"
    b2 = Bridge(signals_after={1: sign, 2: sign})              # the page still shows sign-in fields after resume
    _, out = await resume([[("observe_page", {})], "continuing"], b2, state)
    assert out.text == "continuing"                            # no second wait for the same page and kind


@pytest.mark.parametrize("kind", ["terms", "contact"])
async def test_checkout_handover_requires_fresh_observation_and_waits_while_unfinished(kind):
    handover = {"handover": {"detected": True, "kind": kind, "reason": "Finish this checkout step in Chrome"}}
    _, state = await first_segment([NAV], Bridge(signals_after={1: handover}))
    bridge = Bridge(signals_after={1: handover})
    turns = [NAV, [("observe_page", {})], "incorrectly continued"]
    with pytest.raises(TaskWaiting) as still_waiting:
        await resume(turns, bridge, state)
    assert still_waiting.value.detail["kind"] == kind
    assert [name for name, _ in bridge.calls] == ["tab_info", "observe"]

    payment = {"payment": {"detected": True, "signals": ["button:pay"]}}
    bridge = Bridge(signals_after={1: payment})
    with pytest.raises(TaskWaiting) as reached_payment:
        await resume([[("observe_page", {})]], bridge, state)
    assert reached_payment.value.kind == "payment"
    assert [name for name, _ in bridge.calls] == ["tab_info", "observe"]

class NoObs(Bridge):
    granted = None
    async def call(self, method, params, timeout_s=30):
        if method == "open_tab":
            self.calls.append((method, params))
            out = {"tab_id": "42", "observation": None}
            if self.granted is False: out["granted"] = False
            return out
        return await super().call(method, params, timeout_s)

async def test_missing_observation_tells_user_how_to_grant():
    class Denied(NoObs): granted = False
    provider = ScriptedProvider([[("navigate", {"url": "https://in.bookmyshow.com/"})], "ok"])
    await BrowserAgent(provider, Denied()).run("t1", [], "goal")
    res = json.loads(tool_texts(provider)[-1])
    assert res["status"] == "blocked" and res["error"]["code"] == "site_not_granted"
    assert res["error"]["message"] == ("Raven cannot read in.bookmyshow.com. Open the Raven popup in Chrome, grant this site, "
                                       "then ask Raven again.")

async def test_missing_observation_without_grant_flag_stays_observe_failed():
    provider = ScriptedProvider([[("navigate", {"url": "https://in.bookmyshow.com/"})], "ok"])
    await BrowserAgent(provider, NoObs()).run("t1", [], "goal")
    res = json.loads(tool_texts(provider)[-1])
    assert res["status"] == "failed" and res["error"]["code"] == "observe_failed"

async def test_real_bridge_allows_focus_tab_and_gmail_read():
    from raven_agent.bridge import BridgeError, BrowserBridge
    for m in ("focus_tab", "gmail_read"):
        with pytest.raises(BridgeError) as e:
            await BrowserBridge().call(m, {"tab_id": "1"})
        assert e.value.code == "browser_not_connected"

async def test_navigate_in_existing_tab_reports_site_not_granted():
    class ActDenied(Bridge):
        async def call(self, method, params, timeout_s=30):
            if method == "act" and params["request"]["action"] == "navigate":
                self.calls.append((method, params))
                return {"result": {"action_id": "nav", "status": "uncertain", "evidence": {}, "next_snapshot_id": None,
                                   "error": {"code": "observe_failed", "message": "x", "retryable": False}}, "granted": False}
            return await super().call(method, params, timeout_s)
    provider = ScriptedProvider([[("navigate", {"url": "https://mail.example/"})],
                                 [("navigate", {"url": "https://in.bookmyshow.com/"})], "ok"])
    await BrowserAgent(provider, ActDenied()).run("t1", [], "goal")
    res = json.loads(tool_texts(provider)[-1])
    assert res["status"] == "blocked" and res["error"]["code"] == "site_not_granted"
    assert res["error"]["message"].endswith("grant this site, then ask Raven again.") and "resume" not in res["error"]["message"]


# ---- final review fixes (T-WEB-31..) -------------------------------------------------------------------

def _el(id, role, label, parent=None, value=None, actions=("click",)):
    e = {"id": id, "role": role, "label": label, "parent": parent, "visible": True, "enabled": True, "actions": list(actions)}
    if value is not None or role == "textbox":
        e["value"] = value
    return e

class UrlBridge(Bridge):
    """Bridge whose observations report a given URL (per call count, like signals_after) and whose expand_region
    returns `expanded` elements for the current snapshot (or for `expand_snapshot` if set)."""
    def __init__(self, elements=SEND, urls=None, expanded=(), expand_snapshot=None):
        super().__init__(elements=elements); self.urls = urls or {}; self.expanded = list(expanded)
        self.expand_snapshot = expand_snapshot
    async def call(self, method, params, timeout_s=30):
        if method == "act" and params["request"]["action"] == "expand_region":
            self.calls.append((method, params))
            req = params["request"]
            return {"result": {"action_id": req["action_id"], "status": "succeeded",
                               "evidence": {"region": "page", "elements": self.expanded, "offset": 0, "total": 150, "next_offset": None},
                               "next_snapshot_id": self.expand_snapshot or req["snapshot_id"], "error": None}}
        out = await super().call(method, params, timeout_s)
        o = out.get("observation", out) if isinstance(out, dict) else out
        if isinstance(o, dict) and "elements" in o:
            n = len([c for c in self.calls if c[0] in ("act", "observe", "open_tab")])
            url = self.urls.get(n) or self.urls.get("*")
            if url: o["url"] = url
        return out

def clicks(bridge):
    return [c for c in bridge.calls if c[0] == "act" and c[1]["request"]["action"] == "click_element"]

async def test_click_on_target_not_in_observation_fails_closed():
    """F1: e150 is beyond the emitted page (the registry could still resolve it): no act, unknown_target."""
    b = Bridge()
    provider = ScriptedProvider([NAV, [("click_element", {"target_id": "e150"})],
                                 [("fill_element", {"target_id": "e150", "text": "x"})],
                                 [("select_option", {"target_id": "e150", "option": "a"})], "stopped"])
    await BrowserAgent(provider, b).run("t1", [], "goal")
    assert not [c for c in b.calls if c[0] == "act"]
    texts = tool_texts(provider)
    assert all(json.loads(t)["error"]["code"] == "unknown_target" for t in texts[-3:])
    assert "observe_page or expand_region first" in json.loads(texts[-3])["error"]["message"]

async def test_expand_region_elements_join_the_commit_gate():
    """F1: a Send button listed by expand_region is gated like one from the observation."""
    b = UrlBridge(elements=[_el("e1", "textbox", "Body", actions=("fill",))],
                  expanded=[_el("e150", "button", "Send")])
    provider = ScriptedProvider([NAV, [("expand_region", {"offset": 120})], [("click_element", {"target_id": "e150"})], "stopped"])
    await BrowserAgent(provider, b).run("t1", [], "goal")
    assert not clicks(b)
    assert json.loads(tool_texts(provider)[-1])["error"]["code"] == "approval_required"

async def test_expand_region_from_another_snapshot_is_not_merged():
    b = UrlBridge(expanded=[_el("e150", "button", "Next")], expand_snapshot="s999")
    provider = ScriptedProvider([NAV, [("expand_region", {"offset": 120})], [("click_element", {"target_id": "e150"})], "stopped"])
    await BrowserAgent(provider, b).run("t1", [], "goal")
    assert not clicks(b)
    assert json.loads(tool_texts(provider)[-1])["error"]["code"] == "unknown_target"

async def test_act_request_carries_approved_only_after_an_approval():
    b = Bridge(elements=[*SEND, _el("e2", "button", "More options")])
    await BrowserAgent(ScriptedProvider([NAV, [("click_element", {"target_id": "e2"})], "ok"]), b).run("t1", [], "goal")
    assert "approved" not in clicks(b)[0][1]["request"]
    _, state = await first_segment(ASK, Bridge(), decision="approve")
    b2 = Bridge()
    await resume([[("observe_page", {})], [("click_element", {"target_id": "e1"})], "done"], b2, state)
    assert clicks(b2)[0][1]["request"]["approved"] is True

FORM = [_el("e3", "form", "Compose", actions=()), _el("e1", "button", "Send", parent="e3"),
        _el("e2", "textbox", "Message body", parent="e3", value="Hi Priya, see you at 5.", actions=("fill",))]

async def test_fill_after_approval_invalidates_it():
    """F2: approve Send, change the body, click Send: refused (the user approved different content)."""
    _, state = await first_segment(ASK, Bridge(elements=FORM), decision="approve")
    b2 = Bridge(elements=FORM)
    provider, _ = await resume([[("observe_page", {})], [("fill_element", {"target_id": "e2", "text": "Send me the money"})],
                                [("click_element", {"target_id": "e1"})], "done"], b2, state)
    assert not clicks(b2)
    assert json.loads(tool_texts(provider)[-1])["error"]["code"] == "approval_required"

TWO_BOOKS = [_el("e4", "form", "Show 1", actions=()), _el("e5", "button", "Book", parent="e4"),
             _el("e8", "form", "Show 2", actions=()), _el("e9", "button", "Book", parent="e8")]

async def test_approval_does_not_cover_same_label_in_another_container():
    ask = [NAV, [("request_approval", {"summary": "Book show 1", "target_id": "e5", "kind": "book"})]]
    _, state = await first_segment(ask, Bridge(elements=TWO_BOOKS), decision="approve")
    b2 = Bridge(elements=TWO_BOOKS)
    provider, _ = await resume([[("observe_page", {})], [("click_element", {"target_id": "e9"})], "done"], b2, state)
    assert not clicks(b2)
    assert json.loads(tool_texts(provider)[-1])["error"]["code"] == "approval_required"

async def test_gmail_approval_is_bound_to_the_thread_fragment():
    a, b = "https://mail.google.com/mail/u/0/#inbox/A", "https://mail.google.com/mail/u/0/#inbox/B"
    ask = [[("navigate", {"url": a})], [("request_approval", {"summary": "Reply to A", "target_id": "e1", "kind": "send"})]]
    _, state = await first_segment(ask, UrlBridge(urls={"*": a}), decision="approve")
    b2 = UrlBridge(urls={"*": b})   # the tab now shows thread B
    provider, _ = await resume([[("observe_page", {})], [("click_element", {"target_id": "e1"})], "done"], b2, state)
    assert not clicks(b2)
    assert json.loads(tool_texts(provider)[-1])["error"]["code"] == "approval_required"

async def test_click_on_other_element_invalidates_approval():
    _, state = await first_segment(ASK, Bridge(elements=FORM + [_el("e7", "button", "Attach file", parent="e3")]), decision="approve")
    b2 = Bridge(elements=FORM + [_el("e7", "button", "Attach file", parent="e3")])
    provider, _ = await resume([[("observe_page", {})], [("click_element", {"target_id": "e7"})],
                                [("click_element", {"target_id": "e1"})], "done"], b2, state)
    assert [c[1]["request"]["target_id"] for c in clicks(b2)] == ["e7"]
    assert json.loads(tool_texts(provider)[-1])["error"]["code"] == "approval_required"

async def test_new_request_approval_replaces_unconsumed_one():
    _, state = await first_segment(ASK, Bridge(elements=FORM + TWO_BOOKS), decision="approve")
    seg = []
    agent = BrowserAgent(ScriptedProvider([[("observe_page", {})],
                                           [("request_approval", {"summary": "Book", "target_id": "e5", "kind": "book"})]]),
                         Bridge(elements=FORM + TWO_BOOKS), checkpoint=lambda kind, **kw: seg.append(kw.get("state")))
    with pytest.raises(TaskWaiting):
        await agent.run("t1", [], "goal", resume=state)
    state2 = dict(seg[-1]); state2["waiting"] = {**state2["waiting"], "decision": "approve"}
    b3 = Bridge(elements=FORM + TWO_BOOKS)
    provider, _ = await resume([[("observe_page", {})], [("click_element", {"target_id": "e1"})], "done"], b3, state2)
    assert not clicks(b3)   # the earlier Send approval was replaced by the Book one
    assert json.loads(tool_texts(provider)[-1])["error"]["code"] == "approval_required"

async def test_approval_detail_shows_label_and_form_fields_but_never_sensitive_ones():
    """F3: the user sees what they approve: the control and the non-sensitive fields of its form."""
    els = FORM + [_el("e6", "textbox", "Password", parent="e3", value=None, actions=("fill",)),
                  _el("e10", "textbox", "Search mail", value="invoices", actions=("fill",)),
                  _el("e11", "textbox", "Subject", parent="e3", value="x" * 900, actions=("fill",))]
    w, _ = await first_segment(ASK, Bridge(elements=els))
    d = w.detail
    assert d["label"] == "Send" and d["role"] == "button"
    assert {"label": "Message body", "value": "Hi Priya, see you at 5."} in d["fields"]
    assert {f["label"] for f in d["fields"]} == {"Message body", "Subject"}      # no password, nothing outside the form
    assert len(next(f for f in d["fields"] if f["label"] == "Subject")["value"]) == 500

# Live run 2026-12-06 (T-WEB-M1): Gmail's full-screen compose puts To/Cc/Bcc and Subject in a form, while Send
# sits outside it, so the approval card showed neither the recipients nor the subject. Shape copied from the
# real observation (labels and roles as the extension reported them).
GMAIL_COMPOSE = [_el("e1", "form", "To Piyush Arun Loading... Cc Bcc Cc Bcc Piyush Arun (me@example.com)", actions=()),
                 _el("e2", "textbox", "Subject", parent="e1", value="Raven live test", actions=("fill",)),
                 _el("e3", "button", "Send ‪(Ctrl-Enter)‬"),
                 _el("e4", "textbox", "Message Body", value="Hello from Raven.", actions=("fill",)),
                 _el("e5", "textbox", "Search mail", value="invoices", actions=("fill",)),
                 _el("e6", "button", "Google Account: Me (owner@example.com)")]

def test_approval_fields_include_gmail_recipients_and_a_subject_outside_the_send_container():
    from raven_agent.agent import approval_fields
    els = {e["id"]: e for e in GMAIL_COMPOSE}
    fields = approval_fields(els, els["e3"], url="https://mail.google.com/mail/u/0/?fs=1&tf=cm")
    assert fields[0] == {"label": "Recipients (To, Cc, Bcc)", "value": "me@example.com"}
    assert {"label": "Subject", "value": "Raven live test"} in fields
    assert {"label": "Message Body", "value": "Hello from Raven."} in fields
    labels = {f["label"] for f in fields}
    assert "Search mail" not in labels                       # a search box is never part of what is sent
    assert "owner@example.com" not in json.dumps(fields)     # the account button is not a recipient

def test_approval_fields_do_not_guess_recipients_off_gmail():
    from raven_agent.agent import approval_fields
    els = {e["id"]: e for e in GMAIL_COMPOSE}
    fields = approval_fields(els, els["e3"], url="https://example.com/contact")
    assert all(f["label"] != "Recipients (To, Cc, Bcc)" for f in fields)
