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
  state_check.py    mirroring and restarts: does the panel adopt the ceiling's state?
  reconnect_check.py  a link and a controller that vanish and return
  keys_check.py     the keyboard fallback, driven headless (offscreen Qt)
Control/deploy/      systemd unit, watchdog and how to install them
```

```bash
python Control/panel/panel_check.py                                  # headless checks
python Control/panel/main.py                                         # dry run on the PC
python Control/panel/main.py --duration 5 --screenshot shot.png      # automated look
QT_QPA_PLATFORM=linuxfb ~/panelvenv/bin/python Control/panel/main.py --fullscreen   # Potato

python Control/panel/simlink_check.py                                # panel -> simulator check
python Control/panel/state_check.py                                  # mirroring + restart check
python sim/simulator.py --control-port 5051 &                        # then, on the same machine:
python Control/panel/main.py --link sim                              #   drive the simulator live
# across machines: simulator with --control-host 0.0.0.0, panel with --link sim --host <pc-ip>
```

**Keyboard fallback.** Every control has a key, so the panel stays usable with the MPK unplugged
(and the message lane says so when no controller is connected):

| Keys | Control |
|---|---|
| `←` `→` | Pick a knob; the chosen cell is outlined |
| `↑` `↓` | Adjust it — one detent, or ten with Shift |
| `1`–`8` | Bank A pads, including hold-to-strobe on `5` |
| `q w e r t y u i` | Bank B pads, holds included (preset save, state save) |
| `z` `x` | Previous / next effect |
| `c` `v` | Brightness boost / dim, while held |
| `Esc` | Quit |

`--stress HZ` feeds synthetic knob events for performance checks.

## Control mapping (*proposed*)

The layout follows the controller: pads on the left, knobs on the right, keys along the bottom.

### Knobs: K1 reserved, K2–K8 continuous settings
On/off settings live on pads, because a knob makes a poor switch. Each knob click moves a value by
its own `step`, or 1/100 of its range if it has none.

- **K1 is always `strobe_bpm`**, on every page and every effect, so a manual strobe is one move
  away. K2–K8 carry the page's seven continuous settings, paged when there are more.
- **Pages:** *effect* (the selected effect's parameters), *sound* (`range`, `gamma`, `attack`,
  `release`, `normtime`), *global* (master brightness).

### Pads: bank A is the effects, bank B is everything about them
Both banks are always drawn, at equal weight, because the software cannot know which bank the
controller is on. Bank B's positions are fixed, so a pad means the same thing whatever effect is
selected.

| Bank | Pad | Action |
|---|---|---|
| **A** | 1–4, 6–7 | Effects. **Two taps within 5 s**: the first previews, the second switches. Another pad or the timeout cancels |
| **A** | 5 | **Hold to strobe.** Live on every page; never selects an effect |
| **A** | 8 | Next page of effects, when there are more than six |
| **B** | 1–4 | The current page's on/off settings. Tap to flip; the pad lights when on |
| **B** | 5–6 | Preset slots for the current effect: tap to recall, hold ~1 s to save |
| **B** | 7 | Cycle the knob page; the pad names where the next tap lands. Hold ~1 s to store the live state on the ceiling |
| **B** | 8 | Paging when a page has more knobs or toggles than fit; otherwise the effect's **trigger** (press and hold, with velocity) if it has one; otherwise a third preset slot |

### Preview, not a live mirror
(2026-12-08: the still frame was removed to make room for the fixture tiles; the effect line still
names the armed effect.) The right pane showed a **still frame of the effect**, rendered offline from the real effect library
by `panel/gen_catalog.py` and stored in `effect_catalog.json`. It shows whatever is running, and
switches to the *armed* effect between the two taps — so you see what you are about to launch
before it goes live. Being a still, it costs nothing to draw and never animates.

### Keys: palettes (built 2026-09-16)
The 25 keys (C to C at octave 0, notes 48-72) choose the global palette, `set palette N`:
- **Black keys:** the ten multi-colour palettes, low to high: Rainbow, Sunset, Ocean, Aurora, Fire,
  Lava, Neon, Ice, Candy, Club.
- **White keys:** fifteen colour families, low to high: Red, Orange, Amber, Yellow, Lime, Green,
  Mint, Cyan, Sky, Blue, Indigo, Violet, Magenta, Pink, Warm white.
- **The key strip** draws each key's palette and outlines the chosen one.
- **Octave buttons must stay at 0.** Keys outside notes 48-72 only print a hint. The exact range
  at octave 0 is still to be confirmed on the controller (`midi_listen.py`); `KEYS_BASE_NOTE` in
  `model.py` is the one number to change.
- **What a key does to a signature effect** (Lava, Fire, Aurora, Rainbow flow): it recolours it
  anyway. The colour mode (global page) decides the next effect change: defaults (back to the
  effect's own palette, or Rainbow; the ceiling reports it), hold, random or cycle. See the README's Colour notes.
- **The palette and mode knobs** on the global page are the keyboard-less fallback.

## Screen layout

Designed in Claude Design; the artboards and the spec that governs the implementation are in
[design/](design/):

| File | What it is |
|---|---|
| `panel_implementation.md` | The spec the code follows: tokens, geometry, every component, repaint discipline. **Where this file and that disagree, that one wins** |
| `Mockup_2a.png` / `Mockup_2a2.png` | Resting, and a knob just turned |
| `Mockup_2b.png` | The two-tap confirm window |
| `UI_BRIEF.md` | The brief the design answered |

Shape at 1280×720: a status strip; a left column with both pad banks and a reserved block; a right
column with the eight knob cells, the preview pane and the key strip; a bottom bar with the message
lane and the joystick row. Everything scales from one factor, `s = height / 720`.

**Two departures from the spec, decided 2026-09-15:**
- **The right pane is a still preview, not a live ceiling mirror** (see above). No streamed frames,
  nothing animating.
- **The reserved block stays empty** for now. It is drawn as an outlined area, waiting for a job.

**Fonts:** the design is drawn in Archivo, which Debian 13 does not package; the panel falls back
to DejaVu Sans and shrinks labels to fit before eliding them. Installing Archivo on the Potato
would match the artboards exactly.

## What the panel sends, and what has to implement it

The design pass changed the controls, and some of those changes are not panel-side. This is the
contract: what the panel emits today, what the simulator does with it, and what the Teensy LED
firmware will have to do. `—` means nothing to do for that target.

### Commands

**The Teensy column was built on 2026-10-05** in `Visualizer/Visualizer.ino`, which is now also the
LED firmware (README -> LED output). Until the Potato is wired up, `python sim/simulator.py --teensy`
stands in for it, and relays a panel on its control port.

| Command | Meaning | Simulator | Teensy firmware |
|---|---|---|---|
| `set fx.<name> <value>` | A parameter of the **selected** effect, by name | **Done** | **Done** |
| `set <name> <value>` | Visualizer tuning: `range`, `gamma`, `attack`, `release`, `norm`, `normtime` | **Done** (needs `--source pc`, which runs the same DSP) | **Exists** |
| `set brightness <0-1>` | Master brightness, applied after the effect | **Done** | **Done** |
| `set strobe_bpm <40-1000>` | Strobe rate. Sent when the strobe starts, and whenever K1 moves | **Done** | **Done** |
| `set strobe <0\|1>` | Strobe on/off. Sent on pad A5 press and release | **Done** | **Done** |
| `effect <index>` | Select an effect by its index in the registry. The reply adds `# report palette N` | **Done** | **Done** |
| `set palette <0-24>` | Global palette. Sent by the keys | **Done** | **Done** |
| `set color_mode <0-3>` | On effect change: 0 defaults, 1 hold, 2 random, 3 cycle | **Done** | **Done** |
| `set color_cycle_s <5-600>` | Cycle mode: seconds per palette | **Done** | **Done** |
| `trigger <1\|0> [velocity]` | The selected effect's trigger, pad B8 press (velocity 0-1) and release | **Done** | **Done** |
| `# report <setting> <value>` | Device → panel: a value the device changed by itself (random palette). The panel applies it without replying | **Done** | **Done** |
| `save` | Store the live state so the ceiling boots as it was | — (refused, with a reason) | **Done.** EEPROM, every effect's parameters included |
| `list` | Describe every setting and effect: name, min, max, default, step, value, unit, description | **Done**, plus the audio source and whether sound settings are live | **Done** |
| `hello` | One line: device, protocol, catalog fingerprint, session id, uptime since ready, whether it is still waiting for a panel | **Done** | **Done.** The session id comes from the inputs' noise at boot |
| `state` | Live values only, ending with `# end`: selected effect, every setting, whether the state is saved | **Done** | **Done** |
| `q`, `i` | Quiet on connect; info for the status bar | — | **Exists** |

**Effect indices must match `lc::kEffects` order** in `effects/src/lc/Effects.cpp`, which is also
the order in `Control/effect_catalog.json`. The order was set on 2026-09-16 as three pad pages
(house lights, groove, peak time, then Wiring test); append new effects at the end from here on,
which also keeps pad positions stable.

**When the panel resends its state** after a ceiling restart, the colour settings go before
`effect`, so the colour mode applies to the re-selected effect the same way it did the first time.
The catalog also carries `palettes` (names and sRGB swatches), each effect's `trigger` label and
`signature_palette`, and `labels` for stepped settings like `color_mode`.

### The strobe: built 2026-09-15 in `Show`

Pad A5 is **hold-to-strobe** and K1 is its rate, live on every page and every effect. It is now an
overlay in `lc::Show` (`effects/src/lc/Show.h`), so the simulator runs it today and the LED firmware
gets it for free by driving `Show` — it only has to route the two commands.

- **Where:** after the effect renders, before master brightness, so it works over whatever is playing.
- **What:** pure black and white. Full-ceiling white flash for `kStrobeDuty` (15%) of each beat,
  fully off in between; the effect does not show through while the strobe is held (it keeps
  running underneath, so it resumes in step on release). The duty is a constant, easy to change
  once it is seen on real strips.
- **Timing:** from `timeS`, so it is frame-rate independent (Teensy 86 fps, simulator 55–100).
  Above ~300 BPM a flash is shorter than a frame; every beat still gets one lit frame followed by
  a dark one, so fast rates don't drop flashes (the ceiling can't show more than half its frame
  rate: 43 Hz on the Teensy).
- **Rate:** `kMinStrobeBpm`–`kMaxStrobeBpm`, 40–1000 BPM, raised from 300 on 2026-09-16 for
  high-energy build-ups. K1 moves it 4 BPM per detent (so 40, 128 and 1000 are all on the grid).
- **Safety:** flashing light can trigger photosensitive seizures, most often at 3–30 Hz; 1000 BPM
  is 16.7 Hz, inside that range, by choice. It stays a held control, never automatic, and lowering
  the cap is a one-line change.
- **Alternatives not taken** (all easy from here): flashing in the effect's own colours, letting a dimmed effect show between flashes (the first version did, at 20%), or gating
  the effect's output instead of overwriting it.

### Behaviour the panel owns, and the ceiling must not duplicate

- **Two-tap effect change.** The first tap only arms a preview on the panel; **nothing is sent**.
  The second tap within 5 s sends `effect <index>`. The ceiling therefore keeps running the old
  effect until the commit, which is the intended behaviour — no firmware work.
- **The preview.** A still frame per effect, rendered offline by `panel/gen_catalog.py` from the
  real effect library and stored in the catalog. It is not streamed and the ceiling is not asked
  for it. Regenerate it after changing an effect's look.
- **Presets.** Panel-side JSON in `Control/presets/<effect>__slot<N>.json`, sent as a batch of
  `set` commands. The simulator writes the same files: tune an effect there, press **To pad...**,
  pick a slot, and the pad recalls it. Filled slots also show up in the simulator's preset list as
  `pad N:`, so they can be loaded back and adjusted.
- **Knob pages, toggles, paging.** All panel-side.

### What this asks of effect authors

`effects/EFFECTS_GUIDE.md` now carries the details. In short: a parameter declared with
`step = 1` over `0-1` becomes a **pad toggle**; everything else becomes a **knob**, and K1 is
reserved, so **seven continuous parameters** fit one knob group.

### Who owns what

- **Live state:** the **Teensy**. It runs without the panel and boots into its saved state, so the
  ceiling is right even if the Potato never comes up.
- **Presets and the preview:** the **panel**.
- **Replies:** each `set` currently replies with a full `# params:` line. Fine at ≤60 sets per
  second, but a shorter acknowledgement would be welcome.

### Keeping the two in step (built 2026-09-15)

Either side can restart at any time, so neither may assume the other's state. The rules, and where
they live:

- **Whoever has been running longer wins.** `link.pull()` sends `hello` + `state` on connect and
  after every reconnect, and `Model.sync_from_device` compares the device's uptime with the
  panel's:
  - **The panel just started** (ceiling older): it adopts what is running, so nothing jolts on
    screen or on the lights.
  - **The ceiling just restarted** (panel older by more than `RESTART_MARGIN_S` = 2 s): the panel
    resends what it has been showing, so a mid-show reboot comes back to the same look.
  - **A device that can't answer** falls back to the old `resync()` push, so an older Teensy
    still works.
  - **This replaced a real hazard:** reconnect always called `Model.resync()`, which pushed the
    panel's values even over a ceiling that had been running for hours without it.
- **`uptime` means "since this device could run the show"**, not since its process started. The
  simulator counts from when its control port opens, because it spends its first 6-25 s building
  the effect DLL; a Teensy counts from boot. The panel compares that number with its own, so it
  has to mean the same thing on both.
- **`session`** changes on every device restart. Same session after a reconnect means the link
  merely blipped; a new one means the ceiling restarted, and the panel says so on screen.
- **A ceiling that has just booted shows nothing until it has heard from a panel**, or until its
  wait times out and it falls back to its own saved state. Any command counts as hearing, reads
  included. `hello` reports `waiting 1` until then, so the panel can say why the ceiling is dark.
  - **Why wait at all:** only to avoid a visible jolt. A panel that is already running will push
    its state within a moment of the ceiling appearing; showing the saved state first and being
    corrected a beat later is the flicker this avoids. If no panel is there, nothing corrects
    anything later — a fresh panel *adopts* the ceiling — so the wait must be short and must
    always fall through.
  - **How long:** one panel reconnect interval plus a round trip. The panel retries every
    `RETRY_S` = 0.5 s, so the ceiling waits **1.5 s** (`BOOT_WAIT_S`), plus 1 s of grace if a panel
    is connected but hasn't spoken yet. Measured: **0.45–0.50 s dark** when a panel was already
    running, **1.5 s** with no panel at all. The dark window is therefore boot time plus at most
    ~1.5 s.
  - **Simulator:** `--control-wait SECONDS` (default 1.5, 0 disables), only with `--control-port`.
    It prints `boot: dark for Xs, then ...` so the window can be measured.
  - **Teensy:** same shape, counted from boot.
- **Either side can start first.** `SimLink` and `TeensyLink` no longer require the device to exist
  when the panel starts: they begin disconnected and keep retrying, so a Potato that boots before
  the ceiling still connects. (Before, the panel fell back to a dry-run link until it was
  restarted.)
- **`catalog`** is `lc::catalogHash()`: every effect and parameter name, range, default and step.
  `Control/effect_catalog.json` stores the same fingerprint (written by `gen_catalog.py`, which
  reads it from the real library). If they differ, the panel's pads and knobs point at the wrong
  things, so the panel says **"catalog is stale"** instead of misbehaving quietly.
  - **Keeping a catalog panel-side is fine** — the Potato holds the repo and can build and flash
    the Teensy, so a flash from that tree makes the fingerprints agree by construction. The
    fingerprint is what turns "must remember to regenerate" into "the panel tells you".
- **Saving stays explicit** (pad B7 hold → `save`), so flash wear is bounded and nothing is
  written behind your back. `state` reports `# saved 0|1` so the panel can show unsaved changes;
  the simulator reports `unsupported`.
- **Cost:** `hello` is one line and `state` a few hundred bytes, only on connect. Nothing to worry
  about over USB.
- **Checked by:** `python Control/panel/state_check.py` — mirrors a running simulator, restarts it
  underneath the panel, and asserts the panel adopts the new state rather than overwriting it.

## Staying alive

A panel that has **died** and a panel that is **stuck** look identical on a framebuffer: `linuxfb`
leaves the last frame on screen either way. One "the panel stopped responding" turned out to be a
process that was simply gone, with nothing in its log to say why. Four things address that:

| Layer | What it covers |
|---|---|
| **Links reconnect themselves** (`RETRY_S = 2 s`) | The simulator gets restarted constantly, the Teensy gets reflashed and unplugged. Neither should need the panel restarted, and a dead link thread used to be permanent |
| **The controller reconnects too** | The panel can start with no MPK attached and pick it up when it appears, or after a replug |
| **`--log FILE`** | Timestamped lifecycle lines: start, link up/down, controller found/lost, and an excepthook that records crashes |
| **`--heartbeat FILE` + the on-screen pulse** | Both are driven by Qt timers, which only fire while the event loop runs. A stale file tells `deploy/panel-watchdog.sh` to restart the service; the blinking dot in the status strip tells a human the same thing |

**On reconnect the panel resends its state** (`Model.resync`): the selected effect and every
setting. Anything changed while the link was down would otherwise live only on the panel, and the
screen would confidently show settings the ceiling never received.

This also turned up a latency bug: `SimLink`'s socket read timeout gated the whole send loop, so
with a quiet server a command waited up to **1 s** to go out. With a 5 ms read timeout it is ~27 ms,
which is most of the lag that was noticeable when driving the simulator.

Deployment (`Control/deploy/`): a systemd unit with `Restart=always`, plus a timer that runs the
heartbeat watchdog every 30 s. Not installed yet.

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
   - **One framebuffer, one panel.** Two `linuxfb` processes both paint to `/dev/fb0` and the
     screen becomes a mix of the two. Copying files to the Potato does not restart the running
     panel either: `pkill -f Control/panel/main.py` first, then start the new one. Take
     screenshots on the PC, or stop the live panel before grabbing one on the board.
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
| 5 | Teensy protocol additions (`list`, `effect`, `save`, reduced `b`) with the LED firmware | Teensy | **Commands done 2026-10-05:** the panel (`--link teensy`) mirrors the ceiling, which boots in its saved state. Still to do: the panel building its pages from `list`; a reduced `b` |
| 6 | Deployment hardening: kiosk boot, systemd, read-only root | Potato | Survives a power pull mid-use |

## Open questions

- **Joystick up/down:** momentary boost/dim, or something else?
- **Preset storage:** writable partition on the Potato, or the Teensy 4.1's SD card slot (presets
  would then survive without the Potato)?
- **Program slot:** which slot the MPK program is saved in, and whether the controller boots into it.
- **Friendlier sound controls:** collapse the six raw Visualizer params into Contrast / Smoothness /
  Bass-treble before or after milestone 2?
