from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from raven_agent.app import create_app
from raven_agent.auth import load_or_create_token
from raven_agent.config import Settings
from raven_agent.providers.offline import OfflineFixtureProvider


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
