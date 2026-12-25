"""Autonomous asset builds. The optional integration test uses installed Blender and no model."""
import json
import os
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image

from raven_agent import blender, blender_asset
from raven_agent.agent import BrowserAgent, MUTATING
from .test_agent_loop import ScriptedProvider

TOOL = "desktop_blender_asset"
CALL = [(TOOL, {"name_hint": "model", "code": "design()"})]


@pytest.mark.parametrize("measurements", [
    {"dimensions_mm": [23, 23, 2.8], "triangles": 1500},
    {"dimensions_mm": [23.43, 23.43, 3], "triangles": 1500},
    {"dimensions_mm": [23.43, 23.43, 2.8], "triangles": 3000},
])
def test_reject_wrong_scale_or_budget(measurements):
    with pytest.raises(ValueError):
        blender_asset.check_brief("coin, 23.43 mm across, 2.8 mm thick, under 3,000 triangles", measurements)


def test_wrap_top_legend_and_keep_beads_clear():
    from raven_agent.asset_surface import layout

    commands = [["beads", "both", 75, 60, 2], ["arc", "back", 70, 300, 60, 8, "RAVEN MODEL"],
                ["arc", "front", 65, 220, 140, 9, "HELLO!"]]
    fixes = layout(commands)
    assert len(fixes) == 2
    assert commands[1][3:5] == [-60, 60]
    assert commands[2][3:5] == [220, 140]
    assert commands[0][2] > 78


def test_no_lettering_overlay_for_empty_arc():
    from raven_agent.asset_surface import layout

    with pytest.raises(ValueError, match="inscription"):
        layout([["arc", "front", 70, 10, 10, 8, "RAVEN"]])


def test_surface_rejects_mixed_units_and_placeholder():
    with pytest.raises(ValueError, match="percentages"):
        blender_asset.check_art("medallion", [["finish", 10]])
    with pytest.raises(ValueError, match="symbol"):
        blender_asset.check_art("medallion", [["finish", 100], ["text", "front", 0, 0, 4, "CROWN"]])


def test_missing_blender_and_cancel_leave_no_files(tmp_path, monkeypatch):
    monkeypatch.setattr(blender, "executable", lambda: None)
    assert blender_asset.build("x", "", lambda: False, print, root=tmp_path)["error"]["code"] == "blender_missing"
    monkeypatch.setattr(blender, "executable", lambda: "unused")
    assert blender_asset.build("x", "", lambda: True, print, root=tmp_path)["status"] == "failed"
    assert not list(tmp_path.iterdir())


def test_cleanup_after_failure_and_unique_publication(tmp_path, monkeypatch):
    monkeypatch.setattr(blender, "executable", lambda: "blender")
    root = tmp_path / "output"

    class Worker:
        returncode = 0

        def __init__(self, cmd, **kw):
            assert "--factory-startup" in cmd and "--disable-autoexec" in cmd
            self.folder = Path(cmd[-1])

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            pass

        def poll(self):
            return 0

    def complete(process, work, *args):
        if (work / "design.py").read_text() == "error":
            (work / "error.txt").write_text("Bad mesh")
            return
        (work / "verified.json").write_text(json.dumps({"triangles": 12}))
        for name in ("model.blend", "model.glb", "preview.png"):
            (work / "output" / name).write_bytes(b"fixture")

    monkeypatch.setattr(blender_asset.subprocess, "Popen", Worker)
    monkeypatch.setattr(blender_asset, "_wait", complete)

    def attempt(code):
        return blender_asset.build("../../escape", code, lambda: False, print, root=root)

    assert "Bad mesh" in attempt("error")["error"]["message"]
    assert not list(root.iterdir())
    paths = [Path(attempt("ok")["files"][0]) for _ in range(2)]
    assert paths[0] != paths[1]
    assert all(p.parent.parent == root and p.is_file() for p in paths)


@pytest.mark.parametrize("vision", [False, True])
async def test_retry_and_preview_only_with_vision(tmp_path, vision):
    image = tmp_path / "preview.png"
    Image.new("RGB", (10, 10)).save(image)
    results = iter([{"status": "failed", "error": {"message": "mesh open"}},
                    {"status": "succeeded", "files": ["model.glb", str(image)]}])
    session = SimpleNamespace(execute=lambda *_: next(results), screen_vision=vision)
    model = ScriptedProvider([CALL, CALL, "Built."])
    run = await BrowserAgent(model, None, desktop_session=session).run("task", [], "build a model")
    assert TOOL in MUTATING and run.steps == 2 and "model.glb" in run.text
    assert "mesh open" in model.requests[1].messages[-1].text
    assert bool(model.requests[-1].messages[-1].images) is vision


async def test_no_success_claim_if_all_builds_fail():
    session = SimpleNamespace(execute=lambda *_: {"status": "failed", "error": {"message": "bad UVs"}})
    model = ScriptedProvider([CALL, "Asset completed!"])
    run = await BrowserAgent(model, None, desktop_session=session).run("task", [], "build a model")
    assert "bad UVs" in run.text and "completed!" not in run.text


@pytest.mark.skipif(not os.getenv("RAVEN_TEST_BLENDER"), reason="set RAVEN_TEST_BLENDER=1 to use installed Blender")
def test_blender_end_to_end(tmp_path):
    # The live bridge's file restriction still applies to generated modeling code.
    blocked = blender_asset.build("blocked", "bpy.ops.wm.save_as_mainfile(filepath='x')", lambda: False, print, root=tmp_path)
    assert "outside" in blocked["error"]["message"] and not list(tmp_path.iterdir())
    result = blender_asset.build("test", """lathe([(2,-1),(9,-1),(10,-.9),(10,.9),(9,1),(2,1)],48,8,.3)
finish(100, 'BE9563')
finish(72, 'CBCED0')
motif('front',0,0,52,'compass')
beads('both',83,80,1.5)
mill(120)
""", lambda: False, print, root=tmp_path)
    assert result["status"] == "succeeded", result
    assert result["triangles"] == 576 and result["embedded_images"] == 3
    assert result["dimensions_mm"] == [20, 20, 2] and not result["nonmanifold_edges"]
    assert all(Path(f).is_file() for f in result["files"])
