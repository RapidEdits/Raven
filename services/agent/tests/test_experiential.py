"""T-PRV-10 .. T-PRV-16: Experiential gateway adapter. httpx.MockTransport only: no network, no key."""

import asyncio
import json

import httpx
import pytest

from raven_agent.config import Settings
from raven_agent.providers import build_provider
from raven_agent.providers.base import Message, ProviderError, ProviderRequest, ToolSchema
from raven_agent.providers.experiential import ExperientialProvider

REQ = ProviderRequest(system="sys", messages=[Message("user", "hi"), Message("assistant", "hello"), Message("user", "again")],
                      max_output_tokens=77, timeout_s=30)


def ok_body(content="Hi there", model="deepseek-v4-flash", tool_calls=None, finish="stop"):
    msg = {"role": "assistant", "content": content, "reasoning_content": "internal thoughts"}
    if tool_calls:
        msg["tool_calls"] = tool_calls
    return {"id": "chatcmpl-1", "model": model, "provider": "fireworks",
            "choices": [{"index": 0, "message": msg, "finish_reason": finish}],
            "usage": {"prompt_tokens": 12, "completion_tokens": 5, "cost": 0.00001, "is_byok": False}}


def err(status, code, message="boom", headers=None):
    return httpx.Response(status, json={"error": {"code": code, "message": message, "type": "x", "param": None}},
                          headers=headers or {})


def make(responses, **kw):
    """responses: list of httpx.Response or callables(request) -> Response, consumed in order (last repeats)."""
    seen: list[httpx.Request] = []
    script = list(responses)

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        r = script.pop(0) if len(script) > 1 else script[0]
        return r(request) if callable(r) else r

    sleeps: list[float] = []

    async def fake_sleep(s):
        sleeps.append(s)

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    p = ExperientialProvider(api_key="xpl_test", client=client, sleep=fake_sleep, **{"model": "deepseek-v4-flash", **kw})
    return p, seen, sleeps


def body_of(req: httpx.Request) -> dict:
    return json.loads(req.content)


async def test_request_mapping():
    p, seen, _ = make([httpx.Response(200, json=ok_body())])
    await p.generate(REQ)
    req = seen[0]
    assert str(req.url) == "https://api.experientiallabs.ai/v1/chat/completions"
    assert req.headers["authorization"] == "Bearer xpl_test"
    assert req.headers["idempotency-key"].startswith("raven-")
    b = body_of(req)
    assert b["model"] == "deepseek-v4-flash" and b["max_tokens"] == 77
    assert [m["role"] for m in b["messages"]] == ["system", "user", "assistant", "user"]
    assert b["messages"][0]["content"] == "sys"
    assert b["gateway"]["retry"] == {"max_attempts_per_route": 1, "max_total_attempts": 3}
    assert "tools" not in b and "response_format" not in b and "temperature" not in b


async def test_tools_and_structured_output_mapping():
    p, seen, _ = make([httpx.Response(200, json=ok_body())])
    schema = {"type": "object", "properties": {"a": {"type": "string"}}}
    await p.generate(ProviderRequest(system="s", messages=[Message("user", "x")], temperature=0, response_schema=schema,
                                     tools=[ToolSchema("observe_page", "Observe", {"type": "object"})]))
    b = body_of(seen[0])
    assert b["tools"] == [{"type": "function", "function": {"name": "observe_page", "description": "Observe", "parameters": {"type": "object"}}}]
    assert b["tool_choice"] == "auto" and b["temperature"] == 0
    assert b["response_format"] == {"type": "json_schema", "json_schema": {"name": "response", "schema": schema}}


async def test_result_mapping_ignores_reasoning():
    p, _, _ = make([httpx.Response(200, json=ok_body())])
    r = await p.generate(REQ)
    assert (r.text, r.input_tokens, r.output_tokens, r.finish_reason) == ("Hi there", 12, 5, "stop")
    assert r.provider == "experiential" and r.model == "deepseek-v4-flash" and r.simulated is False
    assert "internal thoughts" not in r.text


async def test_tool_call_result():
    calls = [{"id": "call_1", "type": "function", "function": {"name": "click_element", "arguments": '{"target_id": "e3"}'}}]
    p, _, _ = make([httpx.Response(200, json=ok_body(content=None, tool_calls=calls, finish="tool_calls"))])
    r = await p.generate(REQ)
    assert r.tool_calls[0].name == "click_element" and r.tool_calls[0].arguments == {"target_id": "e3"}
    assert r.tool_calls[0].call_id == "call_1"


@pytest.mark.parametrize("body", [
    {"choices": []},
    ok_body(content=""),
    ok_body(content=None, tool_calls=[{"id": "c", "function": {"name": "x", "arguments": "{not json"}}]),
    ok_body(content=None, tool_calls=[{"id": "c", "function": {"name": "", "arguments": "{}"}}]),
])
async def test_malformed_responses(body):
    p, seen, _ = make([httpx.Response(200, json=body)])
    with pytest.raises(ProviderError) as ei:
        await p.generate(REQ)
    assert ei.value.code == "malformed" and len(seen) == 1  # never retried


async def test_empty_completion_warning_is_not_retried():
    p, seen, _ = make([httpx.Response(200, json=ok_body(), headers={"x-gateway-warning": "empty_completion"})])
    with pytest.raises(ProviderError) as ei:
        await p.generate(REQ)
    assert ei.value.code == "malformed" and len(seen) == 1


@pytest.mark.parametrize("status,code,expected,retryable", [
    (401, "invalid_key", "auth", False),
    (402, "card_required", "config", False),
    (403, "model_not_granted", "config", False),
    (403, "uncensored_access_suspended", "auth", False),
    (400, "context_length_exceeded", "malformed", False),
    (400, "refusal", "malformed", False),
    (400, "unsupported_capability", "config", False),
    (409, "idempotency_conflict", "malformed", False),
    (429, "insufficient_quota", "rate_limited", False),
    (429, "rate_limit_exceeded", "rate_limited", True),
    (429, "unavailable_route", "rate_limited", True),
    (502, "all_routes_failed", "unavailable", True),
    (503, "gateway_unavailable", "unavailable", True),
])
async def test_error_mapping(status, code, expected, retryable):
    p, _, _ = make([err(status, code)], max_attempts=1)
    with pytest.raises(ProviderError) as ei:
        await p.generate(REQ)
    assert ei.value.code == expected and ei.value.retryable is retryable


async def test_rate_limit_honours_retry_after_and_reuses_idempotency_key():
    p, seen, sleeps = make([err(429, "rate_limit_exceeded", headers={"retry-after": "2"}), httpx.Response(200, json=ok_body())])
    r = await p.generate(REQ)
    assert r.text == "Hi there" and sleeps == [2.0] and len(seen) == 2
    assert seen[0].headers["idempotency-key"] == seen[1].headers["idempotency-key"]


async def test_free_limit_message_names_the_reset():
    msg = "free_limit_reached: you used this model's free allowance of about 750,000 tokens this hour. It resets at 15:00 UTC."
    p, _, _ = make([err(429, "free_limit_reached", msg)], max_attempts=1)
    with pytest.raises(ProviderError) as ei:
        await p.generate(REQ)
    assert ei.value.code == "rate_limited" and "resets at 15:00 UTC" in ei.value.message


async def test_insufficient_quota_is_never_retried():
    p, seen, sleeps = make([err(429, "insufficient_quota", "insufficient_credits: add credits")], fallback_models=["other"])
    with pytest.raises(ProviderError) as ei:
        await p.generate(REQ)
    assert ei.value.retryable is False and sleeps == []
    assert "Add credits" in ei.value.message


async def test_overload_falls_back_to_next_model_with_new_idempotency_key():
    def by_model(request):
        return err(503, "gateway_unavailable") if body_of(request)["model"] == "deepseek-v4-flash" else httpx.Response(200, json=ok_body(model="fb"))
    p, seen, sleeps = make([by_model], fallback_models=["fb"])
    r = await p.generate(REQ)
    assert r.model == "fb"
    assert [body_of(s)["model"] for s in seen] == ["deepseek-v4-flash"] * 3 + ["fb"]
    assert sleeps == [0.8, 1.6]
    assert seen[0].headers["idempotency-key"] != seen[3].headers["idempotency-key"]
    assert p.model == "deepseek-v4-flash"  # overload fallback is not sticky


async def test_network_error_is_retried():
    calls = {"n": 0}

    def flaky(request):
        calls["n"] += 1
        if calls["n"] == 1:
            raise httpx.ConnectError("down", request=request)
        return httpx.Response(200, json=ok_body())
    p, _, sleeps = make([flaky])
    r = await p.generate(REQ)
    assert r.text == "Hi there" and sleeps == [0.8]


async def test_concurrent_requests_get_distinct_idempotency_keys():
    p, seen, _ = make([httpx.Response(200, json=ok_body())])
    a = ProviderRequest(system="s", messages=[Message("user", "one")])
    b = ProviderRequest(system="s", messages=[Message("user", "two")])
    await asyncio.gather(p.generate(a), p.generate(b))
    keys = {s.headers["idempotency-key"] for s in seen}
    assert len(seen) == 2 and len(keys) == 2


def test_config_errors():
    for kw, needle in [({"model": None, "api_key": "k"}, "RAVEN_EXPERIENTIAL_MODEL"),
                       ({"model": "m", "api_key": None}, "EXPERIENTIAL_API_KEY"),
                       ({"model": "m", "api_key": "k", "base_url": "http://api.example"}, "https://")]:
        with pytest.raises(ProviderError) as ei:
            ExperientialProvider(**kw)
        assert ei.value.code == "config" and needle in ei.value.message


def test_experiential_is_the_default_provider(monkeypatch, tmp_path):
    monkeypatch.setattr("raven_agent.providers.load_openai_api_key", lambda: None)
    for var in ("RAVEN_PROVIDER", "RAVEN_HOST", "RAVEN_MODEL_ROTATION"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("RAVEN_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("RAVEN_EXPERIENTIAL_MODEL", "deepseek-v4-flash")
    monkeypatch.setenv("RAVEN_EXPERIENTIAL_FALLBACK_MODELS", "deepseek-v4-flash-0731, other ")
    monkeypatch.setenv("EXPERIENTIAL_API_KEY", "xpl_test")
    s = Settings.from_env()
    assert s.provider == "experiential" and s.configured_model == "deepseek-v4-flash"
    p = build_provider(s)
    assert isinstance(p, ExperientialProvider)
    assert p.pool == ["deepseek-v4-flash", "deepseek-v4-flash-0731", "other"]
    assert p._attempt_timeout_s == 45.0
