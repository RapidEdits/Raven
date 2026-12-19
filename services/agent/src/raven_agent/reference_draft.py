"""Turn a local reference analysis into a faithful first draft of native sections.

The model refines this draft instead of inventing a plan from a long analysis. The draft holds only what the local
analysis measured: segment timing, background and corner colours, content boxes and their motion, and on-screen
text with its timing, position, size and colour. Raster pictures become labeled placeholders. Nothing here reads
pixels; it works from the analysis JSON alone.
"""

from __future__ import annotations

import re
from difflib import SequenceMatcher

from .motion_project import ProjectBuild, Section

MAX_SECTIONS = 30


def _frame(t: float, fps: float) -> float:
    return round(round(t * fps) / fps, 4)


def _alpha_ratio(text: str) -> float:
    letters = sum(c.isalpha() for c in text)
    return letters / max(1, len(text.replace(" ", "")))


def _clean(text: str) -> str:
    # A lone O, C or 0 before a word is usually an icon read as a letter.
    return re.sub(r"^[OoC0]\s+(?=\w)", "", text.strip())


def _keep_text(item: dict) -> bool:
    """Drop single-frame OCR fragments; keep phrases and text that persists."""
    text = item["text"].strip()
    if len(text) < 2 or _alpha_ratio(text) < .7 or len(set(text.lower().replace(" ", ""))) < 2:
        return False
    persists = item["last"] - item["first"] >= .5 or bool(item.get("states"))
    return persists or (" " in text and len(text) >= 6)


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9 ]", "", text.lower()).strip()


def _dedupe(items: list[dict], step: float) -> list[dict]:
    """Keep the fullest reading of each line; drop fragments and near-copies that overlap it in time."""
    kept: list[dict] = []
    for item in sorted(items, key=lambda t: (-len(_norm(t["text"])), t["first"])):
        a = _norm(item["text"])
        clash = False
        for other in kept:
            if item["first"] > other["last"] + step or item["last"] < other["first"] - step:
                continue
            b = _norm(other["text"])
            if a in b or SequenceMatcher(None, a, b).ratio() > .75:
                clash = True
                break
        if not clash:
            kept.append(dict(item))
    return sorted(kept, key=lambda t: t["first"])


def _centre(box: list) -> list[float]:
    return [round((box[0] + box[2]) / 2, 1), round((box[1] + box[3]) / 2, 1)]


def _text_layer(item: dict, index: int, seg_start: float, seg_end: float, fps: float, step: float) -> dict:
    length = round(_frame(seg_end, fps) - _frame(seg_start, fps), 4)
    start = min(max(0.0, _frame(item["first"] - seg_start, fps)), round(length - 1 / fps, 4))
    end = min(length, _frame(item["last"] + step - seg_start, fps))
    if end <= start:
        end = min(length, round(start + _frame(step, fps), 4))
    size = max(12, min(300, round(item.get("approx_font_size_px") or 64)))
    layer = {"kind": "text", "name": f"Text {index}: {item['text'][:40]}", "text": item["text"][:200],
             "font": "sans_medium", "font_size": size, "color": item.get("color") or "#000000",
             "position": _centre(item["box"]), "start": start, "end": end,
             "note": "OCR text from the reference; check spelling, font and colour"}
    reveal = min(end, start + max(_frame(.2, fps), _frame(min(.6, (end - start) * .5), fps)))
    if item.get("states"):
        layer["animators"] = [{"based_on": "characters", "mode": "typewriter", "start": start, "end": reveal}]
    elif reveal > start:
        layer["animators"] = [{"based_on": "words", "mode": "reveal", "y_offset": 24, "start": start, "end": reveal}]
    if item.get("box_end") and _centre(item["box_end"]) != layer["position"] and end - start > 2 / fps:
        layer["keys"] = [{"time": start, "x": layer["position"][0], "y": layer["position"][1]},
                         {"time": end, "x": _centre(item["box_end"])[0], "y": _centre(item["box_end"])[1]}]
    return layer


def _placeholder(seg: dict, width: int, height: int, fps: float, seconds: float) -> list[dict]:
    colours = seg.get("shot_backgrounds") or [seg.get("background") or "#808080"]
    span = seconds / len(colours)
    layers = []
    for i, colour in enumerate(colours[:12]):
        accent = (seg.get("foreground_colors") or [colour])[min(i, len(seg.get("foreground_colors") or [colour]) - 1)]
        start = _frame(i * span, fps)
        end = seconds if i == len(colours[:12]) - 1 else _frame((i + 1) * span, fps)
        if end <= start:
            continue
        layers.append({"kind": "solid", "name": f"Placeholder shot {i + 1}", "size": [width, height],
                       "start": start, "end": end,
                       "gradient": {"kind": "radial", "start": [width / 2, height / 2], "end": [width, height],
                                    "start_color": accent, "end_color": colour},
                       "note": "PLACEHOLDER for raster artwork in the reference; replace with the real picture"})
    layers.append({"kind": "text", "name": "Placeholder label", "text": "Placeholder: reference artwork",
                   "font": "sans", "font_size": 28, "color": "#FFFFFF", "opacity": 70,
                   "position": [width / 2, height - 60], "note": "Remove once the artwork is placed"})
    return layers


def draft_sections(analysis: dict) -> tuple[list[dict], dict]:
    ref = analysis["reference"]
    width, height = int(ref["width"]) // 2 * 2, int(ref["height"]) // 2 * 2
    fps = float(ref.get("fps") or 30)
    step = 1 / float(analysis.get("ocr_rate_hz") or 2)
    segments = [s for s in analysis.get("segments", []) if s["end"] > s["start"]][:MAX_SECTIONS]
    texts = _dedupe([{**t, "text": _clean(t["text"])} for t in analysis.get("on_screen_text", []) if _keep_text(t)], step)
    sections = []
    for n, seg in enumerate(segments, 1):
        start, end = _frame(seg["start"], fps), _frame(seg["end"], fps)
        if end <= start:
            continue
        kind = seg["kind"]
        layers: list[dict] = []
        if kind == "raster":
            layers += _placeholder(seg, width, height, fps, round(end - start, 4))
        elif kind == "gradient_field" and seg.get("corner_colors"):
            tl, _, _, br = seg["corner_colors"]
            layers.append({"kind": "solid", "name": "Gradient field", "size": [width, height],
                           "gradient": {"kind": "linear", "start": [0, 0], "end": [width, height],
                                        "start_color": tl, "end_color": br},
                           "note": "Corner colours measured from the reference"})
        inside = [t for t in texts if seg["start"] <= t["first"] < seg["end"]]
        for i, item in enumerate(inside[:20], 1):
            layers.append(_text_layer(item, i, seg["start"], seg["end"], fps, step))
        box0, box1 = seg.get("content_box_start"), seg.get("content_box_end")
        if kind == "graphic" and not inside and box0 and seg.get("max_coverage", 1) < .6:
            colour = (seg.get("foreground_colors") or ["#202020"])[0]
            w0, h0 = box0[2] - box0[0], box0[3] - box0[1]
            layer = {"kind": "rectangle", "name": "Graphic shape", "size": [max(2, w0), max(2, h0)],
                     "roundness": round(min(w0, h0) / 4, 1), "color": colour, "position": _centre(box0),
                     "note": f"Measured content box; {seg.get('motion', '')}"[:160]}
            if box1 and box1 != box0 and end - start > 2 / fps:
                w1, h1 = box1[2] - box1[0], box1[3] - box1[1]
                layer["keys"] = [{"time": 0, "x": _centre(box0)[0], "y": _centre(box0)[1], "width": w0, "height": h0},
                                 {"time": round(end - start, 4), "x": _centre(box1)[0], "y": _centre(box1)[1],
                                  "width": max(2, w1), "height": max(2, h1)}]
            layers.append(layer)
        if not layers:
            layers.append({"kind": "null", "name": "Hold"})
        label = re.sub(r"[^A-Za-z0-9 ]", "", (inside[0]["text"] if inside else kind))[:28].strip() or kind
        section = {"name": f"S{n:02} {label}", "start": start, "seconds": round(end - start, 4),
                   "background": seg.get("background"), "layers": layers[:48],
                   "note": f"Reference {seg['start']:g}-{seg['end']:g} s, {kind}"}
        sections.append(Section.model_validate(section).model_dump(mode="json", exclude_defaults=True))
    build = ProjectBuild(title="Native replica", width=width, height=height,
                         fps=min((24, 25, 30, 60), key=lambda r: abs(r - fps)),
                         seconds=round(float(ref["seconds"]), 3)).model_dump(mode="json", exclude_defaults=True)
    return sections, build
