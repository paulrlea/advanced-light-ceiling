# PAR and scanner room preview

The simulator now has two tabs: **LED ceiling** and **Room fixtures**. The fixture
map is a top-down placement tool showing four PAR washes and two scanner beams over
the existing ceiling layout. It does not open a USB-DMX device or change hardware
calibration. No additional Python packages are required beyond the simulator's Qt/numpy
dependencies.

## Start

From the repository root:

```sh
python sim/simulator.py --fixtures
```

On this Windows checkout:

```powershell
.venv-windows/Scripts/python.exe sim/simulator.py --fixtures
```

The local preview uses the same DMX engine as the panel and follows the simulator's
audio cues and brightness. Each PAR follows the rendered ceiling colors closest to
its map position, while scanners follow the palette. Both scanners start enabled in this **local
simulation**, independently of their disabled-by-default live patch. Choose Ambient,
Groove, Chase or Build, then Hold/Sweep/Circle/Kick step. Sweep and Circle use seconds
per movement cycle; Kick step instead exposes a **% / kick** control (default 5%). Blackout
affects the simulated fixtures. The ceiling still uses its existing controls.

## Place and aim

- Drag a fixture symbol, or select it and edit X/Y in centimeters. Circles are PARs;
  squares are scanners. The room dimensions come from the simulator's Layout controls.
  Moving a PAR also moves its ceiling color sampling point: the four nearest LEDs
  contribute distance-weighted RGB, with a short 80 ms blend. This works in local
  mode and when the panel supplies preview frames. A uniform Solid effect naturally
  gives matching colors; try Rainbow flow or another spatial effect to see variation.
- Set mounting Height above the floor, Yaw, downward Pitch and Beam width. Yaw 0 points
  toward the bottom of the map (+Y), 90 toward the right (+X). Positive pitch aims down.
- For scanners, Pan span and Tilt span map normalized DMX movement to approximate
  optical angles. A DMX value near the midpoint corresponds to the saved yaw/pitch.
  The engine's movement limits/inversion still apply before this optical mapping.
- Toggle the ceiling overlay or three-second sweep trails to inspect coverage.
- Save placement to reuse the map. The default file is
  `~/.lightceiling/fixture-map.json`. Load and Save as support other maps;
  `--fixture-map PATH` selects one on launch.

Placements are keyed by fixture type and DMX starting address. Changing a fixture's
name preserves placement; changing its address creates a new placement entry. Positions
are kept in centimeters and clamped to the current room when the room shrinks. Saving
placement does not modify the hardware DMX patch, scanner limits or the ceiling layout
file. To use these sampling positions on the Potato, import the saved map in the
panel's Fixture setup and apply it; the updated Teensy firmware is required.

## Follow the panel's actual preview frames

Run these in separate terminals:

```sh
python sim/simulator.py --fixtures --control-port 5051
python Control/panel/main.py --link sim --dmx preview
```

Open the panel's Room screen (F9), configure the fixtures, and Enable output. The map
automatically switches to **Panel DMX frames**. The panel sends its patch and actual
512-byte preview frames about ten times a second over the existing simulator link.
Scene recalls, brightness, blackout, addresses and scanner enable/limits therefore
match the panel, rather than a separate local scene. Scanner beams remain dark until
the scanners are enabled in the panel's preview patch.

While following the panel, local scene controls are disabled; placement and aiming
remain editable. If panel frames stop for a second, beams turn dark and the status
reports stale data. **Use local preview** explicitly returns control to the simulator;
check **Follow panel preview when connected** to accept panel frames again.

This bridge exists only on SimLink with the panel's preview backend. It never sends
preview-map commands to a Teensy or opens OLA. Existing real-ceiling controls remain
separate: leave Drive the Teensy unchecked for a completely hardware-free session.

## What the picture means

Beam centerlines intersect a simple rectangular room's floor, walls or ceiling.
For upward rays the ceiling is assumed to be 300 cm, or the mounting height if higher.
Cones, glows and footprints illustrate direction, width, color and relative dimmer
level; they are not photometric predictions. Wall footprints are drawn schematically
in plan view. They do not model haze, reflections, occlusion, measured scanner optics
or projected gobos. Color wheels use the DMX engine's supported whole-color slots.
Adjust beam/pan/tilt spans to approximate the actual installation before judging coverage.

The map updates at up to 30 Hz. Pixel copying/drawing is skipped when its tab is hidden.
Kick step advances scanner pan a little on each detected kick, holds between kicks,
and reverses at each edge. The two scanners move in opposite directions; tilt is held.
The percentage is relative to the selected scene's movement width. Existing motion
rate limits smooth each step. Stale/reconnected cues and blackout do not replay missed
kicks. Sweep and Circle remain timed in seconds; PAR pulses/chases use detected kicks.

## Validation

```sh
python sim/fixtures_check.py
python -m unittest discover -s Control/dmx -p test_dmx.py
python Control/dmx/integration_check.py
```

Checks cover placement dragging/persistence, ray intersections, DMX coarse/fine decoding,
motion, blackout, panel-frame validation, stale data, local override, and bounded preview
queueing. The integration check uses the actual simulator control socket to confirm
that panel blackout reaches the map. Test screenshots are written under `sim/build/`.
