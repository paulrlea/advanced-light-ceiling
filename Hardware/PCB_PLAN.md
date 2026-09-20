# LightCeiling controller PCB: plan

Carrier board for the Teensy 4.1, the PCM1808 ADC module, the strip data level shifters and the
analog front end. The schematic exists (generated, checked by KiCad's netlist and rules check); the
board layout has not been started. Last updated 2026-09-20.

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
| `FE_L`, `FE_R` | – | `IN_x` → C1 1 µF film → node; R2 100 k from node to `VBIAS` |
| `AIN_L`, `AIN_R` | 14 (A0), 15 (A1) | node → R3 10 k → pin; C2 1 nF to `GND`; D1/D2 BAT54S to `+3V3`/`GND` |

This finally fits C2 and the clamps, both open items in the README. BAT54S is SOT-23, the only
surface-mount part; two BAT85 per channel is the through-hole alternative.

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
- **Pigtail wire:** JST SM pigtails are usually 22 AWG, which fits the 0.5 mm² footprint (0.9 mm
  hole). The 20 AWG spool in the BOM needs the 0.75 mm² footprint (1.25 mm hole).

**Panel RCA jacks.** Wire them to `J_AUDIO` with a short twisted or shielded run, and join the two
jack grounds to the header's single GND pin. In a metal enclosure use insulated jacks, so audio
ground meets the chassis nowhere except through the board.

### Extras worth the copper

In the schematic: Serial1 header (pins 0/1), I2C header (18/19), a full breakout of both Teensy rows
(J13/J14, which replaced the small spare-GPIO header), test points on `VBIAS`, `AIN_L`, `AIN_R`,
`I2S_MCLK`, `+5V_A`, `GND`, and four M3 mounting holes. Not added: a status LED (the Teensy's own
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
- **Board:** two layers, all through-hole except the BAT54S, within 100 × 100 mm (JLCPCB's cheapest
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
  script's pin table on all 259 connected pins across 69 nets, and the electrical rules check reports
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
| C1, C2 | 1 µF film coupling | C1 |
| R7, R8 | 100 k to `VBIAS` | R2 |
| R9, R10 | 10 k into A0 / A1 | R3 |
| C3, C4 | 1 nF anti-alias (820 pF with the attenuator fitted) | C2 |
| D1, D2 | BAT54S clamps: pin 1 `GND`, pin 2 `+3V3`, pin 3 the ADC pin | D1/D2 |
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
| TP1–TP6 | `VBIAS`, `AIN_L`, `AIN_R`, `I2S_MCLK`, `+5V_A`, `GND` | |
| H1–H4 | M3 mounting holes (3.2 mm, no electrical connection) for standoffs; place at the board corners | |

Nets the schematic adds to the list above: `BUF_D0`…`BUF_D7` (shifter output, before the 100 Ω),
`I2C_SDA`, `I2C_SCL`, `SER_RX1`, `SER_TX1`, and `GPIO<n>` for every Teensy pin the board doesn't use
(2–7, 9–13, 16, 17, 22, 33–41). KiCad shows label nets with a leading `/` (`/I2S_MCLK`); that is only
its sheet-path prefix.

**Breakout headers (J13, J14).** Every Teensy pin, used or not, also goes to a 1×24 header footprint
beside its socket row, for retrofits and for probing. J13 pin *k* = Teensy pad *k* (left row: GND, 0 …
12, 3V3, 24 … 32); J14 pin *k* = pad 49 − *k* (right row: VIN, GND, 3V3, 23 … 13, GND, 41 … 33). Both
have pin 1 at the USB end, so on the board each header sits 2.54 mm outside its socket row and every
joint is a 2.54 mm straight trace. Leave them unpopulated until needed. Two cautions: the stubs on
`AIN_L`/`AIN_R` and `I2S_MCLK` are harmless at that length but don't hang wires off those pins, and
Teensy pins are 3.3 V only.

### Symbols and footprints

| Part | Symbol | Footprint |
|---|---|---|
| Teensy 4.1 socket | `LightCeiling:Teensy41_Socket` | `LightCeiling:Teensy41_Socket` (fits two `PinSocket_1x24_P2.54mm_Vertical`) |
| PCM1808 module | `LightCeiling:PCM1808_Module` | `LightCeiling:PCM1808_Module` (fits two 1×6 and one 1×3 pin sockets) |
| Level shifters ×2 | `74xx:74AHCT125` (five units: four buffers and power) | `Package_DIP:DIP-14_W7.62mm_Socket` |
| Clamp diodes ×2 | `Diode:BAT54S` | `Package_TO_SOT_SMD:SOT-23` (through-hole alternative: four `Diode:BAT85`) |
| Resistors | `Device:R` | `Resistor_THT:R_Axial_DIN0207_L6.3mm_D2.5mm_P10.16mm_Horizontal` |
| C1 1 µF film ×2 | `Device:C` | `Capacitor_THT:C_Rect_…` chosen to match the lead pitch of the capacitors on hand (usually 5 mm) |
| Small ceramics | `Device:C` | `Capacitor_THT:C_Disc_…` with 2.5 or 5 mm pitch |
| Electrolytics | `Device:C_Polarized` | `Capacitor_THT:CP_Radial_…` matched to the part |
| Strip outputs ×8 | `Connector_Generic:Conn_01x02` | `Connector_Wire:SolderWire-0.5sqmm_1x02_P4.6mm_D0.9mm_OD2.1mm_Relief` (22 AWG) or `SolderWire-0.75sqmm_1x02_P4.8mm_D1.25mm_OD2.3mm_Relief` (20 AWG) |
| Audio header | `Connector_Generic:Conn_01x03` | `Connector_PinHeader_2.54mm:PinHeader_1x03_P2.54mm_Vertical` |
| `GND_PSU` terminal | `Connector_Generic:Conn_01x02` (both pins `GND`) | `TerminalBlock_Phoenix:TerminalBlock_Phoenix_MKDS-1,5-2_1x02_P5.00mm_Horizontal` |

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
