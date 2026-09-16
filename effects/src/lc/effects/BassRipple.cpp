#include "BassRipple.h"

namespace lc {

BassRipple::BassRipple()
    : Effect(params_, kCount),
      params_{
          makeParam("threshold", "Extra bass jump needed on top of a detected kick (0 = a ring on every kick)", 0,
                    0.5f, 0),
          makeParam("speed_cm_s", "How fast rings expand", 20, 600, 150),
          makeParam("width_cm", "Thickness of each ring", 2, 150, 25),
          makeParam("decay_s", "How long a ring stays bright", 0.1f, 5, 1.2f),
          makeParam("color_step", "How far along the palette each new ring moves", 0, 0.5f, 0.12f),
          makeParam("background", "Brightness of the mid-band colour wash", 0, 0.5f, 0.05f),
          makeParam("random_origin", "0 = rings start at the centre, 1 = at random spots", 0, 1, 0, 1),
      } {
  for (Ring& ring : rings_) ring.active = false;
}

void BassRipple::begin(const Layout& layout) {
  (void)layout;
  for (Ring& ring : rings_) ring.active = false;
  lastSpawn_ = -1e9;
  color_ = 0;
  rng_ = 0x9E3779B9u;  // same sequence on every selection
}

float BassRipple::random01() {
  // xorshift32: deterministic and identical on every platform
  rng_ ^= rng_ << 13;
  rng_ ^= rng_ >> 17;
  rng_ ^= rng_ << 5;
  return (rng_ >> 8) / 16777216.0f;
}

void BassRipple::spawn(const Layout& layout, double now, float strength) {
  Ring* slot = &rings_[0];
  for (Ring& ring : rings_) {
    if (!ring.active) {
      slot = &ring;
      break;
    }
    if (ring.born < slot->born) slot = &ring;  // all busy: replace the oldest
  }
  bool randomOrigin = p(kRandomOrigin) >= 0.5f;
  slot->x = layout.minX() + layout.width() * (randomOrigin ? random01() : 0.5f);
  slot->y = layout.minY() + layout.height() * (randomOrigin ? random01() : 0.5f);
  slot->born = now;
  slot->strength = clamp01(strength);
  color_ += p(kColorStep);
  if (color_ > 64.0f) color_ -= 64.0f;
  slot->color = color_;
  slot->active = true;
  lastSpawn_ = now;
}

void BassRipple::render(const Layout& layout, const AudioFrame& audio, const AudioFeatures& features,
                        const RenderContext& ctx, Rgb* out) {
  (void)audio;
  // Rings follow the shared kick detection. The old rule (bassRise above 0.2) fired on about 1% of
  // frames of real hard dance, where a detected kick's bassRise is typically 0.12 (calibration/).
  // Strength comes from how hard the bass jumped, not its level, which sits high on dense mixes.
  if (features.bassHit && features.bassRise > p(kThreshold) && ctx.timeS - lastSpawn_ > 0.12)
    spawn(layout, ctx.timeS, 0.45f + 2.2f * features.bassRise);
  if (ctx.triggerPressed) spawn(layout, ctx.timeS, 0.5f + 0.5f * ctx.triggerVelocity);

  const Palette& pal = paletteOf(ctx);
  Rgb wash = pal.cycle(color_ + 0.5f) * (p(kBackground) * features.mid);
  for (size_t i = 0; i < layout.size(); i++) out[i] = wash;

  const float width = p(kWidth);
  const float maxRadius = std::sqrt(layout.width() * layout.width() + layout.height() * layout.height());
  for (Ring& ring : rings_) {
    if (!ring.active) continue;
    float age = static_cast<float>(ctx.timeS - ring.born);
    float envelope = ring.strength * std::exp(-age / p(kDecay));
    float radius = age * p(kSpeed);
    if (envelope < 0.005f || radius - 3.0f * width > maxRadius) {
      ring.active = false;
      continue;
    }
    Rgb color = pal.cycle(ring.color);
    for (size_t i = 0; i < layout.size(); i++) {
      float dx = layout[i].x - ring.x, dy = layout[i].y - ring.y;
      float z = (std::sqrt(dx * dx + dy * dy) - radius) / width;
      if (z > -3.0f && z < 3.0f) out[i] += color * (envelope * std::exp(-z * z));
    }
  }
}

}  // namespace lc
