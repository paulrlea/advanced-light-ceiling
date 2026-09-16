#include "Rain.h"

namespace lc {

namespace {
constexpr float kTrebleGate = 0.05f;  // treble below this counts as none (noise)
constexpr float kDownpourRate = 120;  // extra drops per second at full downpour
}  // namespace

Rain::Rain()
    : Effect(params_, kCount),
      params_{
          makeParam("rate_per_s", "Drops per second when the treble is at full level", 0, 80, 30),
          makeParam("calm_rate", "Drops per second that keep falling with no music", 0, 20, 3),
          makeParam("burst", "Extra drops on each hit", 0, 20, 3, 1),
          makeParam("speed_cm_s", "How fast drops fall", 30, 800, 220),
          makeParam("tail_cm", "Length of each drop's fading tail", 5, 150, 45),
          makeParam("color_spread", "0 = one colour, 1 = drops take colours from the whole palette", 0, 1, 0.35f),
          makeParam("reverse", "1 = drops fall the other way along the strips", 0, 1, 0, 1),
      } {
  for (Drop& d : drops_) d.active = false;
}

void Rain::begin(const Layout& layout) {
  grid_.build(layout);
  rng_ = Rng(kSeed);
  for (Drop& d : drops_) d.active = false;
  pending_ = 0;
  downpour_ = 0;
}

void Rain::spawn(float strength, float speedScale) {
  if (grid_.strips() == 0) return;
  Drop* slot = nullptr;
  for (Drop& d : drops_) {
    if (!d.active) {
      slot = &d;
      break;
    }
  }
  if (!slot) return;  // the sky is full; skip rather than cut a visible drop short
  const float pitch = grid_.pitchCm();
  slot->strip = static_cast<uint16_t>(rng_.below(grid_.strips()));
  slot->speed = p(kSpeed) / pitch * speedScale * rng_.range(0.75f, 1.25f);
  slot->tail = p(kTail) / pitch * rng_.range(0.7f, 1.3f);
  slot->head = -rng_.range(0.0f, 3.0f);  // stagger entries so bursts don't arrive as a line
  slot->brightness = clamp01(strength) * rng_.range(0.6f, 1.0f);
  slot->color = 0.5f + p(kColorSpread) * rng_.range(-0.5f, 0.5f);
  slot->active = true;
}

void Rain::render(const Layout& layout, const AudioFrame& audio, const AudioFeatures& features,
                  const RenderContext& ctx, Rgb* out) {
  (void)audio;
  const Palette& pal = paletteOf(ctx);

  downpour_ += ((ctx.triggerHeld ? 1.0f : 0.0f) - downpour_) * (1.0f - std::exp(-ctx.dtS / 0.25f));
  const float treble = clamp01((features.treble - kTrebleGate) / (1.0f - kTrebleGate));

  pending_ += (p(kCalmRate) + p(kRate) * treble + kDownpourRate * downpour_) * ctx.dtS;
  int budget = kMaxDrops;
  const float speedScale = 1.0f + 0.6f * downpour_;
  while (pending_ >= 1.0f && budget-- > 0) {
    pending_ -= 1.0f;
    spawn(0.55f + 0.45f * maxf(treble, downpour_), speedScale);
  }
  if (pending_ > 1.0f) pending_ = 0;
  if (features.onset) {
    const int n = static_cast<int>(p(kBurst) * (0.5f + 0.5f * features.onsetStrength) + 0.5f);
    for (int k = 0; k < n; k++) spawn(1.0f, speedScale);
  }
  if (ctx.triggerPressed) {
    for (int k = 0; k < 12; k++) spawn(ctx.triggerVelocity, 1.3f);
  }

  for (size_t i = 0; i < layout.size(); i++) out[i] = Rgb{0, 0, 0};

  const bool reverse = on(kReverse);
  const float end = static_cast<float>(grid_.length());
  const Rgb white{1, 1, 1};
  for (Drop& d : drops_) {
    if (!d.active) continue;
    d.head += d.speed * ctx.dtS;
    if (d.head - d.tail > end) {
      d.active = false;
      continue;
    }
    // A slightly paler head reads as a glint of water.
    const Rgb color = mixRgb(pal.sample(d.color), white, 0.15f) * d.brightness;
    const float head = reverse ? end - 1.0f - d.head : d.head;
    grid_.addStreak(d.strip, head, d.tail, reverse ? -1 : 1, color, out);
  }
}

}  // namespace lc
