# Open file: a template .blend.
#   describe                                          lists what can be set
#   apply <state.json> <rules.json> <png> <percent> [output.blend]
#
# Template convention (the designer follows it when building a template):
#   TXT_*      text objects; the custom properties max_chars and max_lines are limits
#   PARAMS     an object whose custom properties drive the scene through drivers;
#              a property's min and max are the allowed range
#   OPT_*      collections that can be switched on and off
import json
import os
import sys

import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Vector

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _cnb

a = _cnb.arguments()
mode = a[0]
scene = bpy.context.scene


def texts():
    return {o.name: o for o in scene.objects if o.type == "FONT" and o.name.startswith("TXT_")}


def carrier():
    return bpy.data.objects.get("PARAMS")


def collections():
    return {c.name: c for c in bpy.data.collections if c.name.startswith("OPT_")}


def params():
    n, out = carrier(), {}
    if not n:
        return out
    for k in n.keys():
        v = n[k]
        if k.startswith("_") or isinstance(v, bool) or not isinstance(v, (int, float, str)):
            continue
        p = {"value": v}
        try:
            ui = n.id_properties_ui(k).as_dict()
            p.update({"min": ui.get("min"), "max": ui.get("max"), "description": ui.get("description", "")})
        except TypeError:
            pass
        out[k] = p
    return out


if mode == "describe":
    _cnb.result({
        "template": os.path.basename(bpy.data.filepath),
        "texts": {n: {"value": o.data.body, "max_chars": o.get("max_chars"), "max_lines": o.get("max_lines")}
                  for n, o in texts().items()},
        "params": params(),
        "collections": {n: {"value": not c.hide_render} for n, c in collections().items()},
    })
    sys.exit(0)

# ------------------------------------------------------------------ apply
state_file, rules_file, png, percent = a[1], a[2], a[3], int(a[4])
output_blend = a[5] if len(a) > 5 else None
errors, warnings = [], []
with open(state_file, encoding="utf-8") as f:
    state = json.load(f)
rl = {}
if os.path.exists(rules_file):
    with open(rules_file, encoding="utf-8") as f:
        rl = json.load(f)

wanted = str(rl.get("blender") or "")
if wanted and not bpy.app.version_string.startswith(wanted):
    errors.append(f"Blender {bpy.app.version_string}, the rules require {wanted}.")
if state.get("template") and state["template"] != os.path.basename(bpy.data.filepath):
    errors.append(f"The state is for template {state['template']}, the task uses {os.path.basename(bpy.data.filepath)}.")
for part in state:
    if part not in ("template", "texts", "params", "collections"):
        errors.append(f"Unknown section of the state '{part}'.")

T, P, K = texts(), params(), collections()
for n, value in (state.get("texts") or {}).items():
    o = T.get(n)
    if not o:
        errors.append(f"Text '{n}' is not in the template (it has: {', '.join(T)}).")
        continue
    value = str(value)
    if o.get("max_chars") and len(value) > o["max_chars"]:
        errors.append(f"{n}: {len(value)} chars, the template limit is {o['max_chars']}.")
    if o.get("max_lines") and value.count("\n") + 1 > o["max_lines"]:
        errors.append(f"{n}: {value.count(chr(10)) + 1} lines, the template limit is {o['max_lines']}.")
    o.data.body = value

n_obj = carrier()
for k, value in (state.get("params") or {}).items():
    if k not in P:
        errors.append(f"Parameter '{k}' is not in the template (it has: {', '.join(P)}).")
        continue
    old = P[k]["value"]
    if isinstance(old, str) != isinstance(value, str) or isinstance(value, (list, dict, bool)):
        errors.append(f"Parameter '{k}' has the wrong type ({type(old).__name__} expected).")
        continue
    if not isinstance(value, str):
        mn, mx = P[k].get("min"), P[k].get("max")
        if (mn is not None and value < mn) or (mx is not None and value > mx):
            errors.append(f"Parameter '{k}' = {value} is outside the template range {mn}..{mx}.")
            continue
        value = type(old)(value)
    n_obj[k] = value
if n_obj:
    n_obj.update_tag()

disabled = set()
for n, on in (state.get("collections") or {}).items():
    c = K.get(n)
    if not c:
        errors.append(f"Collection '{n}' is not in the template (it has: {', '.join(K)}).")
        continue
    c.hide_render = c.hide_viewport = not bool(on)
for c in K.values():
    if c.hide_render:
        disabled |= {o.name for o in c.all_objects}

scene.frame_set(scene.frame_current)
bpy.context.view_layer.update()

# ------------------------------------------------------------------ does the font have every character?
# A character the font lacks is either silently dropped by Blender (built-in font) or drawn
# as an empty box (TTF/OTF). Both cases show in the shape of the single character.
_probe_data = bpy.data.curves.new("_cnb_probe", "FONT")
_probe_ob = bpy.data.objects.new("_cnb_probe", _probe_data)
scene.collection.objects.link(_probe_ob)
_known = {}
NONEXISTENT = "\U000F0000"   # Unicode private use area, not present in fonts


def shape(font, ch):
    ck = (font.name, ch)
    if ck not in _known:
        _probe_data.font = font
        _probe_data.body = ch
        bpy.context.view_layer.update()
        oe = _probe_ob.evaluated_get(bpy.context.evaluated_depsgraph_get())
        me = oe.to_mesh()
        _known[ck] = (round(oe.dimensions.x, 4), round(oe.dimensions.y, 4), len(me.vertices))
        oe.to_mesh_clear()
    return _known[ck]


for n, o in T.items():
    if n in disabled or o.hide_render:
        continue
    empty = shape(o.data.font, NONEXISTENT)
    lacking = [z for z in sorted(set(o.data.body))
             if not z.isspace() and (shape(o.data.font, z)[2] == 0 or shape(o.data.font, z) == empty)]
    if lacking:
        errors.append(f"{n}: the template font ({o.data.font.name}) lacks the characters {' '.join(lacking)} - in the picture "
                     "they would be missing or replaced by a box. Use another character or report it "
                     "to the template author (different font).")
bpy.data.objects.remove(_probe_ob)
bpy.data.curves.remove(_probe_data)

bpy.context.view_layer.update()
dg = bpy.context.evaluated_depsgraph_get()

# ------------------------------------------------------------------ measuring texts in the camera
zone = rl.get("safe_zone", 0.05)
measured, rects = {}, {}
cam = scene.camera
if not cam:
    errors.append("The template has no camera.")
else:
    for n, o in T.items():
        if n in disabled or o.hide_render or not o.data.body.strip():
            continue
        oe = o.evaluated_get(dg)
        pts = [world_to_camera_view(scene, cam, oe.matrix_world @ Vector(c)) for c in oe.bound_box]
        x0, x1 = min(b.x for b in pts), max(b.x for b in pts)
        y0, y1 = min(b.y for b in pts), max(b.y for b in pts)
        measured[n] = {"chars": len(o.data.body), "x": [round(x0, 3), round(x1, 3)], "y": [round(y0, 3), round(y1, 3)]}
        rects[n] = (x0, x1, y0, y1)
        if x0 < 0 or x1 > 1 or y0 < 0 or y1 > 1:
            errors.append(f"{n}: the text overflows the picture (x {x0:.2f}-{x1:.2f}, y {y0:.2f}-{y1:.2f}). Shorten it.")
        elif x0 < zone or x1 > 1 - zone or y0 < zone or y1 > 1 - zone:
            warnings.append(f"{n}: the text reaches into the margin outside the safe zone ({int(zone * 100)} %).")
    names = sorted(rects)
    for i, p in enumerate(names):
        for q in names[i + 1:]:
            ax0, ax1, ay0, ay1 = rects[p]
            bx0, bx1, by0, by1 = rects[q]
            if min(ax1, bx1) - max(ax0, bx0) > 0.002 and min(ay1, by1) - max(ay0, by0) > 0.002:
                errors.append(f"Texts {p} and {q} overlap in the frame.")

for img in bpy.data.images:
    if img.source == "FILE" and img.filepath and not img.packed_file:
        if not os.path.exists(bpy.path.abspath(img.filepath)):
            errors.append(f"The template is missing texture '{img.name}'.")

# ------------------------------------------------------------------ render and save
if cam:
    scene.render.resolution_percentage = percent
    scene.render.image_settings.file_format = "PNG"
    scene.render.filepath = png
    try:
        bpy.ops.render.render(write_still=True)
    except Exception:
        scene.render.engine = "BLENDER_WORKBENCH"
        bpy.ops.render.render(write_still=True)
if output_blend and not errors:
    scene.render.resolution_percentage = 100
    bpy.ops.wm.save_as_mainfile(filepath=output_blend, copy=True)

_cnb.result({"errors": errors, "warnings": warnings, "texts": measured, "preview": png})
