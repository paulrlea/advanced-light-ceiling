#include "Types.h"

namespace lc {

Rgb hsv(float hue, float sat, float val) {
  hue -= std::floor(hue);
  float h6 = hue * 6.0f;
  int sector = static_cast<int>(h6);
  float f = h6 - sector;
  float p = val * (1.0f - sat);
  float q = val * (1.0f - sat * f);
  float t = val * (1.0f - sat * (1.0f - f));
  switch (sector % 6) {
    case 0: return {val, t, p};
    case 1: return {q, val, p};
    case 2: return {p, val, t};
    case 3: return {p, q, val};
    case 4: return {t, p, val};
    default: return {val, p, q};
  }
}

void toBytes(const Rgb* in, size_t count, float brightness, uint8_t* out) {
  for (size_t i = 0; i < count; i++) {
    out[3 * i] = static_cast<uint8_t>(clamp01(in[i].r * brightness) * 255.0f + 0.5f);
    out[3 * i + 1] = static_cast<uint8_t>(clamp01(in[i].g * brightness) * 255.0f + 0.5f);
    out[3 * i + 2] = static_cast<uint8_t>(clamp01(in[i].b * brightness) * 255.0f + 0.5f);
  }
}

}  // namespace lc
