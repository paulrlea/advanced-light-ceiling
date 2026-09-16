#include "Aurora.h"

#include "../Noise.h"

namespace lc {

namespace {
constexpr float kSurgeSpeed = 1.2f;  // fractions of the strip length per second
constexpr float kSurgeWidth = 0.18f;
}  // namespace

Aurora::Aurora()
    : Effect(params_, kCount),
      params_{
          makeParam("glow", "Overall brightness of the ribbons", 0, 1, 0.8f),
          makeParam("scale_cm", "Size of the folds (bigger = broader, calmer ribbons)", 30, 400, 80),
          makeParam("speed", "How fast the ribbons drift and fold", 0.01f, 1, 0.12f),
          makeParam("sharpness", "1 = soft haze, higher = thin bright ribbons", 1, 8, 2.5f),
          makeParam("color_drift", "How fast colours wander through the palette", 0, 1, 0.25f),
          makeParam("react", "How much loudness brightens the sky", 0, 1, 0.35f),
      } {}

void Aurora::begin(const Layout& layout) {
  grid_.build(layout);
  knots_.assign(static_cast<size_t>(grid_.strips()) * (grid_.length() / kKnot + 2) * 3, 0.0f);
  alongSpan_ = maxf(grid_.lengthCm(), 1.0f);
  surgeBorn_ = -1e9;
  loud_ = 0;
  z_ = colorZ_ = 0;
}

void Aurora::render(const Layout& layout, const AudioFrame& audio, const AudioFeatures& features,
                    const RenderContext& ctx, Rgb* out) {
  (void)audio;
  const Palette& pal = paletteOf(ctx);

  z_ += p(kSpeed) * ctx.dtS;
  colorZ_ += p(kColorDrift) * 0.2f * ctx.dtS;
  if (z_ > 4096.0) z_ -= 4096.0;
  if (colorZ_ > 4096.0) colorZ_ -= 4096.0;
  loud_ += (features.level - loud_) * (1.0f - std::exp(-ctx.dtS / 0.3f));
  if (ctx.triggerPressed) {
    surgeBorn_ = ctx.timeS;
    surgeStrength_ = 0.5f + 0.5f * ctx.triggerVelocity;
  }

  const float inv = 1.0f / p(kScale);
  const float z = static_cast<float>(z_);
  const float cz = static_cast<float>(colorZ_);
  const float sharp = p(kSharpness);
  const float glow = clamp01(p(kGlow) * (1.0f - 0.5f * p(kReact)) + p(kReact) * 1.6f * loud_ * loud_);
  const float surgeAge = static_cast<float>(ctx.timeS - surgeBorn_);
  const float surgePos = surgeAge * kSurgeSpeed;  // 0-1 along the strips, then gone
  const bool surging = surgePos < 1.0f + 2.0f * kSurgeWidth;
  const float surgeFade = surging ? surgeStrength_ * std::exp(-surgeAge / 1.2f) : 0.0f;

  const uint16_t length = grid_.length();
  const uint16_t knotCount = static_cast<uint16_t>(length / kKnot + 2);
  const float pitch = grid_.pitchCm();
  for (uint16_t s = 0; s < grid_.strips(); s++) {
    // Folds vary along the strips, where the LEDs are dense; ribbons stretch across them.
    const float c = s * grid_.spacingCm() * inv * 0.5f;
    float* k = &knots_[static_cast<size_t>(s) * knotCount * 3];
    for (uint16_t j = 0; j < knotCount; j++) {
      const float a = (j * kKnot + 0.5f) * pitch * inv;
      k[3 * j] = noise3(a * 0.5f, c, z * 0.5f + 11.0f) * 2.0f;          // warp
      k[3 * j + 1] = noise3(c * 1.5f + 40.0f, a * 0.25f, z * 0.3f);      // veil: the sky breathes
      k[3 * j + 2] = noise3(c * 0.7f + 90.0f, a * 0.15f, cz);            // colour
    }
    for (uint16_t cell = 0; cell < length; cell++) {
      const uint16_t j = cell / kKnot;
      const float t = static_cast<float>(cell % kKnot) / kKnot;
      const float warp = k[3 * j] + (k[3 * j + 3] - k[3 * j]) * t;
      const float veil = k[3 * j + 1] + (k[3 * j + 4] - k[3 * j + 1]) * t;
      const float hue = k[3 * j + 2] + (k[3 * j + 5] - k[3 * j + 2]) * t;
      const float a = (cell + 0.5f) * pitch * inv;
      const float n = noise3(a + warp, c, z);
      float v = 1.0f - std::fabs(2.0f * n - 1.0f);  // 1 at a fold's crest
      // pow() per LED is costly on the Teensy; blending repeated squares covers the range.
      const float r2 = v * v, r4 = r2 * r2, r8 = r4 * r4;
      if (sharp <= 2.0f)
        v = v + (r2 - v) * (sharp - 1.0f);
      else if (sharp <= 4.0f)
        v = r2 + (r4 - r2) * (sharp - 2.0f) * 0.5f;
      else
        v = r4 + (r8 - r4) * (sharp - 4.0f) * 0.25f;
      // A faint sky between ribbons, so the dark gaps read as depth rather than holes.
      float light = glow * (0.06f + 1.2f * v) * (0.45f + 0.75f * veil);
      if (surgeFade > 0) {
        const float d = ((cell + 0.5f) * pitch / alongSpan_ - surgePos) / kSurgeWidth;
        if (d > -2.0f && d < 2.0f) {
          const float bump = 1.0f - d * d * 0.25f;
          light += surgeFade * bump * bump * (0.4f + 0.6f * v);
        }
      }
      out[grid_.led(s, cell)] = pal.sample(hue * 1.4f - 0.2f) * clamp01(light);
    }
  }
  (void)layout;
}

}  // namespace lc
