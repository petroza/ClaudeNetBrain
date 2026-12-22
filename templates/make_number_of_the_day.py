# Builds the sample template templates\number_of_the_day.blend ("number of the day": title, big number,
# caption, optional source line and a bar whose height is driven by a parameter).
# Run: blender -b --factory-startup --python make_number_of_the_day.py
# Real templates are built by a designer by hand in Blender; they only need to follow the TXT_ / PARAMS / OPT_ convention.
import math
import os

import bpy

bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene
sc.render.engine = "BLENDER_EEVEE"
sc.render.resolution_x, sc.render.resolution_y = 1920, 1080
sc.eevee.taa_render_samples = 32
sc.view_settings.view_transform = "Standard"
world = bpy.data.worlds.new("World")
world.use_nodes = True
world.node_tree.nodes["Background"].inputs[0].default_value = (0.005, 0.012, 0.045, 1)
sc.world = world


def material(name, color, emission=1.0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = next(n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    b.inputs["Base Color"].default_value = (*color, 1)
    b.inputs["Emission"].default_value = (*color, 1)
    b.inputs["Emission Strength"].default_value = emission
    return m


WHITE = material("WHITE", (1, 1, 1))
GREY = material("GREY", (0.45, 0.5, 0.6))
RED = material("RED", (0.8, 0.02, 0.03))
BLUE = material("BLUE_PANEL", (0.02, 0.05, 0.16))


def to_collection(ob, col):
    for c in list(ob.users_collection):
        c.objects.unlink(ob)
    col.objects.link(ob)


main = bpy.data.collections.new("GRAPHIC")
sc.collection.children.link(main)
opt_source = bpy.data.collections.new("OPT_source")
sc.collection.children.link(opt_source)
opt_bar = bpy.data.collections.new("OPT_bar")
sc.collection.children.link(opt_bar)

# camera: from the front, the picture is 7.2 x 4.05 m at a distance of 10 m
bpy.ops.object.camera_add(location=(0, -10, 0), rotation=(math.radians(90), 0, 0))
sc.camera = bpy.context.object
sc.camera.data.lens = 50


# Blender's built-in font lacks many accented letters. A real template uses the house font.
FONT = bpy.data.fonts.load(r"C:\Windows\Fonts\arial.ttf")
FONT_BOLD = bpy.data.fonts.load(r"C:\Windows\Fonts\arialbd.ttf")


def text(name, body, x, z, size, mat, max_chars, col=main, max_lines=1, align="LEFT"):
    bpy.ops.object.text_add(location=(x, 0, z), rotation=(math.radians(90), 0, 0))
    o = bpy.context.object
    o.name = name
    o.data.body = body
    o.data.size = size
    o.data.align_x = align
    o.data.font = FONT_BOLD if size >= 0.3 and mat is not GREY and name != "TXT_caption" else FONT
    o.data.materials.append(mat)
    o["max_chars"] = max_chars
    o["max_lines"] = max_lines
    to_collection(o, col)
    return o


text("TXT_title", "NUMBER OF THE DAY", -3.1, 1.35, 0.30, RED, 28)
text("TXT_number", "42 %", -3.1, 0.05, 1.15, WHITE, 7)
text("TXT_caption", "of households heat with gas", -3.1, -0.75, 0.30, WHITE, 34)
text("TXT_source", "Source: Statistical Office", -3.1, -1.6, 0.16, GREY, 40, col=opt_source)

# red rule under the title
bpy.ops.mesh.primitive_plane_add(size=1, location=(-2.35, 0.01, 1.2), rotation=(math.radians(90), 0, 0))
rule = bpy.context.object
rule.name = "rule"
rule.scale = (1.5, 0.03, 1)
rule.data.materials.append(RED)
to_collection(rule, main)

# parameter carrier
bpy.ops.object.empty_add(location=(0, 0, -5))
par = bpy.context.object
par.name = "PARAMS"
par["bar"] = 0.42
par.id_properties_ui("bar").update(min=0.0, max=1.0, description="Height of the bar on the right as a share 0-1")
to_collection(par, main)

# bar on the right: background (full height) and a fill driven by the parameter
HEIGHT, WIDTH, X, BOTTOM = 3.0, 0.9, 2.5, -1.5
bpy.ops.mesh.primitive_plane_add(size=1, location=(X, 0.02, BOTTOM + HEIGHT / 2), rotation=(math.radians(90), 0, 0))
background = bpy.context.object
background.name = "bar_background"
background.scale = (WIDTH, HEIGHT, 1)
background.data.materials.append(BLUE)
to_collection(background, opt_bar)

# fill: a plane with its origin on the bottom edge so that it grows from below
me = bpy.data.meshes.new("bar_fill")
me.from_pydata([(-WIDTH / 2, 0, 0), (WIDTH / 2, 0, 0), (WIDTH / 2, 0, HEIGHT), (-WIDTH / 2, 0, HEIGHT)], [], [(0, 1, 2, 3)])
fill = bpy.data.objects.new("bar_fill", me)
fill.location = (X, 0, BOTTOM)
fill.data.materials.append(RED)
opt_bar.objects.link(fill)
fc = fill.driver_add("scale", 2)
fc.driver.type = "AVERAGE"          # no python, so it works with scripts disabled too
v = fc.driver.variables.new()
v.name = "p"
v.targets[0].id = par
v.targets[0].data_path = '["bar"]'

out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "number_of_the_day.blend")
bpy.ops.wm.save_as_mainfile(filepath=out)
print("SAVED", out)
