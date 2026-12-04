# Building a LightCeiling

This guide covers building your own copy of the ceiling: what to buy and print, how the pieces go
together, and how to bring it up. It's written for the **default layout**: 10 × 2 m WS2815 strips,
30 LEDs/m, 30.5 cm apart, centred in a 12 × 12 ft (366 cm) room. That's what the firmware and
simulator ship with and what has actually been built. [Other sizes](#other-sizes) says what changes
for a different room.

| Guide | What it covers |
|---|---|
| This file | Parts, controller, firmware, first light, other sizes |
| [Hardware/STRIP_ASSEMBLY.md](Hardware/STRIP_ASSEMBLY.md) | Ceiling layout, conduit, channel and diffuser, strip wiring, wire sizing and fusing |
| [Hardware/clips/README.md](Hardware/clips/README.md) | The printed channel parts: spacer, EMT clip, connector, cable organizer |
| [Hardware/PCB_PLAN.md](Hardware/PCB_PLAN.md), [Hardware/PARTS_ORDER.md](Hardware/PARTS_ORDER.md) | The controller PCB |
| [Hardware/enclosure/README.md](Hardware/enclosure/README.md) | The printed controller box |
| [Hardware/diagrams/](Hardware/diagrams/README.md) | How the figures in these guides are made |
| [README.md](README.md) | Signal chain, firmware, serial protocol, PC tools, measured results |
| [BOM.md](BOM.md) | Prices, paid and retail |

## What you're building

- **The ceiling:** 600 addressable LEDs in ten diffused aluminium channels, hung from four 1/2" EMT
  conduits on printed clips.

![Ceiling layout, looking up](Hardware/diagrams/img/layout_top.svg)

- **The controller:** a Teensy 4.1 takes line-level stereo audio, runs the FFT and the effects, and
  drives the strips on five data outputs (two strips per output, about 258 frames/s).
- **Control (optional):** a Le Potato with an Akai MPK mini as a control panel, or the PC
  simulator acting as the controller. The ceiling runs on its own saved state without either.

## Parts

Prices and sources are in [BOM.md](BOM.md). Quantities for the default layout:

**LEDs and channel**

| Item | Qty | Notes |
|---|---:|---|
| WS2815 12 V strip, 30 LEDs/m, 5 m reels | 5 reels (or 4, see below) | Check the colour order when it arrives: the first build's strips were RGB, not GRB |
| Aluminium U channel with milky diffuser, 1 m | 20 | Muzata U1SW, 17 × 7 mm. The printed claws are fitted to it, so another channel needs the clips re-measured |
| End caps | 20 | Usually included with the channel |

Four reels give eight 2 m strips plus four 1 m offcuts. Splicing the offcuts in pairs makes the
last two strips ([strip prep](Hardware/STRIP_ASSEMBLY.md#preparing-the-strips)).

**Mounting**

![The printed parts](Hardware/diagrams/img/parts_lineup.png)

| Item | Qty | Notes |
|---|---:|---|
| 1/2" EMT conduit, 10 ft | 4 | |
| Conduit supports | ~16 | 1/2" EMT straps (default), drop-ceiling clips or suspension line |
| Printed spacer | 40 | PETG. One per conduit crossing |
| Printed EMT clip | 40 | PETG. Bolts onto a spacer |
| Printed connector | 10 | One per channel joint |
| Printed cable organizer | ~15 (Option B) or ~45 (Option A) | One every 20–30 cm of wire along a channel |
| #8 × 1/2" pan-head screws | 40 | EMT clip to spacer |
| Zip ties | ~40 | Bundle to conduit 1 |

**Power and wiring:** see [wire sizing](Hardware/STRIP_ASSEMBLY.md#wire-sizing) for the reasons.

| Item | Option B (per pair, recommended) | Option A (per strip) |
|---|---|---|
| 12 V 200 W supply (LRS-200-12 class) | 1 | 1 |
| Blade-fuse block with GND bus | 6-way, 5 A fuses | 10-way, 3 A fuses |
| Feed wire | ~13 m of 18 AWG 2-conductor | ~27 m of 20 AWG 2-conductor |
| Data wire (DATA + GND) | ~13 m, 22–20 AWG | ~13 m, 22–20 AWG |
| Jumpers between strips | 5 × 1 m (all four conductors) | 5 × 2.5 m (data, backup, GND) |
| Supply to fuse block | < 1 m of 14 AWG | < 1 m of 14 AWG |
| 4-pin JST SM pigtail pairs | as needed for strip ends | as needed |

**Controller:** see [The controller](#the-controller).

## Wiring option: B or A

Each output drives two strips. They can be wired two ways
([details](Hardware/STRIP_ASSEMBLY.md#wiring)):

- **Option B, one feed per pair (recommended):** the 1st strip runs south → north, and the 2nd runs
  back north → south from a short jumper that carries power too. It needs half the feeds and a
  third of the organizers. A pair loads its feed less than a 5 m reel that's normally powered from
  one end ([why](Hardware/STRIP_ASSEMBLY.md#option-b-one-feed-per-pair-recommended)). It needs one
  line changed in the firmware, and it hasn't been built on a ceiling yet: a quick
  [bench test](Hardware/STRIP_ASSEMBLY.md#bench-test-for-option-b) on one pair is worth doing.
- **Option A, one feed per strip:** every strip runs south → north. The 2nd strip of each pair gets
  its data from a long return jumper and has its own power feed. This is how the first ceiling is
  wired, and the firmware ships set up for it.

## The controller

The controller is a Teensy 4.1, an audio input stage, and 3.3 → 5 V level shifters for the strip
data. There are two ways to build it:

- **Controller PCB:** schematic and routed board in `Hardware/kicad/`, Gerbers in `Hardware/fab/`,
  parts in [PARTS_ORDER.md](Hardware/PARTS_ORDER.md). It plugs the Teensy, the level shifters and
  an optional PCM1808 module into sockets, and has 8 strip outputs with 100 Ω series resistors.
  **Status:** boards received 2026-10-12, not yet assembled. To populate one, print
  [LightCeiling_PCB_Assembly.pdf](Hardware/assembly/LightCeiling_PCB_Assembly.pdf): step-by-step,
  with what to fit for the front-end, PCM1808 and DJ-mixer options. It is generated from the
  board file by `Hardware/assembly/assembly_guide.py` (run with KiCad's Python).
- **Hand-wired (how the first ceiling runs):** protoboard with:
  - The [analog front end](README.md#front-end-per-channel-l--pin-14--a0-r--pin-15--a1) on pins
    14/15.
  - Two 74AHCT125 buffers on pins 26, 27, 25, 24 and 28, with their enable pins tied low (the
    firmware also drives pin 32 low for the PCB's enable).
  - A ~100 Ω series resistor on every data output, at the driving end.

Either way:

- **Power:** the controller runs from the Teensy's USB. Only **ground** is shared with the 12 V
  supply: one wire from supply V− to the controller ground (`GND_PSU`, J10 on the PCB).
- **Audio input:** line level, ≲ 1 Vrms. Fit the BAT54S clamp diodes (D1/D2): the first build
  doesn't have them yet, and nothing else protects the ADC pins.
- **Enclosure:** [Hardware/enclosure/](Hardware/enclosure/README.md) holds the PCB, a Le Potato
  and four RCA jacks.

## Firmware

Toolchain setup and flashing are in the README
([Toolchain setup](README.md#toolchain-setup-reproducing-on-a-fresh-windows-pc),
[Build and flash](README.md#build-and-flash)). In short, from the repo root:

```bash
arduino-cli compile --upload --library effects Visualizer
```

The **Visualizer** sketch is the ceiling firmware: audio analysis, effects and LED output in one.
**LED_Test** is the bring-up sketch for checking strips and wiring.

Things to check in `Visualizer/Visualizer.ino` before flashing your build:

| Setting | Default | Change it if |
|---|---|---|
| `LED_PINS` | `{26, 27, 25, 24, 28}`, outputs right to left looking up | Your outputs go to different pins or positions |
| `WS2811_RGB` in the `OctoWS2811` setup | RGB | Your strips are GRB (LED_Test mode 0 shows red, green, blue in order when it's right) |
| `g.serpentine` in `ceilingGrid()` | `false` (Option A) | You wired Option B: set `true`, and `"serpentine": true` in `sim/layouts/default.json` |
| `POWER_LIMIT_W` | 230 W | Set for the installed supply. The 600 LEDs are estimated at 180 W at full white |

## First light

1. **Bench:** flash `LED_Test` and check every strip before it goes up
   ([strip prep](Hardware/STRIP_ASSEMBLY.md#preparing-the-strips)).
2. **Installed, fuses in, LED_Test:**
   - **Mode 5 (zones):** each output lights one colour (red, green, blue, yellow, magenta in
     `LED_PINS` order). The first strip of each output is bright, the second dim, and the first
     three LEDs are white where the data enters.
   - **Mode 1 (comet):** runs the whole chain in order.
3. **Flash the Visualizer** and pick the **Wiring test** effect: from the simulator (`--teensy`),
   the panel, or over serial with `effect Wiring test`. The comet follows LED order, coloured by
   output; every strip starts green and ends red.
   - **Option A:** it runs up the rightmost strip from the south end, then up each strip in turn
     moving left.
   - **Option B:** it runs up the rightmost strip, down the next, up the next, and so on.

   If the order or direction is wrong, fix `LED_PINS` or the layout flags, not the wiring.
4. **Audio:** set the input level with `ADC_Check` (`arduino-cli compile --upload ADC_Check`): play
   music and raise the source level until loud passages approach its `CLIPPING` flag. Then
   reflash the Visualizer, send `c` once in true silence to calibrate the noise floor, and `save`
   once you like the settings.
5. **Power check:** with full white for a few seconds (LED_Test mode 4, `+` up to 255), measure
   12 V at the far end of the farthest strip and the supply's current. Note both. The 0.3 W per
   LED figure is still unverified on a real ceiling.

## Control

- **Simulator as controller:** `python sim/simulator.py --teensy` drives the ceiling from a PC:
  effects, parameters, palettes and saving to the Teensy. See
  [Driving the ceiling](README.md#driving-the-ceiling-from-the-simulator---teensy).
- **Control panel:** Le Potato plus MPK mini, in [Control/PANEL_PLAN.md](Control/PANEL_PLAN.md).
- **No controller:** the Teensy boots into whatever was last saved.

## Other sizes

Everything above assumes the default layout. For a different room, work it out in the simulator
first: copy `sim/layouts/default.json`, edit it, and run the simulator with it. It shows the look,
the frame rate and the power. Then change these together:

| What | Rule of thumb | Where |
|---|---|---|
| Strip count, length, spacing, room size | Strips centred in the room | `STRIPS`, `LEDS_PER_STRIP`, `STRIP_SPACING_CM`, `ROOM_CM` in `Visualizer.ino`, and the layout JSON. They must match |
| Outputs | Every output must carry the same number of LEDs (OctoWS2811). About 120 LEDs per output keeps ~258 frames/s; 240 halves it | `LED_PINS`, `outputs` in the layout JSON. The PCB has 8 outputs |
| Power | 0.75 A per metre at full white (30 LEDs/m, 0.3 W each). Supply about 10–20% over the total | `POWER_LIMIT_W` about 20% under the supply rating |
| Feed wire | Keep the feed drop under ~0.5 V. Loop drop = 2 × length × current × resistance per metre | [Wire sizing](Hardware/STRIP_ASSEMBLY.md#wire-sizing) |
| Conduits | One every 50 cm along the strips, the end ones 25 cm in, so every 1 m channel piece sits on two | Strip length / 0.5 m conduits |
| Channel and diffuser | Whole-metre strips use whole 1 m channel pieces with a connector at each joint. Diffuser: ½, then whole metres, then ½, so no diffuser joint sits on a channel joint | |

The firmware layout and the simulator's layout must match exactly: the effects draw in room
coordinates, and the Wiring test is how you confirm them on the real ceiling.
