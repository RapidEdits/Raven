"""D102: switching between GPT and Gemini in Settings, without a restart."""

import pytest
from fastapi.testclient import TestClient

import raven_agent.app as app_module
import raven_agent.providers as providers
from raven_agent.config import Settings


@pytest.fixture
def keys(monkeypatch):
    held = {"openai": "sk-test", "gemini": "g-test", "openrouter": "sk-or-test"}
    for module in (app_module, providers):
        for name in held:
            monkeypatch.setattr(module, f"load_{name}_api_key", lambda name=name: held[name])
    return held


def client(tmp_path):
    app = app_module.create_app(Settings(data_dir=tmp_path, provider="openai", gemini_model="gemini-3.1-flash-lite", screen_vision=True))
    token = (tmp_path / "service-token").read_text().strip()
    return TestClient(app, headers={"Authorization": f"Bearer {token}"}, client=("127.0.0.1", 50000))


def test_the_picked_model_works_alone_at_once_and_after_a_restart(tmp_path, keys):
    first = client(tmp_path)
    assert first.get("/status").json()["model_choice"] == "openai"
    assert first.post("/settings/model", json={"provider": "gemini"}).json()["model"] == "gemini-3.1-flash-lite"
    for c in (first, client(tmp_path)):  # the second one reads the saved choice, not RAVEN_PROVIDER
        status = c.get("/status").json()
        assert (status["provider"], status["model_choice"], status["live_ready"]) == ("gemini", "gemini", True)
        assert status["free_vision"] is False and c.app.state.runner.pc_provider_fn().name == "gemini"  # no OpenRouter
        assert c.app.state.runner.settings.provider == "gemini"
    assert first.post("/settings/model", json={"provider": "openai"}).json() == {
        "provider": "openai", "model": "gpt-6.1-terra", "problem": None}


def test_a_model_without_a_key_cannot_be_picked(tmp_path, keys):
    keys["gemini"] = None
    c = client(tmp_path)
    assert [m["ready"] for m in c.get("/status").json()["models"]] == [True, False]
    reply = c.post("/settings/model", json={"provider": "gemini"})
    assert reply.status_code == 400 and reply.json()["error"]["code"] == "model_not_ready"
    assert c.get("/status").json()["provider"] == "openai"
    assert c.post("/settings/model", json={"provider": "glm"}).status_code == 422
