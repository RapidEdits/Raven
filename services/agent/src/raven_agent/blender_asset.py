"""Build a new asset in an isolated Blender process. The live bridge never gets file access."""
from __future__ import annotations

import json
import re
import subprocess
import tempfile
import time
from pathlib import Path
from uuid import uuid4

from . import blender

DESCRIPTION = """Model a NEW game prop in real background Blender. Call directly without focus/launch. Supply complete
Python modeling code for an empty scene (bpy, bmesh, math, mathutils, random already present, same restrictions as
desktop_blender). No files, clearing, saving, rendering or exporting in your code. Raven repairs geometry, unwraps,
packs textures, saves .blend, exports .glb, reimports and renders both sides automatically. On error fix code and retry.
Use closed meshes and Principled materials. For arbitrary meshes use bpy (metres) and automatic smart UVs.
For a detailed round or polygonal solid use these built-in functions instead, no bpy needed:
lathe(profile, segments=96, sides=0, inset=0) creates a solid from your list of (radius,z) pairs in MILLIMETRES,
starting on the bottom near centre, out across bottom, up the perimeter, then inward across top. Positive radii only,
no centre points, no closing segment. Include bevels and a vertical widest wall straddling z=0. One lathe per asset.
sides adds softly rounded facets, inset is the radial reduction in mm halfway along each side. Use multiples of sides.
Design its PBR surface with these functions. Coordinates on EACH face are -100..100, radius 100, centre (0,0), Y up.
finish(radius, 'RRGGBB', roughness=0.32, metallic=1.0) fills a concentric disk on both faces, largest first (100
includes edge). mill(count, groups=1) adds edge grooves, groups>1 alternates grooved and smooth edge panels.
Use motif(face,x,y,radius,style) for detailed engraved artwork; styles: crown, rose (double Tudor rose), rosette,
star, sun, compass. beads(face,radius,count,bead_radius) adds a decorative border.
Use face='front' or 'back' or 'both' as FIRST positional argument of every drawing function:
text(face, x, y, height, 'words'), arc(face, radius, start_degrees, end_degrees, height, 'words') clockwise from
12 o'clock, decreasing angles for upright bottom text. ring(face, radius, width), dot(face,x,y,radius),
line(face, [(x,y),...], width), polygon(face, [(x,y),...]). All draw raised metal relief. Compose rich legible
distinct designs with custom motifs, ornamental borders, fitted text and negative space. Use Python loops and math.
Return the verified file paths and measurements. No need to open Blender or ask the user to run anything."""


def radial(goal: str) -> bool:
    return bool(re.search(r"\b(coin|medallion|medal|poker chip|challenge token|round badge|coaster)\b", goal, re.I))


def guidance(goal: str) -> str:
    if not radial(goal):
        return ""
    return """
For this relief asset use desktop_blender_asset. Write a detailed design using ONLY the lathe and drawing functions
below, Python lists, loops and math. Do not use bpy or bmesh primitives. These functions already exist in the
worker. Design a proper cross section with raised lip, recessed fields, chamfers, layered artwork on both faces
and a textured perimeter. Keep the centre clear for the main motif. Build recognizable silhouettes from multiple
polygons, dots, curves and nested outlines. Space letters so they don't overlap the motifs or rim. Text height is
in radius units. Reserve the outer annulus for legends and borders. Don't substitute placeholders for symbols.
Use motif() calls for requested pictorial symbols (never write their names as labels), beads for fine borders,
arc for curved inscriptions. Use generous sizing for the main motifs. Space circles by at least the sum of their radii.
finish(100,...) covers the whole asset and finish(smaller_radius,...) overlays the inner disk using percentages,
NOT mm. For two metals leave room for the legends on the outer band. Use fine milling (over 100 ridges).
For softly rounded edges use inset around half the regular polygon sagitta (radius*(1-cos(pi/sides))).
For brushed metal use roughness 0.30 to 0.38. For a short inscription use an arc of 100 to 150 degrees
centred at the top or bottom. A denomination should be prominent, about 25 to 35 units high.
Budget triangles as 2 * segments * number of profile pairs. A full diameter equals twice the largest radius.
""" + DESCRIPTION + "\n"


def check_brief(goal, result):
    """Reject measurable misses before publishing any files."""
    limit = re.search(r"(under|below|at most|up to|maximum of)\s+([\d,]+)\s*(?:tris|triangles)\b", goal, re.I)
    if limit:
        cap = int(limit[2].replace(",", "")) - int(limit[1].lower() in ("under", "below"))
        if result["triangles"] > cap:
            raise ValueError(f"Built {result['triangles']} triangles. Reduce segments to fit {cap}.")
    if not radial(goal):
        return
    for label, axis in (("across|diameter|wide", 0), ("thick(?:ness)?", 2)):
        match = re.search(rf"(\d+(?:\.\d+)?)\s*mm\s*(?:{label})\b", goal, re.I)
        if match:
            got = result["dimensions_mm"][axis]
            if abs(got - float(match[1])) > .01:
                raise ValueError(f"Got {got} mm instead of {match[0]}. Correct the profile and retry.")


def check_art(goal, commands):
    """Give the author a specific correction before spending time on an unusable render."""
    if not radial(goal):
        return
    finishes = [c[1] for c in commands if c[0] == "finish"]
    if not finishes or max(finishes) != 100:
        raise ValueError("Start with finish(100, outer_colour). Inner finish radii are percentages, not mm.")
    if re.search(r"\bsilver\b", goal, re.I) and re.search(r"\b(brass|gold)\b", goal, re.I) and len(set(finishes)) < 2:
        raise ValueError("The brief needs two regions. Add a smaller finish disk for the inner metal.")
    kinds = {c[0] for c in commands}
    if "mill" not in kinds and re.search(r"\bmilled\b", goal, re.I):
        raise ValueError("Use mill(count, groups) to make the requested edge grooves.")
    if "arc" not in kinds and "curved lettering" in goal.lower():
        raise ValueError("Use arc for the requested curved lettering.")
    for command in commands:
        if command[0] in ("text", "arc") and str(command[-1]).lower() in ("crown", "rose", "tudor rose"):
            raise ValueError("Use motif(face,x,y,radius,style) to draw the symbol, not its name as text.")


def _wait(process, work, stop, report, deadline, goal):
    from .asset_surface import bake, layout

    baked = False
    while process.poll() is None:
        if stop():
            raise InterruptedError("Build interrupted before publication.")
        if time.monotonic() > deadline:
            raise TimeoutError("Blender took too long. Simplify the model and retry.")
        if not baked and (work / "surface.json").exists():
            report("Baking relief and materials")
            commands = json.loads((work / "surface.json").read_text("utf8"))
            check_art(goal, commands)
            changes = layout(commands)
            (work / "layout.json").write_text(json.dumps(changes), encoding="utf8")
            bake(commands, work, stop)
            (work / "ready").touch()
            baked = True
            report("Checking UVs and exporting")
        if (work / "rendering").exists():
            report("Rendering the exported model")
            (work / "rendering").unlink()
        time.sleep(.15)


def review_image(path):
    """Only the fixed preview returned by the worker is sent, under the screen vision setting."""
    import base64
    import io
    from PIL import Image

    try:
        buf = io.BytesIO()
        with Image.open(path) as im:
            im.thumbnail((1024, 640))
            im.convert("RGB").save(buf, format="JPEG", quality=90)
        return base64.b64encode(buf.getvalue()).decode("ascii")
    except OSError:
        return None


def build(name, code, stop, report, *, root=None, goal=""):
    exe = blender.executable()
    if not exe:
        return {"status": "failed", "error": {"code": "blender_missing", "message": "Install Blender to build assets."}}
    slug = re.sub(r"[^a-zA-Z0-9_-]+", "-", name).strip("-_")[:56] or "Model"
    root = root or Path.home() / "Documents" / "Raven" / "Models"
    try:
        if radial(goal) and not re.search(r"\blathe\s*\(", code):
            raise ValueError("Use the built-in lathe(profile, segments, sides, inset) and surface functions instead of bpy primitives. " + guidance(goal)[:690])
        root.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=root, prefix=".raven-") as tmp:
            work = Path(tmp)
            (work / "design.py").write_text(code, encoding="utf8")
            (work / "output").mkdir()
            if stop():
                raise InterruptedError("Build interrupted.")
            report("Modeling in Blender")
            cmd = [exe, "--background", "--factory-startup", "--disable-autoexec", "--python-exit-code", "1",
                   "--python", str(Path(__file__).with_name("asset_worker.py")), "--", tmp]
            with subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                  creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)) as proc:
                try:
                    _wait(proc, work, stop, report, time.monotonic() + 150, goal)
                finally:
                    if proc.poll() is None:
                        proc.kill()
            if (work / "error.txt").exists():
                raise ValueError((work / "error.txt").read_text("utf8")[:900])
            if proc.returncode or not (work / "verified.json").is_file():
                raise ValueError(f"Blender exited ({proc.returncode}) before verification. Simplify the design.")
            result = json.loads((work / "verified.json").read_text("utf8"))
            if (work / "layout.json").exists():
                result["repairs"].extend(json.loads((work / "layout.json").read_text("utf8")))
            check_brief(goal, result)
            out = work / "output"
            names = ("model.blend", "model.glb", "preview.png")
            if not all((out / n).stat().st_size > 0 for n in names):
                raise ValueError("Empty export.")
            (out / "design.py").write_text(code, encoding="utf8")
            (out / "checks.json").write_text(json.dumps(result, indent=2), encoding="utf8")
            dest = root / f"{slug}-{uuid4().hex[:10]}"
            if stop():
                raise InterruptedError("Build interrupted before publication.")
            out.rename(dest)
            return {"status": "succeeded", **result, "files": [str(dest / n) for n in names]}
    except (OSError, ValueError, TypeError, ArithmeticError, KeyError, IndexError, AttributeError) as exc:
        return {"status": "failed", "error": {"code": "asset_build", "message": str(exc)[:1000]}}
