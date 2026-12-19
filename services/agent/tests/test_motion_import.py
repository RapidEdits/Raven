import hashlib
import json
import os
from pathlib import Path

import pytest

from raven_agent.config import Settings
from .conftest import make_client
from .test_agent_loop import ScriptedProvider


EXAMPLE = b"RIFX\x00\x00\x00\x0cEgg!nativeAE"
SOURCE = Path(__file__).resolve().parents[3] / "tests/evidence/motion-raven-2026-12-06/orbit-in-motion-v2.aep"


def import_project(client, chat_id, payload, filename="orbit-in-motion-v2.aep"):
    return client.post(f"/chats/{chat_id}/after-effects", params={"filename": filename},
                       content=payload, headers={"Content-Type": "application/octet-stream"})


def edit_project(client, provider, chat_id, artifact, composition, *, layer=7, key_times=None, easing_edits=None):
    args = {"artifact_id": artifact, "version": 1, "composition": composition,
            "title": "Orbital Study", "seconds": 7,
            "text_edits": [{"layer": layer, "text": "ORBITAL STUDY"}],
            "timing_edits": [{"layer": layer, "key_times": key_times or [0, 1.8, 2.2, 2.95, 6.0]}]}
    if easing_edits:
        args["easing_edits"] = easing_edits
    provider.turns = [[("read_document", {"document_id": artifact})], [("edit_motion_graphic", args)], "Saved v2."]
    result = client.post(f"/chats/{chat_id}/messages", json={"text": "Revise the imported project."}).json()
    read, edit = [request.messages[-1].text for request in provider.requests[-2:]]
    assert '"origin":"imported"' in read
    assert '"status":"succeeded"' in edit, edit
    return result


@pytest.fixture
def imported_motion(monkeypatch):
    from raven_agent import motion_import

    layers = [{"layer_number": n, "name": f"Layer {n}", "key_times": []} for n in range(1, 7)]
    layers.append({"layer_number": 7, "name": "Headline", "text": "ORBIT IN MOTION",
                   "text_editable": True, "key_times": [0, 1.35, 1.75, 2.5, 5.5]})
    composition = {"id": 8, "name": "Orbit in Motion", "width": 960, "height": 540,
                   "fps": 24, "seconds": 6, "layers": layers}
    calls = []

    def inspect(folder, filename):
        assert (folder / "source.aep").read_bytes() == EXAMPLE
        return motion_import.ImportedMotion(title="Orbit in Motion", compositions=[composition])

    def render(folder, composition, edit):
        calls.append((composition, edit))
        assert (folder / "source.aep").read_bytes() == EXAMPLE
        (folder / "project.aep").write_bytes(b"revised project")
        (folder / "render.mp4").write_bytes(b"revised render")
        return motion_import.ProjectInventory(compositions=[composition])

    monkeypatch.setattr(motion_import, "inspect_project", inspect)
    monkeypatch.setattr(motion_import, "render_revision", render)
    return calls


def test_import_and_edit_preserve_the_uploaded_aep(tmp_path, imported_motion):
    provider = ScriptedProvider([""])
    with make_client(Settings(data_dir=tmp_path, provider="offline_fixture"), provider) as client:
        chat = client.post("/chats", json={}).json()["id"]
        response = import_project(client, chat, EXAMPLE)
        assert response.status_code == 201, response.text
        artifact = response.json()["id"]
        before = client.get(f"/documents/{artifact}").json()
        assert before["origin"] == "imported" and before["file_ok"] and before.get("render_ok") is None
        assert before["version"] == 1 and Path(before["abs_path"]).read_bytes() == EXAMPLE
        reply = edit_project(client, provider, chat, artifact, 8)
        assert reply["artifacts"] == [{"id": artifact, "version": 2, "title": "Orbital Study"}]
        after = client.get(f"/documents/{artifact}").json()
        assert after["file_ok"] and after["render_ok"]
        assert after["model"]["compositions"][0]["layers"][-1]["text"] == "ORBITAL STUDY"
        assert after["model"]["compositions"][0]["layers"][-1]["key_times"] == [0, 1.8, 2.2, 2.95, 6.0]
        assert len(imported_motion) == 1
        first = client.get(f"/documents/{artifact}", params={"version": 1}).json()
        assert first["file_ok"] and first["sha256"] == before["sha256"]


@pytest.mark.parametrize(("end", "should_render"), [(1.75, True), (1.63, False)])
def test_easing_can_target_a_single_imported_segment(tmp_path, imported_motion, end, should_render):
    provider = ScriptedProvider([""])
    with make_client(Settings(data_dir=tmp_path, provider="offline_fixture"), provider) as client:
        chat = client.post("/chats", json={}).json()["id"]
        artifact = import_project(client, chat, EXAMPLE).json()["id"]
        easing = {"layer": 7, "property": "opacity", "start": 1.35, "end": end,
                  "out_influence": 25, "in_influence": 72}
        provider.turns = [[("edit_motion_graphic", {"artifact_id": artifact, "version": 1,
                                                    "composition": 8, "easing_edits": [easing]})], "Reviewed."]
        result = client.post(f"/chats/{chat}/messages", json={"text": "Ease the headline reveal."}).json()
        tool_reply = json.loads(provider.requests[-1].messages[-1].text)
        if should_render:
            assert tool_reply["status"] == "succeeded", tool_reply
            assert result["artifacts"][0]["version"] == 2
            assert imported_motion[0][1].easing_edits[0].model_dump() == easing
        else:
            assert tool_reply["error"]["code"] == "bad_arguments"
            assert result["artifacts"] == [] and imported_motion == []


@pytest.mark.parametrize(("filename", "payload"), [
    ("not-a-project.txt", EXAMPLE),
    ("project.aep", b"not an AEP"),
    ("../project.aep", EXAMPLE),
])
def test_rejects_invalid_projects_before_native_inspection(tmp_path, filename, payload):
    with make_client(Settings(data_dir=tmp_path, provider="offline_fixture")) as client:
        chat = client.post("/chats", json={}).json()["id"]
        response = import_project(client, chat, payload, filename)
        assert response.status_code == 422
        assert client.get(f"/chats/{chat}/documents").json() == []


@pytest.mark.skipif(os.environ.get("RAVEN_TEST_AFTER_EFFECTS") != "1", reason="Requires the native After Effects renderer")
def test_native_import_and_revision(tmp_path):
    provider = ScriptedProvider([""])
    source = SOURCE.read_bytes()
    with make_client(Settings(data_dir=tmp_path, provider="offline_fixture"), provider) as client:
        chat = client.post("/chats", json={}).json()["id"]
        response = import_project(client, chat, source)
        assert response.status_code == 201, response.text
        artifact = response.json()["id"]
        before = client.get(f"/documents/{artifact}").json()
        composition, = before["model"]["compositions"]
        assert composition["name"] == "Orbit in Motion" and composition["seconds"] == 6
        headline, = [layer for layer in composition["layers"] if layer["name"] == "Headline"]
        assert headline["text"] == "ORBIT IN MOTION"
        assert headline["key_times"] == pytest.approx([0, 1.35, 1.75, 2.5, 5.5], abs=0.00003)
        easing = [{"layer": headline["layer_number"], "property": name, "start": 1.8, "end": 2.2,
                   "out_influence": 28, "in_influence": 72} for name in ("opacity", "position", "scale")]
        reply = edit_project(client, provider, chat, artifact, composition["id"],
                             layer=headline["layer_number"], easing_edits=easing)
        assert reply["artifacts"][0]["version"] == 2
        after = client.get(f"/documents/{artifact}").json()
        assert after["file_ok"] and after["render_ok"]
        edited, = after["model"]["compositions"]
        headline, = [layer for layer in edited["layers"] if layer["name"] == "Headline"]
        assert edited["seconds"] == 7 and headline["text"] == "ORBITAL STUDY"
        assert headline["key_times"] == pytest.approx([0, 1.8, 2.2, 2.95, 6.0], abs=0.00003)
        observed = after["model"]["easing_changes"]
        assert [item["property"] for item in observed] == ["opacity", "position", "scale"]
        for item in observed:
            assert item["before_out_influence"] != item["out_influence"]
            assert item["before_in_influence"] != item["in_influence"]
            assert item["out_influence"] == pytest.approx(28)
            assert item["in_influence"] == pytest.approx(72)
        assert before["sha256"] == hashlib.sha256(SOURCE.read_bytes()).hexdigest()
