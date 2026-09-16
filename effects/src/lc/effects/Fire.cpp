#include "Fire.h"

namespace lc {

Fire::Fire()
    : Effect(params_, kCount),
      params_{
          makeParam("height", "How far up the strips the flames usually reach", 0.1f, 1, 0.5f),
          makeParam("sparking", "How often new flames start at the base", 0, 1, 0.6f),
          makeParam("bass_fuel", "How much the bass makes the fire leap", 0, 1, 0.7f),
          makeParam("idle", "Fire size with no music (0 = it dies down)", 0, 1, 0.5f),
          makeParam("speed", "How fast the flames move", 0.3f, 2.5f, 1),
          makeParam("both_ends", "1 = flames rise from both ends and meet in the middle", 0, 1, 0, 1),
          makeParam("far_end", "1 = flames start at the other end of the strips", 0, 1, 0, 1),
      } {}

void Fire::begin(const Layout& layout) {
  grid_.build(layout);
  rng_ = Rng(kSeed);
  heat_.assign(static_cast<size_t>(grid_.strips()) * grid_.length(), 0.0f);
  stepDebt_ = 0;
  fuel_ = 0;
  flare_ = 0;
}

void Fire::step(uint16_t cells) {
  if (cells < 3) return;
  const float drive = clamp01(p(kIdle) + p(kBassFuel) * 1.5f * fuel_ + flare_);
  // Taller flames when the drive is up: heat cools more slowly per cell.
  const float height = p(kHeight) * (0.45f + 0.75f * drive);
  const float coolMax = 1.9f / (maxf(height, 0.05f) * cells) + 0.004f;
  const float sparkChance = p(kSparking) * drive;
  const uint16_t sparkZone = cells / 8 > 2 ? cells / 8 : 2;

  for (uint16_t s = 0; s < grid_.strips(); s++) {
    float* h = &heat_[static_cast<size_t>(s) * grid_.length()];
    for (uint16_t c = 0; c < cells; c++) h[c] = maxf(h[c] - rng_.next01() * coolMax, 0.0f);
    // Heat drifts away from the base, smoothing as it goes.
    for (uint16_t c = cells - 1; c >= 2; c--) h[c] = (h[c - 1] + 2.0f * h[c - 2]) / 3.0f;
    if (rng_.next01() < sparkChance) {
      const uint16_t c = static_cast<uint16_t>(rng_.below(sparkZone));
      h[c] = clamp01(h[c] + rng_.range(0.55f, 1.0f));
    }
  }
}

void Fire::render(const Layout& layout, const AudioFrame& audio, const AudioFeatures& features,
                  const RenderContext& ctx, Rgb* out) {
  (void)audio;
  const Palette& pal = paletteOf(ctx);
  const bool both = on(kBothEnds);
  const uint16_t length = grid_.length();
  const uint16_t cells = both ? static_cast<uint16_t>((length + 1) / 2) : length;

  // Bass rises fast and falls slowly, like a fire that has been fed.
  const float fuelTau = features.bass > fuel_ ? 0.05f : 0.6f;
  fuel_ += (features.bass - fuel_) * (1.0f - std::exp(-ctx.dtS / fuelTau));

  if (ctx.triggerPressed) {
    const uint16_t zone = cells / 4 > 1 ? cells / 4 : 1;
    for (uint16_t s = 0; s < grid_.strips(); s++)
      for (uint16_t c = 0; c < zone; c++) {
        float& h = heat_[static_cast<size_t>(s) * length + c];
        h = clamp01(h + ctx.triggerVelocity * rng_.range(0.6f, 1.0f));
      }
  }
  if (ctx.triggerHeld)
    flare_ = maxf(flare_, ctx.triggerVelocity);
  else
    flare_ *= std::exp(-ctx.dtS / 0.6f);

  stepDebt_ += ctx.dtS * kStepHz * p(kSpeed);
  int steps = 0;
  while (stepDebt_ >= 1.0f && steps++ < 8) {
    stepDebt_ -= 1.0f;
    step(cells);
  }
  if (stepDebt_ > 1.0f) stepDebt_ = 0;

  const bool farEnd = on(kFarEnd);
  for (uint16_t s = 0; s < grid_.strips(); s++) {
    const float* h = &heat_[static_cast<size_t>(s) * length];
    for (uint16_t c = 0; c < length; c++) {
      // Distance from the flame's base, in simulated cells.
      uint16_t fromBase = farEnd ? static_cast<uint16_t>(length - 1 - c) : c;
      if (both && fromBase >= cells) fromBase = static_cast<uint16_t>(length - 1 - fromBase);
      const float heat = h[fromBase < cells ? fromBase : cells - 1];
      const float light = clamp01(heat * 1.25f);
      out[grid_.led(s, c)] = pal.sample(clamp01(heat * 1.1f)) * (light * light);
    }
  }
  (void)layout;
}

}  // namespace lc
