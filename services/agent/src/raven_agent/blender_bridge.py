"""Runs inside Blender (loaded with ``blender --python blender_bridge.py``). Self-contained: Blender's Python cannot
import Raven.

Raven sends short bpy scripts over a loopback socket with a per-launch token. Each script is checked here, where it
runs, then executed on Blender's main thread with only bpy, bmesh, mathutils, math and random available, and becomes
one undo step, so the user can press Ctrl+Z on anything Raven did. No file, shell, network, add-on or preference
access (D076)."""

import ast
import json
import math
import os
import queue
import random
import secrets
import socket
import threading
import traceback

import bmesh
import bpy
import mathutils

MODULES = {"bpy": bpy, "bmesh": bmesh, "mathutils": mathutils, "math": math, "random": random}
BANNED_NAMES = {"eval", "exec", "compile", "open", "__import__", "globals", "locals", "vars", "getattr", "setattr",
                "delattr", "input", "breakpoint", "exit", "quit", "memoryview", "type", "object", "super", "help"}
# bpy areas that reach files, other code, add-ons, preferences or the rest of the PC.
BANNED_ATTRS = {"wm", "script", "preferences", "extensions", "file", "utils", "app", "libraries", "texts", "text",
                "console", "ui", "path", "ops_module", "import_scene", "export_scene", "import_mesh", "export_mesh",
                "import_curve", "import_image", "export_anim", "filepath", "filepath_raw", "save", "save_as",
                "handlers", "driver_namespace", "screenshot", "render_write", "write_still", "image_save",
                "save_render", "unpack", "pack", "reload", "external_edit", "open_mainfile", "addon_utils", "open", "load",
                "expression", "msgbus", "context_override", "temp_override"}
SAFE_BUILTINS = {name: __builtins__[name] if isinstance(__builtins__, dict) else getattr(__builtins__, name)
                 for name in ("abs", "all", "any", "bool", "dict", "enumerate", "float", "int", "isinstance", "len",
                              "list", "max", "min", "print", "range", "reversed", "round", "set", "sorted", "str",
                              "sum", "tuple", "zip", "Exception", "ValueError", "KeyError", "IndexError", "RuntimeError",
                              "TypeError", "True", "False", "None") if name not in ("True", "False", "None")}


# Deleting waits for the user (a Raven rule): objects, data blocks and scenes are never removed by a script. Deleting
# vertices or faces inside a mesh with bmesh.ops is modelling, so it stays allowed.
DELETES = {"delete", "remove", "unlink", "clear", "batch_remove", "delete_hierarchy", "keyframe_delete", "purge",
           "orphans_purge"}
NEEDS_USER = "needs_user: "


def _root(node: ast.AST) -> str | None:
    while isinstance(node, (ast.Attribute, ast.Call, ast.Subscript)):
        node = node.func if isinstance(node, ast.Call) else node.value
    return node.id if isinstance(node, ast.Name) else None


def check(code: str) -> str | None:
    """Why this script may not run, or None. Called again on Raven's side for an early answer."""
    if len(code) > 20000:
        return "The script is longer than 20,000 characters."
    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        return f"Python syntax error on line {exc.lineno}: {exc.msg}"
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            names = [node.module] if isinstance(node, ast.ImportFrom) else [a.name for a in node.names]
            if any((n or "").split(".")[0] not in MODULES for n in names):
                return "Only bpy, bmesh, mathutils, math and random can be imported."
        elif isinstance(node, ast.Name) and node.id in BANNED_NAMES:
            return f"{node.id} is not available to Raven's Blender scripts."
        elif isinstance(node, ast.Attribute) and node.attr in DELETES and _root(node) != "bmesh":
            return (NEEDS_USER + f"the script deletes something (.{node.attr}). Raven does not delete in Blender: ask the "
                    "user to delete it themselves, or do the task without deleting.")
        elif isinstance(node, ast.Attribute) and (node.attr.startswith("_") or node.attr in BANNED_ATTRS):
            return f".{node.attr} is outside what Raven may do in Blender (files, add-ons, preferences, other code)."
        elif isinstance(node, (ast.Global, ast.Nonlocal, ast.AsyncFunctionDef, ast.Await)):
            return "global, nonlocal and async code are not allowed."
        elif isinstance(node, ast.keyword) and node.arg in BANNED_ATTRS:
            return f"{node.arg}= is outside what Raven may do in Blender (files and other code)."
        elif isinstance(node, ast.Constant) and isinstance(node.value, str) and (
                node.value.startswith("_") or "__" in node.value):
            return "Strings with double underscores (or starting with one) are not allowed."
    return None


def _import(name, globals=None, locals=None, fromlist=(), level=0):
    if level or name.split(".")[0] not in MODULES:
        raise ImportError(f"{name} is not available")
    module = MODULES[name.split(".")[0]]
    for part in name.split(".")[1:] if fromlist else ():
        module = getattr(module, part)
    return module


def run(code: str, helpers=None) -> dict:
    if reason := check(code):
        return {"ok": False, "error": reason}
    scope = {"__builtins__": {**SAFE_BUILTINS, "__import__": _import}, **MODULES, **(helpers or {})}
    printed: list[str] = []
    scope["__builtins__"]["print"] = lambda *a, **k: printed.append(" ".join(str(x) for x in a))
    try:
        exec(compile(code, "<raven>", "exec"), scope)
        try:
            bpy.ops.ed.undo_push(message="Raven")  # one Ctrl+Z undoes the whole script
        except RuntimeError:
            pass
        result = scope.get("result")
        return {"ok": True, "result": None if result is None else str(result)[:4000], "printed": "\n".join(printed)[-4000:]}
    except Exception as exc:  # the model's script failed; report it so the model can fix it
        line = next((f.lineno for f in reversed(traceback.extract_tb(exc.__traceback__)) if f.filename == "<raven>"), None)
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"[:1000] + (f" (line {line})" if line else ""),
                "printed": "\n".join(printed)[-2000:]}


jobs: "queue.Queue[tuple[str, dict, threading.Event]]" = queue.Queue()


def _pump():
    """Runs on Blender's main thread: bpy is not safe from other threads."""
    while not jobs.empty():
        code, reply, done = jobs.get()
        reply.update(run(code))
        done.set()
    return 0.05


def _serve(server: socket.socket, token: str) -> None:
    while True:
        conn, _ = server.accept()
        with conn:
            try:
                conn.settimeout(30)
                data = b""
                while not data.endswith(b"\n"):
                    chunk = conn.recv(65536)
                    if not chunk:
                        break
                    data += chunk
                request = json.loads(data)
                if not secrets.compare_digest(str(request.get("token", "")), token):
                    reply = {"ok": False, "error": "bad token"}
                else:
                    reply, done = {}, threading.Event()
                    jobs.put((str(request.get("code", "")), reply, done))
                    if not done.wait(25):
                        reply = {"ok": False, "error": "Blender did not run the script within 25 s (busy or a modal "
                                                       "dialog is open)."}
                conn.sendall(json.dumps(reply).encode() + b"\n")
            except (OSError, ValueError):
                pass


def start() -> None:
    token = secrets.token_hex(24)
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.bind(("127.0.0.1", 0))
    server.listen(4)
    folder = os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "Raven")
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, "blender-bridge.json"), "w", encoding="utf-8") as f:
        json.dump({"port": server.getsockname()[1], "token": token, "pid": os.getpid()}, f)
    threading.Thread(target=_serve, args=(server, token), daemon=True).start()
    bpy.app.timers.register(_pump, first_interval=0.5, persistent=True)


if __name__ == "__main__":
    start()
