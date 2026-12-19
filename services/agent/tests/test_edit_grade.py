"""Colour measurement and native grading: per-shot balance, a global look, and before/after checks on the device.

All footage here is SYNTHETIC and labeled as such: flat, low-contrast luma ramps standing in for log footage.
"""

import json
import os
import subprocess

import numpy as np
import pytest
from pydantic import ValidationError

from raven_agent import edit_brief
from raven_agent.config import Settings
from raven_agent.desktop import DesktopSession
from raven_agent.editorial import (EditorialPlan, color_observation, color_stats, compile_edit, grade_report,
                                   render_editorial, suggest_correction)
from raven_agent.video_edit import _run, scan_folder

from .conftest import make_client
from .test_agent_loop import ScriptedProvider
from .test_edit_instructions import clips, cut


def _flat_clip(path, seconds=4, second_colour=None):
    """SYNTHETIC: a washed-out horizontal ramp (luma 64-192) with a slight warm tint, like ungraded log footage."""
    ramp = "format=yuv444p,geq=lum='64+X*128/W':cb=124:cr=136"
    base = ["-f", "lavfi", "-i", f"color=c=gray:s=320x180:r=30:d={seconds}"]
    if second_colour:
        inputs = [*base, "-f", "lavfi", "-i", f"color=c={second_colour}:s=320x180:r=30:d={seconds / 2}"]
        graph = (f"[0]{ramp},trim=duration={seconds / 2},setpts=PTS-STARTPTS,format=yuv420p[a];"
                 "[1]format=yuv420p[b];[a][b]concat=n=2:v=1:a=0[v]")
    else:
        inputs, graph = base, f"[0]{ramp},format=yuv420p[v]"
    _run("ffmpeg", ["-v", "error", *inputs, "-filter_complex", graph, "-map", "[v]", "-t", str(seconds),
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", str(path)], timeout=120)


def test_flat_footage_gets_a_stretching_suggestion():
    ramp = np.tile(np.linspace(64, 192, 320, dtype=np.uint8)[None, :, None], (1, 180, 1, 3))[None]
    stats = color_stats(ramp)
    assert stats["black"] == pytest.approx(.255, abs=.01) and stats["white"] == pytest.approx(.75, abs=.01)
    assert stats["saturation"] == 0 and stats["clipped"] == 0
    s = suggest_correction(stats)
    assert s["black"] == pytest.approx(.194, abs=.01) and s["white"] == pytest.approx(.76, abs=.01)
    assert .8 <= s["gamma"] <= 1.3 and s["saturation"] == 25  # leaves headroom instead of a full stretch
    blown = suggest_correction({**stats, "clipped": .2})
    assert blown["white"] == 1.0  # never pull the white point under clipped sky


def test_grade_plan_validation_and_brief_words():
    with pytest.raises(ValidationError):
        EditorialPlan(title="x", cuts=[cut("clip_01", 0, 3, correct={"black": .5})])
    with pytest.raises(ValidationError):
        EditorialPlan(title="x", cuts=[cut("clip_01", 0, 3)], look={"warmth": 2})
    edit = compile_edit(EditorialPlan(title="x", fps=30, look={"contrast": 15, "vignette": 25},
                                      cuts=[cut("clip_01", 0, 30, correct={"black": .1, "gamma": 1.1}),
                                            cut("clip_02", 0, 30, correct={})]), clips())
    assert edit.layers[0]["correct"] == {"black": .1, "white": 1, "gamma": 1.1, "saturation": 0}
    assert "correct" not in edit.layers[1]  # an all-default correction is not applied
    assert edit.look == {"contrast": 15, "saturation": 0, "warmth": 0, "vignette": 25}
    brief = edit_brief.parse("Colour grade it warm with a vignette, then take a look at the ending.")
    assert {"color grade", "vignette"} <= set(brief.effects)
    assert "color grade" not in edit_brief.parse("Take a look at the ending.").effects


def test_color_observation_splits_shots_and_measures_them(tmp_path):
    folder = tmp_path / "synthetic footage"
    folder.mkdir()
    _flat_clip(folder / "a-flat.mp4", seconds=4, second_colour="white")
    root, found = scan_folder(str(folder))
    result = color_observation(root, found[0], 0, 4)
    assert result["media_policy"].startswith("measured on this device")
    first, second = result["shots"]
    assert first["start"] == 0 and 1.5 <= first["end"] <= 2.5 and second["end"] == 4
    assert first["black"] < .3 and first["white"] < .8 and second["clipped"] > .9
    assert second["suggested_correct"]["white"] == 1.0


def test_grade_runs_through_the_pc_task_path(tmp_path, monkeypatch):
    class AttachedEditor:
        def __init__(self, model):
            self.vision = object()

        def run_editorial_template(self, path):
            pass

    footage = tmp_path / "Synthetic Footage"
    footage.mkdir()
    rendered = []
    monkeypatch.setattr("raven_agent.tasks.DesktopSession", AttachedEditor)
    monkeypatch.setattr("raven_agent.app.video_edit.scan_folder", lambda _: (footage, clips()))
    monkeypatch.setattr("raven_agent.editorial.color_observation",
                        lambda root, clip, start, seconds, observer=None: {"status": "succeeded", "shots": [{"start": start}]})
    monkeypatch.setattr("raven_agent.editorial.render_editorial",
                        lambda root, c, edit, folder, *, launch: rendered.append(edit) or
                        [(folder / n).write_bytes(b"fixture") for n in ("project.aep", "render.mp4")])
    monkeypatch.setattr("raven_agent.editorial.grade_report", lambda root, c, edit, render: [{"shot": 1, "ok": True}])
    plan = {"title": "Graded", "fps": 30, "look": {"contrast": 18, "warmth": .3, "vignette": 25},
            "cuts": [cut("clip_01", 0, 60, correct={"black": .1, "white": .9, "gamma": 1.1, "saturation": 20})]}
    model = ScriptedProvider([[("desktop_ae_color", {"clip": "clip_01", "start": 0, "seconds": 30})],
                              [("desktop_ae_assemble", plan)], "Graded."])
    with make_client(Settings(data_dir=tmp_path, desktop_control=True, desktop_vision_model="local"), model) as client:
        chat = client.post("/chats", json={}).json()["id"]
        assert client.post(f"/chats/{chat}/footage", json={"path": str(footage)}).is_success
        assert client.post(f"/chats/{chat}/messages", json={"text": "Colour grade this with a vignette",
                                                            "mode": "desktop"}).is_success
        assert "desktop_ae_color" in {tool.name for tool in model.requests[0].tools}
        assert json.loads(model.requests[1].messages[-1].text)["shots"] == [{"start": 0}]
        result = json.loads(model.requests[2].messages[-1].text)
        assert result["status"] == "succeeded", result
        assert result["grade"]["look"]["vignette"] == 25 and result["grade"]["corrections"][0]["cut"] == 1
        assert result["grade_check"] == [{"shot": 1, "ok": True}] and result["requested_treatments_missing"] == []


def _decode(path, frames):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                         capture_output=True, check=True).stdout
    return np.frombuffer(raw, dtype=np.uint8).reshape(frames, 180, 320, 3).astype(np.float32) / 255


@pytest.mark.skipif(os.environ.get("RAVEN_TEST_AFTER_EFFECTS") != "1", reason="Requires native After Effects")
def test_native_balance_levels_follow_the_levels_formula(tmp_path):
    folder, project = tmp_path / "synthetic footage", tmp_path / "render"
    folder.mkdir()
    project.mkdir()
    _flat_clip(folder / "a-flat.mp4", seconds=2)
    root, found = scan_folder(str(folder))
    b, w, g = .25, .75, 1.3
    plan = EditorialPlan(title="Synthetic Balance", fps=30, title_card=False,
                         cuts=[cut("clip_01", 0, 30, correct={"black": b, "white": w, "gamma": g})])
    edit = compile_edit(plan, found)
    render_editorial(root, found, edit, project, launch=DesktopSession().run_editorial_template)
    assert (project / "verified.aep").is_file()  # effect values were re-read after reopening
    source, graded = _decode(folder / "a-flat.mp4", 60)[15], _decode(project / "render.mp4", 30)[15]
    row = 90
    for x in (40, 120, 160, 200, 280):
        v = source[row, x, 1]
        expected = min(1, max(0, (v - b) / (w - b))) ** (1 / g)
        assert abs(graded[row, x, 1] - expected) < .04, (x, v, graded[row, x, 1], expected)


@pytest.mark.skipif(os.environ.get("RAVEN_TEST_AFTER_EFFECTS") != "1", reason="Requires native After Effects")
def test_native_look_adds_contrast_warmth_saturation_and_vignette(tmp_path):
    folder, project = tmp_path / "synthetic footage", tmp_path / "render"
    folder.mkdir()
    project.mkdir()
    _flat_clip(folder / "a-flat.mp4", seconds=2)
    root, found = scan_folder(str(folder))
    plan = EditorialPlan(title="Synthetic Look", fps=30, title_card=False,
                         look={"contrast": 40, "saturation": 40, "warmth": .8, "vignette": 60},
                         cuts=[cut("clip_01", 0, 30)])
    edit = compile_edit(plan, found)
    render_editorial(root, found, edit, project, launch=DesktopSession().run_editorial_template)
    assert (project / "verified.aep").is_file()
    report = grade_report(root, found, edit, project / "render.mp4")[0]
    before, after = report["source"], report["graded"]
    assert after["white"] - after["black"] > (before["white"] - before["black"]) + .02  # contrast widened (vignette pulls white down)
    assert after["warmth"] > before["warmth"] + .03 and after["saturation"] > before["saturation"]
    frame = _decode(project / "render.mp4", 30)[15]
    centre = frame[80:100, 300:320].mean()
    corner = frame[0:15, 300:320].mean()  # same input brightness (bright end of the ramp), top-right corner
    assert corner < centre - .1, (corner, centre)  # the vignette darkens the corners


def test_requested_length_is_parsed_and_enforced():
    brief = edit_brief.parse("Edit it into a 30-second cinematic piece, cut on motion.")
    assert brief.seconds == 30 and "about 30 s" in brief.describe()
    assert edit_brief.parse("Trim clip 1 from 0:30 to 0:45 seconds").seconds is None
    assert edit_brief.parse("make a 2-minute recap").seconds == 120
    plan = EditorialPlan(title="x", fps=30, cuts=[cut("clip_01", 0, 30), cut("clip_02", 0, 30)])
    with pytest.raises(ValueError, match="multiply seconds by 30"):
        edit_brief.check(plan, brief, (30, 1))
    short = EditorialPlan(title="x", fps=30, cuts=[cut("clip_01", 0, 300), cut("clip_02", 0, 330)])
    with pytest.raises(ValueError, match="Add about 270 frames"):
        edit_brief.check(short, brief, (30, 1))
    long = EditorialPlan(title="x", fps=30, cuts=[cut("clip_01", 0, 450), cut("clip_02", 0, 450)])
    assert "about 30 s long" in edit_brief.check(long, brief, (30, 1))


def test_failed_assembly_is_never_reported_as_an_edit(tmp_path, monkeypatch):
    class AttachedEditor:
        def __init__(self, model):
            self.vision = object()

        def run_editorial_template(self, path):
            pass

    footage = tmp_path / "Synthetic Footage"
    footage.mkdir()
    monkeypatch.setattr("raven_agent.tasks.DesktopSession", AttachedEditor)
    monkeypatch.setattr("raven_agent.app.video_edit.scan_folder", lambda _: (footage, clips()))

    def interrupted(*a, **k):
        from raven_agent.desktop import DesktopError
        raise DesktopError("Windows kept the current foreground app.")

    monkeypatch.setattr("raven_agent.editorial.render_editorial", interrupted)
    plan = {"title": "x", "fps": 30, "cuts": [cut("clip_01", 0, 60)]}
    model = ScriptedProvider([[("desktop_ae_assemble", plan)], "The edit has been assembled in After Effects."])
    with make_client(Settings(data_dir=tmp_path, desktop_control=True, desktop_vision_model="local"), model) as client:
        chat = client.post("/chats", json={}).json()["id"]
        assert client.post(f"/chats/{chat}/footage", json={"path": str(footage)}).is_success
        reply = client.post(f"/chats/{chat}/messages", json={"text": "Cut this", "mode": "desktop"}).json()
    assert reply["text"].startswith("No edit was made") and "foreground" in reply["text"]


def _scene(colour, seconds):
    return ["-f", "lavfi", "-i", f"color=c={colour}:s=320x180:r=30:d={seconds}"]


def test_overview_covers_the_whole_clip_and_names_scene_cues(tmp_path):
    """SYNTHETIC: 45 alternating scenes. The overview merges to the shot limit but still spans start to end,
    and the cues separate a red scene from a green field and a bright sky."""
    import numpy as np

    from raven_agent.editorial import SHOT_LIMIT, content_cues

    red = np.zeros((1, 90, 160, 3), np.uint8); red[..., 0] = 200; red[..., 1:] = 40
    field = np.zeros((1, 90, 160, 3), np.uint8); field[..., 1] = 160; field[..., 0] = 60; field[..., 2] = 50
    sky = np.full((1, 90, 160, 3), 235, np.uint8)
    slate = np.full((1, 90, 160, 3), 128, np.uint8)
    assert content_cues(red)["red"] > .9 and content_cues(red)["dominant_hue"] == "red"
    assert content_cues(field)["green"] > .9 and content_cues(field)["red"] == 0
    assert content_cues(sky)["sky"] > .9 and content_cues(slate)["uniform"]

    folder = tmp_path / "synthetic footage"
    folder.mkdir()
    colours = ["red", "green", "blue", "white", "black"]
    inputs, labels = [], []
    for k in range(45):
        inputs += _scene(colours[k % 5], 4)
        labels.append(f"[{k}]")
    _run("ffmpeg", ["-v", "error", *inputs, "-filter_complex", "".join(labels) + f"concat=n=45:v=1:a=0[v]",
                    "-map", "[v]", "-c:v", "libx264", "-g", "30", "-pix_fmt", "yuv420p", str(folder / "a.mp4")],
         timeout=300)
    root, found = scan_folder(str(folder))
    result = color_observation(root, found[0], 0, 180, observer=None)
    shots = result["shots"]
    assert len(shots) <= SHOT_LIMIT and shots[0]["start"] == 0 and shots[-1]["end"] == 180
    assert "scenes" in result["pass"] and result["described_on_device"] == 0
    assert any(s["cues"]["red"] > .5 for s in shots) and any(s["cues"]["green"] > .5 for s in shots)


def test_local_descriptions_are_attached_per_shot(tmp_path):
    class Observer:
        def review_frames(self, images, stamps):
            assert all(im.size == (448, 252) for im in images)  # pictures stay on this device
            return [{"timecode": t, "description": f"scene at {t}"} for t in stamps]

    folder = tmp_path / "synthetic footage"
    folder.mkdir()
    _flat_clip(folder / "a-flat.mp4", seconds=4, second_colour="white")
    root, found = scan_folder(str(folder))
    result = color_observation(root, found[0], 0, 4, observer=Observer())
    assert result["described_on_device"] == 2
    assert [s["looks_like"] for s in result["shots"]] == ["scene at 1.0", "scene at 3.0"]
    assert [s["described_at"] for s in result["shots"]] == [1.0, 3.0]


def test_scene_times_typed_as_frames_are_caught():
    from raven_agent.agent import _scene_seconds_as_frames

    marks = {"clip_01": {1207.0, 1594.0, 574.0}}
    wrong = EditorialPlan(title="x", fps=30, cuts=[cut("clip_01", 1207, 1594)])
    assert "1207 s is frame 36210" in _scene_seconds_as_frames(wrong, marks)
    right = EditorialPlan(title="x", fps=30, cuts=[cut("clip_01", 36210, 36600)])
    assert _scene_seconds_as_frames(right, marks) == ""
    assert _scene_seconds_as_frames(EditorialPlan(title="x", cuts=[cut("clip_01", 1207, 1220)]), marks) == ""


def test_cuts_avoid_take_edges_and_slates():
    from raven_agent.agent import _take_edges

    scenes = {"clip_01": [{"start": 1168, "end": 1207, "looks_like": "A hand holds a film clapperboard"},
                          {"start": 1207, "end": 1366, "described_at": 1286.5, "looks_like": "arms raised"}]}
    into_slate = EditorialPlan(title="x", fps=30, cuts=[cut("clip_01", 36150, 36450)])  # 1205-1215 s
    assert "described as a slate" in _take_edges(into_slate, scenes)
    on_edge = EditorialPlan(title="x", fps=30, cuts=[cut("clip_01", 36240, 36540)])  # 1208-1218 s
    message = _take_edges(on_edge, scenes)
    assert "start 38445, end 38745" in message  # 10 s centred on the described frame at 1286.5 s
    inside = EditorialPlan(title="x", fps=30, cuts=[cut("clip_01", 38445, 38745)])
    assert _take_edges(inside, scenes) == ""
