# Open file: any .blend. Lists what is in it.
import os
import sys

import bpy

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _cnb

bpy.context.view_layer.update()
sc = bpy.context.scene
collections = {}
for k in bpy.data.collections:
    collections[k.name] = [{
        "name": o.name, "type": o.type,
        "location": _cnb.rounded(o.matrix_world.translation),
        "dimensions": _cnb.rounded(o.dimensions),
        "materials": [s.material.name for s in o.material_slots if s.material],
    } for o in k.objects]
_cnb.result({
    "blender": bpy.app.version_string,
    "engine": sc.render.engine,
    "resolution": [sc.render.resolution_x, sc.render.resolution_y],
    "fps": sc.render.fps, "frames": [sc.frame_start, sc.frame_end],
    "units": {"system": sc.unit_settings.system, "scale": sc.unit_settings.scale_length},
    "camera": None if not sc.camera else {
        "name": sc.camera.name, "location": _cnb.rounded(sc.camera.matrix_world.translation),
        "rotation_degrees": _cnb.rounded([r * 57.29578 for r in sc.camera.rotation_euler], 1),
        "focal_length_mm": round(sc.camera.data.lens, 1)},
    "collections": collections,
    "objects_outside_collections": [o.name for o in sc.collection.objects],
    "materials": [m.name for m in bpy.data.materials],
    "libraries": [l.filepath for l in bpy.data.libraries],
})
