import json
import shutil
from types import SimpleNamespace

import pytest

from raven_agent import video_edit as video
from raven_agent.db import connect, migrate, utcnow
from raven_agent.documents.store import DocumentStore
from raven_agent.editorial import audio_observation
from raven_agent.store import Store

from .conftest import make_client


@pytest.mark.skipif(not shutil.which("ffmpeg") or not shutil.which("ffprobe"), reason="FFmpeg is not installed")
def test_attached_footage_and_local_audio_review(tmp_path, monkeypatch):
    source = tmp_path / "Footage With Spaces"
    source.mkdir()
    clip_path = source / "Synthetic Capture.mp4"
    video._run("ffmpeg", ["-v", "error", "-f", "lavfi", "-i", "testsrc2=size=320x180:rate=30",
                         "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000", "-t", "4",
                         "-pix_fmt", "yuv420p", "-c:v", "libx264", "-c:a", "aac", str(clip_path)])
    root, clips = video.scan_folder(str(source))
    db = connect(tmp_path / "raven.db")
    migrate(db)
    store = Store(db)
    docs = DocumentStore(store, tmp_path)
    chat = store.create_chat(None)["id"]
    docs.attach_footage(chat, root, clips)
    assert docs.footage(chat) == (root, clips)
    assert docs.footage(store.create_chat(None)["id"]) is None
    result = audio_observation(root, clips[0], 0, 2, tmp_path / "missing-model")
    assert result["speech_windows"] == [] and "unavailable" in result["speech_analysis"]
    assert len(result["rms_dbfs"]) == 4 and min(result["rms_dbfs"]) > -35
    assert "Synthetic Capture" not in json.dumps(result)
    model = tmp_path / "synthetic speech model"
    model.mkdir()
    (model / "model.bin").touch()

    def transcribe(samples, *, language, vad_filter):
        assert samples.shape == (32000,) and language == "en" and vad_filter
        return [SimpleNamespace(start=.2, end=1.1, avg_logprob=-.9, text="private dialogue")], None

    monkeypatch.setattr("raven_agent.editorial._speech_model", lambda _: SimpleNamespace(transcribe=transcribe))
    observed = audio_observation(root, clips[0], 0, 2, model)
    assert observed["speech_windows"] == [{"start": .2, "end": 1.1, "uncertain": True}]
    assert "private dialogue" not in json.dumps(observed)
    with pytest.raises(video.VideoError, match="outside"):
        audio_observation(root, clips[0], 3, 2)
    with clip_path.open("ab") as original:
        original.write(b"changed outside Raven")
    with pytest.raises(video.VideoError, match="changed since attachment"):
        clips[0].path(root)


def test_legacy_mp4_artifact_remains_readable(settings):
    with make_client(settings) as client:
        chat = client.post("/chats", json={}).json()["id"]
        store = client.app.state.runner.store
        docs = DocumentStore(store, settings.data_dir)
        rel = "artifacts/old/old.mp4"
        path = settings.data_dir / rel
        path.parent.mkdir(parents=True)
        path.write_bytes(b"prior local video")
        now = utcnow()
        model = {"width": 1920, "height": 1080, "fps": 60, "seconds": 5.0, "cuts": [{}],
                 "grade": {"reason": "Original legacy grade"}}
        with store.tx() as conn:
            conn.execute("INSERT INTO artifacts (id, chat_id, kind, title, current_version, created_at, updated_at, format)"
                         " VALUES ('old', ?, 'video_edit', 'Legacy cut', 1, ?, ?, 'mp4')", (chat, now, now))
            conn.execute("INSERT INTO artifact_versions (artifact_id, version, model_json, file_path, sha256,"
                         "change_summary, created_at) VALUES ('old', 1, ?, ?, ?, 'Legacy version', ?)",
                         (json.dumps(model), rel, docs._hash(rel), now))
        record = client.get("/documents/old").json()
        assert record["file_ok"] and record["format"] == "mp4"
        assert record["preview"]["notes"] == "Original legacy grade"
