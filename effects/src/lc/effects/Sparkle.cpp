#include "Sparkle.h"

namespace lc {

namespace {
// Treble (display level, 0-1) below the gate spawns nothing; at kTrebleFull the rate is full. Measured
// on real hard dance: treble's median is 0.04, 75th percentile 0.11, 95th 0.31 (calibration/), so the
// old 0.05 gate with full rate at 1.0 left the ceiling nearly dark.
constexpr float kTrebleGate = 0.02f;
constexpr float kTrebleFull = 0.25f;
constexpr float kShowerRate = 150.0f;  // sparkles per second while the pad is held
}  // namespace

Sparkle::Sparkle()
    : Effect(params_, kCount),
      params_{
          makeParam("rate_per_s", "Sparkles per second when the treble is strong", 0, 200, 70),
          makeParam("burst", "Extra sparkles thrown in on each hit", 0, 40, 10, 1),
          makeParam("fade_s", "How long each sparkle takes to fade out", 0.05f, 3, 0.45f),
          makeParam("size_cm", "Radius of each sparkle", 1, 40, 9),
          makeParam("color_spread", "0 = one colour, 1 = sparkles take colours from the whole palette", 0, 1, 0.3f),
          makeParam("paleness", "How close to white each sparkle is", 0, 1, 0.55f),
      } {
  for (Spark& s : sparks_) s.active = false;
}

void Sparkle::begin(const Layout& layout) {
  (void)layout;
  for (Spark& s : sparks_) s.active = false;
  pending_ = 0;
  rng_ = 0x2545F491u;  // same sequence on every selection
}

float Sparkle::random01() {
  // xorshift32: deterministic and identical on every platform
  rng_ ^= rng_ << 13;
  rng_ ^= rng_ >> 17;
  rng_ ^= rng_ << 5;
  return (rng_ >> 8) / 16777216.0f;
}

void Sparkle::spawn(const Layout& layout, double now, float strength) {
  if (layout.size() == 0) return;
  Spark* slot = &sparks_[0];
  for (Spark& s : sparks_) {
    if (!s.active) {
      slot = &s;
      break;
    }
    if (s.born < slot->born) slot = &s;  // all busy: replace the oldest
  }
  // Centre each sparkle on a real LED so it is visible even on widely spaced strips.
  size_t led = static_cast<size_t>(random01() * layout.size());
  if (led >= layout.size()) led = layout.size() - 1;
  slot->x = layout[led].x;
  slot->y = layout[led].y;
  slot->born = now;
  slot->strength = clamp01(strength);
  slot->color = 0.5f + p(kColorSpread) * (random01() - 0.5f);
  slot->active = true;
}

void Sparkle::render(const Layout& layout, const AudioFrame& audio, const AudioFeatures& features,
                     const RenderContext& ctx, Rgb* out) {
  (void)audio;

  // Steady stream from treble energy, scaled by dtS so the rate doesn't depend on frame rate.
  const float treble = clamp01((features.treble - kTrebleGate) / (kTrebleFull - kTrebleGate));
  pending_ += (p(kRate) * treble + (ctx.triggerHeld ? kShowerRate * ctx.triggerVelocity : 0.0f)) * ctx.dtS;
  int budget = kMaxSparks;  // don't loop forever after a long frame
  while (pending_ >= 1.0f && budget-- > 0) {
    pending_ -= 1.0f;
    spawn(layout, ctx.timeS, 0.5f + 0.5f * random01());
  }
  if (pending_ > 1.0f) pending_ = 0;

  if (features.onset || features.bassHit) {
    const float strength = features.onset ? features.onsetStrength : 0.6f;
    const int n = static_cast<int>(p(kBurst) * (0.5f + 0.5f * strength) + 0.5f);
    for (int k = 0; k < n; k++) spawn(layout, ctx.timeS, 1.0f);
  }
  if (ctx.triggerPressed) {
    const int n = static_cast<int>(maxf(p(kBurst), 10.0f) * 2.0f * ctx.triggerVelocity + 0.5f);
    for (int k = 0; k < n; k++) spawn(layout, ctx.timeS, 1.0f);
  }

  for (size_t i = 0; i < layout.size(); i++) out[i] = Rgb{0, 0, 0};

  const float fade = p(kFade);
  const float radius = p(kSize);
  const float r2 = radius * radius;
  const Palette& pal = paletteOf(ctx);
  const float paleness = p(kPaleness);
  const Rgb white{1, 1, 1};
  for (Spark& s : sparks_) {
    if (!s.active) continue;
    const float t = static_cast<float>(ctx.timeS - s.born) / fade;
    if (t >= 1.0f) {
      s.active = false;
      continue;
    }
    // Squared fade looks even to the eye and reaches exactly zero at fade_s.
    const float env = s.strength * (1.0f - t) * (1.0f - t);
    const Rgb color = mixRgb(pal.cycle(s.color), white, paleness);
    for (size_t i = 0; i < layout.size(); i++) {
      const float dx = layout[i].x - s.x;
      if (dx > radius || dx < -radius) continue;
      const float dy = layout[i].y - s.y;
      const float d2 = dx * dx + dy * dy;
      if (d2 > r2) continue;
      const float w = 1.0f - d2 / r2;  // 1 at the centre LED, 0 at the rim
      out[i] += color * (env * w * w);
    }
  }
}

}  // namespace lc
