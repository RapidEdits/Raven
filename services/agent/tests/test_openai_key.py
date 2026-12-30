"""D078: paste an OpenAI key, Raven checks it with OpenAI, stores it in Credential Manager and uses GPT-6.1 Terra."""
import httpx
import pytest

from raven_agent import app as app_module
from raven_agent.config import Settings
from raven_agent.providers import build_provider

from .conftest import make_client

KEY = "sk-test-" + "x" * 40


@pytest.fixture
def saved(monkeypatch):
    store: dict = {}
    monkeypatch.setattr(app_module, "save_openai", lambda key, model: store.update(key=key, model=model))
    monkeypatch.setattr(app_module, "clear_openai", store.clear)
    monkeypatch.setattr(app_module, "load_openai_api_key", lambda: store.get("key"))
    monkeypatch.setattr(app_module, "load_openai_model", lambda: store.get("model"))
    return store


def models(monkeypatch, status=200, ids=("gpt-6.1-terra", "gpt-6-sol")):
    async def get(self, url, headers=None):
        assert headers["Authorization"] == f"Bearer {KEY}" and url.endswith("/models")
        return httpx.Response(status, json={"data": [{"id": i} for i in ids]})
    monkeypatch.setattr(httpx.AsyncClient, "get", get)


def test_good_key_is_saved_and_never_echoed(settings, saved, monkeypatch):
    models(monkeypatch)
    client = make_client(settings)
    reply = client.post("/settings/openai-key", json={"key": KEY})
    assert reply.status_code == 200 and reply.json()["model"] == "gpt-6.1-terra"
    assert saved == {"key": KEY, "model": "gpt-6.1-terra"}
    status = client.get("/status").json()
    assert status["openai"] == {"configured": True, "model": "gpt-6.1-terra"} and KEY not in str(status)


def test_rejected_key_is_not_saved(settings, saved, monkeypatch):
    models(monkeypatch, status=401)
    reply = make_client(settings).post("/settings/openai-key", json={"key": KEY})
    assert reply.status_code == 400 and reply.json()["error"]["code"] == "openai_key_rejected" and not saved


def test_key_without_terra_names_what_it_can_use(settings, saved, monkeypatch):
    models(monkeypatch, ids=("gpt-6-sol", "gpt-5"))
    reply = make_client(settings).post("/settings/openai-key", json={"key": KEY})
    assert reply.json()["error"]["code"] == "openai_model_unavailable" and "gpt-6-sol" in reply.json()["error"]["message"]


def test_not_a_key(settings, saved):
    reply = make_client(settings).post("/settings/openai-key", json={"key": "hello world this is not a key"})
    assert reply.json()["error"]["code"] == "openai_key_invalid" and not saved


def test_remove(settings, saved, monkeypatch):
    models(monkeypatch)
    client = make_client(settings)
    client.post("/settings/openai-key", json={"key": KEY})
    client.post("/settings/openai-key/remove")
    assert client.get("/status").json()["openai"]["configured"] is False


def test_explicit_gemini_uses_only_gemini_even_with_saved_openai_and_rotation(monkeypatch, tmp_path):
    import raven_agent.providers as providers
    monkeypatch.setattr(providers, "load_openai_api_key", lambda: pytest.fail("read unrelated key"))
    monkeypatch.setattr(providers, "load_gemini_api_key", lambda: "test-gemini")
    built = build_provider(Settings(data_dir=tmp_path, provider="gemini", gemini_model="gemini-3.1-flash-lite",
                                    model_rotation="gemini:other, experiential:other"))
    assert (built.name, built.model) == ("gemini", "gemini-3.1-flash-lite")


def test_saved_key_puts_luna_first(monkeypatch, tmp_path):
    import raven_agent.providers as providers
    monkeypatch.setattr(providers, "load_openai_api_key", lambda: KEY)
    monkeypatch.setattr(providers, "load_openai_model", lambda: "gpt-6-luna")
    monkeypatch.setattr(providers, "load_gemini_api_key", lambda: None)
    built = build_provider(Settings(data_dir=tmp_path, provider="gemini", model_rotation="gemini:gemini-3.1-flash-lite"))
    first = built.members[0]
    assert (first.provider.name, first.provider.model, first.rpm) == ("openai", "gpt-6-luna", 0)
    assert first.provider._url.startswith("https://api.openai.com/v1/")
    from raven_agent.providers.base import ProviderRequest, ToolSchema
    request = ProviderRequest("", [], tools=[ToolSchema("desktop_windows", "List apps", {"type": "object"})],
                              max_output_tokens=4096, temperature=0.2)
    body = first.provider.build_body(request, first.provider.model)
    assert body["reasoning"] == {"effort": "low"}
    assert body["max_output_tokens"] == 8192
    assert {"gateway", "temperature", "max_tokens"}.isdisjoint(body)
