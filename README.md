# LightCeiling

A stereo audio spectrum analyzer on a Teensy 4.1 that drives an LED ceiling. Line-level L/R
audio goes through an analog front end into two ADC pins. The Teensy samples both channels, runs
the FFT and band processing, runs the shared effects library on the bands and drives 600 WS2815
LEDs. Windows PC tools measure the signal, simulate the ceiling and control it.

**Status (2026-10-05):** the effects run on the installed ceiling: the Visualizer sketch is now
also the LED firmware ([LED output](#led-output-the-ceiling-firmware)), and the simulator can drive it
in place of the Potato ([Driving the ceiling](#driving-the-ceiling-from-the-simulator---teensy)).
Signal processing was verified 2026-09-15. See [Next steps](#next-steps).

```
ADC_Check/      diagnostic sketch: raw ADC + per-bin FFT, measurement output
Visualizer/     main sketch: 32 log bands, noise gate, smoothing, AGC, normalization, and the
                LED ceiling firmware (effects/ on the bands, 5 OctoWS2811 outputs, panel commands)
effects/        portable C++17 LED layout + effects library (Arduino library layout),
                shared by future Teensy LED firmware and the simulator
  EFFECTS_GUIDE.md  how to write an effect (start here to design effects)
  examples/CompileCheck/  sketch for the Teensy compile check
  examples/Benchmark/  on-board effect timing with synthetic audio (tools/benchmark.py runs it)
sim/
  simulator.py  LED ceiling simulator: layouts, diffuser model, effects, power/timing numbers
  ceiling_link.py  drives the Teensy LED firmware from the simulator (in place of the Potato)
  native.py     builds effects/ into a DLL with g++ and wraps its C API (hot reload)
  native/       lc_capi.cpp: the C API the DLL exports
  render.py     diffuser / bare-LED light model -> sRGB image
  sources.py    band sources: synthetic music, live Teensy, PC audio loopback, recordings
  dsp.py        numpy port of the Visualizer band processing (for the PC audio source)
  music_profile.py  music library profile: drum labels from stems, detector scores (calibration/README.md)
  fingerprint.py  track identification by audio fingerprint, evaluated on the library (calibration/README.md)
  music_labels.py   its labelling rules; separate_stems.py makes the Demucs stems (runs in .venv-labels)
  calibrate.py  effect and analyzer metrics on segments of real tracks (calibration/README.md)
  presets.py    effect presets
  presets/      saved effect presets (JSON; created on first save)
  effect_check.py  headless effect test: silence, music, fade-out, frame rates, render time
  layout.py     layout JSON loading and derived numbers
  layouts/      one JSON file per room design (two examples plus your own saved layouts)
tools/
  spectrum.py   measurement tool (raw capture + numpy analysis, ADC_Check live plots)
  visualizer.py live bar display + keyboard tuning for the Visualizer sketch (pyqtgraph)
  requirements.txt
Control/        control panel (Le Potato + MPK mini mk3), in planning
  PANEL_PLAN.md   architecture, control mapping, screen layout, milestones
  MPK_MINI_3.md   controller program, measured MIDI behaviour, restore steps
captures/       CSVs written by `spectrum.py raw` (not tracked)
recordings/     band recordings saved from the simulator (created on first recording)
```

---

## Hardware

Building your own: [BUILD_GUIDE.md](BUILD_GUIDE.md) (parts, controller, firmware, first light) and
[Hardware/STRIP_ASSEMBLY.md](Hardware/STRIP_ASSEMBLY.md) (conduit, channel, strip wiring, wire sizing).

Parts and cost: [BOM.md](BOM.md) (one 20 m installation, paid vs. retail, custom PCB estimate).

Controller PCB (schematic and routed board done, not yet ordered): [Hardware/PCB_PLAN.md](Hardware/PCB_PLAN.md)
has the decisions, nets, Teensy pin map and the KiCad project and library in `Hardware/kicad/`.

### Front end (per channel; L → pin 14 / A0, R → pin 15 / A1)

```
jack tip ──┬── C1 1µF film ──┬── R3 10k ──┬──┬── Teensy A0
           │                 │            │  │
          R1 100k           R2 100k      C2  D1/D2 BAT54S
           │                 │           1nF  (to 3.3V / GND)
          GND              VBIAS          │
                                         GND
VBIAS = 3.3V ── RB1 10k ──┬── RB2 10k ── GND      (shared by both channels)
                          └── CB 10µF ── GND
```

- **C1 + R2:** high-pass corner ≈ 1.6 Hz. **R3 + C2:** low-pass ≈ 16 kHz (the anti-alias filter).
- **DC bias at the pin:** 1.65 V, fed through ≈ 115 kΩ (R2 + R3 + divider).
- **Full scale:** ±1.65 V around the bias, so a 0 dBFS sine is ≈ 1.17 Vrms at the input.

**As built (2026-09-15):**
- **D1/D2 are NOT fitted.** Nothing clamps the pins; R3 is the only thing limiting current into the
  i.MX RT's internal ESD diodes. Keep inputs at line level (≲ 1 Vrms) and watch for `CLIPPING`.
- **C2 is NOT fitted.** There's no anti-alias filter, so content above ~22 kHz folds back
  into the audio band.
- **Ground fix:** jack ground, R1, divider and CB now all go to Teensy GND. An earlier wiring
  error (ground soldered to the left input, headphone ground not tied to the board)
  caused a dead L channel and a ~55 mV bias offset.
- **Current input:** this PC's headphone jack.

### Teensy
- Teensy 4.1 on USB. With a serial sketch running it enumerates as **COM3**.
- The factory blink program enumerates as RawHID (VID 16C0, PID 0486), with no COM port.
- The first upload from the factory program rebooted into the bootloader automatically.

---

## Toolchain setup (reproducing on a fresh Windows PC)

**MIDI controller presets:** `Start-Control-Panel.cmd` lets you choose the original
MPK mini MK III or the MPK mini IV before opening the panel. See
[MK IV setup and wheel mappings](Control/MPK_MINI_IV.md). The command-line selector is
`--controller mk3|mk4`; the default remains MK III.

**Individual strip testing:** the simulator's **Strip troubleshooting** controls can
light one physical strip at a time through **Drive the Teensy**, with red/green/blue/white
and a separate modest test brightness. See [strip troubleshooting](sim/STRIP_TEST.md).

```powershell
winget install --id ArduinoSA.CLI -e --source winget
winget install --id Python.Python.3.12 -e --scope user
# open a new terminal (or refresh PATH) so both commands are found
arduino-cli config init
arduino-cli config set board_manager.additional_urls https://www.pjrc.com/teensy/package_teensy_index.json
arduino-cli core update-index
arduino-cli core install teensy:avr          # verified with 1.62.0
python -m pip install --user -r tools/requirements.txt
# for the simulator's effect DLL (a Windows-targeting compiler; the Teensy toolchain only builds ARM)
winget install --id BrechtSanders.WinLibs.POSIX.UCRT -e --source winget
```

**Smart App Control:** Windows 11 blocks unsigned native code when Smart App Control is on,
which stops both WinLibs `g++` and any locally built DLL. You can confirm it from the
CodeIntegrity event log (`0xC0E90002` / event 3077). On this PC it was turned off on 2026-09-15
so the simulator can build effects. `sim/native.py` finds WinLibs `g++` under
`%LOCALAPPDATA%\Microsoft\WinGet\Packages` even when it isn't on PATH, and puts its `bin`
folder on PATH for the build, since g++ fails silently without its own DLLs.

- **Teensy core:** installs to `%LOCALAPPDATA%\Arduino15\packages\teensy\hardware\avr\1.62.0`.
  Its bundled `ADC` (v9.1) and CMSIS-DSP (`arm_math.h`, linked as
  `libarm_cortexM7lfsp_math`) are all the sketches need; there are no external libraries.
- **Python:** installs to `%LOCALAPPDATA%\Programs\Python\Python312`. A bare `python` in an old
  shell may hit the Microsoft Store stub instead.

### Run the simulator on Windows

Use a Windows Python environment separate from any Linux `.venv` copied with the project:

```powershell
py -3.12 -m venv .venv-windows
.\.venv-windows\Scripts\python.exe -m pip install -r tools/windows-simulator-requirements.txt
.\Start-Simulator.cmd
```

The simulator finds WinLibs installed by winget, or a portable compiler under
`sim/build/winlibs/mingw64`. It builds the effects automatically. Start with synthetic audio;
select **PC audio** in the source selector to visualize this PC's output.

### Build and flash

Run from the repo root. Each sketch has a `sketch.yaml` with FQBN `teensy:avr:teensy41`
and default port `usb:0/140000/0/2`.

```powershell
arduino-cli compile --upload --library effects Visualizer
arduino-cli compile --upload ADC_Check
```

The Visualizer uses the effects library in `effects/`, which arduino-cli only finds when named with
`--library effects`. Flashing needs COM3 free: close the simulator's Teensy link (or untick it) first.

- **Default port:** it's the physical USB path, so it changes if the board moves to another
  USB port. Find it with `arduino-cli board list`.
- **If upload can't reboot the board:** press the button on the Teensy.

---

## ADC_Check (diagnostic sketch)

- **Sampling:** both channels at 44,117.6 Hz, 12-bit, **no ADC averaging**.
- **Analysis:** a Hann-windowed 2048-point FFT (21.5 Hz bins) per channel.
- **Text output:** DC (counts and volts), min/max, a `CLIPPING` flag, AC rms, peak frequency
  (parabolic interpolation, sub-bin), peak dBFS, and SINAD.
- **Use it for:** checking bias, levels, frequency accuracy and noise.
- **Boot mode:** text.

## Visualizer (main sketch)

Same capture as ADC_Check but with **4× ADC hardware averaging**. Every **512 samples
(11.6 ms, 86.2 frames/s)** it takes the latest 2048 samples per channel and runs:

1. **FFT → 32 log-spaced bands, 43 Hz – 16 kHz.** Band power is the sum of bin powers,
   normalized so a full-scale sine = 0 dB. Band edges are forced to at least one bin wide,
   so bands 0–10 (43–258 Hz) are single 21.5 Hz bins. That's a limit of the 2048-sample
   window: one bass tone lights 2–4 adjacent bars.
2. **Noise gate:** subtract `GATE` (2) × a per-band noise floor. The floor comes from `c`
   calibration (2 s of silence, stored in EEPROM), or a built-in default if uncalibrated.
3. **Per-band normalization** (optional, `norm`):
   - **Averaging:** each band's long-term power (L+R combined, `normtime` seconds) is pulled
     toward the across-band mean.
   - **Boost cap:** +15 dB.
   - **Protecting silence:** bands with no content above the gate never count as the loudest
     band, and averages fade 20 dB/s in silent frames.
   - **AGC floor:** −40 dBFS normally. It moves down by the loudest content band's offset,
     so heavily cut bass isn't mistaken for near-silence.
4. **Smoothing in dB:** exponential attack/release per band. Levels are clamped 6 dB below
   the display's dark end, so `release` alone sets how fast bars fall.
5. **AGC:** `ref = max(loudest smoothed band, ref − 6 dB/s)`, never below the AGC floor.
   Changing `norm` or `defaults` resets the AGC so it re-acquires immediately.
6. **Output mapping:** `v = clamp((level − (ref + 3 − range)) / range, 0, 1) ^ gamma`, sent as 0–255.

**Boot mode:** ASCII bars.

### Tuning parameters (runtime; kept over a reboot only after `save`)

| Name | Default | Limits | Plain meaning | Lower | Higher |
|---|---|---|---|---|---|
| `range` | 30 dB | 6–80 | Loudness span from dark to full | more contrast | flatter |
| `gamma` | 1.5 | 0.25–6 | Contrast curve (1 = linear in dB, ~4 ≈ linear magnitude at range 40) | fuller bars | peaks pop |
| `attack` | 10 ms | 1–500 | How fast bars rise | snappier | softer |
| `release` | 120 ms | 12–2000 | How fast bars fall | crisp/flickery | smooth/floaty |
| `norm` | 0 (off) | 0–1 | Even out bands (tame constant bass, lift constant quiet bands) | true spectrum | all bands lively |
| `normtime` | 4 s | 0.5–60 | Averaging window for `norm` | adapts per section | steady per song |

Compile-time constants worth knowing are at the top of `Visualizer.ino`: `ADC_AVERAGING`, `HOP`,
`NUM_BANDS`, `F_LOW/F_HIGH`, `GATE`, `REF_MIN_DB`, `REF_DECAY_DB_PER_S`, `HEADROOM_DB`,
`NORM_MAX_BOOST_DB`. Changing `NUM_BANDS` or `ADC_AVERAGING` changes `CAL_MAGIC`, which
throws away the stored calibration (recalibrate).

### LED output (the ceiling firmware)

Built 2026-10-05. The same sketch runs the effects library on its own bands and drives the
installed strips, so there is one firmware to flash and every PC tool above still works with it.

- **Two clocks, as in the simulator:** every band frame (86/s) goes to `lc::Show::pushAudio` as
  0–1 levels plus the AGC reference. Whenever the previous LED frame has finished going out,
  `Show::render` draws the next one and `OctoWS2811` sends it.
- **Layout:** the installed ceiling ([Installed strips](#next-steps)), the same as
  `sim/layouts/default.json`: 10 × 2 m strips, 30.5 cm apart and centred in a 366 cm room. Pins
  `{26, 27, 25, 24, 28}`, 120 LEDs per output, **RGB** order. Strip 0 is on the right and each
  strip starts at the bottom of the simulator's picture (`reverse_strips`, `reverse_along`, not
  serpentine), so what the simulator draws is what the ceiling shows. The layout is fixed in
  `ceilingGrid()`; change it there and in the layout JSON together.
- **Commands:** the control panel's whole contract (below): effect selection, effect parameters,
  brightness, strobe, palette and colour mode, trigger, `list`, `hello`, `state`, `save`. Replies
  match `sim/control_server.py`, so the panel and the simulator treat the Teensy and the simulator
  alike.
- **Saved state:** `save` writes the effect, every effect's parameters, brightness, colour
  settings, strobe rate and the six sound settings to EEPROM (from address 1024; the noise
  calibration stays at 0). The ceiling boots into it. Effect parameters are only restored into a
  build with the same catalog fingerprint; after effects change, the rest still loads. The strobe
  always boots off.
- **Booting:** dark until a panel speaks, or 1.5 s after power-on (2.5 s if a program has the port
  open but stays silent), then the saved state. `hello` reports `waiting 1` until then.
- **Brightness:** 0.25 until a panel or the saved state sets it.
- **Power limit:** a frame whose estimated draw is over 230 W (the simulator's estimate,
  0.3 W per LED at full white, against the installed 230 W supply) is scaled down to it. `i` counts those
  frames. The estimate comes from a strip listing; measure the real draw before trusting it.
- **Pin 32** is driven low: it enables the level shifters on the controller PCB and does nothing
  without it.

**Measured 2026-10-05** on the installed ceiling (`i` after 2.5 s on each effect, room quiet):

| | Result |
|---|---|
| LED frames | 172–231/s (data limit 258/s): Kick rush, Pulse and Solid fastest; Sparkle 172, Aurora 188, Bass ripple 191 |
| Effect render per LED frame | avg 230–1030 µs (max 1064 µs, Sparkle), including the copy to OctoWS2811 |
| Audio per band frame | 2.3 ms avg, 3.3 ms max of the 11.6 ms budget. 1.6 ms of that is the effects' analyzer: the learned kick/snare/hat models added after the benchmark below |
| ADC overruns | 0 across all 19 effects |
| `save` | about 1.3 kB to EEPROM |

---

## Serial protocol

USB serial (baud ignored). All multi-byte binary values are **little-endian**. Text lines from the
Teensy start with `# `.

### Visualizer commands
| Send | Effect |
|---|---|
| `b` | binary band stream (`BND1` every frame) |
| `a` | ASCII bar lines, ~15/s (boot default) |
| `q` | quiet |
| `i` | info block (see below) |
| `c` | calibrate noise floor: input must be silent for ~2 s. Saved to EEPROM. The flash write causes a one-time ~10-sample overrun |
| `r` | one `RAW0` capture |
| `set <name> <value>\n` | set a tuning parameter; replies `# params: ...` (also interleaved with `b` frames) |
| `set defaults 0\n` | restore default tuning |
| `effect <index\|name>\n` | select an effect; replies `ok effect N name` and `# report palette N` |
| `set fx.<param> <value>\n` | a parameter of the selected effect, clamped and snapped; replies `ok fx.<param> <applied>` |
| `set brightness\|strobe\|strobe_bpm\|palette\|color_mode\|color_cycle_s <value>\n` | master brightness 0–1, strobe overlay, colour (as the simulator's control port) |
| `trigger <1\|0> [velocity]\n` | the selected effect's pad B8 trigger |
| `list\n`, `hello\n`, `state\n` | describe everything, who is running, live values (formats in `sim/control_server.py`) |
| `save\n` | store the live state in EEPROM; the ceiling boots into it |
| `ping\n` | `ok` |

The letters `b a q i c r` act at once when they start a line, so a line command can never start
with one of them. Line commands reply `ok ...` or `err ...`; the sound settings keep their
`# params:` reply, which `tools/visualizer.py` reads.

Info block lines:
- `# Visualizer ...`: configuration
- `# conversion ...`: ADC timing, overruns, calibration state
- `# per frame: ...`: processing and serial-write µs, dropped frames, and the effects' analyzer µs
- `# leds: ...`: LED frame rate, render µs (the max resets on each effect change), power-limited frames, how long the boot stayed dark
- `# show: ...`: effect, brightness, palette, colour mode, strobe, whether the state is saved
- `# params: range=.. attack=.. release=.. gamma=.. norm=.. normtime=..`
- `# norm_offsets_db: <32 values>`: current normalization offsets (useful for debugging)
- `# bands_hz: <33 edges>`: band edges in Hz; the PC tools read this

### ADC_Check commands
`t` text summary ~4/s (default), `b` `SPEC` stream, `r` one `RAW0` capture, `q` quiet, `i` info.

### Binary frames
| Magic | From | Layout after the 4-byte magic |
|---|---|---|
| `BND1` | Visualizer | `u8 nbands` (32), `i8 agc_ref_dBFS`, `u8[nbands]` L, `u8[nbands]` R (0–255). Dropped if the USB buffer is full |
| `RAW0` | both | `u16 n` (2048), `f32 fs`, `u16[n]` L, `u16[n]` R (12-bit counts, consecutive samples) |
| `SPEC` | ADC_Check | `u16 bins` (1024), `f32 fs`, `f32[bins]` L, `f32[bins]` R (per-bin sine-amplitude dBFS) |

---

## PC tools

| Command | Works with | Purpose |
|---|---|---|
| `python tools/visualizer.py` | Visualizer | Live bars (L up, R down), ~85 drawn/s. Title shows params, AGC ref, received and drawn rates |
| `python tools/visualizer.py --duration 10` | Visualizer | Same, closes after 10 s and prints the rates (for automated checks) |
| `python tools/spectrum.py raw [--no-plot]` | both | Capture 2048 raw samples/channel: DC, range, fundamental, SINAD, THD, ENOB; saves CSV to `captures/` |
| `python tools/spectrum.py text` / `live` | ADC_Check only | Text summaries / live per-bin spectrum (matplotlib) |

Only one program can hold COM3 at a time. Both tools auto-detect the Teensy by USB VID 0x16C0,
or take `--port COMx`.

`visualizer.py` keys: ↑/↓ range, `[`/`]` gamma, ←/→ release, `,`/`.` attack, `n` normalization
on/off, `-`/`=` normtime, `d` defaults, `c` calibrate.

---

## LED effects library (`effects/`)

Plain C++17 with no Arduino or Windows APIs, packaged as an Arduino library, so the same files
build for the Teensy and for the simulator's DLL.

- **Layout** (`lc/Layout.h`): parallel strips on a grid (`GridConfig`: strip count, LEDs per strip,
  pitch, spacing, origin, axis, serpentine, outputs, `reverseStrips`, `reverseAlong`).
  - **Wiring order:** LED index = wiring order (strip 0 first). Strip 0 is normally at the low-x
    (vertical strips) or low-y edge and each strip starts at its low end; `reverseStrips` and
    `reverseAlong` start from the other side or end instead. They change only which index sits
    where, never what an effect looks like.
  - **Positions:** each LED has an x/y position in cm, its strip, its index along the strip, and its data output.
  - **Outputs:** whole strips are split evenly between them.
- **Effect** (`lc/Effect.h`): `render(layout, audio, features, ctx, Rgb* out)` fills linear-light
  colors (1.0 = channel fully on).
  - **Coordinates:** effects work in cm, not LED numbers, so they run on any layout.
  - **Parameters:** each effect owns self-describing `Param`s (name, description, range,
    default, step), so UIs build their controls automatically.
- **Audio input:** `AudioFrame` carries the Visualizer's processed band levels (0–1).
  `AudioAnalyzer` (`lc/AudioFeatures.h`) derives shared cues from them once per frame, so every
  effect uses the same beat detection:
  - **Energy:** level, bass/mid/treble (split at 250 Hz and 4 kHz) and how fast each is rising.
  - **Change:** per-band and total flux.
  - **Hits:** onsets and bass hits, with time since the last of each.
- **BandNormalizer** (`lc/BandNormalizer.h`): optional per-band normalization for effects. Bands that
  are quiet on average are lifted toward the loudest band (up to 8x), so a song's fixed spectral tilt
  matters less and treble detail shows. The loudest band is unchanged, so nothing gets dimmer.
  `Spectrum bars` exposes it as `normalize` / `normalize_time_s` (off by default).
- **Strobe** (`lc/Show.h`): a manual overlay on top of whatever effect is playing — the whole
  ceiling flashes white for 15% of each beat and is fully off in between (black and white only, the
  effect doesn't show through), timed from
  `timeS` so it matches at any frame rate. The control panel holds pad A5 and sets the rate with
  knob K1. **Safety:** flashing light can trigger photosensitive seizures, most often at
  3-30 Hz. The rate goes to 1000 BPM (16.7 Hz) by choice, for build-ups, which is inside that range;
  it is only ever a held control, and `kMaxStrobeBpm` is a one-line change. Above ~300 BPM a flash
  is shorter than a frame, so each beat is guaranteed one lit frame followed by a dark one.
- **Show** (`lc/Show.h`): owns the layout, analyzer, selected effect and color buffer. The simulator's
  DLL uses it, and the Teensy LED firmware should too, so both run identical code.
- **Colour** (`lc/Palette.h`, `Show`): effects take colours from `ctx.palette` instead of choosing
  hues. 25 palettes: ten multi-colour (the MPK's black keys) and fifteen colour families (white
  keys). `Show` keeps the global palette, fades changes over 0.6 s, and applies a colour mode on
  every effect change: **defaults** (each effect starts in its signature palette, like Lava or Fire,
  or Rainbow if it has none, so a key press only lasts until the next effect change),
  **hold**, **random** or **cycle** (next palette every `color_cycle_s`). A key press always
  recolours what is running.
- **Manual trigger** (`Show::setTrigger`): pad B8 on the panel. Effects with a `triggerLabel()` get
  press, release and hold in `RenderContext`, each edge on exactly one LED frame. Every effect but
  Spectrum bars and Wiring test has one.
- **Helpers for effects:** `StripGrid` (strips as cells in space, sub-LED streaks) and `Rng`,
  `BeatClock` (a `bpm` knob with kick sync), and `Noise` (value noise).
- **Two clocks:** `Show::pushAudio()` takes each analysis frame (86/s) and runs the analyzer;
  `Show::render()` draws an LED frame from the latest audio, as often as the data outputs allow.
  One-shot events (onset, bass hit) are delivered on exactly one LED frame, so detection no longer
  depends on the LED rate. `render(audio, ...)` still does both at once (lock-step) for tools.
- **Output:** `toBytes()` quantizes to 8-bit LED values with master brightness.
- **Adding an effect:** see [effects/EFFECTS_GUIDE.md](effects/EFFECTS_GUIDE.md). Copy the `Pulse`
  template and register it in `lc/Effects.cpp`.

Effects in registry order, which is also the control panel's bank A pages (six pads each). The
order was set on 2026-09-16, before any firmware used the numbers; append new effects from here on.

| # | Effect | Pad B8 | What it does |
|---|---|---|---|
| | **Page 1: warm-up, cool-down, house lights** | | |
| 0 | Solid | Bump | Steady palette wash; optional spread across the room, drift, breathing and loudness lift. Plays in silence |
| 1 | Aurora | Surge | Slow folding ribbons of colour from value noise. Signature palette Aurora. Plays in silence |
| 2 | Lava | Heat | Metaball blobs drift, merge and split over a dim glow; bass swells them. Signature palette Lava. Plays in silence |
| 3 | Rainbow flow | Jump | Palette gradient across the room, scrolling smoothly or stepping once per beat (`bpm`). Signature palette Rainbow. Plays in silence |
| 4 | Rain | Downpour | Drops streak along the strips; treble and hits add more, a drizzle continues in silence |
| 5 | Fire | Flare | Heat simulation per strip rising from one end or both; bass feeds it. Signature palette Fire. Plays in silence |
| | **Page 2: groove** | | |
| 6 | Pulse | Flash | Template effect: brightness follows loudness, flashes on onsets, colour moves along the palette with bass vs. treble, optional edge fade |
| 7 | Sparkle | Burst | Random twinkles: treble sets a steady spawn rate, onsets add bursts; holding the pad keeps a shower going |
| 8 | Spectrum bars | – | Bands side by side across one axis; bars grow from the centre line of the other. Mirror mode puts bass in the middle with L/R on either side. `normalize` evens out the bands |
| 9 | Waterfall | Marker | Scrolling spectrogram: each strip a band range, history flowing along it; the pad drops a marker line in |
| 10 | Stereo collide | Clash | Left and right push in from opposite ends by loudness and flare where they meet; kicks send waves |
| 11 | Beat tiles | Tile | Disco-floor tiles: each kick lights a few random tiles that fade; taps light tiles by hand |
| | **Page 3: peak time** | | |
| 12 | Bass ripple | Ring | `bassRise` above its threshold launches expanding rings; `mid` sets a dim wash |
| 13 | Chase | Reverse | Bars chase across (or along) the strips at the `bpm`: sweep, bounce, centre-out or fill; kicks punch. Plays in silence |
| 14 | Tunnel | Pulse | Rectangles or circles rush into the centre at the `bpm`; kicks shove them out. Plays in silence |
| 15 | Build & drop | Drop | Hold to build (light closes in, glitter speeds up), release to drop (burst, then blocks and shockwaves on kicks). `auto_drop` also follows the bass dropping out and returning |
| 16 | Kick rush | Rush | Dark until a kick sends a fast white bar down the length of every strip at once, brighter for harder kicks (`threshold` limits it to harder kicks; `tint` for palette colour) |
| 17 | Bounce roll | Roll | Kicks shoot curved waves across the strips, alternating direction; a smoothed estimate of the bass note steers the colour and a dim glow column, so rolling basslines slide them |
| | **Page 4: diagnostics** | | |
| 18 | Wiring test | – | Comet runs through LEDs in index order, colored by data output; strip starts green, ends red |
| | **Added 2026-12-04: beat-synced builds** | | |
| 23 | Kick stack | Add | Each kick drops a bar from the far end of the strips; it falls and stacks at the near end until the ceiling is full (`bars`), pulses on each kick for `hold_kicks` kicks (default 4), then each kick drops the bottom bar out of the near end, so it empties from the end it started at; the stack fades out after 6 s without kicks |
| 24 | Snake | Turbo | A snake winds up one strip and down the next, back and forth across the ceiling, at the `bpm` (kept in time by kicks, which also shove it forward). It grows until the ceiling is full, then its tail clears the same path and the next one starts from the other side. `length_strips` > 0 makes it a fixed-length snake that bounces end to end. Plays in silence |

**Teensy compile check:** the library compiles cleanly for the Teensy 4.1 with all warnings on
(verified 2026-09-16 with all 17 effects; still clean with 19 on 2026-10-05: 76 kB code, 45 kB RAM1 variables).
The Visualizer sketch runs it on the ceiling ([LED output](#led-output-the-ceiling-firmware)).
Run from the repo root:

```powershell
arduino-cli compile --fqbn teensy:avr:teensy41 --library effects --warnings all effects/examples/CompileCheck
```

It should end with the Teensy memory usage and no warnings.

**Effect timing on the board:** `effects/examples/Benchmark` generates a synthetic 150 BPM track on
the Teensy, runs it through the Visualizer's FFT and band processing and `lc::Show` on the real
two clocks (audio 86/s, LED frames 258/s), holds the pad B8 trigger for part of each run, and times
every effect. No audio board needed. It replaces the Visualizer sketch until reflashed.

```powershell
arduino-cli compile --upload --fqbn teensy:avr:teensy41 --library effects effects/examples/Benchmark
python tools/benchmark.py --out effects/benchmark_teensy41.txt
```

Measured 2026-09-16 (`effects/benchmark_teensy41.txt`; LED data output not included):

| Layout | Effect render, avg per frame | Slowest frame (render + audio due on it) | Frame period |
|---|---|---|---|
| 600 LEDs (default, 10 × 2 m) | 110–780 µs (Kick rush fastest; Sparkle, Bass ripple, Aurora slowest) | 2.6 ms (Sparkle burst) | 3.88 ms |
| 1200 LEDs (20 × 2 m) | 220–2140 µs | 4.3 ms (Sparkle burst: would miss a frame) | 3.88 ms |

Audio processing measured 639 µs per audio frame (matching the Visualizer's own 0.65 ms), and the
effects' shared analyzer 5 µs. That was before the learned drum models: on 2026-10-05 the analyzer
measured 1.6 ms per audio frame in the Visualizer sketch, and the effect renders there include
OctoWS2811's interrupt load (see [LED output](#led-output-the-ceiling-firmware)).

**Music library profile** (`sim/music_profile.py`, `sim/music_labels.py`, `sim/separate_stems.py`):
the tool for designing and tuning drum detection. It labels the kicks, snares/claps, hats and bass
notes of a whole music library from source-separated stems (Demucs, in its own `.venv-labels`
environment), keeps every track as the Teensy would see it, and scores the real analyzer and a
family of simple detectors against the labels, on the levels the analyzer gets today and on two
inputs it could be given instead (the band powers before smoothing, and a short 12 ms FFT). Workflow,
label rules, what the numbers mean and the results so far:
[calibration/README.md](calibration/README.md#library-profile-simmusic_profilepy).

**Track identification** (`sim/fingerprint.py`): groundwork for an auto mode that knows which track
is playing. Shazam-style landmark fingerprints computed from the Teensy's own FFT frames, matched
against the library under DJ-style speed changes, EQ and blends. Measured 2026-09-18 on the 78-track
library: clean audio identifies in 1.5 s (median), no wrong answers and no false positives on unknown
tracks; key-locked tempo changes take 5–7 s and miss 22–47%; the database is 155 kB per track.
Method, tables and what they mean for the Teensy vs. the Potato:
[calibration/README.md](calibration/README.md#track-identification-simfingerprintpy) and
[calibration/results/fingerprint.md](calibration/results/fingerprint.md).

**Learned drum detection** (`effects/src/lc/DrumModel.*`, `sim/detector_lab.py`, `sim/export_drum_model.py`):
`lc::AudioAnalyzer` runs three boosted-tree models (kick, snare/clap, hat) on the band levels, trained
on that library and exported as a generated header; `bassHit` now comes from the kick model
(`AnalyzerTuning::kickModel` switches back to the `bassRise` rule). Out of fold on the library: kick
F1 0.95 (was 0.85), hat 0.94, snare 0.71 at ~46 ms. Numbers and caveats in
[calibration/results/classifier_trees.md](calibration/results/classifier_trees.md).

**Calibration against real music** (`calibration/`, `sim/calibrate.py`): segments of real tracks,
imported through `sim/dsp.py` into band levels plus reference kick and beat labels taken from the raw
audio (no audio is stored). `report` measures the analyzer (bass-hit precision, recall and latency
against the kicks, onset twitchiness, feature spread) and every effect (brightness, contrast, dark or
pinned time, jitter, how well it follows kicks, consistency across tracks); `sweep` searches the
analyzer's kick settings, which are `lc::AnalyzerTuning` values settable through the C API without a
rebuild; `suggest` proposes groove and build-and-drop segments from whole tracks. See
[calibration/README.md](calibration/README.md).

**Headless effect test:** `python sim/effect_check.py <effect name>` (`--list`, `--layout`,
`--set name=value`, `--palette name|index`, `--color-mode 0-3`). It builds the DLL and renders the
effect without a window:
- **Scenarios:** 3 s of silence, 8 s of synthetic music, the fade after the music stops, and the music
  at 55/86/250 LED frames/s with audio at 86/s. Onsets and bass hits must match across LED rates.
- **Trigger:** for effects with one, the music again with pad B8 pressed at 2 s and released at 3 s,
  compared LED by LED with an untouched run.
- **Reported:** brightness, LEDs above 10%, power, onsets and bass hits per second, and render time.
  Peak power is checked against 80% of full white.
- **Checks:** PASS/WARN for each. For example, Spectrum bars warns in silence because of its
  intentional 2% floor glow. Effects that declare `playsInSilence()` are checked for glowing in
  silence instead of going dark.

## Simulator (`sim/`)

```powershell
python sim/simulator.py                                   # synthetic 120 BPM music, default layout
python sim/simulator.py --source teensy                   # live bands from the Visualizer sketch
python sim/simulator.py --source pc                       # this PC's audio output, processed like the Teensy
python sim/simulator.py --source silence --effect Pulse --set base=0.8   # nothing playing; override a parameter
python sim/simulator.py --source recordings/rec_x.npz     # replay a recording
python sim/simulator.py --layout sim/layouts/20m_spread_10x2m_30cm.json --effect "Bass ripple"
python sim/simulator.py --duration 12 --screenshot shot.png  # automated check: run, save window, exit
python sim/simulator.py --control-port 5051                # accept control panel commands (localhost)
python sim/simulator.py --control-port 5051 --control-wait 0   # ...and don't wait for a panel at start
python sim/simulator.py --teensy                          # drive the ceiling in place of the Potato
python sim/simulator.py --teensy --control-port 5051      # ...and relay a panel (main.py --link sim) to it
```

### Driving the ceiling from the simulator (`--teensy`)

With **Drive the Teensy** ticked (the *Ceiling* box, or `--teensy`), the simulator does the
Potato's job: everything changed in the window goes to the LED firmware as the panel's commands.
That covers the effect, its parameters and presets, brightness, strobe, palette, colour mode,
trigger and sound settings. `sim/ceiling_link.py` holds COM3 and carries both directions on the one
connection: commands out (coalesced and sent at most 60 times a second, as the panel's
`TeensyLink` does), replies and `BND1` band frames back. The audio source becomes *Teensy (live)* from
that stream, so the window renders the same effect from the same bands and mirrors the ceiling.

- **Relaying a panel:** with `--control-port` as well, a panel driving the simulator also drives
  the ceiling, since its commands go through the same controls. `save` from the panel (pad B7
  hold) is passed on to the Teensy.
- **Who keeps their state on connect:** whoever has been up longer, as between the panel and the
  ceiling. Started against a running ceiling, the window shows what it is running; a Teensy that
  was just flashed or plugged in gets the window's state. `--effect` on the command line always
  goes to the ceiling. **Show its state** and **Send this state** do either by hand, and
  **Save on Teensy** stores the live state in its EEPROM.
- **Sound settings** go to the Teensy, which runs the real DSP; the *Teensy audio processing* box
  shows them.
- **Colour:** in random colour mode the simulator picks the palette and tells the ceiling, so both
  show the same one. In cycle mode the two step on their own clocks and may be a moment apart.
- **Hot reload** doesn't resend anything. If the effects in `effects/src` no longer match the
  firmware (the catalog fingerprints differ), the box says to reflash.
- **Flashing** needs the port: untick the box, flash, tick it again. The fresh Teensy is younger,
  so it gets the window's state back.
- **Verified 2026-10-05** on the ceiling: adopting a ceiling that had been running for 15 minutes;
  a panel's commands on the control port (effect, `fx.bpm`, palette, brightness, `range`,
  strobe rate, trigger) all arriving on the Teensy; and the window's effect, a tuned parameter and
  brightness restored to a freshly flashed Teensy on reconnect.

- **Automated runs:** `--duration` runs, saves the screenshot and exits, printing the effect's parameters, the design numbers, and any compiler errors.
  The first build takes ~5–8 s before anything renders, so use `--duration 12` or more.

- **Control socket (`--control-port`):** accepts the same text commands the control panel sends to
  the Teensy (`effect`, `set fx.<param>`, `set brightness`, `list`), so the panel and its MPK
  mapping can be tested against real effects without the ceiling. See
  [sim/control_server.py](sim/control_server.py). It binds to localhost; `--control-host 0.0.0.0`
  also accepts the panel from another machine, which is unauthenticated, so only on a trusted
  network (an SSH tunnel avoids opening the port at all). `set range/gamma/...` works only with
  `--source pc`, which runs the same DSP.
  - **Strobe:** `set strobe 0|1` and `set strobe_bpm` drive the real overlay (below); the simulator
    also has its own Strobe controls in the Effect panel.
  - **Colour and trigger:** `set palette`, `set color_mode`, `set color_cycle_s` and
    `trigger 1 [velocity]` / `trigger 0`. The Effect panel has the same: a palette picker, the mode,
    the cycle time, what is showing, and a hold-to-fire trigger button. `effect` replies with
    `# report palette N`, because random colour mode picks a palette by itself.
    `--palette` and `--color-mode` set them at start.
  - **`list`** describes effects, parameters, units, descriptions, the audio source and whether
    sound settings are live, so the panel can build its pages from a running ceiling. Sound
    settings sent while another source is running are stored and applied if PC audio is selected.
  - **`hello` and `state`** carry who this is and what it is running: the **catalog fingerprint**
    (`lc::catalogHash()`), a **session id** that changes on every restart, the **uptime since the
    device was ready**, and whether it is still waiting for a panel. Whoever has been running
    longer keeps its state: a fresh panel adopts the ceiling, a restarted ceiling gets the panel's
    state back. See
    [PANEL_PLAN.md → Keeping the two in step](Control/PANEL_PLAN.md#keeping-the-two-in-step-built-2026-09-15).
  - **`save`** is refused (saved state belongs to the Teensy), or passed on to it while driving the ceiling. See
    [PANEL_PLAN.md → What the panel sends](Control/PANEL_PLAN.md#what-the-panel-sends-and-what-has-to-implement-it).

- **Hot reload:** saving any file in `effects/src/` or `sim/native/` rebuilds the DLL (~5–8 s)
  and reloads it without restarting. Effect selection and parameter values carry over.
  Compile errors appear in the panel while the previous build keeps running.
  Each build gets a unique DLL name because Windows locks loaded DLLs; old ones are deleted.
- **Boot behaviour with a control socket:** the simulator starts **dark until a panel answers**,
  or `--control-wait` seconds pass (default 1.5), then runs its own state — the shape the Teensy
  will use. The wait exists only so a panel that is already running can restore the show without a
  visible jolt; with no panel, nothing corrects it later, so it falls through quickly. Measured:
  0.45–0.50 s dark with a panel running, 1.5 s with none. It prints `boot: dark for Xs, then ...`.
- **Layout editor:** changes apply live; Save / Save as writes JSON to `sim/layouts/`, and
  **Make default** writes `sim/layouts/default.json`, which the simulator and `effect_check.py`
  open when no `--layout` is given. **Wiring starts at far strip** and **Data enters at far end**
  are `reverse_strips` and `reverse_along`: they say which LED index sits where, for the ceiling's
  sake, and leave the picture unchanged.
  Example layouts, both 20 m (600 LEDs at 30/m); your own saved layouts sit alongside them:
  - `20m_panel_8x2.5m_15cm.json`: dense panel, 8 cm diffuser
  - `20m_spread_10x2m_30cm.json`: spread-out strips, bare LEDs
- **Light model** (`render.py`):
  - **Diffuser:** each LED is a Lambertian emitter onto a flat diffuser at depth *d*,
    `E(r) ∝ d²/(d²+r²)²`, plus a Gaussian for the material's own scatter. The tail is cut at
    4.5 *d* and renormalized.
  - **Bare LEDs:** a 5 mm core with a faint glow.
  - **Pipeline:** light is accumulated in linear units and shown through sRGB encoding with a
    screen-only exposure control.
  - **Speed:** small spots are drawn directly and wide diffuser blur uses FFT convolution.
    Deep diffusers place LEDs bilinearly so the coarse grid doesn't add false ripple.
- **Design numbers panel:**
  - **Layout:** LED count, covered area, strip gap vs. pitch.
  - **Data timing:** LEDs per output → ms per update and max updates/s (30 µs per LED + 0.28 ms
    latch), flagged if below the 86/s analyzer rate.
  - **Current:** full-white and live current (total and busiest output), plus a 10 s peak and average.
  - **Power assumption:** 0.3 W per LED at full white. That's a typical WS2815 listing, not
    measured, so set `watts_per_led` from your strip's listing.
- **PC audio source:** WASAPI loopback of the default output device (PyAudioWPatch), run through
  `dsp.py`, a numpy port of the Visualizer chain with the same defaults. Its six settings are
  adjustable in the panel.
  - **Matching bands:** the window is resized to 2228 samples at 48 kHz, so window length, bin
    width and band edges match the Teensy (edges within 1.6 Hz).
  - **It's a reference, not ground truth:** there's no analog front end or ADC noise, and levels
    are relative to digital full scale. On this PC a −20 dBFS test file read about −11 dB through
    loopback (likely driver processing); the auto-gain absorbs the difference.
  - **No audio playing:** Windows delivers nothing, so the source feeds silence and bars decay.
- **Presets:** "Save preset..." stores the current effect's parameter values by name in
  `sim/presets/<effect>__<name>.json`; choosing a preset applies it and ignores unknown names.
  **To pad...** writes one of the control panel's three slots for that effect
  (`Control/presets/<effect>__slot<N>.json`), so a pad on the MPK recalls what you tuned here;
  filled slots appear in the preset list as `pad N:`.
- **Audio features panel:** live readout of `lc::AudioFeatures`, including onset and bass-hit indicators.
- **Recordings:** with the Teensy source selected, "Start recording" saves BND1 frames to
  `recordings/rec_*.npz`, to replay the same music against different layouts and effects.

**Verified 2026-09-15:**
- **Frame rate:** 54–72 frames/s on this PC (WS2815 panel with diffuser, and bare LEDs). Superseded
  2026-09-16: LED frames now run on their own clock (258/s for the default 5-output layout) with audio
  at 86/s, and the screen draws at ~70/s since the image drawing moved into the DLL
  (`sim/native/surface.cpp`: 1.4 ms per image instead of 24.6 ms in numpy, identical within 1/255).
  The screen shows the average of the LED frames since its last update. `--led-fps` overrides the rate.
- **C API:** effects render in 13–34 µs per frame for 600 LEDs; serpentine order and the
  300/300 output split are correct.
- **Audio features:**
  - **Synthetic 120 BPM track, 8 s:** 16 bass hits (one per kick) and 31 onsets (eighth-note hats).
  - **Silence, 3 s:** no triggers.
  - **Generated groove through PC audio:** kick every 0.5 s, ~8 s window: 18 bass hits, 16 onsets.
- **DSP port:** a full-scale sine reads 0 dB in its band. A steady tone lights only its band at
  0.855, which is (range − 3 dB headroom) / range, raised to gamma. Silence goes dark.
  - **PC loopback test tone:** L 1 kHz → band 17 (969–1163 Hz), R 1.5 kHz → band 19 (1400–1702 Hz).
- **Presets:** save → change → load restored the saved value.
- **Hot reload:** a mid-run edit (bass hue) took effect; a mid-run syntax error showed "Build failed"
  while the previous build kept rendering.
- **Diffuser ripple vs. depth** (ripple = brightness variation across strips at the panel centre, full white):

  | Strip spacing | 4 cm | 8 cm | 12 cm | 15 cm | 20 cm | 30 cm |
  |---|---|---|---|---|---|---|
  | 15 cm | 58% | 16% | 3.5% | 2.7% | 3.6%* | 5.4%* |
  | 30 cm | 91% | 60% | 34% | 20% | 7.8% | 3.5% |

  Ripple roughly follows the spacing ÷ depth ratio: a diffuser about as deep as the strip spacing
  looks even. *On the narrow 8-strip panel, deeper diffusers mostly measure the panel's own
  brightness fall-off toward its edges, not stripes.

## Measured performance and verification (2026-09-15)

| What | Result |
|---|---|
| Sample rate | 44,117.6 Hz exactly (24 MHz PIT / 544) |
| Synchronized L+R conversion | 2.8 µs (avg 1) / 8.9 µs (avg 4) vs 22.7 µs sample period; 0 overruns |
| Visualizer processing per frame (both channels) | 0.65 ms of the 11.6 ms budget (~6%) |
| Serial write per frame | 1–2 µs, 70 bytes, 0 dropped |
| PC receive | 86.2 frames/s; 99% of frame gaps within 10.9–12.2 ms |
| PC drawing | pyqtgraph ≈ 84 drawn/s; matplotlib only managed 20.6/s, hence the switch |
| DC bias | 1.653 V after the ground fix (1.597 V before) |
| Noise, silent input, avg 4 | L 2.80, R 2.84 counts rms (R 3.13 including the 9.65 kHz spur). Barely changed by the ground fix, so likely the ADC's own floor. ADC_Check (avg 1) measured ~5.5 before the fix |
| Channel isolation | No L↔R bleed measurable (other channel at noise level with a −20 dBFS test tone) |
| Band mapping | 100 Hz → 64–150 Hz bars, 1 kHz → 969–1163 Hz, 5 kHz → 4.3–5.2 kHz; pink noise roughly flat |
| Contrast (tones 12 dB apart) | quiet/loud bar ratio 0.76 with old settings (range 40, gamma 1, release 180) → 0.18 with current defaults |
| Normalization (bass-heavy test) | mid bars mean 0.00 → 0.34 with `norm 1`; silence dark within 2 s of music stopping |

**How tests were run:**
- **Test audio:** short scripts generated WAV files with numpy (tones, pink/brown noise,
  kick/hi-hat patterns) and played them with `winsound.PlaySound(..., SND_ASYNC)` through the
  headphone jack into the front end.
- **Capture:** at the same time, the scripts captured `RAW0` or `BND1` frames with the
  helpers in `tools/spectrum.py`.
- **Levels:** tones were generated at −20 dBFS digital, which is safe even at full system volume
  without clamps.
- The scripts were ad hoc and not saved; the method above is enough to recreate them.

---

## Design decisions and gotchas

- **`pinMode(pin, INPUT_DISABLE)` is required.** The ADC library, unlike `analogRead()`, doesn't
  turn off the i.MX RT pad keeper. Left on, it dragged the ~115 kΩ bias node to 0 V.
- **Why not the Teensy Audio library:** its `AudioInputAnalog` is mono-only on Teensy 4. Pins
  14/15 are routed to both ADC1 and ADC2, so L uses ADC1 and R uses ADC2, started together each
  timer tick. Results are read on the next tick, so conversion start times are timer-exact.
- **Exact sample rate:** the IntervalTimer period is passed as `(TICKS + 0.5) / 24` µs so float
  truncation lands exactly on `TICKS` 24 MHz counts.
- **Struct placement:** the Arduino preprocessor inserts auto-generated prototypes above the first
  function, so structs used in function signatures must be declared before any function.
- **Frame rate:** set by `HOP`, not by the ADC or USB. Smaller hops give more frames but the same
  46 ms window. Reacting faster needs a shorter FFT (N = 1024 gives 43 Hz bins, so fewer bass bars).
- **Noise calibration:** the value in EEPROM was taken before the ground fix. Noise barely changed,
  but recalibrate (`c`, in true silence) before final tuning.
- **Input level:** at low PC volume a −20 dBFS digital tone arrived at only ≈ −40 dBFS, wasting most
  of the ADC range. Raise the playback level until loud passages approach `CLIPPING`.

## Known issues / open items

- **9.65 kHz spur, mostly on R:** about +23 dB above the noise floor (+6 dB on L). Probably coupling
  from the PC output or wiring near the R path.
- **L ~4 dB hotter than R:** measured before the ground fix; not rechecked since.
- **287.8 Hz tone of unknown source:** it was present on both inputs during the last noise
  measurement (likely something playing on the PC).
- **Parts to fit:** D1/D2 (clamps) and C2 (anti-alias).
- **Tuning only persists after `save`:** without it, parameters reset to defaults on every reboot.
- **Normalization test gap:** the bass-heavy test signal had highs below the noise gate, so
  normalization of the top bands hasn't been checked with real music.
- **Onset detection no longer depends on frame rate** (fixed 2026-09-16 by the two clocks): it was
  4.0 onsets/s at 86 frames/s but 2.1 at 30; now 4.0 at 55, 86 and 250 LED frames/s.

## Next steps

- **Control panel:** a Le Potato (Libre Computer AML-S905X-CC) with a screen and an Akai MPK
  mini mk3 (knobs, pads, joystick, keys) as a control front end over USB serial. It runs, drives
  the simulator, and its screen follows the design in `Control/design/`. Full plan in
  [Control/PANEL_PLAN.md](Control/PANEL_PLAN.md), controller details in
  [Control/MPK_MINI_3.md](Control/MPK_MINI_3.md).
  - **Recommended architecture:** effects and LED output stay on the Teensy, and the Potato only
    sends settings and effect selections. The lights then keep working if the Potato is down.
  - **The ceiling's side is built (2026-10-05):** the Visualizer sketch implements the whole
    command contract in
    [PANEL_PLAN.md → What the panel sends](Control/PANEL_PLAN.md#what-the-panel-sends-and-what-has-to-implement-it),
    including `save`, `list`, `hello` and `state`. `main.py --link teensy` connected to it and
    mirrored it with a matching catalog. The **ceiling owns live state**; the panel pulls it on
    every connect. Until the Potato is wired up, the simulator stands in for it (`--teensy`).
  - **Friendlier controls:** consider collapsing the raw parameters into Contrast
    (range + gamma), Smoothness (attack + release) and Bass/treble balance (norm).
  - **Le Potato caveats:** no onboard Wi-Fi/Bluetooth, weak GPU (test pyqtgraph there early),
    and it needs a read-only filesystem to survive power cuts.
- **LED hardware plan:**
  - **Budget:** WS2815 (12 V, 30 LEDs/m) strips on hand, 40 m total; up to 20 m (600 LEDs) per
    installation, two installations planned in ~12 × 12 ft rooms.
  - **Installed strips (mapped with `LED_Test` mode 5, 2026-10-05).** What the LED firmware and
    `sim/layouts/default.json` are built on:
    - **What's installed:** 10 × 2 m WS2815 strips, 30 LEDs/m. Five outputs, each 2 strips chained
      (120 LEDs), 600 LEDs in total.
    - **Colour order:** **RGB** (`WS2811_RGB`), not GRB. Checked 2026-09-30.
    - **Output order:** the 10 strips, left to right as the user sees them:

      | Position (left → right) | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | 10 |
      |---|---|---|---|---|---|---|---|---|---|---|
      | Teensy pin | 28 | 28 | 24 | 24 | 25 | 25 | 27 | 27 | 26 | 26 |
      | Strip on that output | 2nd | 1st | 2nd | 1st | 2nd | 1st | 2nd | 1st | 2nd | 1st |

    - **Direction:** data enters **every strip at the bottom**, and each strip runs bottom → top.
      The 2nd strip of a pair is fed by a return wire from the top of the 1st strip, so this is
      **not serpentine**: use `serpentine = false`.
    - **Series resistor on every data output (2026-10-06):** on temporary wiring with none, the
      two leftmost strips (pin 28, the longest run) glitched, and touching the data wire cleared
      it. A series resistor at the driving end fixed it. The PCB has 100 Ω (R14–R21); any
      stand-in wiring needs one too, plus a GND wire run alongside the data.
    - **OctoWS2811 pin list:** `{26, 27, 25, 24, 28}` (right to left; this is what `LED_Test` uses).
      With it, LED index order runs strip by strip starting at the rightmost strip. Strip *n* of
      the grid is position 10 − *n*, and output *k* holds strips 2*k* and 2*k*+1, as `GridConfig`
      already splits them.
    - **Spacing:** 30.5 cm between strips, as in the default layout (the user confirmed that's the
      planned installation spacing).
    - **Orientation:** `reverse_strips` puts strip 0 on the right and `reverse_along` starts each
      strip at the bottom of the simulator's picture (high y; the picture has y growing downward),
      so the simulator shows the ceiling as the user sees it, with "bottom" the end where data
      enters. Both are set in `default.json` and in the firmware's `ceilingGrid()`.
    - **Check on the ceiling:** the **Wiring test** effect's comet should run up the rightmost strip
      from the bottom, then each strip in turn moving left; every strip starts green and ends red.
  - **Data outputs:** planned as **5 outputs, 2 strips (120 LEDs) each**, about 258 updates/s
    (the default layout). 1 output of 600 ≈ 55/s, 2 ≈ 107/s; 10 single strips (≈ 480/s) would avoid
    running a data jumper back from each strip's far end but doubles the data wires.
    OctoWS2811 on the 4.1 takes any pin list (not 14/15, the audio inputs); the CPU cost per frame
    depends on total LEDs, not outputs, and the DMA interrupt runs below the ADC timer's priority.
  - **Power:** about 180 W / 15 A at full white per installation, assuming 0.3 W per LED.
- **LED output firmware:** done 2026-10-05, in the Visualizer sketch
  ([LED output](#led-output-the-ceiling-firmware)). Still to check on the ceiling: the Wiring test
  orientation, the real current draw against the 230 W estimate limit, and whether the slower
  effects (Sparkle at 172 LED frames/s) look any different from the simulator's 258/s.
- **Effect design next steps:** make Sparkle's bursts cheaper before going past ~900 LEDs; layering/blending effects; transitions and playlists; pause/slow-motion and clip export.
- **Simulator next steps:** a uniformity readout in the stats, viewing-distance blur, voltage
  drop / injection points, and showing the Teensy's actual LED output for comparison.
