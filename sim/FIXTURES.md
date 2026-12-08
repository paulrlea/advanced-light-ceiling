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

The preview runs the same room engine as the panel, fed by the simulator's kicks and the
ceiling palette. Pick a look (Chill, Groove, Party, Hype), or tick Auto, Rainbow, Strobe or
Blackout, and move the brightness slider (the mod wheel on the MPK). It never opens hardware.

## Place and aim

- Drag a fixture symbol, or select it and edit X/Y in centimeters. Circles are PARs;
  squares are scanners. The room dimensions come from the simulator's Layout controls.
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
file.

## What the picture means

Beam centerlines intersect a simple rectangular room's floor, walls or ceiling.
For upward rays the ceiling is assumed to be 300 cm, or the mounting height if higher.
Cones, glows and footprints illustrate direction, width, color and relative dimmer
level; they are not photometric predictions. Wall footprints are drawn schematically
in plan view. They do not model haze, reflections, occlusion, measured scanner optics
or projected gobos. Color wheels use the DMX engine's supported whole-color slots.
Adjust beam/pan/tilt spans to approximate the actual installation before judging coverage.

The map updates at up to 30 Hz. Pixel copying/drawing is skipped when its tab is hidden.
In Hype the scanners step on each kick; in Chill and Groove they sweep, in Party they circle.

## Validation

```sh
python sim/fixtures_check.py
python -m unittest discover -s Control/dmx -p "test_*.py"
python Control/dmx/integration_check.py
```

Checks cover placement dragging and saving, ray intersections, decoding through the fixture
profiles, motion, blackout, the laser only lighting in Party and Hype, and the PARs staying lit with
no music. The integration check drives the panel and room from the live simulator. Test
screenshots are written under `sim/build/`.
