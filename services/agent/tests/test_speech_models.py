"""D094: the speech model is chosen for the PC, downloaded on first use, checked, and resumed after a break."""

import hashlib
import http.server
import io
import threading
import time
import zipfile

import pytest

from raven_agent.voice import models as M

from .conftest import make_client

BODY = bytes(range(256)) * 12000  # 3 MB, more than one chunk
CONFIG = b"{}"


def _wheel():
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        for name in ("nvidia/cublas/bin/cublas64_12.dll", "nvidia/cublas/bin/cublasLt64_12.dll",
                     "nvidia/cublas/bin/nvblas64_12.dll", "x.dist-info/License.txt"):
            z.writestr(name, name)
    return out.getvalue()


@pytest.fixture
def web(monkeypatch):
    """A local file server that understands Range, with small stand-ins for the pinned files."""
    files = {"/config.json": CONFIG, "/model.bin": BODY, "/cublas.whl": _wheel()}
    asked = []

    class Handler(http.server.BaseHTTPRequestHandler):
        slow = False

        def do_GET(self):
            body, start = files[self.path], 0
            asked.append((self.path, self.headers.get("Range")))
            if span := self.headers.get("Range"):
                start = int(span[6:-1])
            self.send_response(206 if start else 200)
            self.send_header("Content-Length", str(len(body) - start))
            self.end_headers()
            for i in range(start, len(body), 1 << 18):
                try:
                    self.wfile.write(body[i:i + (1 << 18)])
                except OSError:
                    return
                if Handler.slow:
                    time.sleep(0.05)

        def log_message(self, *args):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_address[1]}/"

    def pinned(name):
        body = files["/" + name]
        return M.File(name, base + name, len(body), hashlib.sha256(body).hexdigest())

    pair = (pinned("config.json"), pinned("model.bin"))
    monkeypatch.setattr(M, "LARGE", M.Model("large-v3-turbo", "Large", pair, gpu=True))
    monkeypatch.setattr(M, "SMALL", M.Model("small.en", "Small", pair))
    monkeypatch.setattr(M, "BLAS", pinned("cublas.whl"))
    yield type("Web", (), {"files": files, "asked": asked, "handler": Handler})
    server.shutdown()


def _wait(models):
    models._thread.join(20)
    assert not models.downloading


def test_the_model_follows_the_graphics_card_and_older_ones_keep_working(tmp_path, web):
    assert M.SpeechModels(tmp_path, gpu_mb=lambda: 12288).status()["offer"]["name"] == "large-v3-turbo"
    models = M.SpeechModels(tmp_path, gpu_mb=lambda: 4096)
    assert models.status()["offer"]["name"] == "small.en" and not models.status()["ready"]
    (tmp_path / "faster-whisper-base.en").mkdir()
    (tmp_path / "faster-whisper-base.en" / "model.bin").write_bytes(b"x")
    status = models.status()
    assert status["ready"] and status["name"] == "base.en" and status["offer"]["name"] == "small.en"
    assert M.SpeechModels(tmp_path, "base.en").status()["offer"] is None  # a developer's own choice stands


def test_footage_is_read_with_whichever_model_is_there(tmp_path):
    assert M.processor_folder(tmp_path).name == "faster-whisper-small.en"  # none yet: the caller reports it missing
    for name in ("large-v3-turbo", "base.en", "small.en"):
        (tmp_path / f"faster-whisper-{name}").mkdir()
        (tmp_path / f"faster-whisper-{name}" / "model.bin").write_bytes(b"x")
        assert M.processor_folder(tmp_path).name == f"faster-whisper-{name}"


def test_download_checks_unpacks_and_then_offers_nothing_more(tmp_path, web):
    ready = []
    models = M.SpeechModels(tmp_path, gpu_mb=lambda: 12288)
    models.start(lambda: ready.append(1))
    _wait(models)
    status = models.status()
    assert ready == [1] and status["error"] is None and status["offer"] is None
    assert status["name"] == "large-v3-turbo" and status["on_gpu"] and status["done"] == status["total"]
    assert (tmp_path / "faster-whisper-large-v3-turbo" / "model.bin").read_bytes() == BODY
    assert sorted(p.name for p in (tmp_path / "nvidia").iterdir()) == ["License.txt", "cublas64_12.dll", "cublasLt64_12.dll"]
    assert not list(tmp_path.glob("download-*")) and not list(tmp_path.rglob("*.whl"))
    models.gpu_failed = True  # the card refused it: the processor's model is offered instead
    assert models.best() is None and models.status()["offer"]["name"] == "small.en"


def test_a_stopped_download_goes_on_where_it_was(tmp_path, web):
    models = M.SpeechModels(tmp_path, gpu_mb=lambda: 0)
    web.handler.slow = True
    models.start()
    end = time.monotonic() + 10
    while models.done < M.CHUNK and time.monotonic() < end:
        time.sleep(0.01)
    models.cancel()
    assert not models.status()["ready"] and models.status()["error"] is None
    web.handler.slow = False
    models.start()
    _wait(models)
    assert models.status()["ready"]
    assert web.asked[-1][0] == "/model.bin" and web.asked[-1][1] not in (None, "bytes=0-")
    assert (tmp_path / "faster-whisper-small.en" / "model.bin").read_bytes() == BODY


def test_a_changed_file_is_refused_and_deleted(tmp_path, web):
    web.files["/model.bin"] = BODY[:-1] + b"!"
    models = M.SpeechModels(tmp_path, gpu_mb=lambda: 0)
    models.start()
    _wait(models)
    assert "checksum" in models.status()["error"] and not models.status()["ready"]
    assert not list(tmp_path.rglob("model.bin"))


def test_too_little_disk_space_and_no_network_are_said_plainly(tmp_path, web, monkeypatch):
    models = M.SpeechModels(tmp_path, gpu_mb=lambda: 0)
    with monkeypatch.context() as m:
        m.setattr(M.shutil, "disk_usage", lambda path: type("D", (), {"free": 1000})())
        models.start()
        _wait(models)
    assert "disk space" in models.status()["error"]
    gone = M.File("model.bin", "http://127.0.0.1:9/model.bin", 5, "0")
    monkeypatch.setattr(M, "SMALL", M.Model("small.en", "Small", (gone,)))
    models = M.SpeechModels(tmp_path, gpu_mb=lambda: 0)
    models.start()
    _wait(models)
    assert "internet" in models.status()["error"]


def test_a_card_that_fails_hands_over_to_the_processor(tmp_path, web, monkeypatch):
    models = M.SpeechModels(tmp_path, gpu_mb=lambda: 12288)
    models.start()
    _wait(models)
    made = []

    class Whisper:
        def __init__(self, path, device, **kw):
            made.append(device)

    monkeypatch.setattr("faster_whisper.WhisperModel", Whisper)
    ears = models.load()  # the stand-in libraries are not real ones, as on a PC with a broken driver
    assert made == ["cpu"] and models.gpu_failed
    assert not ears.partials  # too slow there to guess at half sentences as well


def test_talk_without_a_model_offers_the_download(settings, web, monkeypatch):
    monkeypatch.setattr("raven_agent.voice.models.gpu_memory_mb", lambda: 0)
    with make_client(settings) as client:
        client.app.state.voice.models._gpu_mb = lambda: 0
        body = {"chat_id": client.post("/chats", json={}).json()["id"], "mode": "act"}
        reply = client.post("/voice/start", json=body)
        assert reply.status_code == 409 and reply.json()["error"]["code"] == "voice_model_missing"
        assert client.get("/voice/model").json()["offer"]["name"] == "small.en"
        monkeypatch.setattr("raven_agent.voice.session._load", lambda models: object())
        assert client.post("/voice/model/download").status_code == 200
        end = time.monotonic() + 10
        while not client.get("/voice/model").json()["ready"] and time.monotonic() < end:
            time.sleep(0.02)
        assert client.get("/voice/model").json()["ready"]
