# Akai MPK mini mk3: controller reference

The MPK mini mk3 is the control panel's main input device. This file records how the saved
program is configured and what the controller actually sends, as measured. For the panel design
that uses it, see [PANEL_PLAN.md](PANEL_PLAN.md).

```
Control/
  CurrentKeyboard.mpkmini3  the program, saved from the MPK mini 3 Program Editor
  KeyboardConfig.png        editor screenshot of that program (the source of truth for the tables)
  midi_listen.py            logs every MIDI message for N seconds, then summarizes per control
  MPK_MINI_3.md             this file
  PANEL_PLAN.md             control panel plan
```

## Restoring the program

1. Install the **MPK mini 3 Program Editor** from Akai and open it. The editor holds the MIDI
   port, so close the panel and `midi_listen.py` first.
2. Load `CurrentKeyboard.mpkmini3`, then check the settings match `KeyboardConfig.png`.
3. Send it to the controller and save it to a program slot (the `S` buttons).
4. Close the editor and run `python Control/midi_listen.py 30` to confirm (see [Checking](#checking)).

The `.mpkmini3` file is the editor's own binary format (not documented by Akai). Treat the
screenshot and the tables below as the readable copy, and update all three together.

## Connection

- **USB MIDI, class-compliant:** no driver on Windows or Linux, and verified on both.
  - **Windows:** input `MPK mini 3 0`, output `MPK mini 3 1`.
  - **Le Potato (Armbian Debian 13):** input `MPK mini 3:MPK mini 3 MIDI 1 20:0`. The panel opened
    it with no extra permissions (the `audio` group was already set).
  - Always find the port by the substring `MPK mini 3`, since the full name differs per system.
- **One program at a time on Windows:** the editor, a DAW, `midi_listen.py` and the panel can't
  share the port. Linux (ALSA) allows sharing.
- **Channels:** mido numbers channels from 0, so editor channel 1 = `channel=0` and channel 10 =
  `channel=9`.

## Program mapping (`CurrentKeyboard.mpkmini3`)

| Control | Sends | Channel (editor / mido) |
|---|---|---|
| Knobs K1–K8 | CC 16–23, **relative** | 1 / 0 |
| Joystick left / right | CC 80 / CC 81, each 0–127 (dual CC) | 1 / 0 |
| Joystick up / down | CC 82 / CC 83, each 0–127 (dual CC) | 1 / 0 |
| Pads, bank A, pad 1–8 | note 16–23 (CC mode: CC 16–23, PROG mode: program 16–23) | 10 / 9 |
| Pads, bank B, pad 1–8 | note 32–39 (CC mode: CC 32–39, PROG mode: program 32–39) | 10 / 9 |
| Keys (25) | notes with velocity; range moves with the octave buttons | 1 / 0 |

Other settings in the program: aftertouch **off**, arpeggiator **off**, transpose 0, octave 0.

- **Pad numbering:** pads 1–4 are the **bottom** row and 5–8 the top row, on the controller and in
  the editor.
- **Pad CCs overlap knob CCs** (both 16–23), but pads are on channel 10 and knobs on channel 1.
  Always decode by channel *and* number.

## Measured behaviour (2026-09-15, Windows, `midi_listen.py`)

Three captures. The first two used the factory program, the third the saved program above.

### Knobs (relative)
- **Encoding:** clockwise sends `1`, counter-clockwise sends `127`. Quick turns sometimes send `2` /
  `126`. Decode as signed: `1–63` = +value, `65–127` = value − 128.
- **Rate:** one message per detent step, so knobs never flood.
- **Factory setting was absolute:** values counted 0, 1, 2… from 0 at power-up and clamped at the
  ends. Relative mode avoids jumps when the panel changes a value itself (presets, effect switches).

### Joystick (dual CC)
- **Measured:** down (CC 83) and up (CC 82) each rise smoothly 0 → 127 while pushed and return to 0
  on release. Left/right (CC 80/81) were not captured with this program; the factory program sent
  left/right as pitch bend (−8192 … +8191), which confirms the axis works.
- **Spring-back blips:** on release, the stick overshoots and the *opposite* direction sends a
  small value: CC 82 = 8 after releasing down, CC 83 = 28 after releasing up.
  **Use a dead zone of ~32**, and only act on the larger direction of a pair.
- **Floods:** a quick push sends ~12 messages in 30 ms. Anything driven by the joystick must be
  throttled before it reaches the Teensy.

### Pads
- **Velocity-sensitive in note mode:** soft hits 18–39, hard hits 127. Note-on on press, note-off
  (velocity 0) on release.
- **CC mode:** pad 1 sent CC 16 = 127 on press and CC 16 = 0 on release (factory program; one hard
  press, so whether the value follows velocity is unverified).
- **PROG mode:** pad 1 sent one program change on press and nothing on release.
- **Aftertouch:** with aftertouch on (factory program), holding a pad sent *channel* pressure (one
  value for all pads) that fell 127 → 0 on release. The saved program has aftertouch off.
- **Only pad 1 was tested in CC / PROG mode and bank B.** The rest follow the editor's numbers.

### Buttons that send nothing
**Bank A/B, CC, PROG CH, and the octave buttons** only change what the pads or keys send; they
send no message themselves. The panel can't query the controller's mode, but every mode sends
different messages, so it can infer the mode from whatever arrives.

### Keys
Notes with velocity on channel 1. The captures covered notes 42–82 using the octave buttons.
The exact range at octave 0 hasn't been checked.

### Possible dropped first message
In the first two captures, the first pad press after opening the port arrived without its note-on
(only the release and pressure came through). The third capture didn't show it. It doesn't matter for a
panel that keeps the port open, but check it again on the Potato (Linux).

## Pad lights and the screen
The pad backlights and the OLED are driven by the controller's own firmware. Akai doesn't
document a way for the computer to control them, and this wasn't tested because the panel's own
screen shows all state instead.

## Checking
```bash
python Control/midi_listen.py 30
```
Needs `pip install mido python-rtmidi`. It prints each message with a timestamp, then one summary
line per control (count, min/max, values). Tap a pad first in case the first message is dropped.
