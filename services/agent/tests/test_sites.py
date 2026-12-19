"""T-WEB-15: site recipes are matched by host and injected once per task."""
from raven_agent.sites import recipe_for
from .test_agent_loop import run


def test_recipe_matching():
    assert recipe_for("https://mail.google.com/mail/u/0/#inbox")[0] == "gmail"
    assert recipe_for("https://in.bookmyshow.com/explore/home/mumbai")[0] == "bookmyshow"
    assert recipe_for("https://en.wikipedia.org/") is None and recipe_for(None) is None
    assert "accessibility seat selection" in recipe_for("https://in.bookmyshow.com/x")[1].lower()


async def test_recipe_note_is_added_once(monkeypatch):
    import raven_agent.agent as ag
    monkeypatch.setattr(ag, "recipe_for", lambda url: ("demo", "DEMO RECIPE") if url else None)
    out, provider, bridge, lines = await run([[("navigate", {"url": "https://en.wikipedia.org/"})], [("observe_page", {})], "done"])
    texts = [m.text for m in provider.requests[-1].messages]
    assert sum("DEMO RECIPE" in t for t in texts) == 1


async def test_recipe_state_is_persisted():
    import raven_agent.agent as ag
    st = ag._TaskBrowser(recipes_sent={"gmail"})
    agent = ag.BrowserAgent(None, None)
    assert agent._state([], st, 0, 0, 0, 0)["recipes_sent"] == ["gmail"]


def _patch_recipe(monkeypatch):
    import raven_agent.agent as ag
    monkeypatch.setattr(ag, "recipe_for", lambda url: ("demo", "DEMO RECIPE") if url else None)


def _assert_note_after_tool_results(msgs):
    """Every tool message follows its assistant message with no user message in between; the note comes after."""
    idx = [i for i, m in enumerate(msgs) if "DEMO RECIPE" in m.text]
    assert len(idx) == 1 and msgs[idx[0]].role == "user"
    a = max(i for i, m in enumerate(msgs) if m.role == "assistant" and m.tool_calls and i < idx[0])
    n = len(msgs[a].tool_calls)
    assert [m.role for m in msgs[a + 1:a + 1 + n]] == ["tool"] * n
    assert idx[0] == a + 1 + n


async def test_recipe_note_waits_for_all_tool_results_of_the_turn(monkeypatch):
    _patch_recipe(monkeypatch)
    out, provider, bridge, lines = await run([[("navigate", {"url": "https://en.wikipedia.org/"}), ("observe_page", {})], "done"])
    _assert_note_after_tool_results(provider.requests[-1].messages)


async def test_recipe_note_on_a_waiting_step_is_checkpointed_after_tool_results(monkeypatch):
    import pytest
    from raven_agent.agent import BrowserAgent, TaskWaiting, messages_from_json
    from .test_agent_loop import ScriptedProvider
    from .test_agent_safety import Bridge
    _patch_recipe(monkeypatch)
    sign = {"handover": {"detected": True, "kind": "sign_in", "reason": "Sign-in needed"}}
    seg = []
    agent = BrowserAgent(ScriptedProvider([[("navigate", {"url": "https://bms.example/login"}), ("observe_page", {})]]),
                         Bridge(signals_after={1: sign}), checkpoint=lambda kind, **kw: seg.append(kw.get("state")))
    with pytest.raises(TaskWaiting):
        await agent.run("t1", [], "goal")
    _assert_note_after_tool_results(messages_from_json(seg[-1]["messages"]))
    assert seg[-1]["recipes_sent"] == ["demo"]
