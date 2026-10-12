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
| lights the whole surface from summary cues (loudness, hits, bass vs treble) | `Pulse` | simplest; shows `begin()` precompute, decays scaled by `dtS`, perceptual brightness, a palette and a trigger |
| plays without music (ambient looks, house lights) | `Solid`, `Aurora`, `Lava` | `playsInSilence()`; `Aurora` uses `lc/Noise.h` on coarse knots to stay cheap; `Lava` a signature palette |
| spawns things that live and die (rings, sparks, particles, comets) | `BassRipple`, `Sparkle`, `Rain` | fixed-size pool, spawn on a cue (`BassRipple`) or at a steady rate (`Sparkle`, `Rain`), per-object age and envelope, deterministic random numbers |
| moves along the strips (drops, flames, scrolling history) | `Rain`, `Fire`, `Waterfall` | `StripGrid` cells in space rather than wiring order, sub-LED motion with `addStreak`, a fixed-step simulation (`Fire`) |
| steps in time with the music | `Chase`, `Tunnel`, `RainbowFlow` | a `bpm` knob and `kick_sync` pad driving `BeatClock` |
| maps frequency bands across space | `SpectrumBars`, `Waterfall` | band lookup from position, stereo mirroring, palette position per band |
| has distinct moments (build-up, drop) | `BuildDrop` | a small state machine driven by the trigger's press and release, and by slow audio averages |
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
  const char* triggerLabel() const override;        // optional: pad B8 label, e.g. "Burst"
  int8_t signaturePalette() const override;         // optional: e.g. kPaletteFire for an effect built around it
  bool playsInSilence() const override;             // optional: true if it should glow with no music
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
  `begin()` if you want a fresh start each time, including random generators and accumulated
  time: `effect_check.py`'s trigger test compares two runs and expects them to match until the pad
  is pressed.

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
- **Vocal estimate:** `audio.vocal[b]` (0–1, same bands and scale, mono) is the part of the mix
  below 8 kHz that is sustained rather than a hit, optionally only where centre-panned
  (`measureVocal()` in `Visualizer.ino`, mirrored in `sim/dsp.py`). It is a rough cue, not a
  separated vocal: sustained synths and bass pass too, and fast pitch slides are partly suppressed
  (`python sim/vocal_score.py` scores it against the Demucs vocal stems). Only the Teensy and
  `--source pc` produce it; the synthetic, silence and recording sources leave it at 0. Frequency
  rings' `vocals` pad uses it.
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
| `bassHit` | bool | a kick: `kickHit` (below), at most every 0.12 s. With `AnalyzerTuning::kickModel` off it is `bassRise` crossing 0.1 instead, the old rule |
| `kickHit`, `snareHit`, `hatHit` | bool | a kick, a snare or clap, a hat: learned detectors (`lc::DrumModel`, boosted trees trained on the DJ's library; `calibration/results/classifier_trees.md` has the numbers). True for exactly one LED frame, at most every 0.08 s. Kicks and hats are reported ~23 ms after the hit, snares ~46 ms |
| `kickProb`, `snareProb`, `hatProb` | 0–1 | the detectors' confidence each frame, for your own thresholds (`AnalyzerTuning` holds the ones the hits use: 0.6, 0.46, 0.64) |
| `secondsSinceOnset`, `secondsSinceBassHit`, `secondsSinceKickHit`, `secondsSinceSnareHit`, `secondsSinceHatHit` | seconds | for decays and "time since the beat" animations |

- **Tuning your own trigger:** use the continuous value instead of the boolean, e.g.
  `features.bassRise > p(kThreshold)`, as Bass ripple does.
- **Checking the values:** the simulator's "Audio features" panel shows them live, and
  `effect_check.py` reports onsets and bass hits per second.
- **Detection runs on the audio clock:** onsets and bass hits are found on every audio frame, and
  each one is delivered on exactly one LED frame, however fast or slow the LEDs run. On the
  synthetic track it is about 3 onsets/s and 2-2.5 bass hits/s at 55, 86 and 250 LED frames/s alike.
- **Your own thresholds on held values** (like `bassRise > threshold`) see each audio frame at least
  once whenever the LEDs run at 86/s or faster. Below that, a spike lasting one or two audio
  frames can fall between LED frames; if that matters, prefer `bassHit`/`onset`, which are never missed.

## Things that run around your effect

- **Master brightness** scales everything after you, so design at full brightness.
- **The strobe overlay** (`lc::Show`) replaces your output with pure white flashes and black, held
  from the control panel's pad A5. You don't implement or handle it; just don't rely on your
  output being the last word on what the LEDs show.

## Reusable helpers

- **`StripGrid`** (`lc/StripGrid.h`): the layout as strips of cells in space. `grid.led(strip, cell)`
  is the LED index of the `cell`-th LED from the strip's start edge, whichever way it is wired, so
  effects that move along strips don't have to undo serpentine wiring. `addStreak(strip, head, tail,
  direction, color, out)` adds a head with a fading tail at a fractional cell, so motion is smooth
  between LEDs at 250 frames/s. Build it in `begin()`.
- **`Rng`** (`lc/StripGrid.h`): xorshift32 with `next01()`, `range(lo, hi)` and `below(n)`.
  Identical on the Teensy and the PC. Re-seed it in `begin()`.
- **`BeatClock`** (`lc/BeatClock.h`): see [Tempo](#tempo-a-bpm-knob-and-beatclock).
- **Noise** (`lc/Noise.h`): `noise3(x, y, z)` smooth value noise, 0-1, about one feature per unit.
  Each call is 8 hashes, so on the Teensy use one or two per LED at most; evaluate slow-varying
  fields every few LEDs and interpolate (`Aurora` does this).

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

## Tempo: a `bpm` knob and `BeatClock`
Effects that move in time with the music take their tempo from a knob, not from detection:
```cpp
makeParam("bpm", "Tempo the chase moves to", 60, 180, 124, 1),
makeParam("kick_sync", "1 = pull the beat toward detected kicks so it stays in time", 0, 1, 1, 1),
...
clock_.update(p(kBpm), on(kKickSync), features, ctx.dtS);   // every frame; clock_.reset() in begin()
if (clock_.newBeat()) ...;                                  // once per beat
float phase = clock_.phase();                               // 0-1 through the beat
```
- **Names:** use `bpm` and `kick_sync` exactly, so every tempo effect reads the same on the panel.
- **Kick sync:** each detected kick within 0.3 beats of the beat pulls the phase 35% of the way to
  it, so a BPM set roughly right stays in step and a missed or extra kick barely shows. Kicks are
  detected after the FFT window and smoothing, so a synced beat may sit slightly behind the sound;
  this hasn't been measured.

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
- **An effect with a trigger must fit one group** (7 knobs, 4 on/off): pad B8 is the trigger, and
  it is also the pad that pages. `gen_catalog.py` warns when an effect breaks this.
- **Give each parameter a label:** the panel doesn't show `speed_cm_s`, it shows "Speed" with the
  unit (`cm/s`) read off the name's suffix. Add the plain-English name to
  `Control/panel/labels.py`; `panel_check.py` fails until you do. Keep labels to about two short
  words: the panel picks one text size for all eight knobs, the largest at which every label on the
  page fits in two lines, so one long label makes the whole page smaller.
- **After changing an effect's look, regenerate the panel's catalog and preview still:**
  `python Control/panel/gen_catalog.py`. It re-reads every effect, range and description, and
  re-renders the still frame the panel shows before an effect goes live.
- **Reading values:** `p(kIndex)` inside the effect. Values are already clamped to the range and
  snapped to the step.
- **Declaration order:** the `enum` order must match the `params_{...}` order in the constructor.

## Colour: palettes
Take colours from the palette rather than choosing hues, so the panel's keys recolour your effect:
```cpp
const Palette& pal = paletteOf(ctx);
out[i] = pal.sample(u) * brightness;   // u 0-1 from one end of the palette to the other
out[i] = pal.cycle(u + offset);        // any u; never a seam, for colours that scroll forever
```
- **25 palettes** (`lc/Palette.h`): ten multi-colour ones (Rainbow, Sunset, Ocean, Aurora, Fire,
  Lava, Neon, Ice, Candy, Club) on the MPK's black keys, and fifteen single colour families running
  deep → full → pale on the white keys. Each is 16 linear-light steps, blended when sampled.
- **`ctx.palette` is what `lc::Show` chose,** mid-fade when it changes (0.6 s).
- **Signature palette:** override `signaturePalette()` (e.g. `return kPaletteLava;`) if the effect
  is designed around one. In the default colour mode, selecting the effect switches to it; a key
  press still recolours it, and other modes ignore it:

  | `color_mode` | On effect change |
  |---|---|
  | 0 defaults | the effect's signature palette, or Rainbow if it has none; a key press lasts until the next change |
  | 1 hold | the global palette stays on every effect |
  | 2 random | a different multi-colour palette |
  | 3 cycle | the global palette steps to the next multi-colour one every `color_cycle_s` |
- **Family palettes are dark at 0 and pale at 1.** For a "main colour", sample around 0.5; for a
  background glow, near 0.
- **Changing your effect's look? Try a family and a multi-colour palette:**
  `python sim/effect_check.py <name> --palette Red` (or `--palette 2`), or the simulator's Colour row.

## Manual trigger (pad B8)
Override `triggerLabel()` with a short word the DJ will recognise ("Drop", "Burst", "Flare"); the
panel puts it on pad B8 and sends press and release. Read it in `render()`:

| `ctx.` | Meaning |
|---|---|
| `triggerPressed` | the pad went down; true for exactly one LED frame |
| `triggerReleased` | the pad came up; true for exactly one LED frame |
| `triggerHeld` | the pad is down right now |
| `triggerVelocity` | 0-1, how hard it was hit |

- **Design for both a tap and a hold.** A tap should do something visible at once (a flash, a
  burst); a hold can sustain it (a downpour, a roar) or build toward the release (`Build & drop`).
- **Don't turn it into a strobe.** Full-ceiling flashes are the strobe's job (pad A5); a trigger
  that flashes the whole ceiling should decay over at least ~0.3 s.
- **Checking it:** `effect_check.py` presses the pad at 2 s and releases it at 3 s, and reports how
  many LEDs changed compared with an untouched run.

## Color and brightness
- **`Rgb` is linear light:** 1.0 = the LED channel fully on. Prefer the palette for colours;
  `hsv(hue, sat, val)` and `mixRgb(a, b, t)` are there for the rest. Hue wraps around 0–1.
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
- **Budget:** LED frames run at up to ~258/s with 5 outputs, so a frame is about 3.9 ms, shared
  with the audio processing (0.65 ms per 11.6 ms audio frame) and LED output. Aim for **under
  ~1 ms per frame for 600 LEDs, including bursts** (the LED firmware that decides what an overrun
  does doesn't exist yet).
- **Measured on the board** (`effects/benchmark_teensy41.txt`, 2026-09-16, 600 LEDs): 110–780 µs
  average per frame. Slowest: Sparkle (avg 776, bursts to 1974 µs), Bass ripple (769/993),
  Aurora (717/777), Stereo collide (586/730). Cost scales about linearly with LED count.
- **The simulator's timing isn't the Teensy's:** the board is roughly 20–50× slower than this PC
  (`effect_check.py`'s render time). To time on the board, flash `effects/examples/Benchmark` and
  run `python tools/benchmark.py --out effects/benchmark_teensy41.txt` (synthetic audio, no audio
  board needed; replaces the Visualizer sketch until reflashed).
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
- **Randomness:** use a deterministic generator stored in the effect (`Rng` from `lc/StripGrid.h`),
  not `rand()`, so the Teensy and the simulator match.
- **Check it:** after adding an effect, run the Teensy compile check (Quick start step 7). It
  catches anything that only builds on the PC.

## Testing checklist
- [ ] **`python sim/effect_check.py <name>`** on both example layouts:
  - **Silence and after music:** "dark in silence" and "dark within 3 s after music" pass, or the
    warning is intentional (e.g. a floor glow). Effects that declare `playsInSilence()` are checked
    for glowing instead.
  - **Trigger:** "trigger changes the ceiling" passes, if the effect has one.
  - **Palettes:** it looks right with a colour family (`--palette Red`) as well as a multi-colour one.
  - **Frame rate:** brightness, onsets and bass hits are similar at 55/86/250 LED frames/s.
  - **Render time:** stays in the tens of µs on this PC.
- [ ] **Silence, visually:** `--source silence` goes dark or settles calmly, without flicker.
- [ ] **Real music** (`--source pc`, or `--source teensy`): lively with both loud, bass-heavy music
      and quiet acoustic music.
- [ ] **Your room's layout,** not just the two examples in `sim/layouts/`.
- [ ] **Power:** peak watts (effect_check, or "Design numbers" in the simulator) is acceptable.
- [ ] **Teensy compile check** passes with no warnings.
- [ ] **Preset:** the good settings are saved.
