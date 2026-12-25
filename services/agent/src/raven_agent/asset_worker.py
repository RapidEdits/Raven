"""Runs only in a fresh Blender background process. Paths come from the service, never the model."""
import json
import math
import runpy
import struct
import sys
import time
from pathlib import Path

import bmesh
import bpy
from mathutils import Vector


def lathe(profile, segments=96, sides=0, inset=0):
    """Generate a closed surface with two planar islands and one unrolled edge strip."""
    if not 2 <= len(profile) <= 128 or not 8 <= segments <= 512 or not 0 <= sides <= segments:
        raise ValueError("Use 2..128 profile rings, 8..512 segments and sides <= segments.")
    if sides and segments % sides:
        segments = math.ceil(segments / sides) * sides
    rings = []
    for r, z in profile:
        if not 0 <= r <= 100000 or not abs(z) <= 100000:
            raise ValueError("Invalid profile coordinates in mm.")
        if r and (not rings or rings[-1] != (r, z)):
            rings.append((r, z))
    if len(rings) < 2:
        raise ValueError("Need at least two positive radius rings.")
    if rings[0][1] > rings[-1][1]:
        rings.reverse()
    radius = max(r for r, z in rings)
    walls = [i for i, ((r, z), (s, t)) in enumerate(zip(rings, rings[1:])) if r == s == radius and t > z]
    if not walls or not 0 <= inset < radius/2:
        raise ValueError("Include a vertical edge with two consecutive equal maximum radii, increasing Z.")
    lo, hi = min(walls), max(walls)+1
    # Projecting perpendicular ledges onto a face collapses their UVs. Give each a tiny draft.
    for indices in (range(lo-1, -1, -1), range(hi+1, len(rings))):
        for i in indices:
            neighbour = i+1 if i < lo else i-1
            if rings[i][0] == rings[neighbour][0]:
                rings[i] = (rings[i][0] - radius*.003, rings[i][1])
    if any(a[0] >= b[0] for a, b in zip(rings[:lo], rings[1:lo+1])) or any(
            a[0] <= b[0] for a, b in zip(rings[hi:], rings[hi+1:])):
        raise ValueError("Radii must strictly increase up to the widest wall, then strictly decrease for planar UVs.")
    # Blend a circle with an inscribed regular polygon. A cosine wave can make sides concave.
    half = math.pi/sides if sides >= 3 else 0
    blend = min(1, inset/(radius*(1-math.cos(half)))) if half else 0
    mid = (min(z for _, z in rings)+max(z for _, z in rings))/2
    rings = [(r, z-mid) for r, z in rings]
    verts, faces = [], []
    for r, z in rings:
        for i in range(segments):
            a = math.tau*i/segments
            offset = a % (2*half)-half if half else 0
            radial = r*(1-blend*(1-math.cos(half)/math.cos(offset)))
            verts.append((radial*math.cos(a)/1000, radial*math.sin(a)/1000, z/1000))
    for j in range(len(rings)-1):
        for i in range(segments):
            p, q = j*segments+i, j*segments+(i+1)%segments
            faces.append((p, q, q+segments, p+segments))
    top = (len(rings)-1)*segments
    bottom_center = len(verts)
    verts.extend([(0, 0, rings[j][1]/1000) for j in (0, -1)])
    for i in range(segments):
        k = (i+1)%segments
        faces.extend([(bottom_center, k, i), (bottom_center+1, top+i, top+k)])
    mesh = bpy.data.meshes.new("Profile")
    mesh.from_pydata(verts, [], faces)
    obj = bpy.data.objects.new("Model", mesh)
    bpy.context.collection.objects.link(obj)
    uv = mesh.uv_layers.new(name="Atlas")
    for f in mesh.polygons:
        j = f.index//segments
        wall = lo <= j < hi
        front = j >= hi and bottom_center not in f.vertices
        f.use_smooth = wall and blend < .95
        for n, li in enumerate(f.loop_indices):
            x, y, z = verts[mesh.loops[li].vertex_index]
            if wall:
                u = .02+.96*((f.index%segments)+(n in (1, 2)))/segments
                v = .08+.08*(z*1000-rings[lo][1])/(rings[hi][1]-rings[lo][1])
            else:
                u = (.25 if front else .75) + (1 if front else -1)*.235*x*1000/radius
                v = .70+.235*y*1000/radius
            uv.data[li].uv = u, v
    for e in mesh.edges:
        a, b = sorted(e.vertices)
        e.use_seam = (a//segments == b//segments in (lo, hi) or
                      (lo <= a//segments < hi and a%segments == b%segments == 0))
    mesh.update()
    return obj


def surface(work, obj, commands):
    temp = work / "drawing.tmp"
    temp.write_text(json.dumps(commands, allow_nan=False), encoding="utf8")
    temp.rename(work / "surface.json")
    deadline = time.monotonic()+60
    while not (work / "ready").is_file():
        if time.monotonic() > deadline:
            raise TimeoutError("Surface bake timed out.")
        time.sleep(.1)
    mat = bpy.data.materials.new("Relief")
    mat.use_nodes = True
    tree = mat.node_tree
    link = tree.links.new
    bs = tree.nodes.get("Principled BSDF")

    def node(kind, x, y):
        n = tree.nodes.new("ShaderNode"+kind)
        n.location = x, y
        return n

    def image(name, y):
        n = node("TexImage", -800, y)
        n.image = bpy.data.images.load(str(work / (name+".png")))
        if name != "BaseColor":
            n.image.colorspace_settings.name = "Non-Color"
        n.image.pack()
        return n.outputs["Color"]

    link(image("BaseColor", 520), bs.inputs["Base Color"])
    sep = node("SeparateColor", -420, 100)
    link(image("MetalRough", 120), sep.inputs[0])
    link(sep.outputs[1], bs.inputs["Roughness"])
    link(sep.outputs[2], bs.inputs["Metallic"])
    norm = node("NormalMap", -420, -240)
    link(image("Normal", -260), norm.inputs["Color"])
    link(norm.outputs["Normal"], bs.inputs["Normal"])
    obj.data.materials.clear()
    obj.data.materials.append(mat)


def check_mesh(mesh, repairs=None):
    bm = bmesh.new()
    bm.from_mesh(mesh)
    try:
        initial = len(bm.verts), len(bm.edges), len(bm.faces)
        bmesh.ops.remove_doubles(bm, verts=list(bm.verts), dist=1e-8)
        if repairs is not None:
            bmesh.ops.dissolve_degenerate(bm, edges=list(bm.edges), dist=1e-8)
            bmesh.ops.delete(bm, geom=[v for v in bm.verts if not v.link_faces], context="VERTS")
            bmesh.ops.delete(bm, geom=[e for e in bm.edges if not e.link_faces], context="EDGES")
            if initial != (len(bm.verts), len(bm.edges), len(bm.faces)):
                repairs.append("Removed duplicate or loose geometry")
            if any(not e.is_contiguous for e in bm.edges) or bm.calc_volume(signed=True) <= 0:
                repairs.append("Recalculated winding")
            bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))
        bad = sum(not e.is_manifold or not e.is_contiguous for e in bm.edges)
        if bad or not bm.faces or any(not v.is_manifold for v in bm.verts):
            raise ValueError(f"{mesh.name}: {bad} bad edges or disconnected vertices. Use closed solids.")
        if not bm.calc_volume(signed=True) > 0 or any(not f.calc_area() > 1e-14 for f in bm.faces):
            raise ValueError("Invalid volume or degenerate faces. Check profile and normals.")
        if repairs is not None:
            ngons = [f for f in bm.faces if len(f.verts) > 4]
            if ngons:
                bmesh.ops.triangulate(bm, faces=ngons)
                repairs.append("Triangulated large polygons for tangent export")
            bm.to_mesh(mesh)
            mesh.update()
        return sum(len(f.verts)-2 for f in bm.faces)
    finally:
        bm.free()


def check_uv(mesh):
    if not mesh.uv_layers.active:
        return False
    uv = mesh.uv_layers.active.data
    for tri in mesh.loop_triangles:
        a, b, c = [uv[i].uv for i in tri.loops]
        if not all(-1e-6 <= n <= 1.000001 for p in (a, b, c) for n in p) or abs((b-a).cross(c-a)) < 1e-12:
            return False
    return True

def bounds(objects):
    bpy.context.view_layer.update()
    coords = [o.matrix_world @ v.co for o in objects for v in o.data.vertices]
    low = Vector(map(min, zip(*coords)))
    high = Vector(map(max, zip(*coords)))
    return (low+high)/2, high-low


def preview(scene, objects, centre, size, path):
    # Two views of the reimported GLB. Studio geometry is never saved into the asset.
    from mathutils import Matrix
    flat = size.z < max(size.x, size.y)*.5
    scale = 2.25/max(size)
    for obj in objects:
        matrix = Matrix.Scale(scale, 4) @ Matrix.Translation(-centre) @ obj.matrix_world
        other = obj.copy()
        scene.collection.objects.link(other)
        for sign, item in ((-1, obj), (1, other)):
            item.parent = None
            turn = Matrix.Rotation(math.pi if sign > 0 else 0, 4, 'Y' if flat else 'Z')
            item.matrix_world = Matrix.Translation((1.27*sign, 0, 0)) @ turn @ matrix
    bpy.ops.mesh.primitive_plane_add(size=100, location=(0, 0, -.5*scale*size.z-.002))
    mat = bpy.data.materials.new("Backdrop")
    mat.use_nodes = True
    bpy.context.object.data.materials.append(mat)
    p = mat.node_tree.nodes.get("Principled BSDF")
    p.inputs["Base Color"].default_value = (.006, .01, .019, 1)
    p.inputs["Roughness"].default_value = .9
    scene.world.use_nodes = True
    bg = scene.world.node_tree.nodes.get("Background")
    bg.inputs[0].default_value = (.11, .13, .17, 1)

    def aim(obj):
        obj.rotation_euler = (-obj.location).to_track_quat('-Z', 'Y').to_euler()

    for loc, width, height, power, colour in [
            ((-3, 2.8, 4), 4.8, 2.5, 400, (1, .92, .8)), ((3, 1.8, 3), 1.8, 4, 240, (.8, .9, 1)),
            ((.5, -4, .8), 5, .72, 230, (.94, .96, 1)), ((0, 4, 1), 5.6, .4, 210, (1, .82, .66))]:
        bpy.ops.object.light_add(type='AREA', location=loc)
        light = bpy.context.object
        light.data.shape = 'RECTANGLE'
        light.data.size, light.data.size_y = width, height
        light.data.energy, light.data.color = power, colour
        aim(light)
    bpy.ops.object.camera_add(location=(0, -4, 8 if flat else 1.5))
    scene.camera = bpy.context.object
    aim(scene.camera)
    scene.camera.data.type = 'ORTHO'
    scene.camera.data.ortho_scale = 5.35 if flat else 6.1
    scene.render.engine = 'CYCLES'
    scene.cycles.samples = 8
    scene.cycles.use_denoising = True
    scene.cycles.max_bounces = 4
    scene.render.resolution_x, scene.render.resolution_y = 1400, 800
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = 'PNG'
    scene.render.filepath = str(path)
    bpy.ops.render.render(write_still=True)


def build(work):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    if scene.world is None:
        scene.world = bpy.data.worlds.new("Studio")
    scene.unit_settings.system = 'METRIC'
    scene.unit_settings.length_unit = 'MILLIMETERS'
    bridge = runpy.run_path(str(Path(__file__).with_name("blender_bridge.py")))
    commands, profiles, repairs = [], [], []

    def revolve(*args, **kwargs):
        if profiles:
            raise ValueError("Use one lathe per asset.")
        profiles.append(lathe(*args, **kwargs))
        return profiles[0]

    def drawing(kind):
        return lambda *args: commands.append([kind, *args])

    helpers = {key: drawing(key) for key in ("ring", "text", "arc", "line", "polygon", "dot", "motif", "beads")}
    helpers.update(lathe=revolve,
                   finish=lambda radius, colour, roughness=.32, metallic=1.: commands.append(
                       ["finish", radius, colour, roughness, metallic]),
                   mill=lambda count, groups=1: commands.append(["mill", count, groups]))
    result = bridge["run"]((work / "design.py").read_text("utf8"), helpers)
    if not result["ok"]:
        raise ValueError(result["error"])
    if bpy.context.mode != 'OBJECT':
        bpy.ops.object.mode_set(mode='OBJECT')
    if commands and not profiles:
        raise ValueError("Surface drawings need a lathe. For custom meshes assign Principled materials.")
    if profiles:
        surface(work, profiles[0], commands)
    objects = list(scene.objects)
    if not objects or any(o.type != "MESH" for o in objects):
        raise ValueError("Create mesh objects only. Convert curves or lettering to mesh before finishing.")
    tris = 0
    for obj in objects:
        bpy.ops.object.select_all(action='DESELECT')
        obj.select_set(True)
        bpy.context.view_layer.objects.active = obj
        if obj.modifiers or obj.data.users > 1:
            bpy.ops.object.convert(target='MESH')
        bpy.ops.object.transform_apply(location=False, rotation=True, scale=True)
        mesh = obj.data
        tris += check_mesh(mesh, repairs)
        if not mesh.materials or any(slot.material is None for slot in obj.material_slots):
            raise ValueError(f"Assign a Principled PBR material to {obj.name}.")
        if not check_uv(mesh):
            if obj in profiles:
                raise ValueError("Profile produced invalid UVs. Use a wider bevel and avoid near-duplicate rings.")
            bpy.ops.object.mode_set(mode='EDIT')
            bpy.ops.mesh.select_all(action='SELECT')
            bpy.ops.uv.smart_project(island_margin=.015)
            bpy.ops.object.mode_set(mode='OBJECT')
            repairs.append("Generated UVs for "+obj.name)
            if not check_uv(mesh):
                raise ValueError(f"Could not unwrap {obj.name}. Check for very thin faces.")
    centre, size = bounds(objects)
    for area in bpy.context.screen.areas:
        if area.type == 'VIEW_3D':
            s = area.spaces.active
            s.clip_start = min(.001, max(size)/100)
            s.overlay.show_overlays = False
            s.region_3d.view_location = centre
            s.region_3d.view_distance = max(size)*1.9
            s.region_3d.view_rotation = Vector((0, .44, -1)).to_track_quat('-Z', 'Y')
            s.region_3d.view_perspective = 'ORTHO'
            s.shading.type = 'MATERIAL'
    bpy.ops.object.select_all(action='SELECT')
    out = work / "output"
    glb = out / "model.glb"
    bpy.ops.wm.save_as_mainfile(filepath=str(out / "model.blend"))
    bpy.ops.export_scene.gltf(filepath=str(glb), export_format='GLB', use_selection=True, export_tangents=True)
    with glb.open("rb") as f:
        header = f.read(20)
        doc = json.loads(f.read(struct.unpack_from("<I", header, 12)[0]))
    for mesh in doc["meshes"]:
        for prim in mesh["primitives"]:
            if "material" not in prim or not {"POSITION", "NORMAL", "TEXCOORD_0", "TANGENT"} <= prim["attributes"].keys():
                raise ValueError("GLB lacks material, normals, UVs or tangents.")
    if profiles and (len(doc.get("images", [])) < 3 or any("bufferView" not in i for i in doc["images"])):
        raise ValueError("GLB is missing embedded PBR maps.")
    # Reopen the saved project too. A missing texture or an empty scene must fail the build.
    bpy.ops.wm.open_mainfile(filepath=str(out / "model.blend"), load_ui=False, use_scripts=False)
    saved = [o for o in bpy.context.scene.objects if o.type == "MESH"]
    if (bounds(saved)[1]-size).length > max(size)*.00001:
        raise ValueError("Saved Blender project did not preserve dimensions.")
    if profiles and sum(bool(i.packed_file) for i in bpy.data.images) < 3:
        raise ValueError("The .blend does not contain all relief maps.")
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.world = bpy.data.worlds.new("Studio")
    bpy.ops.import_scene.gltf(filepath=str(glb))
    imported = [o for o in scene.objects if o.type == "MESH"]
    c, dimensions = bounds(imported)
    if (dimensions-size).length > max(size)*.00001 or tris != sum(check_mesh(o.data) for o in imported):
        raise ValueError("Reimport changed dimensions or triangle count.")
    if not all(check_uv(o.data) for o in imported):
        raise ValueError("Reimport produced invalid UVs.")
    (work / "rendering").touch()
    preview(scene, imported, c, dimensions, out / "preview.png")
    return dict(dimensions_mm=[round(v*1000, 4) for v in dimensions], triangles=tris, nonmanifold_edges=0,
                materials=len(doc["materials"]), embedded_images=len(doc.get("images", [])), repairs=repairs,
                verified="BLEND reopen, GLB reimport, dimensions, topology, UV range and area, normals, tangents and materials")


if __name__ == "__main__":
    folder = Path(sys.argv[-1])
    try:
        (folder / "verified.json").write_text(json.dumps(build(folder)), encoding="utf8")
    except Exception as exc:
        (folder / "error.txt").write_text(f"{type(exc).__name__}: {exc}", encoding="utf8")
        raise
