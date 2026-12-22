# Open file: blockout.blend (not saved). Arguments: <job folder> <ID> <output.png>
# For the reviewer: puts the submitted part into the blockout in place of its box and renders from the camera.
import os
import sys

import bpy

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _cnb

path, tid, out = _cnb.arguments()[:3]
file = os.path.join(path, "parts", tid + ".blend")
with bpy.data.libraries.load(file, link=False) as (src, dst):
    if tid not in src.collections:
        _cnb.fail(f"{file} has no collection '{tid}'.")
    dst.collections = [tid]
bpy.context.scene.collection.children.link(dst.collections[0])
block = bpy.data.collections.get("BLOCKOUT")
if block and tid in block.all_objects:
    block.all_objects[tid].hide_render = True
sc = bpy.context.scene
sc.render.resolution_percentage = 50
sc.render.image_settings.file_format = "PNG"
sc.render.filepath = out
try:
    bpy.ops.render.render(write_still=True)
except Exception:
    sc.render.engine = "BLENDER_WORKBENCH"
    bpy.ops.render.render(write_still=True)
_cnb.result({"file": out})
