"""Flat diagrams for the build guide, drawn from the default layout's numbers.

    python Hardware/diagrams/svg_diagrams.py

Writes into img/:
- layout_top.svg       the ceiling from below: strips, conduits, outputs, the bundle
- strip_side.svg       one strip from the side: conduits, clips, channel joint, staggered diffuser
- wiring_option_b.svg  one feed per pair (serpentine pairs), the whole ceiling
- wiring_option_a.svg  one feed per strip (as first built), the whole ceiling

Plain Python, no dependencies. The numbers come from sim/layouts/default.json, so a changed
layout redraws.
"""
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..", "..")
IMG = os.path.join(HERE, "img")
LAYOUT = json.load(open(os.path.join(ROOT, "sim", "layouts", "default.json")))

STRIPS = LAYOUT["strip_count"]
LEN_M = LAYOUT["strip_length_m"]
SPACING_CM = LAYOUT["spacing_cm"]
ROOM_CM = LAYOUT["room_cm"][0]
CONDUITS_M = [0.25 + 0.5 * i for i in range(int(round(LEN_M / 0.5)))]   # 0.25, 0.75, ...
BUNDLE = 0                                   # conduit 1 carries the bundle
PINS = [26, 27, 25, 24, 28]                  # outputs right to left (Visualizer LED_PINS)
OUT_COLORS = ["#d62728", "#2ca02c", "#1f77b4", "#e6a100", "#9467bd"]   # LED_Test mode 5 order

INK, MUTED, ALU, PRINT, PRINT2, CONDUIT = "#222", "#777", "#9aa0a6", "#ef7b22", "#3a73cc", "#8a8f95"
RED, BLACK, GREEN = "#c62828", "#222", "#2e7d32"
FONT = "font-family:Segoe UI,Helvetica,Arial,sans-serif"


class Svg:
    def __init__(self, w, h):
        self.w, self.h, self.items = w, h, []
        self.rect(0, 0, w, h, fill="#ffffff")

    def add(self, s):
        self.items.append(s)

    def rect(self, x, y, w, h, fill="none", stroke="none", sw=1, rx=0, extra=""):
        self.add(f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{rx}" '
                 f'fill="{fill}" stroke="{stroke}" stroke-width="{sw}" {extra}/>')

    def line(self, x1, y1, x2, y2, stroke=INK, sw=1.5, dash=None, marker=None):
        d = f' stroke-dasharray="{dash}"' if dash else ""
        m = f' marker-end="url(#{marker})"' if marker else ""
        self.add(f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="{stroke}" '
                 f'stroke-width="{sw}" stroke-linecap="round"{d}{m}/>')

    def path(self, pts, stroke=INK, sw=2, dash=None, marker=None):
        d = "M " + " L ".join(f"{x:.1f} {y:.1f}" for x, y in pts)
        da = f' stroke-dasharray="{dash}"' if dash else ""
        m = f' marker-end="url(#{marker})"' if marker else ""
        self.add(f'<path d="{d}" fill="none" stroke="{stroke}" stroke-width="{sw}" '
                 f'stroke-linejoin="round" stroke-linecap="round"{da}{m}/>')

    def circle(self, x, y, r, fill="none", stroke=INK, sw=1.5):
        self.add(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"/>')

    def text(self, x, y, s, size=14, anchor="start", fill=INK, weight="normal", rotate=None):
        r = f' transform="rotate({rotate} {x:.1f} {y:.1f})"' if rotate is not None else ""
        s = s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        self.add(f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" text-anchor="{anchor}" '
                 f'fill="{fill}" font-weight="{weight}" style="{FONT}"{r}>{s}</text>')

    def dim(self, x1, y, x2, label, tick=6, above=True):
        self.line(x1, y, x2, y, stroke=MUTED, sw=1)
        for x in (x1, x2):
            self.line(x, y - tick, x, y + tick, stroke=MUTED, sw=1)
        self.text((x1 + x2) / 2, y - 6 if above else y + 16, label, 12, "middle", MUTED)

    def vdim(self, x, y1, y2, label, tick=6):
        self.line(x, y1, x, y2, stroke=MUTED, sw=1)
        for y in (y1, y2):
            self.line(x - tick, y, x + tick, y, stroke=MUTED, sw=1)
        self.text(x - 8, (y1 + y2) / 2, label, 12, "middle", MUTED, rotate=-90)

    def save(self, name):
        defs = "".join(
            f'<marker id="arrow{c[1:]}" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" '
            f'markerHeight="7" orient="auto-start-reverse"><path d="M0 0 L10 5 L0 10 z" fill="{c}"/></marker>'
            for c in (INK, RED, GREEN, MUTED, *OUT_COLORS))
        body = "\n".join(self.items)
        svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{self.w}" height="{self.h}" '
               f'viewBox="0 0 {self.w} {self.h}">\n<defs>{defs}</defs>\n{body}\n</svg>\n')
        with open(os.path.join(IMG, name), "w", encoding="utf-8") as f:
            f.write(svg)
        print(f"img/{name}")


def arrow(c):
    return "arrow" + c[1:]


def output_of(pos):
    """Position 1..N (left to right) -> (output index into PINS, 0 = first strip on it)."""
    from_right = STRIPS - pos                   # 0 for the rightmost strip
    return from_right // 2, from_right % 2


# ---------------------------------------------------------------- top view

def layout_top():
    s = Svg(1180, 960)
    k = 2.0                                     # px per cm
    ox, oy = 250, 110                           # room's top-left (north-west corner)
    room = ROOM_CM * k
    s.text(590, 40, "Ceiling layout, looking up (default: 10 × 2 m strips)", 22, "middle", weight="bold")
    s.rect(ox, oy, room, room, fill="#fafafa", stroke=INK, sw=2)
    s.text(ox + room / 2, oy - 12, "NORTH (strip tops)", 13, "middle", MUTED)
    s.text(ox + room / 2, oy + room + 22, "SOUTH: data and power enter here", 13, "middle", MUTED)
    span = (STRIPS - 1) * SPACING_CM
    x0 = ox + (ROOM_CM - span) / 2 * k
    y_s = oy + (ROOM_CM + LEN_M * 100) / 2 * k  # strips' south end
    y_n = y_s - LEN_M * 100 * k

    def xs(pos):
        return x0 + (pos - 1) * SPACING_CM * k

    def yc(m):
        return y_s - m * 100 * k

    # conduits
    for i, m in enumerate(CONDUITS_M):
        y = yc(m)
        s.rect(xs(1) - 30, y - 4, span * k + 60, 8, fill=CONDUIT, rx=4)
        s.text(xs(STRIPS) + 40, y + 5, f"c{i + 1} · {m:.2f} m", 13, fill=INK)
    # strips, coloured by output
    for pos in range(1, STRIPS + 1):
        out, nth = output_of(pos)
        c = OUT_COLORS[out]
        s.rect(xs(pos) - 5, y_n, 10, y_s - y_n, fill=c, stroke=INK, sw=0.8)
        s.text(xs(pos), y_s + 44, str(pos), 13, "middle")
    s.text(xs(1) - 40, y_s + 44, "position", 12, "end", MUTED)
    for out, pin in enumerate(PINS):
        right = STRIPS - 2 * out
        xa, xb = xs(right - 1), xs(right)
        s.line(xa - 6, y_s + 56, xb + 6, y_s + 56, stroke=OUT_COLORS[out], sw=3)
        s.text((xa + xb) / 2, y_s + 74, f"pin {pin}", 12, "middle")
    # bundle and controller off the west end of conduit 1 (either end works)
    yb = yc(CONDUITS_M[BUNDLE]) + 9
    s.path([(ox - 90, yb), (xs(STRIPS) + 10, yb)], stroke=INK, sw=3)
    s.rect(ox - 240, yb - 34, 150, 68, fill="#fff", stroke=INK, sw=1.5, rx=6)
    s.text(ox - 165, yb - 10, "controller,", 13, "middle")
    s.text(ox - 165, yb + 8, "12 V supply,", 13, "middle")
    s.text(ox - 165, yb + 26, "fuse block", 13, "middle")
    s.text(ox - 165, yb + 56, "wire bundle", 12, "middle", MUTED)
    s.text(ox - 165, yb + 72, "on conduit 1", 12, "middle", MUTED)
    # dimensions
    s.dim(xs(1), oy + 28, xs(STRIPS), f"9 × {SPACING_CM} cm = {span:.1f} cm")
    s.dim(xs(STRIPS), oy + 28, xs(STRIPS) + SPACING_CM * k, f"{SPACING_CM} cm")
    s.dim(ox, oy + room + 50, ox + room, f"room {ROOM_CM:.0f} cm (12 ft)", above=False)
    s.vdim(xs(1) - 50, y_n, y_s, f"{LEN_M:.0f} m strips")
    s.vdim(ox - 14, oy, y_n, f"{(ROOM_CM - LEN_M * 100) / 2:.0f} cm")
    # legend
    s.text(ox, 930, "Strip colour = controller output (LED_Test mode 5 shows the same colours). On each "
           "output the right-hand strip is the 1st.", 13, fill=MUTED)
    s.save("layout_top.svg")


# ---------------------------------------------------------------- side view of one strip

def strip_side():
    s = Svg(1200, 520)
    k = 500                                     # px per metre along the strip
    x0 = 100
    s.text(600, 36, "One strip from the side (heights not to scale)", 22, "middle", weight="bold")

    def x(m):
        return x0 + m * k

    y_ceil, y_cond, y_ch, ch_h, y_diff = 90, 128, 196, 22, 228
    s.rect(x(-0.1), y_ceil - 14, x(LEN_M + 0.1) - x(-0.1), 14, fill="#e8e4dc", stroke="none")
    s.text(x(-0.1), y_ceil - 22, "ceiling", 12, fill=MUTED)
    for i, m in enumerate(CONDUITS_M):
        s.circle(x(m), y_cond, 18, fill=CONDUIT, stroke=INK)
        s.rect(x(m) - 14, y_cond + 16, 28, 26, fill=PRINT2, stroke=INK, sw=1)        # EMT clip
        s.rect(x(m) - 14, y_cond + 42, 28, 26, fill=PRINT, stroke=INK, sw=1)         # spacer
        s.text(x(m), y_cond + 5, str(i + 1), 13, "middle", "#fff", "bold")
    # channel pieces with the connector over the joint
    for a, b in ((0, 1.0), (1.0, LEN_M)):
        s.rect(x(a) + 1, y_ch, x(b) - x(a) - 2, ch_h, fill=ALU, stroke=INK, sw=1)
    s.rect(x(1.0) - 0.127 / 2 * k, y_ch - 18, 0.127 * k, 18, fill=PRINT, stroke=INK, sw=1)
    # strip with LEDs
    for i in range(int(LEN_M * 30)):
        s.rect(x((i + 0.5) / 30) - 2, y_ch + ch_h - 7, 4, 4, fill="#fffbe0", stroke="#999", sw=0.5)
    # diffuser: half, whole metres, half
    pieces, m = [], 0.0
    for length in [0.5] + [1.0] * int(LEN_M - 1) + [0.5]:
        pieces.append((m, m + length))
        m += length
    for i, (a, b) in enumerate(pieces):
        s.rect(x(a) + 1.5, y_diff, x(b) - x(a) - 3, 10, fill="#ffffff" if i % 2 else "#f1f1f1",
               stroke=INK, sw=1)
        s.text((x(a) + x(b)) / 2, y_diff + 30, f"{b - a:g} m diffuser", 13, "middle")
    # callouts
    s.text(x(1.0), y_ch - 44, "connector over the", 12, "middle")
    s.text(x(1.0), y_ch - 28, "channel joint (1.0 m)", 12, "middle")
    for a, _ in pieces[1:]:
        s.line(x(a), y_diff + 10, x(a), y_diff + 52, stroke=GREEN, sw=1.5, dash="4 3")
    s.text(x(0.5), y_diff + 68, "diffuser joints at 0.5 m and 1.5 m: never on the channel joint", 12,
           "start", GREEN)
    s.text(x(0.5), y_ch - 8, "channel piece, 1 m", 12, "middle")
    s.text(x(1.5), y_ch - 8, "channel piece, 1 m", 12, "middle")
    s.text(x(0) - 8, y_ch + 16, "S", 16, "end", weight="bold")
    s.text(x(LEN_M) + 8, y_ch + 16, "N", 16, "start", weight="bold")
    # dimensions along the strip
    yd = 360
    marks = [0.0] + CONDUITS_M + [LEN_M]
    for a, b in zip(marks, marks[1:]):
        s.dim(x(a), yd, x(b), f"{(b - a) * 100:.0f} cm")
    s.dim(x(0), yd + 40, x(LEN_M), f"{LEN_M:.2f} m strip (60 LEDs)")
    # legend
    ly = 460
    for i, (c, t) in enumerate(((CONDUIT, "1/2\" EMT conduit"), (PRINT2, "EMT clip (print)"),
                                (PRINT, "spacer / connector (print)"), (ALU, "aluminium channel"))):
        s.rect(100 + i * 260, ly - 12, 16, 16, fill=c, stroke=INK, sw=1)
        s.text(124 + i * 260, ly + 1, t, 13)
    s.text(100, ly + 36, "Stack at each conduit: ceiling → conduit (strapped flush) → EMT clip → spacer → "
           "channel. Channel face ≈ 46 mm below the ceiling.", 13, fill=MUTED)
    s.save("strip_side.svg")


# ---------------------------------------------------------------- wiring, whole ceiling

def wiring(option):
    s = Svg(1060, 760)
    k = 2.0
    span = (STRIPS - 1) * SPACING_CM
    x0, y_s = 150, 530
    y_n = y_s - LEN_M * 100 * k
    title = {"B": "Option B: one feed per pair (recommended)",
             "A": "Option A: one feed per strip (the first ceiling)"}[option]
    s.text(530, 40, title, 22, "middle", weight="bold")
    s.text(530, 66, "Looking up. Each output drives two neighbouring strips.", 14, "middle", MUTED)

    def xs(pos):
        return x0 + (pos - 1) * SPACING_CM * k

    def yc(m):
        return y_s - m * 100 * k

    for i, m in enumerate(CONDUITS_M):
        s.rect(xs(1) - 30, yc(m) - 3, span * k + 60, 6, fill="#d5d8dc", rx=3)
        s.text(xs(1) - 40, yc(m) + 4, f"c{i + 1}", 12, "end", MUTED)
    s.text(xs(1) - 40, y_n - 8, "N", 16, "end", weight="bold")
    s.text(xs(1) - 40, y_s + 6, "S", 16, "end", weight="bold")
    yb = yc(CONDUITS_M[BUNDLE]) + 12
    ctl_x = xs(STRIPS) + 120
    off = 9                                      # wires run beside the strip (on its back)
    for pos in range(1, STRIPS + 1):
        out, nth = output_of(pos)
        c = OUT_COLORS[out]
        s.rect(xs(pos) - 4, y_n, 8, y_s - y_n, fill="#eceff1", stroke=c, sw=2)
        up = option == "A" or nth == 0
        ya, yb2 = (y_s - 12, y_n + 12) if up else (y_n + 12, y_s - 12)
        s.line(xs(pos), ya, xs(pos), yb2, stroke=c, sw=2, marker=arrow(c))
        s.text(xs(pos), y_s + 28, str(pos), 13, "middle")
    for out, pin in enumerate(PINS):
        right = STRIPS - 2 * out
        s.text((xs(right - 1) + xs(right)) / 2, y_s + 50, f"pin {pin}", 12, "middle")
    # bundle along c1 to the controller
    s.path([(xs(1) - 6, yb), (ctl_x, yb)], stroke=INK, sw=4)
    s.rect(ctl_x, yb - 40, 120, 80, fill="#fff", stroke=INK, sw=1.5, rx=6)
    s.text(ctl_x + 60, yb - 14, "controller", 13, "middle")
    s.text(ctl_x + 60, yb + 4, "12 V supply", 13, "middle")
    s.text(ctl_x + 60, yb + 22, "fuse block", 13, "middle")
    for out in range(len(PINS)):
        first, second = STRIPS - 2 * out, STRIPS - 2 * out - 1    # positions
        c = OUT_COLORS[out]
        x1, x2 = xs(first), xs(second)
        yj = yc(CONDUITS_M[-1]) - 10           # jumper crosses beside the last conduit
        if option == "B":
            # feed: bundle -> along the 1st strip's back to its south end
            s.path([(x1 + off, yb), (x1 + off, y_s + 4), (x1 + 3, y_s + 4)], stroke=INK, sw=3)
            # jumper at the north end, crossing at the last conduit
            s.path([(x1 + off, y_n - 4), (x1 + off, yj), (x2 + off, yj), (x2 + off, y_n - 4)],
                   stroke=c, sw=3)
        else:
            for x in (x1, x2):                 # a power feed to every strip
                s.path([(x + off, yb), (x + off, y_s + 4), (x + 3, y_s + 4)], stroke=INK, sw=3)
            s.path([(x1 - off, yb), (x1 - off, y_s + 8)], stroke=INK, sw=2, dash="2 3")   # data
            # return jumper: north end of the 1st, back to the last conduit, across, down the 2nd
            s.path([(x1 - off, y_n - 4), (x1 - off, yj), (x2 - off, yj), (x2 - off, y_s + 8)],
                   stroke=c, sw=2.5, dash="7 4")
    # legend
    ly = 625
    if option == "B":
        items = [(INK, 4, None, "bundle zip-tied along conduit 1"),
                 (INK, 3, None, "feed: 12 V + GND + data, 18 AWG, 5 A fuse (~30 cm along the strip)"),
                 (MUTED, 3, None, "jumper at the north end, in its output's colour: 12 V, GND, DO→DI, BO→BI (~1 m)")]
        note = ("Firmware: g.serpentine = true in ceilingGrid() and \"serpentine\": true in "
                "sim/layouts/default.json.")
    else:
        items = [(INK, 4, None, "bundle zip-tied along conduit 1"),
                 (INK, 3, None, "power feed to every strip: 12 V + GND, 20 AWG, 3 A fuse"),
                 (INK, 2, "2 3", "data + GND to the 1st strip of each output"),
                 (MUTED, 2.5, "7 4", "return jumper, in its output's colour: DO→DI, BO→BI, GND (~2.5 m), no power")]
        note = "Firmware: serpentine = false (as shipped)."
    for i, (c, w, dash, t) in enumerate(items):
        y = ly + i * 24
        s.line(150, y, 200, y, stroke=c, sw=w, dash=dash)
        s.text(212, y + 5, t, 13)
    s.text(150, ly + len(items) * 24 + 12, note, 13, fill=MUTED)
    s.save(f"wiring_option_{option.lower()}.svg")


if __name__ == "__main__":
    os.makedirs(IMG, exist_ok=True)
    layout_top()
    strip_side()
    wiring("B")
    wiring("A")
