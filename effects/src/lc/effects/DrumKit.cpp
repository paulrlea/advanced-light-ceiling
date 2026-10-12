#include "DrumKit.h"

namespace lc {

namespace {
constexpr float kRollSlowS = 0.25f;  // stroke interval when the pad goes down
constexpr float kRollFastS = 0.06f;  // after holding it for kRollRampS
constexpr float kRollRampS = 2.0f;
}  // namespace

DrumKit::DrumKit()
    : Effect(params_, kCount),
      params_{
          makeParam("level", "Brightness", 0.05f, 1, 0.9f),
          makeParam("kick_width", "How much of the ceiling a kick lights, from the middle strips out", 0.1f, 1, 0.4f),
          makeParam("fade_s", "How long hits take to fade", 0.1f, 1.5f, 0.4f),
          makeParam("snare_speed_cm_s", "How fast a snare's crack races out to the ends", 100, 1500, 500),
          makeParam("hat_size_cm", "Length of each hat tick", 3, 40, 10),
          makeParam("hat_zone_cm", "How far in from the strip ends hats land", 10, 100, 40),
          makeParam("color_spread", "0 = one colour; 1 = kicks, snares and hats far apart in the palette", 0, 1,
                    0.6f),
          makeParam("kicks", "1 = show kicks", 0, 1, 1, 1),
          makeParam("snares", "1 = show snares and claps", 0, 1, 1, 1),
          makeParam("hats", "1 = show hats", 0, 1, 1, 1),
      } {
  for (Crack& c : cracks_) c.active = false;
  for (Tick& t : ticks_) t.active = false;
}

void DrumKit::begin(const Layout& layout) {
  grid_.build(layout);
  rng_ = Rng(kSeed);
  for (Crack& c : cracks_) c.active = false;
  for (Tick& t : ticks_) t.active = false;
  const uint16_t length = grid_.length();
  along_.assign(length, 1.0f);
  for (uint16_t c = 0; c < length; c++) {
    const float u = length > 1 ? static_cast<float>(c) / (length - 1) : 0.5f;
    along_[c] = 0.5f + 0.5f * std::sin(kPi * u);
  }
  kick_ = 0;
  kickSpread_ = 1;
  hatFar_ = false;
  heldS_ = 0;
  rollDebt_ = 0;
}

void DrumKit::crack(float strength) {
  Crack* slot = &cracks_[0];
  for (Crack& c : cracks_) {
    if (!c.active) {
      slot = &c;
      break;
    }
    if (c.age > slot->age) slot = &c;  // all busy: replace the oldest
  }
  slot->age = 0;
  slot->strength = clamp01(strength);
  slot->active = true;
}

void DrumKit::tick(float strength) {
  if (grid_.strips() == 0) return;
  Tick* slot = &ticks_[0];
  for (Tick& t : ticks_) {
    if (!t.active) {
      slot = &t;
      break;
    }
    if (t.age > slot->age) slot = &t;
  }
  const float zone = maxf(p(kHatZone) / grid_.pitchCm(), 1.0f);
  const float fromEnd = rng_.range(0.0f, zone);
  hatFar_ = !hatFar_;
  slot->cell = hatFar_ ? grid_.length() - 1 - fromEnd : fromEnd;
  slot->strip = static_cast<uint16_t>(rng_.below(grid_.strips()));
  slot->age = 0;
  slot->strength = clamp01(strength);
  slot->active = true;
}

void DrumKit::render(const Layout& layout, const AudioFrame& audio, const AudioFeatures& features,
                     const RenderContext& ctx, Rgb* out) {
  (void)audio;
  const Palette& pal = paletteOf(ctx);
  const float fade = p(kFade);
  const float dt = ctx.dtS;

  // Hits.
  if (features.kickHit && on(kKicks)) {
    kick_ = maxf(kick_, 0.6f + 0.4f * clamp01(features.bass * 1.4f));
    kickSpread_ = 0;
  }
  if (features.snareHit && on(kSnares)) crack(0.6f + 0.4f * clamp01((features.snareProb - 0.4f) / 0.5f));
  if (features.hatHit && on(kHats)) tick(0.5f + 0.5f * clamp01((features.hatProb - 0.5f) / 0.4f));

  // The pad: a stroke on the press, then a roll that tightens while it's held.
  if (ctx.triggerPressed) {
    crack(0.5f + 0.5f * ctx.triggerVelocity);
    heldS_ = 0;
    rollDebt_ = 0;
  }
  if (ctx.triggerHeld && !ctx.triggerPressed) {
    heldS_ += dt;
    const float ramp = clamp01(heldS_ / kRollRampS);
    const float interval = kRollSlowS + (kRollFastS - kRollSlowS) * ramp;
    rollDebt_ += dt / interval;
    if (rollDebt_ >= 1.0f) {
      rollDebt_ -= 1.0f;
      crack(0.55f + 0.45f * ramp);
    }
  }

  kick_ *= std::exp(-dt / (0.6f * fade));
  kickSpread_ += (1.0f - kickSpread_) * (1.0f - std::exp(-dt / fade));

  for (size_t i = 0; i < layout.size(); i++) out[i] = Rgb{0, 0, 0};

  const float level = p(kLevel);
  const float spread = p(kColorSpread);
  const Rgb white{1, 1, 1};
  const Rgb kickColor = pal.sample(0.5f - 0.35f * spread) * level;
  const Rgb snareColor = mixRgb(pal.sample(0.5f + 0.1f * spread), white, 0.35f) * level;
  const Rgb hatColor = mixRgb(pal.sample(0.5f + 0.4f * spread), white, 0.5f) * level;
  const uint16_t strips = grid_.strips(), length = grid_.length();
  if (strips == 0 || length == 0) return;

  // Kick: a glow over the middle strips that widens as it fades.
  if (kick_ > 0.01f) {
    const float mid = 0.5f * (strips - 1);
    const float width = p(kKickWidth) * (1.0f + 0.4f * kickSpread_);
    for (uint16_t s = 0; s < strips; s++) {
      const float d = mid > 0 ? std::fabs(s - mid) / mid : 0.0f;  // 0 middle strip - 1 outer strip
      const float edge = clamp01(1.0f - (d - width) / 0.2f);       // soft outside the width
      const float w = kick_ * edge * (1.0f - 0.3f * clamp01(d / maxf(width, 0.01f)));
      if (w <= 0.0f) continue;
      for (uint16_t c = 0; c < length; c++) out[grid_.led(s, c)] += kickColor * (w * along_[c]);
    }
  }

  // Snare: a bar across every strip at mid-length that splits into two fronts racing outward.
  const float speed = p(kSnareSpeed) / grid_.pitchCm();  // cells/s
  const float mid = 0.5f * (length - 1);
  for (Crack& k : cracks_) {
    if (!k.active) continue;
    k.age += dt;
    const float bright = k.strength * std::exp(-k.age / (0.8f * fade));
    const float travel = speed * k.age;
    const float maxTail = 0.35f * speed * fade;
    const float tail = travel < maxTail ? travel : maxTail;  // the tail starts at the crack
    if (bright < 0.01f || travel - tail > mid + 1.0f) {
      k.active = false;
      continue;
    }
    const Rgb color = snareColor * bright;
    for (uint16_t s = 0; s < strips; s++) {
      grid_.addStreak(s, mid + travel, tail, 1, color, out);
      grid_.addStreak(s, mid - travel, tail, -1, color, out);
    }
  }

  // Hats: short flecks near the strip ends that blink out quickly.
  const float half = 0.5f * maxf(p(kHatSize) / grid_.pitchCm(), 1.0f);
  const float hatLife = maxf(0.35f * fade, 0.05f);
  for (Tick& t : ticks_) {
    if (!t.active) continue;
    t.age += dt;
    const float bright = t.strength * std::exp(-t.age / hatLife);
    if (bright < 0.01f) {
      t.active = false;
      continue;
    }
    int first = static_cast<int>(std::floor(t.cell - half));
    int last = static_cast<int>(std::ceil(t.cell + half));
    if (first < 0) first = 0;
    if (last > length - 1) last = length - 1;
    for (int c = first; c <= last; c++) {
      const float w = clamp01(1.0f - std::fabs(c - t.cell) / (half + 0.5f));
      if (w > 0) out[grid_.led(t.strip, static_cast<uint16_t>(c))] += hatColor * (bright * w);
    }
  }
}

}  // namespace lc
