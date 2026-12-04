# Akai DMX pages and manual scanner aiming

`Start-Control-Panel.cmd` opens the DMX **preview** backend on Windows. Select
your controller, then use **F9** to open Room lighting and **F8** to switch
knobs/pads between Ceiling and DMX. On the Akai, press **B7+B8 together** to switch
modes; single B7/B8 presses change DMX pages. Single B7/B8 actions happen on release
so the chord cannot also change pages or trigger a ceiling preset. Release other
pads and centre the pitch wheel before switching. The Room checkbox also switches
modes. Live DMX starts when the configured adapter connects.

The page selector and control labels are at the top of the Room window:

| Page | Knobs | Bank B pads |
|---|---|---|
| Room | K1 master; K2 PAR; K3 scanner; K4 pulse; K5 movement size; K6 period/kick step; K7 red; K8 blue | B7/B8 pages |
| Color | K1 master; K2/K3/K4 red/green/blue; K5 pulse | B1 follow ceiling; B2 kick chase |
| Movement | K1 master; K2 scanner; K3 size; K4 period; K5 kick step | B1 Hold; B2 Sweep; B3 Circle; B4 Kick step; B5 Manual Aim |
| Scenes | K1 master; K2 select any scene | B1 recall selected; B5 save controller slot; B6 next of four save slots |
| Manual Aim | K1 master; K2 scanner; K3 pan nudge; K4 tilt nudge | B1 scanner 1; B2 scanner 2; B3 both; B4 fine; B5 resume prior automatic movement |

Additional pages are **Laser**, **Laser motion** and **Fixture setup**, with large labeled pad/knob tiles. Fixture setup uses K1 fixture, K2 field, K3 value, K4 text cursor and K5 text length; B1 toggles a checkbox, B2 applies setup, B3 adds a laser. Laser pages expose intensity, pattern, color, movement and position controls. The on-screen labels show the active assignments.

Bank A stays consistent on every DMX page: **A1â€“A4** Ambient/Groove/Chase/Build,
**A5** blackout, **A6** restore, **A8** return to Ceiling.
Keys still select ceiling colors. Editing RGB selects fixed-color mode. Closing the
Room window returns to Ceiling and stops manual pan. DMX stays active.

## Manual scanner aiming (MK IV)

Select **Manual Aim** to capture and hold the scanners' current commanded positions.
Automatic scanner motion pauses for all scanners; choose which scanner(s) to adjust
with B1â€“B3 or the on-screen selector. These numbers follow scanner order in Setup.

- **Pitch wheel:** pan speed left/right. Release to stop and hold position.
- **Modulation wheel:** move it fully down to aim down and fully up to aim up within
  the configured tilt range. The scanners move smoothly to the wheel position.
- **Fine:** slows pan and tilt travel and makes the knob nudges smaller. The right
  wheel still covers the full configured tilt range.
- **K3/K4:** pan/tilt nudges, including with an MK III controller.

Physical aiming limits, inversion and speed limiting remain in effect. Readouts show
commanded DMX position, not measured mirror position. Use B5 to resume the automatic
movement selected before entering Manual Aim. Leaving the page or MIDI mode stops
pan but retains Manual hold until another movement/scene is selected. Disconnect,
blackout and a lost adapter connection also stop pan. Saved scenes retain manual targets,
never wheel velocity. Fresh ceiling cues are still required when Follow ceiling is on.

## Checking and live output

The Windows launcher previews DMX values. On the Potato, the configured Open DMX
adapter starts output when it connects. Commissioned OLA setups can use `--dmx ola`.

```
python -m unittest discover -s Control/dmx -p test_dmx.py
python Control/dmx/midi_check.py
python Control/panel/controller_check.py
```

The software checks open no lighting hardware. Physical MK IV messages, adapter
operation and scanner aiming still need verification with the actual equipment.

### Integrated ceiling / DMX interface

DMX now occupies a page inside the ceiling window, sharing its font selection, colors,
flat pad cells and knob-ring styling. The ceiling connection status remains visible.
Open it with the **DMX ROOM LIGHTING** button, **F9**, or the **B7+B8** MIDI chord
(**F8** also toggles modes). Entry assigns the controller to DMX; release held ceiling
pads and center the pitch wheel first. **CEILING**, **A8**, or the chord returns to the
ceiling page. Leaving stops manual pan movement without disarming an active room show.

Use the page selector or B7/B8 for Room, Color, Movement, Scenes, Manual Aim, Laser,
Laser motion and Fixture setup. Click a knob cell's left/right half or scroll over it
to adjust; the MPK mappings are unchanged. Fixture setup retains its editable forms.
Fixture setup retains verification for scanners and lasers.

Local UI checks: `Control/dmx/integrated_ui_check.py` checks embedding, resize and mode
return; `room_ui_check.py` checks MIDI actions and renders the room page. These changes
must be included in a new SD-card image before they appear on the Potato.

### Jhoinrch FTDI USBâ€“DMX cable

Detected on this PC: FT232R USB UART, FTDI 0403:6001, USB serial AL9IL41C
(Windows serial-port identifier AL9IL41CA), COM11, FTDI driver 2.12.36.20.
The label and chip match the Jhoinrch RH-04 family; exact model is not exposed by USB.

Run the panel with `--dmx open-dmx --dmx-serial AL9IL41C` for this cable. This backend
uses the existing pySerial dependency and Linux's ftdi_sio driver; the operator needs
membership in dialout (already included in the Potato image). It sends up to 512 channels at 250000 baud, 8N2, with a break and mark before each start-code-zero frame.
Do not run OLA or another serial application against the same cable simultaneously.

The adapter is matched by VID/PID and serial, never by COM number or the first serial
port. Output starts and resumes automatically when the cable connects. PARs
require no verification checkbox. Scanners and lasers still need their setup verified.
Live output ends before the first unverified scanner or laser address, so all PARs
in the default patch work independently of those fixtures. Put PARs below any
unverified fixture in custom patches. Applying setup preserves the current room
settings, including blackout. Preview remains available with `--dmx preview`.

Verified on Windows: identified this cable and opened it at 250000 baud / 8N2 without
sending channel values. Mock tests cover discovery, frame formatting, short writes,
verification limits and automatic reconnection. Actual DMX electrical timing and fixture
response still need a hardware test on the Potato.
