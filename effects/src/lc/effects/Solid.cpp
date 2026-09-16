#include "Solid.h"

namespace lc {

Solid::Solid()
    : Effect(params_, kCount),
      params_{
          makeParam("level", "Brightness of the wash", 0, 1, 0.6f),
          makeParam("position", "Where in the palette the colour comes from (0-1)", 0, 1, 0.5f),
          makeParam("spread", "0 = one colour everywhere, 1 = the whole palette across the room", 0, 1, 0),
          makeParam("drift", "How fast the colours slide through the palette (per second)", 0, 0.2f, 0),
          makeParam("breathe", "How deeply the brightness rises and falls", 0, 1, 0),
          makeParam("breathe_s", "Seconds per breath", 1, 20, 6),
          makeParam("react", "How much loudness brightens the wash", 0, 1, 0),
      } {}

void Solid::begin(const Layout& layout) {
  diagonal_.resize(layout.size());
  for (size_t i = 0; i < layout.size(); i++)
    diagonal_[i] = 0.5f * (layout.normX(layout[i].x) + layout.normY(layout[i].y));
  bump_ = 0;
  loud_ = 0;
}

void Solid::render(const Layout& layout, const AudioFrame& audio, const AudioFeatures& features,
                   const RenderContext& ctx, Rgb* out) {
  (void)audio;
  const Palette& pal = paletteOf(ctx);

  drift_ += p(kDrift) * ctx.dtS;
  if (drift_ > 1000.0) drift_ -= 1000.0;
  breathePhase_ += ctx.dtS / p(kBreatheS);
  breathePhase_ -= std::floor(breathePhase_);

  // Bump: quick rise while the pad is held, a short fade after release.
  if (ctx.triggerHeld)
    bump_ += (ctx.triggerVelocity - bump_) * (1.0f - std::exp(-ctx.dtS / 0.04f));
  else
    bump_ *= std::exp(-ctx.dtS / 0.3f);

  // Loudness, smoothed so the wash swells rather than flickers.
  loud_ += (features.level - loud_) * (1.0f - std::exp(-ctx.dtS / 0.15f));

  const float breath = 1.0f - p(kBreathe) * (0.5f - 0.5f * std::cos(2.0f * kPi * static_cast<float>(breathePhase_)));
  const float level = clamp01(p(kLevel) * breath + p(kReact) * loud_ * loud_ * 1.5f);
  const float brightness = level + (1.0f - level) * bump_;
  const float base = p(kPosition) + static_cast<float>(drift_);
  const float spread = p(kSpread);
  const Rgb white{1, 1, 1};

  for (size_t i = 0; i < layout.size(); i++) {
    Rgb c = pal.cycle(base + spread * diagonal_[i]);
    if (bump_ > 0.001f) c = mixRgb(c, white, 0.45f * bump_);  // bumped light goes pale, like a hit of white
    out[i] = c * brightness;
  }
}

}  // namespace lc
