"""T-LNK-01 .. T-LNK-05: native-messaging framing, and the real chain without Chrome:

    HTTP POST /chats/{id}/messages (mode act)  ->  service agent loop (scripted model)  ->  BrowserBridge
    ->  WebSocket  ->  native host PROCESS (python -m raven_agent.native_host)  ->  stdio frames  ->  this test,
    which plays the extension background and answers open_tab / act.
"""

import io
import json
import os
import socket
import struct
import subprocess
import sys
import threading
import time
from pathlib import Path

import httpx
import pytest
import uvicorn

from raven_agent.app import create_app
from raven_agent.config import Settings
from raven_agent.native_host import FrameError, encode_frame, main as host_main, read_frame

from .test_agent_loop import ScriptedProvider, obs

EXT_ID = "ncogohoognjejamlfkddmhlgmjajenio"
ORIGIN = f"chrome-extension://{EXT_ID}/"


# ---- framing -------------------------------------------------------------------------------------------

def test_frame_round_trip_and_limits():
    msg = {"type": "hello", "text": "naïve ✓"}
    frame = encode_frame(msg)
    assert struct.unpack("<I", frame[:4])[0] == len(frame) - 4
    assert read_frame(io.BytesIO(frame)) == msg
    assert read_frame(io.BytesIO(b"")) is None
    with pytest.raises(FrameError):
        encode_frame({"x": "a" * 2_000_000})  # over Chrome's 1 MB host->browser limit
    big = struct.pack("<I", 10) + b"0123456789"
    with pytest.raises(FrameError):
        read_frame(io.BytesIO(big), limit=5)
    with pytest.raises(FrameError):
        read_frame(io.BytesIO(struct.pack("<I", 3) + b"{x}"))
    with pytest.raises(FrameError):
        read_frame(io.BytesIO(struct.pack("<I", 10) + b"{}"))


def test_host_refuses_unknown_origin(tmp_path, monkeypatch):
    monkeypatch.setenv("RAVEN_DATA_DIR", str(tmp_path))
    assert host_main(["--allowed", EXT_ID, "chrome-extension://someoneelse/"]) == 3
    assert host_main([ORIGIN]) == 3  # no allowed IDs configured
    assert "refusing caller origin" in (tmp_path / "native-host.log").read_text(encoding="utf-8")


# ---- real service + real host process ------------------------------------------------------------------

def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Service:
    def __init__(self, tmp: Path, provider):
        self.port = free_port()
        settings = Settings(data_dir=tmp, port=self.port, provider="offline_fixture")
        tmp.mkdir(parents=True, exist_ok=True)
        self.app = create_app(settings, provider=provider)
        (tmp / "service.json").write_text(json.dumps({"port": self.port}), encoding="utf-8")
        self.token = (tmp / "service-token").read_text(encoding="utf-8").strip()
        self.server = uvicorn.Server(uvicorn.Config(self.app, host="127.0.0.1", port=self.port, log_level="warning"))
        self.thread = threading.Thread(target=self.server.run, daemon=True)

    def __enter__(self):
        self.thread.start()
        deadline = time.time() + 15
        while not self.server.started:
            assert time.time() < deadline, "service did not start"
            time.sleep(0.05)
        return self

    def __exit__(self, *exc):
        self.server.should_exit = True
        self.thread.join(timeout=10)

    def client(self) -> httpx.Client:
        return httpx.Client(base_url=f"http://127.0.0.1:{self.port}", headers={"Authorization": f"Bearer {self.token}"}, timeout=60)


class FakeChrome:
    """Plays the extension background on the host's stdio."""

    def __init__(self, tmp: Path):
        env = {**os.environ, "RAVEN_DATA_DIR": str(tmp)}
        self.proc = subprocess.Popen([sys.executable, "-m", "raven_agent.native_host", "--allowed", EXT_ID, ORIGIN],
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE, env=env)

    def send(self, msg):
        self.proc.stdin.write(encode_frame(msg))
        self.proc.stdin.flush()

    def recv(self):
        return read_frame(self.proc.stdout)

    def close(self):
        try:
            self.proc.stdin.close()  # Chrome closing the port: the host must exit on its own
            self.proc.wait(timeout=10)
        finally:
            if self.proc.poll() is None:
                self.proc.kill()


def wait_for(pred, timeout=15):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if pred():
            return True
        time.sleep(0.1)
    return False


def test_websocket_requires_the_service_token(tmp_path):
    import websockets.sync.client as wsc
    from websockets.exceptions import InvalidStatus, ConnectionClosed

    with Service(tmp_path / "svc", ScriptedProvider(["x"])) as svc:
        url = f"ws://127.0.0.1:{svc.port}/browser/connect"
        for headers in ({}, {"Authorization": "Bearer wrong"}):
            with pytest.raises((InvalidStatus, ConnectionClosed)):
                with wsc.connect(url, additional_headers=headers, open_timeout=5) as ws:
                    ws.recv(timeout=5)
        assert svc.client().get("/status").json()["browser"]["connected"] is False


def test_act_request_runs_through_service_host_and_extension(tmp_path):
    provider = ScriptedProvider([
        [("navigate", {"url": "https://en.wikipedia.org/"})],
        [("fill_element", {"target_id": "e1", "text": "Alan Turing"})],
        "Filled the search box on https://en.wikipedia.org/wiki/Main_Page.",
    ])
    ddir = tmp_path / "svc"
    with Service(ddir, provider) as svc:
        chrome = FakeChrome(ddir)
        try:
            assert chrome.recv() == {"type": "status", "service": "connected"}
            chrome.send({"type": "hello", "extension_id": EXT_ID, "extension_version": "0.1.0"})
            http = svc.client()
            assert wait_for(lambda: http.get("/status").json()["browser"]["connected"])
            chat = http.post("/chats", json={"title": "t"}).json()

            seen = []

            def extension():
                for _ in range(2):
                    req = chrome.recv()
                    seen.append(req)
                    if req["method"] == "open_tab":
                        chrome.send({"type": "response", "id": req["id"], "ok": True,
                                     "result": {"tab_id": "42", "observation": obs("s1")}})
                    else:
                        r = req["params"]["request"]
                        chrome.send({"type": "response", "id": req["id"], "ok": True, "result": {
                            "result": {"action_id": r["action_id"], "status": "succeeded", "evidence": {"verified": True},
                                       "next_snapshot_id": "s2", "error": None}, "observation": obs("s2")}})

            t = threading.Thread(target=extension, daemon=True)
            t.start()
            reply = http.post(f"/chats/{chat['id']}/messages", json={"text": "Search Wikipedia for Alan Turing", "mode": "act"})
            t.join(timeout=10)
            assert reply.status_code == 200, reply.text
            body = reply.json()
            assert body["browser_steps"] == 2 and "Filled the search box" in body["text"]

            assert [r["method"] for r in seen] == ["open_tab", "act"]
            assert seen[0]["params"]["url"] == "https://en.wikipedia.org/"
            act = seen[1]["params"]
            assert act["tab_id"] == "42" and act["request"]["snapshot_id"] == "s1"
            assert act["request"]["task_id"] == body["task_id"]

            task = http.get(f"/tasks/{body['task_id']}").json()
            steps = [e["reason"] for e in task["events"] if e["kind"] == "step"]
            assert steps == ["navigate https://en.wikipedia.org/ -> succeeded", "fill_element e1 -> succeeded"]
            assert task["status"] == "completed"
        finally:
            chrome.close()
        assert chrome.proc.returncode == 0
        log = (ddir / "native-host.log").read_text(encoding="utf-8")
        assert "Alan Turing" not in log  # the host never logs page or request content


def test_without_the_extension_act_requests_answer_without_tools(tmp_path):
    provider = ScriptedProvider(["I can't use the browser right now: the Raven extension is not connected."])
    with Service(tmp_path / "svc", provider) as svc:
        http = svc.client()
        chat = http.post("/chats", json={}).json()
        body = http.post(f"/chats/{chat['id']}/messages", json={"text": "open wikipedia", "mode": "act"}).json()
        assert body["browser_steps"] == 0
        # Only the document tools are offered; no browser tool without the extension.
        assert {t.name for t in provider.requests[0].tools} == {
        "record_findings", "create_document", "create_workbook", "edit_table", "read_document", "create_motion_graphic",
        "edit_motion_graphic", "motion_section", "motion_project_build", "read_editing_skill",
        }
        assert "extension is not connected" in provider.requests[0].system
