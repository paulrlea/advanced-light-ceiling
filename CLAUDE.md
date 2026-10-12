# LightCeiling: notes for Claude sessions

Read `README.md` first. It covers the hardware state, signal chain, serial protocol, measured
results, gotchas and open items. This file only covers how to operate in this environment.

## Environment (Windows 11)
- **PATH:** tools were installed with winget/pip. A PowerShell session may not see them until
  PATH is refreshed:
  `$env:Path = [Environment]::GetEnvironmentVariable('Path','Machine') + ';' + [Environment]::GetEnvironmentVariable('Path','User')`
- **Python** is `C:\Users\garre\AppData\Local\Programs\Python\Python312\python.exe`; a bare
  `python` can hit the Microsoft Store stub. From Git Bash use the full path.
- **arduino-cli** is `C:\Program Files\Arduino CLI\arduino-cli.exe`. In PowerShell, arduino-cli
  writes progress to stderr, which shows up as a `NativeCommandError` even on success. Judge by
  the output (`Memory Usage on Teensy 4.1` = built), not by that record.

## Working with the board
- **Build and flash** from the repo root: `arduino-cli compile --upload --library effects Visualizer`
  (or `arduino-cli compile --upload ADC_Check`). The Visualizer sketch is what's normally flashed:
  it is also the LED ceiling firmware, so flashing anything else turns the lights off. `--library
  effects` is required because it builds `effects/`. If the upload can't find the board, its USB
  path changed: `arduino-cli board list`, then fix `default_port` in the sketch's `sketch.yaml`.
- **The lights are live:** the Teensy drives the installed ceiling. Brightness boots at 0.25; test
  with modest brightness, and only hold the strobe briefly (photosensitivity, README).
- **Serial port:** COM3 is exclusive. Close `visualizer.py`/`spectrum.py`, or the simulator's Teensy
  link (`--teensy` / *Drive the Teensy*), before running another script that opens the port or flashing.
- **Helper code:** reuse `tools/spectrum.py` for serial code: `find_port`, `open_quiet`,
  `read_exact`, `sync_to`, `read_raw`, `analyze`. Before sending commands, put the sketch in
  quiet mode (`q`) and flush input.
- **Unexpected Visualizer output:** send `i` to check params, timing, overruns,
  normalization offsets, LED frame rate and what the show is running.
- **Firmware commands:** line commands must not start with `b a q i c r` (those act at once at the
  start of a line). The command replies must stay the same as `sim/control_server.py`'s, because the
  panel and `sim/ceiling_link.py` read both alike. After changing `Visualizer.ino`'s commands, run
  the panel checks plus `main.py --link teensy`.
- **Layout:** the firmware's `ceilingGrid()` must match `sim/layouts/default.json` (strip count,
  spacing, origin, `reverse_strips`, `reverse_along`). Change both together.

## Testing with real audio
- **Audio path:** the PC headphone jack is wired into the analog front end, so audio this PC
  plays goes straight into the Teensy inputs. Generate WAVs with numpy, play with
  `winsound.PlaySound(path, SND_FILENAME | SND_ASYNC)`, and capture frames at the same time.
- **Levels:** keep generated test audio at about −20 dBFS digital. The input clamp diodes aren't
  fitted, and the user's system volume setting is unknown.
- **Windows:** `visualizer.py` opens a window on the user's screen. For automated checks use
  `--duration N`, which closes it and prints frame/draw rates. To inspect it, grab the widget
  to a PNG in the scratchpad.
- **Retesting DSP changes:** check silence (bars dark), tone band mapping, and a bass-heavy
  signal with `norm` on/off. The README has the baseline numbers.

## Simulator and effects
- **Automated checks:**
  - **Behaviour and compile errors:** `python sim/effect_check.py <effect>`, headless.
  - **Rendering:** `python sim/simulator.py --effect <name> --duration 12 --screenshot <scratchpad>/x.png`
    prints params, design numbers and compiler errors on exit; view the PNG to check it. Without
    `--duration` the window stays open on the user's screen. Use `--source silence` and
    `--set name=value` rather than editing code to test states. `--palette <name>` and
    `--color-mode N` set the colour (both tools); `effect_check.py` also presses the pad B8 trigger.
- **Real-music calibration:** `python sim/calibrate.py report` (see `calibration/README.md`). Tune
  analyzer settings with `--analyzer name=value --compare <saved>` before changing code. The band
  recordings in `calibration/bands/` come from the user's own tracks; never commit audio.
- **Drum detection work** (kicks, snares, hats, builds): measure it with `python sim/music_profile.py`
  against the DJ's library (78 tracks in `C:\Users\garre\Music\TestTracks`, already separated and
  scanned into `calibration/library/`, which git ignores). `report --analyzer-only` takes a minute and
  scores the real `lc::AudioAnalyzer`; add `--analyzer name=value --compare tech_house_baseline` to try
  a setting. The full `report` (8 min) also says what the best simple detector on each input could
  reach. Labels come from Demucs stems; only `sim/separate_stems.py` needs `.venv-labels`. After
  editing `sim/music_labels.py` run `selftest`, then `scan <folder> --relabel`. Check labels with
  `plot` (view the PNG) before blaming a detector. See `calibration/README.md`.
- **The drum models in the analyzer** (`effects/src/lc/DrumModelData.h`) are generated: change
  `sim/detector_lab.py` features or the training and re-export with `sim/export_drum_model.py`
  (venv), then rebuild, `report --analyzer-only`, and the Teensy compile check. Never hand-edit the
  header. `lc::DrumModel::computeFeatures` must stay in step with `detector_lab.features()`.
- **Track identification** (`sim/fingerprint.py`, see `calibration/README.md`): `build` caches
  fingerprints per profile in `calibration/library/fingerprints/` (3 min); `eval` takes ~25 min and
  dumps raw rows there, so change decision settings with `report <name>` instead of rerunning. Write
  results to `calibration/results/fingerprint.md`.
- **Two clocks:** audio frames (86/s) and LED frames (the layout's data limit, ~258/s by default)
  run independently in `lc::Show` and the simulator. Sources return `new_frames(t)`; the stats line
  shows `LEDs / audio / screen` rates. `sim/native/surface.cpp` draws the image and is sim-only.
- **Build failures:**
  - **Silent g++ exit** (no output, exit 127 or `0xC0E90002`): either g++ can't find its DLLs
    (native.py adds its bin dir to PATH) or Smart App Control was re-enabled. Check
    `HKLM:\SYSTEM\CurrentControlSet\Control\CI\Policy` `VerifiedAndReputablePolicyState`
    (0 = off). Changing it is the user's decision, not yours.
  - **Timing:** DLL builds take ~5–8 s.
- **Effect authoring:** follow `effects/EFFECTS_GUIDE.md`. The `render()` signature and
  `AudioFeatures` fields are documented there; update the guide when either changes.
- **PC audio:** `--source pc` captures the default output device's loopback. Anything this PC plays
  goes both into the Teensy (headphone jack) and the loopback, so both sources can be tested with
  one WAV. `sim/dsp.py` mirrors `Visualizer.ino`; change both together.
- **Portability:** effects must stay portable (no Windows/Arduino headers, no `min`/`max`/`PI`
  macros, deterministic RNG). After changing `effects/`, also run the Teensy compile check from
  the README.
- **Hot-reload testing:** run the simulator as a subprocess, edit a source file mid-run, and
  always restore the file afterwards.
- **Driving the ceiling:** `--teensy` (or *Drive the Teensy*) makes the simulator the ceiling's
  controller in place of the Potato (`sim/ceiling_link.py`; README -> Driving the ceiling). Every
  control change goes through `_tell` / `_forward_effect`. Anything that sets engine state for
  another reason (hot reload, adopting the ceiling's state) runs under `mirror_pause`, so nothing
  echoes back. To test without the window, build `Simulator` offscreen (`QT_QPA_PLATFORM=offscreen`)
  and pump events. It changes what the real lights show, so leave the ceiling as you found it.

## Control panel (Control/)
- **Checks, all headless or self-closing:** `python Control/panel/panel_check.py` (model and MIDI
  decoding), `simlink_check.py` (panel drives the simulator), `state_check.py` (the panel mirrors a
  running ceiling and survives it restarting). Run all three after touching `Control/panel/`,
  `sim/control_server.py` or the simulator's command handlers.
- **State ownership:** whoever has been up longer keeps its state. The panel pulls `hello` +
  `state` on connect; it only pushes when the device's uptime says the device restarted under it.
  `uptime` counts from when a device is *ready* (the simulator's control port opening, a Teensy's
  boot), never from process start — the two are compared directly.
- **Boot wait:** with a control port the simulator stays dark until a panel answers or
  `--control-wait` (default 1.5 s) passes; it prints `boot: dark for Xs`. Automated checks that
  expect light either talk to it first or pass `--control-wait 0`.
- **Catalog:** `Control/effect_catalog.json` is generated by `gen_catalog.py` and carries the
  `lc::catalogHash()` fingerprint. **Regenerate it after changing any effect's parameters**, or the
  panel will report "catalog is stale".
- **Labels:** the panel shows parameters by the plain-English names in `Control/panel/labels.py`
  (units come from the name's suffix). A new parameter needs an entry there, or `panel_check.py`
  fails; label sizes are fitted per screen, so keep labels short rather than hand-sizing them.
- **Another session may be working in `Control/panel/`:** check `git log` before editing, keep
  changes tight, and commit promptly.

## Controller PCB (Hardware/)
- **Read `Hardware/PCB_PLAN.md` first:** decisions, nets, pin map, designators, what was verified.
  `Hardware/PARTS_ORDER.md` has the parts and what each footprint needs.
- **The KiCad board and schematic are hand-edited now** (the user added a silkscreen graphic in
  KiCad on 2026-09-20). **Never run `gen_schematic.py`, `gen_board.py` or `route_board.py` against
  the project files again:** they rebuild from scratch and would wipe those edits. They stay as a
  record of how the design was built; use `--out` into a scratch copy if one is ever needed.
- **Check instead of trusting:** `kicad-cli sch erc`, `kicad-cli pcb drc --schematic-parity` and
  `kicad-cli pcb render` (in `C:\Program Files\KiCad\10.0\bin`) work headless. Never write to a
  KiCad file while `~<name>.lck` exists beside it (the editor has it open).
- **Enclosure:** `Hardware/enclosure/enclosure.py` (build123d, run with `.venv-cad`) writes the
  printable base/cover; `--check` tests them against dummy boards. It reads nothing from KiCad, so
  if the board's holes or edge parts move, update its parameters. See its README.
- **Assembly guide:** `Hardware/assembly/assembly_guide.py` (KiCad's `python.exe`) prints
  `LightCeiling_PCB_Assembly.pdf` from the board file via headless Edge. Drawings follow the board;
  step text and part values are hand-written in the script, so update them if a part changes.
- **After any board change** the Gerbers in `Hardware/fab/` are stale; re-export them (the commands
  are in the plan) before anyone orders.

## Conventions
- **Compatibility:** keep ADC_Check working as the diagnostic sketch, and keep the `RAW0` format
  identical in both sketches so `spectrum.py raw` works with either.
- **New tuning parameters:** add them to `Params`, `applyParams` (with limits), `handleSet`, and
  `printParams` (the `# params:` line is parsed generically by `visualizer.py`). Update the
  README parameter table too.
- **Measurements:** state results with numbers and note what was actually verified. The user
  relies on these to make hardware decisions.
