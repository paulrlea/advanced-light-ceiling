#include "Snake.h"

namespace lc {

namespace {
constexpr float kSurgeS = 0.12f;   // how quickly a kick's shove is travelled
constexpr float kTurboFactor = 3.0f;
}  // namespace

Snake::Snake()
    : Effect(params_, kCount),
      params_{
          makeParam("bpm", "Tempo the snake moves to", 60, 180, 124, 1),
          makeParam("strips_per_beat", "How many strip lengths the snake travels per beat", 0.0625f, 2, 0.25f, 0.0625f),
          makeParam("kick_push", "How far each kick shoves the snake forward, in strip lengths", 0, 1, 0.15f),
          makeParam("length_strips", "0 = grow until the ceiling is full; otherwise a fixed length in strips", 0, 8, 0, 0.25f),
          makeParam("tail_fade", "How much the body dims toward the tail (0 = even)", 0, 1, 0.5f),
          makeParam("head_glow", "How white and bright the head is", 0, 1, 0.7f),
          makeParam("spread", "How far the body's colours spread along the palette", 0, 2, 1),
          makeParam("kick_sync", "1 = pull the beat toward detected kicks so it stays in time", 0, 1, 1, 1),
      } {}

void Snake::begin(const Layout& layout) {
  grid_.build(layout);
  const uint16_t strips = grid_.strips(), length = grid_.length();
  path_.resize(static_cast<size_t>(strips) * length);
  for (uint16_t s = 0; s < strips; s++)
    for (uint16_t c = 0; c < length; c++) {
      // Up one strip, down the next: a single unbroken path across the ceiling.
      const uint16_t cell = (s % 2 == 0) ? c : static_cast<uint16_t>(length - 1 - c);
      path_[static_cast<size_t>(s) * length + c] = static_cast<uint32_t>(grid_.led(s, cell));
    }
  clock_.reset();
  lastBeats_ = 0;
  backward_ = false;
  colorBase_ = 0;
  surge_ = kick_ = 0;
  restart();
}

void Snake::restart() {
  head_ = tail_ = 0;
  clearing_ = false;
}

void Snake::render(const Layout& layout, const AudioFrame& audio, const AudioFeatures& features,
                   const RenderContext& ctx, Rgb* out) {
  (void)audio;
  const Palette& pal = paletteOf(ctx);
  for (size_t i = 0; i < layout.size(); i++) out[i] = Rgb{0, 0, 0};
  if (path_.empty()) return;

  const float stripLen = grid_.length();
  const double total = static_cast<double>(path_.size());

  clock_.update(p(kBpm), on(kKickSync), features, ctx.dtS);
  double step = (clock_.beats() - lastBeats_) * p(kStripsPerBeat) * stripLen;
  lastBeats_ = clock_.beats();
  if (ctx.triggerHeld) step *= kTurboFactor;
  if (features.bassHit) {
    surge_ += p(kKickPush) * stripLen;
    kick_ = 1.0f;
  }
  const float shove = surge_ * (1.0f - std::exp(-ctx.dtS / kSurgeS));
  surge_ -= shove;
  step += shove;
  kick_ *= std::exp(-ctx.dtS / 0.18f);

  const double fixed = p(kLength) * stripLen;
  if (fixed > 0) {
    // A fixed-length snake: runs the whole path, then turns round and comes back.
    head_ += step;
    tail_ = head_ - fixed;
    if (head_ >= total) {
      backward_ = !backward_;
      head_ = fixed - (head_ - total);
      tail_ = head_ - fixed;
      colorBase_ += 0.25f;
    }
  } else if (!clearing_) {
    head_ += step;  // growing: the tail stays where this pass began
    if (head_ >= total) {
      head_ = total;
      clearing_ = true;
    }
  } else {
    tail_ += step;  // clearing: the tail follows the same path
    if (tail_ >= total) {
      backward_ = !backward_;  // the next snake starts from the side this one finished on
      colorBase_ += 0.25f;
      restart();
    }
  }
  if (colorBase_ > 64.0f) colorBase_ -= 64.0f;

  const float bodyLen = static_cast<float>(maxf(static_cast<float>(head_ - tail_), 1.0f));
  const float level = 0.8f + 0.2f * kick_;  // kicks flash the whole snake a little
  const float spread = p(kSpread);
  const float fade = p(kTailFade);
  const float glow = p(kHeadGlow);
  const Rgb white{1, 1, 1};
  const long first = static_cast<long>(std::floor(maxf(static_cast<float>(tail_), 0.0f)));
  const long last = static_cast<long>(std::ceil(head_)) - 1;
  for (long i = first; i <= last && i < static_cast<long>(total); i++) {
    // Partial LEDs at both ends so the snake glides rather than ticks.
    const float cover = clamp01(minf(static_cast<float>(head_) - i, 1.0f)) *
                        clamp01(minf(static_cast<float>(i + 1 - tail_), 1.0f));
    if (cover <= 0) continue;
    const float fromHead = static_cast<float>(head_ - (i + 0.5));
    const float along = clamp01(fromHead / bodyLen);  // 0 at the head, 1 at the tail
    Rgb c = pal.cycle(colorBase_ + spread * static_cast<float>(i) / static_cast<float>(total));
    c = c * (1.0f - fade * along);
    const float headness = std::exp(-maxf(fromHead, 0.0f) / 1.5f) * glow;
    c = mixRgb(c, white, headness);
    out[at(static_cast<size_t>(i))] += c * (cover * level);
  }
}

}  // namespace lc
