"""D089: OpenRouter's free models behind the user's own, with one shared allowance. No network."""

import asyncio
import json
import time

import httpx
import pytest

import raven_agent.providers as providers
import raven_agent.providers.rotation as rotation_module
from raven_agent import app as app_module
from raven_agent.config import Settings
from raven_agent.providers import build_provider
from raven_agent.providers.base import Message, ProviderError, ProviderRequest, ProviderResult, ToolSchema
from raven_agent.providers.openrouter import MODELS, OpenRouterProvider, chosen
from raven_agent.providers.rotation import Member, Pool, RotatingProvider

from .conftest import make_client

KEY = "sk-or-v1-" + "x" * 40
TEXT = ProviderRequest("", [Message("user", "hi")], timeout_s=60)
SCREEN = ProviderRequest("", [Message("user", "look", images=("aGk=",))], tools=[ToolSchema("t", "d", {"type": "object"})], timeout_s=60)
OK = {"choices": [{"finish_reason": "stop", "message": {"content": "hello"}}], "model": "x"}


def adapter(reply, model="z-ai/glm-5.3:free", seen=None):
    def handle(request):
        if seen is not None:
            seen.append(request)
        return reply
    return OpenRouterProvider(model=model, api_key=KEY, client=httpx.AsyncClient(transport=httpx.MockTransport(handle)), max_attempts=1)


def fail(provider, request=TEXT):
    with pytest.raises(ProviderError) as exc:
        asyncio.run(provider.generate(request))
    return exc.value


def test_only_free_models_can_be_used_and_the_price_is_capped():
    assert all(m.id.endswith(":free") for m in MODELS)
    with pytest.raises(ProviderError):
        OpenRouterProvider(model="z-ai/glm-5.3", api_key=KEY)
    assert chosen(("z-ai/glm-5.3", "a/b:free")) == [m for m in chosen(("a/b:free",))]
    names = [m.id for m in chosen()]
    assert sum(n.startswith("nvidia/") for n in names) == 3 and "nvidia/nemotron-3-ultra-550b-a55b:free" not in names
    assert [m.name for m in chosen() if m.sees][:2] == ["Particle-1", "Nemotron 3.5 Super VL"]  # the screen: not kept first
    seen = []
    assert asyncio.run(adapter(httpx.Response(200, json=OK), seen=seen).generate(TEXT)).text == "hello"
    body = json.loads(seen[0].content)
    assert body["provider"]["max_price"] == {"prompt": 0, "completion": 0} and body["reasoning"] == {"effort": "low", "exclude": True}
    assert "gateway" not in body and body["max_tokens"] >= 4096
    assert not {"http-referer", "x-title", "x-openrouter-title"} & set(seen[0].headers)


def test_errors_as_documented():
    reset = str(int((time.time() + 7200) * 1000))
    daily = fail(adapter(httpx.Response(429, headers={"X-RateLimit-Reset": reset}, json={"error": {"code": 429, "message": "Rate limit exceeded"}})))
    assert daily.code == "rate_limited" and daily.account and 7100 < daily.retry_after_s <= 7200
    busy = fail(adapter(httpx.Response(429, json={"error": {"code": 429, "message": "x", "metadata": {"provider_code": "y"}}})))
    assert busy.code == "rate_limited" and not busy.account
    assert fail(adapter(httpx.Response(200, json={"error": {"code": 502, "message": "down"}}))).code == "unavailable"
    choice = {"choices": [{"error": {"code": 429, "message": "x"}, "message": {"content": "par"}}]}
    assert fail(adapter(httpx.Response(200, json=choice))).code == "rate_limited"
    bad = fail(adapter(httpx.Response(401, json={"error": {"code": 401, "message": "no"}})))
    assert bad.code == "auth" and bad.account and KEY not in bad.message
    assert not fail(adapter(httpx.Response(404, json={"error": {"code": 404, "message": "no endpoints"}}))).account
    assert "Experiential" not in fail(adapter(httpx.Response(200, json={"choices": []}))).message


class Fake:
    def __init__(self, model, *outcomes, sees=True):
        self.name, self.model, self.outcomes, self.calls, self.sees = "f", model, list(outcomes), 0, sees

    def _usable(self, model, request):
        return self.sees or not request.messages[-1].images

    async def generate(self, request):
        self.calls += 1
        out = self.outcomes.pop(0) if self.outcomes else None
        if out:
            raise out
        return ProviderResult(text="ok", provider=self.name, model=self.model, simulated=False)


def error(code, wait=None, account=False):
    e = ProviderError(code, code, retryable=True)
    e.retry_after_s, e.account = wait, account
    return e


def rotation(own, *free, rpm=20, daily=0):
    clock = type("C", (), {"t": 1000.0, "slept": []})()

    async def sleep(s):
        clock.slept.append(s)
        clock.t += s

    pool = Pool(rpm, daily=daily)
    p = RotatingProvider([Member(own, 0), *(Member(f, 0, pool=pool) for f in free)], clock=lambda: clock.t, sleep=sleep)
    return p, clock, lambda request=TEXT: asyncio.run(p.generate(request)).model


def test_gemini_first_then_the_free_models_and_back():
    a, b = Fake("glm", sees=False), Fake("particle")
    _, clock, ask = rotation(Fake("gemini", error("rate_limited", 40.0)), a, b)
    assert ask() == "glm" and ask(SCREEN) == "particle"  # a model that cannot see never gets the screen
    clock.t += 41
    assert ask() == "gemini"


def test_the_shared_limit_rests_every_openrouter_model():
    a, b = Fake("a", error("rate_limited", 7200.0, account=True)), Fake("b")
    _, clock, ask = rotation(Fake("gemini", error("rate_limited", 20.0)), a, b)
    assert ask() == "gemini" and clock.slept == [20.0]  # waited for Gemini rather than failing or trying b
    assert b.calls == 0


def test_the_minute_limit_is_counted_across_models():
    a, b = Fake("a"), Fake("b")
    _, _, ask = rotation(Fake("gemini", error("rate_limited", 50.0)), a, b, rpm=2)
    assert [ask(), ask(), ask()] == ["a", "a", "gemini"] and b.calls == 0


def test_a_failing_free_model_rests_and_a_broken_answer_moves_on():
    a, b = Fake("a", error("unavailable")), Fake("b", error("malformed"))
    _, clock, ask = rotation(Fake("gemini", error("rate_limited", 55.0), error("rate_limited", 55.0)), a, b, Fake("c"))
    assert ask() == "c" and ask() == "b" and a.calls == 1
    clock.t += 301
    assert ask() == "a"


def test_a_short_overload_is_tried_once_more_when_nothing_else_is_left():
    g = Fake("gemini", error("unavailable"))
    _, _, ask = rotation(g, Fake("a", error("rate_limited", 7200.0, account=True)))
    assert ask() == "gemini" and g.calls == 2
    g = Fake("gemini", error("unavailable"), error("unavailable"))
    p, _, _ = rotation(g)
    assert fail(p).code == "unavailable" and g.calls == 2


def test_build_puts_the_users_model_first(monkeypatch, tmp_path):
    monkeypatch.setattr(providers, "load_openrouter_api_key", lambda: KEY)
    monkeypatch.setattr(providers, "load_gemini_api_key", lambda: "test-gemini")
    monkeypatch.setattr(providers, "load_openai_api_key", lambda: pytest.fail("read unrelated key"))
    built = build_provider(Settings(data_dir=tmp_path, provider="gemini", gemini_model="g", model_rotation="experiential:other"))
    assert [m.label for m in built.members] == ["gemini:g", *(f"openrouter:{m.id}" for m in chosen())]
    assert len({id(m.pool) for m in built.members[1:]}) == 1 and built.members[1].pool.rpm == 20 and built.members[0].pool is None
    assert built.members[1].pool.daily == 50  # D097: the day's shared cap
    assert not built._usable(built.members[1], SCREEN) and built._usable(built.members[3], SCREEN)


def test_on_the_pc_the_free_seeing_models_lead_then_the_own_models(monkeypatch, tmp_path):
    monkeypatch.setattr(providers, "load_openrouter_api_key", lambda: KEY)
    monkeypatch.setattr(providers, "load_gemini_api_key", lambda: "test-gemini")
    monkeypatch.setattr(providers, "load_openai_api_key", lambda: None)
    built = build_provider(Settings(data_dir=tmp_path, provider="gemini", gemini_model="g", openrouter_daily=40), pc=True)
    free = chosen()
    assert [m.label for m in built.members] == [*(f"openrouter:{m.id}" for m in free if m.sees),
                                                *(f"openrouter:{m.id}" for m in free if not m.sees), "gemini:g"]
    assert built._usable(built.members[0], SCREEN) and built.takes_video is False
    assert built.members[0].pool.daily == 40
    assert providers.free_vision(Settings(data_dir=tmp_path)) is True


def test_the_daily_cap_rests_the_free_models_and_hands_over(monkeypatch):
    monkeypatch.setattr(rotation_module, "_utc_day", lambda: "2026-12-27")
    monkeypatch.setattr(rotation_module, "_until_midnight", lambda: 7200.0)
    own = Fake("gemini")
    pool = Pool(20, daily=2)
    p = RotatingProvider([Member(Fake("a"), 0, pool=pool), Member(Fake("b"), 0, pool=pool), Member(own, 0)],
                         clock=lambda: 1000.0)
    assert [asyncio.run(p.generate(TEXT)).model for _ in range(3)] == ["a", "a", "gemini"] and own.calls == 1
    assert pool.used_today == 2


def test_no_free_requests_left_ends_with_rate_limited(monkeypatch):
    monkeypatch.setattr(rotation_module, "_utc_day", lambda: "2026-12-27")
    monkeypatch.setattr(rotation_module, "_until_midnight", lambda: 7200.0)
    pool = Pool(20, daily=1)
    p = RotatingProvider([Member(Fake("only"), 0, pool=pool)], clock=lambda: 1000.0)
    assert asyncio.run(p.generate(TEXT)).model == "only"
    assert fail(p).code == "rate_limited"


def test_the_daily_count_starts_again_on_a_new_day(monkeypatch):
    day = ["2026-12-27"]
    monkeypatch.setattr(rotation_module, "_utc_day", lambda: day[0])
    monkeypatch.setattr(rotation_module, "_until_midnight", lambda: 10.0)
    pool = Pool(20, daily=1)
    pool.use(0.0)
    assert pool.used_today == 1 and pool.rest_until == 10.0
    day[0] = "2026-12-28"
    pool.use(20.0)
    assert pool.used_today == 1  # a new day's count


@pytest.fixture
def saved(monkeypatch):
    store = {}
    monkeypatch.setattr(app_module, "save_openrouter", lambda key: store.update(key=key))
    monkeypatch.setattr(app_module, "clear_openrouter", store.clear)
    monkeypatch.setattr(app_module, "load_openrouter_api_key", lambda: store.get("key"))
    return store


def answers(monkeypatch, status=200):
    async def get(self, url, headers=None):
        if url.endswith("/key"):
            assert headers["Authorization"] == f"Bearer {KEY}"
            return httpx.Response(status, json={"data": {"free_model_daily_requests": {"used": 4, "limit": 50, "remaining": 46}}})
        assert not headers  # the public list needs no key
        return httpx.Response(200, json={"data": [{"id": "z-ai/glm-5.3:free"}]})
    monkeypatch.setattr(httpx.AsyncClient, "get", get)


def test_key_is_checked_saved_and_never_echoed(settings, saved, monkeypatch):
    answers(monkeypatch)
    client = make_client(settings)
    assert client.get("/settings/openrouter").json()["configured"] is False
    assert client.post("/settings/openrouter-key", json={"key": KEY}).status_code == 200 and saved == {"key": KEY}
    info = client.get("/settings/openrouter").json()
    assert info["today"] == {"used": 4, "limit": 50, "remaining": 46} and KEY not in str(info)
    assert [m["offered"] for m in info["models"]] == [True] + [False] * (len(chosen()) - 1)
    assert client.get("/status").json()["openrouter"] == {"configured": True}
    client.post("/settings/openrouter-key/remove")
    assert client.get("/status").json()["openrouter"] == {"configured": False}


def test_wrong_keys_are_not_saved(settings, saved, monkeypatch):
    answers(monkeypatch, status=401)
    client = make_client(settings)
    assert client.post("/settings/openrouter-key", json={"key": KEY}).json()["error"]["code"] == "openrouter_key_rejected"
    assert client.post("/settings/openrouter-key", json={"key": "sk-" + "a" * 40}).json()["error"]["code"] == "openrouter_key_invalid"
    assert not saved
