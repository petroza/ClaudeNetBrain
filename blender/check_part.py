# Open file: blockout.blend (not saved). Arguments: <job folder> <ID>
# Loads the part from parts\<ID>.blend and compares it with rules.json and the box in the blockout.
import os
import sys

import bpy

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _cnb

path, tid = _cnb.arguments()[:2]
rl = _cnb.rules(path)
errors, warnings = [], []
file = os.path.join(path, "parts", tid + ".blend")
if not os.path.exists(file):
    _cnb.fail(f"File {file} does not exist.")

with bpy.data.libraries.load(file, link=False) as (src, dst):
    collections_in_file = list(src.collections)
    if tid in src.collections:
        dst.collections = [tid]

if "BLOCKOUT" in collections_in_file:
    errors.append("The part file contains the BLOCKOUT collection.")
if tid not in collections_in_file:
    errors.append(f"The file has no collection '{tid}' (it has: {', '.join(collections_in_file) or 'none'}).")
    _cnb.result({"errors": errors, "warnings": warnings, "triangles": 0, "objects": 0})
    sys.exit(0)

col = dst.collections[0]
bpy.context.scene.collection.children.link(col)
bpy.context.view_layer.update()
dg = bpy.context.evaluated_depsgraph_get()
objects = list(col.all_objects)

# --- Blender version (everyone must have the same one)
wanted = str(rl.get("blender") or "")
if wanted and not bpy.app.version_string.startswith(wanted):
    errors.append(f"Blender {bpy.app.version_string}, the rules require {wanted}.")

# --- missing textures (an image points to a file that is not in the shared folder)
for img in bpy.data.images:
    if img.source == "FILE" and img.filepath and not img.packed_file and img.library is None:
        if not os.path.exists(bpy.path.abspath(img.filepath)):
            errors.append(f"Texture '{img.name}' is missing ({img.filepath}). Pack it into the part file.")

# --- naming
if rl.get("object_prefix", True):
    bad = [o.name for o in objects if not o.name.startswith(tid + "_")]
    if bad:
        errors.append(f"Objects without the '{tid}_' prefix: {', '.join(bad[:8])}")

# --- polygons (triangles after modifiers)
tri = 0
for o in objects:
    if o.type != "MESH":
        continue
    oe = o.evaluated_get(dg)
    me = oe.to_mesh()
    me.calc_loop_triangles()
    tri += len(me.loop_triangles)
    oe.to_mesh_clear()
limit = rl.get("triangle_limit")
if limit and tri > limit:
    errors.append(f"{tri} triangles, the limit is {limit}.")

# --- materials
palette = rl.get("palette") or {}
if palette:
    for o in objects:
        if o.type not in {"MESH", "CURVE", "FONT", "SURFACE"}:
            continue
        slots = [s.material for s in o.material_slots if s.material]
        if not slots:
            errors.append(f"{o.name}: has no material.")
        for mat in slots:
            base = mat.name.split(".")[0]
            if base not in palette:
                errors.append(f"{o.name}: material '{mat.name}' is not in the palette.")
                continue
            b = _cnb.principled(mat)
            wanted_color = palette[base].get("color")
            if b and wanted_color:
                has = list(b.inputs["Base Color"].default_value)[:3]
                if max(abs(x - y) for x, y in zip(has, wanted_color)) > 0.01:
                    errors.append(f"{o.name}: material '{mat.name}' has a different color than the palette "
                                  f"({_cnb.rounded(has)} instead of {wanted_color}).")

# --- scale and position against the box in the blockout
for o in objects:
    if any(abs(s) < 1e-6 for s in o.scale):
        errors.append(f"{o.name}: zero scale.")
bb = _cnb.world_bbox(objects)
box = bpy.data.collections["BLOCKOUT"].all_objects.get(tid) if "BLOCKOUT" in bpy.data.collections else None
report = {"errors": errors, "warnings": warnings, "triangles": tri, "objects": len(objects)}
if not bb:
    errors.append("The part has no geometry.")
elif not box:
    warnings.append(f"The blockout has no box '{tid}', the position cannot be verified.")
else:
    kmn, kmx = _cnb.world_bbox([box])
    mn, mx = bb
    tol = rl.get("tolerance_m", 0.05)
    axes = "XYZ"
    for i in range(3):
        if mn[i] < kmn[i] - tol or mx[i] > kmx[i] + tol:
            errors.append(f"The part exceeds the blockout box on the {axes[i]} axis: part {mn[i]:.2f}..{mx[i]:.2f} m, "
                          f"box {kmn[i]:.2f}..{kmx[i]:.2f} m (tolerance {tol} m).")
        elif (mx[i] - mn[i]) < 0.5 * (kmx[i] - kmn[i]):
            warnings.append(f"The part fills less than half of the box on the {axes[i]} axis "
                            f"({mx[i] - mn[i]:.2f} m of {kmx[i] - kmn[i]:.2f} m).")
    report.update({"part_min": _cnb.rounded(mn), "part_max": _cnb.rounded(mx),
                   "box_min": _cnb.rounded(kmn), "box_max": _cnb.rounded(kmx)})

# --- is the part in the camera frame? (measured, not guessed)
cam = bpy.context.scene.camera
if bb and cam:
    from bpy_extras.object_utils import world_to_camera_view
    from mathutils import Vector
    mn, mx = bb
    corners = [Vector((x, y, z)) for x in (mn[0], mx[0]) for y in (mn[1], mx[1]) for z in (mn[2], mx[2])]
    uv = [world_to_camera_view(bpy.context.scene, cam, r) for r in corners]
    inside = sum(1 for p in uv if 0 <= p.x <= 1 and 0 <= p.y <= 1 and p.z > 0)
    report["corners_in_frame"] = f"{inside}/8"
    report["frame_x"] = _cnb.rounded([min(p.x for p in uv), max(p.x for p in uv)], 2)
    report["frame_y"] = _cnb.rounded([min(p.y for p in uv), max(p.y for p in uv)], 2)
    if inside == 0:
        errors.append("The part is entirely outside the camera frame.")
    elif inside < 8:
        warnings.append(f"The part is partly outside the camera frame ({inside} of 8 bounding-box corners in frame).")

_cnb.result(report)
