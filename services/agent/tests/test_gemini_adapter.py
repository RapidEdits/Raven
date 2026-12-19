"""T-PRV-01 .. T-PRV-03. Uses a stubbed SDK client: no network, no key."""

import asyncio
from types import SimpleNamespace

import pytest
from google.genai import errors

from raven_agent.agent import BrowserAgent, messages_from_json
from raven_agent.providers.base import Message, ProviderError, ProviderRequest, ToolSchema
from raven_agent.providers.gemini import GeminiProvider
from .test_agent_loop import FakeBridge


class StubModels:
    def __init__(self, response=None, exc=None, delay=0.0):
        self.response, self.exc, self.delay, self.calls = response, exc, delay, []

    async def generate_content(self, *, model, contents, config):
        self.calls.append(SimpleNamespace(model=model, contents=contents, config=config))
        if self.delay:
            await asyncio.sleep(self.delay)
        if self.exc:
            raise self.exc
        return self.response


def stub_client(**kw):
    models = StubModels(**kw)
    return SimpleNamespace(aio=SimpleNamespace(models=models)), models


def response(parts, finish="STOP", prompt=12, out=5):
    return SimpleNamespace(
        candidates=[SimpleNamespace(content=SimpleNamespace(parts=parts), finish_reason=SimpleNamespace(name=finish))],
        usage_metadata=SimpleNamespace(prompt_token_count=prompt, candidates_token_count=out),
        model_version="test-model-001",
        prompt_feedback=None,
    )


def text_part(t):
    return SimpleNamespace(text=t, function_call=None, thought=None)


REQ = ProviderRequest(system="sys", messages=[Message("user", "hi"), Message("assistant", "hello"), Message("user", "again")],
                      max_output_tokens=77, timeout_s=5)


async def test_request_and_result_mapping():
    client, models = stub_client(response=response([text_part("Hi "), text_part("there")]))
    p = GeminiProvider(model="configured-model", api_key=None, client=client)
    r = await p.generate(REQ)
    call = models.calls[0]
    assert call.model == "configured-model"
    assert [c.role for c in call.contents] == ["user", "model", "user"]
    assert call.contents[2].parts[0].text == "again"
    assert call.config.system_instruction == "sys"
    assert call.config.max_output_tokens == 77
    assert call.config.automatic_function_calling.disable is True
    assert (r.text, r.input_tokens, r.output_tokens, r.finish_reason) == ("Hi there", 12, 5, "STOP")
    assert r.simulated is False and r.provider == "gemini" and r.model == "test-model-001"


async def test_tool_schema_mapping_and_function_call_result():
    fc = SimpleNamespace(name="observe_page", args={"tab_id": "t1"}, id="call1")
    client, models = stub_client(response=response([SimpleNamespace(text=None, function_call=fc, thought=None)]))
    p = GeminiProvider(model="m", api_key=None, client=client)
    req = ProviderRequest(system="s", messages=[Message("user", "x")],
                          tools=[ToolSchema("observe_page", "Observe", {"type": "object", "properties": {"tab_id": {"type": "string"}}})])
    r = await p.generate(req)
    decl = models.calls[0].config.tools[0].function_declarations[0]
    assert decl.name == "observe_page"
    assert r.tool_calls[0].name == "observe_page" and r.tool_calls[0].arguments == {"tab_id": "t1"}


async def test_gemini_continuation_survives_tool_dispatch_and_checkpoint():
    signed_call = SimpleNamespace(name="navigate", args={"url": "https://example.org/"}, id=None)
    signature = b"opaque-tool-continuation"
    client, models = stub_client(response=response([
        SimpleNamespace(text=None, function_call=signed_call, thought=None, thought_signature=signature)
    ]))
    provider = GeminiProvider(model="m", api_key=None, client=client)
    states = []

    def checkpoint(kind, **kwargs):
        if kind == "after_action":
            states.append(kwargs["state"])

    agent = BrowserAgent(provider, FakeBridge(), checkpoint=checkpoint,
                         on_step=lambda _: setattr(models, "response", response([text_part("Done.")])))
    await agent.run("task_1", [], "Visit the page.")
    function_part, = [part for msg in models.calls[1].contents for part in msg.parts if part.function_call]
    assert function_part.thought_signature == signature
    restored = messages_from_json(states[0]["messages"])
    contents, _ = provider._build(ProviderRequest(system="", messages=restored), "m")
    restored_part, = [part for msg in contents for part in msg.parts if part.function_call]
    assert restored_part.thought_signature == signature


@pytest.mark.parametrize("code,expected,retryable", [
    (401, "auth", False), (403, "auth", False), (429, "rate_limited", True), (404, "config", False),
    (400, "malformed", False), (500, "unavailable", True), (503, "unavailable", True),
])
async def test_api_error_mapping(code, expected, retryable):
    exc = errors.APIError(code, {"error": {"message": "boom", "status": "X"}})
    client, _ = stub_client(exc=exc)
    with pytest.raises(ProviderError) as ei:
        await GeminiProvider(model="m", api_key=None, client=client, max_attempts=1).generate(REQ)
    assert ei.value.code == expected and ei.value.retryable is retryable


async def test_timeout():
    client, _ = stub_client(response=response([text_part("late")]), delay=1.0)
    req = ProviderRequest(system="s", messages=[Message("user", "x")], timeout_s=0.05)
    with pytest.raises(ProviderError) as ei:
        await GeminiProvider(model="m", api_key=None, client=client).generate(req)
    assert ei.value.code == "timeout"


async def test_network_failure_is_unavailable():
    client, _ = stub_client(exc=ConnectionError("down"))
    with pytest.raises(ProviderError) as ei:
        await GeminiProvider(model="m", api_key=None, client=client, max_attempts=1).generate(REQ)
    assert ei.value.code == "unavailable"


@pytest.mark.parametrize("resp", [
    SimpleNamespace(candidates=[], prompt_feedback=SimpleNamespace(block_reason="SAFETY")),
    response([]),
    response([SimpleNamespace(text=None, function_call=SimpleNamespace(name="", args={}), thought=None)]),
])
async def test_malformed_responses(resp):
    client, _ = stub_client(response=resp)
    with pytest.raises(ProviderError) as ei:
        await GeminiProvider(model="m", api_key=None, client=client).generate(REQ)
    assert ei.value.code == "malformed"


def test_missing_model_or_key_is_config_error():
    with pytest.raises(ProviderError) as ei:
        GeminiProvider(model=None, api_key="k")
    assert ei.value.code == "config"
    with pytest.raises(ProviderError) as ei:
        GeminiProvider(model="m", api_key=None)
    assert ei.value.code == "config"
