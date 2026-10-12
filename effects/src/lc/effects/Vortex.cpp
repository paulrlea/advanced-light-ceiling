#include "Vortex.h"

namespace lc {

namespace {
constexpr float kHoleFraction = 0.18f;  // radius of the dark centre, as a fraction of the farthest LED
constexpr float kWarpFall = 2.5f;       // extra colour bands per second falling in at full warp
constexpr float kColorPerLog = 0.3f;    // palette distance per e-fold of distance from the centre
constexpr float kArmColor = 0.6f;       // palette distance spread across the arms
}  // namespace

Vortex::Vortex()
    : Effect(params_, kCount),
      params_{
          makeParam("level", "Brightness", 0.05f, 1, 0.7f),
          makeParam("arms", "How many spiral arms", 1, 6, 3, 1),
          makeParam("twist", "How tightly the arms wind into the centre", 0, 3, 1.2f),
          makeParam("spin", "Turns a minute; negative turns the other way", -20, 20, 3),
          makeParam("zoom", "How fast the colours flow into the centre (negative = outward)", -1, 1, 0.2f),
          makeParam("thickness", "How wide the arms are; 1 = no gaps between them", 0.1f, 1, 0.55f),
          makeParam("react", "How much the music brightens and hurries the swirl", 0, 1, 0.3f),
      } {}

void Vortex::begin(const Layout& layout) {
  // Real distances (cm), so the spiral stays round in a rectangular room.
  const float cx = layout.minX() + 0.5f * layout.width();
  const float cy = layout.minY() + 0.5f * layout.height();
  const size_t n = layout.size();
  turn_.resize(n);
  logR_.resize(n);
  hole_.resize(n);
  float rMax = 1.0f;
  for (size_t i = 0; i < n; i++) {
    const float dx = layout[i].x - cx, dy = layout[i].y - cy;
    rMax = maxf(rMax, std::sqrt(dx * dx + dy * dy));
  }
  for (size_t i = 0; i < n; i++) {
    const float dx = layout[i].x - cx, dy = layout[i].y - cy;
    const float r = maxf(std::sqrt(dx * dx + dy * dy), 2.0f);
    turn_[i] = std::atan2(dy, dx) / (2.0f * kPi);
    logR_[i] = std::log(r / rMax);  // 0 at the farthest LED, negative inward
    const float h = clamp01(r / (kHoleFraction * rMax) - 0.4f);
    hole_[i] = h * h * (3.0f - 2.0f * h);
  }
  spin_ = fall_ = 0;
  loud_ = swell_ = warp_ = 0;
}

void Vortex::render(const Layout& layout, const AudioFrame& audio, const AudioFeatures& features,
                    const RenderContext& ctx, Rgb* out) {
  (void)audio;
  const Palette& pal = paletteOf(ctx);
  const float dt = ctx.dtS;
  const float react = p(kReact);

  loud_ += (features.level - loud_) * (1.0f - std::exp(-dt / 0.5f));
  if (features.kickHit) swell_ = 1.0f;
  swell_ *= std::exp(-dt / 0.25f);
  if (ctx.triggerPressed) warp_ = maxf(warp_, 0.4f * ctx.triggerVelocity);  // a tap gives a lurch
  warp_ += ((ctx.triggerHeld ? 1.0f : 0.0f) - warp_) * (1.0f - std::exp(-dt / 0.5f));

  const float hurry = 1.0f + react * 1.5f * loud_ + 2.0f * warp_;
  spin_ += p(kSpin) / 60.0f * hurry * dt;
  fall_ += (p(kZoom) * hurry + kWarpFall * warp_) * dt;
  if (spin_ > 4096.0 || spin_ < -4096.0) spin_ = std::fmod(spin_, 1.0);
  if (fall_ > 4096.0 || fall_ < -4096.0) fall_ = std::fmod(fall_, 1.0);

  const float arms = p(kArms);
  const float twist = p(kTwist);
  const float spin = static_cast<float>(std::fmod(spin_, 1.0));
  const float fall = static_cast<float>(std::fmod(fall_, 1.0));
  // Arm profile: 1 at an arm's centre line, fading to 0 at the edge set by thickness.
  const float thick = p(kThickness);
  const float edge = 1.0f / maxf(thick, 0.02f);
  const float gap = 0.02f;  // dim glow between arms so the swirl never goes fully black
  const float level = p(kLevel) * (1.0f - 0.35f * react + react * (0.9f * loud_ + 0.35f * swell_));

  for (size_t i = 0; i < layout.size(); i++) {
    const float u = arms * (turn_[i] - spin) + twist * logR_[i];
    const float whole = std::floor(u);
    const float f = u - whole;
    const float tri = 1.0f - std::fabs(2.0f * f - 1.0f);  // 1 on an arm's centre line
    float v = clamp01(1.0f - (1.0f - tri) * edge);
    v = v * v * (3.0f - 2.0f * v);
    // Each arm keeps its own colour offset: u is constant along a turning arm, so whole is too.
    const float arm = whole - arms * std::floor(whole / arms);  // 0 .. arms-1
    const float c = kColorPerLog * logR_[i] + fall + kArmColor * arm / arms;
    out[i] = pal.cycle(c) * (level * hole_[i] * (gap + (1.0f - gap) * v));
  }
}

}  // namespace lc
