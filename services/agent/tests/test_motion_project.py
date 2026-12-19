"""Multi-section native After Effects projects and on-device reference analysis (T-REPLICA-*)."""

import json
import os
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest
from pydantic import ValidationError

from raven_agent import motion_project, reference_analysis
from raven_agent.config import Settings
from raven_agent.motion_import import ImportedComposition, ImportedLayer
from raven_agent.motion_project import (NativeProject, ProjectBuild, ProjectError, ProjectSpec, Section, compile_spec,
                                        load_draft, scene_config, stage_section)
from raven_agent.video_edit import Clip

from .conftest import make_client
from .test_agent_loop import ScriptedProvider

HEADLINE = {"kind": "text", "name": "Headline", "text": "Your idea isn't the problem", "font_size": 64,
            "color": "#222222", "position": [960, 540],
            "animators": [{"based_on": "words", "y_offset": 30, "start": 0, "end": 1, "out_start": 1.4, "out_end": 1.9}]}
LOGO = {"name": "Logo", "start": 0, "seconds": 1, "master": False, "layers": [
    {"kind": "ellipse", "name": "Disc", "size": [200, 200], "color": "#111111",
     "keys": [{"time": 0, "scale": 0, "ease": "ease_out"}, {"time": .5, "scale": 100, "ease": "snap"}]}]}
INTRO = {"name": "Intro", "start": 0, "seconds": 2, "background": "#FBFBFB", "layers": [
    HEADLINE, {"kind": "precomp", "name": "Logo nest", "section": "Logo", "start": .5}]}


def test_sections_validate_layers_timing_and_structure():
    assert Section.model_validate(INTRO).layers[0].animators[0].based_on == "words"
    bad = [
        ({**INTRO, "layers": [HEADLINE, HEADLINE]}, "unique"),
        ({**INTRO, "layers": [{**HEADLINE, "matte": "alpha"}]}, "matte layer listed directly after"),
        ({**INTRO, "layers": [{**HEADLINE, "parent": "Ghost"}]}, "Parent"),
        ({**INTRO, "layers": [{**HEADLINE, "keys": [{"time": 1, "x": 1}, {"time": .5, "x": 2}]}]}, "increasing"),
        ({**INTRO, "layers": [{**HEADLINE, "keys": [{"time": 3, "x": 1}]}]}, "beyond the section"),
        ({**INTRO, "layers": [{"kind": "text", "name": "T", "text": "x", "keys": [{"time": 0, "width": 3}]}]}, "rectangles"),
        ({**INTRO, "layers": [{"kind": "rectangle", "name": "R", "size": [2, 2], "keys": [{"time": 0, "trim_end": 3}]}]},
         "stroke"),
        ({**INTRO, "layers": [{**HEADLINE, "expressions": [{"property": "opacity", "code": "system.callSystem('x')"}]}]},
         "Expressions"),
    ]
    for data, message in bad:
        with pytest.raises(ValidationError, match=message):
            Section.model_validate(data)


def test_project_spec_checks_frames_nesting_and_duration():
    build = ProjectBuild(title="Juice Replica", seconds=2, fps=30)
    spec = ProjectSpec(build=build, sections=[Section.model_validate(LOGO), Section.model_validate(INTRO)])
    config = scene_config(spec, guide=None, audio=False)
    assert config["native_project"] and config["revision_inventory"]
    assert config["sections"][1]["layers"][0]["font_name"] == "SFProDisplay-Regular"
    with pytest.raises(ValidationError, match="whole frames"):
        ProjectSpec(build=build, sections=[Section.model_validate({**INTRO, "start": .01, "seconds": 1,
                                                                    "layers": [{**HEADLINE, "animators": []}]})])
    with pytest.raises(ValidationError, match="ends after"):
        ProjectSpec(build=build.model_copy(update={"seconds": 1}), sections=[Section.model_validate(INTRO)])
    with pytest.raises(ValidationError, match="another staged section"):
        ProjectSpec(build=build, sections=[Section.model_validate(INTRO)])
    loop = {**LOGO, "layers": [{"kind": "precomp", "name": "Back", "section": "Intro"}]}
    with pytest.raises(ValidationError, match="cycle"):
        ProjectSpec(build=build, sections=[Section.model_validate(loop), Section.model_validate(INTRO)])


def test_staged_sections_persist_per_chat_and_compile_with_dependencies(tmp_path):
    first = stage_section(tmp_path, "c_1", LOGO)
    assert first["replaced"] is False and first["staged"][0]["master"] is False
    again = stage_section(tmp_path, "c_1", {**LOGO, "seconds": 1.5})
    assert again["replaced"] and load_draft(tmp_path, "c_1")["Logo"]["seconds"] == 1.5
    stage_section(tmp_path, "c_1", INTRO)
    assert load_draft(tmp_path, "c_other") == {}
    spec = compile_spec(ProjectBuild(title="T", seconds=2, sections=["Intro"]), load_draft(tmp_path, "c_1"))
    assert {s.name for s in spec.sections} == {"Intro", "Logo"}  # nested section is pulled in
    with pytest.raises(ProjectError, match="Stage these sections first"):
        compile_spec(ProjectBuild(title="T", seconds=2, sections=["Outro"]), {})
    with pytest.raises(ProjectError):
        motion_project.draft_path(tmp_path, "../escape")


def test_beat_detection_finds_a_synthetic_click_tempo():
    sr = 11025
    signal = np.zeros(sr * 8, dtype=np.float32)
    rng = np.random.default_rng(3)
    for beat in np.arange(0.25, 8, 0.5):  # 120 BPM
        start = int(beat * sr)
        signal[start:start + 400] += rng.normal(0, .6, 400).astype(np.float32) * np.linspace(1, 0, 400)
    result = reference_analysis.beats_from_signal(signal, sr)
    assert result["bpm"] and abs(result["bpm"] - 120) < 3
    assert min(abs(o - .25) for o in result["onsets"]) < .03
    assert all(abs(b2 - b1 - .5) < .02 for b1, b2 in zip(result["beat_grid"], result["beat_grid"][1:4]))


def _synthetic_reference(path: Path) -> None:
    """Labeled synthetic fixture: 2 s cream card with a moving dark box, then 1 s orange card."""
    ffmpeg = shutil.which("ffmpeg")
    graph = ("color=c=0xF8F2EB:s=640x360:d=2:r=30[bg];color=c=0x111111:s=80x80:d=2:r=30[box];"
             "[bg][box]overlay=x='40+t*100':y=140:shortest=1[a];"
             "color=c=0xEB7B3D:s=640x360:d=1:r=30[b];[a][b]concat=n=2:v=1:a=0[v]")
    subprocess.run([ffmpeg, "-v", "error", "-f", "lavfi", "-i", "anullsrc", "-filter_complex", graph, "-map", "[v]",
                    "-r", "30", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-y", str(path)], check=True, timeout=60)


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="Requires FFmpeg")
def test_reference_analysis_segments_colors_motion_and_compares_locally(tmp_path):
    video = tmp_path / "synthetic reference.mp4"
    _synthetic_reference(video)
    result = reference_analysis.analyze(video, ocr=False)
    assert result["reference"]["fps"] == 30 and abs(result["reference"]["seconds"] - 3) < .1
    first, last = result["segments"][0], result["segments"][-1]
    def near(hex_value, expected):
        return all(abs(int(hex_value[i:i + 2], 16) - int(expected[i:i + 2], 16)) <= 6 for i in (1, 3, 5))

    assert near(first["background"], "#F8F2EB") and first["kind"] == "graphic"
    assert "moves +" in first["motion"] and first["foreground_colors"][0].startswith("#1")
    assert abs(last["start"] - 2) < .3 and near(last["background"], "#EB7B3D")
    assert "frames, audio and footage stayed" in result["media_policy"]
    rows = reference_analysis.compare_frames(video, video, [.5, 2.5])
    assert all(r["mean_abs_diff"] == 0 and r["content_box_iou"] in (1.0, None) for r in rows)


def _native_project(spec: ProjectSpec) -> NativeProject:
    layers = [ImportedLayer(layer_number=2, name="Headline", text="Your idea isn't the problem", text_editable=True,
                            key_times=None)]
    comps = [ImportedComposition(id=7, name="Intro", width=1920, height=1080, fps=30, seconds=2, layers=layers),
             ImportedComposition(id=9, name="Logo", width=1920, height=1080, fps=30, seconds=1, layers=[]),
             ImportedComposition(id=11, name=spec.build.title, width=1920, height=1080, fps=30, seconds=2, layers=[])]
    return NativeProject(title=spec.build.title, master=11, spec=spec.model_dump(mode="json"), compositions=comps)


def test_pc_mode_stages_builds_reads_and_retypes_a_native_project(tmp_path, monkeypatch):
    class Editor:
        def __init__(self, model):
            self.vision = None

        def run_editorial_template(self, path):
            pass

    built, revised = [], []

    def render(spec, folder, *, guide, launch):
        assert guide is not None and guide.name == "reference.mp4"
        assert isinstance(launch.__self__, Editor)
        built.append(spec)
        (folder / "project.aep").write_bytes(b"native project fixture")
        (folder / "render.mp4").write_bytes(b"native render fixture")
        return _native_project(spec)

    def revise(folder, composition, edit, rendered=None):
        revised.append((composition.id, rendered.id, edit.text_edits[0].text))
        (folder / "project.aep").write_bytes(b"retyped project fixture")
        (folder / "render.mp4").write_bytes(b"retyped render fixture")
        from raven_agent.motion_import import ProjectInventory
        project = _native_project(built[0])
        project.compositions[0].layers[0].text = edit.text_edits[0].text
        return ProjectInventory(compositions=project.compositions)

    analysis = {"status": "succeeded", "reference": {"width": 1920, "height": 1080, "seconds": 2, "fps": 30},
                "segments": [], "audio": {"audio": True}}
    calls = []
    monkeypatch.setattr("raven_agent.tasks.DesktopSession", Editor)
    footage = tmp_path / "Reference"
    footage.mkdir()
    (footage / "reference.mp4").write_bytes(b"x")
    stat = (footage / "reference.mp4").stat()
    clip = Clip("clip_01", "reference.mp4", 2, 1920, 1080, True, 0, stat.st_size, stat.st_mtime_ns)
    monkeypatch.setattr("raven_agent.app.video_edit.scan_folder", lambda _: (footage, [clip]))
    monkeypatch.setattr("raven_agent.motion_project.render_project", render)
    monkeypatch.setattr("raven_agent.motion_import.render_revision", revise)
    monkeypatch.setattr("raven_agent.reference_analysis.analyze", lambda path: calls.append(path) or analysis)
    model = ScriptedProvider([
        [("read_editing_skill", {"name": "reference-replica"})],
        [("motion_reference_analyze", {"clip": "clip_01"})],
        [("motion_reference_draft", {"clip": "clip_01", "title": "Juice Replica"})],
        [("motion_section", LOGO)],
        [("motion_section", INTRO)],
        [("motion_project_build", {"title": "Juice Replica", "seconds": 2, "reference_clip": "clip_01"})],
        "Built.",
        [("read_document", {"document_id": "__artifact__"})],
        [("edit_motion_graphic", {"artifact_id": "__artifact__", "version": 1, "composition": 7,
                                  "text_edits": [{"layer": 2, "text": "Your idea is the solution"}]})],
        "Retyped.",
    ])
    with make_client(Settings(data_dir=tmp_path / "data", desktop_control=True), model) as client:
        chat = client.post("/chats", json={}).json()["id"]
        assert client.post(f"/chats/{chat}/footage", json={"path": str(footage)}).is_success
        assert client.post(f"/chats/{chat}/messages", json={"text": "Replicate the reference natively",
                                                            "mode": "desktop"}).is_success
        tools = {tool.name for tool in model.requests[0].tools}
        assert {"motion_reference_analyze", "motion_reference_draft", "motion_reference_compare", "motion_section",
                "motion_project_build"} <= tools
        assert "reference-replica" in json.loads(model.requests[1].messages[-1].text)["guidance"]
        assert len(calls) == 1  # the draft reads the analysis from the on-device cache
        draft = json.loads(model.requests[3].messages[-1].text)
        assert draft["status"] == "succeeded" and draft["build_settings"]["reference_clip"] == "clip_01"
        assert draft["build_settings"]["reference_audio"] is True and draft["staged_sections"] == []
        result = json.loads(model.requests[-1].messages[-1].text)
        assert result["status"] == "succeeded" and result["master_composition"] == 11
        assert result["compositions"][0]["text_layers"][0]["layer"] == 2
        record = client.get(f"/documents/{result['artifact_id']}").json()
        assert record["origin"] == "native_project" and "section compositions" in record["preview"]["summary"]
        assert {s.name for s in built[0].sections} == {"Logo", "Intro"}

        first_pass = len(model.requests)
        for turn in model.turns:
            for _, args in turn if isinstance(turn, list) else []:
                for key in ("artifact_id", "document_id"):
                    if args.get(key) == "__artifact__":
                        args[key] = result["artifact_id"]
        assert client.post(f"/chats/{chat}/messages", json={"text": "Change the opening line", "mode": "desktop"}).is_success
        read = json.loads(model.requests[first_pass + 1].messages[-1].text)
        assert read["model"]["origin"] == "native_project" and read["model"]["sections"][0]["name"]
        out = json.loads(model.requests[-1].messages[-1].text)
        assert out["status"] == "succeeded" and out["version"] == 2, out
        assert revised == [(7, 11, "Your idea is the solution")]


@pytest.mark.skipif(os.environ.get("RAVEN_TEST_AFTER_EFFECTS") != "1", reason="Requires native After Effects and FFmpeg")
def test_native_multi_section_project_builds_reopens_and_retypes(tmp_path):
    from raven_agent.motion_graphics import MotionEdit
    from raven_agent.motion_import import ImportedMotion, render_revision

    spec = ProjectSpec(build=ProjectBuild(title="Raven Sections", width=640, height=360, fps=30, seconds=2),
                       sections=[Section.model_validate(LOGO), Section.model_validate({
                           **INTRO, "layers": [{**HEADLINE, "font_size": 28, "position": [320, 180]},
                                               {"kind": "precomp", "name": "Logo nest", "section": "Logo",
                                                "start": .5, "scale": 30}]})])
    folder = tmp_path / "build"
    folder.mkdir()
    project = motion_project.render_project(spec, folder)
    intro = next(c for c in project.compositions if c.name == "Intro")
    headline = next(layer for layer in intro.layers if layer.name == "Headline")
    assert headline.text_editable and headline.text == "Your idea isn't the problem"
    assert (folder / "render.mp4").stat().st_size > 1000
    again = tmp_path / "edit"
    again.mkdir()
    shutil.copyfile(folder / "project.aep", again / "source.aep")
    edit = MotionEdit(artifact_id="d_0123456789abcdef", version=1, composition=intro.id,
                      text_edits=[{"layer": headline.layer_number, "text": "Retyped by Raven"}])
    _, selected = ImportedMotion.revise(project, edit)
    master = next(c for c in project.compositions if c.id == project.master)
    inventory = render_revision(again, selected, edit, master)
    retyped = next(c for c in inventory.compositions if c.id == intro.id)
    assert any(layer.text == "Retyped by Raven" for layer in retyped.layers)


def test_reference_draft_turns_measurements_into_valid_editable_sections():
    """SYNTHETIC analysis shaped like the on-device analyzer output."""
    from raven_agent.reference_draft import draft_sections

    analysis = {"status": "succeeded", "reference": {"width": 1920, "height": 1080, "fps": 30, "seconds": 6},
                "segments": [
                    {"start": 0, "end": 2, "kind": "graphic", "background": "#FBFBFB", "content_box_start": [500, 500, 1400, 580],
                     "content_box_end": [500, 500, 1400, 580], "max_coverage": .02, "foreground_colors": ["#3C3C3C"]},
                    {"start": 2, "end": 2.5, "kind": "raster", "background": "#D0B4A5", "shot_backgrounds": ["#D0B4A5", "#E7A47A"],
                     "foreground_colors": ["#F1AF2C", "#CCC2F5"], "cuts": 2},
                    {"start": 2.5, "end": 3, "kind": "gradient_field", "background": "#EB6368",
                     "corner_colors": ["#EB6368", "#D186C1", "#EE850C", "#B41B0C"]},
                    {"start": 3, "end": 6, "kind": "graphic", "background": "#000000", "content_box_start": [860, 440, 1060, 640],
                     "content_box_end": [700, 440, 1220, 640], "max_coverage": .05, "foreground_colors": ["#111111"]},
                ],
                "on_screen_text": [
                    {"text": "Your idea isn't the problem", "first": .5, "last": 1.5, "box": [520, 505, 1402, 575],
                     "color": "#6B6B6B", "approx_font_size_px": 80},
                    {"text": "the problem", "first": 1.0, "last": 1.0, "box": [1041, 505, 1402, 575], "color": "#6B6B6B"},
                    {"text": "O Ask me to build", "first": .5, "last": 1.5, "box": [600, 300, 1300, 360], "color": "#222222",
                     "states": ["Ask", "Ask me to build"], "approx_font_size_px": 40},
                    {"text": "ooo", "first": .5, "last": 1.5, "box": [0, 0, 10, 10], "color": "#000000"},
                ]}
    sections, build = draft_sections(analysis)
    assert build == {"title": "Native replica", "seconds": 6}
    assert [s["name"] for s in sections] == ["S01 Your idea isnt the problem", "S02 raster", "S03 gradientfield", "S04 graphic"]
    intro = sections[0]["layers"]
    assert [l["text"] for l in intro] == ["Your idea isn't the problem", "Ask me to build"]
    assert intro[0]["animators"][0].get("mode", "reveal") == "reveal" and intro[1]["animators"][0]["mode"] == "typewriter"
    assert intro[0]["position"] == [961.0, 540.0] and intro[0]["font_size"] == 80
    raster = sections[1]["layers"]
    assert [l["name"] for l in raster] == ["Placeholder shot 1", "Placeholder shot 2", "Placeholder label"]
    assert all("PLACEHOLDER" in l["note"] for l in raster[:2])
    assert sections[2]["layers"][0]["gradient"]["start_color"] == "#EB6368"
    shape = sections[3]["layers"][0]
    assert shape["kind"] == "rectangle" and shape["keys"][-1]["width"] == 520
    for section in sections:
        Section.model_validate(section)


def test_after_effects_interruption_during_build_is_a_retryable_tool_error(tmp_path, monkeypatch):
    """A DesktopError from the build (AE busy or unfocused) used to fail the whole task with a 500 (live run, 2026-12-08)."""
    from raven_agent.desktop import DesktopError

    class Editor:
        def __init__(self, model):
            self.vision = None

        def run_editorial_template(self, path):
            pass

    attempts = []

    def render(spec, folder, *, guide, launch):
        attempts.append(spec)
        if len(attempts) == 1:
            raise DesktopError("Windows kept the current foreground app. Bring After Effects to the foreground and retry.")
        (folder / "project.aep").write_bytes(b"native project fixture")
        (folder / "render.mp4").write_bytes(b"native render fixture")
        return _native_project(spec)

    monkeypatch.setattr("raven_agent.tasks.DesktopSession", Editor)
    monkeypatch.setattr("raven_agent.motion_project.render_project", render)
    model = ScriptedProvider([
        [("motion_section", LOGO)],
        [("motion_section", INTRO)],
        [("motion_project_build", {"title": "Retry", "seconds": 2})],
        [("motion_project_build", {"title": "Retry", "seconds": 2})],
        "Built.",
    ])
    with make_client(Settings(data_dir=tmp_path / "data", desktop_control=True), model) as client:
        chat = client.post("/chats", json={}).json()["id"]
        response = client.post(f"/chats/{chat}/messages", json={"text": "Build it", "mode": "desktop"})
        assert response.is_success, response.text
        failed = json.loads(model.requests[3].messages[-1].text)
        assert failed["status"] == "failed" and failed["error"]["code"] == "native_edit_interrupted"
        assert "foreground" in failed["error"]["message"]
        assert json.loads(model.requests[4].messages[-1].text)["status"] == "succeeded"
        assert len(attempts) == 2
