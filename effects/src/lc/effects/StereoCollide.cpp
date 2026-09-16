#include "StereoCollide.h"

namespace lc {

StereoCollide::StereoCollide()
    : Effect(params_, kCount),
      params_{
          makeParam("reach", "How far each side pushes in at a given loudness", 0.2f, 2, 1),
          makeParam("smooth_s", "How gently each side follows its channel's loudness", 0.02f, 1, 0.12f),
          makeParam("pulse", "Brightness of the waves sent in on each kick", 0, 1, 0.7f),
          makeParam("speed_cm_s", "How fast waves travel", 50, 800, 260),
          makeParam("width", "Softness of the fronts and waves (fraction of the ceiling)", 0.02f, 0.3f, 0.08f),
          makeParam("flare", "How white it flashes where the two sides meet", 0, 1, 0.6f),
          makeParam("across", "0 = sides are the ends of the strips, 1 = the outer strips", 0, 1, 0, 1),
      } {
  for (Wave& w : waves_) w.active = false;
}

void StereoCollide::place(const Layout& layout, bool across) {
  // Default: along the strips, where there are many LEDs to show a smooth front.
  const bool useY = (layout.grid().axis == StripAxis::Vertical) != across;
  along_.resize(layout.size());
  for (size_t i = 0; i < layout.size(); i++)
    along_[i] = useY ? layout.normY(layout[i].y) : layout.normX(layout[i].x);
  spanCm_ = maxf(useY ? layout.height() : layout.width(), 1.0f);
  builtAcross_ = across;
}

void StereoCollide::begin(const Layout& layout) {
  place(layout, on(kAcross));
  for (Wave& w : waves_) w.active = false;
  left_ = right_ = 0;
}

void StereoCollide::launch(double now, uint8_t side, float strength) {
  Wave* slot = &waves_[0];
  for (Wave& w : waves_) {
    if (!w.active) {
      slot = &w;
      break;
    }
    if (w.born < slot->born) slot = &w;
  }
  slot->born = now;
  slot->strength = clamp01(strength);
  slot->side = side;
  slot->active = true;
}

void StereoCollide::render(const Layout& layout, const AudioFrame& audio, const AudioFeatures& features,
                           const RenderContext& ctx, Rgb* out) {
  if (on(kAcross) != builtAcross_) place(layout, on(kAcross));
  const Palette& pal = paletteOf(ctx);

  float l = 0, r = 0;
  for (uint8_t b = 0; b < audio.numBands; b++) {
    l += audio.left[b];
    r += audio.right[b];
  }
  if (audio.numBands > 0) {
    l = clamp01(1.6f * l / audio.numBands);
    r = clamp01(1.6f * r / audio.numBands);
  }
  const float kL = 1.0f - std::exp(-ctx.dtS / (l > left_ ? 0.03f : p(kSmooth)));
  const float kR = 1.0f - std::exp(-ctx.dtS / (r > right_ ? 0.03f : p(kSmooth)));
  left_ += (l - left_) * kL;
  right_ += (r - right_) * kR;

  // Waves on kicks: onsets (hats included) come too often for waves to read as separate.
  if (features.bassHit && p(kPulse) > 0) {
    const float total = maxf(l + r, 1e-3f);
    const float strength = p(kPulse) * (0.6f + 0.4f * clamp01(1.5f * features.bass));
    if (l / total > 0.3f) launch(ctx.timeS, 0, strength * clamp01(2.0f * l / total));
    if (r / total > 0.3f) launch(ctx.timeS, 1, strength * clamp01(2.0f * r / total));
  }
  if (ctx.triggerPressed) {
    launch(ctx.timeS, 0, 0.6f + 0.4f * ctx.triggerVelocity);
    launch(ctx.timeS, 1, 0.6f + 0.4f * ctx.triggerVelocity);
  }

  const float width = p(kWidth);
  // At full reach both fronts arrive at the middle together.
  const float frontL = 0.52f * clamp01(p(kReach) * left_);
  const float frontR = 0.52f * clamp01(p(kReach) * right_);
  const float speed = p(kSpeed) / spanCm_;  // fraction of the ceiling per second

  // Wave positions for this frame (0-1 from their own end).
  float pos[kMaxWaves];
  for (int k = 0; k < kMaxWaves; k++) {
    Wave& w = waves_[k];
    pos[k] = 0;
    if (!w.active) continue;
    pos[k] = static_cast<float>(ctx.timeS - w.born) * speed;
    if (pos[k] > 1.0f + 3.0f * width) w.active = false;
  }

  const float gainL = 0.4f + 0.6f * clamp01(1.5f * left_);
  const float gainR = 0.4f + 0.6f * clamp01(1.5f * right_);
  const Rgb colorL = pal.sample(0.15f);
  const Rgb colorR = pal.sample(0.85f);
  const Rgb white{1, 1, 1};
  const float flare = p(kFlare);
  for (size_t i = 0; i < layout.size(); i++) {
    const float a = along_[i];
    const float b = 1.0f - a;  // distance from the right end
    // Each side: a filled body behind a bright crest at its moving front. Only crests (and waves)
    // flare when they meet, so a loud track lights a clash line rather than turning white.
    float bodyL = 0, bodyR = 0, crestL = 0, crestR = 0;
    if (frontL > 0.005f) {
      if (a < frontL) bodyL = 0.2f + 0.35f * (a / frontL) * (a / frontL);
      const float z = (a - frontL) / width;
      if (z > -1.0f && z < 1.0f) crestL = (1.0f - z * z) * gainL;
    }
    if (frontR > 0.005f) {
      if (b < frontR) bodyR = 0.2f + 0.35f * (b / frontR) * (b / frontR);
      const float z = (b - frontR) / width;
      if (z > -1.0f && z < 1.0f) crestR = (1.0f - z * z) * gainR;
    }
    for (int k = 0; k < kMaxWaves; k++) {
      const Wave& w = waves_[k];
      if (!w.active) continue;
      const float z = ((w.side == 0 ? a : b) - pos[k]) / width;
      if (z <= -1.0f || z >= 1.0f) continue;
      const float bump = w.strength * (1.0f - z * z);
      if (w.side == 0)
        crestL = maxf(crestL, bump);
      else
        crestR = maxf(crestR, bump);
    }
    const float iL = maxf(bodyL * gainL, crestL), iR = maxf(bodyR * gainR, crestR);
    const float meet = crestL < crestR ? crestL : crestR;
    Rgb c = colorL * (iL * iL) + colorR * (iR * iR);
    if (meet > 0.01f) c = mixRgb(c, white * clamp01(1.5f * meet), clamp01(flare * 2.0f * meet));
    out[i] = c;
  }
}

}  // namespace lc
