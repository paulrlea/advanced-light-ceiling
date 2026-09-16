#include "RainbowFlow.h"

namespace lc {

namespace {
constexpr float kGlideBeats = 0.3f;  // a beat step eases over this much of the beat
}  // namespace

RainbowFlow::RainbowFlow()
    : Effect(params_, kCount),
      params_{
          makeParam("speed", "Smooth scroll speed (palette lengths per second; negative = reverse)", -0.5f, 0.5f,
                    0.08f),
          makeParam("repeats", "How many times the palette spans the room", 0.25f, 4, 1),
          makeParam("angle", "Direction: 0 = along the strips, 0.25 = across them (0-1 = all the way round)", 0, 1, 0),
          makeParam("level", "Brightness", 0.05f, 1, 0.8f),
          makeParam("bpm", "Tempo for stepping on the beat", 60, 180, 124, 1),
          makeParam("beat_step", "How far the colours move on each beat", 0.02f, 0.5f, 0.125f),
          makeParam("on_beat", "1 = step once per beat at the bpm; 0 = scroll smoothly", 0, 1, 0, 1),
          makeParam("kick_sync", "1 = pull the beat toward detected kicks so it stays in time", 0, 1, 1, 1),
      } {}

void RainbowFlow::begin(const Layout& layout) {
  const float cx = layout.minX() + 0.5f * layout.width();
  const float cy = layout.minY() + 0.5f * layout.height();
  const float half = maxf(0.5f * maxf(layout.width(), layout.height()), 1.0f);
  dx_.resize(layout.size());
  dy_.resize(layout.size());
  for (size_t i = 0; i < layout.size(); i++) {
    dx_[i] = (layout[i].x - cx) / half;
    dy_[i] = (layout[i].y - cy) / half;
  }
  clock_.reset();
  drift_ = 0;
  jumpTarget_ = jump_ = 0;
}

void RainbowFlow::render(const Layout& layout, const AudioFrame& audio, const AudioFeatures& features,
                         const RenderContext& ctx, Rgb* out) {
  (void)audio;
  const Palette& pal = paletteOf(ctx);
  clock_.update(p(kBpm), on(kKickSync), features, ctx.dtS);

  float offset;
  if (on(kOnBeat)) {
    const float glide = clamp01(clock_.phase() / kGlideBeats);
    const float eased = glide * glide * (3.0f - 2.0f * glide);
    const double steps = static_cast<double>(clock_.beatIndex()) + eased;
    offset = static_cast<float>(std::fmod(steps * p(kStep), 1024.0));
  } else {
    drift_ += p(kSpeed) * ctx.dtS;
    drift_ = std::fmod(drift_, 1024.0);
    offset = static_cast<float>(drift_);
  }
  if (ctx.triggerPressed) jumpTarget_ += 0.5f;
  jump_ += (jumpTarget_ - jump_) * (1.0f - std::exp(-ctx.dtS / 0.08f));
  if (jumpTarget_ > 64.0f) {
    jumpTarget_ -= 64.0f;
    jump_ -= 64.0f;
  }

  // Angle 0 runs along the strips, where the LEDs are dense enough for a smooth gradient.
  const float angle = (p(kAngle) + (layout.grid().axis == StripAxis::Vertical ? 0.25f : 0.0f)) * 2.0f * kPi;
  const float ux = std::cos(angle), uy = std::sin(angle);
  const float repeats = 0.5f * p(kRepeats);
  const float level = p(kLevel);
  const float shift = offset + jump_;
  for (size_t i = 0; i < layout.size(); i++) {
    const float along = dx_[i] * ux + dy_[i] * uy;  // -1..1 across the room
    out[i] = pal.cycle(along * repeats - shift) * level;
  }
}

}  // namespace lc
