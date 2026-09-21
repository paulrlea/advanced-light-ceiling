# LightCeiling controller PCB: plan

Carrier board for the Teensy 4.1, the PCM1808 ADC module, the strip data level shifters and the
analog front end. The schematic exists (generated, checked by KiCad's netlist and rules check), and
the board is placed and fully routed (critical nets by hand, the rest autorouted; KiCad's design
rules check is clean). Not yet ordered. Parts to buy:
[PARTS_ORDER.md](PARTS_ORDER.md). Last updated 2026-09-20.

## Decisions (2026-09-20)

- **Modules plug into female headers** (plain 0.1 in, not necessarily machined-pin): the Teensy 4.1
  on its two outer 24-pin rows, the PCM1808 module on its three headers. The 74AHCT125N level
  shifters go in DIP-14 sockets.
- **No 12 V on the board.** The board is powered from the Teensy's USB (Potato, PC, or a plain USB
  charger, which keeps the lights running with the Potato down). Only ground is shared with the
  12 V strip supply.
- **Two audio inputs, either or both populated:** the PCM1808 module over I2S, and the README's
  analog front end into A0/A1. Someone without the module fits only the front-end passives, which
  is what today's firmware uses. Both share the input jacks; no jumpers.
- **8 strip data outputs routed** (two 74AHCT125). The default layout uses 5.
- **Strip outputs are 4-pin JST SM pigtails carrying only DATA and GND.** JST SM is a wire-to-wire
  connector with no board-mount version, so each output is a pair of solder-wire pads with
  strain-relief holes, and the pigtail is soldered in.
- **Audio input is panel-mount RCA jacks** wired to a 3-pin header on the board (L, GND, R).
- **Drawn in KiCad** (10.0 is installed; the library names below were checked against it).

## The PCM1808 module (from `ADC_Board_Photo.jpg`)

The photo is a seller's product shot, so it gives the pin order but no dimensions.

Seen from the component side with LIN/RIN on the left:

| Header | Pins, in order |
|---|---|
| Top, left → right | BCK, OUT, LRC, SCK, GND, 3.3V |
| Bottom, left → right | FMY (the chip's FMT), MD1, MD0, GND, 3.3, +5V |
| Left, top → bottom | LIN, GND (marked "–"), RIN |

What the photo shows, and what it means for the carrier board:

- **No regulator on the module.** The carrier must supply both 5 V (analog) and 3.3 V (digital).
- **10 µF electrolytics in series with LIN and RIN**, so the carrier adds no coupling capacitors on
  this path. Each is followed by a 10 kΩ resistor ("103") and a small ceramic, which looks like an
  input filter; the exact circuit can't be read from the photo.
- **A 4 × 100 Ω resistor array ("101") sits in the four I2S lines.** The carrier adds no series
  resistors of its own; keep those traces short (under ~5 cm).
- **The two 3.3 V pins look joined** by a trace down the right-hand edge, and the GND pins by the
  pour. Confirm both with a meter; the carrier connects all of them anyway.

### Dimensions, measured from the photo (2026-09-20)

The photo is square-on, so the 2.54 mm header pitch gives its scale: 94.3 px per pitch along the top
row, 94.1 along the bottom row and 94.2 down the left header (37.1 px/mm). Horizontal and vertical
scales agreeing within 0.2% means no visible perspective or lens stretch. Hole centres were found
from the white hole interiors and checked by overlaying them, and then the finished footprint, on
the photo. Centre positions repeat to about 1 px (0.03 mm).

| Dimension | Measured | Used in the footprint |
|---|---|---|
| Top row to bottom row | 25.36 mm | 25.40 mm (1.000 in) |
| Bottom row shifted along the row vs. top row | 0.03 mm | 0 |
| Left header, distance left of the BCK/FMY column | 9.52 mm | 9.525 mm (0.375 in) |
| Left header pins below the top row | 10.53 / 13.07 / 15.61 mm | 10.54 / 13.08 / 15.62 mm |
| Module outline | 33.8 × 26.9 mm | approximate (edge shadow included) |
| Top row holes to the board edge | ≈ 0.65 mm | – |
| Mounting holes | ≈ 29.8 × 22.9 mm apart, ≈ 3.5 mm | not in the footprint; the sockets hold the module |

- **The left header is not centred between the rows:** its middle pin is 0.38 mm below the midline
  (toward the FMY row). That is well above the measurement noise, so the footprint keeps it, but it
  is the least certain number here: those three holes are drilled 1.1 mm instead of 1.0 mm.
- **What the photo can't tell:** whether the module on hand is the same board revision as the
  seller's picture. The numbers landing on round inch values (1.000 in, 0.375 in) suggests the
  measurement is right; it says nothing about clones with a different layout.

**Before ordering boards:** print the footprint 1:1 on paper and lay the real module on it. When
assembling, plug the three sockets onto the module's pins first and solder them to the carrier with
the module in place, so they align to the module rather than to the drawing.

### Footprint

`Hardware/kicad/LightCeiling.pretty/PCM1808_Module.kicad_mod`, written by
`Hardware/kicad/gen_pcm1808_footprint.py` (edit the numbers at its top and rerun if calipers
disagree). KiCad 10.0.6 loads and plots it. See [Project library](#project-library) for how KiCad
finds it.

| Pad | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | 10 | 11 | 12 | 13 | 14 | 15 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Pin | BCK | OUT | LRC | SCK | GND | 3V3 | FMT | MD1 | MD0 | GND | 3V3 | 5V | LIN | GND | RIN |

The module's symbol has to use these pad numbers.

Mounted component side up with its pins pointing down, the module's pin order seen from above is
the same as in the photo (not mirrored).

## Nets

### Power

| Net | From → to | Notes |
|---|---|---|
| `+5V` | Teensy VIN pin (= USB 5 V) → both 74AHCT125 VCC, `+5V_A` filter | 0.1 µF at each shifter, 100 µF bulk near them |
| `+5V_A` | `+5V` → 10 Ω → 100 µF + 0.1 µF → module `+5V` | USB 5 V is noisy and this is the ADC's analog supply. An RC filter (corner ≈ 160 Hz) is through-hole and works at audio frequencies, where a ferrite bead does nothing. The PCM1808 draws roughly 9 mA from 5 V, so it loses about 0.1 V (the chip accepts 4.5–5.5 V) |
| `+3V3` | Teensy 3.3 V pin → module `3.3` (both pins), bias divider, clamp diodes, `LED_OE` pull-up | Teensy can source 250 mA; this uses a few mA |
| `VBIAS` | `+3V3` → RB1 10k → node → RB2 10k → `GND`, CB 10 µF to `GND` | README front end, shared by L and R |
| `GND` | everything | One unbroken plane on the bottom layer |

**Ground to the 12 V supply.** The strip connectors' GND pins already join the board to the strip
ground. Add one screw terminal (`GND_PSU`) right beside the strip connectors for a direct wire to
the supply's 0 V. Both sit in parallel with the heavy strip return wires, so some strip return
current will flow through this corner of the board: keep the terminal and all strip connectors
together at the far end from the audio section, and use wide ground copper between them, so that
current never crosses under the audio parts.

### Audio input (shared)

| Net | Notes |
|---|---|
| `JACK_L`, `JACK_R` | From the 3-pin audio header `J_AUDIO` (pin order L, GND, R, so ground sits between the channels). R1 100 k to `GND` on each (README) |
| `IN_L`, `IN_R` | After the attenuator footprint: series resistor `JACK_x` → `IN_x` (fit 0 Ω), shunt `IN_x` → `GND` (leave empty). Feeds both the module (`LIN`/`RIN`) and the front end (C1) |

**Attenuator:** full scale is about 1.06 Vrms for the PCM1808 (3 Vpp) and 1.17 Vrms for the front
end, so one attenuator serves both. PC headphone output needs none. A DJ mixer's line output can
exceed 2 Vrms: fit 4.7 k / 4.7 k for −6 dB. That raises the source impedance the front end's
R3/C2 filter sees and moves its corner from 15.9 kHz to about 12.9 kHz; use 820 pF for C2 to put it
back (15.7 kHz).

### PCM1808 path (I2S1, the Teensy Audio library's default input)

| Net | Teensy pin | Module pin | Notes |
|---|---|---|---|
| `I2S_MCLK` | 23 | SCK | 11.29 MHz; the shortest trace of the four |
| `I2S_BCLK` | 21 | BCK | |
| `I2S_LRCLK` | 20 | LRC | |
| `I2S_DIN` | 8 | OUT | Pin 8 is on the Teensy's other edge; run it on the bottom layer under the Teensy |
| `GND` | – | FMY, MD1, MD0 | Hard-wired low = slave mode, I2S format. No other mode is useful here |

Pins 23, 21 and 20 sit next to the Teensy's 3.3 V and GND pins (right-hand edge, USB end), so the
module goes beside that corner with its top header facing the Teensy and LIN/RIN facing the audio header.

**Detecting the module in firmware** needs no hardware: enable the pull-down on pin 8 and read a few
I2S frames. All zeros means no module, so fall back to A0/A1.

### Analog front end path (README schematic, per channel)

| Net | Teensy pin | Notes |
|---|---|---|
| `FE_L`, `FE_R` | – | `IN_x` → C1 1 µF (electrolytic, + on this side) → node; R2 100 k from node to `VBIAS` |
| `AIN_L`, `AIN_R` | 14 (A0), 15 (A1) | node → R3 10 k → pin; C2 1 nF to `GND`; two BAT85 per channel, pin → `+3V3` and `GND` → pin |

This finally fits C2 and the clamps, both open items in the README.

**Changed 2026-09-20 to suit kit parts, making the board all through-hole:**

- **Clamps:** two BAT85 (DO-35) per channel instead of one SOT-23 BAT54S. BAT43, BAT42 or 1N5711
  also do. Power Schottkys (1N5817/1N5819) do not: their microamps of leakage through the ~115 kΩ
  bias network would move the ADC bias by up to a volt.
- **Coupling capacitors C1/C2:** 1 µF electrolytic instead of film, positive toward the biased
  side (1.65 V) and negative toward the input (0 V through R1). The corner is 1.6 Hz, so at the
  lowest band used (43 Hz) under 4% of the signal is across the capacitor and its non-linearity
  doesn't register. Its leakage and the diodes' shift the bias by millivolts; `ADC_Check` prints
  the DC level, so check it reads near 1.65 V on the first board.

### LED data

| Net | Teensy pin | Notes |
|---|---|---|
| `LED_D0`…`LED_D7` | 24–31 | Contiguous on the left-hand edge at the far end from USB and audio. OctoWS2811 on the 4.1 takes any pin list |
| `LED_OE` | 32 | All eight /OE pins. 10 k pull-up to `+3V3` (never to 5 V: Teensy 4.1 pins are not 5 V tolerant), so outputs stay off until firmware drives it low |
| `STRIP_D0`…`STRIP_D7` | – | Shifter output → 100 Ω series → connector pin; 100 k to `GND` at the connector so a disabled output doesn't float |
| strip outputs `J_S0`…`J_S7` | – | Two solder-wire pads each: `STRIP_Dn` and `GND`, with strain-relief holes, for a JST SM pigtail |

**JST SM pin assignment.** The 4-pin housings carry only DATA and GND from the board. Pick one
assignment, write it here, and use it on every pigtail:

| Position | Board-side pigtail | Strip side |
|---|---|---|
| 1 | empty (no contact fitted) | +12 V, if the strip's own pigtail has it |
| 2 | DATA | DI |
| 3 | empty | BI |
| 4 | GND | GND |

- **Leave the 12 V position without a contact on the board side.** If a strip's pigtail carries
  12 V in that housing, there is then nothing on the board side for it to reach. A 74AHCT125 output
  that meets 12 V is destroyed, and the Teensy pin behind it may go too.
- **WS2815 backup data (BI) of each strip's first LED:** tie it to GND at the strip (a solder
  bridge on the first pad), since the board doesn't send it.
- **Pigtail wire:** the 0.5 mm² solder-wire footprint is drilled 1.15 mm (the 0.9 mm in its name is
  the wire diameter), so both 22 AWG pigtails and the 20 AWG spool fit.

**Panel RCA jacks.** Wire them to `J_AUDIO` with a short twisted or shielded run, and join the two
jack grounds to the header's single GND pin. In a metal enclosure use insulated jacks, so audio
ground meets the chassis nowhere except through the board.

### Extras worth the copper

In the schematic: Serial1 header (pins 0/1), I2C header (18/19), a full breakout of both Teensy rows
(J13/J14, which replaced the small spare-GPIO header), test points on `VBIAS`, `+5V_A`, `GND`, and
four M3 mounting holes. Not added: a status LED (the Teensy's own
LED on pin 13 serves).

## Populate options

| Build | Fit | Leave empty |
|---|---|---|
| PCM1808 only | module headers, `+5V_A` filter (10 Ω and caps) | front-end passives |
| Front end only (no ADC module) | C1, R2, R3, C2, D1/D2, RB1, RB2, CB | module headers, `+5V_A` filter (10 Ω and caps) |
| Both (development) | everything | – |

R1 and the attenuator's series resistor are fitted in every build.

## Structure

- **Schematic sheets:** power, Teensy, audio (audio header, attenuator, module, front end), LED outputs.
- **Placement:** Teensy in the middle with its USB connector at a board edge. Audio (audio header, module,
  front end) at the USB end beside pins 14–23. Shifters, strip connectors and `GND_PSU` at the
  opposite end beside pins 24–32.
- **Board:** two layers, all through-hole, within 100 × 100 mm (JLCPCB's cheapest
  tier; BOM.md budgets $25 for bare boards).

## KiCad

Library names below exist in the KiCad 10.0 install on this PC (checked 2026-09-20).

### Net labels

Use these exact names as labels (global labels if the schematic is split into sheets):

```
+5V  +5V_A  +3V3  VBIAS  GND
JACK_L  JACK_R  IN_L  IN_R  FE_L  FE_R  AIN_L  AIN_R
I2S_MCLK  I2S_BCLK  I2S_LRCLK  I2S_DIN
LED_D0 … LED_D7   LED_OE   STRIP_D0 … STRIP_D7
```

`+5V`, `+3V3` and `GND` are power symbols from the `power` library. The Teensy symbol drives `+5V`
(VIN) and `+3V3` as power outputs, so the electrical rules check is satisfied for those. Put a
`PWR_FLAG` on `GND` and on `+5V_A` (it sits behind the 10 Ω filter resistor, so nothing drives it as
far as the check can tell).

### Project library

`Hardware/kicad/` holds a small project library, all of it generated (never hand-edit; change the
script and rerun):

| File | What | Written by |
|---|---|---|
| `LightCeiling.kicad_sym` | symbols `Teensy41_Socket` and `PCM1808_Module`, footprints pre-assigned | `gen_symbols.py` |
| `LightCeiling.pretty/Teensy41_Socket.kicad_mod` | two 1×24 socket rows 15.24 mm apart, USB end marked | `gen_symbols.py` |
| `LightCeiling.pretty/PCM1808_Module.kicad_mod` | the module's three sockets | `gen_pcm1808_footprint.py` |
| `LightCeiling/sym-lib-table`, `LightCeiling/fp-lib-table` | register both under the nickname `LightCeiling` via `${KIPRJMO**The KiCad project is `Hardware/kicad/LightCeiling/`** (created 2026-09-20). KiCad reads library
tables from the project's own folder, so the two tables live there and point one level up. After
they change, close and reopen the project; the symbols then appear under `LightCeiling` in the
symbol chooser.

t Libraries → Project tab).

- **Teensy pad numbers** run like a DIP: 1–24 down the left edge from the USB end (GND, 0, 1 … 12,
  3V3, 24 … 32), then 25–48 back up the right edge (33 … 41, GND, 13 … 23, 3V3, GND, VIN). The symbol
  shows the pins in the same physical order, named by Teensy pin number and main function
  (`23/A9/MCLK1`, `8/I2S_IN1`, `14/A0` …).
- **Only the outer rows exist in the footprint.** The Teensy's interior pads (Ethernet, USB host,
  VBAT, Program) have no holes, so header pins must not be soldered there.
- **Checked 2026-09-20:** KiCad 10.0.6 parses and plots all four items; the symbols' pin numbers
  match the footprints' pads (48/48 and 15/15). Not yet used in a schematic or run through the rules
  check.

### Schematic (first pass, generated 2026-09-20)

`Hardware/kicad/LightCeiling/LightCeiling.kicad_sch` was written by `Hardware/kicad/gen_schematic.py`
from the net tables above; `Hardware/LightCeiling_schematic.pdf` is a print of it. Footprints are
already assigned.

- **Drawn as wired circuits** (so they can be checked by eye): each audio channel from the jack
  header through the attenuator, coupling capacitor, bias resistor, low-pass and clamp to the ADC
  pin; the bias divider; the 5 V filter; each LED output from buffer through series resistor and
  pull-down to the strip pads; the `GND_PSU` terminal. Every drawn net still carries its name as a
  label, which is how it reaches the modules.
- **Joined by label only:** the Teensy, the PCM1808 module, the headers, test points and the
  shifters' enable pins. Those pins end in a short stub with a net label, a power symbol or a
  no-connect flag.

- **Checked with KiCad itself** (`gen_schematic.py --check`): the netlist KiCad exports matches the
  script's pin table on all 258 connected pins across 69 nets, and the electrical rules check reports
  nothing at any severity. That proves the file says what the script's table says; the table is
  still only as right as this plan.
- **The script overwrites the schematic.** Once the schematic has been edited in KiCad, stop running
  it. It refuses to run while the schematic editor has the file open. The two-symbol schematic that
  existed before is kept as `LightCeiling.before_generated.kicad_sch.bak`.

| Designators | What | README name |
|---|---|---|
| U1, U2 | Teensy 4.1 socket, PCM1808 module | |
| U3, U4 | 74AHCT125: U3 = outputs 0–3, U4 = outputs 4–7 | |
| J1 | audio header L / GND / R (to the panel RCA jacks) | |
| R1, R2 | 100 k jack to ground, L and R | R1 |
| R3, R4 / R5, R6 | attenuator series (0 Ω) / shunt (not fitted; 4.7 k for a mixer) | |
| C1, C2 | 1 µF 50 V electrolytic coupling, positive toward the biased side (R7–R10) | C1 (a film part in the README) |
| R7, R8 | 100 k to `VBIAS` | R2 |
| R9, R10 | 10 k into A0 / A1 | R3 |
| C3, C4 | 1 nF anti-alias (820 pF with the attenuator fitted) | C2 |
| D1–D4 | BAT85 clamps, through-hole: D1/D3 from the ADC pin up to `+3V3`, D2/D4 from `GND` up to the ADC pin (L/R) | D1/D2 |
| R11, R12, C5 | bias divider and its 10 µF | RB1, RB2, CB |
| R13, C6, C7 | 10 Ω, 100 µF, 100 nF: the `+5V_A` filter | |
| C8, C9, C10 | 100 nF at each shifter, 100 µF bulk on `+5V` | |
| R14–R21 | 100 Ω series, outputs 0–7 | |
| R22–R29 | 100 k pull-down, outputs 0–7 | |
| R30 | 10 k `LED_OE` pull-up to `+3V3` | |
| J2–J9 | strip outputs 0–7 (pad 1 DATA, pad 2 GND) | |
| J10 | `GND_PSU` screw terminal | |
| J11, J12 | I2C (3V3, GND, SDA 18, SCL 19), Serial1 (GND, RX 0, TX 1) | |
| J13, J14 | breakout: a 1×24 header beside each Teensy socket row, pin for pin (see below) | |
| TP1–TP3 | `VBIAS`, `+5V_A`, `GND`. `AIN_L`, `AIN_R` and `I2S_MCLK` are reachable on the breakout rows, and a test point would have put a long stub on the 11 MHz clock | |
| H1–H4 | M3 mounting holes (3.2 mm, no electrical connection) for standoffs; place at the board corners | |

Nets the schematic adds to the list above: `BUF_D0`…`BUF_D7` (shifter output, before the 100 Ω),
`I2C_SDA`, `I2C_SCL`, `SER_RX1`, `SER_TX1`, and `GPIO<n>` for every Teensy pin the board doesn't use
(2–7, 9–13, 16, 17, 22, 33–41). KiCad shows label nets with a leading `/` (`/I2S_MCLK`); that is only
its sheet-path prefix.

**Breakout headers (J13, J14).** Every Teensy pin, used or not, also goes to a 1×24 header footprint
beside its socket row, for retrofits and for probing. J13 pin *k* = Teensy pad *k* (left row: GND, 0 …
12, 3V3, 24 … 32); J14 pin *k* = pad 49 − *k* (right row: VIN, GND, 3V3, 23 … 13, GND, 41 … 33). Both
have pin 1 at the USB end, so on the board each header sits **5.08 mm** outside its socket row and
every joint is a straight 5.08 mm trace. (Not 2.54 mm: the Teensy's own board overhangs its pin
rows by 1.27 mm, so a header one pitch out would sit under its edge.) Leave them unpopulated until needed. Two cautions: the stubs on
`AIN_L`/`AIN_R` and `I2S_MCLK` are harmless at that length but don't hang wires off those pins, and
Teensy pins are 3.3 V only.

### Board (placed and routed, generated 2026-09-20)

`Hardware/kicad/LightCeiling/LightCeiling.kicad_pcb` is written by two scripts run with KiCad's own
Python: `gen_board.py` (placement, outline, ground plane, the hand-planned routes) and then
`route_board.py` (Freerouting for everything else). Parts, footprints, nets and the links to the
schematic symbols come from the netlist KiCad exports, so the board follows the schematic as it
stands. `Hardware/LightCeiling_board_routed_top.png` and `..._bottom.png` are renders.

- **Placement:** Teensy in the middle, USB at the top edge, a breakout row 5.08 mm outside each socket
  row. Right of it, beside pins 23-13: the PCM1808 module turned so its BCK..3V3 row faces the Teensy
  and LIN/RIN face down to the front end, with the 5 V filter in the strip to its right. Below the
  module: the two audio channels, signal running right (J1, at the board edge) to left (Teensy pins
  14/15). **The right channel is the upper block** and J1 is turned so its R pin is on top: Teensy
  pin 15 sits above pin 14 on the socket, so this order lets both ADC traces run down the gap beside
  the socket without crossing. Bias parts and J1 sit between the channels. Left of the Teensy: the
  two shifters with their decoupling, and below them `GND_PSU` on the left edge with its wire entry
  facing outward, so strip return current stays in the bottom-left, the far side from the audio
  parts. Along the bottom: the 16 LED resistors, then the eight strip pad pairs with their
  strain-relief holes at the edge. Mounting holes in the four corners.
- **Routed by hand in `gen_board.py`, locked:** the 48 breakout traces, and six nets where the path
  matters. `I2S_MCLK` and `I2S_BCLK` on top, about 10 mm each, down the gap between the breakout row
  and the module. `I2S_LRCLK` has to cross the bit clock, so it is 7 mm on the bottom, pad to pad.
  `I2S_DIN` is the planned bottom-layer trace under the Teensy to pin 8, threaded midway between the
  socket pads. `AIN_L` and `AIN_R` run down the same gap, clear of the I2S lines.
- **Autorouted by `route_board.py`** (Freerouting 2.4.1, which needs Java 25; neither is in the repo):
  two passes, because every bottom-layer trace cuts the ground plane. Pass 1 routes on the top layer
  only (the bottom is declared a power plane in the exported design); pass 2 allows both layers for
  what is left. Result: 323 track items, no vias, 1922 mm of track on top and 170 mm on the bottom
  (35 mm of that is the two planned I2S traces). Supply nets (`+5V`, `+5V_A`, `+3V3`, `VBIAS`) are
  then widened to 0.5 mm wherever that still clears: 52 segments widened, 31 left at 0.25 mm.
- **Checked with KiCad's design rules check, including schematic parity:** 0 unconnected, 0 errors,
  0 parity issues. Left: 9 silkscreen warnings (labels touching a neighbour's outline or a pad;
  cosmetic). Not checked: nobody has looked over the autorouted traces one by one. They are
  electrically correct and meander in places; the LED and header nets don't care.
- **The scripts overwrite the board.** Once it has been edited in KiCad, stop running them. Both
  refuse to run while the PCB editor has the file open. The autorouted tracks are left unlocked so
  they can be dragged and rerouted in KiCad; the hand-planned ones are locked.

**Fabrication files (exported 2026-09-20 from the board as saved at 15:38, after the silkscreen
graphic was added by hand in KiCad):** `Hardware/fab/LightCeiling_gerbers.zip` holds the seven
Gerber layers (top and bottom copper, mask and silkscreen, board outline; Protel extensions, X2
off, mask subtracted from silk) and the two Excellon drill files (plated and non-plated, mm). 258
plated holes of 0.7-1.3 mm and 20 non-plated (mounting and strain-relief). KiCad's design rules
check on that file: 0 unconnected, 0 errors, 0 parity issues. **The board file is now the source
of truth: do not run `gen_board.py` or `route_board.py` again.** Re-export after any change:
the zip does not update itself. From `Hardware/`, with KiCad's `kicad-cli`:

```
kicad-cli pcb export gerbers --layers "F.Cu,B.Cu,F.SilkS,B.SilkS,F.Mask,B.Mask,Edge.Cuts" --subtract-soldermask --no-x2 --check-zones -o fab/gerbers/ kicad/LightCeiling/LightCeiling.kicad_pcb
kicad-cli pcb export drill --format excellon --drill-origin absolute --excellon-units mm --excellon-separate-th --excellon-oval-format alternate -o fab/gerbers/ kicad/LightCeiling/LightCeiling.kicad_pcb
```

then zip everything in `fab/gerbers/` except the `.gbrjob` file.

**Before ordering:** open the board in KiCad and run Inspect -> Design Rules Checker yourself; print
it 1:1 and lay the PCM1808 module and the bought parts on it; then File -> Fabrication Outputs ->
Gerbers and Drill Files (JLCPCB's KiCad instructions list the layers).

### Symbols and footprints

| Part | Symbol | Footprint |
|---|---|---|
| Teensy 4.1 socket | `LightCeiling:Teensy41_Socket` | `LightCeiling:Teensy41_Socket` (fits two `PinSocket_1x24_P2.54mm_Vertical`) |
| PCM1808 module | `LightCeiling:PCM1808_Module` | `LightCeiling:PCM1808_Module` (fits two 1×6 and one 1×3 pin sockets) |
| Level shifters ×2 | `74xx:74AHCT125` (five units: four buffers and power) | `Package_DIP:DIP-14_W7.62mm_Socket` |
| Clamp diodes ×4 | `Diode:BAT85` | `Diode_THT:D_DO-35_SOD27_P7.62mm_Horizontal` (changed from one SOT-23 BAT54S per channel, so the board is all through-hole) |
| Resistors | `Device:R` | `Resistor_THT:R_Axial_DIN0207_L6.3mm_D2.5mm_P10.16mm_Horizontal` |
| C1, C2 1 µF ×2 | `Device:C_Polarized` | `Capacitor_THT:CP_Radial_D5.0mm_P2.00mm` (electrolytic; changed from a 5 mm-pitch film part) |
| Small ceramics | `Device:C` | `Capacitor_THT:C_Disc_D5.0mm_W2.5mm_P5.00mm` (TDK FG28, 5 mm pitch) |
| Electrolytics | `Device:C_Polarized` | `CP_Radial_D5.0mm_P2.00mm` (10 µF), `CP_Radial_D6.3mm_P2.50mm` (100 µF 25 V) |
| Strip outputs ×8 | `Connector_Generic:Conn_01x02` | `Connector_Wire:SolderWire-0.5sqmm_1x02_P4.6mm_D0.9mm_OD2.1mm_Relief` (22 AWG) or `SolderWire-0.75sqmm_1x02_P4.8mm_D1.25mm_OD2.3mm_Relief` (20 AWG) |
| Audio header | `Connector_Generic:Conn_01x03` | `Connector_PinHeader_2.54mm:PinHeader_1x03_P2.54mm_Vertical` |
| `GND_PSU` terminal | `Connector_Generic:Conn_01x02` (both pins `GND`) | `TerminalBlock_Phoenix:TerminalBlock_Phoenix_MKDS-1,5-2-5.08_1x02_P5.08mm_Horizontal` (Phoenix 1715721) |

### Board setup

- **Net classes:** `Default` 0.25 mm; `Power` (`+5V`, `+5V_A`, `+3V3`, `VBIAS`) 0.5 mm; `GND` is
  the bottom-layer zone, plus 2 mm or wider top-layer copper between the strip outputs and
  `GND_PSU`.
- **JLCPCB limits** are far below anything here: keep tracks ≥ 0.2 mm, clearances ≥ 0.2 mm, vias
  0.3 mm drill / 0.6 mm pad.
- **Ground zone:** fill the whole bottom layer with `GND` and route signals on top. `I2S_DIN` is the
  one planned bottom-layer trace; keep it short so the cut in the plane is small.
- **Unused shifter parts:** none. Two chips give exactly eight buffers. The third chip in the BOM
  is a spare.

## Open questions

- Ground loops: PC/mixer ground, USB ground and the 12 V supply ground all meet on this board. If hum
  appears, an inline audio isolation transformer is the fix; it stays off the board.
