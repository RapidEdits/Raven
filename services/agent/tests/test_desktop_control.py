import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from raven_agent.config import Settings
from raven_agent.desktop import TOOL_NAMES
from raven_agent.editorial import EditorialPlan
from raven_agent.video_edit import Clip

from .conftest import make_client
from .test_agent_loop import ScriptedProvider


def test_pc_mode_only_offers_desktop_tools_and_omits_previous_chat_content(tmp_path, monkeypatch):
    executed = []

    class FakeWindow:
        def __init__(self, model):
            assert model is None

        def execute(self, name, args):
            executed.append((name, args))
            return {"status": "succeeded", "app": "Notepad", "matches": True}

    monkeypatch.setattr("raven_agent.tasks.DesktopSession", FakeWindow)
    model = ScriptedProvider([
        "Previous task completed.",
        [("desktop_type", {"text": "synthetic test"})],
        [("render_video_edit", {"title": "Forbidden shortcut"})],
        "Verified the local text.",
    ])
    with make_client(Settings(data_dir=tmp_path, desktop_control=True), model) as client:
        chat = client.post("/chats", json={}).json()["id"]
        url = f"/chats/{chat}/messages"
        assert client.post(url, json={"text": "Prior private document contents", "mode": "dictate"}).is_success
        result = client.post(url, json={"text": "Type synthetic test in local Notepad.", "mode": "desktop"})
        assert result.is_success
        assert {t.name for t in model.requests[1].tools} == TOOL_NAMES | {
            "read_editing_skill", "motion_section", "motion_project_build", "edit_motion_graphic", "read_document"}
        assert [m.text for m in model.requests[1].messages] == ["Type synthetic test in local Notepad."]
        assert executed == [("desktop_type", {"text": "synthetic test"})]
        assert json.loads(model.requests[-1].messages[-1].text)["error"]["code"] == "unknown_tool"
        task = client.get(f"/tasks/{result.json()['task_id']}").json()
        assert [(c["kind"], c["tool"]) for c in task["checkpoints"] if c["tool"] == "desktop_type"] == [
            ("before_action", "desktop_type"), ("after_action", "desktop_type"),
        ]


def test_native_gameplay_edit_is_offered_and_saved_in_pc_mode(tmp_path, monkeypatch):
    class AttachedEditor:
        def __init__(self, model):
            self.vision = object()

        def run_editorial_template(self, path):
            pass

    def render(root, clips, edit, folder, *, launch):
        assert root == footage and clips[0].id == "clip_01"
        assert isinstance(launch.__self__, AttachedEditor)
        assert edit.frames == 600 and edit.joins[0]["applied"] == "dip"
        (folder / "project.aep").write_bytes(b"native project fixture")
        (folder / "render.mp4").write_bytes(b"native render fixture")

    footage = tmp_path / "Private Footage"
    footage.mkdir()
    clip = Clip("clip_01", "private recording.mp4", 20, 1920, 1080, True, 0, 1, 1)
    monkeypatch.setattr("raven_agent.tasks.DesktopSession", AttachedEditor)
    monkeypatch.setattr("raven_agent.app.video_edit.scan_folder", lambda _: (footage, [clip]))
    monkeypatch.setattr("raven_agent.editorial.render_editorial", render)
    plan = {"title": "The Trials", "target_seconds": 10, "cuts": [
        {"clip": "clip_01", "start": 0, "end": 4, "reason": "Hook"},
        {"clip": "clip_01", "start": 7, "end": 13, "reason": "Payoff", "transition": "dip"},
    ]}
    with pytest.raises(ValidationError, match="total 10 seconds"):
        EditorialPlan.model_validate({**plan, "target_seconds": 11})
    model = ScriptedProvider([
        [("read_editing_skill", {"name": "gameplay-editing"})],
        [("desktop_ae_assemble", plan)],
        "Saved the editable picture cut.",
    ])
    with make_client(Settings(data_dir=tmp_path, desktop_control=True, desktop_vision_model="local"), model) as client:
        chat = client.post("/chats", json={}).json()["id"]
        assert client.post(f"/chats/{chat}/footage", json={"path": str(footage)}).is_success
        assert client.post(f"/chats/{chat}/messages", json={"text": "Make a ten-second highlight edit", "mode": "desktop"}).is_success
        assert "desktop_ae_assemble" in {tool.name for tool in model.requests[0].tools}
        assert "gameplay-editing" in model.requests[0].system
        skill = json.loads(model.requests[1].messages[-1].text)
        assert skill["name"] == "gameplay-editing" and "fade through black" in skill["guidance"]
        result = json.loads(model.requests[-1].messages[-1].text)
        assert result["status"] == "succeeded" and "private recording" not in str(result)
        record = client.get(f"/documents/{result['artifact_id']}").json()
        assert record["format"] == "aep" and record["file_ok"] and record["render_ok"]
        assert result["frames"] == 600 and result["render_verified"]
        assert Path(record["abs_path"]).read_bytes() == b"native project fixture"
