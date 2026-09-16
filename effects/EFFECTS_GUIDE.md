# Writing LED effects

Effects are small C++ classes in `effects/src/lc/effects/`. The same source runs in the PC
simulator (`sim/simulator.py`) and on the Teensy, so an effect you tune on screen behaves the
same on the ceiling. You don't need to reflash anything while designing.

## Quick start

Run all commands from the repo root. On this PC, use the full Python path from `CLAUDE.md` if
`python` isn't found.

1. **Copy an example:** duplicate the closest example (see [Which example to copy](#which-example-to-copy)),
   e.g. `effects/src/lc/effects/Pulse.h` and `Pulse.cpp`. Rename the files and the class
   (e.g. `Sparkle`), and keep everything inside `namespace lc`.
2. **Register it:** in `effects/src/lc/Effects.cpp`, add `#include "effects/Sparkle.h"`, an
   instance `Sparkle sparkle;`, and `&sparkle` at the **end** of `kEffects`. The list position is the
   effect's number on the Teensy, so don't reorder existing entries.
3. **Check it headlessly** (builds the DLL, no window):
   ```powershell
   python sim/effect_check.py Sparkle
   ```
   It renders silence, 8 s of synthetic music, the fade after the music stops, and the music at
   55/86/250 LED frames/s (audio always at 86/s). It reports brightness, LEDs above 10%, power, onsets and render time, with
   PASS/WARN checks. Compile errors print here. Use `--set name=value` to try parameter values and
   `--layout` to try other rooms.
4. **Look at it:**
   ```powershell
   python sim/simulator.py --effect Sparkle --duration 12 --screenshot shot.png   # automated: runs, saves, exits
   python sim/simulator.py --effect Sparkle                                          # interactive window
   ```
   - **Sources:** the default is synthetic 120 BPM music. Also `--source silence`,
     `--source pc` (whatever this PC plays), or `--source teensy`.
   - **First build:** takes ~5–8 s before anything renders, so give automated runs
     `--duration 12` or more.
   - **Reported on exit:** automated runs print the effect's parameters, the design numbers and
     any compiler errors.
5. **Iterate:** in an open simulator window, saving a source file rebuilds and reloads it
   (~5–8 s). Compile errors show in the "Effect build" panel while the previous build keeps running.
6. **Tune and save:** adjust the generated controls, then **Save preset...** (stored in
   `sim/presets/`, created on first save).
7. **Teensy compile check** before you're done:
   ```powershell
   arduino-cli compile --fqbn teensy:avr:teensy41 --library effects --warnings all effects/examples/CompileCheck
   ```
   It should end with the Teensy memory usage and no warnings.

## Which example to copy

| Your effect... | Copy | Why |
|---|---|---|
| lights the whole surface from summary cues (loudness, hits, bass vs treble) | `Pulse` | simplest; shows `begin()` precompute, decays scaled by `dtS`, perceptual brightness |
| spawns things that live and die (rings, sparks, particles, comets) | `BassRipple`, `Sparkle` | fixed-size pool, spawn on a trigger (`BassRipple`) or at a steady rate (`Sparkle`), per-object age and envelope, deterministic random numbers |
| maps frequency bands across space | `SpectrumBars` | band lookup from position, stereo mirroring, hue per band |
| depends on wiring order, strips or outputs | `WiringTest` | uses `indexInStrip`, `strip`, `output` |

**Spawning at a steady rate** (e.g. "N sparks per second while treble is high") must not depend on
frame rate. Accumulate fractional spawns:
```cpp
spawnDebt_ += p(kRatePerS) * features.treble * ctx.dtS;
while (spawnDebt_ >= 1.0f) { spawn(); spawnDebt_ -= 1.0f; }
```

## Anatomy of an effect

```cpp
class Sparkle : public Effect {
 public:
  Sparkle();                                        // declares parameters
  const char* name() const override;                // menu name
  const char* description() const override;         // one plain-language sentence
  void begin(const Layout& layout) override;        // optional: reset state, precompute per-LED data
  void render(const Layout& layout, const AudioFrame& audio, const AudioFeatures& features,
              const RenderContext& ctx, Rgb* out) override;   // called every LED frame
 private:
  enum { kSpeed, kDensity, kCount };               // parameter indices
  Param params_[kCount];
};
```

- **File skeleton:** headers include `"../Effect.h"` (plus any standard headers you use directly,
  such as `<vector>`), and everything lives in `namespace lc`.
- **`begin()`** runs when the effect is selected or the layout changes. That includes
  `Show::setGrid` and the simulator's `Engine.set_grid`/`select_effect`, so calling those resets
  the effect's state. Compute anything that depends only on LED positions here, not in `render()`.
- **`render()`** must set a color for **every** LED: `out[0 .. layout.size())`. Nothing is
  cleared for you.
- **Effects are single instances** that persist while other effects are selected. Reset state in
  `begin()` if you want a fresh start each time.

## Where the LEDs are: `Layout`

Work in **physical positions**, not LED numbers, so an effect works on every room layout.

| Access | Meaning |
|---|---|
| `layout.size()` | LED count |
| `layout[i].x`, `.y` | position in cm (room coordinates; y grows toward the "front" of the plan) |
| `layout.minX()`, `minY()`, `width()`, `height()` | bounding box of the LEDs |
| `layout.normX(x)`, `normY(y)` | 0–1 position inside that box (0.5 if the box has no size in that direction) |
| `layout[i].strip`, `.indexInStrip` | which strip, and position along it in wiring order |
| `layout[i].output` | data line the LED is on |
| `layout.grid()` | the `GridConfig` (strip count, LEDs per strip, pitch, spacing, axis, ...) |

Real layouts are lopsided: LEDs are 3.3 cm apart along a strip (at 30/m) but strips can be
15–30 cm apart. Detail across strips is much coarser than along them, so check your effect on
more than one layout (`sim/layouts/`).

## What the music gives you

### `AudioFrame`: 32 band levels
- **Values:** `audio.left[b]` and `audio.right[b]` are 0–1, band 0 = bass (43 Hz) up to
  band 31 (≈13–16 kHz); `audio.numBands` is 32.
- **Band layout:** log-spaced, so bands 0–10 each cover one 21.5 Hz FFT bin (43–258 Hz) and the
  top bands cover hundreds.
- **Already display-tuned:** these are the Visualizer's bar heights, *after* its auto-gain and
  range/gamma contrast. Changing those settings changes what your effect sees. For
  decisions ("is this a hit?"), prefer `AudioFeatures`.
- **Silence is exactly 0:** the Teensy's noise gate (and the PC audio and silence sources) sends
  all zeros when nothing plays. The simulator's synthetic music adds random noise of about ±0.03
  per band, so gate continuous triggers slightly above 0 (e.g. `treble > 0.05`) to ignore it.

### `AudioFeatures`: shared musical cues
Computed once per frame by `AudioAnalyzer` (`lc/AudioFeatures.h`), identical for every effect.

| Field | Range | Use it for |
|---|---|---|
| `level` | 0–1 | overall loudness (mean of all bands) |
| `bass`, `mid`, `treble` | 0–1 | energy below 250 Hz, 250 Hz–4 kHz, above 4 kHz |
| `bassRise`, `midRise`, `trebleRise` | about −1…1 | how far each range is above its ~0.4 s average: "getting louder right now" |
| `flux[b]`, `totalFlux` | 0–1 | how much each band (and all bands on average) jumped since the previous audio frame |
| `onset`, `onsetStrength` | bool, 0–1 | a sudden jump in `totalFlux` (drum hits, note attacks); true for exactly one LED frame |
| `bassHit` | bool | `bassRise` crossed 0.1 (kicks), at most every 0.12 s |
| `secondsSinceOnset`, `secondsSinceBassHit` | seconds | for decays and "time since the beat" animations |

- **Tuning your own trigger:** use the continuous value instead of the boolean, e.g.
  `features.bassRise > p(kThreshold)`, as Bass ripple does.
- **Checking the values:** the simulator's "Audio features" panel shows them live, and
  `effect_check.py` reports onsets and bass hits per second.
- **Detection runs on the audio clock:** onsets and bass hits are found on every audio frame, and
  each one is delivered on exactly one LED frame, however fast or slow the LEDs run. On the
  synthetic track it is 4.0 onsets/s and 2.0 bass hits/s at 55, 86 and 250 LED frames/s alike.
- **Your own thresholds on held values** (like `bassRise > threshold`) see each audio frame at least
  once whenever the LEDs run at 86/s or faster. Below that, a spike lasting one or two audio
  frames can fall between LED frames; if that matters, prefer `bassHit`/`onset`, which are never missed.

## Things that run around your effect

- **Master brightness** scales everything after you, so design at full brightness.
- **The strobe overlay** (`lc::Show`) replaces your output with pure white flashes and black, held
  from the control panel's pad A5. You don't implement or handle it; just don't rely on your
  output being the last word on what the LEDs show.

## Reusable helpers

- **`BandNormalizer`** (`lc/BandNormalizer.h`): evens out the spectrum for effects that map bands to
  places. Bands that are quiet on average are lifted toward the loudest band's average (up to 8x)
  over a settable window; the loudest band is untouched, so the effect doesn't dim.
  ```cpp
  AudioFrame bands;
  normalizer_.apply(audio, bands, p(kNormalize), p(kNormalizeTimeS), ctx.dtS);  // then use bands
  ```
  Reset it in `begin()`. Strengths around 0.3-0.6 usually look better than 1.0, which pushes every
  band toward the same level. `Spectrum bars` uses it; it is separate from the Visualizer sketch's
  own `norm` setting, which works in the power domain before the display mapping.

## Time: `RenderContext`
- **`ctx.timeS`:** seconds since start. `ctx.dtS` is the time since the last LED frame.
- **Two clocks:** audio arrives at 86 frames/s (the Visualizer's analysis rate); LED frames run
  independently, as fast as the data outputs allow (about 250/s with 5 outputs for 600 LEDs; the
  simulator's default matches the layout). Between audio frames `render()` is called again with
  the same `audio` and `features`, so smooth motion keeps going while the sound catches up.
  `ctx.audioFresh` is true on the first LED frame after a new audio frame, and `ctx.audioAgeS` is
  how long ago that audio frame arrived.
- **Frame rate varies:** always scale motion and decay by `dtS` (e.g.
  `value *= std::exp(-ctx.dtS / decaySeconds)`), never per call.
- **Differences of the bands** (`audio.left[b]` minus what you saw last time) are zero on the
  repeated LED frames. Use `features.flux`, or only update such state when `ctx.audioFresh`.

## Parameters
```cpp
makeParam("speed_cm_s", "How fast sparks drift", 5, 300, 60)        // continuous
makeParam("count", "Sparks at once", 1, 40, 12, 1)                  // integer (step 1)
makeParam("mirror", "1 = mirror left and right", 0, 1, 0, 1)        // on/off (0-1, step 1)
```
- **Names:** snake_case, with the unit last (`_cm`, `_s`, `_hz`). Presets and the control panel
  find parameters by name, so renaming one breaks saved presets.
- **Descriptions:** plain language about what you'll *see*. They are tooltips in the simulator and
  printed under the knob on the control panel, where about 80 characters fit.

### How the control panel lays your parameters out
The panel (`Control/`) builds its controls from what you declare, so the declaration decides which
physical control the operator gets:

- **`step = 1` over `0-1` becomes a pad**, not a knob: a lit on/off pad in bank B. Declare real
  switches that way (`mirror`, `show_ends`). A 0-1 *blend* like `normalize` has no step and stays
  a knob, which is right — it is a strength, not a switch.
- **Everything else becomes a knob.** One knob click moves the value by its `step`, or 1/100 of
  its range if it has none, so a sensible range matters more than a sensible default.
- **Seven continuous parameters fit one knob group** (K1 is a reserved strobe rate on every page).
  An eighth is still reachable, on a second group behind a pad, but the effect is nicer to play
  with when it fits. Four on/off settings fit the pads.
- **Keep names short:** they are drawn at 12.5 px next to the value, and shrink to fit past about
  17 characters.
- **After changing an effect's look, regenerate the panel's catalog and preview still:**
  `python Control/panel/gen_catalog.py`. It re-reads every effect, range and description, and
  re-renders the still frame the panel shows before an effect goes live.
- **Reading values:** `p(kIndex)` inside the effect. Values are already clamped to the range and
  snapped to the step.
- **Declaration order:** the `enum` order must match the `params_{...}` order in the constructor.

## Color and brightness
- **`Rgb` is linear light:** 1.0 = the LED channel fully on. `hsv(hue, sat, val)` makes colors;
  hue wraps around 0–1.
- **Eyes aren't linear:** 0.5 looks about 70% as bright as 1.0, and small values look brighter
  than you expect. Square an intensity (`v * v`) for a fade that looks even.
- **The dim end is steppy:** LEDs have 256 steps per channel, so very dim fades flicker between
  steps. Keep deliberate glows above ~0.03.
- **Addition can exceed 1:** adding layers (`out[i] += ...`) is fine; values above 1 are clipped,
  but clipping flattens color toward the brightest channel.
- **Power follows brightness:** white draws all three channels. Watch the "Design numbers" panel;
  bright full-ceiling flashes set the power supply size.
- **Master brightness:** it scales everything after your effect, so design at full brightness.

## Performance (the Teensy is the limit)
- **Budget:** a frame is 11.6 ms on the Teensy, and the Visualizer's audio processing already uses
  ~0.65 ms. LED output will need some too. Aim for **under ~2 ms per effect for 600 LEDs**.
- **The simulator's timing isn't the Teensy's:** effects take 13–34 µs on this PC (shown by
  `effect_check.py`); the Teensy (600 MHz Cortex-M7) is several times slower. Flashing
  `effects/examples/CompileCheck` prints each effect's time per frame on the real board, but it
  replaces the Visualizer sketch until reflashed, and that mode hasn't been run on hardware yet.
- **In `render()`:**
  - Precompute per-LED values in `begin()`.
  - Avoid `sqrt`/`exp`/`pow` per LED per frame when a lookup or a per-frame constant will do.
  - Loop over LEDs once or a few times, not LEDs × LEDs.
  - Don't allocate memory (no `new`, no growing `std::vector`); size buffers in `begin()`.

## Portability rules (so it compiles for the Teensy)
- **Headers:** only standard C++ (`<cmath>`, `<cstdint>`, `<vector>`, ...). No Windows or Arduino
  headers, no `Serial`, no `millis()`; use `ctx.timeS`.
- **Name clashes:** don't use the names `min`, `max`, `PI`, `abs` or `constrain` (Arduino
  defines them as macros). Use `maxf`, `clampf`, `clamp01` and `kPi` from `lc/Types.h`.
- **Randomness:** use a deterministic generator stored in the effect (see `BassRipple::random01`),
  not `rand()`, so the Teensy and the simulator match.
- **Check it:** after adding an effect, run the Teensy compile check (Quick start step 7). It
  catches anything that only builds on the PC.

## Testing checklist
- [ ] **`python sim/effect_check.py <name>`** on both example layouts:
  - **Silence and after music:** "dark in silence" and "dark within 3 s after music" pass, or the
    warning is intentional (e.g. a floor glow).
  - **Frame rate:** brightness, onsets and bass hits are similar at 55/86/250 LED frames/s.
  - **Render time:** stays in the tens of µs on this PC.
- [ ] **Silence, visually:** `--source silence` goes dark or settles calmly, without flicker.
- [ ] **Real music** (`--source pc`, or `--source teensy`): lively with both loud, bass-heavy music
      and quiet acoustic music.
- [ ] **Your room's layout,** not just the two examples in `sim/layouts/`.
- [ ] **Power:** peak watts (effect_check, or "Design numbers" in the simulator) is acceptable.
- [ ] **Teensy compile check** passes with no warnings.
- [ ] **Preset:** the good settings are saved.
