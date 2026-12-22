# Open file: blockout.blend. Arguments: <job folder> <ID> <who>
# Saves work\<who>\<ID>.blend with an empty collection <ID> and the palette materials.
import os
import sys

import bpy

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _cnb

path, tid, who = _cnb.arguments()[:3]
block = bpy.data.collections.get("BLOCKOUT")
if not block:
    _cnb.fail("blockout.blend has no BLOCKOUT collection.")
box = block.all_objects.get(tid)
if not box:
    _cnb.fail(f"The BLOCKOUT collection has no box '{tid}'. It has: {', '.join(o.name for o in block.all_objects)}")

wanted = str(_cnb.rules(path).get("blender") or "")
if wanted and not bpy.app.version_string.startswith(wanted):
    _cnb.fail(f"This computer has Blender {bpy.app.version_string}, the rules require {wanted}. "
              "A part from another version may not link into the scene.")
palette = _cnb.create_palette(_cnb.rules(path))
col = bpy.data.collections.get(tid) or bpy.data.collections.new(tid)
if col.name not in bpy.context.scene.collection.children:
    bpy.context.scene.collection.children.link(col)

# The task's own box must not get in the way of the camera preview - it stays as a wire guide only.
box.hide_render = True
box.display_type = "WIRE"

bpy.context.view_layer.update()
mn, mx = _cnb.world_bbox([box])
out = os.path.join(path, "work", who, tid + ".blend")
bpy.ops.wm.save_as_mainfile(filepath=out)
_cnb.result({
    "work_file": out,
    "collection_for_part": tid,
    "box_min": _cnb.rounded(mn), "box_max": _cnb.rounded(mx),
    "box_center": _cnb.rounded([(a + b) / 2 for a, b in zip(mn, mx)]),
    "box_dimensions": _cnb.rounded([b - a for a, b in zip(mn, mx)]),
    "palette_materials": sorted((_cnb.rules(path).get("palette") or {}).keys()),
    "newly_created_materials": palette,
})
