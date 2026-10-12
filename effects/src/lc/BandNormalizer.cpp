#include "BandNormalizer.h"

namespace lc {

void BandNormalizer::reset() {
  for (float& a : average_) a = 0;
  loudest_ = 0;
  numBands_ = 0;
}

void BandNormalizer::apply(const AudioFrame& in, AudioFrame& out, float strength, float averageS, float dtS) {
  const uint8_t n = in.numBands;
  if (&out != &in) out = in;
  if (n == 0 || strength <= 0) return;

  if (n != numBands_) {
    reset();
    numBands_ = n;
  }

  const float rate = 1.0f - std::exp(-dtS / maxf(averageS, 0.05f));
  float loudest = 0;
  for (uint8_t b = 0; b < n; b++) {
    average_[b] += (0.5f * (in.left[b] + in.right[b]) - average_[b]) * rate;
    loudest = maxf(loudest, average_[b]);
  }
  loudest_ = loudest;
  if (loudest <= kQuietAverage) return;  // nothing playing: leave the (already zero) values alone

  // Lift quieter bands toward the loudest band, which is left alone, so overall
  // brightness stays put (effects have no auto-gain after this).
  for (uint8_t b = 0; b < n; b++) {
    const float g = gain(b, strength);
    out.left[b] = clamp01(in.left[b] * g);
    out.right[b] = clamp01(in.right[b] * g);
  }
}

float BandNormalizer::gain(uint8_t band, float strength) const {
  if (band >= numBands_ || strength <= 0 || loudest_ <= kQuietAverage || average_[band] <= kQuietAverage)
    return 1.0f;
  return std::pow(clampf(loudest_ / average_[band], 1.0f, kMaxBoost), strength);
}

}  // namespace lc
