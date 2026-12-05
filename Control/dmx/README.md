# Room lighting

Four configurable seven-channel RGB PARs and two nine-channel Roboscan 518 Mode 3
scanners, integrated with the existing panel. DMX is **off by default**. No hardware
is flashed or configured by launching a preview.

## Try it on the PC

From the repository root, run these in separate terminals (use the project's Python
environment; on Windows it is `.venv-windows/Scripts/python.exe`):

```sh
python sim/simulator.py --source synthetic --control-port 5051
python Control/panel/main.py --link sim --no-midi --dmx preview
```

Open **Room lighting / fixture setup**, or press **F9**. Select Groove and recall it. The numerical output preview shows the proposed DMX values;
the preview backend never opens OLA or a USB-DMX device. The simulator provides
the same cue protocol as the updated Teensy firmware.

With Follow ceiling enabled, each colour fixture (up to 12, in patch order) uses the rendered
colors of the four nearest ceiling LEDs, weighted by distance, with an 80 ms color
blend. Dark local areas fade that fixture's colour to black; master brightness is applied
once. Uniform effects still produce matching PAR colors. Scanners retain their
palette-to-color-wheel mapping, and fixed-color mode remains available.

For a visual placement/beam preview, add `--fixtures` to the simulator command or
open its **Room fixtures** tab. The panel's preview frames automatically drive the map
over SimLink. See [fixture map usage](../../sim/FIXTURES.md) for dragging fixtures,
saving positions, aiming beams and switching between local and panel preview.

For static preview without a simulator:

```sh
python Control/panel/main.py --no-midi --dmx preview
```

Uncheck Follow ceiling and choose a color. Follow ceiling requires fresh cues
and goes dark without them. Room blackout also sets ceiling brightness to zero.
Restore room restores its previous brightness. Live output starts automatically
when the configured adapter connects.

## Fixture setup (patch v2)

The default patch:

| Fixture | Starting address | Channels |
| --- | ---: | --- |
| PAR 1 | 1 | 1-7 |
| PAR 2 | 8 | 8-14 |
| PAR 3 | 15 | 15-21 |
| PAR 4 | 22 | 22-28 |
| Scanner left | 101 | 101-109 |
| Scanner right | 110 | 110-118 |

Every fixture can sit at any start address from 1 to 512, in any order. The whole
512-channel universe is sent on every frame; there is no verification gate, so a
fixture is live as soon as it is enabled and the adapter connects.

Profiles (`profiles.py`): RGB PAR (7 ch), RGB (3), Dimmer + RGB (4), RGBW (4),
Dimmer + RGBW (5), Roboscan 518 Mode 3 (9) and KeoBin laser (16). Dimmer profiles get
full-scale colour with the level on the dimmer; RGBW profiles move the common white
part of the colour onto W. Any number of colour fixtures follow the ceiling and the
kick chase.

Fixture setup shows a 512-slot map of the patch (overlaps in red). **Add fixture**
puts the chosen profile at the first free address; from the MPK, B3 adds another of
the selected fixture's type and B4 removes it. Edit name, address, enable state and
trim with K1-K3, then **Apply setup** (B2) to save and restart output with the current
room settings. Overlaps are refused with both fixtures named, shown in the room
header rather than in a dialog. Version 1 patch files are migrated on load (the old
`verified` flag is dropped).

**Row sampling.** A colour fixture with **Sample whole row** on averages one point per strip
across the ceiling at its Sample Y (X is ignored), up to 12 points in total. The default patch
puts all four PARs on the row where Kick rush bars land (y = 85 cm, the end the bars run
towards), so the PARs flash together as each bar arrives. Colour follows with an instant rise
and an 80 ms fade.

For Teensy output, Sample X/Y specify each PAR's ceiling sampling point in room
centimeters (defaults match the four corners of the 366 cm demo room). Set these
directly, or save your simulator fixture map and use **Import PAR sampling positions
from fixture map**, then Apply setup. Import matches PARs by DMX address. Simulator
preview always uses the current map positions, including unsaved dragging. Updating
real hardware to spatial sampling requires the updated Teensy firmware; older firmware
falls back to the shared palette color, shown in the Room status.

Scanners are disabled initially. Confirm their Mode 3 configuration and actual
control/dimmer endpoints, then set pan/tilt limits and inversion. Values are normalized
to 0-1 and encoded as coarse/fine pairs. The default envelope is deliberately small.
The neutral control channel is restricted to 0-10; reset, lamp, standalone and hardware
strobe ranges cannot be generated through this profile. Gobos/effects stay open.
Lamp operation requires an appropriate external controller for now.

Original Martin polarity requires a pin-2/pin-3 reversing cable at the boundary to
standard-DMX PARs; verify whether your scanners have been modified. Terminate the
chain. See the [Martin manual and correction downloads](https://www.martin.com/en-US/products/roboscan-pro-518).

The patch and saved room scenes live in `~/.lightceiling/dmx.json`, outside the repo.
Use `--dmx-config PATH` for a different file. Universe (default 1) and refresh rate
(default 30 Hz, allowed 10-40) are configurable in that JSON. Close the panel before
editing it manually. Scene recall applies saved ceiling effect/parameters and globals,
excluding strobe, as well as fixture controls. Built-in scene buttons only change DMX
behaviors, leaving the selected ceiling effect alone. Build is a preset, not automatic
build detection. Saved scenes currently recall immediately, without scene crossfades.

## MIDI

See [Akai DMX pages and Manual Aim](../DMX_CONTROLLER.md) for the current controls.
The Windows launcher enables DMX preview. F8 or B7+B8 switches Ceiling/DMX;
B7/B8 separately changes pages. K1 remains master brightness on every DMX page.
Manual Aim uses the MK IV pitch wheel for pan speed and modulation wheel for tilt.
A5/A6 are blackout and restore.

### Kick-stepped scanners

Select **Kick step** under Movement and set Movement size above zero. Each detected
kick advances scanner pan by **Step per kick** (default 5%, adjustable 1-25%) of that
selected movement width. The two scanners step in opposite directions and reverse
at the edges; tilt stays at its current position. Existing physical limits, inversion
and movement rate limiting still apply. The short transition finishes smoothly and
then holds until the next kick. Seconds per cycle does not apply to this mode.

Kick steps use the same detected-kick counter as the ceiling, including with a fixed
fixture color. Stale cues, blackout and disabled fixtures stop stepping; startup,
reconnects and switching into this mode do not replay previous kicks. Closely spaced
kicks may blend into continuous movement because speed limits remain in effect.

## Linux / Le Potato live output

First commission the USB adapter in OLA. Its FT232R identity does not guarantee
compatibility; physical adapter operation remains untested by this implementation.
OLA supports Open DMX-style interfaces through its
[FTDI plugin](https://docs.openlighting.org/ola/conf/ola-ftdidmx.conf.html).

On Debian Bookworm the relevant packages are `ola` and `ola-python`:

```sh
sudo apt update
sudo apt install ola ola-python
python3 -c "from ola.ClientWrapper import ClientWrapper; print('OLA Python available')"
```

Use the same interpreter as the panel for the import check. An isolated virtual
environment may not see Debian's OLA module; use a compatible system-Python environment
with system site packages. Do not replace the working panel environment blindly.
Package reference: [Debian ola-python](https://packages.debian.org/bookworm/ola-python).

Run/configure `olad` according to your distribution. In OLA's local web interface
(normally `http://localhost:9090`), enable the FTDI plugin and patch its actual USB
output port to universe 1. Avoid another plugin/process claiming the same adapter.
OLA's daemon account needs USB access. Test one PAR before adding the rest.
See [Using OLA](https://www.openlighting.org/ola/getting-started/using-ola/).

After the updated Teensy sketch is installed and fixture values verified:

```sh
python Control/panel/main.py --link teensy --fullscreen --dmx ola
```

This implementation does not flash the Teensy, modify the SD image, install OLA or
change kiosk services automatically. For the existing `panel-kiosk.sh` launcher,
append `--dmx ola` to its configured `PANEL_ARGS` after successful commissioning.
For other service/image launchers, append the flag to their existing command while
preserving all current options. Do not run two panel instances against the Teensy.

An OLA acknowledgement confirms acceptance by the daemon, **not** that a physical
fixture received a frame. The current backend does not detect USB-port disappearance
behind an otherwise healthy daemon. On USB reconnect, disarm and recheck the OLA patch
before enabling. A daemon error/timeout stops or disarms output; Apply setup restarts
the worker dark. A stuck UI disarms the worker after one second while Python remains
schedulable. Process/power failure can leave fixtures holding their last state; test
physical DMX-loss behavior. The worker's final dark frame is best effort.

## Synchronization contract

Only the existing panel link owns the serial port. Its optional `dmx` polling command
returns a bounded ASCII line, identically implemented in firmware and simulator:

```text
# dmx 1 SESSION MS AUDIO_SEQUENCE BASS_HIT_COUNT HIT_AGE_S BASS R G B EFFECT PALETTE BRIGHTNESS
```

Version 2 keeps those fields and appends twelve floats: RGB for PARs 1-4 in patch
order. The first field becomes `# dmx 2`. The panel accepts both versions. On the
Teensy, `dmx X1 Y1 X2 Y2 X3 Y3 X4 Y4` requests these samples; bare `dmx` retains the
legacy version-1 reply. The simulator emits version 2 using its fixture-map positions.

The original RGB field is a representative midpoint of the actual blended palette,
in linear light. Version-2 PAR samples come from rendered LED colors before master
brightness. Audio counters increment in
`Show::pushAudio`, preserving hits between polls. Duplicates, old device times and
malformed/non-finite packets are rejected; session changes establish a baseline without
replaying old hits. Counters allow a chase to skip directly to the current step after
dropped polls. No new audio frames for 0.75 seconds makes cues stale. Following fixtures
go dark and stop reactive actions until fresh data arrives. Static fixed-color looks
do not require audio. The original BND1 diagnostic format is unchanged.

The worker produces frames independently of GUI redraws. It does not run a second
audio analyzer. Movement is mirrored, bounded and rate-limited. Sweep and Circle use
seconds per cycle; Kick step advances from detected kicks. Shared beat-phase movement,
hardware strobes, gobo selection, lamp
commands, scene crossfades and fog are later extensions, not implemented controls.

## Checks

```sh
python -m unittest discover -s Control/dmx -p test_dmx.py
python Control/dmx/integration_check.py
python Control/panel/panel_check.py
python Control/panel/keys_check.py
python Control/panel/simlink_check.py
python Control/panel/state_check.py
python Control/panel/reconnect_check.py
```

The integration check launches an offscreen simulator and preview panel, exercises
cue-driven pulses and blackout, saves setup into a temporary directory, and writes
`sim/build/dmx-room.png`. It requires localhost sockets and the simulator C++ compiler.
Tests cover OLA framing/shutdown through a fake daemon API; a real Linux OLA/USB bench
test and sustained six-fixture run remain required. Compile the Teensy sketch without
uploading before deploying firmware changes.


### KeoBin 16-channel laser
In Fixture setup choose **Add KeoBin laser**, then **Apply setup and save**.
The first free address starting at 201 is selected. Set the projector to its matching 16-channel DMX mode/address.
The Laser tab controls intensity, stored pattern group/number, size, position,
rotation, built-in effect and speed. These values are included in saved scenes.
Room Kick step also advances laser horizontal position within Movement size.
Sweep/Circle currently remain scanner-only. Built-in effects may override position.
Channel 1 is zero on blackout; startup/disarm and stale following cues go dark.
Channels 3, 9, 11, 12, 15, 16 stay at zero. Position/rotation controls stay in
manual 0–127 ranges. Fixed color values 5/15/25/35/45/55/65 are configurable
assumptions, not confirmed boundaries from DMX_5country.pdf. Verify before live use.
The map accepts laser frames and displays an approximate colored beam only;
exact wall patterns and custom-text uploading are not implemented.
DMX blackout is not a physical laser interlock. Check physical aiming before a show.

### Potato fixture interface
The Room lighting page is drawn with the ceiling page's own pads, knobs and captions
(`ui.paint_pad` / `ui.paint_knob`), so both pages read the same way. The header shows the
page tabs and output health (backend, fixtures live, scene or blackout, ceiling cues);
errors appear on the line under it and never as a dialog, since the kiosk has no mouse.
B7/B8 cycle Room, Color, Movement, Scenes, Manual Aim, Laser, Laser motion and Fixture
setup; the pads show each page's toggles with ON/OFF states. B7+B8 (or F8) switches the
MPK between Ceiling and Room; the bar at the bottom of the screen shows which one it drives.
A1-A4 recall scenes (the live one is lit), A5 blacks out and A6 restores on every page.
Scenes K2 selects any scene, B1 recalls, B5 saves the current controller slot and B6
chooses the next of four slots. Run Control/dmx/room_ui_check.py from the repository root
to check the interface offscreen.
