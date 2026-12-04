# MPK mini IV controller preset

Run `Start-Control-Panel.cmd` on Windows and choose **2** for the IV or **1** for the
original MK III. This opens the control panel connected to the Teensy; close other
programs using its serial port first. The existing simulator launcher is unchanged.
Command-line equivalents:

```
python Control/panel/main.py --controller mk4 --link teensy
python Control/panel/main.py --controller mk3 --link teensy
```

Omitting `--controller` retains MK III behavior. Switch presets by closing and restarting
the panel. These are controller mappings, separate from saved lighting-effect presets.
For a hardware-free preview, use `--link none --no-midi`.

## IV wheel mapping

| Control | Action |
|---|---|
| Pitch wheel in Ceiling mode | Unmapped; does not change brightness |
| Modulation wheel in Ceiling mode | Unmapped; does not change effects |
| Pitch wheel in DMX Manual Aim | Scanner pan speed; release holds position |
| Modulation wheel in DMX Manual Aim | Scanner tilt position |

Both wheels are ignored outside DMX Manual Aim. The MK III joystick and keyboard
fallback controls retain their existing mappings.

## DMX mode and manual scanners

The Windows launcher also enables DMX preview. **F9** opens Room lighting;
**F8** or **Bank B pads 7+8 together** switches Ceiling/DMX control. The display
shows the active mode and page. In DMX mode single B7/B8 changes pages. On the
**Manual Aim** page the pitch wheel pans the selected scanners and the modulation
wheel sets tilt. Neither wheel controls ceiling brightness/effects. See the
[DMX page map and aiming instructions](DMX_CONTROLLER.md). This does not enable
live DMX output or modify the keyboard's hardware User Preset.

## Set up a hardware User Preset

The application preset does **not** reprogram the keyboard. Select a **User Preset**
on the IV, rather than a DAW or Plugin preset, and configure:

| Setting | Value |
|---|---|
| Keys/knobs MIDI channel | 1 |
| Pads MIDI channel | 10 |
| Knobs K1–K8 | CC 16–23, Relative mode |
| Pads A1–A8 | Notes 16–23 |
| Pads B1–B8 | Notes 32–39 |
| Pad toggle | Off (momentary) |
| Arpeggiator, note repeat, chords and scales | Off |
| Transpose/octave | 0 / 0 |

Use note mode for the pads. If you use CC or Program Change pad modes, also assign
the matching CC/program numbers 16–23 and 32–39. Program Change cannot provide
hold gestures, so note mode is recommended.

Open Program Edit with **SHIFT + OCT −**; save with **SHIFT + OCT +**.
Global settings are under **SHIFT + LOOP**. The MK III `.mpkmini3` file is not used.

The wheel decoder expects standard pitch-bend messages and modulation CC 1 on
channel 1. Relative knobs expect clockwise values 1 (or 2) and counterclockwise
127 (or 126). Verify these with the real device before controlling lights; the
automated checks use synthetic messages, not a physical IV capture.

The IV exposes several USB MIDI ports. Use its **main MIDI port**, which carries
keys, pads, knobs and wheels. If automatic discovery selects the wrong port, pass
`--midi-port "the main port's full name"`. The preset's device-name substring and
assignments are editable in `panel/mpk_mini_iv.json`.

Akai reference: [MPK mini IV User Guide](https://cdn.inmusicbrands.com/akai/mpk-mini-4/MPK%20mini%20IV%20-%20User%20Guide%20-%20v1.0.pdf).
