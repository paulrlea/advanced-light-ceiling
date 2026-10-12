#pragma once

#include "Types.h"

namespace lc {

// Per-band normalization for effects: bands that are quiet on average (usually treble) are
// lifted toward the loudest band's average, up to kMaxBoost. What stands out is then how
// each band moves relative to its own recent history, rather than the fixed spectral tilt
// of music. The loudest band keeps its level, so the effect doesn't get dimmer overall -
// unlike the Visualizer's own "norm", which relies on the auto-gain that follows it.
//
// This works on the band values effects receive (0-1), unlike the Visualizer sketch's own
// "norm" setting, which works in the power domain before its display mapping. Use whichever
// is convenient; both can be on, though the effect is then applied twice.
//
// Usage in an effect:
//   AudioFrame bands;
//   normalizer_.apply(audio, bands, p(kNorm), p(kNormTimeS), ctx.dtS);
//   ... use bands.left[b] / bands.right[b] ...
class BandNormalizer {
 public:
  // Bands quieter than this on average are left alone, so noise is never amplified.
  static constexpr float kQuietAverage = 0.01f;
  static constexpr float kMaxBoost = 8.0f;

  void reset();

  // Writes normalized bands into `out` (out may be the same object as `in`).
  // strength: 0 = unchanged, 1 = every band's average lifted to the loudest band's.
  // averageS: seconds of music the per-band averages cover.
  void apply(const AudioFrame& in, AudioFrame& out, float strength, float averageS, float dtS);

  // The gain apply() used on `band` (1 = untouched). apply() clips its output at 1, which can
  // make two loud bands tie; multiply the raw band by this instead to compare them unclipped.
  float gain(uint8_t band, float strength) const;

 private:
  float average_[kMaxBands] = {};
  float loudest_ = 0;
  uint8_t numBands_ = 0;
};

}  // namespace lc
