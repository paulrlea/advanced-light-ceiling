#pragma once

#include "Types.h"

namespace lc {

// Smooth value noise for organic motion (aurora curtains, drifting clouds). Deterministic and
// identical on every platform. Output is 0-1; features are about 1 unit across, so scale
// positions first (e.g. x / 60 cm) and move through z over time to animate.
//
// Cost: noise3 is 8 hashes per call. On the Teensy keep it to a couple of octaves per LED, or
// evaluate at fewer points and interpolate.

inline uint32_t noiseHash(int32_t x, int32_t y, int32_t z) {
  uint32_t h = static_cast<uint32_t>(x) * 374761393u + static_cast<uint32_t>(y) * 668265263u +
               static_cast<uint32_t>(z) * 2246822519u;
  h = (h ^ (h >> 13)) * 1274126177u;
  return h ^ (h >> 16);
}

inline float noiseLattice(int32_t x, int32_t y, int32_t z) { return (noiseHash(x, y, z) >> 8) / 16777215.0f; }

inline float noiseFade(float t) { return t * t * (3.0f - 2.0f * t); }

inline float noise3(float x, float y, float z) {
  const float fx = std::floor(x), fy = std::floor(y), fz = std::floor(z);
  const int32_t ix = static_cast<int32_t>(fx), iy = static_cast<int32_t>(fy), iz = static_cast<int32_t>(fz);
  const float tx = noiseFade(x - fx), ty = noiseFade(y - fy), tz = noiseFade(z - fz);
  auto lerp = [](float a, float b, float t) { return a + (b - a) * t; };
  const float c00 = lerp(noiseLattice(ix, iy, iz), noiseLattice(ix + 1, iy, iz), tx);
  const float c10 = lerp(noiseLattice(ix, iy + 1, iz), noiseLattice(ix + 1, iy + 1, iz), tx);
  const float c01 = lerp(noiseLattice(ix, iy, iz + 1), noiseLattice(ix + 1, iy, iz + 1), tx);
  const float c11 = lerp(noiseLattice(ix, iy + 1, iz + 1), noiseLattice(ix + 1, iy + 1, iz + 1), tx);
  return lerp(lerp(c00, c10, ty), lerp(c01, c11, ty), tz);
}

// Two octaves: broad shapes plus some finer detail. Still 0-1.
inline float noise3x2(float x, float y, float z) {
  return (2.0f * noise3(x, y, z) + noise3(2.03f * x + 17.1f, 2.03f * y + 5.3f, 2.03f * z)) / 3.0f;
}

}  // namespace lc
