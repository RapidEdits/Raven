"""What a task did, in plain words, from the actions it recorded (D087)."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from urllib.parse import parse_qs, urlparse

# Looking around happens between nearly every step, so it is not a step the user would count.
QUIET = ("desktop_observe", "desktop_windows", "desktop_see", "observe_page", "scroll_page", "wait_for", "expand_region",
         "read_editing_skill", "motion_section", "record_findings")
SAID = ("you said: ", "user approved: ", "user denied: ")
FIXED = {
    "desktop_check_text": "Checked the result", "desktop_verify_text": "Checked the text", "desktop_show": "Pointed at it",
    "desktop_annotate": "Marked the screen", "desktop_hand_over": "Handed a step to you", "request_approval": "Asked for your approval",
    "desktop_ae_script": "Edited in After Effects", "desktop_blender": "Edited in Blender",
    "desktop_blender_asset": "Built the Blender asset", "extract_table": "Read a table", "read_document": "Read the document",
    "create_document": "Made the document", "edit_table": "Edited the table", "gmail_read": "Read the email",
}
EXCEL = {"read": "Read the sheet", "write": "Filled in {range}", "replace": "Replaced “{find}” in {range}",
         "format": "Formatted {range}", "sort": "Sorted by column {column}", "filter": "Filtered column {column}",
         "insert": "Inserted {range}", "add_sheet": "Added the sheet “{name}”", "rename_sheet": "Renamed a sheet to “{name}”",
         "show_sheet": "Opened the sheet “{name}”", "chart": "Made a chart from {range}", "new_workbook": "Started a new workbook",
         "save": "Saved the workbook", "undo": "Took back the last change"}
MOUSE = {"click": "Clicked", "double_click": "Double-clicked", "right_click": "Right-clicked", "drag": "Dragged",
         "scroll": "Scrolled", "hover": "Pointed at something"}


def _short(text: Any, size: int = 60) -> str:
    text = " ".join(str(text or "").split())
    return text if len(text) <= size else text[: size - 1].rstrip() + "…"


def _place(url: Any) -> str:
    """A search is named by its words, any other page by its site."""
    parts = urlparse(str(url or ""))
    host = (parts.hostname or "").removeprefix("www.")
    query = parse_qs(parts.query)
    words = next((query[k][0] for k in ("q", "search_query") if query.get(k)), "")
    return f"{host} for “{_short(words)}”" if host and words else host or _short(url) or "a page"


def _target(target: Any) -> str:
    target = str(target or "")
    return f" “{_short(target[6:].split(' (')[0], 40)}”" if target.startswith("label:") else ""


def _did(tool: str, a: dict[str, Any]) -> str:
    if tool in ("desktop_launch", "launch"):
        return f"Opened {_short(a.get('app')) or 'an app'}"
    if tool in ("desktop_focus", "focus"):
        return f"Switched to {_short(a.get('app')) or 'the window'}"
    if tool in ("desktop_open_url", "open_url", "navigate"):
        place = _place(a.get("url"))
        return f"Searched {place}" if " for “" in place else f"Opened {place}"
    if tool in ("desktop_type", "type", "fill_element"):
        return f"Typed “{_short(a.get('text'))}”"
    if tool in ("desktop_key", "key"):
        return f"Pressed {_short(a.get('keys')) or 'a key'}"
    if tool == "desktop_excel":
        if a.get("action") == "replace" and not a.get("replace_with"):
            return f"Removed “{_short(a.get('find'), 40)}” in {_short(a.get('range'), 20)}"
        return EXCEL.get(str(a.get("action")), "Worked in Excel").format(
            **{k: _short(a.get(k) or "the sheet", 40) for k in ("range", "find", "column", "name")})
    if tool == "desktop_mouse":
        return MOUSE.get(str(a.get("action")), "Used the mouse")
    if tool in ("desktop_draw", "draw"):
        count = len(a["shapes"]) if isinstance(a.get("shapes"), list) else 0
        return f"Drew {count} shapes" if count > 1 else "Drew a shape"
    if tool in MOUSE:
        return MOUSE[tool] + _target(a.get("target_id"))
    if tool == "desktop_click":
        return "Clicked" + _target(a.get("target_id"))
    if tool == "click_element":
        return "Clicked in Chrome"
    if tool == "select_option":
        return f"Chose “{_short(a.get('option'))}”"
    if tool in ("show", "blender", "ae_script"):
        return FIXED[f"desktop_{tool}"]
    return FIXED.get(tool) or _short(tool.removeprefix("desktop_").replace("_", " ")).capitalize()


def _plan(steps: Any) -> str:
    said: list[str] = []
    for step in steps if isinstance(steps, list) else []:
        if isinstance(step, dict):
            text = _did(str(step.get("action") or ""), step)
            if not said or said[-1] != text:
                said.append(text)
    if not said:
        return "Ran a few steps"
    rest = [s[0].lower() + s[1:] for s in said[1:4]]
    more = len(said) - 4
    return ", ".join([said[0], *rest]) + (f" and {more} more" if more > 0 else "")


def _why(outcome: dict[str, Any]) -> str:
    """The reason without the advice meant for the model: its first sentence."""
    text = str(outcome.get("why") or (outcome.get("error") or {}).get("message") or "")
    first = _short(text.split(". ")[0], 160).rstrip(".")
    return first + "." if first else "It was only partly done." if outcome.get("status") == "partial" else "It didn't work."


def describe(checkpoints: list[dict], events: list[dict]) -> list[dict[str, Any]]:
    """[{at, text, note, state}] oldest first. state: done, missed, waiting or you (something the user said or decided)."""
    out: list[dict[str, Any]] = []
    missed: dict[str, dict] = {}
    for c in checkpoints:
        if c["kind"] != "after_action" or c["tool"] in QUIET:
            continue
        args, outcome = c["args"] or {}, c["outcome"] or {}
        text = _plan(args.get("steps")) if c["tool"] == "desktop_plan" else _did(c["tool"] or "", args)
        ok = outcome.get("status") in ("succeeded", "waiting")
        again = missed.pop(text, None)
        row = {"at": c["created_at"], "text": f"{text} again" if again else text, "note": None if ok else _why(outcome),
               "state": "waiting" if outcome.get("status") == "waiting" else "done" if ok else "missed"}
        if again and ok:
            row["note"] = "Worked"
        if not ok:
            missed[text] = row
        out.append(row)
    for e in events:
        said = str(e.get("reason") or "")
        prefix = next((p for p in SAID if said.startswith(p)), None) if e["kind"] == "step" else None
        if prefix:
            words = {"you said: ": "You said", "user approved: ": "You approved", "user denied: ": "You skipped"}[prefix]
            out.append({"at": e["created_at"], "text": f"{words} “{_short(said[len(prefix):], 120)}”", "note": None, "state": "you"})
    return sorted(out, key=lambda r: r["at"])


def seconds(start: str, end: str) -> int:
    return max(0, round((datetime.fromisoformat(end) - datetime.fromisoformat(start)).total_seconds()))
