"""Controller PCB assembly guide: reads the KiCad board and writes a printable PDF.

Run with KiCad's own Python (it has pcbnew), from the repo root:

    "C:/Program Files/KiCad/10.0/bin/python.exe" Hardware/assembly/assembly_guide.py

Writes Hardware/assembly/LightCeiling_PCB_Assembly.pdf (and the .html it prints from, under out/).
Part positions, pads, silkscreen and nets come from the board file, so the drawings follow the
board as it stands. The step text below is hand-written: if a part's value or role changes in
KiCad, update STEPS and PARTS here too. Only reads the board; never writes KiCad files.
"""

import argparse
import html
import math
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import pcbnew

HERE = Path(__file__).resolve().parent
BOARD = HERE.parent / "kicad" / "LightCeiling" / "LightCeiling.kicad_pcb"
PDF = HERE / "LightCeiling_PCB_Assembly.pdf"
HTML = HERE / "out" / "LightCeiling_PCB_Assembly.html"

# ---- option groups --------------------------------------------------------------------------

GROUPS = {
    "core": ("Every build", "#1f6fd1"),
    "fe": ("Analog front end", "#e07000"),
    "pcm": ("PCM1808 module", "#8e3fb0"),
    "mix": ("DJ-mixer input", "#c62828"),
    "opt": ("Optional extra", "#2e8b57"),
}

# ref -> (group, label drawn on the part, checklist value, how to recognise it)
PARTS = {
    "R1": ("core", "100k", "100 kΩ", "brn-blk-blk-org-brn"),
    "R2": ("core", "100k", "100 kΩ", "brn-blk-blk-org-brn"),
    "R3": ("core", "link", "wire link (0 Ω)", "resistor leg offcut"),
    "R4": ("core", "link", "wire link (0 Ω)", "resistor leg offcut"),
    "R14": ("core", "100Ω", "100 Ω", "brn-blk-blk-blk-brn"),
    "R22": ("core", "100k", "100 kΩ", "brn-blk-blk-org-brn"),
    "R30": ("core", "10k", "10 kΩ", "brn-blk-blk-red-brn"),
    "C8": ("core", "100n", "100 nF ceramic", "marked 104"),
    "C9": ("core", "100n", "100 nF ceramic", "marked 104"),
    "C10": ("core", "100µ", "100 µF 25 V electrolytic", "Ø6.3 mm"),
    "U3": ("core", "", "DIP-14 socket + SN74AHCT125N", "notch toward USB edge"),
    "U4": ("core", "", "DIP-14 socket + SN74AHCT125N", "notch toward USB edge"),
    "U1": ("core", "", "2 × 1×24 female header", "Teensy 4.1 socket"),
    "J1": ("core", "", "1×3 male header (or wires)", "audio in R / GND / L"),
    "J10": ("core", "", "2-pos screw terminal, 5.08 mm", "GND to 12 V supply 0 V"),
    "R7": ("fe", "100k", "100 kΩ", "brn-blk-blk-org-brn"),
    "R8": ("fe", "100k", "100 kΩ", "brn-blk-blk-org-brn"),
    "R9": ("fe", "10k", "10 kΩ", "brn-blk-blk-red-brn"),
    "R10": ("fe", "10k", "10 kΩ", "brn-blk-blk-red-brn"),
    "R11": ("fe", "10k", "10 kΩ", "brn-blk-blk-red-brn"),
    "R12": ("fe", "10k", "10 kΩ", "brn-blk-blk-red-brn"),
    "C1": ("fe", "1µ", "1 µF 50 V electrolytic", "Ø5 mm, polarised"),
    "C2": ("fe", "1µ", "1 µF 50 V electrolytic", "Ø5 mm, polarised"),
    "C3": ("fe", "1n", "1 nF ceramic", "marked 102"),
    "C4": ("fe", "1n", "1 nF ceramic", "marked 102"),
    "C5": ("fe", "10µ", "10 µF electrolytic", "Ø5 mm, polarised"),
    "D1": ("fe", "BAT85", "BAT85 Schottky", "glass DO-35, band = K"),
    "D2": ("fe", "BAT85", "BAT85 Schottky", "glass DO-35, band = K"),
    "D3": ("fe", "BAT85", "BAT85 Schottky", "glass DO-35, band = K"),
    "D4": ("fe", "BAT85", "BAT85 Schottky", "glass DO-35, band = K"),
    "R13": ("pcm", "10Ω", "10 Ω", "brn-blk-blk-gld-brn"),
    "C6": ("pcm", "100µ", "100 µF 25 V electrolytic", "Ø6.3 mm"),
    "C7": ("pcm", "100n", "100 nF ceramic", "marked 104"),
    "U2": ("pcm", "", "1×6 + 1×6 + 1×3 female headers", "PCM1808 module socket"),
    "R5": ("mix", "4k7", "4.7 kΩ", "yel-vio-blk-brn-brn"),
    "R6": ("mix", "4k7", "4.7 kΩ", "yel-vio-blk-brn-brn"),
    "J11": ("opt", "", "1×4 male header", "I2C: 3V3, GND, SDA 18, SCL 19"),
    "J12": ("opt", "", "1×3 male header", "Serial1: GND, RX 0, TX 1"),
    "TP1": ("opt", "", "test point (wire loop)", "VBIAS, front end only"),
    "TP2": ("opt", "", "test point (wire loop)", "+5V_A, PCM1808 only"),
    "TP3": ("opt", "", "test point (wire loop)", "GND"),
}
for n in range(15, 22):
    PARTS[f"R{n}"] = PARTS["R14"]
for n in range(23, 30):
    PARTS[f"R{n}"] = PARTS["R22"]
for n in range(2, 10):
    PARTS[f"J{n}"] = ("core", "", "JST SM pigtail (DATA + GND)", f"strip output {n - 2}")


# ---- board geometry -------------------------------------------------------------------------

def mm(v):
    return pcbnew.ToMM(v)


def pt(p):
    return (mm(p.x), mm(p.y))


def shape_polys(s):
    """Polylines (lists of points) approximating one PCB_SHAPE; closed shapes repeat their start."""
    t = s.GetShape()
    if t == pcbnew.SHAPE_T_SEGMENT:
        return [[pt(s.GetStart()), pt(s.GetEnd())]], False
    if t == pcbnew.SHAPE_T_RECT:
        (x0, y0), (x1, y1) = pt(s.GetStart()), pt(s.GetEnd())
        return [[(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)]], True
    if t == pcbnew.SHAPE_T_CIRCLE:
        (cx, cy), r = pt(s.GetCenter()), mm(s.GetRadius())
        return [[(cx + r * math.cos(k * math.pi / 24), cy + r * math.sin(k * math.pi / 24))
                 for k in range(49)]], True
    if t == pcbnew.SHAPE_T_ARC:
        (cx, cy), r = pt(s.GetCenter()), mm(s.GetRadius())
        a0, da = s.GetArcAngleStart().AsRadians(), s.GetArcAngle().AsRadians()
        n = max(4, int(abs(da) / 0.15))
        return [[(cx + r * math.cos(a0 + da * k / n), cy + r * math.sin(a0 + da * k / n))
                 for k in range(n + 1)]], False
    if t == pcbnew.SHAPE_T_POLY:
        ps, out = s.GetPolyShape(), []
        for i in range(ps.OutlineCount()):
            o = ps.Outline(i)
            pts = [pt(o.CPoint(j)) for j in range(o.PointCount())]
            out.append(pts + pts[:1])
        return out, True
    return [], False


class Board:
    def __init__(self, path):
        b = pcbnew.LoadBoard(str(path))
        self.edge = []
        for d in b.GetDrawings():
            if d.GetLayer() == pcbnew.Edge_Cuts and isinstance(d, pcbnew.PCB_SHAPE):
                self.edge += shape_polys(d)[0]
        bb = b.GetBoardEdgesBoundingBox()
        self.box = (mm(bb.GetX()), mm(bb.GetY()), mm(bb.GetRight()), mm(bb.GetBottom()))
        self.fps = {}
        for fp in b.GetFootprints():
            f = {"ref": fp.GetReference(), "val": fp.GetValue(), "silk": [], "fab": [],
                 "texts": [], "pads": []}
            for g in fp.GraphicalItems():
                if isinstance(g, pcbnew.PCB_SHAPE) and g.GetLayer() in (pcbnew.F_SilkS, pcbnew.F_Fab):
                    polys, closed = shape_polys(g)
                    key = "silk" if g.GetLayer() == pcbnew.F_SilkS else "fab"
                    f[key] += [(p, closed) for p in polys]
                elif isinstance(g, pcbnew.PCB_TEXT) and g.GetLayer() == pcbnew.F_SilkS and g.IsVisible():
                    f["texts"].append((g.GetText(), pt(g.GetPosition()),
                                       g.GetDrawRotation().AsDegrees(), mm(g.GetTextHeight())))
            r = fp.Reference()
            if r.IsVisible() and r.GetLayer() == pcbnew.F_SilkS:
                f["texts"].append((r.GetText(), pt(r.GetPosition()),
                                   r.GetDrawRotation().AsDegrees(), mm(r.GetTextHeight())))
                f["ref_on_silk"] = True
            for p in fp.Pads():
                sz = p.GetSize(pcbnew.F_Cu)
                f["pads"].append({
                    "num": p.GetNumber(), "pos": pt(p.GetPosition()),
                    "size": (mm(sz.x), mm(sz.y)), "shape": p.GetShape(pcbnew.F_Cu),
                    "rot": p.GetOrientationDegrees(), "drill": mm(p.GetDrillSize().x),
                    "net": p.GetNetname().lstrip("/"),
                    "npth": p.GetAttribute() == pcbnew.PAD_ATTRIB_NPTH,
                })
            self.fps[f["ref"]] = f

    def pad(self, ref, num):
        return next(p for p in self.fps[ref]["pads"] if p["num"] == str(num))

    def net_of(self, ref, num):
        return self.pad(ref, num)["net"]


def check_board(bd):
    """Stop if the board no longer matches what the step text says."""
    problems = []

    def want(ref, num, net):
        got = bd.net_of(ref, num)
        if got != net:
            problems.append(f"{ref} pad {num}: expected {net}, board has {got}")

    for ref in PARTS:
        if ref not in bd.fps:
            problems.append(f"{ref} is not on the board")
    # polarised parts: pad 1 (square) is + / cathode, as the text says
    for ref, net in [("C1", "FE_L"), ("C2", "FE_R"), ("C5", "VBIAS"), ("C6", "+5V_A"),
                     ("C10", "+5V"), ("D1", "+3V3"), ("D3", "+3V3"), ("D2", "AIN_L"),
                     ("D4", "AIN_R"), ("J1", "JACK_L"), ("U3", "LED_OE"), ("U4", "LED_OE"),
                     ("U1", "GND"), ("U2", "I2S_BCLK")]:
        want(ref, 1, net)
    want("J1", 3, "JACK_R")
    want("U2", 13, "IN_L")
    want("U2", 15, "IN_R")
    for n in range(8):
        want(f"J{n + 2}", 1, f"STRIP_D{n}")
        want(f"J{n + 2}", 2, "GND")
    # Teensy pin 24 + n -> LED_Dn (left row pads 16..23 = pins 24..31)
    for n in range(8):
        want("U1", 16 + n, f"LED_D{n}")
    if problems:
        sys.exit("board does not match the guide:\n  " + "\n  ".join(problems))


# ---- SVG drawing ----------------------------------------------------------------------------

def f2(v):
    return f"{v:.2f}"


def poly_d(pts):
    return "M" + " L".join(f"{f2(x)},{f2(y)}" for x, y in pts)


def text_el(s, x, y, size, rot=0.0, fill="#777", weight="normal", anchor="middle", halo=False):
    rot = -rot  # KiCad angles are counter-clockwise
    while rot <= -90:
        rot += 180
    while rot > 90:
        rot -= 180
    tr = f' transform="rotate({f2(rot)} {f2(x)} {f2(y)})"' if abs(rot) > 0.01 else ""
    extra = (' stroke="#fff" stroke-width="0.45" paint-order="stroke" stroke-linejoin="round"'
             if halo else "")
    return (f'<text x="{f2(x)}" y="{f2(y)}" font-size="{f2(size)}" fill="{fill}" '
            f'font-weight="{weight}" text-anchor="{anchor}" dominant-baseline="central"{tr}{extra}>'
            f"{html.escape(s)}</text>")


def pad_el(p, fill, stroke):
    (x, y), (w, h) = p["pos"], p["size"]
    if p["npth"]:
        r = max(w, h) / 2
        return f'<circle cx="{f2(x)}" cy="{f2(y)}" r="{f2(r)}" fill="#fff" stroke="#999" stroke-width="0.15"/>'
    shape = p["shape"]
    if shape in (pcbnew.PAD_SHAPE_RECTANGLE, pcbnew.PAD_SHAPE_ROUNDRECT, pcbnew.PAD_SHAPE_CHAMFERED_RECT):
        rx = 0.0
    else:
        rx = min(w, h) / 2
    body = (f'<rect x="{f2(x - w / 2)}" y="{f2(y - h / 2)}" width="{f2(w)}" height="{f2(h)}" '
            f'rx="{f2(rx)}" fill="{fill}" stroke="{stroke}" stroke-width="0.12"'
            + (f' transform="rotate({f2(-p["rot"])} {f2(x)} {f2(y)})"' if p["rot"] else "") + "/>")
    hole = f'<circle cx="{f2(x)}" cy="{f2(y)}" r="{f2(p["drill"] / 2)}" fill="#fff"/>' if p["drill"] else ""
    return body + hole


def body_label(f, label, color):
    """The part's value written along its body, between its pads."""
    pads = [p for p in f["pads"] if not p["npth"]]
    if len(pads) != 2 or not label:
        return ""
    (x1, y1), (x2, y2) = pads[0]["pos"], pads[1]["pos"]
    ang = math.degrees(math.atan2(-(y2 - y1), x2 - x1))
    d = math.hypot(x2 - x1, y2 - y1)
    size = 1.55 if d > 4 else 1.25
    return text_el(label, (x1 + x2) / 2, (y1 + y2) / 2, size, ang, fill="#111", weight="bold", halo=True)


def diode_band(f):
    """A heavy bar across the DO-35 body at the cathode (pad 1) end."""
    (x1, y1), (x2, y2) = f["pads"][0]["pos"], f["pads"][1]["pos"]
    d = math.hypot(x2 - x1, y2 - y1)
    ux, uy = (x2 - x1) / d, (y2 - y1) / d
    mx, my = (x1 + x2) / 2, (y1 + y2) / 2
    bx, by = mx - ux * 1.45, my - uy * 1.45   # body is 4 mm long; band near its pad-1 end
    px, py = -uy * 1.1, ux * 1.1
    return (f'<line x1="{f2(bx - px)}" y1="{f2(by - py)}" x2="{f2(bx + px)}" y2="{f2(by + py)}" '
            f'stroke="#111" stroke-width="0.75"/>')


def board_svg(bd, focus=(), done=(), crop=None, width_mm=95.0, marks=(), group_of=None,
              show_values=True, dim_texts=False, labels=()):
    """One drawing of the board (or a crop of it).

    focus: refs drawn in their group colour with their value; done: refs drawn as already fitted.
    marks: (x, y, label) probe points. group_of overrides the colour group per ref.
    """
    group_of = group_of or {}
    x0, y0, x1, y1 = crop or bd.box
    pad_m = 0.6
    vb = (x0 - pad_m, y0 - pad_m, x1 - x0 + 2 * pad_m, y1 - y0 + 2 * pad_m)
    h_mm = width_mm * vb[3] / vb[2]
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{" ".join(f2(v) for v in vb)}" '
           f'style="width:{f2(width_mm)}mm;height:{f2(h_mm)}mm" font-family="Arial, Helvetica, sans-serif">',
           f'<clipPath id="c"><rect x="{f2(vb[0])}" y="{f2(vb[1])}" width="{f2(vb[2])}" height="{f2(vb[3])}"/></clipPath>',
           '<g clip-path="url(#c)">']
    for poly in bd.edge:
        out.append(f'<path d="{poly_d(poly)}" fill="#fbfbf8" stroke="#222" stroke-width="0.35"/>')

    def color(ref):
        return GROUPS[group_of.get(ref) or PARTS.get(ref, ("core",))[0]][1]

    focus, done = list(focus), set(done)
    order = [r for r in bd.fps if r not in focus] + [r for r in focus if r in bd.fps]
    for ref in order:
        f = bd.fps[ref]
        hi, dn = ref in focus, ref in done
        c = color(ref) if hi else None
        for poly, closed in f["fab"]:
            if closed and (hi or dn):
                out.append(f'<path d="{poly_d(poly)}" fill="{c if hi else "#d6d6d6"}" '
                           f'fill-opacity="{0.28 if hi else 0.9}" stroke="none"/>')
        if hi:
            # a clear outline around the whole part so small parts stand out
            pts = [q for poly, _ in f["fab"] + f["silk"] for q in poly] + [p["pos"] for p in f["pads"]]
            if pts and ref not in ("U1", "U2"):
                xs, ys = [q[0] for q in pts], [q[1] for q in pts]
                m = 0.5
                out.append(f'<rect x="{f2(min(xs) - m)}" y="{f2(min(ys) - m)}" width="{f2(max(xs) - min(xs) + 2 * m)}" '
                           f'height="{f2(max(ys) - min(ys) + 2 * m)}" rx="0.8" fill="none" stroke="{c}" stroke-width="0.35"/>')
        silk_c = "#333" if hi else ("#888" if dn else "#aaa")
        for poly, _ in f["silk"]:
            out.append(f'<path d="{poly_d(poly)}" fill="none" stroke="{silk_c}" stroke-width="0.15"/>')
        for p in f["pads"]:
            if hi:
                out.append(pad_el(p, c, "#000"))
            elif dn:
                out.append(pad_el(p, "#9a9a9a", "#666"))
            else:
                out.append(pad_el(p, "#d9d9d9", "#aaa"))
        for s, (x, y), rot, size in f["texts"]:
            if f["ref"] == "G***":
                continue
            fill = c if hi else ("#999" if dim_texts else "#777")
            out.append(text_el(s, x, y, size, rot, fill=fill, weight="bold" if hi else "normal",
                               halo=hi))
        if hi and ref.startswith("D"):
            out.append(diode_band(f))
        elif hi and show_values:
            out.append(body_label(f, PARTS.get(ref, ("", ""))[1], c))
    for x, y, label in marks:
        out.append(f'<circle cx="{f2(x)}" cy="{f2(y)}" r="1.5" fill="none" stroke="#d00" stroke-width="0.45"/>')
        right = x > x1 - 12
        out.append(text_el(label, x - 2.0 if right else x + 2.0, y - 1.9, 1.9, fill="#d00", weight="bold",
                           anchor="end" if right else "start", halo=True))
    for x, y, label in labels:
        out.append(text_el(label, x, y, 1.6, fill="#111", weight="bold", halo=True))
    out.append("</g></svg>")
    return "".join(out)


# ---- document -------------------------------------------------------------------------------

def badge(g, text=None):
    name, c = GROUPS[g]
    return f'<span class="badge" style="background:{c}">{html.escape(text or name)}</span>'


def refs_range(refs):
    return ", ".join(refs)


def parts_table(sections):
    """sections: lists of (group, refs text, value, note), one list per build option."""
    out = ['<table class="parts"><colgroup><col style="width:6mm"><col style="width:24mm"><col style="width:68mm">'
           '<col></colgroup><tr><th></th><th>Ref</th><th>Part</th><th>Check / note</th></tr>']
    for rows in sections:
        g = rows[0][0]
        out.append(f'<tr class="sect"><td colspan="4">{badge(g)}</td></tr>')
        for _g, refs, val, note in rows:
            out.append(f'<tr><td class="box">☐</td><td class="ref">{refs}</td><td>{val}</td><td>{note}</td></tr>')
    out.append("</table>")
    return "".join(out)


FE_CROP = (153.5, 86.0, 200.0, 127.5)
PCM_CROP = (153.5, 52.0, 200.0, 92.0)
OUT_CROP = (100.0, 111.0, 186.0, 150.0)


def build_html(bd):
    done = []
    steps = []

    def step(title, focus, body, figs, groups=(), layout="side", text_figs=()):
        """figs: list of (kwargs for board_svg, caption); text_figs go below the text."""
        n = len(steps) + 1

        def render(fs):
            h = ""
            for kw, cap in fs:
                kw = dict(kw)
                kw.setdefault("focus", focus)
                kw.setdefault("done", list(done))
                kw.setdefault("width_mm", 86)
                h += f'<figure>{board_svg(bd, **kw)}<figcaption>{cap}</figcaption></figure>'
            return h

        fig_html = render(figs)
        body = body + render(text_figs)
        badges = "".join(badge(g) for g in groups)
        cls = "step wide" if layout == "wide" else "step"
        steps.append(f'<section class="{cls}"><h2><span class="num">{n}</span>{title} {badges}</h2>'
                     f'<div class="cols"><div class="figs">{fig_html}</div><div class="text">{body}</div></div></section>')
        done.extend(r for r in focus if r not in done)

    # probe points
    def at(ref, num=1):
        return bd.pad(ref, num)["pos"]

    p5 = at("U3", 14)
    p33 = at("D1", 1)
    gnd = at("TP3", 1)
    vb = at("TP1", 1)
    v5a = at("TP2", 1)

    # 1 -------------------------------------------------------------------------------------
    step("Inspect the bare board", [], f"""
<ul>
<li>Look the board over for scratches through the traces and for solder mask missing between
pads. Hold it to a light: the bottom is one ground plane.</li>
<li><b>Meter on ohms, nothing fitted:</b> <b>+5V</b> (U3 pin 14), <b>+3V3</b> (D1 square pad) and
each test point to <b>GND</b> (TP3) must read open. A reading near 0 Ω is a board fault; stop
and look before fitting anything.</li>
<li>Decide the build now (page 2) and tick the parts you will fit in the checklist.</li>
<li><b>Order of work:</b> lowest parts first so the board lies flat on the bench: links and
resistors, diodes, ceramics, sockets, headers, electrolytics, terminal, then the module sockets.
Pigtails go on last.</li>
</ul>""", [(dict(marks=[(*p5, "+5V"), (*p33, "+3V3"), (*gnd, "GND"), (*vb, "VBIAS"), (*v5a, "+5V_A")]),
           "Probe points used in steps 1 and 13.")])

    # 2 -------------------------------------------------------------------------------------
    step("Input links: R3, R4 (and R5, R6 for a mixer)", ["R3", "R4", "R5", "R6"], f"""
<p>R3/R4 sit in series with each input; R5/R6 are shunts to ground. Together they form an
optional −6 dB attenuator, shared by the front end and the PCM1808.</p>
<table class="opts">
<tr><td>{badge("core", "PC headphone jack")}</td><td><b>R3, R4:</b> a wire link each (a resistor leg
offcut bent to 10.16 mm). <b>R5, R6:</b> leave empty.</td></tr>
<tr><td>{badge("mix")}</td><td>A DJ mixer's line out can exceed 2 Vrms. <b>R3, R4, R5, R6:</b>
4.7 kΩ (4.75 k is fine). Then fit <b>820 pF</b> at C3/C4 in step 7 instead of 1 nF.</td></tr>
</table>
<p class="note">Fit R3 and R4 in every build: without them nothing reaches either input.</p>""",
         [(dict(crop=FE_CROP, width_mm=80, group_of={"R3": "core", "R4": "core"}),
           "Audio corner. R5/R6 are drawn in the mixer colour: empty for a PC input.")],
         groups=["core", "mix"])

    # 3 -------------------------------------------------------------------------------------
    step("Core resistors: R1, R2, R30 and the output row R14–R29",
         ["R1", "R2", "R30"] + [f"R{n}" for n in range(14, 30)], f"""
<ul>
<li><b>R1, R2: 100 kΩ</b> (input to ground, keeps an unplugged input quiet).</li>
<li><b>R30: 10 kΩ</b>, left of the board: holds the shifters off until the firmware enables them.</li>
<li><b>Output row: 16 resistors that alternate.</b> From the left: R14 <b>100 Ω</b>, R22
<b>100 kΩ</b>, R15 100 Ω, R23 100 kΩ … ending with R29 100 kΩ. Odd positions 100 Ω (series), even
positions 100 kΩ (pull-down). Swapping one leaves that strip dark or glitching.</li>
</ul>
<table class="mini"><tr><th>Value</th><th>5-band (1%)</th><th>4-band</th></tr>
<tr><td>100 Ω</td><td>brn blk blk <b>blk</b> brn</td><td>brn blk <b>brn</b></td></tr>
<tr><td>10 kΩ</td><td>brn blk blk <b>red</b> brn</td><td>brn blk <b>org</b></td></tr>
<tr><td>100 kΩ</td><td>brn blk blk <b>org</b> brn</td><td>brn blk <b>yel</b></td></tr></table>
<p class="note">Metal-film bands are hard to read under a lamp: put each value on the meter
before it goes in. Bend legs to 10.16 mm (0.4 in), push the part flat, solder one leg, check it
sits flat, solder the other, trim.</p>""",
         [(dict(), "Whole board.")],
         text_figs=[(dict(crop=OUT_CROP, width_mm=92), "Output row, enlarged: 100 Ω and 100 kΩ alternate.")])

    # 4 -------------------------------------------------------------------------------------
    step("Front-end resistors: R7–R12", ["R7", "R8", "R9", "R10", "R11", "R12"], f"""
<p>Only for the analog front end into A0/A1, <b>which is what today's firmware reads</b>.</p>
<ul>
<li><b>R7, R8: 100 kΩ</b>, bias feed (one per channel).</li>
<li><b>R9, R10: 10 kΩ</b>, into A0 (left, lower block) and A1 (right, upper block).</li>
<li><b>R11, R12: 10 kΩ</b>, the 1.65 V bias divider shared by both channels.</li>
</ul>
<p class="note">The <b>right</b> channel is the upper block and the left the lower one; this is
intentional (it lets the two ADC traces run past the socket without crossing).</p>""",
         [(dict(crop=FE_CROP, width_mm=80), "Audio corner.")], groups=["fe"])

    # 5 -------------------------------------------------------------------------------------
    step("PCM1808 supply filter resistor: R13", ["R13"], f"""
<p>Only if the PCM1808 module will be fitted. <b>R13: 10 Ω</b> (brn blk blk <b>gld</b> brn, or 4-band
brn blk <b>blk</b>), standing vertically at the right edge. With C6 and C7 it filters the module's
5 V analog supply.</p>
<p class="note">Without the module, leave R13, C6, C7 and the module sockets empty.</p>""",
         [(dict(crop=PCM_CROP, width_mm=80), "Module corner.")], groups=["pcm"])

    # 6 -------------------------------------------------------------------------------------
    step("Clamp diodes: D1–D4", ["D1", "D2", "D3", "D4"], f"""
<p>Front end only. <b>BAT85</b> small glass Schottky diodes (BAT43, BAT42 or 1N5711 also do).
<b>Not</b> 1N5817/1N5819 from a diode kit: their leakage shifts the ADC bias by up to a volt.</p>
<ul>
<li><b>The band (cathode) goes to the square pad</b>, the end marked <b>K</b> on the board.</li>
<li>D1, D3 point from the ADC pin up to 3.3 V; D2, D4 from ground up to the ADC pin. That is why
they face opposite ways; follow the K marks, not the neighbour.</li>
<li>Legs bent to 7.62 mm (0.3 in). Glass cracks: bend with pliers holding the leg near the body,
and don't hold the iron on longer than a few seconds.</li>
</ul>""",
         [(dict(crop=FE_CROP, width_mm=80), "Band toward the square pad on every diode.")], groups=["fe"])

    # 7 -------------------------------------------------------------------------------------
    step("Ceramic capacitors: C8, C9, C3, C4, C7", ["C8", "C9", "C3", "C4", "C7"], f"""
<table class="opts">
<tr><td>{badge("core")}</td><td><b>C8, C9: 100 nF</b> (marked 104), above each shifter socket.</td></tr>
<tr><td>{badge("fe")}</td><td><b>C3, C4: 1 nF</b> (marked 102), the anti-alias filter.
{badge("mix")} with the mixer attenuator fitted use <b>820 pF</b> (821) instead; 680 pF also does.</td></tr>
<tr><td>{badge("pcm")}</td><td><b>C7: 100 nF</b> (104), top-right corner.</td></tr>
</table>
<p class="note">Not polarised. 5.08 mm lead spacing; 2.54 mm kit parts can be splayed to fit.</p>""",
         [(dict(), "")], groups=["core", "fe", "pcm"])

    # 8 -------------------------------------------------------------------------------------
    step("Shifter sockets: U3, U4", ["U3", "U4"], f"""
<ul>
<li>Two <b>DIP-14 sockets</b>, the chips go in later (step 14).</li>
<li><b>Notch toward the USB edge</b> (top of the board), matching the half-circle on the silkscreen.</li>
<li>Solder two opposite corner pins first, press the socket flat while reheating if it rocks,
then do the other 12.</li>
</ul>""", [(dict(), "")], groups=["core"])

    # 9 -------------------------------------------------------------------------------------
    step("Headers, test points and the ground terminal", ["J1", "J10", "J11", "J12", "TP1", "TP2", "TP3"], f"""
<table class="opts">
<tr><td>{badge("core")}</td><td><b>J1, audio in:</b> 1×3 male header, or solder the RCA wires
straight in (step 16). Top to bottom: <b>R, GND, L</b> (square pad = L).</td></tr>
<tr><td>{badge("core")}</td><td><b>J10, GND_PSU:</b> 2-pos 5.08 mm screw terminal, <b>wire
entry facing the left board edge</b>. It is tall; if it gets in the way, fit it after the
electrolytics.</td></tr>
<tr><td>{badge("opt")}</td><td><b>J11</b> (I2C, 1×4) and <b>J12</b> (Serial1, 1×3) only if needed.</td></tr>
<tr><td>{badge("opt")}</td><td><b>TP1</b> (VBIAS, front end), <b>TP2</b> (+5V_A, module), <b>TP3</b>
(GND): a small loop of resistor-leg wire makes a probe hook. Bare pads work too.</td></tr>
</table>
<p class="note">Leave <b>J13/J14</b> (the breakout rows beside the Teensy) empty unless you need
them; the mounting holes H1–H4 take M3 standoffs.</p>""",
         [(dict(group_of={"J1": "core", "J10": "core"}), "")], groups=["core", "opt"])

    # 10 ------------------------------------------------------------------------------------
    step("Electrolytic capacitors: C10, C1, C2, C5, C6", ["C10", "C1", "C2", "C5", "C6"], f"""
<p><b>Polarised.</b> The long leg is +; the stripe on the can marks −. <b>+ goes into the square
pad</b>, beside the + on the silkscreen.</p>
<table class="opts">
<tr><td>{badge("core")}</td><td><b>C10: 100 µF 25 V</b> (Ø6.3 mm), top left: bulk supply for the shifters.</td></tr>
<tr><td>{badge("fe")}</td><td><b>C1, C2: 1 µF 50 V</b>, the input coupling caps: + toward R9/R10
(the biased side). <b>C5: 10 µF</b>, the bias reservoir.</td></tr>
<tr><td>{badge("pcm")}</td><td><b>C6: 100 µF 25 V</b> (Ø6.3 mm), beside the module.</td></tr>
</table>
<p class="note">A reversed electrolytic fails, sometimes loudly. Check every one against the
square pad before soldering; 2.0 / 2.5 mm lead spacing, so splay slightly if the legs are wider.</p>""",
         [(dict(), "")], groups=["core", "fe", "pcm"],
         text_figs=[(dict(crop=FE_CROP, width_mm=62), "Front-end caps: square pad = +.")])

    # 11 ------------------------------------------------------------------------------------
    step("Teensy socket: U1", ["U1"], f"""
<ul>
<li><b>Board side:</b> two 1×24 female headers. <b>Teensy side:</b> two 1×24 male strips on its
<b>outer rows only</b>. Nothing on the inner pads (VBAT, Program, Ethernet, USB host): the board
has no holes there and pins would hold the Teensy off its socket.</li>
<li><b>To align everything in one go:</b> push the male strips into the female headers, drop the
female headers into the board, sit the Teensy on the pins with its <b>USB connector toward the
"USB" mark</b> (top edge). Solder the Teensy's 48 pins on its top side, then turn the board over
and solder the sockets' 48 pins. Tack the four corner pins first and check nothing leans.</li>
<li>If your Teensy already has pins on its outer rows (from the protoboard), it just plugs in;
fit the female headers with it plugged in, the same way.</li>
<li>Lift the Teensy out again before step 13's first check.</li>
</ul>
<p class="note">Moving the Teensy from today's protoboard turns the ceiling off until step 16.</p>""",
         [(dict(), "USB at the top edge. Square pad = Teensy GND pin (USB end, left row).")],
         groups=["core"])

    # 12 ------------------------------------------------------------------------------------
    step("PCM1808 module sockets: U2", ["U2"], f"""
<p>Only for the PCM1808 build. Three female headers: <b>1×6, 1×6, 1×3</b>.</p>
<ul>
<li>The footprint was measured from a photo, so <b>align the sockets to the module, not the
drawing</b>: plug the three female headers onto the module's pins, put the module and sockets into
the board together, then solder the sockets from underneath.</li>
<li><b>Orientation:</b> module components up. Its BCK…3.3V header runs along the side facing the
Teensy, with <b>BCK in the square pad</b> (bottom of that row); the 3-pin LIN/GND/RIN header faces
down toward C2, LIN on the left. The board's BCK, LIN and 5V labels sit beside those pins.</li>
<li>If the module came with loose pins, solder them to the module the same way, with the sockets
as the jig.</li>
</ul>
<p class="note">Today's firmware does not read the PCM1808 (it uses A0/A1 only). The module path
needs an I2S input added to the Visualizer sketch before it gives audio.</p>""",
         [(dict(crop=PCM_CROP, width_mm=80), "Module corner. The 5 V filter (R13, C6, C7) is to its right.")],
         groups=["pcm"])

    # 13 ------------------------------------------------------------------------------------
    step("First power-up, before the chips", [], f"""
<ol>
<li><b>Unpowered, Teensy out:</b> meter on ohms. +5V to GND: open (the reading climbs as C10
charges). +3V3 to GND (red on +3V3): about <b>20 kΩ</b> with the front end fitted (R11 + R12),
open without it. Anything near 0 Ω: find the bridge first.</li>
<li><b>Teensy in, shifters and module out,</b> USB plugged in. Meter on volts, black on GND:
<table class="mini"><tr><th>Point</th><th>Expect</th></tr>
<tr><td>+5V (U3 pin 14)</td><td>4.75–5.25 V (USB)</td></tr>
<tr><td>+3V3 (D1 square pad)</td><td>3.3 V</td></tr>
<tr><td>VBIAS (TP1) {badge("fe", "FE")}</td><td>1.65 V ± 0.05</td></tr>
<tr><td>+5V_A (TP2) {badge("pcm", "PCM")}</td><td>same as +5V with no module</td></tr>
<tr><td>U3/U4 pin 7</td><td>0 V</td></tr></table></li>
<li><b>Shifter enable</b> (U3 pin 1): 3.3 V while the Teensy has no LED firmware, about 0 V once
the Visualizer sketch is running (it drives pin 32 low).</li>
<li>Unplug USB before going on.</li>
</ol>""",
         [(dict(marks=[(*p5, "+5V"), (*p33, "+3V3"), (*gnd, "GND"), (*vb, "VBIAS"), (*v5a, "+5V_A"),
                       (*at("U3", 1), "OE")]), "Probe points.")])

    # 14 ------------------------------------------------------------------------------------
    step("Insert the chips and the module (USB unplugged)", ["U3", "U4", "U2", "U1"], f"""
<ul>
<li><b>SN74AHCT125N</b> into U3 and U4, <b>notch/dot toward the USB edge</b>. AHCT or HCT only:
plain HC/AHC parts don't read 3.3 V as high. Press the legs in a little on the bench first so
they line up with the socket.</li>
<li>{badge("pcm")} PCM1808 module into U2, components up, as in step 12. With it in, TP2 reads about
0.1 V below +5V.</li>
<li>Teensy back in, USB toward the top edge.</li>
</ul>
<p class="note">Teensy pins are 3.3 V only. Never let 5 V or 12 V touch them, the breakout rows included.</p>""",
         [(dict(group_of={"U1": "core"}), "")], groups=["core", "pcm"])

    out_labels = []
    for n in range(8):
        (xa, _ya), (xb, _yb) = at(f"J{n + 2}", 1), at(f"J{n + 2}", 2)
        out_labels.append(((xa + xb) / 2, 141.3, f"pin {24 + n}"))

    # 15 ------------------------------------------------------------------------------------
    step("Strip output pigtails: J2–J9", [f"J{n}" for n in range(2, 10)], f"""
<p>Each output is two pads plus two strain-relief holes at the board edge. Fit as many as you
use: the ceiling uses five (J2–J6).</p>
<ul>
<li><b>Square pad = DATA, round pad = GND.</b></li>
<li>Thread each wire up through its relief hole from underneath, over the top, then down
through its pad, and solder underneath. Pull gently to check the loop holds.</li>
<li><b>Board-side JST SM housing:</b> pos. 1 <b>empty</b>, pos. 2 <b>DATA</b>, pos. 3 empty, pos. 4
<b>GND</b>. Pull the contacts out of positions 1 and 3 (lift the latch with a pin), or cut those
wires flush at the housing and insulate them. Position 1 is the strip's +12 V on some pigtails:
a board-side contact there would put 12 V on a shifter output and kill it, possibly the Teensy pin
behind it.</li>
<li>Note the wire colours you use; make every pigtail the same.</li>
<li>At each strip: tie WS2815 BI (backup data) on the first LED to GND.</li>
</ul>""",
         [(dict(crop=(100.0, 128.0, 186.0, 150.0), width_mm=170, labels=out_labels),
           "Square pad = DATA, round pad = GND. Relief holes at the board edge. Teensy pin under each output.")],
         groups=["core"], layout="wide")

    # 16 ------------------------------------------------------------------------------------
    step("Wiring and first light", [], f"""
<ul>
<li><b>Ground:</b> one 20 AWG wire from the 12 V supply's <b>0 V (V−)</b> to J10. Never +12 V:
the board takes its power only from the Teensy's USB.</li>
<li><b>Audio:</b> RCA jacks to J1 with a short twisted (or shielded, if over ~15 cm) run, both jack
grounds to the middle pin. Insulated jacks in a metal box.</li>
<li><b>Strips:</b> each ceiling cable goes to the output for the Teensy pin it is on today, so the
firmware needs no change. Before plugging a strip in with the supply on, check its housing
position 2 does not carry 12 V.</li>
</ul>
<table class="mini"><tr><th>Firmware output</th><th>0</th><th>1</th><th>2</th><th>3</th><th>4</th></tr>
<tr><td>Teensy pin</td><td>26</td><td>27</td><td>25</td><td>24</td><td>28</td></tr>
<tr><td>Board output</td><td><b>J4</b></td><td><b>J5</b></td><td><b>J3</b></td><td><b>J2</b></td><td><b>J6</b></td></tr>
<tr><td>Strips (left → right = 1–10)</td><td>9, 10</td><td>7, 8</td><td>5, 6</td><td>3, 4</td><td>1, 2</td></tr></table>
<ol>
<li>{badge("fe")} From the repo root: <code>arduino-cli compile --upload ADC_Check</code>. With
silence, each line's <code>dc=</code> should read near <b>1.65 V</b> on both channels (leakage moves it
a few mV). Then play a −20 dBFS tone and check both channels show it.</li>
<li><code>arduino-cli compile --upload --library effects Visualizer</code>, then send <code>i</code>: the
show should report 5 outputs on pins 26 27 25 24 28. The lights boot at brightness 0.25.</li>
<li>Check each strip lights over its full length and the order matches the table.</li>
</ol>""", [], layout="wide")

    return steps


def overview_html(bd):
    groups_present = {}
    for ref, (g, *_r) in PARTS.items():
        groups_present.setdefault(g, []).append(ref)
    all_focus = [r for r in PARTS if r in bd.fps]
    legend = "".join(f'<span class="leg">{badge(g)}</span>' for g in GROUPS)
    # board width plus board_svg's 0.6 mm margin each side, so the map prints 1:1
    map_svg = board_svg(bd, focus=all_focus, width_mm=bd.box[2] - bd.box[0] + 1.2)
    return legend, map_svg


CSS = """
@page { size: Letter; margin: 13mm 13mm 15mm 13mm;
  @bottom-left { content: "LightCeiling controller PCB: assembly guide"; font: 8pt Arial; color: #888; }
  @bottom-right { content: counter(page) " / " counter(pages); font: 8pt Arial; color: #888; } }
* { box-sizing: border-box; }
body { font: 9.6pt/1.38 "Segoe UI", Arial, sans-serif; color: #1a1a1a; margin: 0; }
h1 { font-size: 20pt; margin: 0 0 1mm; }
h2 { font-size: 12.5pt; margin: 0 0 2mm; display: flex; align-items: center; gap: 2mm; flex-wrap: wrap; }
h3 { font-size: 11pt; margin: 4mm 0 1.5mm; }
.sub { color: #555; margin-bottom: 3mm; }
.num { display: inline-block; background: #1a1a1a; color: #fff; border-radius: 50%; width: 7mm; height: 7mm;
  text-align: center; line-height: 7mm; font-size: 10.5pt; flex: none; }
.badge { display: inline-block; color: #fff; font-size: 7.4pt; font-weight: 600; padding: 0.3mm 1.8mm;
  border-radius: 1.6mm; white-space: nowrap; vertical-align: middle; }
.step { break-inside: avoid; border-top: 0.4mm solid #ccc; padding-top: 3mm; margin-top: 4mm; }
.cols { display: flex; gap: 5mm; align-items: flex-start; }
.figs { flex: none; display: flex; flex-direction: column; gap: 2mm; }
.step.wide .cols { flex-direction: column; }
.text { flex: 1; min-width: 0; }
.text ul, .text ol { margin: 0; padding-left: 4.5mm; }
.text li { margin-bottom: 1.2mm; }
.text p { margin: 0 0 2mm; }
figure { margin: 0; }
figcaption { font-size: 8pt; color: #666; margin-top: 0.5mm; }
.note { background: #f4f4ef; border-left: 1mm solid #bbb; padding: 1.5mm 2.5mm; font-size: 8.8pt; }
.warn { background: #fdecea; border-left: 1mm solid #c62828; padding: 1.5mm 2.5mm; }
table { border-collapse: collapse; }
table.opts td { vertical-align: top; padding: 1mm 1.5mm; border-bottom: 0.2mm solid #e3e3e3; }
table.opts td:first-child { white-space: nowrap; }
table.mini { font-size: 8.6pt; margin: 1.5mm 0 2mm; }
table.mini th, table.mini td { border: 0.2mm solid #ccc; padding: 0.6mm 1.8mm; text-align: left; }
table.mini th { background: #f0f0f0; }
table.parts { width: 100%; font-size: 8.6pt; }
table.parts th { text-align: left; border-bottom: 0.3mm solid #444; padding: 0.8mm 1.5mm; }
table.parts td { border-bottom: 0.2mm solid #ddd; padding: 0.7mm 1.5mm; vertical-align: top; }
tr.sect td { padding-top: 2.2mm; border-bottom: 0.3mm solid #999; }
td.box { font-size: 11pt; width: 5mm; padding: 0 0 0 0.5mm !important; }
td.ref { font-weight: 600; white-space: nowrap; }
table.build { width: 100%; font-size: 9pt; margin: 2mm 0; }
table.build th, table.build td { border: 0.2mm solid #ccc; padding: 1.2mm 2mm; vertical-align: top; text-align: left; }
table.build th { background: #f0f0f0; }
.page { break-after: page; }
.leg { margin-right: 2mm; }
code { font: 8.6pt Consolas, monospace; background: #f2f2f2; padding: 0 1mm; }
.center { display: flex; justify-content: center; }
"""


def document(bd):
    legend, map_svg = overview_html(bd)
    steps = build_html(bd)

    core_rows = [
        ("core", "R3, R4", "wire link (0 Ω)", "resistor leg offcut; 4.7 kΩ for a mixer"),
        ("core", "R1, R2", "100 kΩ", "brn-blk-blk-org-brn"),
        ("core", "R14–R21", "100 Ω × 8", "brn-blk-blk-blk-brn; alternate with R22–R29"),
        ("core", "R22–R29", "100 kΩ × 8", "brn-blk-blk-org-brn"),
        ("core", "R30", "10 kΩ", "brn-blk-blk-red-brn"),
        ("core", "C8, C9", "100 nF ceramic", "marked 104"),
        ("core", "C10", "100 µF 25 V electrolytic", "Ø6.3 mm, + to square pad"),
        ("core", "U3, U4", "DIP-14 socket + SN74AHCT125N", "notch toward USB edge; AHCT/HCT only"),
        ("core", "U1", "2 × 1×24 female header; 2 × 1×24 male on the Teensy", "outer rows only"),
        ("core", "J1", "1×3 male header (or wires)", "R / GND / L, top to bottom"),
        ("core", "J10", "2-pos 5.08 mm screw terminal", "Phoenix 1715721 / KF301-2P"),
        ("core", "J2–J6 (–J9)", "4-pin JST SM pigtail, 22 AWG", "5 for the ceiling; pos. 1 & 3 empty"),
    ]
    fe_rows = [
        ("fe", "R7, R8", "100 kΩ", "brn-blk-blk-org-brn"),
        ("fe", "R9–R12", "10 kΩ × 4", "brn-blk-blk-red-brn"),
        ("fe", "C1, C2", "1 µF 50 V electrolytic", "+ toward R9/R10 (square pad)"),
        ("fe", "C3, C4", "1 nF ceramic (820 pF with mixer)", "marked 102 (821)"),
        ("fe", "C5", "10 µF electrolytic", "+ to square pad"),
        ("fe", "D1–D4", "BAT85 Schottky (BAT43/42, 1N5711)", "band to square pad / K; not 1N581x"),
    ]
    pcm_rows = [
        ("pcm", "R13", "10 Ω", "brn-blk-blk-gld-brn"),
        ("pcm", "C6", "100 µF 25 V electrolytic", "+ to square pad"),
        ("pcm", "C7", "100 nF ceramic", "marked 104"),
        ("pcm", "U2", "1×6 + 1×6 + 1×3 female headers", "aligned on the module itself"),
        ("pcm", "module", "PCM1808 module + 15 male pins", "BCK in the square pad"),
    ]
    mix_rows = [
        ("mix", "R3, R4", "4.7 kΩ instead of the links", "yel-vio-blk-brn-brn"),
        ("mix", "R5, R6", "4.7 kΩ", "otherwise empty"),
        ("mix", "C3, C4", "820 pF instead of 1 nF", "front end only"),
    ]
    opt_rows = [
        ("opt", "J11", "1×4 male header", "I2C: 3V3, GND, SDA 18, SCL 19"),
        ("opt", "J12", "1×3 male header", "Serial1: GND, RX 0, TX 1"),
        ("opt", "TP1–TP3", "wire loops", "VBIAS, +5V_A, GND"),
        ("opt", "J13, J14", "leave empty", "breakout of every Teensy pin"),
        ("opt", "H1–H4", "M3 standoffs", "no electrical connection"),
    ]

    page1 = f"""
<div class="page">
<h1>Controller PCB: assembly guide</h1>
<div class="sub">LightCeiling carrier board for the Teensy 4.1 · all through-hole · board file
<code>Hardware/kicad/LightCeiling/LightCeiling.kicad_pcb</code> · see <code>Hardware/PCB_PLAN.md</code></div>
<p>Every part on the board, coloured by the build it belongs to. Values are written on the parts.
Printed at 100% (no "fit to page"), the drawing below is <b>1:1</b>: lay the bare board or a part on it
to check.</p>
<div>{legend}</div>
<div class="center" style="margin-top:3mm">{map_svg}</div>
<h3>Conventions on this board</h3>
<ul style="margin:0;padding-left:5mm">
<li><b>Square pad</b> = pin 1: <b>+</b> on electrolytics, <b>cathode (band)</b> on diodes, <b>DATA</b> on strip outputs,
<b>L</b> on J1, pin 1 on sockets.</li>
<li><b>USB edge</b> is the top. The Teensy's USB, and the notches on U3/U4, point that way.</li>
<li>Resistor legs bend to 10.16 mm (0.4 in), diodes to 7.62 mm (0.3 in).</li>
</ul>
</div>"""

    page2 = f"""
<div class="page">
<h2>Choose the build</h2>
<table class="build">
<tr><th>Build</th><th>Fit</th><th>Leave empty</th><th>When</th></tr>
<tr><td>{badge("fe")}<br><b>Front end only</b></td><td>Every-build parts + R7–R12, C1–C5, D1–D4</td>
<td>U2 sockets, R13, C6, C7</td><td><b>Recommended now.</b> It is what the firmware reads (A0/A1).</td></tr>
<tr><td>{badge("pcm")}<br><b>PCM1808 only</b></td><td>Every-build parts + U2 sockets, R13, C6, C7</td>
<td>R7–R12, C1–C5, D1–D4</td><td>Once the firmware gets an I2S input; it has none yet.</td></tr>
<tr><td>{badge("fe")} {badge("pcm")}<br><b>Both</b></td><td>Everything</td><td>–</td>
<td>Development. Both paths share the input; no jumpers.</td></tr>
</table>
<table class="build">
<tr><th>Input source</th><th>R3, R4</th><th>R5, R6</th><th>C3, C4</th></tr>
<tr><td>{badge("core", "PC headphone jack")} (today)</td><td>wire links</td><td>empty</td><td>1 nF</td></tr>
<tr><td>{badge("mix")} DJ mixer line out (−6 dB)</td><td>4.7 kΩ</td><td>4.7 kΩ</td><td>820 pF</td></tr>
</table>
<p><b>Tools:</b> iron at 330–350 °C (leaded) or 350–370 °C (lead-free), flux, flush cutters, pliers,
a multimeter, solder wick. Work one step at a time and tick each part off.</p>
<p class="warn"><b>Safety:</b> the board never sees 12 V; only ground is shared with the LED supply.
Plug and unplug the Teensy, chips and module with USB disconnected. Teensy pins are 3.3 V only.</p>
<h3>Parts checklist</h3>
<p style="margin:0 0 1mm">Tick the sections for your build; skip the rest.</p>
{parts_table([core_rows, fe_rows, pcm_rows, mix_rows, opt_rows])}
</div>"""

    return (f'<!doctype html><html><head><meta charset="utf-8"><title>LightCeiling PCB assembly</title>'
            f"<style>{CSS}</style></head><body>{page1}{page2}<h2 style=\"font-size:15pt\">Step by step</h2>"
            + "".join(steps) + "</body></html>")


def find_browser():
    for p in [r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
              r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
              r"C:\Program Files\Google\Chrome\Application\chrome.exe"]:
        if os.path.exists(p):
            return p
    return shutil.which("msedge") or shutil.which("chrome")


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--html-only", action="store_true", help="write the HTML, skip the PDF")
    args = ap.parse_args()
    bd = Board(BOARD)
    check_board(bd)
    HTML.parent.mkdir(exist_ok=True)
    HTML.write_text(document(bd), encoding="utf-8")
    print("wrote", HTML)
    if args.html_only:
        return
    browser = find_browser()
    if not browser:
        sys.exit("no Edge or Chrome found to print the PDF; open the HTML and print it at 100%")
    try:
        PDF.unlink(missing_ok=True)
    except PermissionError:
        sys.exit(f"{PDF.name} is open in another program; close it and rerun")
    with tempfile.TemporaryDirectory() as prof:
        subprocess.run([browser, "--headless", "--disable-gpu", "--no-pdf-header-footer",
                        f"--user-data-dir={prof}", f"--print-to-pdf={PDF}", HTML.as_uri()],
                       check=True, timeout=120, capture_output=True)
        # the browser can return before the file is complete: wait until its size settles
        last = -1
        for _ in range(60):
            time.sleep(0.5)
            size = PDF.stat().st_size if PDF.exists() else -1
            if size > 0 and size == last:
                break
            last = size
        else:
            sys.exit("the browser did not write the PDF")
    print("wrote", PDF)


if __name__ == "__main__":
    main()
