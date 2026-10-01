"""LightCeiling controller enclosure: base tray + cover, for FDM printing.

Holds the controller PCB (100 x 100 mm), a Le Potato (Raspberry Pi 3B form factor) and four
panel-mount RCA jacks (two stereo pairs wired in parallel, so the box doubles as the splitter).

Run with the CAD venv from the repo root:
    .venv-cad/Scripts/python.exe Hardware/enclosure/enclosure.py           # STEP + STL into out/
    .venv-cad/Scripts/python.exe Hardware/enclosure/enclosure.py --check   # also fit check vs dummies

Coordinates: X to the right, Y toward the back, Z up. Origin is the interior front-left corner
at the floor's top surface. All dimensions in mm. Every number worth checking with calipers is
in the PARAMETERS block; see README.md beside this file for what was measured vs assumed.
"""
import argparse
import math
import os

from build123d import (Align, Box, Circle, Cylinder, Plane, Polygon, Pos, Rot,
                       RectangleRounded, Text, export_step, export_stl, extrude)

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "out")

# ---------------------------------------------------------------- PARAMETERS
WALL = 2.0          # side walls
FLOOR = 2.0         # base floor
TOP = 2.0           # cover top
R_OUT = 3.0         # outer vertical corner radius
INNER_H = 30.0      # floor top to cover underside (PCM1808 module top is ~27)
LIP_H = 2.0         # alignment lip on the base, cover recess is LIP_H + 0.2
FIT = 0.2           # clearance in the lip joint

STANDOFF_H = 5.0    # both boards: floor top to board underside
PCB_T = 1.6

# Interior layout
GAP_LEFT = 9.0      # left wall to controller PCB: room for the GND_PSU wire and cover screw bosses
GAP_BOARDS = 10.0   # controller PCB to Potato: cover screw boss + J1 wiring
GAP_PORTS = 0.5     # Potato board edges to the inner wall on its two port sides
GAP_FRONT = 5.0     # front wall to controller PCB: the strip wires leave from under the board here
TEENSY_USB_CLEAR = 30.0   # Teensy USB socket face to the back wall: a straight micro-USB plug
                          # (overmold + strain relief ~26 mm) fits inside the box
TEENSY_USB_INSET = 2.53   # PCB back edge to the Teensy's USB socket face
PCB_W = PCB_D = 100.0
POT_L, POT_W = 85.0, 56.0
INNER_W = GAP_LEFT + PCB_W + GAP_BOARDS + POT_W + GAP_PORTS      # 175.5
PCB_X0 = GAP_LEFT
PCB_Y0 = GAP_FRONT
PCB_Y1 = PCB_Y0 + PCB_D
INNER_D = PCB_Y1 - TEENSY_USB_INSET + TEENSY_USB_CLEAR           # 132.5
POT_X0 = PCB_X0 + PCB_W + GAP_BOARDS
POT_X1 = POT_X0 + POT_W         # port edge (HDMI side) faces the right wall
POT_Y1 = INNER_D - GAP_PORTS    # USB / Ethernet end, back
POT_Y0 = POT_Y1 - POT_L         # microSD end; the RCA jacks' rear parts sit in front of it

Z_BOARD = STANDOFF_H + PCB_T    # top surface of both boards (6.6)
Z_SPLIT = Z_BOARD - 0.4         # base/cover joint, just under the Potato's connectors

# Screws. Pilot holes are for self-tapping screws; set INSERTS = True for heat-set inserts.
INSERTS = False
M3_PILOT, M25_PILOT = 2.5, 2.1
M3_INSERT, M25_INSERT = 4.0, 3.5
M3_CLEAR, M3_HEAD_D, M3_HEAD_H = 3.4, 6.4, 3.0

# Controller PCB: KiCad board origin (100, 50), y down. Mounting holes from the .kicad_pcb.
KICAD_ORIGIN = (100.0, 50.0)
PCB_HOLES_KICAD = [(104, 54), (196, 54), (104, 146), (196, 146)]
TEENSY_X_KICAD = 136.0 + 15.24 / 2          # centre between the socket rows
TEENSY_EDGE_Y_KICAD = 54.5 - 1.27           # USB end of the Teensy's own board
STRIP_X_KICAD = [109.5 + 9.9 * i + 2.3 for i in range(8)]   # centre of each pad pair J2..J9
GND_PSU_Y_KICAD = 103.0 + 5.08 / 2         # J10, wire entry faces the left wall
SOCKET_H = 8.5 + 2.54                       # female socket + male header spacer under the Teensy/module

# Le Potato: assumed identical to the Raspberry Pi 3B mechanical drawing (the board is sold as
# Pi 3B case compatible). Pi coordinates: x along the 85 mm edge from the microSD end,
# y from the HDMI edge. Measure the real board before printing.
POT_HOLES_PI = [(3.5, 3.5), (61.5, 3.5), (3.5, 52.5), (61.5, 52.5)]
# side ports (HDMI edge): name, x centre, cutout width, cutout top above board top
POT_SIDE_PORTS = [("micro-USB power", 10.6, 12.5, 6.5),
                  ("HDMI", 32.0, 22.0, 9.8),
                  ("audio/AV", 53.5, 10.0, 8.5)]
# end ports (USB/Ethernet end): y range of the merged cutout and its two heights
POT_END_CUT = dict(y0=2.0, y1=55.0, eth_y1=18.5, eth_top=14.6, usb_top=17.0)

# RCA jacks on the front wall, in front of the Potato.
RCA_HOLE = 10.0                             # fitted on the printed rca_coupon.stl (2026-09-30)
RCA_Z = 17.5
RCA_X = [107.0, 123.0, 141.0, 157.0]        # L R (pair 1), L R (pair 2), seen from the front
RCA_LABELS = ["L", "R", "L", "R"]

# Entry for the Potato -> Teensy USB cable: a cable-width notch open at the cover's bottom edge
TEENSY_CABLE_W = 6.0

# Wire slots in the base walls: U-shaped, open at the top so the wires drop in and the cover's
# wall closes them. Width, and height of the round bottom's centre above the floor.
LED_SLOT_W, LED_SLOT_Z = 4.0, 2.5     # per strip output: DATA + GND, 22 AWG, side by side
PWR_SLOT_W, PWR_SLOT_Z = 4.6, 3.0     # supply pair beside J10: two 20 AWG side by side

# Cover screw bosses (M3 from below through the base into the cover)
BOSS_R = 4.0
BOSSES = [(4.0, 4.0), (4.0, INNER_D - 4.0), (INNER_W - 4.0, 4.0),
          (PCB_X0 + PCB_W + GAP_BOARDS / 2, INNER_D - 4.0)]
COVER_PILOT_DEPTH = 14.0

# ---------------------------------------------------------------- helpers


def box(x0, x1, y0, y1, z0, z1):
    return Pos(x0, y0, z0) * Box(x1 - x0, y1 - y0, z1 - z0,
                                 align=(Align.MIN, Align.MIN, Align.MIN))


def cyl_z(x, y, r, z0, z1):
    return Pos(x, y, z0) * Cylinder(r, z1 - z0, align=(Align.CENTER, Align.CENTER, Align.MIN))


def rrect_slab(grow, z0, z1):
    """The interior outline grown by `grow` (negative shrinks), extruded from z0 to z1."""
    r_in = R_OUT - WALL
    w, d = INNER_W + 2 * grow, INNER_D + 2 * grow
    r = max(r_in + grow, 0.01)
    return Pos(INNER_W / 2, INNER_D / 2, z0) * extrude(RectangleRounded(w, d, r), z1 - z0)


def kicad_to_box(x, y):
    return PCB_X0 + (x - KICAD_ORIGIN[0]), PCB_Y1 - (y - KICAD_ORIGIN[1])


def pi_to_box(x, y):
    return POT_X1 - y, POT_Y0 + x


def teardrop_y(x, z, d, y0, y1):
    """Horizontal hole along Y with its point downward (hidden under the jack's washer),
    so it prints without support when the cover is printed upside down."""
    r = d / 2
    c = r * math.sqrt(0.5)
    prof = Circle(r) + Polygon((c, -c), (0, -r * math.sqrt(2)), (-c, -c), (0, 0))
    solid = extrude(Plane.XZ * prof, amount=y1 - y0)   # Plane.XZ extrudes toward -Y
    return Pos(x, y1, z) * solid


def pilot(d_self_tap, d_insert):
    return d_insert if INSERTS else d_self_tap

# ---------------------------------------------------------------- notches (shared by both parts)


def notch_boxes():
    """Port and cable openings. Each runs from the joint up, so the cover drops over the boards."""
    t = WALL + 1.0
    zb = Z_SPLIT - 1.0  # below the joint, so the cut reaches the cover's bottom edge
    cuts = []
    # Potato side ports, right wall
    for _, x, w, top in POT_SIDE_PORTS:
        _, yc = pi_to_box(x, 0)
        cuts.append(box(INNER_W - 1.0, INNER_W + t, yc - w / 2, yc + w / 2, zb, Z_BOARD + top))
    # Potato USB/Ethernet end, back wall: one cutout, Ethernet part lower than the USB part
    e = POT_END_CUT
    xa, _ = pi_to_box(0, e["y1"])
    xb, _ = pi_to_box(0, e["eth_y1"])
    xc, _ = pi_to_box(0, e["y0"])
    cuts.append(box(xa, xb, INNER_D - 1.0, INNER_D + t, zb, Z_BOARD + e["usb_top"]))
    cuts.append(box(xb - 0.01, xc, INNER_D - 1.0, INNER_D + t, zb, Z_BOARD + e["eth_top"]))
    # Teensy USB cable entry, back wall, in line with the Teensy's socket
    tx, _ = kicad_to_box(TEENSY_X_KICAD, 0)
    cuts.append(box(tx - TEENSY_CABLE_W / 2, tx + TEENSY_CABLE_W / 2, INNER_D - 1.0, INNER_D + t,
                    zb, teensy_usb_z() + TEENSY_CABLE_W / 2))
    return cuts


def teensy_usb_z():
    return Z_BOARD + SOCKET_H + PCB_T + 1.3


def wire_slots():
    """U-slots in the base walls: one per strip output (front), one for the supply pair (left)."""
    t = WALL + 1.0
    z1 = Z_SPLIT + LIP_H + 1.0          # through the lip too
    cuts = []
    for kx in STRIP_X_KICAD:
        x, _ = kicad_to_box(kx, 0)
        w = LED_SLOT_W
        cuts.append(box(x - w / 2, x + w / 2, -t, 1.0, LED_SLOT_Z, z1))
        cuts.append(Pos(x, 1.0, LED_SLOT_Z) * extrude(Plane.XZ * Circle(w / 2), amount=t + 1.0))
    _, y = kicad_to_box(0, GND_PSU_Y_KICAD)
    w = PWR_SLOT_W
    cuts.append(box(-t, 1.0, y - w / 2, y + w / 2, PWR_SLOT_Z, z1))
    cuts.append(Pos(-t, y, PWR_SLOT_Z) * extrude(Plane.YZ * Circle(w / 2), amount=t + 1.0))
    return cuts

# ---------------------------------------------------------------- base


def make_base():
    base = rrect_slab(WALL, -FLOOR, Z_SPLIT) - rrect_slab(0, 0, Z_SPLIT + 1)
    lip = rrect_slab(1.0 - FIT, Z_SPLIT, Z_SPLIT + LIP_H) - rrect_slab(0, Z_SPLIT - 1, Z_SPLIT + LIP_H + 1)
    for c in notch_boxes():   # no lip where a connector overhangs the board edge
        lip -= c
    base += lip
    for c in wire_slots():
        base -= c

    # controller PCB standoffs (M3)
    for hx, hy in PCB_HOLES_KICAD:
        x, y = kicad_to_box(hx, hy)
        base += cyl_z(x, y, 3.5, -0.5, STANDOFF_H)
        base -= cyl_z(x, y, pilot(M3_PILOT, M3_INSERT) / 2, -1.5, STANDOFF_H + 1)
    # Potato standoffs (M2.5)
    for px, py in POT_HOLES_PI:
        x, y = pi_to_box(px, py)
        base += cyl_z(x, y, 3.0, -0.5, STANDOFF_H)
        base -= cyl_z(x, y, pilot(M25_PILOT, M25_INSERT) / 2, -1.5, STANDOFF_H + 1)
    # cover screw bosses: lower half, screw goes up from below
    for bx, by in BOSSES:
        base += boss_shape(bx, by, -0.5, Z_SPLIT)
        base -= cyl_z(bx, by, M3_CLEAR / 2, -FLOOR - 1, Z_SPLIT + 1)
        base -= cyl_z(bx, by, M3_HEAD_D / 2, -FLOOR - 1, -FLOOR + M3_HEAD_H)
    return base


def boss_shape(bx, by, z0, z1):
    """A round boss tied into the nearest wall(s)."""
    s = cyl_z(bx, by, BOSS_R, z0, z1)
    if bx < INNER_W / 4:
        s += box(-0.5, bx, by - BOSS_R, by + BOSS_R, z0, z1)
    if bx > INNER_W * 3 / 4:
        s += box(bx, INNER_W + 0.5, by - BOSS_R, by + BOSS_R, z0, z1)
    if by < INNER_D / 4:
        s += box(bx - BOSS_R, bx + BOSS_R, -0.5, by, z0, z1)
    if by > INNER_D * 3 / 4:
        s += box(bx - BOSS_R, bx + BOSS_R, by, INNER_D + 0.5, z0, z1)
    return s

# ---------------------------------------------------------------- cover


def make_cover():
    z_top = INNER_H
    cover = rrect_slab(WALL, Z_SPLIT, z_top + TOP)
    cover -= rrect_slab(0, Z_SPLIT - 1, z_top)
    lip_recess = rrect_slab(1.0, Z_SPLIT - 1, Z_SPLIT + LIP_H + FIT)   # room for the base's lip
    cover -= lip_recess
    for bx, by in BOSSES:
        cover += boss_shape(bx, by, Z_SPLIT, z_top + 0.5)
        cover -= cyl_z(bx, by, pilot(M3_PILOT, M3_INSERT) / 2, Z_SPLIT - 1, Z_SPLIT + COVER_PILOT_DEPTH)
    cover -= lip_recess - rrect_slab(0, Z_SPLIT - 2, Z_SPLIT + LIP_H + 2)   # bosses stop at the lip
    for c in notch_boxes():
        cover -= c
    # RCA jacks
    for x, lab in zip(RCA_X, RCA_LABELS):
        cover -= teardrop_y(x, RCA_Z, RCA_HOLE, -WALL - 1, 1.0)
        txt = extrude(Plane.XZ * Text(lab, font_size=5.0), amount=1.2)
        cover -= Pos(x, -WALL + 0.6, RCA_Z + 11.0) * txt
    # vents over the Potato
    for i in range(8):
        x = POT_X0 + 7 + i * 6
        cover -= box(x - 1.25, x + 1.25, POT_Y0 + 18, POT_Y1 - 22, z_top - 1, z_top + TOP + 1)
    return cover

# ---------------------------------------------------------------- RCA hole test coupon


def make_coupon():
    sizes = [10.0, 10.5, 11.0, 11.5, 12.0, 12.5]
    plate = box(0, 16 * len(sizes) + 4, 0, 24, 0, WALL)
    for i, d in enumerate(sizes):
        x = 10 + 16 * i
        plate -= cyl_z(x, 10, d / 2, -1, WALL + 1)
        t = extrude(Text(f"{d:g}", font_size=3.5), amount=0.6)
        plate -= Pos(x, 20.5, WALL - 0.6) * t
    return plate

# ---------------------------------------------------------------- dummies for the fit check


def make_dummies():
    d = {}
    d["controller PCB"] = box(PCB_X0, PCB_X0 + PCB_W, PCB_Y0, PCB_Y1, STANDOFF_H, Z_BOARD)
    tx, ty = kicad_to_box(TEENSY_X_KICAD, TEENSY_EDGE_Y_KICAD)
    tz = Z_BOARD + SOCKET_H
    d["Teensy"] = box(tx - 8.9, tx + 8.9, ty - 61.0, ty, tz, tz + PCB_T)
    d["Teensy USB"] = box(tx - 3.75, tx + 3.75, ty - 4.9, ty + 0.7, tz + PCB_T, tz + PCB_T + 2.6)
    uz = teensy_usb_z()
    face = ty + 0.7
    d["micro-USB plug (11 x 7.5, 26 long)"] = box(tx - 5.5, tx + 5.5, face, face + 26.0, uz - 3.75, uz + 3.75)
    d["USB cable to back wall"] = Pos(tx, INNER_D + WALL + 5, uz) * extrude(
        Plane.XZ * Circle(2.25), amount=INNER_D + WALL + 5 - (face + 26.0))
    d["Teensy sockets"] = box(tx - 8.9, tx + 8.9, ty - 61.0, ty, Z_BOARD, tz)
    mx0, my0 = kicad_to_box(161.8, 93.8)
    mx1, my1 = kicad_to_box(188.8, 60.0)
    d["PCM1808 module (+6 mm parts)"] = box(mx0, mx1, my0, my1, Z_BOARD, tz + PCB_T + 6.0)
    for name, (cx, cy) in {"C10 100uF": (109.75, 64.0), "C6 100uF": (195.5, 78.25)}.items():
        x, y = kicad_to_box(cx, cy)
        d[name] = cyl_z(x, y, 3.15, Z_BOARD, Z_BOARD + 11.2)
    gx, gy = kicad_to_box(106.0, 105.5)
    d["GND_PSU terminal"] = box(gx - 4.3, gx + 5.5, gy - 5.1, gy + 5.1, Z_BOARD, Z_BOARD + 10.0)

    d["Potato"] = box(POT_X0, POT_X1, POT_Y0, POT_Y1, STANDOFF_H, Z_BOARD)
    for name, xs, w, h, stick in [("micro-USB", 10.6, 8.0, 3.0, 1.2), ("HDMI", 32.0, 15.2, 6.5, 1.2),
                                  ("audio", 53.5, 7.0, 6.0, 2.0)]:
        x, y = pi_to_box(xs, 0)
        d["Potato " + name] = box(x - 10, x + stick, y - w / 2, y + w / 2, Z_BOARD, Z_BOARD + h)
    for name, yc, w, h in [("Ethernet", 10.25, 15.9, 13.5), ("USB 1", 29.0, 13.1, 16.0),
                           ("USB 2", 47.0, 13.1, 16.0)]:
        x, y = pi_to_box(POT_L, yc)
        d["Potato " + name] = box(x - w / 2, x + w / 2, y - 17, y + 2.1, Z_BOARD, Z_BOARD + h)
    gx0, gy = pi_to_box(7.0, 52.5)
    _, gy1 = pi_to_box(58.0, 52.5)
    d["Potato GPIO header"] = box(gx0 - 2.6, gx0 + 2.6, gy, gy1, Z_BOARD, Z_BOARD + 8.5)

    for i, x in enumerate(RCA_X):
        j = cyl_z(0, 0, 4.7, 0, 8.0) + cyl_z(0, 0, 7.0, 0, 2.5)        # thread + nut, inside
        j += cyl_z(0, 0, 8.0, -WALL - 4.0, -WALL) + cyl_z(0, 0, 5.0, -WALL - 15, -WALL - 4)
        d[f"RCA {i}"] = Pos(x, 0, RCA_Z) * (Rot(-90, 0, 0) * j)
    return d


def fit_check(base, cover, dummies):
    print("Fit check (overlap volume, mm^3; anything above ~0.01 is a collision):")
    bad = 0
    for name, solid in dummies.items():
        for pname, part in (("base", base), ("cover", cover)):
            v = (part & solid).volume
            if v > 0.01:
                bad += 1
                print(f"  {name:32} x {pname:5}: {v:8.2f}")
    print("  clear" if not bad else f"  {bad} collisions")
    return bad

# ---------------------------------------------------------------- main


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="fit check against dummy boards")
    ap.add_argument("--dummies", action="store_true", help="also export dummies.stl for previews")
    a = ap.parse_args()
    os.makedirs(os.path.join(OUT, "preview"), exist_ok=True)

    base, cover, coupon = make_base(), make_cover(), make_coupon()
    ow, od = INNER_W + 2 * WALL, INNER_D + 2 * WALL
    print(f"outside: {ow:.1f} x {od:.1f} x {FLOOR + INNER_H + TOP:.1f} mm "
          f"(base {FLOOR + Z_SPLIT:.1f} + cover {INNER_H + TOP - Z_SPLIT:.1f})")
    print(f"volume: base {base.volume / 1000:.1f} cm^3, cover {cover.volume / 1000:.1f} cm^3")

    export_step(base, os.path.join(OUT, "base.step"))
    export_step(cover, os.path.join(OUT, "cover.step"))
    # STLs in print orientation, sitting on z = 0
    export_stl(Pos(0, 0, FLOOR) * base, os.path.join(OUT, "base.stl"), tolerance=0.01)
    flipped = Rot(180, 0, 0) * cover
    export_stl(Pos(0, 0, -flipped.bounding_box().min.Z) * flipped,
               os.path.join(OUT, "cover.stl"), tolerance=0.01)
    export_stl(coupon, os.path.join(OUT, "rca_coupon.stl"), tolerance=0.01)

    if a.check or a.dummies:
        dummies = make_dummies()
        if a.dummies:
            from build123d import Compound
            export_stl(Compound(list(dummies.values())), os.path.join(OUT, "preview", "dummies.stl"))
            export_stl(base, os.path.join(OUT, "preview", "base_asm.stl"))
            export_stl(cover, os.path.join(OUT, "preview", "cover_asm.stl"))
        if a.check:
            raise SystemExit(1 if fit_check(base, cover, dummies) else 0)


if __name__ == "__main__":
    main()
