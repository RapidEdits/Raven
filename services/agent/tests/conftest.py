from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from raven_agent.app import create_app
from raven_agent.auth import load_or_create_token
from raven_agent.config import Settings
from raven_agent.providers.offline import OfflineFixtureProvider


@pytest.fixture(autouse=True)
def no_saved_openrouter_key(monkeypatch):
    """A key saved on this PC must not change what the tests build, or be used by them."""
    import raven_agent.app as app
    import raven_agent.providers as providers

    for module in (app, providers):
        monkeypatch.setattr(module, "load_openrouter_api_key", lambda: None)


@pytest.fixture(autouse=True)
def no_app_list(monkeypatch):
    """Tests do not ask Windows what is installed on this PC."""
    monkeypatch.setattr("raven_agent.desktop.warm_apps", lambda: None)


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(data_dir=tmp_path / "data", provider="offline_fixture")


def make_client(settings: Settings, provider=None) -> TestClient:
    app = create_app(settings, provider=provider or OfflineFixtureProvider())
    client = TestClient(app)
    client.headers["Authorization"] = f"Bearer {load_or_create_token(settings.data_dir)}"
    return client


@pytest.fixture
def client(settings: Settings) -> TestClient:
    return make_client(settings)
