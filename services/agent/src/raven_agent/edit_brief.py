"""Read explicit edit instructions from the user's own words and hold plans to them.

The model chooses most edit decisions, but explicit user timestamps, ordering and titles are facts from the
request. Raven parses them deterministically and rejects a plan that changes them, so the model cannot replace a
user's pick with its own.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

_CLIP = r"clip[\s_#-]*0*(\d{1,2})"
_TIME = r"(\d{1,2}:\d{2}(?::\d{2})?(?:\.\d+)?|\d+(?:\.\d+)?\s*(?:s|sec|secs|seconds)?)"
_RANGE = rf"{_TIME}\s*(?:-|–|—|to|until|through)\s*{_TIME}"


def _seconds(text: str) -> float:
    text = re.sub(r"[a-z\s]", "", text.lower())
    parts = [float(p) for p in text.split(":")]
    total = 0.0
    for part in parts:
        total = total * 60 + part
    return total


@dataclass
class Brief:
    ranges: list[tuple[str, float, float]] = field(default_factory=list)
    first: str | None = None
    last: str | None = None
    order: list[tuple[str, str]] = field(default_factory=list)
    title: str | None = None
    wants_title: bool = False
    effects: list[str] = field(default_factory=list)
    seconds: float | None = None

    def empty(self) -> bool:
        return not (self.ranges or self.first or self.last or self.order or self.title or self.wants_title
                    or self.seconds)

    def describe(self) -> str:
        lines = []
        for clip, a, b in self.ranges:
            lines.append(f"- The user explicitly chose {clip} from {a:g} s to {b:g} s. Use exactly that source range.")
        if self.first:
            lines.append(f"- Start the edit with {self.first}.")
        if self.last:
            lines.append(f"- End the edit with {self.last}.")
        for a, b in self.order:
            lines.append(f"- {a} must come before {b}.")
        if self.title:
            lines.append(f"- Opening title text: {self.title!r}.")
        elif self.wants_title:
            lines.append("- Show an opening title.")
        if self.seconds:
            lines.append(f"- Target length about {self.seconds:g} s.")
        if self.effects:
            lines.append("- Requested treatments: " + ", ".join(self.effects) + ".")
        return "\n".join(lines)


EFFECT_WORDS = {
    "slow-mo": r"slow[\s-]*mo(?:tion)?", "speed ramp": r"speed[\s-]*ramp", "fast cuts": r"fast cuts?|quick cuts?",
    "zoom": r"zoom|punch[\s-]*in", "dip to black": r"dip(?:s)? to black|fade(?:s)? (?:to|through) black",
    "beat sync": r"(?:sync|cut|time)\w*\s+(?:it\s+)?(?:to|on|with)\s+the\s+(?:beat|music)|beat[\s-]*sync",
    "dissolve": r"dissolve|crossfade", "whip": r"whip", "title": r"\btitle\b", "caption": r"caption|lower third",
    "shake": r"(?:camera|screen)[\s-]*shake|\bshake",
    "flash": r"\bflash(?:es)?\b",
    "beat pulse": r"pulse|(?:bump|bounce|throb)\w*\s+(?:on|to|with)\s+(?:the|each|every)\s+beat",
    "pop text": r"\bpop(?:s|ping)?\b(?:[\s-]*in)?",
    "motion blur": r"motion[\s-]*blur",
    "color grade": r"colou?r[\s-]*(?:grad\w*|correct\w*)|\bgrad(?:e|ing)\b",
    "vignette": r"vignett",
}


# "a 30-second piece", "45 seconds long", "2-minute recap": a requested runtime, not a timestamp.
_LENGTH = (r"\b(\d+(?:\.\d+)?)[\s-]*(second|sec|minute|min)s?\b[\s-]*(?:long\b|(?:[a-z]+\s+){0,2}"
           r"(?:piece|edit|cut|video|montage|reel|trailer|promo|sequence|recap|highlight))")


def parse(text: str, clip_ids: set[str] | None = None) -> Brief:
    brief = Brief()
    lowered = text.lower()

    def clip_id(number: str) -> str | None:
        cid = f"clip_{int(number):02}"
        return cid if clip_ids is None or cid in clip_ids else None

    # A full stop ends a clause only before a space or the end, so "0:07.5" stays one timestamp.
    for sentence in re.split(r"\.(?=\s|$)|[;\n]|,\s*(?=(?:then|and)\b)", lowered):
        clips = [(m.start(), clip_id(m.group(1))) for m in re.finditer(_CLIP, sentence)]
        for match in re.finditer(_RANGE, sentence):
            a, b = _seconds(match.group(1)), _seconds(match.group(2))
            if b <= a or not clips:
                continue
            # The nearest clip mention in the same clause names the source.
            nearest = min(clips, key=lambda c: abs(c[0] - match.start()))[1]
            if nearest and (nearest, a, b) not in brief.ranges:
                brief.ranges.append((nearest, a, b))
    if m := re.search(rf"(?:start|open|begin|kick off)\w*\s+(?:the\s+(?:edit|video|montage)\s+)?with\s+{_CLIP}", lowered):
        brief.first = clip_id(m.group(1))
    if m := re.search(rf"(?:end|finish|close)\w*\s+(?:the\s+(?:edit|video|montage)\s+)?(?:on|with)\s+{_CLIP}", lowered):
        brief.last = clip_id(m.group(1))
    for m in re.finditer(rf"{_CLIP}\s+(?:before|then|followed by|and then)\s+{_CLIP}", lowered):
        pair = (clip_id(m.group(1)), clip_id(m.group(2)))
        if all(pair) and pair not in brief.order:
            brief.order.append(pair)  # type: ignore[arg-type]
    if m := re.search(r"\btitle\b[^\"“']{0,30}[\"“']([^\"”']{1,56})[\"”']", text, flags=re.I):
        brief.title = m.group(1).strip()
    brief.wants_title = bool(re.search(r"\btitle\b", lowered)) and not re.search(r"\bno title\b", lowered)
    brief.effects = [name for name, pattern in EFFECT_WORDS.items() if re.search(pattern, lowered)]
    if m := re.search(_LENGTH, lowered):
        brief.seconds = float(m.group(1)) * (60 if m.group(2).startswith("min") else 1)
    return brief


def check(plan, brief: Brief, fps_unit: tuple[int, int]) -> list[str]:
    """Return honored constraints, or raise ValueError naming the first violated one."""
    fps, unit = fps_unit
    honored = []
    cuts = plan.cuts
    tolerance = 2  # frames

    def frames(cut) -> tuple[int, int]:
        return cut.start * unit, cut.end * unit

    for clip, a, b in brief.ranges:
        want = (round(a * fps), round(b * fps))
        if not any(c.clip == clip and abs(frames(c)[0] - want[0]) <= tolerance and abs(frames(c)[1] - want[1]) <= tolerance
                   for c in cuts):
            raise ValueError(f"The user asked for {clip} from {a:g} s to {b:g} s (frames {want[0]}-{want[1]} at "
                             f"{fps} fps). Include exactly that source range as one cut.")
        honored.append(f"{clip} {a:g}-{b:g} s")
    if brief.first and cuts[0].clip != brief.first:
        raise ValueError(f"The user asked to start with {brief.first}.")
    if brief.first:
        honored.append(f"starts with {brief.first}")
    if brief.last and cuts[-1].clip != brief.last:
        raise ValueError(f"The user asked to end with {brief.last}.")
    if brief.last:
        honored.append(f"ends with {brief.last}")
    order = [c.clip for c in cuts]
    for a, b in brief.order:
        if a not in order or b not in order or order.index(a) > order.index(b):
            raise ValueError(f"The user asked for {a} before {b}.")
        honored.append(f"{a} before {b}")
    if brief.seconds:
        from .editorial import output_frames

        total = sum(output_frames(cut, unit) for cut in cuts)
        if abs(total - brief.seconds * fps) > max(fps, .2 * brief.seconds * fps):
            want = round(brief.seconds * fps)
            fix = (f"With fps set, start and end are frames: multiply seconds by {fps}." if total * 5 < want
                   else f"{'Add' if total < want else 'Remove'} about {abs(want - total)} frames across the cuts.")
            raise ValueError(f"The user asked for about {brief.seconds:g} s ({want} frames at {fps} fps); this plan "
                             f"runs {total / fps:.2f} s ({total} frames). {fix}")
        honored.append(f"about {brief.seconds:g} s long")
    if brief.title is not None:
        if not plan.title_card or (plan.title_text or plan.title) != brief.title:
            raise ValueError(f"The user asked for the opening title {brief.title!r}. Set title_text to it.")
        honored.append("opening title text")
    return honored


def snap_to_beats(cuts: list[dict], beats: list[int], *, unit: int, clip_frames: dict[str, int],
                  tolerance: int) -> tuple[list[dict], list[dict]]:
    """Move unlocked seams onto the nearest beat by trimming or extending the outgoing shot's source end.

    cuts are plain dicts of NativeCut fields; beats are output frame numbers. Returns new cuts and a report.
    """
    out = [dict(c) for c in cuts]
    report = []
    cursor = 0
    for i, cut in enumerate(out):
        length = cut.get("out_frames") or (cut["end"] - cut["start"]) * unit
        seam = cursor + length
        cursor = seam
        if i == len(out) - 1 or not beats:
            continue
        nearest = min(beats, key=lambda b: abs(b - seam))
        delta = nearest - seam
        # Only the outgoing shot's source end moves, so a locked incoming range keeps its exact frames.
        movable = not cut.get("locked") and not cut.get("speed") and not cut.get("frames") and unit == 1
        if delta == 0 or abs(delta) > tolerance or not movable:
            report.append({"seam_frame": seam, "beat_frame": nearest, "moved": 0,
                           "kept": "on beat" if delta == 0 else "outside tolerance" if abs(delta) > tolerance
                           else "locked or retimed shot"})
            continue
        new_end = cut["end"] + delta
        if new_end - cut["start"] < 6 or new_end > clip_frames.get(cut["clip"], 0):
            report.append({"seam_frame": seam, "beat_frame": nearest, "moved": 0, "kept": "not enough source"})
            continue
        cut["end"] = new_end
        if cut.get("out_frames"):
            cut["out_frames"] += delta
        cursor += delta
        report.append({"seam_frame": seam + delta, "beat_frame": nearest, "moved": delta})
    return out, report
