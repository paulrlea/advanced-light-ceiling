"""Assembly scenes for the build guide: the printed parts in place on the channel and conduit.

Builds each scene from the real parts in Hardware/clips/clips.py, plus simple models of the
channel, strip, diffuser, conduit, strap, screw and cables. Writes the meshes and a manifest to
out/, renders them with Blender (render.py) and labels the renders (annotate.py) into img/.

    .venv-cad/Scripts/python.exe Hardware/diagrams/scenes.py            # everything
    .venv-cad/Scripts/python.exe Hardware/diagrams/scenes.py --no-render  # meshes only

Scene coordinates are Blender's, in mm: X across the channel, Y along it (north = +Y), Z up
toward the ceiling. clips.py's own frame (X across, Y from the channel back toward the room,
Z along) maps to (x, z, -y).
"""
import json
import math
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "clips"))

import clips  # noqa: E402
import claw_test as ct  # noqa: E402
from build123d import (Box, Circle, Cylinder, Pos, Rectangle, Rot, export_stl,  # noqa: E402
                       extrude)

OUT = os.path.join(HERE, "out")
IMG = os.path.join(HERE, "img")
BLENDER = os.environ.get("BLENDER", r"C:\Program Files\Blender Foundation\Blender 5.2\blender.exe")

# Simple models (not measured parts; just enough to read the assembly)
CH_WALL = 1.2            # channel wall and floor
DIFF_T = 1.4             # diffuser thickness, sitting flush with the channel top
STRIP_W, STRIP_T = 10.0, 0.3
LED_PITCH = 1000 / 30    # 30 LEDs/m
SCREW_HEAD_D, SCREW_HEAD_H, SCREW_D, SCREW_L = 8.0, 3.0, 4.2, 12.7   # #8 x 1/2" pan head
CABLE_R = 2.2            # a two-conductor feed, roughly
STRAP_T, STRAP_W = 1.2, 12.0

SPACER_H = clips.SPACER_H
CONDUIT_Y = -(SPACER_H + clips.EMT_BASE + clips.EMT_ID / 2)    # conduit centre, clips frame
CEILING_Y = CONDUIT_Y - clips.EMT_OD / 2                        # conduit strapped flush

COLORS = {
    "aluminium": (0.72, 0.74, 0.77),
    "diffuser": (0.97, 0.97, 0.95),
    "strip": (0.12, 0.12, 0.12),
    "led": (0.95, 0.95, 0.85),
    "printed": (0.93, 0.48, 0.13),     # PETG, orange
    "printed2": (0.20, 0.45, 0.80),    # the EMT clip, blue, so the two prints read apart
    "steel": (0.55, 0.57, 0.60),
    "screw": (0.30, 0.30, 0.32),
    "cable": (0.80, 0.12, 0.12),
    "cable2": (0.10, 0.10, 0.10),
    "ceiling": (1.0, 1.0, 1.0),
}


def to_scene(shape):
    """clips.py frame -> scene frame: (x, y, z) -> (x, z, -y)."""
    return Rot(-90, 0, 0) * shape


# ---------------------------------------------------------------- models (clips frame)

def channel(z0, z1):
    outer = ct.channel_profile()
    inner = Pos(0, (CH_WALL + ct.CH_H + 1) / 2) * Rectangle(ct.CH_W - 2 * CH_WALL, ct.CH_H + 1 - CH_WALL)
    return Pos(0, 0, z0) * extrude(outer - inner, amount=z1 - z0)


def diffuser(z0, z1):
    w = ct.CH_W - 2 * CH_WALL - 0.1
    return Pos(0, ct.CH_H - DIFF_T / 2, (z0 + z1) / 2) * Box(w, DIFF_T, z1 - z0)


def strip(z0, z1):
    y = CH_WALL + STRIP_T / 2
    s = Pos(0, y, (z0 + z1) / 2) * Box(STRIP_W, STRIP_T, z1 - z0)
    leds = None
    z = z0 + LED_PITCH / 2
    while z < z1:
        led = Pos(0, CH_WALL + STRIP_T + 0.8, z) * Box(5, 1.6, 5)
        leds = led if leds is None else leds + led
        z += LED_PITCH
    return s, leds


def end_cap(z, sign):
    return Pos(0, ct.CH_H / 2, z + sign * 0.75) * Box(ct.CH_W, ct.CH_H, 1.5)


def spacer(zc):
    return Pos(0, 0, zc - clips.SPACER_L / 2) * clips.make_spacer()


def emt_clip(zc):
    clip = clips.make_emt_clip()
    width = clip.bounding_box().size.Z
    from build123d import Plane
    place = Plane(origin=(-width / 2, -SPACER_H, zc), x_dir=(0, 0, 1), z_dir=(1, 0, 0))
    return place.location * clip


def conduit(zc, x0, x1):
    return Pos((x0 + x1) / 2, CONDUIT_Y, zc) * Rot(0, 90, 0) * Cylinder(clips.EMT_OD / 2, x1 - x0)


def strap(x, zc):
    """A two-hole EMT strap holding the conduit to the ceiling."""
    r0 = clips.EMT_OD / 2
    ring = Pos(x, CONDUIT_Y, zc) * Rot(0, 90, 0) * (Cylinder(r0 + STRAP_T, STRAP_W) - Cylinder(r0, STRAP_W + 1))
    ring -= Pos(x, CONDUIT_Y - r0, zc) * Box(STRAP_W + 2, 2 * r0, 2 * (r0 + STRAP_T) + 2)
    ears = None
    for s in (-1, 1):
        e = Pos(x, CEILING_Y + STRAP_T / 2, zc + s * (r0 + 9)) * Box(STRAP_W, STRAP_T, 18)
        ears = e if ears is None else ears + e
    return ring + ears


def ceiling(x0, x1, z0, z1):
    return Pos((x0 + x1) / 2, CEILING_Y - 3, (z0 + z1) / 2) * Box(x1 - x0, 6, z1 - z0)


def screw(zc):
    floor = -SPACER_H + clips.SCREW_FLOOR          # the head bears on the counterbore floor
    head = Pos(0, floor + SCREW_HEAD_H / 2, zc) * Rot(90, 0, 0) * Cylinder(SCREW_HEAD_D / 2, SCREW_HEAD_H)
    shank = Pos(0, floor - SCREW_L / 2, zc) * Rot(90, 0, 0) * Cylinder(SCREW_D / 2, SCREW_L)
    return head + shank


def connector(zc):
    return Pos(0, 0, zc - clips.CONNECTOR_L / 2) * clips.make_connector()


def organizer(zc):
    return Pos(0, 0, zc - clips.ORG_L / 2) * clips.make_organizer()


def organizer_cable_y():
    _, _, yf, _, _ = clips.organizer_geometry()
    return (yf + (-clips.C_H + clips.C_WALL)) / 2


def tube(points, r):
    """Cylinders between points plus balls at the joints: a cable along a polyline."""
    from build123d import Sphere, Vector
    shape = None
    for a, b in zip(points, points[1:]):
        va, vb = Vector(*a), Vector(*b)
        d = vb - va
        seg = Cylinder(r, d.length)
        # orient the cylinder's Z axis along d
        from build123d import Location, Plane
        pl = Plane(origin=(va + vb) * 0.5, z_dir=d)
        seg = Location(pl) * seg
        shape = seg if shape is None else shape + seg
    for p in points[1:-1]:
        shape += Pos(*p) * Sphere(r)
    return shape


# ---------------------------------------------------------------- scenes

class Scene:
    def __init__(self, name):
        self.name, self.parts, self.labels, self.views = name, [], [], []

    def add(self, key, shape, color, explode=(0, 0, 0), exploded_only=False, assembled_only=False):
        shape = to_scene(shape)
        path = os.path.join(OUT, f"{self.name}__{key}.stl")
        export_stl(shape, path, tolerance=0.02, angular_tolerance=0.2)
        bb = shape.bounding_box()
        self.parts.append(dict(key=key, file=path, color=COLORS[color], explode=list(explode),
                               exploded_only=exploded_only, assembled_only=assembled_only,
                               bbox=[list(bb.min), list(bb.max)]))
        return bb

    def label(self, text, key, at=None, side=None, views=None):
        """at: a scene-frame point; default the part's bounding-box centre. side: "left" or
        "right" to fix which margin the label goes in (default: the nearer one). views: only these
        views (default: all)."""
        part = next(p for p in self.parts if p["key"] == key)
        if at is None:
            lo, hi = part["bbox"]
            at = [(a + b) / 2 for a, b in zip(lo, hi)]
        self.labels.append(dict(text=text, key=key, at=list(at), side=side, views=views))

    def view(self, name, direction, dist, center, exploded=False, lens=50, ortho=None):
        self.views.append(dict(name=name, dir=list(direction), dist=dist, center=list(center),
                               exploded=exploded, lens=lens, ortho=ortho))

    def manifest(self):
        return dict(name=self.name, parts=self.parts, labels=self.labels, views=self.views)


def clip_stack():
    """One strip crossing a conduit: everything from the ceiling down to the diffuser."""
    s = Scene("clip_stack")
    zc = 0.0
    s.add("ceiling", ceiling(-110, 110, -70, 70), "ceiling", assembled_only=True)
    s.add("strap", strap(55, zc), "steel", explode=(0, 0, 85))
    s.add("conduit", conduit(zc, -110, 110), "steel", explode=(0, 0, 85))
    s.add("emt_clip", emt_clip(zc), "printed2", explode=(0, 0, 58))
    s.add("spacer", spacer(zc), "printed", explode=(0, 0, 30))
    s.add("screw", screw(zc), "screw", explode=(0, 0, 4))
    s.add("channel", channel(-60, 60), "aluminium", explode=(0, 0, -28))
    body, leds = strip(-60, 60)
    s.add("strip", body, "strip", explode=(0, 0, -28))
    s.add("leds", leds, "led", explode=(0, 0, -28))
    s.add("diffuser", diffuser(-60, 60), "diffuser", explode=(0, 0, -52))
    s.label("1/2\" EMT conduit", "conduit", at=(-85, 0, -CONDUIT_Y), side="left")
    s.label("EMT strap (or ceiling clip)", "strap", side="right")
    s.label("EMT clip (print)", "emt_clip", side="left")
    s.label("Spacer (print)", "spacer", side="left")
    s.label("#8 x 1/2\" pan-head screw", "screw", side="left", views=["clip_stack_exploded"])
    s.label("Aluminium channel", "channel", at=(ct.CH_W / 2, 45, -ct.CH_H / 2), side="right")
    s.label("WS2815 strip", "leds", at=(0, -45, -CH_WALL - 2), side="left",
            views=["clip_stack_exploded"])
    s.label("Diffuser", "diffuser", at=(0, 45, -ct.CH_H), side="right")
    s.view("clip_stack_exploded", (1.0, -1.2, -0.7), 600, (0, 0, 22), exploded=True)
    s.view("clip_stack", (0.9, -1.0, -1.0), 330, (0, 0, 10))
    return s


def channel_joint():
    """Two 1 m channel pieces butted on the connector, diffuser running over the joint."""
    s = Scene("channel_joint")
    gap = 0.4
    s.add("channel_south", channel(-150, -gap / 2), "aluminium")
    s.add("channel_north", channel(gap / 2, 150), "aluminium")
    body, leds = strip(-150, 150)
    s.add("strip", body, "strip")
    s.add("leds", leds, "led")
    s.add("connector", connector(0), "printed", explode=(0, 0, 30))
    s.add("diffuser", diffuser(-150, 150), "diffuser", explode=(0, 0, -26))
    s.label("Channel, south piece", "channel_south", at=(0, -110, 0), side="left")
    s.label("Channel, north piece", "channel_north", at=(0, 120, 0), side="right")
    s.label("Connector (print), centred on the joint", "connector", side="left")
    s.label("Joint at 1.0 m", "channel_north", at=(0, 0, 0), side="right")
    s.label("Diffuser: no seam over the joint", "diffuser", at=(0, 70, -ct.CH_H + DIFF_T), side="right")
    s.view("channel_joint_exploded", (1.0, -0.6, 0.75), 430, (0, 0, 0), exploded=True)
    return s


def crossing_wiring():
    """Conduit 1 with the bundle, and one feed turning south along the channel in organizers to
    the strip's input end."""
    s = Scene("crossing_wiring")
    zc = 0.0                                # conduit 1
    south = -250.0                          # the strip's south (input) end, 25 cm away
    north = 90.0
    s.add("conduit", conduit(zc, -170, 150), "steel")
    s.add("emt_clip", emt_clip(zc), "printed2")
    s.add("spacer", spacer(zc), "printed")
    s.add("channel", channel(south, north), "aluminium")
    body, leds = strip(south, north)
    s.add("strip", body, "strip")
    s.add("leds", leds, "led")
    s.add("diffuser", diffuser(south, north), "diffuser")
    s.add("end_cap", end_cap(south, -1), "aluminium")
    yb = CONDUIT_Y                          # bundle beside the conduit, on its south side
    zb = zc - clips.EMT_OD / 2 - CABLE_R - 0.5
    yo = organizer_cable_y()
    orgs = [-60.0, -140.0, -215.0]
    for i, z in enumerate(orgs):
        s.add(f"organizer{i}", organizer(z), "printed")
    # three feeds in the bundle; the middle one turns down this strip
    for i, dz in enumerate((0.0, -2 * CABLE_R - 0.3)):
        for j, dy in enumerate((0.0, -2 * CABLE_R - 0.3)):
            if (i, j) == (0, 0):
                continue
            s.add(f"bundle{i}{j}", tube([(-170, yb + dy, zb + dz), (150, yb + dy, zb + dz)], CABLE_R),
                  "cable2")
    feed = [(-170, yb, zb), (-25, yb, zb), (-4, yb + 6, zb - 8), (0, yo, zb - 30), (0, yo, south - 6),
            (0, ct.CH_H / 2 + 6, south - 22)]
    s.add("feed", tube(feed, CABLE_R), "cable")
    s.add("plug", Pos(0, ct.CH_H / 2 + 6, south - 30) * Box(12, 7, 16), "cable2")
    s.label("Conduit 1 (0.25 m from the south end)", "conduit", at=(120, 0, -CONDUIT_Y))
    s.label("Bundle zip-tied along conduit 1", "bundle01", at=(-140, zb, -yb + 2 * CABLE_R))
    s.label("Feed turns south (~30 cm)", "feed", at=(0, zb - 30, -yo))
    s.label("Cable organizers (print)", "organizer1")
    s.label("EMT clip + spacer", "emt_clip")
    s.label("Strip input (south end)", "plug")
    s.view("crossing_wiring", (1.0, -0.9, 1.1), 620, (0, -80, 10))
    return s


def parts_lineup():
    """The four printed parts side by side, as they sit on a channel stub."""
    s = Scene("parts_lineup")
    xs = {"spacer": -75, "emt_clip": -25, "organizer": 25, "connector": 75}
    s.add("spacer", Pos(xs["spacer"], 0, 0) * spacer(0), "printed")
    s.add("emt_clip", Pos(xs["emt_clip"], 0, 0) * emt_clip(0), "printed2")
    s.add("organizer", Pos(xs["organizer"], 0, 0) * organizer(0), "printed")
    s.add("connector", Pos(xs["connector"], 0, 0) * connector(0), "printed")
    s.label("Spacer: holds the channel, takes the screw", "spacer")
    s.label("EMT clip: snaps onto the conduit", "emt_clip")
    s.label("Cable organizer: wires on the channel back", "organizer")
    s.label("Connector: joins two channel pieces", "connector")
    s.view("parts_lineup", (0.6, -1.0, -0.7), 380, (0, 0, 10))
    return s


def main():
    os.makedirs(OUT, exist_ok=True)
    os.makedirs(IMG, exist_ok=True)
    scenes = [clip_stack(), channel_joint(), crossing_wiring(), parts_lineup()]
    manifest = os.path.join(OUT, "scenes.json")
    with open(manifest, "w") as f:
        json.dump([sc.manifest() for sc in scenes], f, indent=1)
    print(f"wrote {sum(len(sc.parts) for sc in scenes)} meshes and {manifest}")
    if "--no-render" in sys.argv:
        return
    subprocess.run([BLENDER, "-b", "-P", os.path.join(HERE, "render.py"), "--", manifest, OUT],
                   check=True, stdout=subprocess.DEVNULL)
    subprocess.run([sys.executable, os.path.join(HERE, "annotate.py"), OUT, IMG], check=True)


if __name__ == "__main__":
    main()
