"""T-SVC-01 .. T-SVC-06."""

from raven_agent.providers.base import ProviderError
from raven_agent.providers.offline import OfflineFixtureProvider

from .conftest import make_client


def test_health_is_public_and_minimal(client):
    client.headers.pop("Authorization")
    r = client.get("/health")
    assert r.status_code == 200
    assert set(r.json()) == {"status", "service", "version"}


def test_every_other_route_requires_token(client):
    good = client.headers.pop("Authorization")
    chat_id = "c_x"
    routes = [("get", "/status"), ("get", "/chats"), ("post", "/chats"), ("get", f"/chats/{chat_id}"),
              ("post", f"/chats/{chat_id}/messages"), ("get", "/tasks/t1")]
    for bad in (None, "Bearer wrong", good.replace("Bearer ", "Basic "), "Bearer " + good[7:-1]):
        headers = {} if bad is None else {"Authorization": bad}
        for method, path in routes:
            r = client.request(method, path, headers=headers, json={})
            assert r.status_code == 401, (bad, method, path)
            assert r.json()["error"]["code"] == "unauthorized"


def test_no_cors_headers_are_sent(client):
    r = client.get("/chats", headers={"Origin": "https://evil.example"})
    assert "access-control-allow-origin" not in r.headers


def test_chat_round_trip_offline_fixture(client):
    chat = client.post("/chats", json={"title": "Chairs"}).json()
    r = client.post(f"/chats/{chat['id']}/messages", json={"text": "Compare three chairs"})
    assert r.status_code == 200, r.text
    reply = r.json()
    assert reply["simulated"] is True
    assert reply["provider"] == "offline_fixture"
    assert reply["text"].startswith("[OFFLINE FIXTURE]")

    detail = client.get(f"/chats/{chat['id']}").json()
    assert [m["role"] for m in detail["messages"]] == ["user", "assistant"]
    assert detail["messages"][1]["simulated"] is True

    task = client.get(f"/tasks/{reply['task_id']}").json()
    assert task["status"] == "completed"
    assert [e["to_status"] for e in task["events"]] == ["queued", "running", "completed"]


def test_history_is_sent_to_provider(client):
    chat = client.post("/chats", json={}).json()
    client.post(f"/chats/{chat['id']}/messages", json={"text": "first"})
    reply = client.post(f"/chats/{chat['id']}/messages", json={"text": "second"}).json()
    assert "turn 2" in reply["text"]


def test_provider_error_fails_task_without_fabricated_reply(settings):
    failing = OfflineFixtureProvider(fail_with=ProviderError("timeout", "too slow", retryable=True))
    client = make_client(settings, provider=failing)
    chat = client.post("/chats", json={}).json()
    r = client.post(f"/chats/{chat['id']}/messages", json={"text": "hello"})
    assert r.status_code == 504
    err = r.json()["error"]
    assert err["code"] == "provider_timeout" and err["retryable"] is True
    task = client.get(f"/tasks/{err['task_id']}").json()
    assert task["status"] == "failed"
    assert "provider_timeout" in task["status_reason"]
    roles = [m["role"] for m in client.get(f"/chats/{chat['id']}").json()["messages"]]
    assert roles == ["user"]


def test_unconfigured_gemini_reports_config_error(settings, monkeypatch):
    monkeypatch.setattr("raven_agent.providers.load_openai_api_key", lambda: None)
    from dataclasses import replace

    from raven_agent.app import create_app
    from fastapi.testclient import TestClient
    from raven_agent.auth import load_or_create_token

    s = replace(settings, provider="gemini", gemini_model=None)
    client = TestClient(create_app(s))
    client.headers["Authorization"] = f"Bearer {load_or_create_token(s.data_dir)}"
    status = client.get("/status").json()
    assert status["ready"] is False and "RAVEN_GEMINI_MODEL" in status["problem"]
    chat = client.post("/chats", json={}).json()
    r = client.post(f"/chats/{chat['id']}/messages", json={"text": "hi"})
    assert r.status_code == 503 and r.json()["error"]["code"] == "provider_config"


def test_invalid_text_rejected(client):
    chat = client.post("/chats", json={}).json()
    for body in ({"text": ""}, {"text": "x" * 8001}, {}, {"text": "ok", "mode": "delete_everything"},
                 {"text": "ok", "extra": 1}):
        r = client.post(f"/chats/{chat['id']}/messages", json=body)
        assert r.status_code == 422, body
        assert r.json()["error"]["code"] == "invalid_request"


def test_unknown_chat_404(client):
    r = client.post("/chats/c_missing/messages", json={"text": "hi"})
    assert r.status_code == 404 and r.json()["error"]["code"] == "chat_not_found"


def test_chat_survives_restart(settings):
    first = make_client(settings)
    chat = first.post("/chats", json={"title": "Persist me"}).json()
    first.post(f"/chats/{chat['id']}/messages", json={"text": "remember this"})
    first.app.state.store.conn.close()

    second = make_client(settings)  # new app instance, same data dir
    detail = second.get(f"/chats/{chat['id']}").json()
    assert detail["title"] == "Persist me"
    assert [m["text"] for m in detail["messages"]][0] == "remember this"
    assert len(detail["messages"]) == 2


def test_token_is_stable_across_restarts(settings):
    from raven_agent.auth import load_or_create_token

    t1 = load_or_create_token(settings.data_dir)
    t2 = load_or_create_token(settings.data_dir)
    assert t1 == t2 and len(t1) == 64
