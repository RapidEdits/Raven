import os

import pytest

from raven_agent.desktop import DesktopSession
from raven_agent.editorial import EditorialPlan, compile_edit, render_editorial
from raven_agent.video_edit import Clip, VideoError, _probe, _run, scan_folder


def cut(clip, start, end, transition="cut", **options):
    return dict(clip=clip, start=start, end=end, transition=transition, reason="Synthetic cue", **options)


def test_frames_fallback_and_retime_preserve_source_mapping():
    clips = [Clip(f"clip_{i:02}", f"{i}.mov", 4, 320, 180, True, 0, 1, 1) for i in (1, 2)]
    edit = compile_edit(EditorialPlan(title="Frame conformance", fps=30, target_frames=54, cuts=[
        cut("clip_01", 18, 48, frames=20), cut("clip_02", 0, 18, "dissolve"), cut("clip_01", 30, 46, "j_cut"),
    ]), clips)
    a, b, c = edit.layers
    assert edit.frames == 54 and a["stretch"] == 2 / 3 and (a["source_start"], a["source_end"]) == (18, 48)
    assert (b["in"], b["out"], c["in"], c["out"]) == (20, 38, 38, 54)
    first, second = edit.joins
    assert first["applied"] == "dip" and first["fallback"] and first["required_handles"] == [4, 4]
    assert second["applied"] == "j_cut" and second["audio_overlap_frames"] == 8
    assert c["picture_in"] == 38 and c["audio_in"] == 30
    with pytest.raises(VideoError, match="outside"):
        compile_edit(EditorialPlan(title="Bad range", fps=30, cuts=[cut("clip_01", 80, 121)]), clips)


@pytest.mark.skipif(os.environ.get("RAVEN_TEST_AFTER_EFFECTS") != "1", reason="Requires native After Effects")
def test_native_editorial_reopens_all_transitions_and_renders(tmp_path):
    source, project = tmp_path / "local footage", tmp_path / "render"
    source.mkdir()
    project.mkdir()
    for i, color in enumerate(("red", "blue"), 1):
        _run("ffmpeg", ["-v", "error", "-f", "lavfi", "-i", f"color={color}:s=320x180:r=30",
                        "-f", "lavfi", "-i", f"sine=frequency={300*i}:sample_rate=48000", "-t", "3",
                        "-c:v", "prores_ks", "-profile:v", "1", "-pix_fmt", "yuv422p10le", "-c:a", "pcm_s16le",
                        str(source / f"alpha-source-{i}.mov")])
    root, clips = scan_folder(str(source))
    kinds = ("cut", "dissolve", "dip", "zoom", "rotation", "whip", "j_cut", "l_cut")
    plan = EditorialPlan(title="Native footage montage", fps=30, target_frames=175, cuts=[
        cut(f"clip_{i % 2 + 1:02}", 15, 35, kind, frames=15 if i == 8 else 20)
        for i, kind in enumerate((*kinds, "cut"))
    ])
    edit = compile_edit(plan, clips)
    assert [j["applied"] for j in edit.joins] == [*kinds[1:], "cut"]
    render_editorial(root, clips, edit, project, launch=DesktopSession().run_editorial_template)
    assert (project / "verified.aep").is_file()
    _, picture, audio = _probe(project / "render.mp4")
    assert int(picture["nb_frames"]) == 175 and audio
