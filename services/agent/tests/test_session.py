"""Regression checks for the desktop session, microphone lifecycle and cross-app tasks."""

import threading
import time
from types import SimpleNamespace

import pytest

from raven_agent.config import Settings
from raven_agent.desktop import DesktopSession
from raven_agent.voice.live import Listener, VoiceDriver

from .conftest import make_client
from .test_agent_loop import FakeBridge, ScriptedProvider
from .test_tasks import Gated, setup
from .test_voice_live import FakeRunner, _blocks


def eventually(predicate):
    for _ in range(150):
        if predicate():
            return
        time.sleep(0.01)
    pytest.fail("Timed out waiting for the voice worker")


class Decoder:
    def transcribe_samples(self, audio, hints):
        return SimpleNamespace(text="Find the schedule")


@pytest.fixture(autouse=True)
def model_on_disk(monkeypatch):
    monkeypatch.setattr("raven_agent.voice.models.SpeechModels.best", lambda self: ("test", False))


def test_listen_captures_before_load_and_delivers_buffered_audio(settings, monkeypatch):
    loaded = threading.Event()
    opened = []

    def load(path):
        assert loaded.wait(3)
        return Decoder()

    monkeypatch.setattr("raven_agent.voice.session._load", load)
    monkeypatch.setattr(Listener, "start_microphone", lambda self: opened.append(self))
    with make_client(settings) as client:
        chat = client.post("/chats", json={}).json()["id"]
        body = {"chat_id": chat, "mode": "act"}
        try:
            status = client.post("/voice/start", json=body).json()
            assert status["listening"] and status["loading"]
            client.post("/voice/start", json=body)
            assert len(opened) == 1
            for block in _blocks((0.45, 0.1), (1, 0)):
                opened[0].feed(block)
            eventually(lambda: not opened[0].jobs.empty())
        finally:
            loaded.set()
        eventually(lambda: client.get("/voice").json()["task_id"])
        assert client.get(f"/chats/{chat}").json()["messages"][0]["text"] == "Find the schedule"
        assert not client.post("/voice/stop").json()["listening"]
        assert opened[0].closed.is_set()


def test_voice_error_retry_disconnect_and_stale_callback(settings, monkeypatch):
    monkeypatch.setattr("raven_agent.voice.session._load", lambda path: Decoder())
    opened = []

    def start(listener):
        opened.append(listener)
        if len(opened) == 1:
            raise PermissionError("access denied")

    monkeypatch.setattr(Listener, "start_microphone", start)
    with make_client(settings) as client:
        chat = client.post("/chats", json={}).json()["id"]
        body = {"chat_id": chat, "mode": "act"}
        first = client.post("/voice/start", json=body)
        assert first.status_code == 503 and "Privacy" in first.text
        assert not client.get("/voice").json()["listening"]
        assert client.post("/voice/start", json=body).json()["listening"]
        opened[-1]._disconnected()
        eventually(lambda: not client.get("/voice").json()["listening"])
        assert "disconnected" in client.get("/voice").json()["error"]
        assert client.post("/voice/start", json=body).json()["listening"]
        opened[1].post(lambda: opened[1].driver.on_final("Stale request"))
        assert client.get(f"/chats/{chat}").json()["messages"] == []


def test_decoder_failure_closes_mic_and_allows_retry(settings, monkeypatch):
    def broken(path):
        raise OSError("no model")

    monkeypatch.setattr("raven_agent.voice.session._load", broken)
    monkeypatch.setattr(Listener, "start_microphone", lambda listener: None)
    with make_client(settings) as client:
        body = {"chat_id": client.post("/chats", json={}).json()["id"], "mode": "act"}
        client.post("/voice/start", json=body)
        eventually(lambda: not client.get("/voice").json()["listening"])
        assert "speech model" in client.get("/voice").json()["error"]
        monkeypatch.setattr("raven_agent.voice.session._load", lambda path: Decoder())
        assert client.post("/voice/start", json=body).json()["listening"]


def test_voice_interrupts_typed_work_and_does_not_restart_cancelled_work():
    runner = FakeRunner()
    voice = VoiceDriver(runner, "chat")
    runner.start("chat", "typed request", "desktop")
    voice.speech_started()
    voice.on_final("Stop!")
    assert runner.calls[-2:] == [("hold",), ("cancel", "stopped by voice")]
    runner.active.clear()
    voice.speech_started()
    voice.on_partial("Open")
    voice.on_partial("Open the app")
    runner.active.clear()
    voice.on_final("Open the app and continue")
    assert runner.calls[-1][0] == "expect"


async def test_stop_while_queued_and_overlay_cleanup(tmp_path):
    provider = Gated(["done"])
    runner, store, _, _, chat = setup(tmp_path, provider)
    labels = []
    runner.activity = lambda task, label, driving: labels.append(label)
    await runner.browser_lease.acquire()
    try:
        task = runner.start(chat, "test", "act")
        import asyncio
        await asyncio.sleep(0)
        assert "Waiting for computer" in labels
        runner.cancel(task)
        assert (await runner.wait(task, timeout=1))["status"] == "cancelled"
        assert labels[-1] is None and not provider.requests
    finally:
        runner.browser_lease.release()


def test_connected_pc_task_annotation_context_and_preferences(tmp_path, monkeypatch):
    calls = []
    labels = []

    class Window:
        def __init__(self, model):
            pass

        def execute(self, name, args):
            calls.append((name, self.speed, self.screen_vision))
            return {"status": "succeeded"}

    monkeypatch.setattr("raven_agent.tasks.DesktopSession", Window)
    provider = ScriptedProvider([[("navigate", {"url": "https://example.org/"})],
                                 [("desktop_focus", {"window_id": "Notepad"})], "Opened.", "Follow-up."])
    with make_client(Settings(data_dir=tmp_path, desktop_control=True, screen_vision=True), provider) as client:
        runner = client.app.state.runner
        runner.bridge = FakeBridge()
        runner.activity = lambda task, label, driving: labels.append(label)
        prefs = {"speed": "deliberate", "instructions": "Use metric units.", "vision": False}
        assert client.post("/settings/agent", json=prefs).is_success
        assert client.post("/settings/agent", json={"speed": "invalid"}).status_code == 422
        chat = client.post("/chats", json={}).json()["id"]
        url = f"/chats/{chat}/messages"
        result = client.post(url, json={"mode": "desktop", "text": "Look up a page and open Notepad."})
        assert result.is_success and runner.bridge.calls[0][0] == "open_tab"
        assert calls == [("desktop_focus", "deliberate", False)]
        assert "Opening page" in labels and "Switching apps" in labels and labels[-1] is None
        assert "Use metric units." in provider.requests[0].system
        client.post(url, json={"mode": "desktop", "text": "What did you open?"})
        assert "Opened." in [m.text for m in provider.requests[-1].messages]


def test_typed_correction_resumes_same_paused_task(settings):
    provider = ScriptedProvider(["Updated."])
    with make_client(settings, provider) as client:
        store = client.app.state.store
        chat = store.create_chat(None)["id"]
        task, _ = store.begin_request(chat, "original", "act")
        store.transition(task, "paused", "you took control")
        url = f"/tasks/{task}/steer"
        assert client.post(url, json={"text": " "}).status_code == 422
        assert client.post(url, json={"text": "use the other one"}).status_code == 202
        eventually(lambda: store.task_status(task) == "completed")
        assert "use the other one" in provider.requests[0].messages[-1].text
        assert client.post(url, json={"text": "too late"}).status_code == 409


def test_drawing_coordinates_are_window_relative(monkeypatch):
    session = object.__new__(DesktopSession)
    session.observed = True
    session._bounds = lambda: (100, 200, 300, 600)
    drawn = []
    monkeypatch.setattr("raven_agent.overlay.annotate", lambda *args: drawn.append(args))
    session._annotate({"shape": "arrow", "x": 0, "y": 500, "x2": 500, "y2": 750})
    assert drawn == [("arrow", (100, 400, 200, 500), "")]
