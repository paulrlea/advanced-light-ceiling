# Control panel plan

**Status (2026-09-15):** milestone 1 works on the PC and on the Potato (screen, controller
decoding, state, presets; no link to the lights yet). Decisions marked *proposed* are open.

The panel is a Python app on a **Le Potato** (Libre Computer AML-S905X-CC) with a monitor and the
**MPK mini mk3** as its input. It sends settings and effect selections to the Teensy over USB serial.
It's developed and tested on the Windows PC first, then deployed to the Potato.

## Goals and constraints

- **The lights never depend on the panel.** Effects, audio processing and LED output stay on the
  Teensy. If the Potato is off, crashed or booting, the ceiling keeps running its last state.
- **The controller is pure input; the screen shows all state.** The MPK can't show values (see
  [pad lights](MPK_MINI_3.md#pad-lights-and-the-screen)), so the screen mirrors the controller's layout
  and labels every knob and pad.
- **Built to run on a weak board.** The Potato has 4× Cortex-A53 cores and a weak GPU. Python is
  fine for the logic (MIDI, serial and state are tiny workloads). The risk is drawing, so the
  design keeps redraws small and rate-limited.
- **Portable from day one.** No Windows-only code, port names found by substring or USB ID,
  and hardware behind small interfaces so the panel runs with the MPK or Teensy unplugged.

## Architecture

```
 MPK mini 3 ──USB MIDI──► midi_in ──events──► model ──changes──► ui (Qt, ≤30 redraws/s)
                        (own thread)       (plain Python)
                                                │ commands (latest value per setting, ≤30–60 Hz)
                                                ▼
                                              link ──► TeensyLink  (USB serial, found by VID 0x16C0)
                                                   ──► SimLink     (localhost socket to sim/simulator.py)
                                                   ──► NullLink    (logs commands; no hardware)
```

| Module | Job | Notes |
|---|---|---|
| `midi_in` | Open the MPK, decode raw MIDI into panel events: `Knob(k, delta)`, `Pad(bank, n, velocity, down)`, `Key(note, velocity, down)`, `Joy(direction, amount)` | Runs on its own thread. CC/note numbers come from a mapping file that matches `CurrentKeyboard.mpkmini3`. Handles relative decoding, the joystick dead zone, and all three pad modes |
| `model` | Current effect, parameter values, knob page, presets. Turns events into setting changes | **No Qt imports**, so it can be tested headless and kept if the UI layer is ever replaced |
| `link` | Sends commands and reads replies | A sender thread coalesces to the latest value per setting and sends at most ~30–60 times a second. A fast knob or joystick can't flood the Teensy |
| `ui` | Draws the screen | Qt Widgets, dark theme. Repaints only what changed. Keyboard shortcuts stand in for the MPK during development |
| `main` | Wiring and options | `--link teensy|sim|none`, `--size 1280x720`, `--fullscreen`, `--duration N` |

**Why this shape:**
- **Knob → lights skips the UI thread.** A slow repaint on the Potato can't make the lights lag.
- **Swappable links.** Effect control can be built and tested against the simulator before the
  Teensy LED firmware exists.
- **Replay tests.** `midi_in` output can be recorded and replayed, so mapping logic is testable
  without the controller (the three captures from 2026-09-15 are a start).

## The code

```
Control/panel/
  main.py        command-line entry: builds link + MIDI + window
  midi_in.py     MPK decoding (pure Decoder, plus the reader thread)
  model.py       panel state; no Qt, so the checks can drive it headless
  link.py        NullLink (dry run) and TeensyLink (serial, coalesced at 30 Hz)
  ui.py          the screen
  gen_catalog.py regenerates Control/effect_catalog.json from effects/ (run after changing effects)
  mpk_map.json   CC and note numbers, matching CurrentKeyboard.mpkmini3
  panel_check.py headless checks: replays Control/fixtures/, then drives the model
  simlink_check.py  end-to-end check: starts the simulator and drives it through SimLink
```

```bash
python Control/panel/panel_check.py                                  # headless checks
python Control/panel/main.py                                         # dry run on the PC
python Control/panel/main.py --duration 5 --screenshot shot.png      # automated look
QT_QPA_PLATFORM=linuxfb ~/panelvenv/bin/python Control/panel/main.py --fullscreen   # Potato

python Control/panel/simlink_check.py                                # panel -> simulator check
python sim/simulator.py --control-port 5051 &                        # then, on the same machine:
python Control/panel/main.py --link sim                              #   drive the simulator live
# across machines: simulator with --control-host 0.0.0.0, panel with --link sim --host <pc-ip>
```

Without the controller: keys 1-8 turn that knob up (Shift for down), left/right arrows change
effect, F1-F3 switch knob pages, Esc quits. `--stress HZ` feeds synthetic knob events for
performance checks.

## Control mapping (*proposed*)

The layout follows the controller: pads on the left, knobs on the right, keys along the bottom.

### Knobs: three pages
Each knob click changes the value by a fixed step (proposed: 1/100 of the parameter's range, or the
parameter's own `step` if it has one). The controller already sends 2 or more on fast turns; add
software acceleration only if it feels slow.

| Page | K1–K8 |
|---|---|
| **Effect** (default) | The selected effect's parameters in declaration order. Every current effect has ≤ 7, so they fit |
| **Sound** | The Visualizer's tuning: `range`, `gamma`, `attack`, `release`, `norm`, `normtime`. Later the friendlier Contrast / Smoothness / Bass-treble controls from the README |
| **Global** | Master brightness, plus whatever the LED firmware adds (e.g. transition time) |

### Pads: two banks
The panel can't ask which bank the controller is on, so the screen shows **both banks** and
highlights the one last used. It treats a pad the same in note, CC and PROG mode, so a mode button
pressed by accident doesn't break anything.

| Bank | Pads 1–8 |
|---|---|
| **A: effects** | Tap to select an effect (Spectrum bars, Bass ripple, Pulse, Sparkle, Wiring test, 3 free) |
| **B: presets and pages** | Pads 1–4: preset slots for the current effect (tap = recall, hold 2 s = save). Pads 5–7: knob page Effect / Sound / Global. Pad 8: spare (e.g. save current state to the Teensy) |

### Joystick
Spring-return, 0–127 per direction, dead zone ~32.

| Direction | Proposed action |
|---|---|
| Left / right | Previous / next effect. Triggers once when pushed past ~100, re-arms below 32 |
| Up | Momentary boost: brightness above the current level, proportional to push |
| Down | Momentary dim toward blackout, proportional to push |

### Keys: parked (decided 2026-09-15)
The 25 keys stay unmapped for now. The screen still shows them lighting up as played, so they're
ready when effects need them. Ideas for later:
1. **Colour picker:** 12 semitones = 12 hues, octave = saturation or brightness. Needs a common
   "hue" concept, since today only some effects have a `hue` parameter (would mean a
   `Show`-level hue shift, or a naming convention).
2. **Triggers:** a key fires a flash or burst, with velocity as strength (needs an effect API hook).

## Screen layout (*proposed*)

The screen matches the controller's layout, as a labelled picture of it. **1280×720** (decided).

```
┌──────────────────────────────────────────────────────────────────────────────┐
│ ● Teensy  ● MPK   86 frames/s   AGC −22 dB                  Page: EFFECT     │
│ EFFECT  Bass ripple                         PRESET  Warm rings (modified)    │
│ ▁▂▃▅▇▆▅▃▂▂▁▁▂▃▂▁▁  (optional small spectrum, ≤30 fps)                        │
├───────────────────────────────────────┬──────────────────────────────────────┤
│ BANK A · effects                      │  K1 threshold   K2 speed    K3 width │
│ ┌────────┬────────┬────────┬────────┐ │  ███████░░ 0.42 ████░░ 120  ███░ 18  │
│ │5 Sparkl│6 Wiring│7  —    │8  —    │ │                                      │
│ ├────────┼────────┼────────┼────────┤ │  K4 decay       K5 hue step K6 bgnd  │
│ │1 Spectr│2 RIPPLE│3 Pulse │4  —    │ │  █████░░ 1.2 s  ██░░ 0.10   █░ 0.05  │
│ └────────┴────────┴────────┴────────┘ │                                      │
│ BANK B · presets / pages              │  K7 random      K8  —                │
│ [5 Effect][6 Sound][7 Global][8  — ]  │  off                                 │
│ [1 P1   ][2 P2   ][3 P3    ][4  — ]   │                                      │
├───────────────────────────────────────┴──────────────────────────────────────┤
│ JOY  ◀ prev   ▶ next   ▲ boost   ▼ dim                                       │
│ ▐█▌█▐▐█▌█▌█▐▐█▌█▐▐█▌█▌█▐   keys light up as played                           │
└──────────────────────────────────────────────────────────────────────────────┘
```

- **Knob readouts** show name, bar and value with units. The one just turned is highlighted
  for ~1 s, with its description underneath.
- **Pad labels** come from the effect list and presets. The active effect is highlighted.
- **Dark theme:** the panel sits in a room lit by the ceiling.
- **Spectrum strip:** the most expensive element. It stays optional and gets tested on the Potato
  before it's kept (see [Performance](#performance)).

## Panel ↔ Teensy protocol (*proposed*; finalized with the LED firmware)

Builds on the existing text commands (README → Serial protocol).

| Command | Status | Purpose |
|---|---|---|
| `set <name> <value>` | **Exists** for Visualizer tuning | Also used for effect params (e.g. `set fx.speed_cm_s 120`) and `brightness` |
| `q`, `i` | Exist | Quiet mode on connect; info for the status bar |
| `list` | New (README prerequisite) | Every setting with name, min, max, default, step, current value and description, plus the effect list. The panel builds knob pages from this, not a hard-coded table |
| `effect <index>` | New | Select an effect |
| `save` | New (README prerequisite) | Store the current state in EEPROM so the ceiling boots as it was |
| `b` at reduced rate | New option | Band stream at ~20–30 frames/s for the optional spectrum strip |

- **Who owns live state:** the **Teensy**. On connect the panel reads `list` and mirrors it, so it
  never pushes stale values over a running ceiling.
- **Who owns presets:** the **panel**. It stores them as JSON files and sends a preset as a batch
  of `set` commands. Use the same format as `sim/presets/` (`<effect>__<name>.json`, keyed by
  parameter name), so presets made in the simulator work on the ceiling.
- **Replies:** each `set` currently replies with a full `# params:` line. That's acceptable at
  ≤30 sets per second, but consider a shorter acknowledgement if it gets in the way.

## Performance

Estimates, not measurements, until the Potato test runs.

| Load | Expected cost on the Potato |
|---|---|
| MIDI in, serial out | Negligible |
| Idle (no input) | Close to 0% CPU: event-driven, no polling loops |
| Knob / joystick flood | Small, because output is throttled and redraws are capped at 30 per second |
| Spectrum strip at ~30 fps | **The one real risk**; test before keeping |
| Python + PySide6 start-up | A few seconds at boot. Irrelevant, since the lights don't wait for it |

**Measured on the board (2026-09-15, `linuxfb`, 2560×1600 framebuffer, Armbian 26.8.1, kernel 6.18.44):**

| Test | Result |
|---|---|
| `qt_probe.py`: full-window repaints | 30.5/s |
| `qt_probe.py`: small-area repaints | 680/s |
| Panel idle | ~0% of one core |
| Panel, `--stress 200` (200 knob events/s, more than a joystick flood) | 30% of one core |

Two things were needed to get there, and both matter for anything added later:
- **Repaint only what changed.** A knob event repaints that one cell, not all eight.
- **Cap and batch repaints.** Events set a dirty flag; a 30 Hz timer flushes them. Before this,
  a 200/s flood ran at 103% of a core; the status header repainting on a timer alone cost 14%
  at idle.

**Potato smoke test (pass criteria):**
- **Idle:** a few % CPU.
- **Knob / joystick flood:** well under one core.
- **Response:** no visible lag from knob to lights.
- **Spectrum strip:** measured separately, on and off.

**Fallbacks if drawing is too slow:**
- **Resolution:** drive the monitor at 720p.
- **Spectrum strip:** drop it.
- **UI layer:** move only the drawing to Qt Quick or C++. `model` and `midi_in` stay unchanged.

## Deployment on the Potato

1. **OS (*proposed*):** **Armbian Minimal/CLI, Debian 13 "trixie"** for `lepotato` (Standard
   support, kernel 6.18 LTS, images built August 2026). No desktop environment.
   - **Why not the others:** Libre Computer's own images work, but their image index was harder to
     follow and looked older. The vanilla images at sd-card-images.johang.se don't list the board
     as supported. Ubuntu 26.04 Armbian is fine too; Debian is leaner and changes less.
   - **Storage:** a fast A1/A2 SD card, or an eMMC module in the board's eMMC socket.
2. **Display without X or Wayland: `QT_QPA_PLATFORM=linuxfb`** (verified 2026-09-15 on the board).
   Qt draws widgets on the CPU anyway, so no display server is needed, which saves RAM, CPU and
   boot time. Set the mode with the kernel argument `video=HDMI-A-1:<w>x<h>@60`.
   - **`eglfs` doesn't work with the pip wheel:** PySide6 6.11.2 ships the `eglfs_kms` plugin but
     not its `libQt6EglFsKmsGbmSupport.so.6`, so it falls back to `eglfs_x11` and fails with no X.
     Distribution Qt packages would have it. Not worth chasing while `linuxfb` is fast enough.
   - **Fallback:** the `cage` kiosk compositor.
   - **Note:** run from SSH, linuxfb prints "Failed to open tty (Permission denied)" and still
     paints. The systemd service will own a VT, so give it one.
3. **Setup:** copy or clone the repo, create a venv,
   `pip install pyside6 mido python-rtmidi pyserial`.
   System packages (verified needed on Armbian minimal): `build-essential`, `python3-dev`,
   `libasound2-dev` and **`pkg-config`** (`python-rtmidi` has no aarch64 wheel and builds from
   source; without `pkg-config` its ALSA check fails), plus `libegl1`, `libgl1`, `libgles2`,
   `libxkbcommon0`, `libfontconfig1`, `libinput10` for the Qt runtime.
4. **Permissions:** Teensy udev rules (`00-teensy.rules`), and the panel user in `dialout` (serial),
   `audio` (MIDI), `video`/`render` (display) and `input` (dev keyboard).
5. **Start-up:** a systemd service starts the panel at boot and restarts it if it exits. No login
   or desktop session. Disable `systemd-networkd-wait-online` / `NetworkManager-wait-online`; they
   can stall boot for minutes when Ethernet is unplugged.
6. **Power cuts:** make the root filesystem read-only, with a small writable partition for presets
   and logs. Do this last, once everything works.

## Milestones

| # | Milestone | Where | Done when |
|---|---|---|---|
| 0 | Characterize the MPK | PC | **Done 2026-09-15**, see `MPK_MINI_3.md` |
| 1 | Skeleton panel: `midi_in` + `model` + screen, `NullLink` | PC | **Done 2026-09-15.** 21 headless checks pass, including a replay of the recorded capture; the screen renders at 1280×720 |
| 2 | Tune the Visualizer from the MPK over `TeensyLink` using the existing `set` | PC + Teensy | Sound page works. `i` shows no extra overruns or dropped frames during a joystick/knob flood |
| 3 | Potato smoke test with milestone 1–2 code | Potato | **Part done 2026-09-15:** panel runs fullscreen on `linuxfb`, checks pass, CPU as measured above. Still to do with hardware attached: MIDI port name, first-message drop, serial port |
| 4 | Effect control via `SimLink`: simulator accepts `effect` / `set fx.*` over a socket | PC | **Done 2026-09-15.** `simlink_check.py` passes: pad selects the effect, knobs change its parameters, the simulator's exit report shows the values. Still to try: the Potato's panel driving the PC simulator over the network |
| 5 | Teensy protocol additions (`list`, `effect`, `save`, reduced `b`) with the LED firmware | Teensy | Panel builds its pages from `list`. Ceiling boots in its saved state |
| 6 | Deployment hardening: kiosk boot, systemd, read-only root | Potato | Survives a power pull mid-use |

## Open questions

- **Joystick up/down:** momentary boost/dim, or something else?
- **Preset storage:** writable partition on the Potato, or the Teensy 4.1's SD card slot (presets
  would then survive without the Potato)?
- **Program slot:** which slot the MPK program is saved in, and whether the controller boots into it.
- **Friendlier sound controls:** collapse the six raw Visualizer params into Contrast / Smoothness /
  Bass-treble before or after milestone 2?
