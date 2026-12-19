"""Inspect and revise user-selected native After Effects projects."""

from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .motion_graphics import (EasingEdit, EasingProperty, MotionEdit, MotionError, after_effects_session, render_scene,
                              run_script, wait_for_output)

MAX_PROJECT_BYTES = 64 * 1024 * 1024
_XMP_FIELD = "{urn:raven:after-effects:inspection:1}manifest"


class ImportedLayer(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    layer_number: int = Field(ge=1, le=250)
    name: str = Field(max_length=256)
    text: str | None = Field(default=None, max_length=1000)
    text_editable: bool = False
    key_times: list[float] | None = Field(max_length=120)
    transform_keys: dict[EasingProperty, list[float]] = Field(default_factory=dict)


class ImportedComposition(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    id: int = Field(gt=0)
    name: str = Field(min_length=1, max_length=256)
    width: int = Field(gt=0)
    height: int = Field(gt=0)
    fps: float = Field(gt=0)
    seconds: float = Field(gt=0)
    layers: list[ImportedLayer] = Field(max_length=250)


class EasingChange(EasingEdit):
    composition: int
    before_out_influence: float
    before_in_influence: float


class ProjectInventory(BaseModel):
    model_config = ConfigDict(extra="forbid")

    compositions: list[ImportedComposition] = Field(min_length=1, max_length=60)
    missing_footage: list[str] = Field(default_factory=list, max_length=50)
    easing_changes: list[EasingChange] = Field(default_factory=list, max_length=24)


class ImportedMotion(ProjectInventory):
    origin: Literal["imported"] = "imported"
    title: str
    filename: str | None = None

    def revise(self, edit: MotionEdit) -> tuple[ImportedMotion, ImportedComposition]:
        revised = self.model_copy(deep=True)
        selected = next((comp for comp in revised.compositions if comp.id == edit.composition), None)
        if edit.composition is None and len(revised.compositions) == 1:
            selected = revised.compositions[0]
        if selected is None:
            raise MotionError("bad_arguments", "Select a composition ID from the imported project.")
        if edit.title is not None:
            selected.name = edit.title
            if len(revised.compositions) == 1:
                revised.title = edit.title
        if edit.seconds is not None:
            frames = edit.seconds * selected.fps
            if abs(frames - round(frames)) > 0.001:
                raise MotionError("bad_arguments", "Choose a composition duration aligned to its frame rate.")
            selected.seconds = edit.seconds
        layers = {layer.layer_number: layer for layer in selected.layers}
        for group in (edit.text_edits, edit.timing_edits):
            targets = {item.layer for item in group}
            if len(group) != len(targets) or not targets <= layers.keys():
                raise MotionError("bad_arguments", "Select valid layer numbers once per type of edit.")
        for item in edit.text_edits:
            layer = layers[item.layer]
            if not layer.text_editable:
                raise MotionError("bad_arguments", f"Layer {item.layer} does not have editable static text.")
            layer.text = item.text
        for item in edit.timing_edits:
            layer = layers[item.layer]
            if not layer.key_times or len(item.key_times) != len(layer.key_times):
                raise MotionError("bad_arguments", f"Supply one time for each editable transform key on layer {item.layer}.")
            if sorted(set(item.key_times)) != item.key_times or item.key_times[-1] > selected.seconds:
                raise MotionError("bad_arguments", "Keyframe times must increase and fit within the composition.")
            layer.key_times = item.key_times
        segments = set()
        for easing in edit.easing_edits:
            layer = layers.get(easing.layer)
            times = layer.key_times if layer else None
            indices = [next((i for i, time in enumerate(times or []) if abs(time - edge) < 0.0002), None)
                       for edge in (easing.start, easing.end)]
            if None in indices or easing.end > selected.seconds:
                raise MotionError("bad_arguments", "Select two existing key times within the retimed composition.")
            segment = (easing.layer, easing.property, *indices)
            if segment in segments:
                raise MotionError("bad_arguments", "Specify easing for each segment only once.")
            segments.add(segment)
        if revised == self and not edit.easing_edits:
            raise MotionError("bad_arguments", "Provide a title, text, timing or easing change.")
        return revised, selected


def valid_filename(filename: str) -> bool:
    return (0 < len(filename) <= 255 and filename.lower().endswith(".aep")
            and not re.search(r'[\\/:\x00-\x1f]', filename))


def is_aep(path: Path) -> bool:
    with path.open("rb") as handle:
        header = handle.read(12)
    return header[:4] == b"RIFX" and header[8:12] == b"Egg!" and int.from_bytes(header[4:8], "big") <= path.stat().st_size - 8


def _read_manifest(path: Path, token: str) -> dict:
    data = path.read_bytes()
    offset = data.find(token.encode("ascii"))
    start = data.rfind(b"<x:xmpmeta", 0, offset) if offset >= 0 else -1
    end = data.find(b"</x:xmpmeta>", offset) if start >= 0 else -1
    if end < 0 or end - start > 4 * 1024 * 1024:
        raise MotionError("project_inspection_failed", "After Effects did not return a project inventory.")
    try:
        packet = ET.fromstring(data[start:end + len(b"</x:xmpmeta>")])
        description = packet.find(f".//{_XMP_FIELD}")
        content = description.text if description is not None else None
        if not content:
            content = next((element.attrib[_XMP_FIELD] for element in packet.iter() if _XMP_FIELD in element.attrib), "")
        manifest = json.loads(content)
        if manifest.pop("token") != token:
            raise ValueError("Incorrect inspection token")
        return manifest
    except (ET.ParseError, ValueError, TypeError, AttributeError, KeyError) as exc:
        raise MotionError("project_inspection_failed", "After Effects returned an unreadable project inventory.") from exc


def inspect_project(folder: Path, filename: str) -> ImportedMotion:
    token = uuid4().hex
    inspection = folder / "inspection.aep"
    with after_effects_session() as install:
        run_script(install, folder, {"inspect": token})
        wait_for_output(inspection, 28, code="after_effects_not_ready",
                        message="After Effects did not open the project. Open a blank project and dismiss any dialogs.")
        manifest = _read_manifest(inspection, token)
    if not manifest["compositions"]:
        raise MotionError("empty_project", "The selected project has no compositions.")
    title = manifest["compositions"][0]["name"] if len(manifest["compositions"]) == 1 else Path(filename).stem
    try:
        return ImportedMotion(title=title, filename=filename, **manifest)
    except ValidationError as exc:
        raise MotionError("project_inspection_failed", "The project exceeds Raven's composition or layer inventory limits.") from exc


def render_revision(folder: Path, composition: ImportedComposition, edit: MotionEdit,
                    rendered: ImportedComposition | None = None) -> ProjectInventory:
    output = rendered or composition
    frames = round(output.fps * output.seconds)
    if (frames < 1 or output.seconds > 120 or
            output.width * output.height * frames > 2_600_000_000):
        raise MotionError("render_size_limit", "Use a shorter composition duration to keep the render within Raven's size limit.")
    token = uuid4().hex
    config = {"revision_inventory": token, "imported_edit": {
        "composition": composition.id,
        "title": composition.name,
        "seconds": composition.seconds,
        "text_edits": [item.model_dump(mode="json") for item in edit.text_edits],
        "timing_edits": [item.model_dump(mode="json") for item in edit.timing_edits],
        "easing_edits": [item.model_dump(mode="json") for item in edit.easing_edits],
        "render": output.id,
    }}
    render_scene(folder, config, frames, keep_audio=True)
    try:
        return ProjectInventory.model_validate(_read_manifest(folder / "inspection.aep", token))
    except ValidationError as exc:
        raise MotionError("project_inspection_failed", "The revised project could not be inventoried.") from exc
