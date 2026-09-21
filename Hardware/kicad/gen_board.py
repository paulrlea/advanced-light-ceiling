"""First-pass board for the LightCeiling controller: placement, outline, ground plane, breakout traces.

Run with KiCad's own Python (it has the pcbnew module), PCB editor closed:

    "C:\\Program Files\\KiCad\\10.0\\bin\\python.exe" Hardware/kicad/gen_board.py [--out other.kicad_pcb]

Parts, footprints, nets and the links back to the schematic symbols all come from the netlist that
kicad-cli exports from LightCeiling.kicad_sch, so this follows the schematic as it is, generated or
hand-edited. Only the positions below are this script's own. It routes the 5.08 mm traces between
the Teensy socket and its breakout rows and six critical nets (I2S and the two ADC inputs), locked;
the rest is left as ratsnest for route_board.py (Freerouting) or for routing by hand.
THIS OVERWRITES THE BOARD: once the board has been edited in KiCad, stop using it.
"""
import re
import subprocess
import sys
from pathlib import Path

import pcbnew

HERE = Path(__file__).resolve().parent
PROJECT = HERE / "LightCeiling"
SCH = PROJECT / "LightCeiling.kicad_sch"
PCB = PROJECT / "LightCeiling.kicad_pcb"
KICAD = Path(r"C:\Program Files\KiCad\10.0")
STOCK = KICAD / "share/kicad/footprints"
OX, OY = 100.0, 50.0            # board's top-left corner on the page, mm
W = H = 100.0                   # JLCPCB's cheapest tier

# ---------------------------------------------------------------- placement (board mm, pad 1 / origin)
# Zones, as in PCB_PLAN.md: Teensy in the middle with USB at the top edge; audio on the right beside
# pins 14-23; shifters on the left beside pins 24-32; LED resistors and strip pads along the bottom.
TX, TY = 36.0, 4.5              # Teensy pad 1 (left row, USB end); right row is 15.24 to the right
PLACE = {
    "U1": (TX, TY, 0),
    "J13": (TX - 5.08, TY, 0), "J14": (TX + 15.24 + 5.08, TY, 0),
    # PCM1808 module turned 90 so its BCK..3V3 row faces the Teensy and LIN/RIN face the front end
    "U2": (62.5, 28.5, 90),
    "R13": (93.2, 23.0, 90), "C7": (97.2, 16.5, 90), "C6": (95.5, 29.5, 90), "TP2": (95.5, 35.0, 0),
    # Audio front end, signal running right (J1) to left (Teensy). The RIGHT channel is the upper
    # block: Teensy pin 15 (right) sits above pin 14 (left) on the socket, so this order lets both ADC
    # traces run down the gap beside the socket without crossing. J1 is turned 180 to match.
    "R4": (94.16, 44.0, 180), "C2": (77.0, 44.0, 0), "R10": (72.16, 44.0, 180),
    "C4": (61.6, 49.2, 0), "D3": (76.82, 49.2, 180), "R6": (79.2, 49.2, 0),
    "R8": (62.0, 53.0, 0), "D4": (74.6, 53.0, 0), "R2": (97.0, 53.0, 180),
    # bias and the audio header between the two channels
    "R11": (62.0, 57.0, 0), "R12": (72.16, 60.4, 180), "C5": (76.5, 58.7, 0), "TP1": (84.0, 58.7, 0),
    "J1": (97.5, 61.58, 180),
    # left channel, mirrored top to bottom
    "R7": (62.0, 65.0, 0), "D2": (74.6, 65.0, 0), "R1": (97.0, 65.0, 180),
    "C3": (61.6, 68.6, 0), "D1": (76.82, 68.6, 180), "R5": (79.2, 68.6, 0),
    "R3": (94.16, 73.4, 180), "C1": (77.0, 73.4, 0), "R9": (72.16, 73.4, 180),
    # shifters and their decoupling, left of the Teensy's LED pins
    "U3": (6.0, 27.0, 0), "U4": (18.5, 27.0, 0), "C8": (7.0, 23.0, 0), "C9": (19.5, 23.0, 0),
    "C10": (8.5, 14.0, 0), "R30": (8.0, 64.5, 0),
    "J11": (17.0, 10.0, 0), "J12": (24.0, 10.0, 0), "TP3": (11.0, 5.0, 0),
    # GND_PSU on the left edge, wire entry outward: strip return current then stays in the
    # bottom-left of the board, the far side from the audio parts
    "J10": (6.0, 53.0, 270),
    "H1": (4.0, 4.0, 0), "H2": (96.0, 4.0, 0), "H3": (4.0, 96.0, 0), "H4": (96.0, 96.0, 0),
}
for n in range(8):              # per output: series R (pad 2 down), pull-down (pad 2 up), strip pads
    PLACE[f"R{14 + n}"] = (9.6 + 6.4 * n, 70.6, 270)
    PLACE[f"R{22 + n}"] = (12.8 + 6.4 * n, 80.76, 90)
    PLACE[f"J{2 + n}"] = (9.5 + 9.9 * n, 85.0, 0)


# ---------------------------------------------------------------- netlist
def block(s, i):
    depth = 0
    for k in range(i, len(s)):
        if s[k] == "(":
            depth += 1
        elif s[k] == ")":
            depth -= 1
            if depth == 0:
                return s[i:k + 1]
    raise ValueError("unbalanced")


def read_netlist():
    out = PROJECT / "_board.net"
    subprocess.run([str(KICAD / "bin/kicad-cli.exe"), "sch", "export", "netlist", "--format", "kicadsexpr",
                    "-o", str(out), str(SCH)], check=True, capture_output=True)
    text = out.read_text(encoding="utf-8")
    out.unlink()
    comps, pads = {}, {}
    for m in re.finditer(r'\(comp\s*\(ref "([^"]+)"\)', text):
        b = block(text, m.start())
        fp = re.search(r'\(footprint "([^"]*)"\)', b)
        stamps = block(b, b.rfind("(tstamps"))       # the last one is the symbol's own (one per unit)
        comps[m.group(1)] = dict(
            value=re.search(r'\(value "([^"]*)"\)', b).group(1),
            footprint=fp.group(1) if fp else "",
            uuids=re.findall(r'"([0-9a-f-]{36})"', stamps),
            dnp=bool(re.search(r'\(property\s*\(name "dnp"\)', b)))
    for m in re.finditer(r'\(net\s*\(code', text):
        b = block(text, m.start())
        name = re.search(r'\(name "([^"]*)"', b).group(1)
        for ref, pin in re.findall(r'\(node\s*\(ref "([^"]+)"\)\s*\(pin "([^"]+)"', b):
            pads[(ref, pin)] = name
    return comps, pads


# ---------------------------------------------------------------- board
def mm(v):
    return pcbnew.FromMM(v)


def pt(x, y):
    return pcbnew.VECTOR2I(mm(OX + x), mm(OY + y))


def build(target):
    comps, padnets = read_netlist()
    missing = sorted(set(comps) - set(PLACE))
    assert not missing, f"no position for {missing}"
    board = pcbnew.BOARD()
    nets = {}

    def net(name):
        if name not in nets:
            nets[name] = pcbnew.NETINFO_ITEM(board, name)
            board.Add(nets[name])
        return nets[name]

    fps = {}
    for ref, c in sorted(comps.items()):
        lib, name = c["footprint"].split(":")
        base = HERE if lib == "LightCeiling" else STOCK
        fp = pcbnew.FootprintLoad(str(base / f"{lib}.pretty"), name)
        fp.SetFPID(pcbnew.LIB_ID(lib, name))
        fp.SetReference(ref)
        fp.SetValue(c["value"])
        fp.SetPath(pcbnew.KIID_PATH("/" + c["uuids"][0]))
        if c["dnp"] and hasattr(fp, "SetDNP"):
            fp.SetDNP(True)
        x, y, rot = PLACE[ref]
        fp.SetPosition(pt(x, y))
        fp.SetOrientationDegrees(rot)
        for pad in fp.Pads():
            name_ = padnets.get((ref, pad.GetNumber()))
            if name_:
                pad.SetNet(net(name_))
        # the schematic lists every part in the BOM; some library footprints opt out, which the
        # schematic-parity check reports
        fp.SetAttributes(fp.GetAttributes() & ~pcbnew.FP_EXCLUDE_FROM_BOM)
        if ref.startswith("H"):
            fp.Reference().SetVisible(False)         # a corner hole's label would hang off the board
        if ref.startswith("R"):                      # label inside the body: the rows are packed tight
            pads = [p.GetPosition() for p in fp.Pads()]
            text = fp.Reference()
            text.SetPosition(pcbnew.VECTOR2I((pads[0].x + pads[1].x) // 2, (pads[0].y + pads[1].y) // 2))
            text.SetTextSize(pcbnew.VECTOR2I(mm(0.8), mm(0.8)))
            text.SetTextThickness(mm(0.12))
        board.Add(fp)
        fps[ref] = fp

    def pad_at(ref, num):
        p = next(p for p in fps[ref].Pads() if p.GetNumber() == num).GetPosition()
        return pcbnew.ToMM(p.x) - OX, pcbnew.ToMM(p.y) - OY

    # sanity: the rotation convention this table assumes (positive = counter-clockwise on screen)
    assert pad_at("R13", "2")[1] < pad_at("R13", "1")[1], "R13 should point up"
    assert pad_at("R14", "2")[1] > pad_at("R14", "1")[1], "R14 should point down"
    assert pad_at("U2", "6")[1] < pad_at("U2", "1")[1] and pad_at("U2", "7")[0] > pad_at("U2", "1")[0], "U2"
    assert pad_at("R3", "2")[0] < pad_at("R3", "1")[0], "R3 should point left"

    outline = pcbnew.PCB_SHAPE(board)
    outline.SetShape(pcbnew.SHAPE_T_RECT)
    outline.SetStart(pt(0, 0))
    outline.SetEnd(pt(W, H))
    outline.SetLayer(pcbnew.Edge_Cuts)
    outline.SetWidth(mm(0.1))
    board.Add(outline)

    # breakout rows: one straight trace per Teensy pin, wider on the supply pins
    for row, ref, first in (("left", "J13", 1), ("right", "J14", 48)):
        for k in range(1, 25):
            upad = str(k if row == "left" else 49 - k)
            a, b = pad_at("U1", upad), pad_at(ref, str(k))
            assert abs(a[1] - b[1]) < 0.01, (ref, k, a, b)
            name_ = padnets[("U1", upad)]
            t = pcbnew.PCB_TRACK(board)
            t.SetStart(pt(*a))
            t.SetEnd(pt(*b))
            t.SetLayer(pcbnew.F_Cu)
            t.SetWidth(mm(0.5 if name_ in ("GND", "+5V", "+3V3") else 0.25))
            t.SetNet(net(name_))
            board.Add(t)

    # ---- critical routes (board mm). Everything else is left for the autorouter.
    def route(ref, pad, layer, pts, width=0.25):
        name_ = padnets[(ref, pad)]
        for a_, b_ in zip(pts, pts[1:]):
            t = pcbnew.PCB_TRACK(board)
            t.SetStart(pt(*a_))
            t.SetEnd(pt(*b_))
            t.SetLayer(layer)
            t.SetWidth(mm(width))
            t.SetNet(net(name_))
            t.SetLocked(True)
            board.Add(t)

    def at(ref, pad):
        x, y = pad_at(ref, pad)
        return round(x, 3), round(y, 3)

    j14 = {n: at("J14", str(n)) for n in (4, 6, 7, 12, 13)}       # pins 23, 21, 20, 15, 14
    # I2S: master clock and bit clock on top, down the gap between the breakout row and the module
    route("U2", "4", pcbnew.F_Cu, [j14[4], (59.9, 15.7), (59.9, 18.28), at("U2", "4")])
    route("U2", "1", pcbnew.F_Cu, [j14[6], (58.6, 19.48), (58.6, 24.6), at("U2", "1")])
    # word clock has to cross the bit clock: 7 mm on the bottom, pad to pad
    route("U2", "3", pcbnew.B_Cu, [j14[7], (58.82, 19.74), at("U2", "3")])
    # data out to Teensy pin 8 on the far row: the one planned bottom trace, threaded midway
    # between the socket pads (0.3 mm clearance each side)
    route("U2", "2", pcbnew.B_Cu, [at("U2", "2"), (61.5, 26.09), (37.5, 26.09), at("U1", "10")])
    # ADC inputs: down the same gap, right channel inside, clear of the I2S lines above
    route("R10", "2", pcbnew.F_Cu, [j14[12], (59.6, 35.72), (59.6, 41.6), at("R10", "2")])
    # ...the left channel's trace goes through C3's pad on the way, which the autorouter could not reach
    route("R9", "2", pcbnew.F_Cu, [j14[13], (58.3, 36.96), (58.3, 65.3), at("C3", "1"), (62.0, 69.0),
                                   at("R9", "2")])

    zone = pcbnew.ZONE(board)
    zone.SetLayer(pcbnew.B_Cu)
    zone.SetNet(net("GND"))
    zone.SetZoneName("GND plane")
    zone.SetLocalClearance(mm(0.3))
    zone.SetMinThickness(mm(0.25))
    zone.SetPadConnection(pcbnew.ZONE_CONNECTION_THERMAL)
    poly = zone.Outline()
    poly.NewOutline()
    for x, y in ((0, 0), (W, 0), (W, H), (0, H)):
        poly.Append(mm(OX + x), mm(OY + y))
    board.Add(zone)
    pcbnew.ZONE_FILLER(board).Fill(board.Zones())

    pcbnew.SaveBoard(str(target), board)
    print(f"wrote {target}: {len(fps)} footprints, {len(nets)} nets, 48 breakout traces, "
          f"6 locked critical routes, GND zone on B.Cu")


if __name__ == "__main__":
    target = Path(sys.argv[sys.argv.index("--out") + 1]) if "--out" in sys.argv else PCB
    if (target.parent / f"~{target.name}.lck").exists():
        sys.exit(f"{target.name} is open in KiCad: close the PCB editor first")
    build(target)
