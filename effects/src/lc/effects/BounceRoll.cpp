#include "BounceRoll.h"

namespace lc {

namespace {
// bassHit is the analyzer's kick detection; the threshold only asks for extra low-end rise on top
// (0 = every kick). Wave strength follows bassRise alone: 0.6 at 0.1, never below kMinStrength.
constexpr float kBrightRise = 0.1f;
constexpr float kMinStrength = 0.35f;
constexpr float kMinGapS = 0.1f;
constexpr uint8_t kPitchBands = 5;  // bands 0-4: 43-129 Hz, where bass notes live
constexpr float kLowGate = 0.15f;   // low-end level below this shows no glow and holds the pitch
}  // namespace

BounceRoll::BounceRoll()
    : Effect(params_, kCount),
      params_{
          makeParam("threshold", "How hard a kick must hit to send a wave (0 = every kick)", 0, 0.3f, 0),
          makeParam("cross_s", "Seconds for a wave to cross the ceiling", 0.1f, 1.5f, 0.35f),
          makeParam("width", "Width of the wave front (fraction of the ceiling)", 0.03f, 0.5f, 0.12f),
          makeParam("trail", "Length of the fading trail behind the front (fraction of the ceiling)", 0, 1, 0.4f),
          makeParam("bow", "How much the front curves, like a rolling wave", 0, 0.5f, 0.15f),
          makeParam("glow", "Brightness of the column that follows the bass note", 0, 0.6f, 0.2f),
          makeParam("glide_s", "How smoothly the colour and column follow bass rolls", 0.02f, 1, 0.15f),
          makeParam("alternate", "1 = each wave goes back the other way; 0 = always left to right", 0, 1, 1, 1),
          makeParam("along_strips", "1 = waves travel along the strips instead of across them", 0, 1, 0, 1),
      } {
  for (Wave& w : waves_) w.active = false;
}

void BounceRoll::place(const Layout& layout, bool along) {
  // Across the strips by default: that is the room's side-to-side, whatever the strips' axis.
  const bool useY = (layout.grid().axis == StripAxis::Vertical) == along;
  travel_.resize(layout.size());
  side_.resize(layout.size());
  for (size_t i = 0; i < layout.size(); i++) {
    const float nx = layout.normX(layout[i].x), ny = layout.normY(layout[i].y);
    travel_[i] = useY ? ny : nx;
    side_[i] = 2.0f * (useY ? nx : ny) - 1.0f;
  }
  builtAlong_ = along;
}

void BounceRoll::begin(const Layout& layout) {
  place(layout, on(kAlong));
  for (Wave& w : waves_) w.active = false;
  nextLeftToRight_ = true;
  lastWave_ = -1e9;
  pitch_ = pitchTarget_ = 0.3f;
  lowLevel_ = lowTarget_ = 0;
}

void BounceRoll::launch(double now, float strength) {
  Wave* slot = &waves_[0];
  for (Wave& w : waves_) {
    if (!w.active) {
      slot = &w;
      break;
    }
    if (w.born < slot->born) slot = &w;
  }
  *slot = Wave{now, clamp01(strength), pitch_, nextLeftToRight_, true};
  if (on(kAlternate)) nextLeftToRight_ = !nextLeftToRight_;
  lastWave_ = now;
}

void BounceRoll::render(const Layout& layout, const AudioFrame& audio, const AudioFeatures& features,
                        const RenderContext& ctx, Rgb* out) {
  if (on(kAlong) != builtAlong_) place(layout, on(kAlong));
  const Palette& pal = paletteOf(ctx);

  // Bass pitch: a centroid of the lowest bands, weighted hard toward the loudest (levels are
  // compressed for display, so small differences matter), then glided.
  const uint8_t bands = audio.numBands < kPitchBands ? audio.numBands : kPitchBands;
  if (ctx.audioFresh && bands > 1) {
    float lowest = 1.0f, loudest = 0.0f;
    float level[kPitchBands];
    for (uint8_t b = 0; b < bands; b++) {
      level[b] = 0.5f * (audio.left[b] + audio.right[b]);
      lowest = level[b] < lowest ? level[b] : lowest;
      loudest = maxf(loudest, level[b]);
    }
    if (loudest > kLowGate) {
      float sum = 0, weighted = 0;
      for (uint8_t b = 0; b < bands; b++) {
        float w = level[b] - lowest;
        w *= w;
        w *= w;
        sum += w;
        weighted += w * b;
      }
      if (sum > 1e-6f) pitchTarget_ = clamp01(weighted / sum / (bands - 1) * 1.6f);  // most bass sits low
    }
    lowTarget_ = loudest;
  }
  // Glide every LED frame toward the latest audio frame's values.
  pitch_ += (pitchTarget_ - pitch_) * (1.0f - std::exp(-ctx.dtS / p(kGlideS)));
  lowLevel_ += (lowTarget_ - lowLevel_) * (1.0f - std::exp(-ctx.dtS / 0.08f));

  if (features.bassHit && features.bassRise > p(kThreshold) && ctx.timeS - lastWave_ > kMinGapS)
    launch(ctx.timeS, maxf(kMinStrength, 0.6f + 3.0f * (features.bassRise - kBrightRise)));
  if (ctx.triggerPressed) launch(ctx.timeS, 0.6f + 0.4f * ctx.triggerVelocity);

  const float width = p(kWidth);
  const float trail = p(kTrail);
  const float bow = p(kBow);
  const float glow = p(kGlow) * clamp01((lowLevel_ - kLowGate) / 0.35f);
  const Rgb glowColor = pal.sample(pitch_) * glow;

  // Wave fronts for this frame: position 0-1 of each front along its own direction.
  float front[kMaxWaves];
  for (int k = 0; k < kMaxWaves; k++) {
    Wave& w = waves_[k];
    front[k] = 0;
    if (!w.active) continue;
    front[k] = static_cast<float>(ctx.timeS - w.born) / p(kCrossS);
    if (front[k] - trail - bow - width > 1.0f) w.active = false;
  }

  for (size_t i = 0; i < layout.size(); i++) {
    const float t = travel_[i];
    Rgb c{0, 0, 0};
    if (glow > 0.003f) {
      const float d = (t - pitch_) / 0.12f;
      if (d > -2.0f && d < 2.0f) {
        const float g = 1.0f - 0.25f * d * d;
        c += glowColor * (g * g);
      }
    }
    for (int k = 0; k < kMaxWaves; k++) {
      const Wave& w = waves_[k];
      if (!w.active) continue;
      const float pos = w.leftToRight ? t : 1.0f - t;
      // The middle of the front leads its edges by `bow`.
      const float lead = bow * (1.0f - side_[i] * side_[i]);
      const float behind = front[k] + lead - pos;  // > 0: the front has passed this LED
      float v = 0;
      if (behind > -width && behind < width) {
        const float z = behind / width;
        v = 1.0f - z * z;
      } else if (trail > 0 && behind >= width && behind < width + trail) {
        const float u = 1.0f - (behind - width) / trail;
        v = 0.6f * u * u;
      }
      if (v > 0) c += pal.cycle(w.color) * (w.strength * v);
    }
    out[i] = c;
  }
}

}  // namespace lc
