"""Multi-section native After Effects projects that Raven stages section by section and builds in one pass.

Gemini plans each section as editable layers: retypable text with animators, shape layers with gradients, strokes
and trim paths, solids, masks, track mattes, effects, expressions and eased keyframes. Each section becomes its own
composition. Sections can be nested as precomps and are placed on the master timeline at frame-accurate starts.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Annotated, Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from .motion_graphics import MotionError, render_scene
from .motion_import import ImportedComposition, ProjectInventory, _read_manifest
from .providers.base import ToolSchema

Color = Annotated[str, Field(pattern=r"^#[0-9a-fA-F]{6}$")]
Coord = Annotated[float, Field(ge=-8192, le=8192)]
Point = tuple[Coord, Coord]
Name = Annotated[str, Field(min_length=1, max_length=60, pattern=r"^[^\x00-\x1f\"\\]+$")]
Ease = Literal["linear", "ease", "ease_in", "ease_out", "hold", "snap"]
FONTS = {
    "sans": "SFProDisplay-Regular", "sans_medium": "SFProDisplay-Medium", "sans_bold": "SFProDisplay-Bold",
    "display_black": "SFProDisplay-BlackItalic", "serif_italic": "Georgia-Italic", "serif": "Georgia",
    "mono": "SpaceMono-Regular", "arial": "ArialMT", "arial_bold": "Arial-BoldMT",
}
FontName = Literal["sans", "sans_medium", "sans_bold", "display_black", "serif_italic", "serif", "mono",
                   "arial", "arial_bold"]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, allow_inf_nan=False)


class Key(Strict):
    time: float = Field(ge=0, description="Seconds from the start of the section")
    x: Coord | None = None
    y: Coord | None = None
    scale: float | None = Field(default=None, ge=0, le=2000, description="Uniform scale percent")
    scale_x: float | None = Field(default=None, ge=-2000, le=2000)
    scale_y: float | None = Field(default=None, ge=-2000, le=2000)
    opacity: float | None = Field(default=None, ge=0, le=100)
    rotation: float | None = Field(default=None, ge=-3600, le=3600)
    width: float | None = Field(default=None, ge=0, le=8192, description="Rectangle or ellipse width")
    height: float | None = Field(default=None, ge=0, le=8192)
    roundness: float | None = Field(default=None, ge=0, le=4096)
    trim_end: float | None = Field(default=None, ge=0, le=100, description="Stroke draw-on percent")
    blur: float | None = Field(default=None, ge=0, le=500, description="Gaussian blur amount")
    ease: Ease = Field(default="ease", description="Interpolation into and out of this key")
    influence: float = Field(default=70, ge=1, le=100)

    @model_validator(mode="after")
    def has_value(self) -> Key:
        if all(v is None for k, v in self if k not in ("time", "ease", "influence")):
            raise ValueError("A key needs at least one animated value.")
        if self.scale is not None and (self.scale_x is not None or self.scale_y is not None):
            raise ValueError("Use scale or scale_x/scale_y in one key.")
        return self


class Stroke(Strict):
    color: Color
    width: float = Field(gt=0, le=200)


class Gradient(Strict):
    kind: Literal["linear", "radial"] = "linear"
    start: Point
    end: Point
    start_color: Color
    end_color: Color


class Mask(Strict):
    shape: Literal["rectangle", "ellipse"] = "rectangle"
    box: tuple[Coord, Coord, Coord, Coord] = Field(description="left, top, width, height in layer space")
    feather: float = Field(default=0, ge=0, le=1000)
    inverted: bool = False


class Effect(Strict):
    type: Literal["blur", "shadow", "glow", "fill"]
    amount: float = Field(default=10, ge=0, le=500, description="Blur amount, shadow softness or glow radius")
    color: Color | None = None
    opacity: float = Field(default=60, ge=0, le=100)
    distance: float = Field(default=12, ge=0, le=500)
    direction: float = Field(default=180, ge=0, le=360)


class Animator(Strict):
    based_on: Literal["characters", "words", "lines"] = "characters"
    mode: Literal["reveal", "typewriter"] = Field(
        default="reveal", description="reveal: staggered offset in; typewriter: hard on per unit")
    opacity: float = Field(default=0, ge=0, le=100, description="Value applied to units outside the reveal")
    y_offset: float = Field(default=0, ge=-2000, le=2000)
    x_offset: float = Field(default=0, ge=-2000, le=2000)
    scale: float | None = Field(default=None, ge=0, le=1000)
    blur: float = Field(default=0, ge=0, le=200)
    start: float = Field(ge=0, description="Seconds when the reveal begins")
    end: float = Field(gt=0, description="Seconds when every unit is revealed")
    out_start: float | None = Field(default=None, ge=0, description="Optional seconds when units begin to leave")
    out_end: float | None = Field(default=None, gt=0)

    @model_validator(mode="after")
    def ordered(self) -> Animator:
        if self.end <= self.start or (self.out_start is None) != (self.out_end is None):
            raise ValueError("Animator times must increase; give both out_start and out_end or neither.")
        if self.out_start is not None and not self.end <= self.out_start < self.out_end:
            raise ValueError("The exit must start after the reveal and end later.")
        return self


class Expression(Strict):
    property: Literal["position", "scale", "rotation", "opacity"]
    code: str = Field(min_length=3, max_length=400)

    @model_validator(mode="after")
    def safe(self) -> Expression:
        if re.search(r"\b(?:system|callSystem|File|Folder|eval|Socket|\$\.|app\.)", self.code):
            raise ValueError("Expressions may use only property math such as wiggle, loopOut, time and value.")
        return self


class Layer(Strict):
    kind: Literal["text", "rectangle", "ellipse", "polygon", "solid", "precomp", "null"]
    name: Name
    text: str | None = Field(default=None, min_length=1, max_length=200)
    font: FontName = "sans"
    font_size: float = Field(default=64, ge=6, le=600)
    tracking: float = Field(default=0, ge=-200, le=1000)
    leading: float | None = Field(default=None, ge=6, le=1200)
    justify: Literal["left", "center", "right"] = "center"
    color: Color | None = Field(default=None, description="Text fill or shape fill; null for no fill")
    size: tuple[Coord, Coord] | None = Field(default=None, description="Width and height for rectangles, ellipses, solids")
    roundness: float = Field(default=0, ge=0, le=4096)
    points: list[Point] | None = Field(default=None, min_length=2, max_length=48, description="Polygon vertices around the layer position")
    closed: bool = True
    stroke: Stroke | None = None
    trim_start: float = Field(default=0, ge=0, le=100)
    gradient: Gradient | None = Field(default=None, description="Gradient Ramp effect in layer space")
    section: Name | None = Field(default=None, description="Staged section to nest for precomp layers")
    position: Point | None = Field(default=None, description="Composition pixels; defaults to center")
    anchor: Point | None = None
    scale: float = Field(default=100, ge=-2000, le=2000)
    rotation: float = Field(default=0, ge=-3600, le=3600)
    opacity: float = Field(default=100, ge=0, le=100)
    start: float = Field(default=0, ge=0, description="Layer in-point, seconds in the section")
    end: float | None = Field(default=None, gt=0, description="Layer out-point; defaults to the section end")
    parent: Name | None = None
    matte: Literal["alpha", "alpha_inverted", "luma", "luma_inverted"] | None = Field(
        default=None, description="Use the next layer in this list (drawn directly above) as this layer's track matte")
    blend: Literal["normal", "add", "screen", "multiply", "overlay"] = "normal"
    masks: list[Mask] = Field(default_factory=list, max_length=4)
    effects: list[Effect] = Field(default_factory=list, max_length=4)
    animators: list[Animator] = Field(default_factory=list, max_length=2)
    expressions: list[Expression] = Field(default_factory=list, max_length=4)
    keys: list[Key] = Field(default_factory=list, max_length=24)
    note: str = Field(default="", max_length=160, description="Comment stored on the layer, e.g. placeholder label")

    @model_validator(mode="after")
    def content(self) -> Layer:
        if (self.kind == "text") != (self.text is not None):
            raise ValueError("Only text layers carry text, and every text layer needs it.")
        if self.kind in ("rectangle", "ellipse", "solid") and self.size is None:
            raise ValueError(f"A {self.kind} layer needs a size.")
        if self.kind == "polygon" and not self.points:
            raise ValueError("A polygon needs points.")
        if (self.kind == "precomp") != (self.section is not None):
            raise ValueError("Only precomp layers reference a section, and they must.")
        if self.animators and self.kind != "text":
            raise ValueError("Text animators apply to text layers.")
        if self.kind == "solid" and not self.color and not self.gradient:
            raise ValueError("A solid needs a color or gradient.")
        if any(k.trim_end is not None for k in self.keys) and not self.stroke:
            raise ValueError("Trim keys need a stroke.")
        if self.kind not in ("rectangle", "ellipse") and any(
                v is not None for k in self.keys for v in (k.width, k.height, k.roundness)):
            raise ValueError("Size and roundness keys apply to rectangles and ellipses.")
        if self.gradient and self.kind in ("text", "precomp", "null"):
            raise ValueError("Gradients apply to solids and shapes.")
        previous = -1.0
        for key in self.keys:
            if key.time <= previous:
                raise ValueError(f"Keys on layer {self.name!r} must have increasing times.")
            previous = key.time
        if self.end is not None and self.end <= self.start:
            raise ValueError("A layer must end after it starts.")
        return self


class Section(Strict):
    name: Name
    start: float = Field(ge=0, description="Seconds on the master timeline; ignored when master is false")
    seconds: float = Field(gt=0, le=120)
    background: Color | None = Field(default=None, description="Section background; null for transparent")
    master: bool = Field(default=True, description="False keeps it only as a nested precomp")
    layers: list[Layer] = Field(min_length=1, max_length=48, description="Back to front")
    keys: list[Key] = Field(default_factory=list, max_length=12, description="Animate the section layer in the master")
    note: str = Field(default="", max_length=200)

    @model_validator(mode="after")
    def check(self) -> Section:
        names = [layer.name for layer in self.layers]
        if len(set(names)) != len(names):
            raise ValueError("Layer names must be unique within a section.")
        for i, layer in enumerate(self.layers):
            if layer.parent and layer.parent not in names:
                raise ValueError(f"Parent {layer.parent!r} is not in this section.")
            if layer.matte and i + 1 >= len(self.layers):
                raise ValueError("A matted layer needs the matte layer listed directly after it.")
            if layer.matte and self.layers[i + 1].matte:
                raise ValueError("A matte layer cannot itself use a matte.")
            if layer.matte and (self.layers[i + 1].gradient and self.layers[i + 1].kind != "solid"
                                or layer.gradient and layer.kind != "solid"):
                raise ValueError("Shape gradients are built with their own matte; use a gradient solid with mattes.")
            limit = layer.end if layer.end is not None else self.seconds
            if any(k.time > self.seconds + 1e-6 for k in layer.keys) or limit > self.seconds + 1e-6:
                raise ValueError(f"Layer {layer.name!r} extends beyond the section.")
            for a in layer.animators:
                if max(a.end, a.out_end or 0) > self.seconds + 1e-6:
                    raise ValueError(f"Animator on {layer.name!r} extends beyond the section.")
        return self


class ProjectBuild(Strict):
    title: str = Field(min_length=1, max_length=80)
    width: int = Field(default=1920, ge=320, le=3840, multiple_of=2)
    height: int = Field(default=1080, ge=240, le=2160, multiple_of=2)
    fps: Literal[24, 25, 30, 60] = 30
    seconds: float = Field(gt=0, le=120)
    background: Color = "#000000"
    sections: list[str] | None = Field(default=None, description="Staged section names to use; default all")
    reference_clip: str | None = Field(default=None, pattern=r"^clip_[0-9]{2}$",
                                       description="Attached reference clip for a hidden guide layer")
    reference_audio: bool = Field(default=False, description="Link the reference clip's soundtrack as an audio layer")


class ProjectSpec(Strict):
    build: ProjectBuild
    sections: list[Section] = Field(min_length=1, max_length=32)

    @model_validator(mode="after")
    def check(self) -> ProjectSpec:
        b = self.build
        names = {s.name: s for s in self.sections}
        if len(names) != len(self.sections):
            raise ValueError("Section names must be unique.")
        for s in self.sections:
            if s.master and s.start + s.seconds > b.seconds + 1e-6:
                raise ValueError(f"Section {s.name!r} ends after the project.")
            for frame_time in [s.start, s.seconds]:
                if abs(frame_time * b.fps - round(frame_time * b.fps)) > .02:
                    raise ValueError(f"Section {s.name!r} start and duration must fall on whole frames at {b.fps} fps.")
            for layer in s.layers:
                if layer.section is not None:
                    if layer.section not in names or layer.section == s.name:
                        raise ValueError(f"Precomp {layer.name!r} needs another staged section.")
        # Reject cycles in nesting.
        def visit(name: str, trail: tuple[str, ...]) -> None:
            if name in trail:
                raise ValueError("Precomp sections cannot nest in a cycle.")
            for layer in names[name].layers:
                if layer.section:
                    visit(layer.section, (*trail, name))
        for s in self.sections:
            visit(s.name, ())
        if not any(s.master for s in self.sections):
            raise ValueError("Place at least one section on the master timeline.")
        if b.width * b.height * b.seconds * b.fps > 2_600_000_000:
            raise ValueError("Use a shorter or smaller project for Raven's render limit.")
        return self


class NativeProject(ProjectInventory):
    origin: Literal["native_project"] = "native_project"
    title: str
    master: int = Field(gt=0, description="Composition ID of the master timeline")
    spec: dict


SECTION_TOOL = ToolSchema(
    "motion_section",
    "Stage one section of a native After Effects project in this chat. Each section becomes its own editable "
    "composition. Layers are back to front: text (font, size, tracking, color, animators for staggered or typewriter "
    "reveals), rectangle/ellipse (size, roundness), polygon (points), solid, precomp (nest another staged section), "
    "null. Layers can have stroke with trim draw-on, gradient ramp, masks, a track matte from the next layer, blur, "
    "shadow or glow, expressions, parenting, and eased keys for position, scale, opacity, rotation, size, roundness, "
    "trim and blur. Coordinates are composition pixels from the top left. Staging the same name replaces it.",
    Section.model_json_schema(),
)
BUILD_TOOL = ToolSchema(
    "motion_project_build",
    "Build every staged section into a new After Effects project with a master composition, render an MP4, reopen "
    "and inventory it, and save both in this chat. Optionally add the attached reference clip as a hidden guide "
    "layer and link its soundtrack. Returns composition IDs and editable text layer numbers.",
    ProjectBuild.model_json_schema(),
)
PROJECT_TOOL_NAMES = {SECTION_TOOL.name, BUILD_TOOL.name}
PROJECT_PROMPT = """
Native multi-section After Effects projects:
- Load the reference-replica skill before replicating a reference. Call motion_reference_draft to stage a measured
  first draft, fix what it marks (OCR spelling, fonts, colours, motion) by restaging sections with motion_section,
  then build with motion_project_build, compare, and correct the worst sections.
- Keep text as live text layers. Use animators for word or character reveals and typing; use shapes, gradients,
  masks and mattes for graphics. Use eased keys whose times match the reference beats. Raster photography or
  illustration cannot be redrawn: build a labeled native placeholder with matching colors, layout and timing, and
  say so in the layer note and in your summary.
"""


class ProjectError(MotionError):
    pass


def draft_path(root: Path, chat_id: str) -> Path:
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", chat_id):
        raise ProjectError("bad_arguments", "Invalid chat.")
    return root / "drafts" / f"motion-{chat_id}.json"


def load_draft(root: Path, chat_id: str) -> dict[str, dict]:
    path = draft_path(root, chat_id)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def stage_section(root: Path, chat_id: str, args: dict) -> dict:
    section = Section.model_validate(args)
    draft = load_draft(root, chat_id)
    replaced = section.name in draft
    draft[section.name] = section.model_dump(mode="json", exclude_defaults=True)
    if len(draft) > 32:
        raise ProjectError("bad_arguments", "A project holds at most 32 sections.")
    path = draft_path(root, chat_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(draft, ensure_ascii=False), encoding="utf-8")
    timeline = sorted(((Section.model_validate(s)) for s in draft.values()), key=lambda s: (not s.master, s.start))
    return {"status": "succeeded", "section": section.name, "replaced": replaced, "layers": len(section.layers),
            "staged": [{"name": s.name, "start": s.start, "end": round(s.start + s.seconds, 3), "master": s.master,
                        "layers": len(s.layers)} for s in timeline]}


def compile_spec(build: ProjectBuild, draft: dict[str, dict]) -> ProjectSpec:
    names = build.sections or list(draft)
    missing = [n for n in names if n not in draft]
    if missing:
        raise ProjectError("bad_arguments", f"Stage these sections first: {', '.join(missing[:6])}.")
    chosen = {n: draft[n] for n in names}
    # Include nested sections the chosen ones depend on.
    queue = list(chosen.values())
    while queue:
        for layer in queue.pop().get("layers", []):
            ref = layer.get("section")
            if ref and ref not in chosen and ref in draft:
                chosen[ref] = draft[ref]
                queue.append(draft[ref])
    try:
        return ProjectSpec(build=build, sections=[Section.model_validate(s) for s in chosen.values()])
    except ValidationError as exc:
        raise ProjectError("bad_arguments", exc.errors()[0]["msg"]) from exc


def scene_config(spec: ProjectSpec, *, guide: str | None, audio: bool) -> dict:
    b = spec.build
    data = spec.model_dump(mode="json")
    for section in data["sections"]:
        for layer in section["layers"]:
            layer["font_name"] = FONTS[layer["font"]]
    return {"native_project": True, "title": b.title, "width": b.width, "height": b.height, "fps": b.fps,
            "seconds": b.seconds, "background": b.background, "sections": data["sections"],
            "guide": guide, "guide_audio": audio, "revision_inventory": uuid4().hex}


def render_project(spec: ProjectSpec, folder: Path, *, guide: Path | None = None, launch=None) -> NativeProject:
    b = spec.build
    if spec.build.reference_audio and guide is None:
        raise ProjectError("bad_arguments", "Attach the reference clip to link its soundtrack.")
    config = scene_config(spec, guide=guide.as_posix() if guide else None, audio=b.reference_audio)
    frames = round(b.seconds * b.fps)
    render_scene(folder, config, frames, keep_audio=b.reference_audio, launch=launch)
    manifest = _read_manifest(folder / "inspection.aep", config["revision_inventory"])
    try:
        inventory = ProjectInventory.model_validate(manifest)
    except ValidationError as exc:
        raise ProjectError("project_inspection_failed", "The built project could not be inventoried.") from exc
    master = next((c for c in inventory.compositions if c.name == b.title), None)
    if master is None:
        raise ProjectError("motion_project_invalid", "The master composition is missing after reopening.")
    return NativeProject(title=b.title, master=master.id, spec=spec.model_dump(mode="json", exclude_defaults=True),
                         **inventory.model_dump())


def summarize(project: NativeProject) -> list[dict]:
    rows = []
    for comp in project.compositions:
        rows.append({"id": comp.id, "name": comp.name, "seconds": round(comp.seconds, 3), "layers": len(comp.layers),
                     "text_layers": [{"layer": l.layer_number, "text": (l.text or "")[:60]}
                                     for l in comp.layers if l.text_editable][:20]})
    return rows[:40]


def composition(project: NativeProject, comp_id: int) -> ImportedComposition | None:
    return next((c for c in project.compositions if c.id == comp_id), None)


ANALYZE_TOOL = ToolSchema(
    "motion_reference_analyze",
    "Analyze an attached reference video on this device. Returns bounded text only: duration and frame rate, timed "
    "segments with background and corner colors, content boxes and motion, raster shots that need placeholders, "
    "on-screen text with timing, position, size and color from Windows OCR, and audio onsets, tempo and beat grid. "
    "Pictures and audio never leave the device.",
    {"type": "object", "properties": {"clip": {"type": "string", "pattern": "^clip_[0-9]{2}$"}},
     "required": ["clip"], "additionalProperties": False},
)
COMPARE_TOOL = ToolSchema(
    "motion_reference_compare",
    "Compare a built project's render with the attached reference at matching times on this device. Returns numeric "
    "picture difference, structure correlation, background colors and content-box overlap per time. Use it to find "
    "sections whose timing, layout or color need another pass.",
    {"type": "object", "properties": {"artifact_id": {"type": "string"},
                                      "clip": {"type": "string", "pattern": "^clip_[0-9]{2}$"},
                                      "times": {"type": "array", "items": {"type": "number", "minimum": 0},
                                                "minItems": 1, "maxItems": 16}},
     "required": ["artifact_id", "clip", "times"], "additionalProperties": False},
)
DRAFT_TOOL = ToolSchema(
    "motion_reference_draft",
    "Stage a complete first draft of native sections from the local analysis of an attached reference: one section "
    "per measured segment with its timing and background, live OCR text layers at their measured position, size, "
    "colour and timing with reveal or typing animators, measured shapes and gradient fields, and labeled "
    "placeholders for raster artwork. Replaces this chat's staged sections. Returns the staged sections and build "
    "settings; then correct text, fonts and motion with motion_section before motion_project_build.",
    {"type": "object", "properties": {"clip": {"type": "string", "pattern": "^clip_[0-9]{2}$"},
                                      "title": {"type": "string", "minLength": 1, "maxLength": 80}},
     "required": ["clip"], "additionalProperties": False},
)
REFERENCE_TOOL_NAMES = {ANALYZE_TOOL.name, COMPARE_TOOL.name, DRAFT_TOOL.name}


def replace_draft(root: Path, chat_id: str, sections: list[dict]) -> None:
    path = draft_path(root, chat_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({s["name"]: s for s in sections}, ensure_ascii=False), encoding="utf-8")


def analysis_cache(root: Path, chat_id: str, clip) -> Path:
    draft = draft_path(root, chat_id)
    return draft.with_name(f"reference-{chat_id}-{clip.id}-{clip.size}-{clip.mtime_ns}.json")
