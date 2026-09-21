"""Write LightCeiling.pretty/PCM1808_Module.kicad_mod.

Hole positions were measured from Hardware/ADC_Board_Photo.jpg (a seller's photo), scaled by the
2.54 mm header pitch; see Hardware/PCB_PLAN.md. Edit LEFT_X / LEFT_Y here if calipers on the real
module disagree, then rerun:  python Hardware/kicad/gen_pcm1808_footprint.py
"""
from pathlib import Path

P = 2.54
ROW_GAP = 25.40                    # top header row to bottom header row (measured 25.36)
LEFT_X = -9.525                    # 3-pin audio header, left of pad 1 (measured 9.52)
LEFT_Y = (10.54, 13.08, 15.62)     # below the top row (measured; 0.38 mm off the midline)
EDGE = (-10.6, -0.7, 23.2, 26.3)   # module outline: left, top, right, bottom (approximate)

TOP = ["BCK", "OUT", "LRC", "SCK", "GND", "3V3"]
BOTTOM = ["FMT", "MD1", "MD0", "GND", "3V3", "5V"]
LEFT = ["LIN", "GND", "RIN"]


def font(size, thick):
    return f"(effects (font (size {size} {size}) (thickness {thick})))"


def pad(num, x, y, drill, shape="circle"):
    return (f'\t(pad "{num}" thru_hole {shape}\n\t\t(at {x:g} {y:g})\n\t\t(size 1.7 1.7)\n'
            f'\t\t(drill {drill:g})\n\t\t(layers "*.Cu" "*.Mask")\n\t\t(remove_unused_layers no)\n\t)\n')


def rect(x0, y0, x1, y1, layer, width):
    pts = [(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)]
    return "".join(
        f'\t(fp_line (start {a[0]:g} {a[1]:g}) (end {b[0]:g} {b[1]:g}) '
        f'(stroke (width {width}) (type solid)) (layer "{layer}"))\n'
        for a, b in zip(pts, pts[1:]))


def text(s, x, y, layer, rot=0, size=0.8):
    return (f'\t(fp_text user "{s}" (at {x:g} {y:g} {rot}) (layer "{layer}") '
            f'{font(size, 0.12)})\n')


out = ['(footprint "PCM1808_Module"\n\t(version 20260206)\n\t(generator "gen_pcm1808_footprint")\n'
       '\t(layer "F.Cu")\n'
       '\t(descr "PCM1808 ADC breakout (purple, 3 headers) on 2.54 mm pin sockets; positions '
       'measured from a photo, check against the module before ordering")\n'
       '\t(tags "PCM1808 ADC module I2S")\n'
       f'\t(property "Reference" "REF**" (at 6.35 -2.6 0) (layer "F.SilkS") {font(1, 0.15)})\n'
       f'\t(property "Value" "PCM1808_Module" (at 6.35 28.2 0) (layer "F.Fab") {font(1, 0.15)})\n'
       '\t(attr through_hole)\n']

n = 1
for i, name in enumerate(TOP):
    out.append(pad(n, i * P, 0, 1.0, "rect" if n == 1 else "circle"))
    out.append(text(name, i * P, 2.6, "F.Fab", 90))
    n += 1
for i, name in enumerate(BOTTOM):
    out.append(pad(n, i * P, ROW_GAP, 1.0))
    out.append(text(name, i * P, ROW_GAP - 2.6, "F.Fab", 90))
    n += 1
for y, name in zip(LEFT_Y, LEFT):
    out.append(pad(n, LEFT_X, y, 1.1))          # 1.1 mm: this header's position is the least certain
    out.append(text(name, LEFT_X + 2.6, y, "F.Fab"))
    n += 1

l, t, r, b = EDGE
out.append(rect(l, t, r, b, "F.Fab", 0.1))
# silk sits clear of the header pads, which are only 0.65 mm inside the module edge
out.append(rect(l - 0.15, t - 0.6, r + 0.15, b + 0.4, "F.SilkS", 0.12))
out.append(rect(l - 0.5, t - 1.2, r + 0.5, b + 1.2, "F.CrtYd", 0.05))   # sockets overhang top/bottom
out.append(text("BCK", 0, 2.6, "F.SilkS", 90))
out.append(text("5V", 5 * P, ROW_GAP - 2.2, "F.SilkS", 90))
out.append(text("LIN", LEFT_X + 2.6, LEFT_Y[0], "F.SilkS"))
out.append(text("PCM1808", 6.35, 12.7, "F.SilkS", 0, 1.2))
out.append(")\n")

dest = Path(__file__).parent / "LightCeiling.pretty" / "PCM1808_Module.kicad_mod"
dest.parent.mkdir(exist_ok=True)
dest.write_text("".join(out), encoding="utf-8")
print("wrote", dest)
