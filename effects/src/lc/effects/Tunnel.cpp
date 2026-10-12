#include "Tunnel.h"

namespace lc {

namespace {
constexpr float kPulseSpeed = 1.6f;  // edge-distances per second
constexpr float kPulseWidth = 0.14f;
}  // namespace

Tunnel::Tunnel()
    : Effect(params_, kCount),
      params_{
          makeParam("bpm", "Tempo the rings move to", 60, 180, 124, 1),
          makeParam("rings", "How many rings are visible at once", 1, 8, 3),
          makeParam("rings_per_beat", "How far the rings travel each beat, in rings", 0.25f, 2, 0.5f, 0.25f),
          makeParam("thickness", "How thick each ring is", 0.05f, 1, 0.35f),
          makeParam("punch", "How hard each kick shoves the rings back out", 0, 1, 0.6f),
          makeParam("level", "Brightness", 0.05f, 1, 0.9f),
          makeParam("kick_sync", "1 = pull the beat toward detected kicks so it stays in time", 0, 1, 1, 1),
          makeParam("round", "1 = circles; 0 = rectangles that follow the room", 0, 1, 0, 1),
          makeParam("outward", "1 = rings flow out from the centre instead of in", 0, 1, 0, 1),
          makeParam("angle_deg", "Turns the rings; 45 = diamonds pointing at the walls", 0, 90, 45, 5),
      } {}

void Tunnel::buildDistances(const Layout& layout) {
  const float cx = layout.minX() + 0.5f * layout.width();
  const float cy = layout.minY() + 0.5f * layout.height();
  const float hw = maxf(0.5f * layout.width(), 1.0f), hh = maxf(0.5f * layout.height(), 1.0f);
  square_.resize(layout.size());
  round_.resize(layout.size());
  // Turn the room-relative position (-1..1 on each axis) by the angle; the rectangles are then
  // measured in the turned frame. Circles look the same at any angle.
  const float a = p(kAngle) * kPi / 180.0f;
  const float ca = std::cos(a), sa = std::sin(a);
  float squareMax = 1e-3f;
  for (size_t i = 0; i < layout.size(); i++) {
    const float dx = (layout[i].x - cx) / hw, dy = (layout[i].y - cy) / hh;
    const float u = std::fabs(ca * dx - sa * dy), v = std::fabs(sa * dx + ca * dy);
    square_[i] = maxf(u, v);
    squareMax = maxf(squareMax, square_[i]);
    round_[i] = std::sqrt(dx * dx + dy * dy) / 1.2f;  // corners slightly past the last ring
  }
  // Turned rectangles reach past 1 in the corners; scale so the farthest LED is 1 again.
  for (float& d : square_) d /= squareMax;
  builtAngle_ = p(kAngle);
}

void Tunnel::begin(const Layout& layout) {
  buildDistances(layout);
  clock_.reset();
  kick_ = 0;
  pulseBorn_ = -1e9;
}

void Tunnel::render(const Layout& layout, const AudioFrame& audio, const AudioFeatures& features,
                    const RenderContext& ctx, Rgb* out) {
  (void)audio;
  if (p(kAngle) != builtAngle_) buildDistances(layout);  // the knob moved; keep the beat going
  const Palette& pal = paletteOf(ctx);
  clock_.update(p(kBpm), on(kKickSync), features, ctx.dtS);

  if (features.bassHit) kick_ = maxf(kick_, 0.6f + 0.4f * clamp01(features.bass * 1.5f));
  kick_ *= std::exp(-ctx.dtS / 0.16f);
  if (ctx.triggerPressed) {
    pulseBorn_ = ctx.timeS;
    pulseStrength_ = 0.5f + 0.5f * ctx.triggerVelocity;
  }

  const float rings = p(kRings);
  const double travel = clock_.beats() * p(kRingsPerBeat);
  const float flow = static_cast<float>(std::fmod(travel, 4096.0)) * (on(kOutward) ? -1.0f : 1.0f);
  const float shove = 1.0f - 0.22f * p(kPunch) * kick_;  // < 1 pulls the pattern outward
  const float half = 0.5f * p(kThickness);
  const float level = p(kLevel) * (0.8f + 0.2f * kick_);
  const std::vector<float>& dist = on(kRound) ? round_ : square_;

  const float pulseAge = static_cast<float>(ctx.timeS - pulseBorn_);
  const float pulseR = pulseAge * kPulseSpeed;
  const bool pulsing = pulseR < 1.6f;
  const float pulseFade = pulsing ? pulseStrength_ * (1.0f - pulseR / 1.6f) : 0.0f;
  const Rgb white{1, 1, 1};

  for (size_t i = 0; i < layout.size(); i++) {
    const float d = dist[i];
    const float q = d * shove * rings + flow;
    const float ringIndex = std::floor(q);
    const float f = q - ringIndex;
    const float e = f < 0.5f ? f : 1.0f - f;  // distance to the nearest ring centre, 0-0.5
    float v = clamp01(1.0f - e / maxf(half, 0.02f));
    v *= v;
    // Fade the middle so rings vanish into the distance rather than piling up at a point.
    const float depth = clamp01(d * 5.0f);
    Rgb c = pal.cycle(ringIndex * 0.17f) * (v * level * depth);
    if (pulseFade > 0) {
      const float z = (d - pulseR) / kPulseWidth;
      if (z > -1.0f && z < 1.0f) c = mixRgb(c, white, pulseFade * (1.0f - z * z));
    }
    out[i] = c;
  }
}

}  // namespace lc
