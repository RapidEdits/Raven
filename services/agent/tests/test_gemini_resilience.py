"""T-PRV-04 .. T-PRV-09: retry, Retry-After, model fallback, in-flight dedup, Gemma, structured output.

Stubbed SDK only: no network, no key. Sleeps are recorded instead of awaited.
"""

import asyncio
from types import SimpleNamespace

import pytest
from google.genai import errors

from raven_agent.providers.base import Message, ProviderError, ProviderRequest, ToolSchema, parse_json_object
from raven_agent.providers.gemini import GeminiProvider

from .test_gemini_adapter import response, text_part


def api_error(code, details=None, headers=None):
    body = {"error": {"message": "boom", "status": "X", **({"details": details} if details else {})}}
    resp = SimpleNamespace(headers=headers) if headers is not None else None
    return errors.APIError(code, body, resp)


HANG = object()  # outcome: the call never returns


class ScriptedModels:
    """Returns / raises outcomes in order. An outcome may be a dict {model: outcome} for per-model behaviour."""

    def __init__(self, script, delay=0.0):
        self.script, self.delay, self.calls = list(script), delay, []

    async def generate_content(self, *, model, contents, config):
        self.calls.append(SimpleNamespace(model=model, contents=contents, config=config))
        if self.delay:
            await asyncio.sleep(self.delay)
        outcome = self.script.pop(0) if len(self.script) > 1 else self.script[0]
        if isinstance(outcome, dict):
            outcome = outcome[model]
        if outcome is HANG:
            await asyncio.sleep(10)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


def make(script, *, delay=0.0, **kw):
    models = ScriptedModels(script, delay)
    sleeps: list[float] = []

    async def fake_sleep(s):
        sleeps.append(s)

    p = GeminiProvider(api_key=None, client=SimpleNamespace(aio=SimpleNamespace(models=models)), sleep=fake_sleep,
                       **{"model": "primary", **kw})
    return p, models, sleeps


REQ = ProviderRequest(system="sys", messages=[Message("user", "hi")], timeout_s=30)
OK = response([text_part("ok")])


async def test_transient_5xx_retried_with_exponential_backoff():
    p, models, sleeps = make([api_error(503), api_error(500), OK])
    r = await p.generate(REQ)
    assert r.text == "ok" and len(models.calls) == 3
    assert sleeps == [0.8, 1.6]
    assert p.stats["retries"] == 2 and p.stats["network"] == 3


async def test_transient_gives_up_after_max_attempts():
    p, models, sleeps = make([api_error(503)], max_attempts=3)
    with pytest.raises(ProviderError) as ei:
        await p.generate(REQ)
    assert ei.value.code == "unavailable" and len(models.calls) == 3 and sleeps == [0.8, 1.6]


async def test_persistent_overload_falls_back_for_this_request_only():
    p, models, sleeps = make([{"primary": api_error(503), "fb1": OK}], fallback_models=["fb1"])
    r = await p.generate(REQ)
    assert r.text == "ok"
    assert [c.model for c in models.calls] == ["primary"] * 3 + ["fb1"]
    assert sleeps == [0.8, 1.6]
    assert p.model == "primary"  # not sticky: overload is transient
    assert p.stats["overload_fallbacks"] == 1 and p.stats["model_switches"] == 0


async def test_overload_on_every_model_reports_unavailable():
    p, models, _ = make([api_error(503)], fallback_models=["fb1"], max_attempts=2)
    with pytest.raises(ProviderError) as ei:
        await p.generate(REQ)
    assert ei.value.code == "unavailable" and ei.value.retryable is True
    assert [c.model for c in models.calls] == ["primary", "primary", "fb1", "fb1"]


@pytest.mark.parametrize("exc,expected", [
    (api_error(503, headers={"retry-after": "2"}), 2.0),
    (api_error(503, details=[{"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": "7s"}]), 7.0),
    (api_error(503, headers={"retry-after": "999"}), 30.0),  # capped
])
async def test_server_requested_delay_is_honoured(exc, expected):
    p, _, sleeps = make([exc, OK])
    await p.generate(ProviderRequest(system="s", messages=[Message("user", "x")], timeout_s=60))
    assert sleeps == [expected]


async def test_retry_never_overruns_the_request_deadline():
    p, models, sleeps = make([api_error(503, headers={"retry-after": "20"}), OK])
    with pytest.raises(ProviderError) as ei:
        await p.generate(ProviderRequest(system="s", messages=[Message("user", "x")], timeout_s=5))
    assert ei.value.code == "unavailable" and sleeps == [] and len(models.calls) == 1


async def test_rate_limit_switches_to_fallback_model_and_sticks():
    switches = []
    p, models, sleeps = make(
        [{"primary": api_error(429), "fb1": OK}],
        fallback_models=["fb1", "fb2"], on_model_switch=lambda a, b, why: switches.append((a, b)),
    )
    r = await p.generate(REQ)
    assert [c.model for c in models.calls] == ["primary", "fb1"]
    assert sleeps == []  # quota: move on immediately rather than wait on the exhausted model
    assert r.text == "ok" and p.model == "fb1" and p.primary_model == "primary"
    assert switches == [("primary", "fb1")]
    assert p.stats["rate_limited"] == 1 and p.stats["model_switches"] == 1

    await p.generate(ProviderRequest(system="s", messages=[Message("user", "next")]))
    assert models.calls[-1].model == "fb1"  # sticky: exhausted model is not retried first


async def test_all_models_rate_limited():
    p, models, _ = make([api_error(429)], fallback_models=["fb1"], max_attempts=2)
    with pytest.raises(ProviderError) as ei:
        await p.generate(REQ)
    assert ei.value.code == "rate_limited" and ei.value.retryable is True
    assert "All configured Gemini models" in ei.value.message
    assert [c.model for c in models.calls] == ["primary", "fb1", "fb1"]


async def test_rate_limit_without_fallback_backs_off_on_same_model():
    p, models, sleeps = make([api_error(429), OK])
    r = await p.generate(REQ)
    assert r.text == "ok" and [c.model for c in models.calls] == ["primary", "primary"] and sleeps == [0.8]


async def test_unusable_fallback_model_is_skipped():
    p, models, _ = make([{"primary": api_error(429), "missing": api_error(404), "fb2": OK}],
                        fallback_models=["missing", "fb2"])
    r = await p.generate(REQ)
    assert r.text == "ok" and [c.model for c in models.calls] == ["primary", "missing", "fb2"]


async def test_auth_error_is_not_retried_or_switched():
    p, models, sleeps = make([api_error(403)], fallback_models=["fb1"])
    with pytest.raises(ProviderError) as ei:
        await p.generate(REQ)
    assert ei.value.code == "auth" and len(models.calls) == 1 and sleeps == []


async def test_identical_concurrent_requests_share_one_call():
    p, models, _ = make([OK], delay=0.05)
    a, b = await asyncio.gather(p.generate(REQ), p.generate(REQ))
    assert a == b and len(models.calls) == 1
    assert p.stats["network"] == 1 and p.stats["deduped"] == 1
    await p.generate(REQ)  # results are not cached: a later identical request goes to the network
    assert len(models.calls) == 2


async def test_cancelling_one_waiter_does_not_cancel_the_shared_call():
    p, models, _ = make([OK], delay=0.05)
    first = asyncio.ensure_future(p.generate(REQ))
    second = asyncio.ensure_future(p.generate(REQ))
    await asyncio.sleep(0)
    first.cancel()
    assert (await second).text == "ok"


async def test_gemma_folds_system_prompt_into_user_turn():
    p, models, _ = make([OK], model="gemma-test")
    await p.generate(ProviderRequest(system="be brief", messages=[Message("user", "hi")]))
    call = models.calls[0]
    assert call.config.system_instruction is None
    assert call.contents[0].parts[0].text == "be brief\n\nhi"


async def test_gemma_skipped_for_requests_with_tools():
    p, models, _ = make([{"primary": api_error(429), "gemma-x": OK, "fb": OK}], fallback_models=["gemma-x", "fb"])
    req = ProviderRequest(system="s", messages=[Message("user", "x")],
                          tools=[ToolSchema("observe_page", "Observe", {"type": "object"})])
    await p.generate(req)
    assert [c.model for c in models.calls] == ["primary", "fb"]


async def test_structured_output_config():
    schema = {"type": "object", "properties": {"a": {"type": "string"}}}
    p, models, _ = make([OK])
    await p.generate(ProviderRequest(system="s", messages=[Message("user", "x")], response_schema=schema, temperature=0))
    cfg = models.calls[0].config
    assert cfg.response_mime_type == "application/json" and cfg.response_json_schema == schema and cfg.temperature == 0


@pytest.mark.parametrize("text,expected", [
    ('{"a": 1}', {"a": 1}),
    ('```json\n{"a": 1}\n```', {"a": 1}),
    ('Sure! {"a": {"b": 2}} hope that helps', {"a": {"b": 2}}),
])
def test_parse_json_object(text, expected):
    assert parse_json_object(text) == expected


def test_parse_json_object_rejects_prose():
    with pytest.raises(ProviderError) as ei:
        parse_json_object("no json here")
    assert ei.value.code == "malformed"


async def test_hung_model_hands_over_to_fallback():
    p, models, sleeps = make([{"primary": HANG, "fb1": OK}], fallback_models=["fb1"], attempt_timeout_s=0.05)
    r = await p.generate(REQ)
    assert r.text == "ok" and [c.model for c in models.calls] == ["primary", "fb1"] and sleeps == []
    assert p.stats["attempt_timeouts"] == 1 and p.model == "primary"


async def test_hung_model_without_fallback_is_retried():
    p, models, sleeps = make([HANG, OK], attempt_timeout_s=0.05)
    r = await p.generate(REQ)
    assert r.text == "ok" and [c.model for c in models.calls] == ["primary", "primary"] and sleeps == [0.8]


async def test_overall_timeout_still_applies_when_attempt_cap_exceeds_budget():
    p, _, _ = make([HANG], attempt_timeout_s=20)
    with pytest.raises(ProviderError) as ei:
        await p.generate(ProviderRequest(system="s", messages=[Message("user", "x")], timeout_s=0.05))
    assert ei.value.code == "timeout" and "0.05 s" in ei.value.message


async def test_tool_turns_map_to_gemini_function_parts():
    from raven_agent.providers.base import ToolCall
    p, models, _ = make([OK])
    call = ToolCall("click_element", {"target_id": "e2"}, "call_7")
    await p.generate(ProviderRequest(system="s", messages=[
        Message("user", "go"), Message("assistant", "", tool_calls=(call,)),
        Message("tool", '{"status": "succeeded"}', call_id="call_7", name="click_element")]))
    contents = models.calls[0].contents
    assert contents[1].role == "model" and contents[1].parts[0].function_call.name == "click_element"
    assert contents[1].parts[0].function_call.args == {"target_id": "e2"}
    fr = contents[2].parts[0].function_response
    assert contents[2].role == "user" and fr.name == "click_element" and fr.id == "call_7"
    assert fr.response == {"status": "succeeded"}


async def test_rate_limit_switch_expires_after_cooldown():
    now = {"t": 1000.0}
    p, models, _ = make([{"primary": api_error(429), "fb1": OK}], fallback_models=["fb1"])
    p._clock = lambda: now["t"]
    await p.generate(REQ)
    assert p.model == "fb1"
    models.script = [OK]
    now["t"] += 60
    await p.generate(ProviderRequest(system="s", messages=[Message("user", "within cooldown")]))
    assert models.calls[-1].model == "fb1"
    now["t"] += 61  # 121 s after the switch
    await p.generate(ProviderRequest(system="s", messages=[Message("user", "after cooldown")]))
    assert models.calls[-1].model == "primary" and p.model == "primary"
