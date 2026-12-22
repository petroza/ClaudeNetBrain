# Open file: a working copy. Arguments: <job folder> <ID>
# Writes parts\<ID>.blend that contains only the part's collection (and what belongs to it).
import os
import sys

import bpy

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _cnb

path, tid = _cnb.arguments()[:2]
col = bpy.data.collections.get(tid)
if not col:
    _cnb.fail(f"The working file has no collection '{tid}'.")
objects = list(col.all_objects)
if not objects:
    _cnb.fail(f"Collection '{tid}' is empty - nothing to save.")
block = bpy.data.collections.get("BLOCKOUT")
if block and any(o.name in block.all_objects for o in objects):
    _cnb.fail("Some objects of the part are also in the BLOCKOUT collection. A part must be in its own collection only.")

out = os.path.join(path, "parts", tid + ".blend")
tmp = out + ".tmp"
bpy.data.libraries.write(tmp, {col}, fake_user=True, compress=True)
os.replace(tmp, out)
_cnb.result({"file": out, "objects": len(objects)})
