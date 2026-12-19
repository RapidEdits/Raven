"""Live ExtendScript in the running After Effects (D077): the model's script runs in the window the user watches, as one
undo group, and its `result` comes back. Like Blender's bridge (D076), the script is checked first: no files, shell,
network, eval, saving, rendering, preferences or other scripts, and deleting is left to the user."""

from __future__ import annotations

import re
import subprocess
import tempfile
import time
import uuid
from pathlib import Path
from urllib.parse import unquote

from .motion_graphics import MotionError, _after_effects_dir, _after_effects_window

TOOL_DESCRIPTION = (
    "Run a short ExtendScript (ES3 JavaScript) in the open After Effects for motion and editing work: compositions, "
    "layers, text, shapes, solids, keyframes, easing, effects, masks, expressions on properties, trims and timing, "
    "through `app.project`. Set `result` to report back (names, counts, times). Files, imports, saving, rendering, "
    "the shell, preferences and other scripts are refused; deleting (.remove()) is left to the user. The user watches "
    "it happen; each script is one undo step. Keyframe times are in seconds. Check the result in the next frames. "
    "Do a whole build in one script and keep references to what you create (var comp = ...addComp(...)); later, find "
    "items by looping app.project.item(i) and comparing .name, never by guessing an index. Text is centred by its "
    "Anchor Point and Position; sourceRectAtTime can be zero right after creation. A solid's colour is "
    "layer.source.mainSource.color.")

# Names that reach files, the shell, the network, other code, saving, rendering or preferences.
BANNED = {"File", "Folder", "system", "callSystem", "Socket", "eval", "Function", "evalFile", "executeCommand",
          "BridgeTalk", "ExternalObject", "XMPMeta", "XMPFile", "include", "includepath", "save", "saveAs",
          "saveWithDialog", "close", "open", "importFile", "importFileWithDialog", "importPlaceholder", "renderQueue",
          "render", "quit", "exit", "scheduleTask", "cancelTask", "preferences", "settings", "setPrefAsLong",
          "setPrefAsString", "setPrefAsBool", "setPrefAsFloat", "getPrefAsLong", "this", "constructor", "prototype",
          "callee", "caller", "arguments", "watch", "unwatch", "global", "setTimeout", "openDlg", "saveDlg",
          "selectDlg", "Window", "ScriptUI", "app.newProject", "newProject", "openFast", "reduceProject",
          "consolidateFootage", "removeUnusedFootage", "purge", "setDefaultImportFolder", "autoFixExpressions",
          "executeScript", "doScript", "isoLanguage", "outputModule", "outputModules", "replaceWithPlaceholder",
          "setProxy", "setProxyWithPlaceholder", "file"}
DELETES = {"remove"}
NEEDS_USER = "needs_user: "
_STRING = re.compile(r'"(?:\\.|[^"\\\n])*"|\'(?:\\.|[^\'\\\n])*\'')
_COMMENT = re.compile(r"//[^\n]*|/\*.*?\*/", re.S)


def check(code: str) -> str | None:
    """Why this script may not run, or None."""
    if len(code) > 20000:
        return "The script is longer than 20,000 characters."
    if "$" in _STRING.sub('""', code) or "#" in _STRING.sub('""', code) or "@include" in code:
        return "$, # and @include are not available to Raven's After Effects scripts."
    bare = _STRING.sub('""', _COMMENT.sub(" ", code))
    words = set(re.findall(r"[A-Za-z_]\w*", bare))
    if hit := sorted(words & DELETES):
        return (NEEDS_USER + f"the script deletes something (.{hit[0]}()). Raven does not delete in After Effects: ask "
                "the user to delete it themselves, or do the task without deleting.")
    if hit := sorted(words & BANNED):
        return f"{hit[0]} is outside what Raven may do in After Effects (files, shell, saving, rendering, other code)."
    if any(w.startswith("__") for w in words):
        return "Names starting with __ are not allowed."
    # Computed member access built from strings (obj["sys" + "tem"]) would bypass the names above.
    for inside in re.findall(r"\[([^\[\]]*)\]", _COMMENT.sub(" ", code)):
        if _STRING.search(inside) or "+" in inside:
            return "Use dot access or a numeric index; [\"name\"] and built-up names in brackets are not allowed."
    return None


def _wrap(code: str, out: Path) -> str:
    # The checked script runs inside a function (its `var`s stay local) and one undo group. Only this trusted wrapper
    # touches a file: the result, percent-encoded, in Raven's temp folder.
    target = out.as_posix()
    return (
        "(function () {\n"
        "  var ravenOut = (function () {\n"
        "    var result;\n"
        "    try {\n"
        "      app.beginUndoGroup('Raven');\n"
        f"{code}\n"
        "      ;app.endUndoGroup();\n"
        "      return 'ok\\n' + encodeURIComponent(result === undefined || result === null ? '' : String(result));\n"
        "    } catch (e) {\n"
        "      try { app.endUndoGroup(); } catch (e2) {}\n"
        "      return 'error\\n' + encodeURIComponent(e.toString() + (e.line ? ' (line ' + (e.line - 5) + ')' : ''));\n"
        "    }\n"
        "  })();\n"
        f"  var f = new File('{target}'); f.encoding = 'UTF-8'; f.open('w'); f.write(ravenOut); f.close();\n"
        "})();\n")


def run(code: str, timeout: float = 30.0) -> dict:
    if reason := check(code):
        return {"ok": False, "error": reason}
    try:
        install = _after_effects_dir()
    except MotionError as exc:
        return {"ok": False, "error": exc.message if hasattr(exc, "message") else str(exc)}
    if not _after_effects_window():
        return {"ok": False, "error": "After Effects is not open. Open it with desktop_launch After Effects first."}
    folder = Path(tempfile.gettempdir()) / "raven-ae"
    folder.mkdir(exist_ok=True)
    tag = uuid.uuid4().hex
    script, out = folder / f"{tag}.jsx", folder / f"{tag}.txt"
    script.write_text(_wrap(code, out), encoding="utf-8")
    try:
        subprocess.run([str(install / "AfterFX.com"), "-r", str(script)], timeout=15, capture_output=True,
                       creationflags=subprocess.CREATE_NO_WINDOW)
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline and not out.exists():
            time.sleep(0.15)
        if not out.exists():
            return {"ok": False, "error": "After Effects did not run the script in time (a dialog may be open, or "
                                          "'Allow Scripts to Write Files' is off in its Scripting preferences)."}
        time.sleep(0.05)
        status, _, body = out.read_text(encoding="utf-8").partition("\n")
        return {"ok": status == "ok", ("result" if status == "ok" else "error"): unquote(body)[:4000]}
    except (OSError, subprocess.SubprocessError) as exc:
        return {"ok": False, "error": f"After Effects could not be reached ({type(exc).__name__})."}
    finally:
        script.unlink(missing_ok=True)
        out.unlink(missing_ok=True)
