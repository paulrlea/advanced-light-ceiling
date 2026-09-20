"""Write LightCeiling.kicad_sym (Teensy 4.1 socket, PCM1808 module) and the Teensy socket footprint.

Rerun after editing:  python Hardware/kicad/gen_symbols.py
Pad numbers must stay in step with the footprints: Teensy41_Socket is numbered like a DIP (1-24
down the left edge from the USB end, 25-48 back up the right edge), PCM1808_Module as in
gen_pcm1808_footprint.py.
"""
from pathlib import Path

HERE = Path(__file__).parent
P = 2.54

# (pad, name, electrical type), in physical order from the USB end.
# Power: with USB power the Teensy drives VIN (5 V) and 3V3. Only one 3V3 pin is power_out, since
# KiCad's rules check rejects two power outputs on one net.
T_LEFT = [(1, "GND", "power_in"), (2, "0/RX1", "b"), (3, "1/TX1", "b"), (4, "2", "b"), (5, "3", "b"),
          (6, "4", "b"), (7, "5", "b"), (8, "6", "b"), (9, "7/I2S_OUT1A", "b"), (10, "8/I2S_IN1", "b"),
          (11, "9", "b"), (12, "10/CS", "b"), (13, "11/MOSI", "b"), (14, "12/MISO", "b"),
          (15, "3V3", "passive"), (16, "24/A10", "b"), (17, "25/A11", "b"), (18, "26/A12", "b"),
          (19, "27/A13", "b"), (20, "28", "b"), (21, "29", "b"), (22, "30", "b"), (23, "31", "b"),
          (24, "32", "b")]
T_RIGHT = [(48, "VIN", "power_out"), (47, "GND", "power_in"), (46, "3V3", "power_out"),
           (45, "23/A9/MCLK1", "b"), (44, "22/A8", "b"), (43, "21/A7/BCLK1", "b"),
           (42, "20/A6/LRCLK1", "b"), (41, "19/A5/SCL", "b"), (40, "18/A4/SDA", "b"),
           (39, "17/A3", "b"), (38, "16/A2", "b"), (37, "15/A1", "b"), (36, "14/A0", "b"),
           (35, "13/SCK/LED", "b"), (34, "GND", "power_in"), (33, "41/A17", "b"), (32, "40/A16", "b"),
           (31, "39/A15", "b"), (30, "38/A14", "b"), (29, "37", "b"), (28, "36", "b"), (27, "35", "b"),
           (26, "34", "b"), (25, "33", "b")]

M_LEFT = [(13, "LIN", "passive"), (14, "GND", "power_in"), (15, "RIN", "passive"), None,
          (7, "FMT", "input"), (8, "MD1", "input"), (9, "MD0", "input")]
M_RIGHT = [(12, "5V", "power_in"), (6, "3V3", "power_in"), (11, "3V3", "power_in"), None,
           (4, "SCK", "input"), (1, "BCK", "input"), (3, "LRC", "input"), (2, "OUT", "output"), None,
           (5, "GND", "power_in"), (10, "GND", "power_in")]

TYPES = {"b": "bidirectional"}
FONT = "(effects (font (size 1.27 1.27)))"


def prop(name, value, x, y, hide=False):
    return (f'\t\t(property "{name}" "{value}" (at {x:g} {y:g} 0) (show_name no) (do_not_autoplace no)'
            f'{" (hide yes)" if hide else ""} {FONT})\n')


def pin(entry, x, y, rot):
    num, name, typ = entry
    return (f'\t\t\t(pin {TYPES.get(typ, typ)} line (at {x:g} {y:g} {rot}) (length 2.54) '
            f'(name "{name}" {FONT}) (number "{num}" {FONT}))\n')


def symbol(name, ref, footprint, descr, left, right, half_w):
    rows = max(len(left), len(right))
    top = (rows - 1) / 2 * P
    top = round(top / 1.27) * 1.27                     # keep pins on the 1.27 mm grid
    s = [f'\t(symbol "{name}"\n\t\t(pin_names (offset 1.016))\n\t\t(exclude_from_sim no)\n'
         '\t\t(in_bom yes)\n\t\t(on_board yes)\n\t\t(in_pos_files yes)\n'
         '\t\t(duplicate_pin_numbers_are_jumpers no)\n',
         prop("Reference", ref, 0, top + 5.08), prop("Value", name, 0, -top - 5.08),
         prop("Footprint", footprint, 0, 0, True), prop("Datasheet", "", 0, 0, True),
         prop("Description", descr, 0, 0, True),
         f'\t\t(symbol "{name}_1_1"\n'
         f'\t\t\t(rectangle (start {-half_w:g} {top + P:g}) (end {half_w:g} {-top - P:g}) '
         '(stroke (width 0.254) (type default)) (fill (type background)))\n']
    for i, e in enumerate(left):
        if e:
            s.append(pin(e, -half_w - P, top - i * P, 0))
    for i, e in enumerate(right):
        if e:
            s.append(pin(e, half_w + P, top - i * P, 180))
    s.append("\t\t)\n\t\t(embedded_fonts no)\n\t)\n")
    return "".join(s)


lib = ['(kicad_symbol_lib\n\t(version 20251024)\n\t(generator "gen_symbols")\n'
       '\t(generator_version "10.0")\n',
       symbol("Teensy41_Socket", "U", "LightCeiling:Teensy41_Socket",
              "Teensy 4.1 on two 1x24 pin sockets, outer rows only; pins in physical order, USB end at the top",
              T_LEFT, T_RIGHT, 17.78),
       symbol("PCM1808_Module", "U", "LightCeiling:PCM1808_Module",
              "PCM1808 stereo ADC breakout (purple, three headers); needs 5 V and 3.3 V, no regulator on board",
              M_LEFT, M_RIGHT, 10.16),
       ")\n"]
(HERE / "LightCeiling.kicad_sym").write_text("".join(lib), encoding="utf-8")


# ---- Teensy 4.1 socket footprint: two rows 15.24 mm apart, board 17.78 x 60.96 mm ----
def ffont(size, thick):
    return f"(effects (font (size {size} {size}) (thickness {thick})))"


def fline(a, b, layer, w):
    return (f'\t(fp_line (start {a[0]:g} {a[1]:g}) (end {b[0]:g} {b[1]:g}) '
            f'(stroke (width {w}) (type solid)) (layer "{layer}"))\n')


def frect(x0, y0, x1, y1, layer, w):
    pts = [(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)]
    return "".join(fline(a, b, layer, w) for a, b in zip(pts, pts[1:]))


ROW = 15.24
f = ['(footprint "Teensy41_Socket"\n\t(version 20260206)\n\t(generator "gen_symbols")\n\t(layer "F.Cu")\n'
     '\t(descr "Teensy 4.1 on two 1x24 2.54 mm pin sockets, rows 15.24 mm apart; pad 1 = GND at the '
     'USB end, numbered like a DIP")\n\t(tags "Teensy 4.1 socket")\n'
     f'\t(property "Reference" "REF**" (at {ROW / 2:g} -5.2 0) (layer "F.SilkS") {ffont(1, 0.15)})\n'
     f'\t(property "Value" "Teensy41_Socket" (at {ROW / 2:g} 61.4 0) (layer "F.Fab") {ffont(1, 0.15)})\n'
     '\t(attr through_hole)\n']
for i, (num, name, _) in enumerate(T_LEFT):
    name = name.split("/")[0]                      # the full names collide mid-board
    f.append(f'\t(pad "{num}" thru_hole {"rect" if num == 1 else "circle"} (at 0 {i * P:g}) (size 1.7 1.7) '
             '(drill 1) (layers "*.Cu" "*.Mask") (remove_unused_layers no))\n')
    f.append(f'\t(fp_text user "{name}" (at 1.6 {i * P:g} 0) (layer "F.Fab") '
             f'(effects (font (size 0.7 0.7) (thickness 0.1)) (justify left)))\n')
for i, (num, name, _) in enumerate(T_RIGHT):
    name = name.split("/")[0]
    f.append(f'\t(pad "{num}" thru_hole circle (at {ROW:g} {i * P:g}) (size 1.7 1.7) '
             '(drill 1) (layers "*.Cu" "*.Mask") (remove_unused_layers no))\n')
    f.append(f'\t(fp_text user "{name}" (at {ROW - 1.6:g} {i * P:g} 0) (layer "F.Fab") '
             f'(effects (font (size 0.7 0.7) (thickness 0.1)) (justify right)))\n')
top, bot = -1.27, 23 * P + 1.27
f.append(frect(-1.27, top, ROW + 1.27, bot, "F.Fab", 0.1))
f.append(frect(-1.42, top - 0.15, ROW + 1.42, bot + 0.15, "F.SilkS", 0.12))
f.append(frect(-1.8, top - 2.8, ROW + 1.8, bot + 0.5, "F.CrtYd", 0.05))      # room for the USB plug end
f.append(frect(ROW / 2 - 4, top - 1.5, ROW / 2 + 4, top + 4.5, "F.Fab", 0.1))  # micro-USB connector
f.append(frect(ROW / 2 - 4, top - 1.5, ROW / 2 + 4, top - 0.15, "F.SilkS", 0.12))
f.append(f'\t(fp_text user "USB" (at {ROW / 2:g} {top - 2.4:g} 0) (layer "F.SilkS") {ffont(0.9, 0.13)})\n')
f.append(")\n")
(HERE / "LightCeiling.pretty").mkdir(exist_ok=True)
(HERE / "LightCeiling.pretty" / "Teensy41_Socket.kicad_mod").write_text("".join(f), encoding="utf-8")

# ---- project library tables: KiCad reads them from the project's own folder (LightCeiling/) ----
PROJECT = HERE / "LightCeiling"
PROJECT.mkdir(exist_ok=True)
for kind, uri in (("sym", "LightCeiling.kicad_sym"), ("fp", "LightCeiling.pretty")):
    (PROJECT / f"{kind}-lib-table").write_text(
        f'({kind}_lib_table\n\t(version 7)\n\t(lib (name "LightCeiling") (type "KiCad") '
        f'(uri "${{KIPRJMOD}}/../{uri}") (options "") (descr "LightCeiling controller board"))\n)\n',
        encoding="utf-8")
print("wrote symbols and Teensy41_Socket footprint in", HERE, "and library tables in", PROJECT)
