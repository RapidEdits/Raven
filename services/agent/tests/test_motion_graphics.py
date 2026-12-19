import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from raven_agent.app import create_app
from raven_agent.config import Settings
from raven_agent.providers.experiential import map_response
from .test_agent_loop import ScriptedProvider


DRAFT = {
    "title": "Pulse",
    "seconds": 3,
    "background": "#101522",
    "layers": [
        {"kind": "ellipse", "name": "Pulse", "size": [120, 120], "color": "#37DCBA",
         "keys": [{"time": 0, "x": 100, "y": 270, "scale": 45, "opacity": 0},
                  {"time": 0.75, "x": 480, "scale": 110, "opacity": 100, "rotation": 30},
                  {"time": 3, "x": 680, "scale": 100, "rotation": 0}]},
        {"kind": "text", "text": "Pulse", "font_size": 54, "color": "#FFFFFF",
         "keys": [{"time": 0, "x": 480, "y": 270}]},
    ],
}


@pytest.fixture
def motion_renderer(monkeypatch):
    calls = []

    def render(plan, folder: Path, *, revision=None):
        calls.append(plan)
        if revision is not None:
            assert (folder / "source.aep").read_bytes() == b"native project fixture"
        (folder / "project.aep").write_bytes(b"native project fixture")
        (folder / "render.mp4").write_bytes(b"rendered video fixture")

    monkeypatch.setattr("raven_agent.motion_graphics.render_motion", render)
    return calls


def _create_and_revise(tmp_path, edit, *, tamper=False):
    provider = ScriptedProvider([[("create_motion_graphic", DRAFT)], "Created Pulse."])
    app = create_app(Settings(data_dir=tmp_path, provider="offline_fixture"), provider=provider)
    token = (tmp_path / "service-token").read_text().strip()
    with TestClient(app, headers={"Authorization": f"Bearer {token}"}) as client:
        chat_id = client.post("/chats", json={}).json()["id"]
        url = f"/chats/{chat_id}/messages"
        created = client.post(url, json={"text": "Create Pulse."}).json()
        artifact_id = created["artifacts"][0]["id"]
        first_url = f"/documents/{artifact_id}?version=1"
        version1 = client.get(first_url).json()
        if tamper:
            Path(version1["abs_path"]).write_bytes(b"opened externally")
        provider.turns = [[("edit_motion_graphic", {"artifact_id": artifact_id, **edit})], "Finished the edit request."]
        revised = client.post(url, json={"text": "Revise the existing motion graphic."}).json()
        assert "edit_motion_graphic" in [tool.name for tool in provider.requests[-2].tools]
        after = client.get(f"/documents/{artifact_id}").json()
        old = client.get(first_url).json()
        steps = app.state.store.checkpoints(revised["task_id"])
        result = [c["outcome"] for c in steps if c["kind"] == "after_action" and c["tool"] == "edit_motion_graphic"]
        return revised, version1, after, old, result[0]


REVISION = {"version": 1, "title": "Pulse Two", "seconds": 4,
            "text_edits": [{"layer": 2, "text": "PULSE TWO"}],
            "timing_edits": [{"layer": 1, "key_times": [0, 1.25, 3.75]}]}


def test_revise_motion_creates_a_new_version_and_preserves_source(tmp_path, motion_renderer):
    reply, first, after, old, outcome = _create_and_revise(tmp_path, REVISION)
    assert outcome["status"] == "succeeded"
    assert reply["artifacts"] == [{"id": first["id"], "version": 2, "title": "Pulse Two"}]
    assert after["version"] == 2 and after["file_ok"] and after["render_ok"]
    assert after["abs_path"] != first["abs_path"] and after["render_abs_path"] != first["render_abs_path"]
    assert old["sha256"] == first["sha256"] and old["render_sha256"] == first["render_sha256"]
    assert old["file_ok"] and old["render_ok"] and old["model"] == first["model"]
    assert after["model"]["seconds"] == 4
    assert after["model"]["layers"][1]["text"] == "PULSE TWO"
    assert [k["time"] for k in after["model"]["layers"][0]["keys"]] == [0, 1.25, 3.75]
    assert after["model"]["layers"][0]["keys"][1]["rotation"] == first["model"]["layers"][0]["keys"][1]["rotation"]
    assert len(motion_renderer) == 2


@pytest.mark.parametrize(("edit", "tamper", "error"), [
    ({"version": 2, "title": "Stale"}, False, "document_changed"),
    ({"version": 1, "text_edits": [{"layer": 1, "text": "not a text layer"}]}, False, "bad_arguments"),
    ({"version": 1, "timing_edits": [{"layer": 1, "key_times": [0, 1]}]}, False, "bad_arguments"),
    ({"version": 1, "title": "Changed"}, True, "file_changed_outside_raven"),
])
def test_rejects_stale_or_unusable_motion_edits(tmp_path, motion_renderer, edit, tamper, error):
    reply, _, after, _, outcome = _create_and_revise(tmp_path, edit, tamper=tamper)
    assert outcome["error"]["code"] == error
    assert reply["artifacts"] == [] and after["version"] == 1 and len(motion_renderer) == 1


def test_chat_creates_checkpointed_project_and_video(tmp_path, motion_renderer):
    provider = ScriptedProvider([[("create_motion_graphic", DRAFT)], "Created Pulse."])
    app = create_app(Settings(data_dir=tmp_path, provider="offline_fixture"), provider=provider)
    token = (tmp_path / "service-token").read_text().strip()
    with TestClient(app, headers={"Authorization": f"Bearer {token}"}) as client:
        chat_id = client.post("/chats", json={}).json()["id"]
        result = client.post(f"/chats/{chat_id}/messages", json={"text": "Create and render a motion graphic."})
        assert result.status_code == 200
        reply = result.json()
        assert reply["browser_steps"] == 0
        artifact, = reply["artifacts"]
        assert artifact["title"] == "Pulse"
        assert "create_motion_graphic" in [tool.name for tool in provider.requests[0].tools]
        info = client.get(f"/documents/{artifact['id']}").json()
        assert info["format"] == "aep" and info["file_ok"] and info["render_ok"]
        assert info["model"]["layers"][0]["name"] == "Pulse"
        assert Path(info["abs_path"]).read_bytes() == b"native project fixture"
        Path(info["render_abs_path"]).write_bytes(b"modified")
        assert client.get(f"/documents/{artifact['id']}").json()["render_ok"] is False
        assert client.get(f"/chats/{chat_id}/documents").json()[0]["format"] == "aep"
        assert len(motion_renderer) == 1
        steps = app.state.store.checkpoints(reply["task_id"])
        assert [c["kind"] for c in steps if c["tool"] == "create_motion_graphic"] == [
            "before_action", "after_action",
        ]


def test_raven_retries_an_output_limited_motion_request_once(tmp_path, motion_renderer):
    class LimitedProvider(ScriptedProvider):
        async def generate(self, req):
            if not self.requests:
                self.requests.append(req)
                return map_response({"choices": [{"finish_reason": "length", "message": {"content": ""}}]}, self.model)
            return await super().generate(req)

    provider = LimitedProvider([[("create_motion_graphic", DRAFT)], "Created Pulse."])
    app = create_app(Settings(data_dir=tmp_path, provider="offline_fixture"), provider=provider)
    token = (tmp_path / "service-token").read_text().strip()
    with TestClient(app, headers={"Authorization": f"Bearer {token}"}) as client:
        chat_id = client.post("/chats", json={}).json()["id"]
        reply = client.post(f"/chats/{chat_id}/messages", json={"text": "Create Pulse."}).json()
        assert len(reply["artifacts"]) == len(motion_renderer) == 1
        assert [req.max_output_tokens for req in provider.requests] == [4096, 8192, 4096]


@pytest.mark.parametrize("override", [
    {"script": "alert('untrusted')"},
    {"layers": [{**DRAFT["layers"][0], "keys": [{"time": 3.01, "x": 1}]}]},
    {"layers": [{**DRAFT["layers"][0], "keys": [{"time": 1, "x": 1}, {"time": 0, "x": 2}]}]},
])
def test_invalid_scene_cannot_start_the_renderer(tmp_path, motion_renderer, override):
    provider = ScriptedProvider([[("create_motion_graphic", {**DRAFT, **override})], "The plan is invalid."])
    app = create_app(Settings(data_dir=tmp_path, provider="offline_fixture"), provider=provider)
    token = (tmp_path / "service-token").read_text().strip()
    with TestClient(app, headers={"Authorization": f"Bearer {token}"}) as client:
        chat_id = client.post("/chats", json={}).json()["id"]
        reply = client.post(f"/chats/{chat_id}/messages", json={"text": "Render."}).json()
        assert reply["artifacts"] == []
        assert motion_renderer == []
        assert "bad_arguments" in provider.requests[-1].messages[-1].text


@pytest.mark.skipif(os.environ.get("RAVEN_TEST_AFTER_EFFECTS") != "1", reason="Requires native After Effects and FFmpeg")
def test_native_after_effects_render_through_raven(tmp_path):
    _, original, revised, old, outcome = _create_and_revise(tmp_path, REVISION)
    assert outcome["status"] == "succeeded", outcome
    assert revised["version"] == 2 and revised["model"]["seconds"] == 4
    assert old["sha256"] == original["sha256"] and old["render_sha256"] == original["render_sha256"]
    assert revised["sha256"] != old["sha256"] and revised["render_sha256"] != old["render_sha256"]
    for info in (old, revised):
        assert info["file_ok"] and info["render_ok"]
        assert Path(info["abs_path"]).read_bytes()[:4] == b"RIFX"
        assert Path(info["render_abs_path"]).read_bytes()[4:8] == b"ftyp"
