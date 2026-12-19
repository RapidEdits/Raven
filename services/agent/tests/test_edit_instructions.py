"""Instruction-driven editing: the user's own words become a frame-accurate native After Effects edit.

All footage here is SYNTHETIC and labeled as such: solid colour clips with a moving white bar whose position encodes
source time, and generated click tracks standing in for music.
"""

import json
import os
from pathlib import Path

import numpy as np
import pytest

from raven_agent import edit_brief
from raven_agent.config import Settings
from raven_agent.desktop import DesktopSession
from raven_agent.editorial import EditorialPlan, beat_sync, compile_edit, render_editorial
from raven_agent.video_edit import Clip, VideoError, _run, scan_folder

from .conftest import make_client
from .test_agent_loop import ScriptedProvider

INSTRUCTION = ('Start with clip 1 from 0:02 to 0:05, slow-mo on the clutch, zoom on the headshot, dip to black '
               'between rounds, then clip 2. Title "Round Two". Sync it to the beat.')


def cut(clip, start, end, transition="cut", **options):
    return dict(clip=clip, start=start, end=end, transition=transition, reason="Synthetic cue", **options)


def clips(seconds=10, audio=True):
    return [Clip(f"clip_{i:02}", f"synthetic-{i}.mov", seconds, 320, 180, audio, 0, 1, 1) for i in (1, 2, 3)]


def test_instruction_parsing_reads_user_timestamps_order_title_and_treatments():
    brief = edit_brief.parse(INSTRUCTION, {"clip_01", "clip_02"})
    assert brief.ranges == [("clip_01", 2.0, 5.0)]
    assert brief.first == "clip_01" and brief.title == "Round Two"
    assert {"slow-mo", "zoom", "dip to black", "beat sync", "title"} <= set(brief.effects)
    assert "exactly that source range" in brief.describe()
    # Decimal timestamps survive sentence splitting.
    assert edit_brief.parse("End with clip 2 from 0:06 to 0:07.5. Then stop.", {"clip_02"}).ranges == [("clip_02", 6.0, 7.5)]
    # A clip the user did not attach is never invented.
    assert edit_brief.parse("open with clip 7", {"clip_01"}).first is None


def test_plan_must_keep_the_users_range_order_and_title():
    brief = edit_brief.parse(INSTRUCTION, {"clip_01", "clip_02"})
    picked = EditorialPlan(title="Model pick", fps=30, cuts=[cut("clip_01", 30, 150), cut("clip_02", 0, 60, "dip")])
    with pytest.raises(ValueError, match="from 2 s to 5 s"):
        edit_brief.check(picked, brief, (30, 1))
    untitled = EditorialPlan(title="Model pick", fps=30, cuts=[cut("clip_01", 60, 150, locked=True),
                                                                cut("clip_02", 0, 60, "dip")])
    with pytest.raises(ValueError, match="Round Two"):
        edit_brief.check(untitled, brief, (30, 1))
    honored = edit_brief.check(untitled.model_copy(update={"title_card": True, "title_text": "Round Two"}), brief, (30, 1))
    assert honored == ["clip_01 2-5 s", "starts with clip_01", "opening title text"]


def test_speed_ramp_compiles_to_time_remap_and_retimed_shots_avoid_handle_transitions():
    plan = EditorialPlan(title="Clutch", fps=30, cuts=[
        cut("clip_01", 60, 150, speed=[{"start": 90, "end": 120, "rate": .25}]),
        cut("clip_02", 0, 60, "dissolve"),
    ])
    edit = compile_edit(plan, clips())
    ramp, after = edit.layers
    # 30 frames at 1x, 30 source frames at quarter speed = 120 output frames, then 30 at 1x.
    assert ramp["remap"] == [[0, 60], [30, 90], [150, 120], [180, 150]]
    assert ramp["out"] == after["in"] == 180 and edit.frames == 240
    assert ramp["speeds"] == [{"source_start": 90, "source_end": 120, "rate": .25}]
    assert edit.joins[0]["applied"] == "dip" and "retimed" in edit.joins[0]["fallback"]
    with pytest.raises(ValueError, match="either a constant retime"):
        EditorialPlan(title="Both", fps=30, cuts=[cut("clip_01", 0, 60, frames=30, speed=[{"start": 0, "end": 30, "rate": 2}])])
    with pytest.raises(ValueError, match="Set fps"):
        EditorialPlan(title="Legacy", cuts=[cut("clip_01", 0, 4, speed=[{"start": 1, "end": 2, "rate": .5}])])


def test_point_of_interest_zoom_is_eased_clamped_and_kept_clear_of_transitions():
    plan = EditorialPlan(title="Headshot", fps=30, cuts=[
        cut("clip_01", 0, 90, zoom={"frame": 45, "x": 1.0, "y": 0.0, "scale": 2, "hold_frames": 10, "ease_frames": 6}),
    ])
    row = compile_edit(plan, clips()).layers[0]
    assert row["zoom"]["frames"] == [39, 45, 55, 61]
    scale = [(k["frame"], k["value"]) for k in row["keys"]["scale"]]
    assert scale == [(39, 100.0), (45, 200.0), (55, 200.0), (61, 100.0)]
    position = row["keys"]["position"]
    # Top-right corner of interest: pushed toward it but clamped so the frame stays covered at 2x.
    assert position[1]["value"] == [0.0, 180.0] and position[0]["value"] == [160, 90]
    assert position[0]["out"] and position[1]["in"] and not position[1]["out"]
    with pytest.raises(VideoError, match="overlaps a transition"):
        compile_edit(EditorialPlan(title="Clash", fps=30, cuts=[
            cut("clip_01", 0, 60), cut("clip_02", 0, 60, "whip", zoom={"frame": 2, "x": .5, "y": .5}),
        ]), clips())


def test_music_bed_overlays_title_and_source_level():
    plan = EditorialPlan(title="Night Raid", fps=30, title_card=True, title_text="Round Two", source_audio_db=-12,
                         music={"clip": "clip_03", "start": 1.5, "gain_db": -4},
                         overlays=[{"text": "ACE", "start": 30, "end": 60, "place": "top"}],
                         cuts=[cut("clip_01", 0, 60), cut("clip_02", 0, 30, "dip")])
    edit = compile_edit(plan, clips())
    assert edit.music == {"clip": "clip_03", "start": 1.5, "gain_db": -4, "frames": 90}
    assert edit.title_card and edit.title_text == "Round Two" and edit.overlays[0]["text"] == "ACE"
    assert edit.layers[0]["audio_db"] == -12
    with pytest.raises(VideoError, match="audio track"):
        compile_edit(plan, clips(audio=False))
    with pytest.raises(ValueError, match="music source"):
        EditorialPlan(title="No bed", fps=30, beat_sync=True, cuts=[cut("clip_01", 0, 30)])
    with pytest.raises(ValueError, match="inside the 90-frame"):
        EditorialPlan(title="Late", fps=30, overlays=[{"text": "x", "start": 80, "end": 95}],
                      cuts=[cut("clip_01", 0, 90)])


def _synthetic_clip(path: Path, colour: str, seconds: float, *, bpm: float | None = None):
    """SYNTHETIC: a coloured clip with a white bar moving 100 px/s, optionally with a click track at bpm."""
    audio = (["-f", "lavfi", "-i", f"aevalsrc='if(lt(mod(t\\,{60 / bpm})\\,0.03)\\,0.9*sin(2*PI*1000*t)\\,0)':s=44100"]
             if bpm else ["-f", "lavfi", "-i", "sine=frequency=220:sample_rate=44100"])
    _run("ffmpeg", ["-v", "error", "-f", "lavfi", "-i", f"color=c={colour}:s=320x180:r=30",
                    "-f", "lavfi", "-i", "color=c=white:s=6x180:r=30", *audio, "-filter_complex",
                    "[0][1]overlay=x='t*100':y=0:shortest=1[v]", "-map", "[v]", "-map", "2:a", "-t", str(seconds),
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(path)], timeout=120)


def test_beat_sync_snaps_unlocked_seams_to_detected_music_beats(tmp_path):
    folder = tmp_path / "synthetic footage"
    folder.mkdir()
    _synthetic_clip(folder / "a-round.mp4", "navy", 6)
    _synthetic_clip(folder / "b-round.mp4", "maroon", 6)
    _synthetic_clip(folder / "c-music.mp4", "black", 8, bpm=120)
    root, found = scan_folder(str(folder))
    # 120 BPM at 30 fps puts beats every 15 frames. Seam 1 sits at 43 (2 early); seam 2 follows a locked shot.
    plan = EditorialPlan(title="Synced", fps=30, beat_sync=True, beat_tolerance_frames=5,
                         music={"clip": "clip_03", "start": 0, "gain_db": -6},
                         cuts=[cut("clip_01", 0, 43), cut("clip_02", 10, 57, locked=True), cut("clip_01", 60, 100)])
    synced, report = beat_sync(plan, found, root)
    assert 115 <= report[0]["bpm"] <= 125
    first, second = report[1:]
    assert first["moved"] == 2 and first["seam_frame"] == 45 and synced.cuts[0].end == 45
    assert second["seam_frame"] == 92 and second["moved"] == 0 and second["kept"] == "locked or retimed shot"
    assert synced.cuts[1].model_dump() == plan.cuts[1].model_dump()


def test_instruction_runs_through_the_pc_task_path_and_rejects_changed_user_picks(tmp_path, monkeypatch):
    class AttachedEditor:
        def __init__(self, model):
            self.vision = object()

        def run_editorial_template(self, path):
            pass

    rendered = []

    def render(root, clips, edit, folder, *, launch):
        rendered.append(edit)
        (folder / "project.aep").write_bytes(b"native project fixture")
        (folder / "render.mp4").write_bytes(b"native render fixture")

    footage = tmp_path / "Synthetic Footage"
    footage.mkdir()
    monkeypatch.setattr("raven_agent.tasks.DesktopSession", AttachedEditor)
    monkeypatch.setattr("raven_agent.app.video_edit.scan_folder", lambda _: (footage, clips()[:2]))
    monkeypatch.setattr("raven_agent.editorial.render_editorial", render)
    instruction = 'Start with clip 1 from 0:02 to 0:05, slow-mo on the clutch, dip to black, then clip 2. Title "Round Two".'
    model_pick = {"title": "Clutch", "fps": 30, "cuts": [cut("clip_01", 30, 150), cut("clip_02", 0, 60, "dip")]}
    honored = {"title": "Clutch", "fps": 30, "title_card": True, "title_text": "Round Two", "cuts": [
        cut("clip_01", 60, 150, locked=True, speed=[{"start": 100, "end": 120, "rate": .5}]),
        cut("clip_02", 0, 60, "dip")]}
    too_long = {**model_pick, "cuts": [{**model_pick["cuts"][0], "duration_frames": 120}, model_pick["cuts"][1]]}
    model = ScriptedProvider([
        [("desktop_ae_assemble", too_long)],
        [("desktop_ae_assemble", model_pick)],
        [("desktop_ae_assemble", honored)],
        "Built the edit.",
    ])
    with make_client(Settings(data_dir=tmp_path, desktop_control=True, desktop_vision_model="local"), model) as client:
        chat = client.post("/chats", json={}).json()["id"]
        assert client.post(f"/chats/{chat}/footage", json={"path": str(footage)}).is_success
        assert client.post(f"/chats/{chat}/messages", json={"text": instruction, "mode": "desktop"}).is_success
        assert "clip_01 from 2 s to 5 s" in model.requests[0].system
        invalid = json.loads(model.requests[1].messages[-1].text)["error"]
        assert invalid["code"] == "bad_editorial_plan" and invalid["message"].startswith("cuts.0.duration_frames:")
        assert "not seconds" not in invalid["message"]
        rejected = json.loads(model.requests[2].messages[-1].text)
        assert rejected["error"]["code"] == "brief_not_honored" and "2 s to 5 s" in rejected["error"]["message"]
        result = json.loads(model.requests[3].messages[-1].text)
        assert result["status"] == "succeeded"
        assert result["user_constraints_honored"] == ["clip_01 2-5 s", "starts with clip_01", "opening title text"]
        assert result["speed_ramps"] == [{"cut": 1, "speeds": [{"source_start": 100, "source_end": 120, "rate": .5}]}]
        assert result["requested_treatments_missing"] == []
        assert result["frames"] == 170 and len(rendered) == 1 and rendered[0].joins[0]["applied"] == "dip"


def _bar_x(frame: np.ndarray) -> float:
    column = frame[150:175].mean(axis=(0, 2))  # below the title and overlay text
    return float(np.argmax(column))


@pytest.mark.skipif(os.environ.get("RAVEN_TEST_AFTER_EFFECTS") != "1", reason="Requires native After Effects")
def test_native_instruction_edit_renders_frame_accurate_ramp_zoom_music_and_text(tmp_path):
    folder, project = tmp_path / "synthetic footage", tmp_path / "render"
    folder.mkdir()
    project.mkdir()
    _synthetic_clip(folder / "a-round.mp4", "navy", 4)
    _synthetic_clip(folder / "b-round.mp4", "maroon", 4)
    _synthetic_clip(folder / "c-music.mp4", "black", 8, bpm=120)
    root, found = scan_folder(str(folder))
    plan = EditorialPlan(title="Synthetic Round Two", fps=30, title_card=True, title_text="Round Two",
                         music={"clip": "clip_03", "start": 0, "gain_db": -6},
                         overlays=[{"text": "CLUTCH", "start": 40, "end": 70, "place": "top"}],
                         cuts=[cut("clip_01", 0, 90, locked=True, speed=[{"start": 30, "end": 60, "rate": .5}]),
                               cut("clip_02", 0, 90, "dip", zoom={"frame": 45, "x": .5, "y": .5, "scale": 1.5})])
    edit = compile_edit(plan, found)
    assert edit.frames == 210
    render_editorial(root, found, edit, project, launch=DesktopSession().run_editorial_template)
    assert (project / "verified.aep").is_file()
    import subprocess

    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(project / "render.mp4"), "-f", "rawvideo", "-pix_fmt",
                          "rgb24", "-"], capture_output=True, check=True).stdout
    frames = np.frombuffer(raw, dtype=np.uint8).reshape(-1, 180, 320, 3)
    assert len(frames) == 210
    # The bar moves 100 px per source second. Shot 1: 1x for 30 frames, half speed for 60, then 1x.
    for out, source in ((12, 12), (60, 45), (84, 57), (100, 70)):
        assert abs(_bar_x(frames[out]) - source * 100 / 30) <= 4, (out, _bar_x(frames[out]))
    # Dip to black at the round change, then shot 2 pushes in 1.5x on its centre: before the zoom the bar is at
    # its source position; at the peak (source frame 45, x=150) it sits at 160 + (150 - 160) * 1.5 = 145.
    assert frames[119, 150:175].mean() < 40
    assert abs(_bar_x(frames[130]) - 10 * 100 / 30) <= 4
    assert abs(_bar_x(frames[120 + 45]) - 145) <= 3
    # The CLUTCH overlay (frames 40-70, place top) renders in the top band, away from the centred title.
    text = frames[55].min(axis=2) > 150
    text[:, max(0, int(_bar_x(frames[55])) - 6):int(_bar_x(frames[55])) + 8] = False
    assert text[15:40].sum() > 20 and not text[15:40].any(axis=1)[:3].any()
