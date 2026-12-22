# Open file: any .blend with a camera. Arguments: <output.png> <percent>
import os
import sys

import bpy

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _cnb

out, percent = _cnb.arguments()[:2]
sc = bpy.context.scene
if not sc.camera:
    _cnb.fail("The scene has no active camera.")
sc.render.resolution_percentage = int(percent)
sc.render.image_settings.file_format = "PNG"
sc.render.filepath = out
try:
    bpy.ops.render.render(write_still=True)
except Exception:  # EEVEE in the background without a GPU - try Workbench
    sc.render.engine = "BLENDER_WORKBENCH"
    bpy.ops.render.render(write_still=True)
_cnb.result({
    "file": out, "engine": sc.render.engine,
    "width": sc.render.resolution_x * int(percent) // 100,
    "height": sc.render.resolution_y * int(percent) // 100,
})
