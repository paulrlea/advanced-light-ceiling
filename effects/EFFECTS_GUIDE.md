# Writing LED effects

Effects are small C++ classes in `effects/src/lc/effects/`. The same source runs in the PC
simulator (`sim/simulator.py`) and on the Teensy, so an effect you tune on screen behaves the
same on the ceiling. You don't need to reflash anything while designing.

## Quick start

1. **Start the simulator:**
   ```powershell
   python sim/simulator.py --source pc      # reacts to whatever this PC is playing
   ```
2. **Copy the template:** duplicate `effects/src/lc/effects/Pulse.h` and `Pulse.cpp`, renaming
   the files and the class (e.g. `Sparkle`).
3. **Register it:** in `effects/src/lc/Effects.cpp`, add
   `#include "effects/Sparkle.h"`, an instance `Sparkle sparkle;`, and `&sparkle` in `kEffects`.
4. **Save and watch it reload:** the simulator rebuilds and reloads within a few seconds and your
   effect appears in the Effect menu. Compile errors show in the "Effect build" panel while the
   previous build keeps running.
5. **Tune and save:** adjust parameters with the generated controls, then save the values with
   **Save preset...**.

## Anatomy of an effect

```cpp
class Sparkle : public Effect {
 public:
  Sparkle();                                        // declares parameters
  const char* name() const override;                // menu name
  const char* description() const override;         // one plain-language sentence
  void begin(const Layout& layout) override;        // optional: reset state, precompute per-LED data
  void render(const Layout& layout, const AudioFrame& audio, const AudioFeatures& features,
              const RenderContext& ctx, Rgb* out) override;   // called every frame
 private:
  enum { kSpeed, kDensity, kCount };               // parameter indices
  Param params_[kCount];
};
```

- **`begin()`** runs when the effect is selected or the layout changes. Compute anything that
  depends only on LED positions here, not in `render()`.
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

### `AudioFeatures`: shared musical cues
Computed once per frame by `AudioAnalyzer` (`lc/AudioFeatures.h`), identical for every effect.

| Field | Range | Use it for |
|---|---|---|
| `level` | 0–1 | overall loudness (mean of all bands) |
| `bass`, `mid`, `treble` | 0–1 | energy below 250 Hz, 250 Hz–4 kHz, above 4 kHz |
| `bassRise`, `midRise`, `trebleRise` | about −1…1 | how far each range is above its ~0.4 s average: "getting louder right now" |
| `flux[b]`, `totalFlux` | 0–1 | how much each band (and all bands on average) jumped since the last frame |
| `onset`, `onsetStrength` | bool, 0–1 | a sudden jump in `totalFlux` (drum hits, note attacks); true for one frame |
| `bassHit` | bool | `bassRise` crossed 0.1 (kicks), at most every 0.12 s |
| `secondsSinceOnset`, `secondsSinceBassHit` | seconds | for decays and "time since the beat" animations |

- **Tuning your own trigger:** use the continuous value instead of the boolean, e.g.
  `features.bassRise > p(kThreshold)`, as Bass ripple does.
- **Checking the values:** the simulator's "Audio features" panel shows them live.

## Time: `RenderContext`
- **`ctx.timeS`:** seconds since start. `ctx.dtS` is the time since the last frame.
- **Frame rate varies:** always scale motion and decay by `dtS` (e.g.
  `value *= std::exp(-ctx.dtS / decaySeconds)`). The Teensy runs at about 86 frames/s; the
  simulator at whatever the PC manages, often 55–70.

## Parameters
```cpp
makeParam("speed_cm_s", "How fast sparks drift", 5, 300, 60)        // continuous
makeParam("count", "Sparks at once", 1, 40, 12, 1)                  // integer (step 1)
makeParam("mirror", "1 = mirror left and right", 0, 1, 0, 1)        // on/off (0-1, step 1)
```
- **Names:** snake_case, with the unit last (`_cm`, `_s`, `_hz`). Presets and the future control
  panel find parameters by name, so renaming one breaks saved presets.
- **Descriptions:** plain language about what you'll *see*. They become tooltips now and
  control-panel labels later.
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
- **The simulator's timing isn't the Teensy's:** effects take 13–34 µs on this PC; the Teensy
  (600 MHz Cortex-M7) is several times slower. A Teensy benchmark sketch is a planned addition.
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
- **Check it:** after adding an effect, run the Teensy compile check in the README. It catches
  anything that only builds on the PC.

## Testing checklist
- [ ] **Silence** (stop the music): does it go dark or settle calmly, not flicker?
- [ ] **Loud, bass-heavy music and quiet acoustic music:** is it lively in both?
- [ ] **Both example layouts** (dense panel with diffuser, spread strips with bare LEDs), plus your
      real room's layout.
- [ ] **Frame-rate independence:** the look shouldn't change when the simulator's frames/s drops.
- [ ] **Power:** the peak current in "Design numbers" is acceptable.
- [ ] **Teensy compile check** passes.
- [ ] **Preset:** the good settings are saved.
