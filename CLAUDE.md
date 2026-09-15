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
- **Build and flash** from the repo root: `arduino-cli compile --upload Visualizer` (or `ADC_Check`).
  The Visualizer sketch is what's normally flashed.
- **Serial port:** COM3 is exclusive. Close `visualizer.py`/`spectrum.py` before running another
  script that opens the port.
- **Helper code:** reuse `tools/spectrum.py` for serial code: `find_port`, `open_quiet`,
  `read_exact`, `sync_to`, `read_raw`, `analyze`. Before sending commands, put the sketch in
  quiet mode (`q`) and flush input.
- **Unexpected Visualizer output:** send `i` to check params, timing, overruns and
  normalization offsets.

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

## Conventions
- **Compatibility:** keep ADC_Check working as the diagnostic sketch, and keep the `RAW0` format
  identical in both sketches so `spectrum.py raw` works with either.
- **New tuning parameters:** add them to `Params`, `applyParams` (with limits), `handleSet`, and
  `printParams` (the `# params:` line is parsed generically by `visualizer.py`). Update the
  README parameter table too.
- **Measurements:** state results with numbers and note what was actually verified. The user
  relies on these to make hardware decisions.
