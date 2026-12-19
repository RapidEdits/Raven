"""Skydive S7: model rotation across providers under a per-model request-per-minute cap. No network."""

import asyncio
import base64

import pytest

from raven_agent.providers.base import Message, ProviderError, ProviderRequest, ProviderResult, ToolCall
from raven_agent.providers.rotation import Member, RotatingProvider, build_rotation, parse_rotation


class Clock:
    def __init__(self):
        self.t = 1000.0
        self.slept = []

    def __call__(self):
        return self.t

    async def sleep(self, s):
        self.slept.append(s)
        self.t += s


class Fake:
    def __init__(self, name, model, outcomes=None):
        self.name, self.model, self.outcomes, self.calls = name, model, list(outcomes or []), 0

    async def generate(self, request):
        self.calls += 1
        out = self.outcomes.pop(0) if self.outcomes else "ok"
        if isinstance(out, ProviderError):
            raise out
        return ProviderResult(text=out, provider=self.name, model=self.model, simulated=False)


REQ = ProviderRequest(system="", messages=[Message("user", "hi")], timeout_s=60)


def rotation(*fakes, rpm=2):
    clock = Clock()
    return RotatingProvider([Member(f, rpm) for f in fakes], clock=clock, sleep=clock.sleep), clock


def run(coro):
    return asyncio.run(coro)


def test_parse_rotation():
    assert parse_rotation("gemini:a, experiential:b@0 ,experiential:c@5", 10) == [
        ("gemini", "a", 10), ("experiential", "b", 0), ("experiential", "c", 5)]
    with pytest.raises(ProviderError):
        parse_rotation("gemini-only", 10)
    with pytest.raises(ProviderError):
        parse_rotation(" , ", 10)


def test_spills_to_next_model_before_the_cap_and_returns_after_a_minute():
    a, b = Fake("gemini", "a"), Fake("experiential", "b")
    p, clock = rotation(a, b, rpm=2)
    served = [run(p.generate(REQ)).model for _ in range(4)]
    assert served == ["a", "a", "b", "b"]  # never a third call to a in one minute
    clock.t += 61
    assert run(p.generate(REQ)).model == "a"
    assert p.stats["rotations"] == 2


def test_waits_when_every_model_is_at_its_cap():
    a, b = Fake("gemini", "a"), Fake("experiential", "b")
    p, clock = rotation(a, b, rpm=1)
    run(p.generate(REQ))
    clock.t += 10
    run(p.generate(REQ))
    assert run(p.generate(REQ)).model == "a"  # waited for a's slot, the oldest
    assert clock.slept == [50.0]


def test_gives_up_when_the_wait_would_pass_the_timeout():
    p, clock = rotation(Fake("gemini", "a"), rpm=1)
    run(p.generate(REQ))
    with pytest.raises(ProviderError) as exc:
        run(p.generate(ProviderRequest(system="", messages=REQ.messages, timeout_s=20)))
    assert exc.value.code == "rate_limited"


def test_rate_limited_model_rests_for_retry_after():
    err = ProviderError("rate_limited", "429", retryable=True)
    err.retry_after_s = 30.0
    a, b = Fake("gemini", "a", [err]), Fake("experiential", "b")
    p, clock = rotation(a, b, rpm=10)
    assert run(p.generate(REQ)).model == "b"
    assert run(p.generate(REQ)).model == "b"  # a still resting
    clock.t += 31
    assert run(p.generate(REQ)).model == "a"


def test_uncapped_paid_model_first_and_out_of_credits_falls_back():
    sol = Fake("experiential", "sol", ["ok", ProviderError("config", "402 no credits")])
    free = Fake("gemini", "free")
    clock = Clock()
    p = RotatingProvider([Member(sol, 0), Member(free, 10)], clock=clock, sleep=clock.sleep)
    assert [run(p.generate(REQ)).model for _ in range(3)] == ["sol", "free", "free"]
    assert sol.calls == 2  # resting after the 402, not asked again


def test_overload_moves_on_without_resting_and_bad_request_stops():
    a = Fake("gemini", "a", [ProviderError("unavailable", "503", retryable=True)])
    b = Fake("experiential", "b")
    p, _ = rotation(a, b, rpm=10)
    assert run(p.generate(REQ)).model == "b"
    assert run(p.generate(REQ)).model == "a"  # not rested
    c = Fake("gemini", "c", [ProviderError("malformed", "400")])
    p, _ = rotation(c, Fake("experiential", "d"), rpm=10)
    with pytest.raises(ProviderError) as exc:
        run(p.generate(REQ))
    assert exc.value.code == "malformed"


def test_build_skips_providers_without_a_key():
    def make(provider, model):
        if provider == "experiential":
            raise ProviderError("config", "no key")
        return Fake(provider, model)

    p = build_rotation("experiential:x, gemini:y", 10, make)
    assert [m.label for m in p.members] == ["gemini:y"]
    with pytest.raises(ProviderError):
        build_rotation("experiential:x", 10, make)


def test_gemini_marks_tool_calls_from_another_model():
    from google.genai import types

    from raven_agent.providers.gemini import FOREIGN_CALL_SIGNATURE, _content

    foreign = Message("assistant", "", tool_calls=(ToolCall("a", {}, "c1"), ToolCall("b", {}, "c2")))
    parts = _content(foreign, types).parts
    assert parts[0].thought_signature == FOREIGN_CALL_SIGNATURE and parts[1].thought_signature is None
    own = Message("assistant", "", tool_calls=(ToolCall("a", {}, "c1", base64.b64encode(b"sig").decode()),
                                               ToolCall("b", {}, "c2")))
    parts = _content(own, types).parts
    assert parts[0].thought_signature == b"sig" and parts[1].thought_signature is None
