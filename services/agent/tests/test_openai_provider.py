"""D098: GPT-6.1 Terra over the Responses API, alone when the user chose OpenAI."""

import asyncio
import json

import httpx
import pytest

import raven_agent.providers as providers
from raven_agent.config import Settings
from raven_agent.providers import build_live, build_provider
from raven_agent.providers.base import Message, ProviderError, ProviderRequest, ToolCall, ToolSchema
from raven_agent.providers.openai import OpenAIProvider

TOOL = ToolSchema("desktop_open", "Open an app", {"type": "object", "properties": {"app": {"type": "string"}}, "required": ["app"]})
OK = {"status": "completed", "model": "gpt-6.1-terra", "usage": {"input_tokens": 9, "output_tokens": 3}, "output": [
    {"type": "reasoning", "id": "r"}, {"type": "function_call", "call_id": "c2", "name": "desktop_open", "arguments": '{"app":"Paint"}'}]}


async def _no_sleep(_s):
    pass


def ask(reply, status=200, **request):
    seen = []

    def handler(req):
        seen.append(req)
        return httpx.Response(status, json=reply)
    p = OpenAIProvider(model="gpt-6.1-terra", api_key="sk-secret-key-value", sleep=_no_sleep,
                       client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    base = {"system": "Rules", "messages": [Message("user", "open paint")], "tools": [TOOL], "temperature": 0.2}
    return seen, lambda: asyncio.run(p.generate(ProviderRequest(**{**base, **request})))


def test_a_step_goes_to_the_responses_api_with_tools_and_pictures():
    turns = [Message("user", "open paint"), Message("assistant", "", (ToolCall("desktop_open", {"app": "x"}, "c1"),)),
             Message("tool", '{"status":"failed"}', call_id="c1", name="desktop_open"), Message("user", "screen", images=("QUJD",), video="VID")]
    seen, run = ask(OK, messages=turns)
    result = run()
    assert result.tool_calls == [ToolCall("desktop_open", {"app": "Paint"}, "c2")] and result.input_tokens == 9
    body = json.loads(seen[0].content)
    assert str(seen[0].url) == "https://api.openai.com/v1/responses" and body["store"] is False and "temperature" not in body
    assert [i.get("type", i.get("role")) for i in body["input"]] == ["user", "function_call", "function_call_output", "user"]
    assert body["input"][1]["call_id"] == body["input"][2]["call_id"] == "c1"
    assert body["input"][3]["content"][1]["image_url"] == "data:image/jpeg;base64,QUJD" and "VID" not in seen[0].content.decode()
    assert body["tools"][0]["name"] == "desktop_open" and body["max_output_tokens"] >= 8192


@pytest.mark.parametrize("status,reply,code,calls", [
    (401, {"error": {"code": "invalid_api_key", "message": "Incorrect API key: sk-secret"}}, "auth", 1),
    (429, {"error": {"code": "insufficient_quota", "message": "x"}}, "rate_limited", 1),
    (429, {"error": {"code": "rate_limit_exceeded", "message": "x"}}, "rate_limited", 3),
    (404, {"error": {"code": "model_not_found", "message": "x"}}, "config", 1),
    (503, {}, "unavailable", 3),
    (200, {"status": "incomplete", "incomplete_details": {"reason": "max_output_tokens"}}, "output_limit", 1),
    (200, {"status": "completed", "output": []}, "malformed", 1),
])
def test_failures_are_named_and_only_brief_ones_are_retried(status, reply, code, calls):
    seen, run = ask(reply, status)
    with pytest.raises(ProviderError) as err:
        run()
    assert err.value.code == code and len(seen) == calls and "sk-" not in err.value.message


def test_openai_as_provider_uses_terra_and_nothing_else(monkeypatch, tmp_path):
    monkeypatch.setattr(providers, "load_openai_api_key", lambda: "sk-test")
    monkeypatch.setattr(providers, "load_openai_model", lambda: "gpt-6-luna")  # saved with the key long ago
    for other in ("load_openrouter_api_key", "load_gemini_api_key", "load_experiential_api_key"):
        monkeypatch.setattr(providers, other, lambda: pytest.fail("read unrelated key"))
    settings = Settings(data_dir=tmp_path, provider="openai", gemini_model="g", model_rotation="gemini:g")
    for built in (build_provider(settings), build_provider(settings, pc=True)):
        assert (built.name, built.pool, built.takes_video) == ("openai", ["gpt-6.1-terra"], False)
    assert providers.free_vision(settings) is False and build_live(settings, built, None, None) is built
