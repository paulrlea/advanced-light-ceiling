#include "KickRush.h"

namespace lc {

namespace {
// A detected kick's bassRise is 0.10-0.21 on real hard dance (5th-95th percentile, median 0.12;
// calibration/). The threshold adds to the analyzer's own 0.1.
constexpr float kKickRise = 0.1f;
constexpr float kMinGapS = 0.1f;
}  // namespace

KickRush::KickRush()
    : Effect(params_, kCount),
      params_{
          makeParam("threshold", "How hard a kick must hit to send a bar (0 = every kick)", 0, 0.3f, 0.02f),
          makeParam("speed_cm_s", "How fast bars race along the strips", 200, 4000, 1200),
          makeParam("length_cm", "Length of each bar, head to the end of its fading tail", 10, 250, 80),
          makeParam("fade", "How much a bar dims by the time it reaches the far end", 0, 1, 0.3f),
          makeParam("tint", "0 = white bars, 1 = palette colours", 0, 1, 0),
          makeParam("reverse", "1 = bars run the other way along the strips", 0, 1, 0, 1),
          makeParam("both_ends", "1 = bars start at both ends and cross in the middle", 0, 1, 0, 1),
      } {
  for (Bar& b : bars_) b.active = false;
}

void KickRush::begin(const Layout& layout) {
  grid_.build(layout);
  for (Bar& b : bars_) b.active = false;
  lastRush_ = -1e9;
  color_ = 0;
}

void KickRush::launch(double now, float strength) {
  Bar* slot = &bars_[0];
  for (Bar& b : bars_) {
    if (!b.active) {
      slot = &b;
      break;
    }
    if (b.born < slot->born) slot = &b;
  }
  color_ += 0.17f;
  if (color_ > 64.0f) color_ -= 64.0f;
  *slot = Bar{now, clamp01(strength), color_, true};
  lastRush_ = now;
}

void KickRush::render(const Layout& layout, const AudioFrame& audio, const AudioFeatures& features,
                      const RenderContext& ctx, Rgb* out) {
  (void)audio;
  const Palette& pal = paletteOf(ctx);

  if (features.bassHit && features.bassRise > kKickRise + p(kThreshold) && ctx.timeS - lastRush_ > kMinGapS) {
    // Just over the threshold is still clearly visible; the hardest kicks are full white.
    launch(ctx.timeS, 0.55f + 4.0f * (features.bassRise - kKickRise - p(kThreshold)));
  }
  if (ctx.triggerPressed) launch(ctx.timeS, 0.6f + 0.4f * ctx.triggerVelocity);

  for (size_t i = 0; i < layout.size(); i++) out[i] = Rgb{0, 0, 0};

  const float pitch = grid_.pitchCm();
  const float end = static_cast<float>(grid_.length());
  const float tail = p(kLength) / pitch;
  const float speed = p(kSpeed) / pitch;  // cells per second
  const bool reverse = on(kReverse);
  const bool both = on(kBothEnds);
  const Rgb white{1, 1, 1};
  for (Bar& b : bars_) {
    if (!b.active) continue;
    const float head = static_cast<float>(ctx.timeS - b.born) * speed;
    const float travel = both ? 0.5f * end : end;
    if (head - tail > travel + 1.0f) {
      b.active = false;
      continue;
    }
    const float progress = clamp01(head / maxf(travel, 1.0f));
    const float level = b.strength * (1.0f - p(kFade) * progress);
    const Rgb color = mixRgb(white, pal.cycle(b.color), p(kTint)) * level;
    for (uint16_t s = 0; s < grid_.strips(); s++) {
      if (both) {
        grid_.addStreak(s, head, tail, 1, color, out);
        grid_.addStreak(s, end - 1.0f - head, tail, -1, color, out);
      } else if (reverse) {
        grid_.addStreak(s, end - 1.0f - head, tail, -1, color, out);
      } else {
        grid_.addStreak(s, head, tail, 1, color, out);
      }
    }
  }
}

}  // namespace lc
