"""D076: Raven's side of the Blender bridge."""
import json
from raven_agent import blender


def test_no_bridge_means_a_clear_error(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    reply = blender.run("result = 1")
    assert not reply["ok"] and "desktop_launch Blender" in reply["error"]


def test_dead_bridge_is_reported(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    (tmp_path / "Raven").mkdir()
    (tmp_path / "Raven" / "blender-bridge.json").write_text(json.dumps({"port": 1, "token": "x", "pid": 1}))
    assert "not answering" in blender.run("result = 1", timeout=1)["error"]


def test_launch_clears_a_stale_handshake(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    (tmp_path / "Raven").mkdir()
    stale = tmp_path / "Raven" / "blender-bridge.json"
    stale.write_text("{}")
    args = blender.launch_args("blender.exe")
    assert not stale.exists() and args[1:] == ["--python", str(blender.BRIDGE)]
