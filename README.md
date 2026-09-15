# LightCeiling

A stereo audio spectrum analyzer on a Teensy 4.1, which will eventually drive LED
lighting. Line-level L/R audio goes through an analog front end into two ADC pins.
The Teensy samples both channels, runs the FFT and band processing, and streams
results over USB. Windows PC tools measure the signal and display the visuals.

**Status (2026-09-15):** signal processing is done and verified. Next up (separate
work): a control panel for live tuning, then LED output. See [Next steps](#next-steps).

```
ADC_Check/      diagnostic sketch: raw ADC + per-bin FFT, measurement output
Visualizer/     main sketch: 32 log bands, noise gate, smoothing, AGC, normalization
tools/
  spectrum.py   measurement tool (raw capture + numpy analysis, ADC_Check live plots)
  visualizer.py live bar display + keyboard tuning for the Visualizer sketch (pyqtgraph)
  requirements.txt
captures/       CSVs written by `spectrum.py raw`
```

---

## Hardware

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

```powershell
winget install --id ArduinoSA.CLI -e --source winget
winget install --id Python.Python.3.12 -e --scope user
# open a new terminal (or refresh PATH) so both commands are found
arduino-cli config init
arduino-cli config set board_manager.additional_urls https://www.pjrc.com/teensy/package_teensy_index.json
arduino-cli core update-index
arduino-cli core install teensy:avr          # verified with 1.62.0
python -m pip install --user -r tools/requirements.txt
```

- **Teensy core:** installs to `%LOCALAPPDATA%\Arduino15\packages\teensy\hardware\avr\1.62.0`.
  Its bundled `ADC` (v9.1) and CMSIS-DSP (`arm_math.h`, linked as
  `libarm_cortexM7lfsp_math`) are all the sketches need; there are no external libraries.
- **Python:** installs to `%LOCALAPPDATA%\Programs\Python\Python312`. A bare `python` in an old
  shell may hit the Microsoft Store stub instead.

### Build and flash

Run from the repo root. Each sketch has a `sketch.yaml` with FQBN `teensy:avr:teensy41`
and default port `usb:0/140000/0/2`.

```powershell
arduino-cli compile --upload Visualizer
arduino-cli compile --upload ADC_Check
```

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

### Tuning parameters (runtime; reset to defaults on reboot)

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

Info block lines:
- `# Visualizer ...`: configuration
- `# conversion ...`: ADC timing, overruns, calibration state
- `# per frame: ...`: processing and serial-write µs, dropped frames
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
- **Tuning isn't persistent:** parameters reset to defaults on every reboot.
- **Normalization test gap:** the bass-heavy test signal had highs below the noise gate, so
  normalization of the top bands hasn't been checked with real music.

## Next steps

- **Control panel (separate session):** the plan is a Le Potato (Libre Computer AML-S905X-CC)
  with keyboard and screen as a control front end over USB serial.
  - **Recommended architecture:** effects and LED output stay on the Teensy, and the Potato only
    sends settings and effect selections. The lights then keep working if the Potato is down.
  - **Teensy prerequisites:** EEPROM save/load of tuning parameters, and a self-describing
    `list` command (name, range, description per parameter) so the UI can build its controls
    automatically.
  - **Friendlier controls:** consider collapsing the raw parameters into Contrast
    (range + gamma), Smoothness (attack + release) and Bass/treble balance (norm).
  - **Le Potato caveats:** no onboard Wi-Fi/Bluetooth, weak GPU (test pyqtgraph there early),
    and it needs a read-only filesystem to survive power cuts.
- **LED output:** map `bandOut` to the LED layout, with brightness correction, color mapping and
  possibly beat detection.
