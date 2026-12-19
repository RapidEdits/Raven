import json

import pytest

from raven_agent.config import Settings
from .conftest import make_client
from .test_agent_loop import ScriptedProvider


@pytest.mark.parametrize(("name", "term"), [
    ("motion-design", "stagger"),
    ("aftereffects-motion", "edit_motion_graphic"),
    ("render-qc", "render_matches_saved_hash"),
    ("story-editing", "cold open"),
    ("cutting-rhythm", "normal speed"),
    ("shot-matching", "RGB parade"),
])
def test_raven_can_load_installed_editing_skills(tmp_path, name, term):
    model = ScriptedProvider([[("read_editing_skill", {"name": name})], "Loaded the skill."])
    with make_client(Settings(data_dir=tmp_path, provider="offline_fixture"), model) as client:
        chat_id = client.post("/chats", json={}).json()["id"]
        result = client.post(f"/chats/{chat_id}/messages", json={"text": f"Use {name} to plan an After Effects edit."})
        assert result.status_code == 200
        assert result.json()["browser_steps"] == 0 and result.json()["artifacts"] == []
        assert name in model.requests[0].system
        tool = next(tool for tool in model.requests[0].tools if tool.name == "read_editing_skill")
        assert name in tool.parameters["properties"]["name"]["enum"]
        reply = json.loads(model.requests[1].messages[-1].text)
        assert reply["status"] == "succeeded"
        assert reply["name"] == name and term in reply["guidance"]
        assert reply["source"].startswith(("https://github.com/", "https://documents.blackmagicdesign.com/"))


@pytest.mark.parametrize("args", [
    {"name": "../config.py"},
    {"name": ["motion-design"]},
    {"name": "motion-design", "path": "config.py"},
])
def test_editing_skill_reader_accepts_only_catalog_names(tmp_path, args):
    model = ScriptedProvider([[("read_editing_skill", args)], "That skill is unavailable."])
    with make_client(Settings(data_dir=tmp_path, provider="offline_fixture"), model) as client:
        chat_id = client.post("/chats", json={}).json()["id"]
        client.post(f"/chats/{chat_id}/messages", json={"text": "Read a skill."})
        reply = json.loads(model.requests[1].messages[-1].text)
        assert reply["status"] == "failed" and reply["error"]["code"] == "bad_arguments"
