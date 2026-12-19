"""Compile opaque footage selections into editable After Effects layers and frame keys."""

from __future__ import annotations

import math
import shutil
import wave
from functools import lru_cache
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Literal

from pydantic import Field, model_validator

from .motion_graphics import render_scene
from .providers.base import ToolSchema
from .video_edit import Clip, LOCAL_INPUT, VideoError, VideoModel, _run

Transition = Literal["cut", "dip", "dissolve", "zoom", "rotation", "whip", "j_cut", "l_cut"]


class SpeedRamp(VideoModel):
    start: int = Field(ge=0, description="Source frame where the speed change begins (project-rate frames)")
    end: int = Field(gt=0, description="Exclusive source frame where normal speed resumes")
    rate: float = Field(ge=.1, le=4, description="Playback rate inside the range: 0.25 is quarter-speed slow motion, 2 is double speed")


class PointZoom(VideoModel):
    frame: int = Field(ge=0, description="Source frame where the zoom is fully in")
    x: float = Field(ge=0, le=1, description="Point of interest across the source width, 0 left to 1 right")
    y: float = Field(ge=0, le=1, description="Point of interest down the source height, 0 top to 1 bottom")
    scale: float = Field(default=1.4, ge=1.05, le=3)
    hold_frames: int = Field(default=12, ge=0, le=600)
    ease_frames: int = Field(default=8, ge=2, le=60)


class Impact(VideoModel):
    frame: int = Field(ge=0, description="Source frame of the hit (project-rate frames)")
    shake: float = Field(default=16, ge=0, le=80, description="Peak camera-shake offset in pixels; 0 for none")
    frames: int = Field(default=12, ge=4, le=45, description="Output frames the shake and flash take to settle")
    flash: bool = Field(default=False, description="Add a white impact flash that fades out over the same frames")


class Correction(VideoModel):
    """Per-shot primary balance: Levels black/white/gamma (0-1 scale) and saturation, applied on the shot itself."""
    black: float = Field(default=0, ge=0, le=.3, description="Input black point; raise to deepen lifted blacks")
    white: float = Field(default=1, ge=.6, le=1, description="Input white point; lower to brighten a dull image")
    gamma: float = Field(default=1, ge=.5, le=2, description="Midtone gamma; above 1 brightens, below 1 darkens")
    saturation: float = Field(default=0, ge=-60, le=60, description="Saturation change in percent")


class Look(VideoModel):
    """Global creative look on one adjustment layer over every shot."""
    contrast: float = Field(default=0, ge=-50, le=60)
    saturation: float = Field(default=0, ge=-60, le=60)
    warmth: float = Field(default=0, ge=-1, le=1, description="-1 cool (blue) to 1 warm (amber)")
    vignette: float = Field(default=0, ge=0, le=80, description="Edge darkening opacity in percent")


class NativeCut(VideoModel):
    clip: str = Field(pattern=r"^clip_[0-9]{2}$")
    start: int = Field(ge=0)
    end: int = Field(gt=0)
    reason: str = Field(min_length=3, max_length=170)
    transition: Transition = "cut"
    duration_frames: int | None = Field(default=None, ge=2, le=60, description=(
        "Length of this cut's incoming transition only (2-60 frames). The shot length comes from start and end."))
    frames: int | None = Field(default=None, ge=1, description="Output frames for a constant retime")
    caption: str = Field(default="", max_length=34, description="Optional beat label in the edit log")
    punch: int = Field(default=0, ge=0, le=8)
    speed: list[SpeedRamp] = Field(default_factory=list, max_length=6,
                                   description="Native time-remap speed changes inside this shot (slow motion, speed ramps)")
    zoom: PointZoom | None = Field(default=None, description="Keyframed push-in on a point of interest")
    locked: bool = Field(default=False, description="True for a range the user gave explicitly; beat sync never moves it")
    correct: Correction | None = Field(default=None, description=(
        "Primary colour balance for this shot; use desktop_ae_color's suggested_correct as a start"))
    impacts: list[Impact] = Field(default_factory=list, max_length=4, description=(
        "Expression-driven camera shake and optional flash on hits inside this shot"))

    @model_validator(mode="after")
    def check_effects(self) -> NativeCut:
        if self.speed and self.frames:
            raise ValueError("Use either a constant retime (frames) or speed ramps in one shot, not both.")
        edge = self.start
        for ramp in sorted(self.speed, key=lambda r: r.start):
            if ramp.start < edge or ramp.end > self.end or ramp.end <= ramp.start:
                raise ValueError("Speed ramps must sit inside the shot's source range without overlapping.")
            edge = ramp.end
        if self.zoom and not self.start <= self.zoom.frame < self.end:
            raise ValueError("The zoom frame must be inside the shot's source range.")
        if any(not self.start <= hit.frame < self.end for hit in self.impacts):
            raise ValueError("Each impact frame must be inside the shot's source range.")
        return self


class TextOverlay(VideoModel):
    text: str = Field(min_length=1, max_length=60)
    start: int = Field(ge=0, description="Output frame where the text appears")
    end: int = Field(gt=0, description="Exclusive output frame where it disappears")
    place: Literal["top", "center", "bottom"] = "bottom"
    style: Literal["fade", "pop"] = Field(default="fade", description="pop adds an elastic scale-in expression")


class Music(VideoModel):
    clip: str = Field(pattern=r"^clip_[0-9]{2}$", description="Attached source whose audio is the music bed")
    start: float = Field(default=0, ge=0, description="Seconds into that source where the music starts")
    gain_db: float = Field(default=-6, ge=-40, le=6)


def _pieces(cut: NativeCut, unit: int) -> list[tuple[int, int, float]]:
    """Source frame pieces of a shot with their playback rates."""
    pieces, edge = [], cut.start * unit
    for ramp in sorted(cut.speed, key=lambda r: r.start):
        if ramp.start * unit > edge:
            pieces.append((edge, ramp.start * unit, 1.0))
        pieces.append((ramp.start * unit, ramp.end * unit, ramp.rate))
        edge = ramp.end * unit
    if cut.end * unit > edge:
        pieces.append((edge, cut.end * unit, 1.0))
    return pieces


def output_frames(cut: NativeCut, unit: int) -> int:
    if cut.speed:
        return sum(max(1, round((b - a) / rate)) for a, b, rate in _pieces(cut, unit))
    return cut.frames or (cut.end - cut.start) * unit


class EditorialPlan(VideoModel):
    title: str = Field(min_length=1, max_length=56)
    subtitle: str = Field(default="", max_length=60)
    fps: int | None = Field(default=None, ge=20, le=60, description="Set to interpret start/end as project-rate frames")
    aspect: Literal["source", "landscape", "portrait", "square"] = "source"
    cuts: list[NativeCut] = Field(min_length=1, max_length=40)
    target_frames: int | None = Field(default=None, ge=1)
    target_seconds: int | None = Field(default=None, ge=1, le=1800)
    title_card: bool | None = Field(default=None, description="True forces an editable opening title, false omits it; "
                                    "unset shows one on sequences of four seconds or more")
    title_text: str = Field(default="", max_length=56, description="Opening title text; defaults to title")
    overlays: list[TextOverlay] = Field(default_factory=list, max_length=12, description="Editable on-screen text")
    music: Music | None = None
    source_audio_db: float = Field(default=0, ge=-60, le=6, description="Level change for all shot audio")
    beat_sync: bool = Field(default=False, description="Snap unlocked cut points to detected music beats")
    beat_tolerance_frames: int = Field(default=6, ge=1, le=15)
    beat_pulse: float = Field(default=0, ge=0, le=12, description=(
        "Percent scale bump on every detected music beat, driven by an expression; needs music and fps"))
    motion_blur: bool = Field(default=False, description="Native motion blur on shots with impacts, zooms or whips")
    look: Look | None = Field(default=None, description="Global grade on an adjustment layer: contrast, saturation, "
                              "warmth and vignette")

    @model_validator(mode="after")
    def check_sequence(self) -> EditorialPlan:
        if not self.title.strip() or any(ord(c) < 32 for c in self.title + self.title_text):
            raise ValueError("Give the composition a printable single-line title.")
        if self.cuts[0].transition != "cut":
            raise ValueError("The first shot has no preceding transition.")
        if not self.fps and any(cut.speed or cut.zoom or cut.impacts for cut in self.cuts):
            raise ValueError("Set fps and use project-rate frames when a shot has speed ramps, a zoom or impacts.")
        if self.beat_pulse and (self.music is None or not self.fps):
            raise ValueError("A beat pulse needs fps and a music source.")
        if self.beat_sync and self.music is None:
            raise ValueError("Beat sync needs a music source: set music to an attached clip with audio.")
        rate = self.fps or 60
        unit = 1 if self.fps else rate
        lengths = [(cut.end - cut.start) * unit for cut in self.cuts]
        if min(lengths) < 1:
            raise ValueError("Each source range must contain at least one frame.")
        frames = sum(output_frames(cut, unit) for cut in self.cuts)
        if ((self.target_frames is not None and frames != self.target_frames) or
                (self.target_seconds is not None and frames != self.target_seconds * rate)):
            raise ValueError(f"The selected ranges total {frames / rate:g} seconds ({frames} frames at {rate} fps).")
        if frames > rate * 1800:
            raise ValueError("The sequence exceeds 30 minutes.")
        if any(not .25 <= (cut.frames or length) / length <= 4 for cut, length in zip(self.cuts, lengths) if not cut.speed):
            raise ValueError("Constant retiming must be between one quarter and four times source speed.")
        if any(o.end <= o.start or o.end > frames for o in self.overlays):
            raise ValueError(f"Each text overlay must start before it ends, inside the {frames}-frame sequence.")
        return self


class EditorialArtifact(VideoModel):
    origin: Literal["native_edit"] = "native_edit"
    title: str
    subtitle: str = ""
    width: int
    height: int
    fps: int
    seconds: float
    frames: int
    layers: list[dict]
    joins: list[dict]
    title_card: bool | None = None
    title_text: str = ""
    overlays: list[dict] = Field(default_factory=list)
    music: dict | None = None
    beats: list[dict] = Field(default_factory=list)
    brief: list[str] = Field(default_factory=list)
    controls: list[dict] = Field(default_factory=list)
    flashes: list[dict] = Field(default_factory=list)
    expressions: list[dict] = Field(default_factory=list)
    motion_blur: bool = False
    probes: list[dict] = Field(default_factory=list)
    look: dict | None = None
    grade_check: list[dict] = Field(default_factory=list)


EDITORIAL_TOOL = ToolSchema(
    "desktop_ae_assemble",
    "Build, reopen and render an editable local After Effects project. Set fps and use integer project-rate source "
    "frames for start and exclusive end. Omitting fps accepts legacy integer seconds. Use cut, dip, dissolve, zoom, "
    "rotation, whip, j_cut or l_cut as the entry to each shot. Give each notable join a reason. Raven checks handles "
    "and records any fallback. speed adds native Time Remap slow motion or speed ramps inside a shot; zoom pushes in "
    "on a point of interest with eased keys; overlays add editable text; music lays an attached clip's audio under "
    "the edit and beat_sync snaps unlocked cut points to its detected beats. impacts add expression-driven camera "
    "shake and optional white flashes on hits; beat_pulse bumps picture scale on every music beat through an "
    "expression; overlay style pop adds an elastic scale-in; motion_blur turns on native motion blur for moving "
    "shots. correct on a shot sets its primary balance (Levels black, white, gamma and saturation; start from "
    "desktop_ae_color's suggested_correct) and look adds one global grade layer with contrast, saturation, warmth "
    "and vignette; Raven measures each graded shot before and after on this device. Raven writes, applies and verifies every expression and exposes their strengths as sliders on an "
    "Edit controls layer; never write expression code. Set locked on ranges the user named. "
    "The final frame count includes each retimed shot. Review the sources first.",
    EditorialPlan.model_json_schema(),
)
AUDIO_TOOL = ToolSchema(
    "desktop_ae_audio",
    "Measure local source audio in a short interval. Returns half-second RMS windows. Optionally ask the installed "
    "local English speech model for likely speech timings. Spoken words are kept on-device.",
    {"type": "object", "properties": {"clip": {"type": "string"}, "start": {"type": "number", "minimum": 0},
     "seconds": {"type": "number", "minimum": 1, "maximum": 20}, "speech": {"type": "boolean"},
     "beats": {"type": "boolean", "description": "Also estimate tempo and onset times in the interval"}},
     "required": ["clip", "start", "seconds"], "additionalProperties": False},
)
COLOR_TOOL = ToolSchema(
    "desktop_ae_color",
    "Measure shots and colour in a local source interval on this device; pictures never leave it. Splits the "
    "interval into shots and returns per shot: start/end seconds, luma black/mid/white points (0-1), saturation "
    "(0-1), warmth (red minus blue), clipped highlight share, motion, and suggested_correct (Levels black, white, "
    "gamma and saturation for desktop_ae_assemble's correct). Near-white or near-black shots are usually slates, "
    "lens flares or blown exposure.",
    {"type": "object", "properties": {"clip": {"type": "string"}, "start": {"type": "number", "minimum": 0},
     "seconds": {"type": "number", "minimum": 1, "maximum": 4000,
                 "description": "Up to 300 for exact shots; a longer interval (even the whole clip) returns an "
                                "overview of up to 40 scenes with content cues"}},
     "required": ["clip", "start", "seconds"], "additionalProperties": False},
)
EDITORIAL_PROMPT = """
For attached video, identify audience, genre, tone, framing, runtime and intended payoff. Follow the brief on
chronology, captions and effects. Review broadly using desktop_ae_sources, desktop_ae_import and (when offered) desktop_ae_review,
then verify likely selects around the strongest moments. Mark uncertain events and audio. Use desktop_ae_audio for
local level and pause cues. Load story-editing, cutting-rhythm, shot-matching, aftereffects-motion, motion-design,
transition-recipes and render-qc. For vlogs follow decisions and reactions; for gameplay follow objectives, reversals
and outcomes; for narrative protect performance and screen direction; for montage choose readable impacts and
musical phrasing. Start with a rough cut and keep clean joins where they work. Confirm both shots make a notable
transition worthwhile. Preserve source audio and sync. Use desktop_ae_assemble for a separate AEP and verified
preview, and review the opening, seams, fastest passage and ending. Keep all media and screenshots on-device.
If native review creates a scratch project, save it before assembly so After Effects can safely restore it.
With fps set, every start, end and frame value is a project-rate frame: 0:04 at 30 fps is 120, not 4.
When the user gives timestamps, order or title text, those are fixed: use exactly those ranges with locked true,
in that order; Raven rejects a plan that changes them. Map their words to native treatments: slow motion or a speed
ramp is speed on that shot, a zoom on a moment is zoom at that frame with the point of interest, dip to black is the
dip transition, title text is title_card with title_text, sync to the beat is music plus beat_sync, shake or a
hit is impacts on that shot at the hit's source frame (12-24 px for action, 4-8 px for subtle), a flash is an
impact with flash true, a pulse or bump on the beat is beat_pulse 3-6, popping text is an overlay with style pop,
motion blur is motion_blur true, colour grading is correct on each shot plus a look. For raw or flat footage,
find scenes before choosing: call desktop_ae_color on the WHOLE clip first (start 0, seconds = clip length) for an
overview of up to 40 scenes, then measure only the chosen scenes again under 300 s for exact cut points. Match the
user's described scenes to each scene's looks_like sentence when present (an on-device description), otherwise to
its cues: sky is bright open sky, red/green the share of strongly red or green picture (a red blindfold or red
clothing raises red; a field raises green), skin the share of skin tones (people close to camera), uniform a slate
or blank. Take each described moment from a different scene, spread through the footage, never one continuous
stretch, and only name a cut after the scene its numbers support. Raw takes open and close with slates, hands
and camera handling, so never cut from a scene's start or to its end: centre each cut on described_at (the
frame that was described) or the scene middle, and skip any scene whose looks_like mentions a slate or clapperboard. Scene start and end are SECONDS: with fps set,
multiply them by fps for cut frames (a scene at 1207 s is frame 36210 at 30 fps). Skip uniform scenes, clipped sky and camera handling. Balance every shot first with its
suggested_correct (adjust it when shots must match each other), then add one restrained look (contrast 10-25,
saturation 5-20, warmth within 0.4, vignette 15-35). Report the grade_check numbers Raven returns. Edit like a professional: cut on action and on the beat, keep the strongest
frame of a hit on screen, land shake and flashes on the impact frame rather than before it, keep treatments
sparing so they read, and let speed ramps resolve before a cut. Use
desktop_ae_audio with beats true on the music source to see its tempo. Never claim dialogue, grading or music work
unless actually performed and checked; report the beat snapping, expressions and Edit controls Raven returns.
"""


@lru_cache(maxsize=1)
def _speech_model(folder: Path):
    from faster_whisper import WhisperModel

    return WhisperModel(str(folder), device="cpu", compute_type="int8", local_files_only=True)


def audio_observation(root: Path, clip: Clip, start: float, seconds: float, speech_model: Path | None = None,
                      beats: bool = False) -> dict:
    if not math.isfinite(start + seconds) or start + seconds > clip.seconds:
        raise VideoError("The audio review is outside its attached source.")
    if not clip.audio:
        return {"status": "succeeded", "clip": clip.id, "audio": False}
    source = ["-v", "error", "-ss", str(start), "-t", str(seconds), *LOCAL_INPUT,
              "-i", str(clip.path(root)), "-map", "0:a:0", "-ac", "1"]
    levels = _run("ffmpeg", [*source, "-af",
                              "aresample=8000,asetnsamples=n=4000:p=0,astats=metadata=1:reset=1,"
                              "ametadata=print:key=lavfi.astats.Overall.RMS_level:file=-", "-f", "null", "-"])
    rms = [round(max(-100, float(line.partition("=")[2])), 1) for line in levels.splitlines()
           if line.startswith("lavfi.astats.Overall.RMS_level=")]
    result = {"status": "succeeded", "clip": clip.id, "start_seconds": start, "window_seconds": .5,
              "rms_dbfs": rms[:40], "speech_and_beat_identity": "uncertain"}
    if beats:
        found = music_beats(root, clip, start, seconds)
        result["beats"] = {"bpm": found.get("bpm"), "onsets": [round(t + start, 3) for t in found.get("onsets", [])][:40],
                           "beat_grid": [round(t + start, 3) for t in found.get("beat_grid", [])][:40]}
    if speech_model is not None:
        result["speech_windows"] = []
        if (speech_model / "model.bin").is_file():
            try:
                with TemporaryDirectory(prefix="raven-local-audio-") as temp:
                    wav = str(Path(temp) / "source.wav")
                    _run("ffmpeg", [*source, "-ar", "16000", wav])
                    import numpy as np

                    with wave.open(wav, "rb") as reader:
                        signal = np.frombuffer(reader.readframes(reader.getnframes()), dtype="<i2").astype(np.float32) / 32768
                    segments, _ = _speech_model(speech_model).transcribe(signal, language="en", vad_filter=True)
                    result["speech_windows"] = [{"start": round(start + segment.start, 2),
                                                  "end": round(start + segment.end, 2),
                                                  "uncertain": segment.avg_logprob < -.7}
                                                 for segment in list(segments)[:12]]
                result["speech_analysis"] = "local English model; timings are estimates"
            except (RuntimeError, OSError, ValueError):
                result["speech_analysis"] = "local speech model unavailable; RMS still measured"
        else:
            result["speech_analysis"] = "local speech model unavailable; RMS still measured"
    return result


def _frames(path: Path, start: float, seconds: float, rate: float, size: tuple[int, int] = (160, 90),
            keyframes: bool = False):
    """Small RGB samples of a local file, decoded on this device."""
    import subprocess

    import numpy as np

    from .reference_analysis import _exe, _flags

    w, h = size
    try:
        raw = subprocess.run([_exe("ffmpeg"), "-v", "error", "-nostdin", "-ss", f"{start:.3f}", "-t", f"{seconds:.3f}",
                              *(["-skip_frame", "nokey"] if keyframes else []), *LOCAL_INPUT, "-i", str(path),
                              "-vf", f"fps={rate},scale={w}:{h}:flags=area",
                              "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True, timeout=600,
                             check=True, creationflags=_flags()).stdout
    except (OSError, subprocess.SubprocessError) as exc:
        raise VideoError("Raven could not read the footage locally.") from exc
    frames = np.frombuffer(raw, dtype=np.uint8)
    return frames[: len(frames) // (w * h * 3) * w * h * 3].reshape(-1, h, w, 3)


def color_stats(frames) -> dict:
    import numpy as np

    f = frames.astype(np.float32) / 255
    luma = f[..., 0] * .2126 + f[..., 1] * .7152 + f[..., 2] * .0722
    hi, lo = f.max(axis=-1), f.min(axis=-1)
    lit = hi > .05
    p1, p50, p99 = (float(np.percentile(luma, q)) for q in (1, 50, 99))
    return {"black": round(p1, 3), "mid": round(p50, 3), "white": round(p99, 3),
            "saturation": round(float(((hi - lo) / np.maximum(hi, 1e-6))[lit].mean()) if lit.any() else 0, 3),
            "warmth": round(float((f[..., 0] - f[..., 2]).mean()), 3),
            "clipped": round(float((luma > .98).mean()), 3)}


def suggest_correction(stats: dict) -> dict:
    """Levels that set black and white points, put the median near 0.45, and lift flat saturation."""
    # Leave a little shadow and highlight headroom: a full stretch of log footage looks crushed and harsh.
    black = min(.22, max(0.0, round(stats["black"] * .8 - .01, 3)))
    white = 1.0 if stats["clipped"] > .02 else min(1.0, max(.6, round(stats["white"] + .01, 3)))
    mid = min(.95, max(.05, (stats["mid"] - black) / max(.05, white - black)))
    gamma = min(1.3, max(.8, round(math.log(mid) / math.log(.45), 2)))
    return {"black": black, "white": white, "gamma": gamma,
            "saturation": min(25, max(0, round((.30 - stats["saturation"]) * 100)))}


def content_cues(frames) -> dict:
    """Coarse scene cues from pixels alone, so a text-only model can tell shots apart without pictures."""
    import numpy as np

    f = frames.astype(np.float32) / 255
    r, g, b = f[..., 0], f[..., 1], f[..., 2]
    hi, lo = f.max(axis=-1), f.min(axis=-1)
    sat = (hi - lo) / np.maximum(hi, 1e-6)
    luma = r * .2126 + g * .7152 + b * .0722
    top = slice(0, max(1, f.shape[1] // 3))
    cb = 128 + (-.1687 * r - .3313 * g + .5 * b) * 255
    cr = 128 + (.5 * r - .4187 * g - .0813 * b) * 255
    # Hue of the saturated pixels, measured relative to each frame so flat log footage still names its colours.
    vivid = sat >= max(.12, float(np.percentile(sat, 80)))
    hue = "none"
    if vivid.mean() > .01:
        mr, mg, mb = (float(x[vivid].mean()) for x in (r, g, b))
        names = {"red": (mr - max(mg, mb)), "green": (mg - max(mr, mb)), "blue": (mb - max(mr, mg)),
                 "orange": min(mr - mb, mg - mb) - abs(mr - mg) * .5}
        hue = max(names, key=names.get)
    return {
        "sky": round(float(((luma[:, top] > .72) & ((sat[:, top] < .18) | (b[:, top] > r[:, top]))).mean()), 2),
        "red": round(float(((r - np.maximum(g, b) > .08 * (1 + 3 * float(sat.mean()))) & (r > .3)).mean()), 3),
        "green": round(float(((g - np.maximum(r, b) > .03) & (g > .2)).mean()), 3),
        "skin": round(float(((cb > 85) & (cb < 128) & (cr > 133) & (cr < 175) & (luma > .15)).mean()), 3),
        "dominant_hue": hue,
        "uniform": bool(float(luma.std()) < .04),
    }


def _merge_to(shots: list[list[int]], signature, limit: int) -> list[list[int]]:
    """Merge the most similar neighbouring shots until at most limit remain, so the whole interval stays covered."""
    import numpy as np

    shots = [list(x) for x in shots]
    while len(shots) > limit:
        # Weight by the shorter side so brief blips fold into a neighbour before two long scenes are joined.
        gaps = [float(np.abs(signature(shots[k]) - signature(shots[k + 1])).mean())
                * min(shots[k][1] - shots[k][0], shots[k + 1][1] - shots[k + 1][0]) for k in range(len(shots) - 1)]
        k = int(np.argmin(gaps))
        shots[k][1] = shots.pop(k + 1)[1]
    return shots


SHOT_LIMIT = 40


def color_observation(root: Path, clip: Clip, start: float, seconds: float, observer=None) -> dict:
    import numpy as np

    if not math.isfinite(start + seconds) or start < 0 or start + seconds > clip.seconds + .05:
        raise VideoError("The colour review is outside its attached source.")
    coarse = seconds > 300
    rate = 2 if seconds <= 120 else 1 if not coarse else max(.05, round(400 / seconds, 3))
    frames = _frames(clip.path(root), start, seconds, rate, keyframes=coarse)
    if not len(frames):
        raise VideoError("No pictures were decoded in that interval.")
    small = frames[:, ::10, ::10].astype(np.float32) / 255
    change = [float(np.abs(small[i] - small[i - 1]).mean()) for i in range(1, len(small))]
    edges = [0, *[i for i, c in enumerate(change, 1) if c > .08], len(frames)]
    shots: list[list[int]] = []
    for a, b in zip(edges, edges[1:]):
        if b - a < rate and shots:  # merge flashes shorter than a second into the previous shot
            shots[-1][1] = b
            continue
        shots.append([a, b])
    merged = len(shots) > SHOT_LIMIT
    shots = _merge_to(shots, lambda ab: small[ab[0]:ab[1]].mean(axis=0), SHOT_LIMIT)
    rows = []
    for a, b in shots:
        stats = color_stats(frames[a:b])
        motion = change[a:b - 1]
        rows.append({"start": round(start + a / rate, 2), "end": round(min(start + seconds, start + b / rate), 2),
                     **stats, "motion": round(float(np.mean(motion)) if motion else 0, 3),
                     "cues": content_cues(frames[a:b]), "suggested_correct": suggest_correction(stats)})
    described = 0
    if observer is not None:
        described = _describe_shots(clip.path(root), rows, observer)
    note = ("coarse overview: neighbouring similar shots were merged into scenes; measure a chosen scene again "
            "under 300 s for exact cut points" if coarse or merged else f"{rate} samples per second")
    return {"status": "succeeded", "clip": clip.id, "start": start, "seconds": seconds, "shots": rows,
            "pass": note, "described_on_device": described,
            "cue_key": "sky/red/green/skin are picture fractions; dominant_hue names the most saturated colour; "
                       "uniform marks a flat frame such as a slate or blank",
            "media_policy": "measured on this device; pictures were not sent"}


def _describe_shots(path: Path, rows: list[dict], observer) -> int:
    """Local vision describes each shot's middle frame, one picture per call (contact sheets confused a 9B model);
    only its sanitized sentence leaves this device."""
    from PIL import Image

    from .desktop_vision import VisionError

    done = 0
    for row in rows:
        mid = round((row["start"] + row["end"]) / 2, 1)
        frame = _frames(path, mid, .5, 2, size=(448, 252))
        if not len(frame):
            continue
        try:
            note = observer.review_frames([Image.fromarray(frame[0])], [f"{mid:.1f}"])
        except VisionError:
            break  # descriptions are optional; the numeric cues still stand
        if note and note[0].get("description"):
            row["looks_like"] = note[0]["description"][:260]
            row["described_at"] = mid
            done += 1
    return done


def _source_seconds(row: dict, frame: int, fps: int) -> float:
    remap = row.get("remap")
    if remap:
        for (o0, s0), (o1, s1) in zip(remap, remap[1:]):
            if o0 <= frame < o1:
                return (s0 + (frame - o0) * (s1 - s0) / (o1 - o0)) / fps
    return (row["source_start"] + (frame - row["in"]) / row["stretch"]) / fps


def grade_report(root: Path, clips: list[Clip], edit: EditorialArtifact, render: Path) -> list[dict]:
    """Measure each graded shot's middle frame in the source and in the render, on this device."""
    sources = {clip.id: clip for clip in clips}
    keys = ("black", "mid", "white", "saturation", "warmth")
    report = []
    for i, row in enumerate(edit.layers[:12]):
        if not (row.get("correct") or edit.look):
            continue
        frame = (row["picture_in"] + row["picture_out"]) // 2
        source = color_stats(_frames(sources[row["clip"]].path(root), _source_seconds(row, frame, edit.fps), .5,
                                     edit.fps)[:1])
        graded = color_stats(_frames(render, frame / edit.fps, .5, edit.fps)[:1])
        report.append({"shot": i + 1, "output_frame": frame, "source": {k: source[k] for k in keys},
                       "graded": {k: graded[k] for k in keys}})
    return report


def music_beats(root: Path, clip: Clip, start: float, seconds: float) -> dict:
    """Detect onsets and a beat grid in a local audio interval; times are relative to start."""
    import subprocess

    import numpy as np

    from .reference_analysis import _exe, _flags, beats_from_signal

    try:
        raw = subprocess.run([_exe("ffmpeg"), "-v", "error", "-nostdin", "-ss", str(start), "-t", str(seconds),
                              *LOCAL_INPUT, "-i", str(clip.path(root)), "-map", "0:a:0", "-ac", "1", "-ar", "11025",
                              "-f", "s16le", "-"], capture_output=True, timeout=120, check=True,
                             creationflags=_flags()).stdout
    except (OSError, subprocess.SubprocessError) as exc:
        raise VideoError("Raven could not read the music audio locally.") from exc
    return beats_from_signal(np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768, 11025)


def beat_sync(plan: EditorialPlan, clips: list[Clip], root: Path) -> tuple[EditorialPlan, list[dict]]:
    """Snap unlocked seams to the music's beat grid, frame-accurately, and revalidate the plan."""
    from .edit_brief import snap_to_beats

    if not plan.beat_sync or plan.music is None:
        return plan, []
    if not plan.fps:
        raise VideoError("Beat sync needs fps and project-rate frames.")
    if plan.target_frames or plan.target_seconds:
        return plan, [{"kept": "fixed target length; seams not moved"}]
    sources = {clip.id: clip for clip in clips}
    clip = sources.get(plan.music.clip)
    if clip is None or not clip.audio:
        raise VideoError("The music source must be an attached clip with an audio track.")
    total = sum(output_frames(cut, 1) for cut in plan.cuts)
    found = music_beats(root, clip, plan.music.start, min(total / plan.fps + 2, clip.seconds - plan.music.start))
    beats = sorted({round(t * plan.fps) for t in [*found.get("beat_grid", []), *found.get("onsets", [])]})
    cuts = [{**cut.model_dump(mode="json"), "out_frames": output_frames(cut, 1)} for cut in plan.cuts]
    frames = {c.id: math.floor(c.seconds * plan.fps + .031) for c in clips}
    moved, report = snap_to_beats(cuts, beats, unit=1, clip_frames=frames, tolerance=plan.beat_tolerance_frames)
    for cut in moved:
        cut.pop("out_frames", None)
    data = plan.model_dump(mode="json")
    data["cuts"] = moved
    return EditorialPlan.model_validate(data), [{"bpm": found.get("bpm")}, *report]


def pulse_beats(plan: EditorialPlan, clips: list[Clip], root: Path) -> list[int]:
    """Output frames of the music's detected beat grid, for the expression-driven beat pulse."""
    if not plan.beat_pulse or plan.music is None or not plan.fps:
        return []
    clip = {c.id: c for c in clips}.get(plan.music.clip)
    if clip is None or not clip.audio:
        raise VideoError("The music source must be an attached clip with an audio track.")
    total = sum(output_frames(cut, 1) for cut in plan.cuts)
    found = music_beats(root, clip, plan.music.start, min(total / plan.fps, clip.seconds - plan.music.start))
    frames = sorted({round(t * plan.fps) for t in found.get("beat_grid", [])} & set(range(total)))
    if not frames:
        raise VideoError("No beats were detected in the music, so the beat pulse has nothing to follow.")
    return frames


def compile_edit(plan: EditorialPlan, clips: list[Clip], beat_frames: list[int] | None = None) -> EditorialArtifact:
    fps = plan.fps or 60
    unit = 1 if plan.fps else fps
    sources = {clip.id: clip for clip in clips}
    first = sources.get(plan.cuts[0].clip)
    if first is None:
        raise VideoError("A proposed cut refers to an unattached source.")
    width, height = {"landscape": (1920, 1080), "portrait": (1080, 1920), "square": (1080, 1080),
                     "source": (first.width, first.height)}[plan.aspect]
    rows, joins = [], []
    cursor = 0
    for cut in plan.cuts:
        clip = sources.get(cut.clip)
        a, b = cut.start * unit, cut.end * unit
        if clip is None or b > math.floor(clip.seconds * fps + .031) or a >= b:
            raise VideoError("A proposed cut is outside its attached source.")
        count = output_frames(cut, unit)
        base = 100 * max(width / clip.width, height / clip.height) * (1 + cut.punch / 100)
        row = {"clip": cut.clip, "source_start": a, "source_end": b, "in": cursor, "out": cursor + count,
               "stretch": 1 if cut.speed else count / (b - a), "picture_in": cursor, "picture_out": cursor + count,
               "audio_in": cursor, "audio_out": cursor + count, "audio": clip.audio,
               "scale": round(base, 6), "keys": {}, "reason": cut.reason, "caption": cut.caption,
               "locked": cut.locked, "source_width": clip.width, "source_height": clip.height}
        if cut.speed:
            # Time remap keys: [output frame, source frame]; linear between keys, so each piece plays at its rate.
            remap, at = [[cursor, a]], cursor
            for start, end, rate in _pieces(cut, unit):
                at += max(1, round((end - start) / rate))
                remap.append([at, end])
            row["remap"] = remap
            row["speeds"] = [{"source_start": s0, "source_end": s1, "rate": r} for s0, s1, r in _pieces(cut, unit)
                             if r != 1]
        if rows:
            joins.append(_join(rows[-1], row, cut, sources, fps, width, height))
        rows.append(row)
        cursor += count
    for cut, row in zip(plan.cuts, rows):
        if cut.zoom:
            _point_zoom(row, cut.zoom, unit, width, height)
        for track in row["keys"].values():
            track.sort(key=lambda key: key["frame"])
        if plan.source_audio_db and row["audio"]:
            row["audio_db"] = plan.source_audio_db
            for key in row["keys"].get("audio", []):
                key["value"] = [round(v + plan.source_audio_db, 3) for v in key["value"]]
    music = None
    if plan.music:
        clip = sources.get(plan.music.clip)
        if clip is None or not clip.audio:
            raise VideoError("The music source must be an attached clip with an audio track.")
        if plan.music.start >= clip.seconds:
            raise VideoError("The music start is past the end of its source.")
        music = {"clip": clip.id, "start": plan.music.start, "gain_db": plan.music.gain_db,
                 "frames": min(cursor, math.floor((clip.seconds - plan.music.start) * fps))}
    overlays = [o.model_dump(mode="json") for o in plan.overlays]
    title_card = plan.title_card if plan.title_card is not None else cursor >= fps * 4
    edit = EditorialArtifact(title=plan.title, subtitle=plan.subtitle, fps=fps, width=width, height=height,
                             seconds=cursor / fps, frames=cursor, layers=rows, joins=joins, title_card=title_card,
                             title_text=plan.title_text or plan.title, overlays=overlays, music=music)
    _finishing(edit, plan, unit, beat_frames or [])
    for cut, row in zip(plan.cuts, edit.layers):
        if cut.correct and cut.correct != Correction():
            row["correct"] = cut.correct.model_dump(mode="json")
    if plan.look and plan.look != Look():
        edit.look = plan.look.model_dump(mode="json")
    return edit


CONTROLS = "Edit controls"
_FRAME = "var f = Math.round(time / thisComp.frameDuration);\n"


def _slider(name: str) -> str:
    return f'thisComp.layer("{CONTROLS}").effect("{name}")("Slider")'


def _shake_position(hits: list[list[int | float]]) -> str:
    """Decaying two-axis shake from fixed sines, so every frame's offset is reproducible and checkable."""
    return ("// Raven camera shake on impacts. Scale it with \"Shake amount %\" on the Edit controls layer.\n"
            f"var hits = {hits};\nvar k = {_slider('Shake amount %')} / 100;\n" + _FRAME +
            "var x = 0, y = 0;\n"
            "for (var i = 0; i < hits.length; i++) {\n"
            "    var d = f - hits[i][0];\n"
            "    if (d >= 0 && d < hits[i][1]) {\n"
            "        var e = 1 - d / hits[i][1];\n"
            "        var a = hits[i][2] * k * e * e;\n"
            "        x += a * Math.cos(2.1 * d + 0.7 * i);\n"
            "        y += a * 0.7 * Math.sin(2.9 * d + 1.3 + 0.7 * i);\n"
            "    }\n"
            "}\n"
            "[value[0] + x, value[1] + y];")


def _scale_expression(hits: list[list[int | float]], cover: float, beats: list[int], pulse_frames: int) -> str:
    """Overscale while shaking so the frame stays covered, then bump on each music beat."""
    lines = ["// Raven: shake cover and beat pulse. Tune them on the Edit controls layer.", _FRAME.strip(), "var m = 1;"]
    if hits:
        lines += [f"var hits = {hits};", f"var k = {_slider('Shake amount %')} / 100;",
                  "for (var i = 0; i < hits.length; i++) {",
                  "    var d = f - hits[i][0];",
                  "    if (d >= 0 && d < hits[i][1]) {",
                  "        var e = 1 - d / hits[i][1];",
                  f"        m = Math.max(m, 1 + {cover} * hits[i][2] * k * e * e);",
                  "    }", "}"]
    if beats:
        lines += [f"var beats = {beats};", f"var p = {_slider('Beat pulse %')} / 100;", "var b = 0;",
                  "for (var j = 0; j < beats.length; j++) {",
                  "    var q = f - beats[j];",
                  f"    if (q >= 0 && q < {pulse_frames}) {{",
                  f"        b = Math.max(b, Math.pow(1 - q / {pulse_frames}, 2));",
                  "    }", "}", "m = m * (1 + p * b);"]
    return "\n".join([*lines, "[value[0] * m, value[1] * m];"])


def _flash_opacity(frame: int, frames: int) -> str:
    return ("// Raven impact flash. Its peak is \"Flash %\" on the Edit controls layer.\n" + _FRAME +
            f"var d = f - {frame};\nvar o = 0;\n"
            f"if (d >= 0 && d < {frames}) {{\n    o = {_slider('Flash %')} * Math.pow(1 - d / {frames}, 2);\n}}\no;")


POP_SCALE = ("// Raven pop-in: an elastic scale settle from the layer's in point.\n"
             "var t = time - inPoint;\nvar s = 0;\n"
             "if (t >= 0) {\n    s = 100 * (1 - Math.exp(-8 * t) * Math.cos(24 * t));\n}\n[s, s];")


def _finishing(edit: EditorialArtifact, plan: EditorialPlan, unit: int, beats: list[int]) -> None:
    """Professional finishing: expression-driven shake, flash, beat pulse and pop text, tuned from one controls layer."""
    if plan.beat_pulse and not beats:
        raise VideoError("The beat pulse needs the music's detected beats.")
    cover = round(2 / min(edit.width, edit.height), 8)
    pulse_frames = max(3, round(edit.fps * .2))
    controls, summary = {}, []
    for cut, row in zip(plan.cuts, edit.layers):
        hits = []
        for hit in sorted(cut.impacts, key=lambda h: h.frame):
            at = _output_at(row, hit.frame * unit)
            frames = min(hit.frames, row["out"] - at)
            if frames < 2:
                raise VideoError(f"The impact in {row['clip']} is on the shot's last frame. Move it earlier.")
            if hit.shake:
                hits.append([at, frames, hit.shake])
            if hit.flash:
                edit.flashes.append({"name": f"Impact flash {len(edit.flashes) + 1}", "frame": at, "frames": frames,
                                     "expression": _flash_opacity(at, frames)})
                controls["Flash %"] = 85
        row_beats = [b for b in beats if row["in"] - pulse_frames < b < row["out"]]
        expressions = {}
        if hits:
            expressions["position"] = _shake_position(hits)
            controls["Shake amount %"] = 100
        if hits or row_beats:
            expressions["scale"] = _scale_expression(hits, cover, row_beats, pulse_frames)
        if row_beats:
            controls["Beat pulse %"] = plan.beat_pulse
        if expressions:
            row["expressions"] = expressions
            name = f"picture {edit.layers.index(row) + 1} {row['clip']}"
            if hits:
                at, frames, amp = hits[0]
                edit.probes.append({"layer": name, "property": "position", "frame": at,
                                    "offset": [amp, round(amp * .7 * math.sin(1.3), 6)]})
                if at + frames < row["out"] and not any(at < h[0] <= at + frames for h in hits[1:]):
                    edit.probes.append({"layer": name, "property": "position", "frame": at + frames, "offset": [0, 0]})
            quiet = [b for b in row_beats if row["in"] <= b < row["out"] and not any(h[0] <= b < h[0] + h[1] for h in hits)]
            if quiet:
                edit.probes.append({"layer": name, "property": "scale", "frame": quiet[0],
                                    "ratio": round(1 + plan.beat_pulse / 100, 6)})
            row["impacts"] = [{"frame": h[0], "frames": h[1], "shake": h[2]} for h in hits]
            summary += [{"layer": f"picture {edit.layers.index(row) + 1} {row['clip']}", "property": name,
                         "purpose": "camera shake" if name == "position" else
                         "shake cover and beat pulse" if hits and row_beats else
                         "shake cover" if hits else "beat pulse"} for name in expressions]
        whip = any(j["applied"] in ("whip", "zoom") and j["frame"] in (row["in"], row["out"]) for j in edit.joins)
        row["motion_blur"] = plan.motion_blur and bool(hits or row.get("zoom") or whip)
    for i, overlay in enumerate(edit.overlays):
        if overlay.get("style") == "pop":
            overlay["expression"] = POP_SCALE
            summary.append({"layer": f"Text {i + 1}", "property": "scale", "purpose": "pop-in"})
    summary += [{"layer": f["name"], "property": "opacity", "purpose": "impact flash"} for f in edit.flashes]
    edit.probes += [{"layer": f["name"], "property": "opacity", "frame": f["frame"], "value": 85} for f in edit.flashes]
    edit.probes += [{"layer": f"Text {i + 1}", "property": "scale", "frame": o["start"], "value": [0, 0]}
                    for i, o in enumerate(edit.overlays) if o.get("style") == "pop"]
    edit.controls = [{"name": name, "value": value} for name, value in controls.items()]
    edit.expressions = summary
    edit.motion_blur = any(row["motion_blur"] for row in edit.layers)
    if beats:
        edit.beats = [*edit.beats, {"pulse_beats": len(beats), "pulse_percent": plan.beat_pulse}]


def _output_at(row: dict, source_frame: int) -> int:
    """Output frame showing a source frame, following any time remap or constant stretch."""
    remap = row.get("remap")
    if not remap:
        return row["in"] + round((source_frame - row["source_start"]) * row["stretch"])
    for (o0, s0), (o1, s1) in zip(remap, remap[1:]):
        if s0 <= source_frame < s1:
            return o0 + math.floor((source_frame - s0) * (o1 - o0) / (s1 - s0))
    return remap[-1][0] - 1


def _point_zoom(row: dict, zoom: PointZoom, unit: int, w: int, h: int) -> None:
    peak = _output_at(row, zoom.frame * unit)
    first, last = row["in"], row["out"] - 1
    start = max(first, peak - zoom.ease_frames)
    full = max(start + 1, peak) if peak > first else first
    release = min(last, full + zoom.hold_frames)
    end = min(last, release + zoom.ease_frames)
    for prop in ("scale", "position"):
        if any(start <= key["frame"] <= end for key in row["keys"].get(prop, [])):
            raise VideoError(f"The zoom in {row['clip']} overlaps a transition at output frames {start}-{end}. "
                             "Move the zoom frame or use a cut there.")
    s = row["scale"] / 100
    z = s * zoom.scale
    sw, sh = row["source_width"], row["source_height"]
    # Keep the point of interest where it already sits on screen, then clamp so the frame stays covered.
    px, py = (zoom.x - .5) * sw, (zoom.y - .5) * sh
    x = w / 2 + px * (s - z)
    y = h / 2 + py * (s - z)
    x = min(sw * z / 2, max(w - sw * z / 2, x))
    y = min(sh * z / 2, max(h - sh * z / 2, y))
    centre = [w / 2, h / 2]
    target = [round(x, 3), round(y, 3)]
    for prop, rest, zoomed in (("scale", row["scale"], round(row["scale"] * zoom.scale, 6)),
                               ("position", centre, target)):
        if start < full:
            _key(row, prop, start, rest, ease_out=True)
        _key(row, prop, full, zoomed, ease_in=start < full)
        if end > release:
            _key(row, prop, release, zoomed, ease_out=True)
            _key(row, prop, end, rest, ease_in=True)
    row["zoom"] = {"frames": [start, full, release, end], "point": [zoom.x, zoom.y], "scale": zoom.scale}


def _retimed(row: dict) -> bool:
    return row["stretch"] != 1 or bool(row.get("remap"))


def _key(row: dict, prop: str, frame: int, value, *, ease_in: bool = False, ease_out: bool = False) -> None:
    row["keys"].setdefault(prop, []).append({"frame": frame, "value": value,
                                            "in": 33.333 if ease_in else 0, "out": 33.333 if ease_out else 0})


def _join(a: dict, b: dict, cut: NativeCut, sources: dict[str, Clip], fps: int, w: int, h: int) -> dict:
    kind = cut.transition
    seam = b["in"]
    default = round(fps * (.27 if kind in ("dissolve", "j_cut", "l_cut") else .4))
    side = min((cut.duration_frames or default) // 2, (a["out"] - a["in"] - 1) // 2,
               (b["out"] - b["in"] - 1) // 2)
    a_handle = math.floor(sources[a["clip"]].seconds * fps + .031) - a["source_end"]
    b_handle = b["source_start"]
    requested = kind
    fallback = ""
    if kind != "cut" and side < 2:
        kind, fallback = "cut", "Too few picture frames on one side of the join."
    if kind == "dissolve" and (min(a_handle, b_handle) < side or _retimed(a) or _retimed(b)):
        kind, fallback = "dip", "Insufficient unretimed source handles for a centered dissolve."
    if kind in ("j_cut", "l_cut"):
        handle = b_handle if kind == "j_cut" else a_handle
        if handle < side * 2 or not (a["audio"] and b["audio"]) or _retimed(a) or _retimed(b):
            kind, fallback = "cut", "The requested audio overlap needs source handles and two unretimed audio tracks."
    if kind == "dissolve":
        a["picture_out"], b["picture_in"] = seam + side, seam - side
        _key(b, "opacity", seam - side, 0)
        _key(b, "opacity", seam + side - 1, 100)
    if kind == "dip":
        _key(a, "opacity", seam - side, 100)
        _key(a, "opacity", seam - 1, 0)
        _key(b, "opacity", seam, 0)
        _key(b, "opacity", seam + side - 1, 100)
    if kind == "zoom":
        _key(a, "scale", seam - side, a["scale"], ease_out=True)
        _key(a, "scale", seam - 1, a["scale"] * 1.18)
        _key(b, "scale", seam, b["scale"] * 1.18)
        _key(b, "scale", seam + side - 1, b["scale"], ease_in=True)
    if kind in ("rotation", "whip"):
        angle = math.radians(8)
        cover = 1 + angle * max(w / h, h / w) if kind == "rotation" else 1.27
        for row, start, finish, outgoing in ((a, seam - side, seam - 1, True),
                                             (b, seam + side - 1, seam, False)):
            _key(row, "scale", start, row["scale"], ease_out=outgoing, ease_in=not outgoing)
            _key(row, "scale", finish, row["scale"] * cover)
            prop = "rotation" if kind == "rotation" else "position"
            resting = 0 if kind == "rotation" else [w / 2, h / 2]
            sign = 1 if outgoing else -1
            peak = sign * 8 if kind == "rotation" else [w / 2 + sign * w * .12, h / 2]
            _key(row, prop, start, resting, ease_out=outgoing, ease_in=not outgoing)
            _key(row, prop, finish, peak)
    overlap = 0
    if kind in ("j_cut", "l_cut"):
        overlap = 2 * side
        start, end = (seam - overlap, seam) if kind == "j_cut" else (seam, seam + overlap)
        if kind == "j_cut":
            b["audio_in"] = start
        else:
            a["audio_out"] = end
        for row, (initial, final) in ((a, (0, -48)), (b, (-48, 0))):
            _key(row, "audio", start, [initial, initial])
            _key(row, "audio", start + side, [-3, -3])
            _key(row, "audio", end - 1, [final, final])
    return {"frame": seam, "requested": requested, "applied": kind, "duration_frames": 0 if kind == "cut" else side * 2,
            "available_handles": [a_handle, b_handle], "required_handles": (
                [side, side] if requested == "dissolve" else [2 * side, 0] if requested == "l_cut"
                else [0, 2 * side] if requested == "j_cut" else [0, 0]),
            "audio_overlap_frames": overlap, "reason": cut.reason, "fallback": fallback}


def render_editorial(root: Path, clips: list[Clip], edit: EditorialArtifact, folder: Path, *, launch=None) -> None:
    # shortcut: the existing Adobe Lossless queue writes an intermediate AVI; size it before starting.
    if shutil.disk_usage(folder).free < edit.width * edit.height * edit.frames * 4 + 100_000_000:
        raise VideoError("The native render needs more local space. Choose a shorter sequence or free space.")
    used = {row["clip"] for row in edit.layers} | ({edit.music["clip"]} if edit.music else set())
    files = {clip.id: clip.path(root).as_posix() for clip in clips if clip.id in used}
    config = {"editorial": True, **edit.model_dump(mode="json"), "sources": files}
    render_scene(folder, config, edit.frames, keep_audio=any(row["audio"] for row in edit.layers) or bool(edit.music), launch=launch)
    for clip in clips:
        if clip.id in used:
            clip.path(root)
