#include "Chase.h"

namespace lc {

Chase::Chase()
    : Effect(params_, kCount),
      params_{
          makeParam("bpm", "Tempo the chase moves to", 60, 180, 124, 1),
          makeParam("steps_per_beat", "How many strips the chase moves per beat", 0.25f, 4, 1, 0.25f),
          makeParam("pattern", "0 sweep, 1 bounce, 2 out from the centre, 3 fill up then clear", 0, 3, 0, 1),
          makeParam("tail", "Length of the fading trail, in strips", 0, 6, 1.5f),
          makeParam("width", "Width of each bar, in strips", 0.3f, 3, 1),
          makeParam("react", "How much kicks punch up the brightness (0 = steady)", 0, 1, 0.7f),
          makeParam("kick_sync", "1 = pull the beat toward detected kicks so it stays in time", 0, 1, 1, 1),
          makeParam("glide", "1 = bars slide smoothly; 0 = they jump strip to strip", 0, 1, 1, 1),
          makeParam("along_strips", "1 = bars run along the strips instead of across them", 0, 1, 0, 1),
      } {}

void Chase::place(const Layout& layout, bool along) {
  lanePos_.resize(layout.size());
  if (!along) {
    lanes_ = maxf(grid_.strips(), 1);
    for (size_t i = 0; i < layout.size(); i++) lanePos_[i] = layout[i].strip;
  } else {
    // Bars along the strips are as wide as the strips are apart, so both directions feel alike.
    const float laneCm = maxf(grid_.spacingCm(), 4.0f * grid_.pitchCm());
    lanes_ = maxf(std::floor(grid_.lengthCm() / laneCm + 0.5f), 2.0f);
    for (uint16_t s = 0; s < grid_.strips(); s++)
      for (uint16_t c = 0; c < grid_.length(); c++)
        lanePos_[grid_.led(s, c)] = (c + 0.5f) / grid_.length() * lanes_ - 0.5f;
  }
  builtAlong_ = along;
}

void Chase::begin(const Layout& layout) {
  grid_.build(layout);
  place(layout, on(kAlong));
  clock_.reset();
  pos_ = lastBeats_ = 0;
  direction_ = 1;
  kick_ = 0;
}

void Chase::render(const Layout& layout, const AudioFrame& audio, const AudioFeatures& features,
                   const RenderContext& ctx, Rgb* out) {
  (void)audio;
  if (on(kAlong) != builtAlong_) place(layout, on(kAlong));
  const Palette& pal = paletteOf(ctx);

  clock_.update(p(kBpm), on(kKickSync), features, ctx.dtS);
  if (ctx.triggerPressed) direction_ = -direction_;
  pos_ += (clock_.beats() - lastBeats_) * p(kStepsPerBeat) * direction_;
  lastBeats_ = clock_.beats();
  if (pos_ > 1e6 || pos_ < -1e6) pos_ = std::fmod(pos_, 1000.0 * lanes_);

  if (features.bassHit) kick_ = 1.0f;
  kick_ *= std::exp(-ctx.dtS / 0.18f);
  const float react = p(kReact);
  // Between kicks the bars dim by up to 75%; a kick brings them back to full.
  const float brightness = (1.0f - 0.75f * react) + 0.75f * react * kick_;

  const float lanes = lanes_;
  const double travelled = on(kGlide) ? pos_ : std::floor(pos_);
  const int pattern = static_cast<int>(p(kPattern));
  const float width = p(kWidth);
  const float tail = p(kTail);
  const float lap = static_cast<float>(std::floor(travelled / lanes));

  // Where the head is, and which way it's moving, in lanes.
  float head;
  float span = lanes;  // the distance the pattern repeats over
  int moving = direction_;
  if (pattern == kBounce) {
    const float period = maxf(2.0f * (lanes - 1.0f), 1.0f);
    float t = static_cast<float>(std::fmod(travelled, static_cast<double>(period)));
    if (t < 0) t += period;
    if (t <= period * 0.5f) {
      head = t;
      moving = 1;
    } else {
      head = period - t;
      moving = -1;
    }
  } else if (pattern == kCentreOut) {
    span = maxf(lanes * 0.5f, 1.0f);
    float t = static_cast<float>(std::fmod(travelled, static_cast<double>(span)));
    if (t < 0) t += span;
    head = t;
    moving = 1;
  } else {
    float t = static_cast<float>(std::fmod(travelled, static_cast<double>(lanes)));
    if (t < 0) t += lanes;
    head = t;
  }

  const float centre = (lanes - 1.0f) * 0.5f;
  for (size_t i = 0; i < layout.size(); i++) {
    float x = lanePos_[i];
    float v = 0;
    if (pattern == kFill) {
      // Lanes light one per step in the direction of travel, then all clear together.
      const float filled = static_cast<float>(std::fmod(std::fabs(travelled), static_cast<double>(lanes + 1.0f)));
      const float fromStart = direction_ > 0 ? x : lanes - 1.0f - x;
      if (fromStart < filled - 0.5f) v = 1.0f;
      else if (fromStart < filled + 0.5f) v = clamp01(filled + 0.5f - fromStart);
      if (v > 0 && fromStart < filled - 1.5f) v *= 0.55f;  // the newest lane stands out
    } else {
      if (pattern == kCentreOut) x = std::fabs(x - centre) - (static_cast<int>(lanes) % 2 == 0 ? 0.5f : 0.0f);
      // Distance behind the head along the direction of motion, wrapping for the sweep.
      float behind = (head - x) * moving;
      if (pattern == kSweep) {
        if (behind < -0.5f * span) behind += span;
        if (behind > 0.5f * span + tail) behind -= span;
      }
      const float halfW = 0.5f * width;
      if (behind > -halfW - 0.5f && behind < halfW + 0.5f) {
        v = clamp01(halfW + 0.5f - std::fabs(behind));  // the bar, anti-aliased at its edges
      }
      if (tail > 0 && behind > halfW && behind < halfW + tail) {
        const float t = 1.0f - (behind - halfW) / tail;
        v = maxf(v, 0.7f * t * t);
      }
    }
    if (v <= 0) {
      out[i] = Rgb{0, 0, 0};
      continue;
    }
    const float u = lanePos_[i] / maxf(lanes - 1.0f, 1.0f);
    out[i] = pal.cycle(0.5f * u + 0.13f * lap) * (v * brightness);
  }
}

}  // namespace lc
