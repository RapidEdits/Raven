"""Professional finishing through After Effects expressions: shake, flash, beat pulse, pop text and motion blur.

All footage here is SYNTHETIC and labeled as such (see test_edit_instructions.py): solid clips with a white bar
moving 100 px per source second, and a generated 120 BPM click track standing in for music.
"""

import json
import math
import os
import re
import subprocess

import numpy as np
import pytest
from pydantic import ValidationError

from raven_agent import edit_brief
from raven_agent.config import Settings
from raven_agent.desktop import DesktopSession
from raven_agent.editorial import EditorialPlan, compile_edit, pulse_beats, render_editorial
from raven_agent.video_edit import VideoError, scan_folder

from .conftest import make_client
from .test_agent_loop import ScriptedProvider
from .test_edit_instructions import _bar_x, _synthetic_clip, clips, cut


def finishing_plan(**extra):
    return EditorialPlan(title="Finishing", fps=30, music={"clip": "clip_03"}, beat_pulse=6, motion_blur=True,
                         overlays=[{"text": "GG", "start": 10, "end": 40, "style": "pop"}],
                         cuts=[cut("clip_01", 0, 90, speed=[{"start": 30, "end": 60, "rate": .5}],
                                   impacts=[{"frame": 50, "shake": 20}]),
                               cut("clip_02", 0, 60, "whip", impacts=[{"frame": 20, "shake": 0, "flash": True}])],
                         **extra)


def test_named_treatments_compile_to_verified_expressions_and_one_controls_layer():
    edit = compile_edit(finishing_plan(), clips(), [0, 15, 30, 45, 60, 75, 90, 105, 120, 135])
    first, second = edit.layers
    # The hit at source 50 sits inside the half-speed ramp (source 30-60 -> output 30-90): output 30 + 2 * 20 = 70.
    assert first["impacts"] == [{"frame": 70, "frames": 12, "shake": 20.0}]
    assert set(first["expressions"]) == {"position", "scale"} and set(second["expressions"]) == {"scale"}
    assert "var hits = [[70, 12, 20.0]];" in first["expressions"]["position"]
    assert edit.flashes[0]["frame"] == 120 + 20 and edit.flashes[0]["frames"] == 12
    assert edit.controls == [{"name": "Shake amount %", "value": 100}, {"name": "Beat pulse %", "value": 6.0},
                             {"name": "Flash %", "value": 85}]
    assert [e["purpose"] for e in edit.expressions] == ["camera shake", "shake cover and beat pulse", "beat pulse",
                                                        "pop-in", "impact flash"]
    assert edit.motion_blur and first["motion_blur"] and second["motion_blur"]  # shake, and the whip into shot 2
    probes = {(p["layer"], p["property"], p["frame"]): p for p in edit.probes}
    assert probes[("picture 1 clip_01", "position", 70)]["offset"] == [20.0, round(14 * math.sin(1.3), 6)]
    assert probes[("picture 1 clip_01", "position", 82)]["offset"] == [0, 0]
    assert probes[("picture 1 clip_01", "scale", 0)]["ratio"] == 1.06
    assert probes[("Impact flash 1", "opacity", 140)]["value"] == 85
    assert probes[("Text 1", "scale", 10)]["value"] == [0, 0]
    # Raven writes every expression; each passes the same safety rule as model-authored project expressions.
    code = [*first["expressions"].values(), *second["expressions"].values(), edit.flashes[0]["expression"],
            edit.overlays[0]["expression"]]
    for text in code:
        assert not re.search(r"\b(?:system|callSystem|File|Folder|eval|Socket|app\.)", text)
        assert " ? " not in text  # no chained ternaries in anything After Effects evaluates


def test_finishing_rejects_impossible_requests():
    with pytest.raises(ValidationError, match="impact frame"):
        EditorialPlan(title="x", fps=30, cuts=[cut("clip_01", 0, 30, impacts=[{"frame": 40}])])
    with pytest.raises(ValidationError, match="beat pulse"):
        EditorialPlan(title="x", fps=30, beat_pulse=4, cuts=[cut("clip_01", 0, 30)])
    with pytest.raises(ValidationError, match="impacts"):
        EditorialPlan(title="x", cuts=[cut("clip_01", 0, 3, impacts=[{"frame": 1}])])
    with pytest.raises(VideoError, match="last frame"):
        compile_edit(EditorialPlan(title="x", fps=30, cuts=[cut("clip_01", 0, 30, impacts=[{"frame": 29}])]), clips())
    with pytest.raises(VideoError, match="detected beats"):
        compile_edit(EditorialPlan(title="x", fps=30, beat_pulse=4, music={"clip": "clip_03"},
                                   cuts=[cut("clip_01", 0, 30)]), clips())


def test_brief_reads_finishing_words():
    brief = edit_brief.parse("Add camera shake and a flash on the headshot, pulse to the beat, pop the text in, "
                             "motion blur on the whips. Not a flashback.")
    assert {"shake", "flash", "beat pulse", "pop text", "motion blur", "whip"} <= set(brief.effects)


def test_finishing_runs_through_the_pc_task_path(tmp_path, monkeypatch):
    class AttachedEditor:
        def __init__(self, model):
            self.vision = object()

        def run_editorial_template(self, path):
            pass

    rendered = []
    footage = tmp_path / "Synthetic Footage"
    footage.mkdir()
    monkeypatch.setattr("raven_agent.tasks.DesktopSession", AttachedEditor)
    monkeypatch.setattr("raven_agent.app.video_edit.scan_folder", lambda _: (footage, clips()))
    monkeypatch.setattr("raven_agent.editorial.render_editorial",
                        lambda root, c, edit, folder, *, launch: rendered.append(edit) or
                        [(folder / n).write_bytes(b"fixture") for n in ("project.aep", "render.mp4")])
    monkeypatch.setattr("raven_agent.editorial.pulse_beats", lambda plan, c, root: [0, 15, 30, 45, 60, 75, 90])
    plan = finishing_plan().model_dump(mode="json", exclude_defaults=True)
    plan["fps"] = 30
    model = ScriptedProvider([[("desktop_ae_assemble", plan)], "Finished."])
    with make_client(Settings(data_dir=tmp_path, desktop_control=True, desktop_vision_model="local"), model) as client:
        chat = client.post("/chats", json={}).json()["id"]
        assert client.post(f"/chats/{chat}/footage", json={"path": str(footage)}).is_success
        text = "Cut my rounds like a pro: shake and flash on the hits, pulse to the beat, pop the GG text, motion blur."
        assert client.post(f"/chats/{chat}/messages", json={"text": text, "mode": "desktop"}).is_success
        assert any("never write expression code" in tool.description for tool in model.requests[0].tools)
        result = json.loads(model.requests[1].messages[-1].text)
        assert result["status"] == "succeeded", result
        assert result["requested_treatments_missing"] == []
        assert [c["name"] for c in result["edit_controls"]] == ["Shake amount %", "Beat pulse %", "Flash %"]
        assert result["motion_blur"] is True and result["expressions_verified"] == len(rendered[0].probes) >= 5


def test_seconds_given_as_frames_get_a_unit_hint():
    from raven_agent.agent import _seconds_hint

    seconds = {"fps": 30, "cuts": [{"start": 0, "end": 4}, {"start": 1, "end": 5}]}
    assert "0:04 is frame 120" in _seconds_hint(seconds, clips())
    assert _seconds_hint({"fps": 30, "cuts": [{"start": 0, "end": 120}]}, clips()) == ""


def _pulse(beats, frame, percent, length=6):
    hit = [max(0.0, 1 - (frame - b) / length) ** 2 for b in beats if 0 <= frame - b < length]
    return 1 + percent / 100 * max(hit, default=0)


@pytest.mark.skipif(os.environ.get("RAVEN_TEST_AFTER_EFFECTS") != "1", reason="Requires native After Effects")
def test_native_expressions_shake_flash_pulse_and_pop_render_as_computed(tmp_path):
    folder, project = tmp_path / "synthetic footage", tmp_path / "render"
    folder.mkdir()
    project.mkdir()
    _synthetic_clip(folder / "a-round.mp4", "navy", 4)
    _synthetic_clip(folder / "b-round.mp4", "maroon", 4)
    _synthetic_clip(folder / "c-music.mp4", "black", 8, bpm=120)
    root, found = scan_folder(str(folder))
    plan = EditorialPlan(title="Synthetic Finishing", fps=30, title_card=False, music={"clip": "clip_03"},
                         beat_pulse=10, overlays=[{"text": "GG", "start": 20, "end": 60, "place": "top",
                                                   "style": "pop"}],
                         cuts=[cut("clip_01", 0, 60, impacts=[{"frame": 37, "shake": 20}]),
                               cut("clip_02", 0, 60, impacts=[{"frame": 20, "shake": 0, "flash": True,
                                                                "frames": 10}])])
    beats = pulse_beats(plan, found, root)
    edit = compile_edit(plan, found, beats)
    render_editorial(root, found, edit, project, launch=DesktopSession().run_editorial_template)
    assert (project / "verified.aep").is_file()  # the reopened project passed every expression probe
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(project / "render.mp4"), "-f", "rawvideo", "-pix_fmt",
                          "rgb24", "-"], capture_output=True, check=True).stdout
    frames = np.frombuffer(raw, dtype=np.uint8).reshape(-1, 180, 320, 3)
    assert len(frames) == 120

    def expected(frame, source_frame):
        scale, dx = _pulse(beats, frame, 10), 0.0
        d = frame - 37
        if 0 <= d < 12:
            e = (1 - d / 12) ** 2
            scale *= 1 + 2 / 180 * 20 * e
            dx = 20 * e * math.cos(2.1 * d)
        return 160 + (source_frame * 100 / 30 - 160) * scale + dx

    # Shot 1 plays 1:1. The shake starts on the hit frame with a full 20 px jolt and settles by frame 49.
    for frame in (36, 37, 39, 49):
        assert abs(_bar_x(frames[frame]) - expected(frame, frame)) <= 4, (frame, _bar_x(frames[frame]))
    # The flash on shot 2's hit (output 80) fades out within ten frames.
    assert frames[80].mean() > 200 and frames[91].mean() < 120
    # The beat pulse scales shot 2 on a detected beat away from the flash.
    beat = next(b for b in beats if 95 <= b < 115)
    assert abs(_bar_x(frames[beat]) - expected(beat, beat - 60)) <= 4, (beat, _bar_x(frames[beat]))

    def text_width(frame):
        text = frames[frame][12:45].min(axis=2) > 150
        bar = int(_bar_x(frames[frame]))
        text[:, max(0, bar - 8):bar + 10] = False
        columns = np.flatnonzero(text.any(axis=0))
        return columns[-1] - columns[0] if len(columns) else 0

    # Pop text overshoots (about 117% at frame 25) before settling near 100% (frame 45).
    assert text_width(25) > text_width(45) * 1.08 > 0
