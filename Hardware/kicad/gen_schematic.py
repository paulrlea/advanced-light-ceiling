"""First-pass schematic for the LightCeiling controller board, from the nets in Hardware/PCB_PLAN.md.

    python Hardware/kicad/gen_schematic.py            write LightCeiling/LightCeiling.kicad_sch
    python Hardware/kicad/gen_schematic.py --check    ...then have kicad-cli export the netlist and
                                                      compare every pin with the table below, and run ERC

The analog sub-circuits (audio input and front end per channel, bias, 5 V filter) and each LED output
chain are drawn as wired circuits, every drawn net still carrying its name as a label. The modules,
headers and test points join them by label: those pins get a short stub ending in a net label, a
power symbol or a no-connect flag. THIS OVERWRITES THE
SCHEMATIC: once it has been edited by hand in KiCad, stop using this script (or lose the edits).
Close the schematic editor before running it.
"""
import json
import math
import re
import subprocess
import sys
import uuid
from pathlib import Path

HERE = Path(__file__).parent
PROJECT = HERE / "LightCeiling"
SCH = PROJECT / "LightCeiling.kicad_sch"
KICAD = Path(r"C:\Program Files\KiCad\10.0")
SYMDIR = KICAD / "share/kicad/symbols"
FPDIR = KICAD / "share/kicad/footprints"
ROOT_UUID = "3b314c58-2db9-4bdf-aef2-a6711919b94b"      # the project file refers to this sheet id
NS = uuid.UUID("6c1d0c7e-52f0-4d0b-9d0a-4c6967687443")
POWER = {"GND", "+5V", "+3V3"}
STUB = 2.54
POWER_STUB = 12.7      # on modules and connectors: carries the boxed power label clear of the signal names

FP_R = "Resistor_THT:R_Axial_DIN0207_L6.3mm_D2.5mm_P10.16mm_Horizontal"
FP_FILM = "Capacitor_THT:C_Rect_L7.2mm_W5.5mm_P5.00mm_FKS2_FKP2_MKS2_MKP2"   # WIMA MKS2 1u/63V is 5 mm wide
FP_CER = "Capacitor_THT:C_Disc_D5.0mm_W2.5mm_P5.00mm"
FP_EL10 = "Capacitor_THT:CP_Radial_D5.0mm_P2.00mm"          # also the 1 uF coupling capacitors
FP_DIODE = "Diode_THT:D_DO-35_SOD27_P7.62mm_Horizontal"     # BAT85 / BAT43 / 1N5711
FP_EL100 = "Capacitor_THT:CP_Radial_D6.3mm_P2.50mm"
FP_WIRE = "Connector_Wire:SolderWire-0.5sqmm_1x02_P4.6mm_D0.9mm_OD2.1mm_Relief"
FP_HDR = "Connector_PinHeader_2.54mm:PinHeader_1x%02d_P2.54mm_Vertical"
FP_TERM = "TerminalBlock_Phoenix:TerminalBlock_Phoenix_MKDS-1,5-2-5.08_1x02_P5.08mm_Horizontal"
FP_TP = "TestPoint:TestPoint_THTPad_D1.5mm_Drill0.7mm"
FP_HOLE = "MountingHole:MountingHole_3.2mm_M3"


def uid(*key):
    return str(uuid.uuid5(NS, "/".join(str(k) for k in key)))


# ---------------------------------------------------------------- library symbols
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


_libtext = {}


def libtext(lib):
    if lib not in _libtext:
        path = HERE / "LightCeiling.kicad_sym" if lib == "LightCeiling" else SYMDIR / f"{lib}.kicad_sym"
        _libtext[lib] = path.read_text(encoding="utf-8")
    return _libtext[lib]


def raw_symbol(lib, name):
    s = libtext(lib)
    i = s.find(f'\n\t(symbol "{name}"')
    if i < 0:
        raise KeyError(f"{lib}:{name}")
    return block(s, i + 2)


def flat_symbol(lib, name):
    """Symbol text with inheritance resolved, as KiCad embeds it in a schematic."""
    b = raw_symbol(lib, name)
    m = re.search(r'\(extends "([^"]+)"\)', b)
    if m:
        parent = flat_symbol(lib, m.group(1))
        def props_of(text):
            found = [block(text, k.start()) for k in re.finditer(r'\n\t\t\(property "', text)]
            return {re.match(r'\s*\(property "([^"]+)"', q).group(1): q.strip() for q in found}
        merged = props_of(parent[:parent.index(f'(symbol "{m.group(1)}_')])
        merged.update(props_of(b))                  # the child's fields win, the parent's others stay
        props = list(merged.values())
        first = parent.index("(property ")
        units = parent.index(f'(symbol "{m.group(1)}_')
        b = (parent[:first] + "\n\t\t".join(props) + "\n\t\t" + parent[units:])
        b = b.replace(f'(symbol "{m.group(1)}"', f'(symbol "{name}"', 1)
        b = b.replace(f'(symbol "{m.group(1)}_', f'(symbol "{name}_')
    return b


def symbol_pins(lib, name):
    """{unit: [(number, name, x, y, angle)]}; unit 0 holds pins shared by all units."""
    b = flat_symbol(lib, name)
    pins = {}
    for m in re.finditer(r'\(symbol "' + re.escape(name) + r'_(\d+)_(\d+)"', b):
        ub = block(b, m.start())
        for p in re.finditer(r'\(pin \w+ \w+\s*\(at ([-\d.]+) ([-\d.]+) (\d+)\)', ub):
            pb = block(ub, p.start())
            num = re.search(r'\(number "([^"]+)"', pb).group(1)
            nam = re.search(r'\(name "([^"]*)"', pb).group(1)
            pins.setdefault(int(m.group(1)), []).append(
                (num, nam, float(p.group(1)), float(p.group(2)), int(p.group(3))))
    return pins


def teensy_pads():
    """Teensy pin label ('23', 'VIN', ...) -> list of pad numbers, from the generated symbol."""
    out = {}
    for num, nam, *_ in symbol_pins("LightCeiling", "Teensy41_Socket")[1]:
        out.setdefault(nam.split("/")[0], []).append(num)
    return out


# ---------------------------------------------------------------- geometry
def rotate(x, y, rot):
    """Screen-space vector after KiCad's counter-clockwise symbol rotation."""
    for _ in range(rot // 90):
        x, y = y, -x
    return x, y


def pin_geometry(p, num):
    lib, name = p["lib"].split(":")
    pins = symbol_pins(lib, name)
    for n, _, px, py, ang in pins.get(p["unit"], []) + pins.get(0, []):
        if n == num:
            ox, oy = -round(math.cos(math.radians(ang))), round(math.sin(math.radians(ang)))
            if p["mirror"] == "y":                   # flipped left-right (only used unrotated)
                px, ox = -px, -ox
            dx, dy = rotate(px, -py, p["rot"])
            ox, oy = rotate(ox, oy, p["rot"])
            return (round(p["at"][0] + dx, 4), round(p["at"][1] + dy, 4)), (ox, oy)
    raise KeyError(f'{p["ref"]} pin {num}')


def unit_pins(p):
    lib, name = p["lib"].split(":")
    pins = symbol_pins(lib, name)
    return [n for n, *_ in pins.get(p["unit"], []) + pins.get(0, [])]


# ---------------------------------------------------------------- the design
PARTS = []


def part(ref, lib, value, fp, at, nets, kind, rot=0, unit=1, dnp=False, pwr="symbol", mirror=None):
    PARTS.append(dict(ref=ref, lib=lib, value=value, fp=fp, at=at, nets=nets, kind=kind, rot=rot,
                      unit=unit, dnp=dnp, pwr=pwr, mirror=mirror, manual=set()))


def two_pin(ref, sym, value, fp, at, top, bottom, **kw):
    part(ref, f"Device:{sym}", value, fp, at, {"1": top, "2": bottom}, "vpass", **kw)


# U1 Teensy
T = teensy_pads()
teensy = {"VIN": "+5V", "GND": "GND", "3V3": "+3V3", "23": "I2S_MCLK", "21": "I2S_BCLK",
          "20": "I2S_LRCLK", "8": "I2S_DIN", "14": "AIN_L", "15": "AIN_R", "32": "LED_OE",
          "18": "I2C_SDA", "19": "I2C_SCL", "0": "SER_RX1", "1": "SER_TX1"}
teensy.update({str(24 + n): f"LED_D{n}" for n in range(8)})
u1 = {}
for label, pads in T.items():
    for pad in pads:
        u1[pad] = teensy.get(label, f"GPIO{label}")      # unused pins: named, and broken out below
part("U1", "LightCeiling:Teensy41_Socket", "Teensy41_Socket", "LightCeiling:Teensy41_Socket",
     (63.5, 88.9), u1, "module", pwr="label")

# Headers, test points, mounting holes (under the Teensy)
part("J11", "Connector_Generic:Conn_01x04", "I2C", FP_HDR % 4, (45.72, 147.32),
     {"1": "+3V3", "2": "GND", "3": "I2C_SDA", "4": "I2C_SCL"}, "conn", pwr="label")
part("J12", "Connector_Generic:Conn_01x03", "Serial1", FP_HDR % 3, (81.28, 147.32),
     {"1": "GND", "2": "SER_RX1", "3": "SER_TX1"}, "conn", pwr="label")
# Breakout: a 1x24 header beside each Teensy socket row, pin for pin, pin 1 at the USB end on both.
# Left row = Teensy pads 1..24, right row = pads 48..25, so each joint is a 2.54 mm straight trace.
part("J13", "Connector_Generic:Conn_01x24", "Breakout left (USB end = 1)", FP_HDR % 24, (48.26, 205.74),
     {str(k): u1[str(k)] for k in range(1, 25)}, "conn", pwr="label")
part("J14", "Connector_Generic:Conn_01x24", "Breakout right (USB end = 1)", FP_HDR % 24, (99.06, 205.74),
     {str(k): u1[str(49 - k)] for k in range(1, 25)}, "conn", pwr="label")
# AIN_L, AIN_R and I2S_MCLK are reachable on the breakout rows, and a test point would add a stub to the clock
for i, net in enumerate(["VBIAS", "+5V_A", "GND"]):
    part(f"TP{i + 1}", "Connector:TestPoint", net, FP_TP, (30.48 + i * 15.24, 256.54), {"1": net}, "tp")
for i in range(4):
    part(f"H{i + 1}", "Mechanical:MountingHole", "M3", FP_HOLE, (38.1 + i * 20.32, 276.86), {}, "hole")

# ---- drawn sub-circuits: pins fetched with pin() are wired by hand instead of getting a label stub
DRAW = []


def pin(ref, num, unit=1):
    p = next(q for q in PARTS if q["ref"] == ref and q["unit"] == unit)
    p["manual"].add(num)
    return pin_geometry(p, num)[0]


def W(*pts):
    for a, b in zip(pts, pts[1:]):
        if a != b:
            DRAW.append(("wire", a, b))


def hline(y, xa, xb, taps=()):
    """Horizontal wire split at every tap, with a junction dot where a branch leaves mid-run."""
    xs = sorted({xa, xb, *taps})
    W(*[(x, y) for x in xs])
    DRAW.extend(("junction", (t, y)) for t in taps if min(xa, xb) < t < max(xa, xb))


def L(net, pt):
    DRAW.append(("label", net, pt))


def PWR(net, pt):
    DRAW.append(("power", net, pt))


def hpart(ref, sym, value, fp, at, left, right, **kw):
    part(ref, f"Device:{sym}", value, fp, at, {"1": left, "2": right}, "hpass", rot=90, **kw)


def hpart_plus_right(ref, sym, value, fp, at, left, right, **kw):
    """Horizontal polarised part with pin 1 (+) on the right."""
    part(ref, f"Device:{sym}", value, fp, at, {"1": right, "2": left}, "hpass", rot=270, **kw)


# Audio input and analog front end, one drawn row per channel, signal left to right:
# jack -> R 100k to GND -> attenuator (series, shunt) -> C 1u -> R 100k to VBIAS -> R 10k -> C 1n, clamp -> ADC
part("J1", "Connector_Generic:Conn_01x03", "Audio in L/GND/R", FP_HDR % 3, (132.08, 78.74),
     {"1": "JACK_L", "2": "GND", "3": "JACK_R"}, "conn", mirror="y")
W(pin("J1", "2"), (149.86, 78.74))
PWR("GND", (149.86, 78.74))


def channel(s, y0, jack, r_jack, r_ser, r_att, c_in, r_bias, r_lp, c_lp, d_hi, d_lo):
    jk, inn, fe, ain = f"JACK_{s}", f"IN_{s}", f"FE_{s}", f"AIN_{s}"
    two_pin(r_jack, "R", "100k", FP_R, (152.4, y0 + 6.35), jk, "GND")
    hpart(r_ser, "R", "0R", FP_R, (165.1, y0), jk, inn)
    two_pin(r_att, "R", "4k7 (DNP)", FP_R, (177.8, y0 + 6.35), inn, "GND", dnp=True)
    # electrolytic: the biased side sits at 1.65 V and the input side at 0 V, so + faces the bias
    hpart_plus_right(c_in, "C_Polarized", "1u 50V", FP_EL10, (193.04, y0), inn, fe)
    two_pin(r_bias, "R", "100k", FP_R, (205.74, y0 - 6.35), "VBIAS", fe)
    hpart(r_lp, "R", "10k", FP_R, (218.44, y0), fe, ain)
    two_pin(c_lp, "C", "1n", FP_CER, (231.14, y0 + 6.35), ain, "GND")
    # clamps, cathode up on both: pin to +3V3 above the line, GND to pin below it
    part(d_hi, "Diode:BAT85", "BAT85", FP_DIODE, (241.3, y0 - 6.35), {"1": "+3V3", "2": ain}, "vpass", rot=270)
    part(d_lo, "Diode:BAT85", "BAT85", FP_DIODE, (251.46, y0 + 6.35), {"1": ain, "2": "GND"}, "vpass", rot=270)

    jx, jy = pin("J1", jack)
    W((jx, jy), (142.24, jy), (142.24, y0))
    hline(y0, 142.24, pin(r_ser, "1")[0], taps=[152.4])
    W((152.4, y0), pin(r_jack, "1"))
    L(jk, (144.78, y0))
    hline(y0, pin(r_ser, "2")[0], pin(c_in, "2")[0], taps=[177.8])
    W((177.8, y0), pin(r_att, "1"))
    L(inn, (180.34, y0))
    hline(y0, pin(c_in, "1")[0], pin(r_lp, "1")[0], taps=[205.74])
    W((205.74, y0), pin(r_bias, "2"))
    L(fe, (198.12, y0))
    hline(y0, pin(r_lp, "2")[0], 259.08, taps=[231.14, 241.3, 251.46])
    W((231.14, y0), pin(c_lp, "1"))
    W((241.3, y0), pin(d_hi, "2"))
    W((251.46, y0), pin(d_lo, "1"))
    L(ain, (259.08, y0))


channel("L", 53.34, "1", "R1", "R3", "R5", "C1", "R7", "R9", "C3", "D1", "D2")
channel("R", 104.14, "3", "R2", "R4", "R6", "C2", "R8", "R10", "C4", "D3", "D4")

# Bias: 3.3 V -> R11 -> VBIAS -> R12 -> GND, C5 across R12
BY = 149.86
two_pin("R11", "R", "10k", FP_R, (139.7, BY - 7.62), "+3V3", "VBIAS")
two_pin("R12", "R", "10k", FP_R, (139.7, BY + 7.62), "VBIAS", "GND")
two_pin("C5", "C_Polarized", "10u", FP_EL10, (152.4, BY + 7.62), "VBIAS", "GND")
W(pin("R11", "2"), (139.7, BY), pin("R12", "1"))
hline(BY, 139.7, 162.56, taps=[152.4])
DRAW.append(("junction", (139.7, BY)))
W((152.4, BY), pin("C5", "1"))
L("VBIAS", (162.56, BY))

# 5 V filter for the PCM1808: +5V -> R13 -> +5V_A, C6 and C7 to GND
hpart("R13", "R", "10R", FP_R, (198.12, BY), "+5V", "+5V_A")
two_pin("C6", "C_Polarized", "100u", FP_EL100, (210.82, BY + 6.35), "+5V_A", "GND")
two_pin("C7", "C", "100n", FP_CER, (223.52, BY + 6.35), "+5V_A", "GND")
hline(BY, pin("R13", "2")[0], 241.3, taps=[210.82, 223.52, 233.68])
W((210.82, BY), pin("C6", "1"))
W((223.52, BY), pin("C7", "1"))
L("+5V_A", (241.3, BY))

part("U2", "LightCeiling:PCM1808_Module", "PCM1808_Module", "LightCeiling:PCM1808_Module",
     (152.4, 205.74),
     {"13": "IN_L", "14": "GND", "15": "IN_R", "7": "GND", "8": "GND", "9": "GND", "12": "+5V_A",
      "6": "+3V3", "11": "+3V3", "4": "I2S_MCLK", "1": "I2S_BCLK", "3": "I2S_LRCLK", "2": "I2S_DIN",
      "5": "GND", "10": "GND"}, "module", pwr="label")

# Level shifters: power units and decoupling
for i, ref in enumerate(("U3", "U4")):
    part(ref, "74xx:74AHCT125", "74AHCT125", "Package_DIP:DIP-14_W7.62mm_Socket",
         (198.12 + i * 25.4, 205.74), {"14": "+5V", "7": "GND"}, "pwrunit", unit=5)
two_pin("C8", "C", "100n", FP_CER, (248.92, 205.74), "+5V", "GND")
two_pin("C9", "C", "100n", FP_CER, (266.7, 205.74), "+5V", "GND")
two_pin("C10", "C_Polarized", "100u", FP_EL100, (284.48, 205.74), "+5V", "GND")

# LED outputs, one drawn row each: Teensy pin -> buffer -> 100R -> (100k to GND) -> strip pads
UNIT_PINS = {1: ("2", "3", "1"), 2: ("5", "6", "4"), 3: ("9", "8", "10"), 4: ("12", "11", "13")}
for n in range(8):
    ref, unit = ("U3", "U4")[n // 4], n % 4 + 1
    a, y, oe = UNIT_PINS[unit]
    y0 = 43.18 + n * 22.86
    buf, strip = f"BUF_D{n}", f"STRIP_D{n}"
    part(ref, "74xx:74AHCT125", "74AHCT125", "Package_DIP:DIP-14_W7.62mm_Socket", (322.58, y0),
         {a: f"LED_D{n}", y: buf, oe: "LED_OE"}, "buf", unit=unit)
    hpart(f"R{14 + n}", "R", "100R", FP_R, (342.9, y0), buf, strip)
    two_pin(f"R{22 + n}", "R", "100k", FP_R, (355.6, y0 + 6.35), strip, "GND")
    part(f"J{2 + n}", "Connector_Generic:Conn_01x02", f"Strip {n}", FP_WIRE, (378.46, y0),
         {"1": strip, "2": "GND"}, "conn")
    W(pin(ref, y, unit), pin(f"R{14 + n}", "1"))
    L(buf, (331.47, y0))
    hline(y0, pin(f"R{14 + n}", "2")[0], pin(f"J{2 + n}", "1")[0], taps=[355.6])
    W((355.6, y0), pin(f"R{22 + n}", "1"))
    L(strip, (358.14, y0))
    gx, gy = pin(f"J{2 + n}", "2")
    W((gx, gy), (368.3, gy), (368.3, gy + 2.54))
    PWR("GND", (368.3, gy + 2.54))

two_pin("R30", "R", "10k", FP_R, (322.58, 236.22), "+3V3", "LED_OE")
part("J10", "Connector_Generic:Conn_01x02", "GND_PSU", FP_TERM, (378.46, 236.22),
     {"1": "GND", "2": "GND"}, "conn")
(ax, ay), (bx, by) = pin("J10", "1"), pin("J10", "2")
W((ax, ay), (368.3, ay), (368.3, by), (368.3, by + 2.54))
W((bx, by), (368.3, by))
DRAW.append(("junction", (368.3, by)))
PWR("GND", (368.3, by + 2.54))

# (ref, net, position, where its net comes from): a flag on a drawn wire needs no stub of its own
FLAGS = [("#FLG01", "GND", (139.7, 241.3), "stub"), ("#FLG02", "+5V_A", (233.68, BY), "wire")]

TEXTS = [
    ((25.4, 19.05), "LightCeiling controller board - generated from Hardware/PCB_PLAN.md (gen_schematic.py)\n"
                    "Sub-circuits are drawn; the modules, headers and test points join them by net label.", 2.0),
    ((25.4, 48.26), "TEENSY 4.1 (socketed, USB power)", 1.6),
    ((25.4, 137.16), "HEADERS, TEST POINTS, MOUNTING", 1.6),
    ((25.4, 168.91), "BREAKOUT  every Teensy pin, used or not, for retrofits and probing.\n"
                     "Place each header 5.08 mm outside its socket row (2.54 would sit under the Teensy board edge), pin 1 at the USB end.", 1.5),
    ((25.4, 246.38), "TEST POINTS", 1.5),
    ((25.4, 269.24), "MOUNTING HOLES  M3, no electrical connection", 1.5),
    ((127.0, 31.75), "AUDIO INPUT and ANALOG FRONT END   (the front end is optional if the PCM1808 is fitted)\n"
                     "IN_L / IN_R also feed the PCM1808.  AIN_L / AIN_R go to Teensy A0 / A1.  "
                     "R1/R2 = README R1.  D1..D4 (BAT85 or BAT43, 1N5711) clamp the pin to 0..3.3 V.\n"
                     "R3..R6 = attenuator: 0R + empty for PC audio; 4k7 + 4k7 for a DJ mixer (-6 dB), "
                     "and then C3/C4 become 820p.\n"
                     "C1/C2 (electrolytic, + to the biased side) + R7/R8 (README C1, R2): high-pass 1.6 Hz.   R9/R10 + C3/C4 (README R3, C2): "
                     "low-pass 15.9 kHz.", 1.5),
    ((146.05, 137.16), "BIAS  VBIAS = 1.65 V\n(README RB1, RB2, CB)", 1.5),
    ((187.96, 132.08), "5 V FILTER for the PCM1808 analog supply\n(corner about 160 Hz)", 1.5),
    ((127.0, 182.88), "PCM1808 MODULE (optional)\nFMT/MD1/MD0 low = slave mode, I2S", 1.6),
    ((193.04, 182.88), "SHIFTER POWER, DECOUPLING", 1.6),
    ((304.8, 31.75), "LED DATA  3.3 V -> 5 V.  Per output: 100R series, 100k pull-down,\n"
                     "solder pads for a JST SM pigtail (DATA + GND only).\n"
                     "LED_OE high (R30) keeps outputs off until firmware drives it low", 1.5),
]


# ---------------------------------------------------------------- output
def font(size=1.27, justify=None):
    j = f" (justify {justify})" if justify else ""
    return f"(effects (font (size {size:g} {size:g})){j})"


def prop(name, value, x, y, hide=False, justify=None, angle=0):
    value = value.replace('"', '\\"')
    return (f'\t\t(property "{name}" "{value}" (at {x:g} {y:g} {angle}){" (hide yes)" if hide else ""} '
            f'(show_name no) (do_not_autoplace no) {font(1.27, justify)})\n')


def field_positions(p):
    x, y = p["at"]
    lib, name = p["lib"].split(":")
    k = p["kind"]
    if k == "vpass":
        return (x + 2.54, y - 1.27, "left"), (x + 2.54, y + 1.27, "left")
    if k == "hpass":
        d = 2.54 if name == "R" else 3.81            # capacitor plates stand taller than a resistor body
        return (x, y - d, None), (x, y + d, None)
    if k == "pwrunit":
        return (x + 7.62, y - 1.27, "left"), (x + 7.62, y + 1.27, "left")
    if k == "buf":
        return (x + 2.54, y - 5.08, "left"), (x + 2.54, y + 5.08, "left")
    if k == "diode":
        return (x, y - 8.89, None), (x, y - 6.35, None)
    if k == "tp":
        return (x + 2.54, y - 5.08, "left"), (x + 2.54, y - 2.54, "left")
    if k == "hole":
        return (x, y - 5.08, None), (x, y + 5.08, None)
    ys = [-py for pins in symbol_pins(lib, name).values() for _, _, _, py, _ in pins]
    if k == "conn" and len(ys) <= 2:                 # small connectors sit in tight rows: text beside
        return (x + 3.81, y, "left"), (x + 3.81, y + 2.54, "left")
    return (x, y + min(ys) - 5.08, None), (x, y + max(ys) + 5.08, None)


def symbol_instance(ref, lib_id, value, fp, at, rot, unit, pins, fields, dnp=False, hide_ref=False,
                    descr="", mirror=None):
    (rx, ry, rj), (vx, vy, vj) = fields
    s = [f'\t(symbol (lib_id "{lib_id}") (at {at[0]:g} {at[1]:g} {rot}){f" (mirror {mirror})" if mirror else ""} (unit {unit}) (body_style 1) '
         f'(exclude_from_sim no) (in_bom yes) (on_board yes) (in_pos_files yes) '
         f'(dnp {"yes" if dnp else "no"}) (uuid "{uid("sym", ref, unit)}")\n',
         # a field's stored angle is relative to the symbol, so a rotated part needs 90 to read level
         prop("Reference", ref, rx, ry, hide_ref, rj, rot % 180), prop("Value", value, vx, vy, False, vj, rot % 180),
         prop("Footprint", fp, at[0], at[1], True), prop("Datasheet", "", at[0], at[1], True),
         prop("Description", descr, at[0], at[1], True)]
    s += [f'\t\t(pin "{n}" (uuid "{uid("pin", ref, unit, n)}"))\n' for n in pins]
    s.append(f'\t\t(instances (project "LightCeiling" (path "/{ROOT_UUID}" (reference "{ref}") '
             f'(unit {unit}))))\n\t)\n')
    return "".join(s)


def build():
    out, used, npwr = [], {}, 0

    def use(lib_id):
        if lib_id not in used:
            lib, name = lib_id.split(":")
            used[lib_id] = flat_symbol(lib, name).replace(f'(symbol "{name}"', f'(symbol "{lib_id}"', 1)

    def power_symbol(net, x, y):
        nonlocal npwr
        npwr += 1
        use(f"power:{net}")
        vy = y + 3.81 if net == "GND" else y - 3.81
        return symbol_instance(f"#PWR{npwr:02d}", f"power:{net}", net, "", (x, y), 0, 1, ["1"],
                               ((x, y + 6.35, None), (x, vy, None)), hide_ref=True)

    def label(net, x, y, ox, oy):
        if net in POWER:
            ang, just = (180, "right") if ox < 0 else (0, "left")
            return (f'\t(global_label "{net}" (shape passive) (at {x:g} {y:g} {ang}) (fields_autoplaced yes) '
                    f'{font(1.27, just)} (uuid "{uid("glabel", net, x, y)}")\n'
                    f'\t\t(property "Intersheetrefs" "${{INTERSHEET_REFS}}" (at {x:g} {y:g} 0) (hide yes) '
                    f'(show_name no) (do_not_autoplace no) {font(1.27, just)})\n\t)\n')
        ang, just = (180, "right bottom") if ox < 0 else (0, "left bottom")
        return (f'\t(label "{net}" (at {x:g} {y:g} {ang}) {font(1.27, just)} '
                f'(uuid "{uid("label", net, x, y)}"))\n')

    def wire(a, b):
        return (f'\t(wire (pts (xy {a[0]:g} {a[1]:g}) (xy {b[0]:g} {b[1]:g})) (stroke (width 0) (type solid)) '
                f'(uuid "{uid("wire", a, b)}"))\n')

    for p in PARTS:
        use(p["lib"])
        pins = unit_pins(p)
        assert set(p["nets"]) == set(pins), (p["ref"], p["unit"], sorted(pins), sorted(p["nets"]))
        out.append(symbol_instance(p["ref"], p["lib"], p["value"], p["fp"], p["at"], p["rot"], p["unit"],
                                   pins, field_positions(p), p["dnp"], mirror=p["mirror"]))
        for num, net in p["nets"].items():
            if num in p["manual"]:                   # wired by hand in DRAW
                continue
            (x, y), (ox, oy) = pin_geometry(p, num)
            if net == "NC":
                out.append(f'\t(no_connect (at {x:g} {y:g}) (uuid "{uid("nc", p["ref"], num)}"))\n')
                continue
            stub = POWER_STUB if net in POWER and p["pwr"] == "label" else STUB
            end = (round(x + ox * stub, 4), round(y + oy * stub, 4))
            out.append(wire((x, y), end))
            if net in POWER and p["pwr"] == "symbol":
                assert not (net == "GND" and oy < 0) and not (net != "GND" and oy > 0), (p["ref"], num)
                out.append(power_symbol(net, *end))
            else:
                assert oy == 0 or net not in POWER, (p["ref"], num, "power label on a vertical stub")
                out.append(label(net, end[0], end[1], ox, oy))

    for ref, net, (x, y), where in FLAGS:
        use("power:PWR_FLAG")
        out.append(symbol_instance(ref, "power:PWR_FLAG", "PWR_FLAG", "", (x, y), 0, 1, ["1"],
                                   ((x, y - 7.62, None), (x, y - 5.08, None)), hide_ref=True))
        if where == "stub":
            out.append(wire((x, y), (x + 7.62, y)))
            out.append(power_symbol(net, x + 7.62, y) if net in POWER else label(net, x + 7.62, y, 1, 0))

    for kind, *args in DRAW:
        if kind == "wire":
            out.append(wire(*args))
        elif kind == "junction":
            (x, y), = args
            out.append(f'\t(junction (at {x:g} {y:g}) (diameter 0) (color 0 0 0 0) '
                       f'(uuid "{uid("junction", x, y)}"))\n')
        elif kind == "label":
            out.append(label(args[0], args[1][0], args[1][1], 1, 0))
        elif kind == "power":
            out.append(power_symbol(args[0], *args[1]))

    for (x, y), text, size in TEXTS:
        text = text.replace("\n", "\\n")            # KiCad wants the escape, not a raw line break
        out.append(f'\t(text "{text}" (exclude_from_sim no) (at {x:g} {y:g} 0) '
                   f'{font(size, "left bottom")} (uuid "{uid("text", x, y)}"))\n')

    libs = "".join("\t\t" + t.replace("\n", "\n\t") + "\n" for t in used.values())
    return ('(kicad_sch\n\t(version 20260306)\n\t(generator "eeschema")\n\t(generator_version "10.0")\n'
            f'\t(uuid "{ROOT_UUID}")\n\t(paper "A3")\n\t(lib_symbols\n{libs}\t)\n' + "".join(out) +
            '\t(sheet_instances\n\t\t(path "/"\n\t\t\t(page "1")\n\t\t)\n\t)\n\t(embedded_fonts no)\n)\n')


def expected_nets():
    nets = {}
    for p in PARTS:
        for num, net in p["nets"].items():
            if net != "NC":
                nets.setdefault(net, set()).add(f'{p["ref"]}.{num}')
    return nets


def check(sch):
    cli = str(KICAD / "bin/kicad-cli.exe")
    net_file, erc_file = sch.with_suffix(".check.net"), sch.with_suffix(".check.erc.json")
    subprocess.run([cli, "sch", "export", "netlist", "--format", "kicadsexpr", "-o", str(net_file), str(sch)],
                   check=True, capture_output=True)
    text = net_file.read_text(encoding="utf-8")
    got = {}
    for m in re.finditer(r'\(net\s*\(code', text):
        b = block(text, m.start())
        name = re.search(r'\(name "([^"]*)"', b).group(1).lstrip("/")
        nodes = set(f"{r}.{n}" for r, n in re.findall(r'\(node\s*\(ref "([^"]+)"\)\s*\(pin "([^"]+)"', b))
        if not name.startswith("unconnected-"):
            got[name] = nodes
    want, bad = expected_nets(), 0
    for name in sorted(set(want) | set(got)):
        if want.get(name) != got.get(name):
            bad += 1
            print(f"  NET MISMATCH {name}: expected-only {sorted(want.get(name, set()) - got.get(name, set()))} "
                  f"netlist-only {sorted(got.get(name, set()) - want.get(name, set()))}")
    pins = sum(len(v) for v in want.values())
    print(f"netlist: {len(got)} nets, {pins} connected pins expected, {bad} mismatches")

    subprocess.run([cli, "sch", "erc", "--format", "json", "--severity-all", "-o", str(erc_file), str(sch)],
                   capture_output=True)
    erc = json.loads(erc_file.read_text(encoding="utf-8"))
    counts = {}
    for sheet in erc.get("sheets", []):
        for v in sheet.get("violations", []):
            key = (v["severity"], v["type"])
            counts.setdefault(key, []).append(v["description"] + " | " + "; ".join(
                i.get("description", "") for i in v.get("items", [])))
    for (sev, typ), items in sorted(counts.items()):
        print(f"  ERC {sev} {typ} x{len(items)}: {items[0][:150]}")
    print("ERC:", sum(len(v) for v in counts.values()), "violations")
    net_file.unlink()
    erc_file.unlink()
    return bad


if __name__ == "__main__":
    for p in PARTS:
        if p["fp"]:
            lib, name = p["fp"].split(":")
            base = HERE if lib == "LightCeiling" else FPDIR
            assert (base / f"{lib}.pretty" / f"{name}.kicad_mod").exists(), f"no footprint {p['fp']}"
    target = Path(sys.argv[sys.argv.index("--out") + 1]) if "--out" in sys.argv else SCH
    if (target.parent / f"~{target.name}.lck").exists():
        sys.exit(f"{target.name} is open in KiCad: close the schematic editor first")
    target.write_text(build(), encoding="utf-8")
    print("wrote", target, f"({len(PARTS)} symbols)")
    if "--check" in sys.argv:
        sys.exit(1 if check(target) else 0)
