#include "KickStack.h"

namespace lc {

namespace {
constexpr float kMinGapS = 0.1f;   // kicks closer than this count once
constexpr float kIdleS = 6.0f;     // no kicks for this long: the stack fades out...
constexpr float kIdleFadeS = 2.0f; // ...over this long, then starts again empty
constexpr float kRiseFactor = 1.5f;  // a bar leaving takes this many fall times to drop out
}  // namespace

KickStack::KickStack()
    : Effect(params_, kCount),
      params_{
          makeParam("bars", "How many bars fill the ceiling", 2, kMaxBars, 8, 1),
          makeParam("fall_s", "How long a bar takes to fall onto the stack", 0.05f, 1.0f, 0.3f),
          makeParam("threshold", "How hard a kick must hit to count (0 = every kick)", 0, 0.3f, 0),
          makeParam("hold_kicks", "Kicks to pulse while full before bars start coming off", 0, 16, 4, 1),
          makeParam("gap", "Dark space between bars, as a share of each bar", 0, 0.6f, 0.15f),
          makeParam("spread", "How far the bars' colours spread along the palette", 0, 1, 1),
          makeParam("flash", "How brightly a bar flashes white when it lands", 0, 1, 0.6f),
          makeParam("reverse", "1 = bars fall the other way along the strips", 0, 1, 0, 1),
      } {
  for (Flyer& f : flyers_) f.active = false;
  for (double& t : landedAt_) t = -1e9;
}

void KickStack::begin(const Layout& layout) {
  grid_.build(layout);
  for (Flyer& f : flyers_) f.active = false;
  for (double& t : landedAt_) t = -1e9;
  stacked_ = inFlight_ = holdLeft_ = low_ = 0;
  filling_ = true;
  bars_ = static_cast<int>(p(kBars));
  lastKick_ = pulseAt_ = -1e9;
  colorBase_ = 0;
}

void KickStack::launch(double now, int slot, bool rising) {
  Flyer* free = nullptr;
  for (Flyer& f : flyers_)
    if (!f.active) {
      free = &f;
      break;
    }
  if (!free) {  // pool full: the oldest goes
    free = &flyers_[0];
    for (Flyer& f : flyers_)
      if (f.born < free->born) free = &f;
    if (!free->rising) {  // land it now so the count stays right
      stacked_++;
      inFlight_--;
      landedAt_[free->slot] = now;
    }
  }
  *free = Flyer{now, slot, 0, rising, true};
}

void KickStack::kick(double now) {
  lastKick_ = now;
  if (filling_) {
    if (stacked_ + inFlight_ < bars_) {
      launch(now, stacked_ + inFlight_, false);
      inFlight_++;
    }
    if (stacked_ + inFlight_ >= bars_) {
      filling_ = false;
      holdLeft_ = static_cast<int>(p(kHoldKicks));
    }
    return;
  }
  if (inFlight_ > 0) return;  // the last bars are still falling: let the ceiling fill first
  if (holdLeft_ > 0) {
    holdLeft_--;
    pulseAt_ = now;
    return;
  }
  if (stacked_ > 0) {  // the bottom bar drops out of the near end
    launch(now, low_, true);
    low_++;
    stacked_--;
  }
  if (stacked_ == 0) {
    filling_ = true;
    low_ = 0;
    colorBase_ += 0.25f;  // each new build starts a little further along the palette
    if (colorBase_ > 64.0f) colorBase_ -= 64.0f;
  }
}

// Adds a bar covering [lo, hi) cells from the near end of every strip, edges anti-aliased.
void KickStack::drawBar(float lo, float hi, Rgb color, Rgb* out) const {
  const int length = grid_.length();
  if (hi <= lo || hi <= 0 || lo >= length) return;
  int first = static_cast<int>(std::floor(lo));
  int last = static_cast<int>(std::ceil(hi)) - 1;
  if (first < 0) first = 0;
  if (last > length - 1) last = length - 1;
  const bool reverse = on(kReverse);
  for (int c = first; c <= last; c++) {
    const float cover = minf(hi, c + 1.0f) - maxf(lo, static_cast<float>(c));
    if (cover <= 0) continue;
    const uint16_t cell = static_cast<uint16_t>(reverse ? length - 1 - c : c);
    for (uint16_t s = 0; s < grid_.strips(); s++) out[grid_.led(s, cell)] += color * cover;
  }
}

void KickStack::render(const Layout& layout, const AudioFrame& audio, const AudioFeatures& features,
                       const RenderContext& ctx, Rgb* out) {
  (void)audio;
  const Palette& pal = paletteOf(ctx);
  const double now = ctx.timeS;

  if (static_cast<int>(p(kBars)) != bars_) begin(layout);

  // Land falling bars and retire departed ones before taking new kicks.
  const float fallS = p(kFallS);
  for (Flyer& f : flyers_) {
    if (!f.active) continue;
    const float age = static_cast<float>(now - f.born);
    if (!f.rising && age >= fallS) {
      f.active = false;
      stacked_++;
      inFlight_--;
      landedAt_[f.slot] = now;
    } else if (f.rising && age >= fallS * kRiseFactor) {
      f.active = false;
    }
  }

  if (features.bassHit && features.bassRise >= p(kThreshold) && now - lastKick_ > kMinGapS) kick(now);
  if (ctx.triggerPressed) kick(now);

  // Silence: fade the stack out, then start over empty.
  float idle = 1.0f;
  const float quiet = static_cast<float>(now - lastKick_);
  if (stacked_ + inFlight_ > 0 && quiet > kIdleS) {
    idle = 1.0f - (quiet - kIdleS) / kIdleFadeS;
    if (idle <= 0) {
      for (Flyer& f : flyers_) f.active = false;
      stacked_ = inFlight_ = holdLeft_ = low_ = 0;
      filling_ = true;
      idle = 0;
    }
  }

  for (size_t i = 0; i < layout.size(); i++) out[i] = Rgb{0, 0, 0};

  const float length = grid_.length();
  const float slotH = length / static_cast<float>(bars_);
  const float pad = 0.5f * p(kGap) * slotH;
  const float spread = p(kSpread);
  const Rgb white{1, 1, 1};
  auto colorOf = [&](int slot) {
    const float u = bars_ > 1 ? slot / static_cast<float>(bars_ - 1) : 0.0f;
    return pal.cycle(colorBase_ + spread * u);
  };

  // Held full: the whole stack rests dimmer and punches back up, flashing, on each kick.
  float level = 1.0f, pulseFlash = 0.0f;
  if (pulseAt_ > lastKick_ - 1e-9 && !filling_ && stacked_ == bars_) {
    const float since = maxf(static_cast<float>(now - pulseAt_), 0.0f);
    const float punch = std::exp(-since / 0.18f);
    level = 0.45f + 0.55f * punch;
    pulseFlash = maxf(p(kFlash), 0.5f) * std::exp(-since / 0.1f);
  }

  // Resting bars, each flashing toward white for a moment as it lands.
  for (int k = low_; k < low_ + stacked_; k++) {
    const float since = static_cast<float>(now - landedAt_[k]);
    const float flash = maxf(p(kFlash) * std::exp(-maxf(since, 0.0f) / 0.12f), pulseFlash);
    drawBar(k * slotH + pad, (k + 1) * slotH - pad,
            mixRgb(colorOf(k), white, flash) * (level * idle), out);
  }

  // Bars in the air: falling with gravity from beyond the far end, or dropping out of the near
  // end (fading) as the stack empties.
  for (const Flyer& f : flyers_) {
    if (!f.active) continue;
    const float age = static_cast<float>(now - f.born);
    const float rest = f.slot * slotH;
    float bottom, fade;
    if (!f.rising) {
      const float t = clamp01(age / fallS);
      bottom = length - (length - rest) * t * t;
      fade = 1.0f;
    } else {
      const float t = clamp01(age / (fallS * kRiseFactor));
      bottom = rest - (rest + slotH) * t * t;
      fade = 1.0f - t;
    }
    drawBar(bottom + pad, bottom + slotH - pad, colorOf(f.slot) * (fade * idle), out);
  }
}

}  // namespace lc
