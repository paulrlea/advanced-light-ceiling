"""Preview renders of the enclosure with dummy boards, using Blender headless.

    .venv-cad/Scripts/python.exe Hardware/enclosure/enclosure.py --dummies
    "C:/Program Files/Blender Foundation/Blender 5.2/blender.exe" -b -P Hardware/enclosure/render.py -- <out_dir>

Writes view_*.png into <out_dir> (default Hardware/enclosure/out/preview).
"""
import math
import os
import sys

import bpy
from mathutils import Vector

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "out", "preview")
argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
DST = argv[0] if argv else SRC

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.render.engine = "BLENDER_WORKBENCH"
scene.display.shading.light = "STUDIO"
scene.display.shading.color_type = "MATERIAL"
scene.display.shading.show_cavity = True
scene.display.shading.show_shadows = False
scene.render.resolution_x, scene.render.resolution_y = 1600, 1000
scene.render.film_transparent = False
world = bpy.data.worlds.new("w")
scene.world = world
world.color = (0.92, 0.92, 0.92)


def load(name, color, alpha=1.0):
    bpy.ops.wm.stl_import(filepath=os.path.join(SRC, name))
    ob = bpy.context.selected_objects[0]
    m = bpy.data.materials.new(name)
    m.diffuse_color = (*color, alpha)
    ob.data.materials.append(m)
    return ob


base = load("base_asm.stl", (0.25, 0.45, 0.75))
cover = load("cover_asm.stl", (0.85, 0.55, 0.2))
dummies = load("dummies.stl", (0.2, 0.65, 0.3))

cam_data = bpy.data.cameras.new("cam")
cam_data.lens = 50
cam = bpy.data.objects.new("cam", cam_data)
scene.collection.objects.link(cam)
scene.camera = cam
CENTER = Vector((88, 66, 15))


def shot(fname, direction, dist, explode=0.0, show_cover=True, show_dummies=True, ortho=None):
    cover.location = (0, 0, explode)
    cover.hide_render = not show_cover
    dummies.hide_render = not show_dummies
    d = Vector(direction).normalized()
    cam.location = CENTER + d * dist
    cam.rotation_euler = (-d).to_track_quat("-Z", "Y").to_euler()
    if ortho:
        cam_data.type = "ORTHO"
        cam_data.ortho_scale = ortho
    else:
        cam_data.type = "PERSP"
    scene.render.filepath = os.path.join(DST, fname)
    bpy.ops.render.render(write_still=True)


shot("view_exploded.png", (-0.9, -1.4, 1.3), 420, explode=45)
shot("view_open.png", (0.3, -0.6, 1.6), 380, show_cover=False)
shot("view_front.png", (0, -1, 0.15), 500, ortho=200)
shot("view_back.png", (0, 1, 0.15), 500, ortho=200)
shot("view_right.png", (1, 0, 0.15), 500, ortho=140)
shot("view_cover_top.png", (0.5, -1.0, 1.4), 400, show_dummies=False)
CENTER = Vector((50, 40, 5))
shot("view_wire_slots.png", (-1.0, -1.2, 0.9), 170, show_cover=False)
