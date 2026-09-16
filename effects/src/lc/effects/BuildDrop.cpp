#include "BuildDrop.h"

namespace lc {

namespace {
constexpr float kWaveSpeed = 2.2f;    // shockwave, edge-distances per second
constexpr float kMinQuietS = 2.0f;    // bass pulled out this long before an automatic build starts
constexpr float kMinBuildS = 1.5f;    // an automatic build lasts at least this long before it can drop
}  // namespace

BuildDrop::BuildDrop()
    : Effect(params_, kCount),
      params_{
          makeParam("build_s", "Seconds for the build-up to close in all the way", 2, 30, 8),
          makeParam("drop_s", "How long the high-energy look lasts after a drop", 2, 30, 10),
          makeParam("burst", "Brightness of the flash on the drop", 0, 1, 0.9f),
          makeParam("sparkle", "How much glitter there is, most during the build-up", 0, 1, 0.6f),
          makeParam("idle_level", "Brightness of the calm wash between moments", 0, 1, 0.35f),
          makeParam("sensitivity", "Auto drop: how small a dip in the bass counts as a breakdown", 0, 1, 0.5f),
          makeParam("auto_drop", "1 = also build and drop by itself when the bass drops out and returns", 0, 1, 1,
                    1),
      } {
  for (Spark& s : sparks_) s = Spark{0, 0};
}

void BuildDrop::begin(const Layout& layout) {
  grid_.build(layout);
  const float cx = layout.minX() + 0.5f * layout.width();
  const float cy = layout.minY() + 0.5f * layout.height();
  const float hw = maxf(0.5f * layout.width(), 1.0f), hh = maxf(0.5f * layout.height(), 1.0f);
  edge_.resize(layout.size());
  tile_.assign(layout.size(), 0);
  for (size_t i = 0; i < layout.size(); i++)
    edge_[i] = maxf(std::fabs(layout[i].x - cx) / hw, std::fabs(layout[i].y - cy) / hh);
  for (uint16_t s = 0; s < grid_.strips(); s++)
    for (uint16_t c = 0; c < grid_.length(); c++) {
      const int a = s * kTilesAcross / grid_.strips();
      const int b = c * kTilesAlong / grid_.length();
      tile_[grid_.led(s, c)] = static_cast<uint8_t>(a * kTilesAlong + b);
    }
  rng_ = Rng(kSeed);
  for (Spark& s : sparks_) s = Spark{0, 0};
  for (float& t : tiles_) t = 0;
  for (float& t : tileColor_) t = 0;
  state_ = kIdle;
  autoBuild_ = false;
  progress_ = stateS_ = burst_ = wash_ = sparkDebt_ = color_ = 0;
  waveBorn_ = -1e9;
  bassSlow_ = bassLong_ = quietS_ = 0;
}

void BuildDrop::enter(State s) {
  if (s == kDrop) {
    burst_ = p(kBurst);
    waveBorn_ = -1e9;
    for (int k = 0; k < kTilesAcross * kTilesAlong; k++) tileColor_[k] = rng_.next01();
  }
  if (s == kBuild) progress_ = 0;
  state_ = s;
  stateS_ = 0;
}

void BuildDrop::spark(float level) {
  if (grid_.strips() == 0) return;
  int slot = 0;
  for (int k = 0; k < kSparks; k++) {
    if (sparks_[k].level < sparks_[slot].level) slot = k;
  }
  sparks_[slot].led = static_cast<uint32_t>(grid_.led(static_cast<uint16_t>(rng_.below(grid_.strips())),
                                                      static_cast<uint16_t>(rng_.below(grid_.length()))));
  sparks_[slot].level = level;
}

void BuildDrop::render(const Layout& layout, const AudioFrame& audio, const AudioFeatures& features,
                       const RenderContext& ctx, Rgb* out) {
  (void)audio;
  const Palette& pal = paletteOf(ctx);
  const float dt = ctx.dtS;
  stateS_ += dt;

  // --- what the music is doing ------------------------------------------------------------
  bassSlow_ += (features.bass - bassSlow_) * (1.0f - std::exp(-dt / 1.0f));
  const bool quiet = bassSlow_ < (0.3f + 0.35f * p(kSensitivity)) * bassLong_;
  // The long average stands still during a breakdown, so it still remembers the full groove.
  if (!quiet) bassLong_ += (features.bass - bassLong_) * (1.0f - std::exp(-dt / 10.0f));
  const bool music = bassLong_ > 0.05f && features.level > 0.02f;
  quietS_ = quiet && music ? quietS_ + dt : 0.0f;

  // --- state changes ------------------------------------------------------------------------
  if (ctx.triggerPressed) {
    autoBuild_ = false;
    enter(kBuild);
  }
  if (ctx.triggerReleased && state_ == kBuild && !autoBuild_) enter(kDrop);
  if (on(kAutoDrop)) {
    if (state_ == kIdle && quietS_ > kMinQuietS) {
      autoBuild_ = true;
      enter(kBuild);
    } else if (state_ == kBuild && autoBuild_) {
      if (features.bassHit && !quiet && stateS_ > kMinBuildS) enter(kDrop);
      else if (!music) enter(kIdle);
    }
  }
  if (state_ == kBuild && !autoBuild_ && !ctx.triggerHeld && !ctx.triggerPressed) enter(kDrop);
  if (state_ == kDrop && stateS_ > p(kDropS)) enter(kIdle);

  // --- envelopes ------------------------------------------------------------------------------
  if (state_ == kBuild) progress_ = clamp01(progress_ + dt / p(kBuildS));
  burst_ *= std::exp(-dt / 0.3f);
  const float washTarget = p(kIdleLevel) * clamp01(0.25f + features.bass * 1.2f) * clamp01(features.level * 8.0f);
  wash_ += (washTarget - wash_) * (1.0f - std::exp(-dt / 0.12f));

  const float sparkleRate = p(kSparkle) * (state_ == kBuild ? 10.0f + 170.0f * progress_ * progress_
                                           : state_ == kDrop ? 25.0f : 6.0f * clamp01(features.treble * 3.0f));
  sparkDebt_ += sparkleRate * dt;
  int budget = kSparks;
  while (sparkDebt_ >= 1.0f && budget-- > 0) {
    sparkDebt_ -= 1.0f;
    spark(0.6f + 0.4f * rng_.next01());
  }
  if (sparkDebt_ > 1.0f) sparkDebt_ = 0;
  const float sparkDecay = std::exp(-dt / 0.12f);
  for (Spark& s : sparks_) s.level = s.level < 0.01f ? 0.0f : s.level * sparkDecay;

  if (state_ == kDrop && features.bassHit) {
    color_ += 0.15f;
    waveBorn_ = ctx.timeS;
    const int tiles = kTilesAcross * kTilesAlong;
    for (int n = 0; n < 4; n++) {
      const int t = static_cast<int>(rng_.below(tiles));
      tiles_[t] = 1.0f;
      tileColor_[t] = color_ + rng_.range(-0.05f, 0.05f);
    }
  }
  const float tileDecay = std::exp(-dt / 0.3f);
  for (float& t : tiles_) t = t < 0.005f ? 0.0f : t * tileDecay;

  // --- drawing ---------------------------------------------------------------------------------
  const float waveR = static_cast<float>(ctx.timeS - waveBorn_) * kWaveSpeed;
  const bool waving = state_ == kDrop && waveR < 1.3f;
  // Build: the lit border's inner edge moves from the outside in; its shimmer quickens.
  const float border = 1.0f - 0.9f * progress_;
  const float shimmer = 0.8f + 0.2f * std::sin(static_cast<float>(ctx.timeS) * (6.0f + 30.0f * progress_));
  const Rgb white{1, 1, 1};
  const float washShift = static_cast<float>(std::fmod(ctx.timeS * 0.03, 1.0));

  for (size_t i = 0; i < layout.size(); i++) {
    const float d = edge_[i];
    // During the drop the wash sits low so the blocks and shockwaves stand out.
    Rgb c = pal.cycle(0.3f * d + washShift) * (state_ == kDrop ? 0.3f * wash_ : wash_);
    if (state_ == kBuild) {
      c = c * (1.0f - progress_);
      const float into = (d - border) / 0.12f;  // > 0 inside the lit border
      if (into > -1.0f) {
        const float v = clamp01(into + 1.0f);
        c += pal.cycle(0.6f + 0.4f * d) * (v * v * shimmer * (0.35f + 0.65f * progress_));
      }
    } else if (state_ == kDrop) {
      const uint8_t t = tile_[i];
      if (tiles_[t] > 0) c += pal.cycle(tileColor_[t]) * (tiles_[t] * tiles_[t]);
      if (waving) {
        const float z = (d - waveR) / 0.15f;
        if (z > -1.0f && z < 1.0f) c += pal.cycle(color_ + 0.5f) * ((1.0f - z * z) * (1.0f - waveR / 1.3f));
      }
    }
    if (burst_ > 0.004f) c = mixRgb(c, mixRgb(pal.cycle(color_ + d * 0.3f), white, 0.5f), burst_);
    out[i] = c;
  }
  for (const Spark& s : sparks_) {
    if (s.level > 0 && s.led < layout.size()) out[s.led] += white * (0.8f * s.level * s.level);
  }
}

}  // namespace lc
