"""Renders the scenes from scenes.py with Blender headless (scenes.py runs this).

    blender -b -P Hardware/diagrams/render.py -- <scenes.json> <out_dir>

Writes <view>.png and <view>.labels.json (each label's part position in image pixels) into
out_dir, for annotate.py.
"""
import json
import os
import sys

import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Vector

argv = sys.argv[sys.argv.index("--") + 1:]
MANIFEST, DST = argv[0], argv[1]
W, H = 1600, 1000


def setup():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.engine = "BLENDER_WORKBENCH"
    scene.display.shading.light = "STUDIO"
    scene.display.shading.color_type = "MATERIAL"
    scene.display.shading.show_cavity = True
    scene.display.shading.cavity_type = "BOTH"
    scene.display.shading.show_shadows = False
    scene.display.shading.show_object_outline = True
    scene.render.resolution_x, scene.render.resolution_y = W, H
    scene.render.film_transparent = False
    scene.view_settings.view_transform = "Standard"
    world = bpy.data.worlds.new("w")
    scene.world = world
    world.color = (1.0, 1.0, 1.0)
    cam_data = bpy.data.cameras.new("cam")
    cam = bpy.data.objects.new("cam", cam_data)
    scene.collection.objects.link(cam)
    scene.camera = cam
    return scene, cam


def load(part):
    bpy.ops.wm.stl_import(filepath=part["file"])
    ob = bpy.context.selected_objects[0]
    m = bpy.data.materials.new(part["key"])
    m.diffuse_color = (*part["color"], 1.0)
    ob.data.materials.append(m)
    return ob


for sc in json.load(open(MANIFEST)):
    scene, cam = setup()
    objs = {p["key"]: (load(p), p) for p in sc["parts"]}
    for v in sc["views"]:
        for ob, p in objs.values():
            ob.location = Vector(p["explode"]) if v["exploded"] else Vector((0, 0, 0))
            ob.hide_render = (p["assembled_only"] and v["exploded"]) or (p["exploded_only"] and not v["exploded"])
        d = Vector(v["dir"]).normalized()
        center = Vector(v["center"])
        cam.location = center + d * v["dist"]
        cam.rotation_euler = (-d).to_track_quat("-Z", "Y").to_euler()
        cam.data.lens = v["lens"]
        if v["ortho"]:
            cam.data.type = "ORTHO"
            cam.data.ortho_scale = v["ortho"]
        else:
            cam.data.type = "PERSP"
        cam.data.clip_end = 5000
        bpy.context.view_layer.update()
        scene.render.filepath = os.path.join(DST, v["name"] + ".png")
        bpy.ops.render.render(write_still=True)
        labels = []
        for lab in sc["labels"]:
            if lab.get("views") and v["name"] not in lab["views"]:
                continue
            ob, p = objs[lab["key"]]
            at = Vector(lab["at"]) + (Vector(p["explode"]) if v["exploded"] else Vector((0, 0, 0)))
            uv = world_to_camera_view(scene, cam, at)
            labels.append(dict(text=lab["text"], x=uv.x * W, y=(1 - uv.y) * H, side=lab.get("side")))
        with open(os.path.join(DST, v["name"] + ".labels.json"), "w") as f:
            json.dump(labels, f, indent=1)
