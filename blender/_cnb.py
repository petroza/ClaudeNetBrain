# Shared helpers for scripts running inside Blender.
import json
import sys

import bpy
from mathutils import Vector


def arguments():
    return sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []


def result(data):
    print("CNB_JSON:" + json.dumps(data, ensure_ascii=False))


def fail(text):
    print("ERROR: " + text)
    sys.exit(1)


def rules(path):
    import os
    p = os.path.join(path, "rules.json")
    if not os.path.exists(p):
        return {}
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def world_bbox(objects):
    """Returns (min, max) in world coordinates over all objects that have geometry."""
    points = []
    for ob in objects:
        if ob.type in {"MESH", "CURVE", "FONT", "SURFACE", "META"}:
            points += [ob.matrix_world @ Vector(c) for c in ob.bound_box]
    if not points:
        return None
    mn = [min(b[i] for b in points) for i in range(3)]
    mx = [max(b[i] for b in points) for i in range(3)]
    return mn, mx


def rounded(v, n=3):
    return [round(float(x), n) for x in v]


def principled(mat):
    if not mat or not mat.use_nodes:
        return None
    return next((n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)


def create_palette(rl):
    """Creates the materials from rules.json so that everyone has exactly the same ones."""
    created = []
    for name, m in (rl.get("palette") or {}).items():
        if name in bpy.data.materials:
            continue
        mat = bpy.data.materials.new(name)
        mat.use_nodes = True
        mat.use_fake_user = True
        b = principled(mat)
        color = list(m.get("color", [0.8, 0.8, 0.8]))[:3] + [1.0]
        b.inputs["Base Color"].default_value = color
        mat.diffuse_color = color
        if "roughness" in m:
            b.inputs["Roughness"].default_value = m["roughness"]
        if "metallic" in m:
            b.inputs["Metallic"].default_value = m["metallic"]
        if m.get("emission"):
            b.inputs["Emission"].default_value = color
            b.inputs["Emission Strength"].default_value = m["emission"]
        created.append(name)
    return created
