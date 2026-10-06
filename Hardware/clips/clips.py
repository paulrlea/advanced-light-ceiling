"""Ceiling spacers, channel connectors, cable organizers and EMT clips for the Muzata U1SW channel.

The channel parts are the claw 11 profile from claw_test.py (the best feel in round 3: 1.6 mm arms, a
ridge 0.15 mm deeper than the groove so the arms keep squeezing) extruded to length, with
different bases:

- spacer:    25.4 mm along the channel, channel back 12.7 mm off the ceiling (or the EMT clip's
             base), one screw.
- connector: 127 mm along the channel, joins two channel ends butted at its centre mark. Its base
             is deeper than the test clips only so the tall print stands steady.
- organizer: a C-shaped cable tray on the channel's back, 12.7 mm from the channel back to its top.
             The top wall overhangs a 2 mm side opening; cables are pushed through it, flexing the
             top wall, which springs back. Its claw has shorter relief slots and thinner arms
             than claw 11 to fit the height (about the same force).
- organizer_trough / organizer_flap_*: earlier low organizers with the cable space cut into the
             base, open or closed by a compliant flap.
- emt clip:  a saddle for 1/2" EMT conduit running across the channels. It sits on a spacer's
             ceiling face, keyed by two cheeks over the spacer's ends, and the spacer's own screw
             (#8 x 1/2" pan head, driven up from the counterbore) holds it. It is a separate
             print because its ring has to bend within a layer too, and its ring lies at right
             angles to the claw's.

Run with the CAD venv from the repo root:
    .venv-cad/Scripts/python.exe Hardware/clips/clips.py

Writes out/spacer.stl, connector.stl, organizer.stl and emt_clip.stl in print orientation
(cross-section on the bed, so the arms bend within a layer), plus STEP files in the same orientation for Fusion. Coordinates as in
claw_test.py: X across the channel, Y up from the channel back (ceiling at -Y), Z along it.
"""
import math
import os

from build123d import (Box, Circle, Plane, Polygon, Pos, Rectangle, Rot, export_step,
                       export_stl, extrude)

import claw_test as ct

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "out")

CLAW = dict(zip(("name", "c", "e", "dy", "t", "flanks"),
                next(v for v in ct.VARIANTS if v[0] == "11")))
INCH = 25.4

# ---------------------------------------------------------------- SPACER
SPACER_L = INCH          # along the channel
SPACER_H = INCH / 2      # channel back to the spacer's top (ceiling, or EMT clip). Was 1";
                         # halved because the EMT conduit adds its own drop.
# One pan-head screw (#8 or M4) through the spacer into a ceiling anchor or joist. The counterbore
# runs down from the pad, so the head sits deep and a normal-length screw reaches the ceiling;
# drive it before the channel goes in.
SCREW_CLEAR = 4.6        # through hole
HEAD_BORE = 9.5          # counterbore for the head (and the screwdriver)
SCREW_FLOOR = 6.0        # plastic left under the head, at the ceiling face

# ---------------------------------------------------------------- CONNECTOR
CONNECTOR_L = 5 * INCH
CONNECTOR_H = 12.0       # base depth below the channel back: footprint ~20 x 18 mm for the
                         # 127 mm tall print. Must stay under SPACER_H to clear the ceiling.
MARK_DEPTH = 0.6         # centre mark: V notches on both sides of the base

# ---------------------------------------------------------------- CABLE ORGANIZER
ORG_L = 15.0             # along the channel
ORG_H = INCH / 2         # channel back to the organizer's top
ORG_ROOF = 2.0           # plastic left between the trough and the channel back
ORG_WALL = 2.0           # trough walls: beside the relief slots, and the outer walls
ORG_BRIDGE = 2.0         # plastic under each relief slot, where the arms root
ORG_LIP = 2.0            # inward lips at the trough's open face
ORG_LIP_T = 1.5
# C organizer (organizer.stl). Its claw is claw 11's ridge on a shorter, thinner arm so it fits
# under 12.7 mm: force goes with (t / L)^3 and snap-in strain with t / L^2, so 1.2 mm arms on a
# 3.5 mm slot keep ~93% of claw 11's force at 3.0% strain (claw 11: 1.6 mm, 6 mm slot, 2.4%).
LOW_ARM_T = 1.2
LOW_SLOT_D = 3.5
LOW_FLOOR = 1.5          # under the relief slots, where the arms root
C_H = INCH / 2           # channel back to the tray top
C_WALL = 1.6             # closed side and open side walls; the top is the same so the
                         # rounded corner is concentric
C_CORNER_R = 3.0         # outside radius of the corner between the closed side and the top
C_LIP = 1.2              # lip hanging from the top wall's free end
C_GAP = 2.0              # side opening between the lip and the open side's short wall
C_CHAMFER = 0.8          # lead-in on the outside edges of the opening
# The claw's pad is hollowed into a pocket that opens into the cable space, leaving a C_WALL roof
# under the channel and C_WALL walls beside the relief slots.

# Trough organizer (organizer_trough.stl) and its flap version: one compliant flap closes the trough. It is rooted on the -X wall and its tip rests
# just inside a ledge on the +X side. Pushing a cable in bends the flap into the trough; pulling
# one out presses the flap onto the ledge, which stops it. To take cables out, press the flap tip
# in. One long flap rather than two meeting in the middle: the bend strain is about half.
ORG_FLAP_T = (0.6, 0.8)  # flap thicknesses to try (0.8 = two 0.4 mm lines)
ORG_LEDGE_X = 4.0        # ledge runs from the +X wall in to here; the opening is under the flap
ORG_FLAP_TIP_X = 5.0     # flap tip: 1 mm over the ledge, and clear of the bridge above it
ORG_FLAP_GAP = 0.4       # between the flap and the ledge, so they print apart

# ---------------------------------------------------------------- EMT CLIP
# 2D coordinates for its profile: h along the channel (= Z), v up toward the ceiling (= -Y), with
# v = 0 on the spacer's ceiling face. Extruded across the channel (along the conduit).
EMT_OD = 17.93           # 1/2" EMT, 0.706" nominal
EMT_ID = 17.8            # ring bore. The 18.0 print was right once lined with printer paper
                         # (~0.1 mm, on both sides of the conduit), so 0.2 mm smaller.
EMT_RING = 3.0           # ring wall (compliance was right at 3.0 on the 18.0 bore)
EMT_LIP_GAP = 15.19      # between the two rounded lips: right as printed on the 18.0 bore, so
                         # the opening angle is solved from it. The ring spreads ~2.7 mm.
EMT_OPEN_MID = 10.0      # opening centre, degrees from +h toward +v: it faces sideways along the
                         # channel, so the clip's weight hangs on the closed top of the ring.
_half = math.degrees(math.asin((EMT_LIP_GAP + EMT_RING) / (2 * (EMT_ID / 2 + EMT_RING / 2))))
EMT_OPEN = (EMT_OPEN_MID - _half, EMT_OPEN_MID + _half)
EMT_BASE = 8.0           # plastic between the spacer and the conduit
EMT_PILOT = 3.3          # for the #8 screw coming up through the spacer floor
EMT_FIT = 0.15           # per side, cheeks to spacer ends
EMT_CHEEK_H = 4.0        # cheeks hang this far down over the spacer's ends (stops it turning)
EMT_CHEEK_T = 2.5


def claw_profile(base_h):
    return ct.profile(CLAW["c"], CLAW["e"], CLAW["dy"], CLAW["t"], CLAW["flanks"], base_h=base_h)


def claw(length, base_h):
    p = claw_profile(base_h)
    assert len(p.faces()) == 1, "profile did not fuse into one face"
    return extrude(p, amount=length)


def teardrop_hole(d, y_top, y_bot, z):
    """Hole along Y at x = 0, pointed toward +Z (up as printed) so it needs no support."""
    r = d / 2
    k = r / math.sqrt(2)
    shape = Circle(r) + Polygon((0, 0), (k, k), (0, r * math.sqrt(2)), (-k, k), align=None)
    return Pos(0, y_top, z) * extrude(Plane.XZ * shape, amount=y_top - y_bot)


assert CONNECTOR_H <= SPACER_H and ORG_H <= SPACER_H and C_H <= SPACER_H,     "a part stands taller than the spacers"


def make_spacer():
    body = claw(SPACER_L, SPACER_H)
    z = SPACER_L / 2
    body -= teardrop_hole(SCREW_CLEAR, 0.1, -SPACER_H - 0.1, z)
    body -= teardrop_hole(HEAD_BORE, 0.1, -SPACER_H + SCREW_FLOOR, z)
    return body


def make_connector():
    body = claw(CONNECTOR_L, CONNECTOR_H)
    xo = ct.CH_W / 2 + CLAW["c"] + CLAW["t"]
    y_top = -(ct.SLOT_D + 1.5)          # keep the mark off the flexing arms
    h = CONNECTOR_H + y_top
    side = MARK_DEPTH * math.sqrt(2)
    for sx in (-1, 1):
        body -= Pos(sx * xo, y_top - h / 2, CONNECTOR_L / 2) * Rot(0, 45, 0) * Box(side, h, side)
    return body


def _rect(xa, xb, ya, yb):
    return Pos((xa + xb) / 2, (ya + yb) / 2) * Rectangle(abs(xb - xa), abs(yb - ya))


def organizer_trough(flap=False):
    """Cable space: narrow between the relief slots, wide below them, lips at the open face.
    With flap=True the -X lip goes and the +X lip becomes the flap's ledge."""
    xo = ct.CH_W / 2 + CLAW["c"] + CLAW["t"]
    slot_bot = -(ct.SLOT_D + (CLAW["c"] + ct.PAD_INSET) / 2)
    xn = ct.CH_W / 2 - ct.PAD_INSET - ORG_WALL           # narrow part half-width
    xw = xo - ORG_WALL                                   # wide part half-width
    yw = slot_bot - ORG_BRIDGE                           # where it widens
    t = _rect(-xn, xn, -ORG_H - 1, -ORG_ROOF) + _rect(-xw, xw, -ORG_H - 1, yw)
    lip_top = -ORG_H + ORG_LIP_T
    if flap:
        t -= _rect(ORG_LEDGE_X, xw, -ORG_H - 1, lip_top)
    else:
        for sx in (-1, 1):
            t -= _rect(sx * xw, sx * (xw - ORG_LIP), -ORG_H - 1, lip_top)
    return t & _rect(-xo, xo, -ORG_H, 0)


def trough_profile(flap_t=None):
    s = claw_profile(ORG_H) - organizer_trough(flap_t is not None)
    if flap_t is not None:
        xw = ct.CH_W / 2 + CLAW["c"] + CLAW["t"] - ORG_WALL
        y0 = -ORG_H + ORG_LIP_T + ORG_FLAP_GAP
        s += _rect(-xw - 0.5, ORG_FLAP_TIP_X, y0, y0 + flap_t)
    return s


def low_claw_profile(base_h):
    return ct.profile(CLAW["c"], CLAW["e"], CLAW["dy"], LOW_ARM_T, CLAW["flanks"],
                      base_h=base_h, slot_d=LOW_SLOT_D)


def organizer_geometry():
    xo = ct.CH_W / 2 + CLAW["c"] + LOW_ARM_T
    slot_bot = -(LOW_SLOT_D + (CLAW["c"] + ct.PAD_INSET) / 2)
    yf = slot_bot - LOW_FLOOR                            # bottom of the claw base
    yg0 = -C_H + C_WALL + C_LIP                          # opening, ceiling side
    return xo, slot_bot, yf, yg0, yg0 + C_GAP


def organizer_profile():
    """Claw plus the C: closed side on -X with a rounded corner, top wall, lip and short wall
    on +X with the opening between them."""
    xo, _, yf, yg0, yg1 = organizer_geometry()
    w, r, h = C_WALL, C_CORNER_R, C_H
    cc = Pos(-xo + r, -h + r)                            # corner centre
    outer = _rect(-xo, xo, -h, yf + 0.01) - _rect(-xo, -xo + r, -h, -h + r) + cc * Circle(r)
    inner = (_rect(-xo + w, xo - w, -h + w, yf) - _rect(-xo + w, -xo + r, -h + w, -h + r)
             + cc * Circle(r - w))
    s = low_claw_profile(-yf) + (outer - inner)
    xp = ct.CH_W / 2 - ct.PAD_INSET - w                  # pocket in the pad
    s -= _rect(-xp, xp, yf - 0.5, -w)
    s -= _rect(xo - w - 0.1, xo + 0.1, yg0, yg1)
    k = C_CHAMFER
    s -= Polygon((xo + 0.1, yg0 + 0.1), (xo - k, yg0 + 0.1), (xo + 0.1, yg0 - k - 0.1), align=None)
    s -= Polygon((xo + 0.1, yg1 - 0.1), (xo + 0.1, yg1 + k + 0.1), (xo - k, yg1 - 0.1), align=None)
    return s


def make_organizer():
    p = organizer_profile()
    assert len(p.faces()) == 1, "organizer profile did not fuse into one face"
    return extrude(p, amount=ORG_L)


def organizer_report():
    xo, slot_bot, yf, yg0, yg1 = organizer_geometry()
    chan = ct.channel_profile()
    pre = max(0.0, CLAW["e"] - ct.GROOVE_D)
    seated = ct.profile(CLAW["c"] + pre, CLAW["e"] - pre, CLAW["dy"], LOW_ARM_T, CLAW["flanks"],
                        base_h=-yf, slot_d=LOW_SLOT_D)
    ref_len = ct.GROOVE_Y + CLAW["dy"] - (-(ct.SLOT_D + (CLAW["c"] + ct.PAD_INSET) / 2))
    flex = ct.GROOVE_Y + CLAW["dy"] - slot_bot
    strain = 1.5 * LOW_ARM_T * CLAW["e"] / flex ** 2
    force = (LOW_ARM_T / CLAW["t"]) ** 3 * (ref_len / flex) ** 3
    inner_h = yf - (-C_H + C_WALL)
    xp = ct.CH_W / 2 - ct.PAD_INSET - C_WALL
    area = (2 * (xo - C_WALL) * inner_h - (2 - math.pi / 2) * (C_CORNER_R - C_WALL) ** 2
            + 2 * xp * (-C_WALL - yf))
    print(f"organizer: {C_H:.1f} mm tall; low claw {LOW_ARM_T} mm arms, flex {flex:.1f} mm, "
          f"snap-in strain {100 * strain:.1f}%, ~{100 * force:.0f}% of claw 11's force, seated "
          f"overlap {(seated & chan).area:.3f} mm^2")
    print(f"  cable space {area:.0f} mm^2: {2 * (xo - C_WALL):.1f} wide x {inner_h:.1f} tall, plus a "
          f"{2 * xp:.1f} x {-C_WALL - yf:.1f} pocket in the pad; side opening "
          f"{C_GAP:.1f} mm, {yg0 + C_H:.1f}-{yg1 + C_H:.1f} mm below the top")


def make_trough(flap_t=None):
    p = trough_profile(flap_t)
    assert len(p.faces()) == 1, "organizer profile did not fuse into one face"
    return extrude(p, amount=ORG_L)


def flap_report():
    xw = ct.CH_W / 2 + CLAW["c"] + CLAW["t"] - ORG_WALL
    slot_bot = -(ct.SLOT_D + (CLAW["c"] + ct.PAD_INSET) / 2)
    y_flap = -ORG_H + ORG_LIP_T + ORG_FLAP_GAP
    length = ORG_FLAP_TIP_X + xw
    space = organizer_trough(True) - _rect(-xw, xw, -ORG_H - 1, y_flap + max(ORG_FLAP_T))
    print(f"organizer flap: {length:.1f} mm long, opening {ORG_LEDGE_X + xw:.1f} mm, cable space "
          f"behind it {space.area:.0f} mm^2; room to swing in under the slot bridge "
          f"{slot_bot - ORG_BRIDGE - y_flap - max(ORG_FLAP_T):.1f} mm at the root end")
    for t in ORG_FLAP_T:
        # cantilever strain with the tip lifted far enough to pass a 5 mm cable
        print(f"  {t} mm flap: {100 * 1.5 * t * 5.5 / length ** 2:.1f}% bend to pass a 5 mm cable")


def emt_profile():
    ri, ro = EMT_ID / 2, EMT_ID / 2 + EMT_RING
    vc = EMT_BASE + ri                                   # conduit centre
    half = SPACER_L / 2 + EMT_FIT                        # socket half-length
    w = half + EMT_CHEEK_T
    def rect(xa, xb, ya, yb):
        return Pos((xa + xb) / 2, (ya + yb) / 2) * Rectangle(abs(xb - xa), abs(yb - ya))
    s = rect(-w, w, -EMT_CHEEK_H, EMT_BASE) - rect(-half, half, -EMT_CHEEK_H - 1, 0)
    s += Pos(0, vc) * Circle(ro)
    s += rect(-ro, 0, EMT_BASE - 1, vc)                  # web under the closed side
    s -= Pos(0, vc) * Circle(ri)
    a0, a1 = EMT_OPEN
    n = 24
    arc = [(math.cos(math.radians(a0 + (a1 - a0) * i / n)) * (ro + 1),
            vc + math.sin(math.radians(a0 + (a1 - a0) * i / n)) * (ro + 1)) for i in range(n + 1)]
    s -= Polygon((0, vc), *arc, align=None)
    s += rect(0, w, EMT_BASE - 1.5, EMT_BASE) - Pos(0, vc) * Circle(ri)   # opening cut nicks the base
    rm = (ri + ro) / 2
    for a in EMT_OPEN:                                   # round the two lips
        s += Pos(rm * math.cos(math.radians(a)), vc + rm * math.sin(math.radians(a)))             * Circle(EMT_RING / 2)
    return s


def make_emt_clip():
    p = emt_profile()
    assert len(p.faces()) == 1, "emt profile did not fuse into one face"
    width = 2 * (ct.CH_W / 2 + CLAW["c"] + CLAW["t"])  # same as the spacer, across the channel
    body = extrude(p, amount=width)
    return body - teardrop_hole(EMT_PILOT, EMT_BASE - 1.0, -0.1, width / 2)


def emt_assembly_check(spacer, clip):
    """Put the clip on a spacer with a conduit through it; report any collisions."""
    from build123d import Cylinder
    width = clip.bounding_box().size.Z
    # local h -> Z, v -> -Y, extrusion -> X
    place = Plane(origin=(-width / 2, -SPACER_H, SPACER_L / 2), x_dir=(0, 0, 1), z_dir=(1, 0, 0))
    placed = place.location * clip
    vc = EMT_BASE + EMT_ID / 2
    conduit = Pos(0, -SPACER_H - vc, SPACER_L / 2) * Rot(0, 90, 0) * Cylinder(EMT_OD / 2, 60)
    hit_sp = (placed & spacer).volume
    hit_cd = (placed & conduit).volume
    bb = placed.bounding_box()
    print(f"emt clip on spacer: overlap with spacer {hit_sp:.3f} mm^3, with conduit "
          f"{hit_cd:.1f} mm^3 (bore {EMT_ID} on {EMT_OD} OD: {(EMT_OD - EMT_ID) / 2:.3f} mm "
          f"grip per side, intended); conduit centre {SPACER_H + vc:.1f} mm above the channel "
          f"back, clip top {-bb.min.Y:.1f}")
    return placed, conduit


def main():
    os.makedirs(OUT, exist_ok=True)
    chan = ct.channel_profile()
    pre = max(0.0, CLAW["e"] - ct.GROOVE_D)
    seated = ct.profile(CLAW["c"] + pre, CLAW["e"] - pre, CLAW["dy"], CLAW["t"], CLAW["flanks"])
    print(f"claw {CLAW['name']}: preload {pre:.2f} mm, seated overlap with channel "
          f"{(seated & chan).area:.3f} mm^2")
    tb = organizer_trough().bounding_box()
    xo = ct.CH_W / 2 + CLAW["c"] + CLAW["t"]
    organizer_report()
    print(f"organizer_trough: {ORG_H:.1f} mm tall; cable trough {organizer_trough().area:.0f} mm^2, "
          f"{tb.size.X:.1f} wide x {tb.size.Y:.1f} deep, opening "
          f"{2 * (xo - ORG_WALL - ORG_LIP):.1f} mm")
    spacer, emt = make_spacer(), make_emt_clip()
    placed, conduit = emt_assembly_check(spacer, emt)
    from build123d import Compound
    export_step(Compound([spacer, placed, conduit]), os.path.join(OUT, "emt_assembly.step"))
    flap_report()
    parts = [("spacer", spacer), ("connector", make_connector()),
             ("organizer", make_organizer()), ("organizer_trough", make_trough()),
             ("emt_clip", emt)]
    parts += [(f"organizer_flap_{t}", make_trough(t)) for t in ORG_FLAP_T]
    for name, part in parts:
        assert len(part.solids()) == 1, f"{name} is not one solid"
        bb = part.bounding_box()
        print(f"{name}: {bb.size.X:.1f} wide x {bb.size.Y:.1f} tall (profile) x "
              f"{bb.size.Z:.1f} long, {part.volume / 1000:.1f} cm^3 solid")
        export_stl(part, os.path.join(OUT, f"{name}.stl"), tolerance=0.005)
        export_step(part, os.path.join(OUT, f"{name}.step"))


if __name__ == "__main__":
    main()
