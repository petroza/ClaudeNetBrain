# Open file: blockout.blend. Arguments: <job folder> <ID> <ID> ...
# Saves scene.blend: camera and lights from the blockout, parts attached via Link, test render.
import os
import sys

import bpy

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _cnb

a = _cnb.arguments()
path, ids = a[0], a[1:]

block = bpy.data.collections.get("BLOCKOUT")
if block:
    for ob in list(block.all_objects):
        if ob.type in {"CAMERA", "LIGHT"}:
            # the camera and lights belong to the scene even if someone put them into BLOCKOUT
            bpy.context.scene.collection.objects.link(ob)
            continue
        bpy.data.objects.remove(ob, do_unlink=True)
    bpy.data.collections.remove(block)

out = os.path.join(path, "scene.blend")
bpy.ops.wm.save_as_mainfile(filepath=out)

linked, missing = [], []
for tid in ids:
    file = os.path.join(path, "parts", tid + ".blend")
    with bpy.data.libraries.load(file, link=True, relative=True) as (src, dst):
        if tid in src.collections:
            dst.collections = [tid]
        else:
            missing.append(tid)
            continue
    bpy.context.scene.collection.children.link(dst.collections[0])
    linked.append(tid)

bpy.ops.wm.save_mainfile()

sc = bpy.context.scene
sc.render.resolution_percentage = 50
sc.render.image_settings.file_format = "PNG"
sc.render.filepath = os.path.join(path, "previews", "scene.png")
if sc.camera:
    try:
        bpy.ops.render.render(write_still=True)
    except Exception:
        sc.render.engine = "BLENDER_WORKBENCH"
        bpy.ops.render.render(write_still=True)
_cnb.result({"file": out, "linked": linked, "missing": missing})
