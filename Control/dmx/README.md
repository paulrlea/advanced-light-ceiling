# Room lighting (party DMX)

Simple enough for a room full of guests to run, and still good-looking when nobody touches it.
The PARs, scanners and laser follow the ceiling's palette and kicks; people only pick the vibe.
DMX is **off by default**: start the panel with `--dmx open-dmx` (or `ola`, or `preview` to try it
without hardware).

## Controls

**MPK Bank B is the room, always live.** No mode to switch into.

| Pad | Does |
|---|---|
| B1 Chill | Slow colour drift, gentle sweep, no laser. Steady, never dark. |
| B2 Groove | Colour spread across the PARs, light pump on kicks. |
| B3 Party | Colours step every four kicks, scanners circle, laser on, strong pump. |
| B4 Hype | Colour changes on every kick with a white punch, scanners step, laser on. |
| B5 Rainbow | Tap: rainbow chase across the PARs, one step per kick. Tap again: off. |
| B6 Strobe | Hold: white strobe on everything. |
| B7 Blackout | Hold: room dark. Let go and it comes straight back. |
| B8 Auto | Tap: the room picks Chill/Groove/Party/Hype from the music's energy. |

B1-B4 behave like radio buttons. Picking one turns Auto off.

| Wheel | Does |
|---|---|
| Mod wheel | Room brightness. The bottom still glows (6%), so nobody can "lose" the lights. |
| Pitch up | Momentary white flash, as hard as you push. |
| Pitch down | Momentary dip. Springs back. |

On Bank A, on every page: **A5** strobes and **A6** blacks out the ceiling and the room together
(hold). B6/B7 and the phone's buttons do the same; it ends when the last one lets go.

**Hold A8 for a second** to borrow Bank B for the ceiling (toggles, presets, knob page, trigger).
Let go and Bank B is the room again. A quick tap on A8 still pages effects.

Keyboard fallback: `qwertyui` are Bank B, as on the MPK.

## Phone page

`http://lightceiling.local:8080/` (or the Potato's IP) on anyone's phone on the same network.

- **Party** tab: the same eight buttons and a brightness slider. Strobe and Blackout are hold
  buttons and let go by themselves if the phone locks or drops off Wi-Fi.
- **Setup** tab: needs the 4-digit PIN shown on the panel screen (bottom left). Add, edit, delete,
  switch fixtures on or off, and press **FIND** to flash one white for four seconds. Adding a
  fixture fills in the next free address. Changes save at once. An overlap is refused with a
  message naming both fixtures, and nothing changes. A 512-channel map shows what is used.

`--web-port 0` turns the page off.

## Screen

With DMX on, the bottom left of the panel shows the room: the look in big type, Rainbow / Strobe /
Blackout / Auto badges, brightness, adapter state, the phone address and setup PIN, and the tempo.
The bottom right shows every fixture as a tile in its live colour and level, grouped Wash / Beams /
Effects, with its DMX address. A tile that is dark while the others are lit is the fixture to check.

## Fixtures and the patch

Fixture types are JSON files in [`fixtures/`](fixtures/). Each lists its channels in order, by
job, and a group:

```json
{
  "name": "RGB PAR (7 ch)",
  "group": "wash",
  "channels": ["dimmer", "red", "green", "blue", "fixed:0", "fixed:0", "fixed:0"]
}
```

Jobs: `dimmer`, `red`, `green`, `blue`, `white`, `color_wheel` (with a `color_wheel` table of
`[dmx value, [r, g, b]]`), `pan`, `pan_fine`, `tilt`, `tilt_fine`, `fixed:N` (always N), and
anything else (amber, uv, strobe, speed, gobo...) held at 0. Optional `dimmer_range`,
`pan_range`, `tilt_range`.

Groups decide behaviour: **wash** gets colour and level (PARs, bars, uplights), **beam** also moves
(scanners, moving heads), **fx** only lights in Party and Hype or on a pitch-wheel flash (lasers).

To add a new kind of fixture, copy the closest file, change the channel list to match its
manual, and restart the panel. A broken file is skipped and the rest still load. It then shows
up in the Setup tab's type list.

Included: `par7` (the room's PARs), `rgb3`, `drgb4`, `rgbw4`, `drgbw5`, `drgbws6`, `roboscan518`
(Mode 3, 9 ch) and `keobin16` (laser, 16 ch).

The patch lives in `~/.lightceiling/dmx.json` (`--dmx-config` to change). Default: PARs at 1, 8,
15, 22; scanners at 101 and 110. Older patches (v1, v2) are converted on load; their scenes and
per-fixture tuning are dropped. Edit on the phone rather than by hand.

Martin Roboscans use reversed DMX polarity unless modified: a pin-2/pin-3 reversing cable between
them and standard fixtures, and terminate the chain.

## Live output

The panel sends all 512 channels at 30 Hz and never waits for confirmation. Backends:

- `open-dmx`: FTDI Open DMX adapter directly, no daemon. `--dmx-serial AL9IL41C` pins the adapter.
  Unplugging it goes dark and keeps retrying; plugging it back resumes.
- `ola`: through `olad` (`sudo apt install ola ola-python`), FTDI plugin patched to universe 1.
- `preview`: no hardware at all.

If the panel hangs, output goes dark within a second.

## Ceiling cues

Only the panel link owns the Teensy's serial port. It polls `dmx`, and the reply carries the
kick counter, kick age, bass and colour:

```text
# dmx 1 SESSION MS AUDIO_SEQUENCE BASS_HIT_COUNT HIT_AGE_S BASS R G B EFFECT PALETTE BRIGHTNESS
```

Session changes set a new baseline without replaying old kicks. No cue for 0.75 s means no music:
the looks keep their floor level (the room never goes dark for lack of cues) and stop pumping.
Colours come from the palette chosen on the MPK keys, made fully saturated, so dark palettes still
light the room.

## Checks

```sh
python -m unittest discover -s Control/dmx -p "test_*.py"
python Control/dmx/integration_check.py     # panel + room against the live simulator
python Control/panel/panel_check.py
python Control/panel/keys_check.py
python Control/panel/simlink_check.py
```
