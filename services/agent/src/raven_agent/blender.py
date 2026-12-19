"""Raven's side of the Blender bridge (D076): find Blender, open it with the bridge loaded, send it bpy scripts."""

from __future__ import annotations

import json
import os
import socket
from pathlib import Path

BRIDGE = Path(__file__).with_name("blender_bridge.py")
TOOL_DESCRIPTION = (
    "Run a short Python script inside the open Blender (opened by Raven) for 3D work: add, move, scale or rotate "
    "objects, edit meshes (bmesh), modifiers, materials and nodes, lights, camera, keyframes. You may use bpy, bmesh, "
    "mathutils, math and random; set `result` to report something back (names, counts, locations). Files, add-ons, "
    "preferences, imports and exports are refused. The user watches it happen; each script is one Ctrl+Z. Never "
    "delete or clear objects, materials or the scene unless the user asked for that. To check animation, call "
    "bpy.context.scene.frame_set(n) and read the object's matrix_world (Blender 5 actions have no .fcurves). If a "
    "check fails, say the result is unconfirmed.")


def _handshake() -> Path:
    return Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "Raven" / "blender-bridge.json"


def executable() -> str | None:
    """The newest installed blender.exe, or None."""
    roots = [Path(os.environ.get(v, "")) / "Blender Foundation" for v in ("ProgramFiles", "ProgramW6432", "LOCALAPPDATA")]
    found = sorted((p for root in roots if root.is_dir() for p in root.glob("*/blender.exe")),
                   key=lambda p: p.parent.name, reverse=True)
    return str(found[0]) if found else None


def launch_args(exe: str) -> list[str]:
    _handshake().unlink(missing_ok=True)  # a stale file would point at a Blender that has since closed
    return [exe, "--python", str(BRIDGE)]


def run(code: str, timeout: float = 30.0) -> dict:
    try:
        info = json.loads(_handshake().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"ok": False, "error": "No Blender opened by Raven is running. Open it with desktop_launch Blender (if "
                                      "the user has Blender open already, ask them to save and close it first)."}
    try:
        with socket.create_connection(("127.0.0.1", int(info["port"])), timeout=timeout) as conn:
            conn.settimeout(timeout)
            conn.sendall(json.dumps({"token": info["token"], "code": code}).encode() + b"\n")
            data = b""
            while not data.endswith(b"\n"):
                chunk = conn.recv(65536)
                if not chunk:
                    break
                data += chunk
        return json.loads(data)
    except (OSError, ValueError, KeyError):
        return {"ok": False, "error": "The Blender Raven opened is not answering (closed, or busy with a dialog)."}
