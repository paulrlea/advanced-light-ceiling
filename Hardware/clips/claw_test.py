"""Test claws for the Muzata U1SW LED channel (17 x 7 mm aluminium U with a milky diffuser).

The channel has a shallow round groove along each outer side wall. These clips cradle the
channel's back and sides and snap a round ridge into each groove, so nothing reaches over the
diffuser. Every variant is a short slice of the same cross-section, so it prints fast and you can
press a piece of channel into each one and compare.

Run with the CAD venv from the repo root:
    .venv-cad/Scripts/python.exe Hardware/clips/claw_test.py           # STLs into out/
    .venv-cad/Scripts/python.exe Hardware/clips/claw_test.py --check   # also fit check vs channel

Coordinates (cross-section): X across the channel, Y up from the channel's back (the face that
will sit against the ceiling side), diffuser at the top (Y = CH_H). Z is along the channel.
STLs are written with the cross-section flat on the bed: the arms then bend within each layer,
which is the strong direction, and the ridges are traced by perimeters.
"""
import argparse
import math
import os

from build123d import Circle, Compound, Polygon, Pos, Rectangle, Text, export_stl, extrude

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "out")

# ---------------------------------------------------------------- CHANNEL (measured 2026-10-01)
CH_W = 17.0          # outside width
CH_H = 7.0           # back to top of diffuser
# Side groove: a round-bottomed detent, a 3 mm wide chord about 1 mm deep. Calipers gave
# 1.67-4.67 mm below the top; test fits (round 2, claw 8) put it 0.4 mm higher than that.
GROOVE_TOP = 1.27    # top edge of the groove, below the channel top
GROOVE_BOT = 4.27    # bottom edge of the groove, below the channel top
GROOVE_D = 1.0       # depth into the wall
GROOVE_CHORD = GROOVE_BOT - GROOVE_TOP
GROOVE_R = (GROOVE_CHORD ** 2 / 4 + GROOVE_D ** 2) / (2 * GROOVE_D)   # 1.625
GROOVE_Y = CH_H - (GROOVE_TOP + GROOVE_BOT) / 2                       # 4.23 above the back

# ---------------------------------------------------------------- CLAW (shared by all variants)
CLIP_L = 8.0         # length along the channel (print height)
RIDGE_TIP = 0.4      # nose radius of the ridge
LEAD_IN = 35.0       # upper flank (snap-in ramp), degrees from vertical: lower = easier in
HOLD = 55.0          # lower flank (retention), degrees from vertical: higher = holds harder
                     # (LEAD_IN and HOLD can be overridden per variant below)
TOP_MARGIN = 0.8     # arm tips stay at least this far below the channel top
BASE_H = 8.0         # base depth below the channel back (clips.py sets its own per part)
SLOT_D = 6.0         # relief slot depth below the channel back: lengthens the flexing arm
PAD_INSET = 1.0      # pad under the channel stops this far inside each wall (clears corner radii)
LABEL_DEPTH = 0.4

# name, side clearance c, ridge engagement e (past the wall face), groove shift dy, arm thickness t,
# optional {"lead": deg, "hold": deg} flank overrides. e > GROOVE_D preloads: the nose presses on the groove floor and the
# arms stay sprung outward, squeezing the channel. dy is relative to the groove above; rounds 1-2
# were relative to the caliper reading, 0.4 mm lower, so their dy here is 0.4 less than tested.
VARIANTS = [
    ("1", 0.10, 0.8, -0.4, 1.6),   # caliper nominal
    ("2", 0.10, 0.6, -0.4, 1.6),   # shallow ridge: easier in, weaker hold
    ("3", 0.10, 1.0, -0.4, 1.6),   # full-depth ridge
    ("4", 0.10, 0.8, -0.1, 1.6),   # tested as +0.3: best of round 1
    ("5", 0.10, 0.8, -0.7, 1.6),   # tested as -0.3
    ("6", 0.10, 0.8, -0.4, 1.2),   # thinner arms: softer snap
    # round 2: groove 0.4 mm above the caliper reading
    ("7", 0.10, 0.6, 0.0, 1.6),    # shallow ridge
    ("8", 0.10, 0.8, 0.0, 1.6),    # best fit: the baseline from here on, but a weak grip
    ("9", 0.10, 1.0, 0.0, 1.6),    # full-depth ridge
    # round 3: claw 8 with more grip
    ("10", 0.10, 0.80, 0.0, 2.0),             # stiffer arms: ~2x the snap force
    # A bottomed nose with a 35 deg ramp lands on the groove's top lip (floor to lip is ~34 deg),
    # and squeeze there would push the channel out; preloaded claws get a 40 deg ramp.
    ("11", 0.10, 1.15, 0.0, 1.6, {"lead": 40}),   # 0.15 mm preload: constant squeeze
    ("12", 0.10, 1.10, 0.0, 1.8, {"lead": 40}),   # stiffer arms + 0.1 mm preload
    ("13", 0.10, 0.80, 0.0, 1.6, {"hold": 70}),   # steeper holding flank, no other change
]
# one print plate per test round
PLATES = {"claw_test_plate": "1 2 3 4 5 6", "claw_round2_plate": "7 8 9",
          "claw_round3_plate": "8 10 11 12 13"}


def profile(c, e, dy, t, flanks=None, base_h=BASE_H, slot_d=SLOT_D):
    """Cross-section of one claw as a 2D face."""
    lead = (flanks or {}).get("lead", LEAD_IN)
    hold = (flanks or {}).get("hold", HOLD)
    xf = CH_W / 2 + c          # arm inner face
    xo = xf + t                # arm outer face
    yg = GROOVE_Y + dy         # ridge centre height
    y_cap = CH_H - TOP_MARGIN
    slot_w = c + PAD_INSET
    slot_x = CH_W / 2 - PAD_INSET + slot_w / 2

    s = Pos(0, -(base_h + slot_d) / 2) * Rectangle(2 * xo, base_h - slot_d)   # floor
    s += Pos(0, -slot_d / 2) * Rectangle(CH_W - 2 * PAD_INSET, slot_d)                    # pad
    for sx in (-1, 1):
        arm_h = y_cap + base_h
        s += Pos(sx * (xf + t / 2), y_cap - arm_h / 2) * Rectangle(t, arm_h)
        # Ridge: a rounded nose reaching e past the channel's wall face, with straight flanks
        # back to the arm. The upper flank is the snap-in ramp for the channel's bottom corner;
        # both flanks stay inside the groove's arc so the nose can seat.
        cx = xf - (e + c) + RIDGE_TIP
        a, b = math.radians(lead), math.radians(hold)
        ux, uy = cx - RIDGE_TIP * math.cos(a), yg + RIDGE_TIP * math.sin(a)
        lx, ly = cx - RIDGE_TIP * math.cos(b), yg - RIDGE_TIP * math.sin(b)
        uy_f = uy + (xf - ux) / math.tan(a)
        ly_f = ly - (xf - lx) / math.tan(b)
        # counter-clockwise, so the face normal is +Z like the rest of the sketch
        pts = [(xo, ly_f), (xo, uy_f), (xf, uy_f), (ux, uy), (lx, ly), (xf, ly_f)]
        if sx < 0:
            pts = [(-x, y) for x, y in reversed(pts)]
        ridge = Pos(sx * cx, yg) * Circle(RIDGE_TIP) + Polygon(*pts, align=None)
        s += ridge
        # round the bottom of each relief slot
        s -= Pos(sx * slot_x, -slot_d) * Circle(slot_w / 2)
    # trim to the arm envelope: nothing outside the arms or above the tip cap
    s &= Pos(0, (y_cap - base_h) / 2) * Rectangle(2 * xo, y_cap + base_h)
    return s


def channel_profile():
    s = Pos(0, CH_H / 2) * Rectangle(CH_W, CH_H)
    for sx in (-1, 1):
        s -= Pos(sx * (CH_W / 2 + GROOVE_R - GROOVE_D), GROOVE_Y) * Circle(GROOVE_R)
    return s


def make_clip(name, *dims):
    prof = profile(*dims)
    assert len(prof.faces()) == 1, f"claw {name}: profile did not fuse into one face"
    clip = extrude(prof, amount=CLIP_L)
    label = extrude(Pos(0, -BASE_H / 2 + 0.2, CLIP_L - LABEL_DEPTH) * Text(name, font_size=4.0),
                    amount=LABEL_DEPTH)
    return clip - label


def report(check):
    chan = channel_profile()
    bad = False
    print(f"groove: centre {GROOVE_Y:.2f} mm above the back, chord {GROOVE_CHORD:.2f}, "
          f"radius {GROOVE_R:.3f}")
    print("  #  clear  engage  shift  arm  lead hold  flex len  strain*  preload  seated overlap mm^2")
    for name, *dims in VARIANTS:
        c, e, dy, t = dims[:4]
        fl = dims[4] if len(dims) > 4 else {}
        lead, hold = fl.get("lead", LEAD_IN), fl.get("hold", HOLD)
        preload = max(0.0, e - GROOVE_D)
        slot_w = c + PAD_INSET
        flex_len = GROOVE_Y + dy + SLOT_D + slot_w / 2      # ridge to slot bottom
        strain = 1.5 * t * e / flex_len ** 2                 # cantilever tip deflection e
        line = (f" {name:>2}  {c:5.2f}  {e:6.2f}  {dy:+5.2f}  {t:3.1f}  {lead:4.0f} {hold:4.0f}  {flex_len:8.1f}  "
                f"{100 * strain:6.1f}%  {preload:7.2f}")
        if check:
            # Seated, the ridge should sit in the groove without touching solid aluminium. A
            # preloaded arm is sprung outward until its nose rests on the groove floor, so it
            # is checked at that position: anything touching besides the nose would be a flank
            # on a lip. Offset (dy != 0) variants overlap on purpose; a full-depth nose is
            # tangent to the floor, hence the small allowance.
            seated = profile(c + preload, e - preload, dy, t, fl)
            ov = (seated & chan).area
            line += f"  {ov:19.3f}"
            bad |= ov > 0.01 and dy == 0
        print(line)
    print("*peak bending strain while snapping in; PLA yields ~2.5%, PETG ~4%")
    print(" preload: how far the nose presses past the groove floor when seated")
    return bad


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="overlap check against the channel")
    a = ap.parse_args()
    os.makedirs(OUT, exist_ok=True)
    clips = {}
    for v in VARIANTS:
        clips[v[0]] = make_clip(*v)
        export_stl(clips[v[0]], os.path.join(OUT, f"claw_{v[0]}.stl"), tolerance=0.005)
    for plate, names in PLATES.items():
        laid = [Pos((i % 3) * 26.0, (i // 3) * 20.0, 0) * clips[n] for i, n in enumerate(names.split())]
        export_stl(Compound(laid), os.path.join(OUT, f"{plate}.stl"), tolerance=0.005)
    raise SystemExit(1 if report(a.check) else 0)


if __name__ == "__main__":
    main()
