#include "Lightning.h"

#include "../Noise.h"

namespace lc {

namespace {
constexpr float kLeaderS = 0.07f;    // seconds for the leader to run one full strip length
constexpr float kStrokeS = 0.05f;    // decay of each return stroke's flash
constexpr float kCloudCm = 70.0f;    // size of the cloud features
constexpr float kStormRate = 3.5f;   // extra bolts per second at full storm
constexpr float kSnareGapS = 0.1f;   // a snare closer than this to the last bolt is ignored
}  // namespace

Lightning::Lightning()
    : Effect(params_, kCount),
      params_{
          makeParam("level", "Brightness of the bolts", 0.1f, 1, 1),
          makeParam("cloud", "Dim cloud glow behind the bolts", 0, 0.4f, 0.07f),
          makeParam("rumble", "How much kicks rumble the clouds", 0, 1, 0.6f),
          makeParam("branches", "Forks off each bolt", 0, 8, 3, 1),
          makeParam("reach", "How far along the strips a bolt runs", 0.2f, 1, 0.8f),
          makeParam("fade_s", "How long a bolt's afterglow lasts", 0.05f, 1.5f, 0.35f),
          makeParam("calm_per_min", "Bolts a minute that strike when no music plays", 0, 30, 6, 1),
      } {
  for (Bolt& b : bolts_) b.active = false;
}

void Lightning::begin(const Layout& layout) {
  grid_.build(layout);
  rng_ = Rng(kSeed);
  for (Bolt& b : bolts_) b.active = false;
  knots_.assign(static_cast<size_t>(grid_.strips()) * (grid_.length() / kKnot + 2), 0.0f);
  stripLight_.assign(grid_.strips(), 0.0f);
  z_ = 0;
  rumble_ = storm_ = calmDebt_ = 0;
  sinceStrike_ = 1;
}

void Lightning::strike(float strength) {
  const uint16_t strips = grid_.strips(), length = grid_.length();
  if (strips == 0 || length < 4) return;
  Bolt* slot = &bolts_[0];
  for (Bolt& b : bolts_) {
    if (!b.active) {
      slot = &b;
      break;
    }
    if (b.age > slot->age) slot = &b;  // all busy: the oldest makes way
  }
  Bolt& b = *slot;
  sinceStrike_ = 0;

  // Main channel: from near one end, in runs of a few cells, jogging to a neighbouring strip.
  const int dir = rng_.next01() < 0.5f ? 1 : -1;
  const int last = length - 1;
  const int inset = static_cast<int>(rng_.range(0.0f, 0.15f * length));
  int pos = dir > 0 ? inset : last - inset;
  int strip = static_cast<int>(rng_.below(strips));
  float remaining = maxf(6.0f, length * p(kReach) * rng_.range(0.6f, 1.0f));
  float d = 0, stripSum = 0;
  b.count = 0;
  while (remaining > 0.5f && b.count < kMaxSegments / 2 && pos >= 0 && pos <= last) {
    const float run = rng_.range(4.0f, 12.0f);
    const int len = static_cast<int>(run < remaining ? run : remaining) + 1;
    int end = pos + dir * (len - 1);
    if (end < 0) end = 0;
    if (end > last) end = last;
    Segment& s = b.seg[b.count++];
    s.d0 = d;
    s.weight = 1.0f;
    s.c0 = static_cast<int16_t>(pos);
    s.c1 = static_cast<int16_t>(end);
    s.strip = static_cast<uint8_t>(strip);
    stripSum += strip;
    const int cells = end > pos ? end - pos + 1 : pos - end + 1;
    d += cells;
    remaining -= cells;
    pos = end + dir;
    if (strips > 1 && rng_.next01() < 0.55f) {
      strip += rng_.next01() < 0.5f ? -1 : 1;
      if (strip < 0) strip = 1;
      if (strip >= strips) strip = strips - 2;
    }
  }
  b.pathLen = d;
  b.centre = stripSum / maxf(b.count, 1.0f);

  // Branches: shorter, dimmer runs forking onto the next strip from a point on the main channel.
  const uint8_t mainCount = b.count;
  const int branches = static_cast<int>(p(kBranches));
  for (int k = 0; k < branches && b.count < kMaxSegments && strips > 1; k++) {
    const Segment& parent = b.seg[rng_.below(mainCount)];
    const int span = parent.c1 >= parent.c0 ? parent.c1 - parent.c0 : parent.c0 - parent.c1;
    const int along = static_cast<int>(rng_.below(static_cast<uint32_t>(span + 1)));
    const int fork = parent.c0 + dir * along;
    int side = parent.strip + (rng_.next01() < 0.5f ? -1 : 1);
    if (side < 0) side = 1;
    if (side >= strips) side = strips - 2;
    int end = fork + dir * static_cast<int>(rng_.range(3.0f, 12.0f) * p(kReach) + 1.0f);
    if (end < 0) end = 0;
    if (end > last) end = last;
    Segment& s = b.seg[b.count++];
    s.d0 = parent.d0 + along;
    s.weight = rng_.range(0.3f, 0.6f);
    s.c0 = static_cast<int16_t>(fork);
    s.c1 = static_cast<int16_t>(end);
    s.strip = static_cast<uint8_t>(side);
    const float reachEnd = s.d0 + (end > fork ? end - fork : fork - end);
    b.pathLen = maxf(b.pathLen, reachEnd);
  }

  b.age = 0;
  b.strength = clamp01(strength);
  b.restrike1 = rng_.range(0.06f, 0.15f);
  b.restrike2 = rng_.next01() < 0.5f ? b.restrike1 + rng_.range(0.05f, 0.2f) : 1e6f;
  b.active = true;
}

// Brightness of the channel after the leader arrives: the return stroke, up to two re-strikes,
// then a fading afterglow.
float Lightning::flash(const Bolt& b, float leaderTime, bool afterglow) const {
  const float t = b.age - leaderTime;
  if (t < 0) return 0;
  float v = std::exp(-t / kStrokeS);
  if (t >= b.restrike1) v += 0.8f * std::exp(-(t - b.restrike1) / kStrokeS);
  if (t >= b.restrike2) v += 0.6f * std::exp(-(t - b.restrike2) / kStrokeS);
  if (afterglow) v += 0.28f * std::exp(-t / p(kFade));
  return v < 1.0f ? v : 1.0f;
}

void Lightning::render(const Layout& layout, const AudioFrame& audio, const AudioFeatures& features,
                       const RenderContext& ctx, Rgb* out) {
  (void)audio;
  const Palette& pal = paletteOf(ctx);
  const float dt = ctx.dtS;
  const uint16_t strips = grid_.strips(), length = grid_.length();
  for (size_t i = 0; i < layout.size(); i++) out[i] = Rgb{0, 0, 0};
  if (strips == 0 || length == 0) return;

  storm_ += ((ctx.triggerHeld ? 1.0f : 0.0f) - storm_) * (1.0f - std::exp(-dt / 0.4f));
  if (features.kickHit) rumble_ = maxf(rumble_, 0.5f + 0.5f * features.kickProb);
  rumble_ *= std::exp(-dt / 0.35f);

  // What strikes: snares, the pad, a storm, and a few unprompted bolts when the music is quiet.
  sinceStrike_ += dt;
  if (features.snareHit && sinceStrike_ > kSnareGapS)
    strike(0.6f + 0.4f * clamp01((features.snareProb - 0.4f) / 0.5f));
  if (ctx.triggerPressed) strike(0.6f + 0.4f * ctx.triggerVelocity);
  const float quiet = 1.0f - clamp01(features.level * 5.0f);
  calmDebt_ += (p(kCalm) / 60.0f * quiet + kStormRate * storm_) * dt;
  if (calmDebt_ >= 1.0f) {
    calmDebt_ -= 1.0f;
    strike(rng_.range(0.45f, 1.0f));
  }
  if (calmDebt_ > 1.0f) calmDebt_ = 0;

  // Age the bolts and work out how much each lights the clouds around it.
  const float leaderSpeed = length / kLeaderS;  // cells/s
  for (float& v : stripLight_) v = 0;
  for (Bolt& b : bolts_) {
    if (!b.active) continue;
    b.age += dt;
    const float leaderTime = b.pathLen / leaderSpeed;
    if (b.age - leaderTime > 0.5f + 4.0f * p(kFade)) {
      b.active = false;
      continue;
    }
    const float f = flash(b, leaderTime, false) * b.strength;  // only the strokes light the clouds
    if (f <= 0.005f) continue;
    for (uint16_t s = 0; s < strips; s++) {
      const float d = (s - b.centre) / 1.5f;
      stripLight_[s] += f / (1.0f + d * d);
    }
  }

  // Clouds: slow noise on coarse knots, interpolated along each strip.
  z_ += 0.08 * (1.0 + storm_) * dt;
  if (z_ > 4096.0) z_ -= 4096.0;
  const float z = static_cast<float>(z_);
  const uint16_t knotCount = static_cast<uint16_t>(length / kKnot + 2);
  const float sx = grid_.spacingCm() / kCloudCm, sy = kKnot * grid_.pitchCm() / kCloudCm;
  for (uint16_t s = 0; s < strips; s++) {
    for (uint16_t k = 0; k < knotCount; k++) {
      const float n = noise3x2(s * sx + 0.3f * z, k * sy + z, 0.5f * z);
      const float dens = clamp01((n - 0.42f) / 0.3f);  // patchy: clear sky between the clouds
      knots_[static_cast<size_t>(s) * knotCount + k] = dens * dens;
    }
  }
  const float level = p(kLevel);
  const float cloudLevel = p(kCloud) * (1.0f + 2.5f * p(kRumble) * rumble_) * (1.0f + 1.5f * storm_);
  const Rgb cloudColor = pal.sample(0.3f);
  const Rgb litColor = pal.sample(0.6f) * (0.4f * level);
  for (uint16_t s = 0; s < strips; s++) {
    const float* row = &knots_[static_cast<size_t>(s) * knotCount];
    const float lit = stripLight_[s];
    for (uint16_t c = 0; c < length; c++) {
      const float kf = static_cast<float>(c) / kKnot;
      const uint16_t k0 = static_cast<uint16_t>(kf);
      const float dens = row[k0] + (row[k0 + 1] - row[k0]) * (kf - k0);
      out[grid_.led(s, c)] = cloudColor * (cloudLevel * dens) + litColor * (lit * (0.25f + 0.75f * dens));
    }
  }

  // Bolts: the leader creeps out dim with a brighter tip, then the whole channel flashes.
  const Rgb white{1, 1, 1};
  const Rgb boltColor = mixRgb(pal.sample(0.85f), white, 0.55f) * level;
  for (const Bolt& b : bolts_) {
    if (!b.active) continue;
    const float leaderTime = b.pathLen / leaderSpeed;
    const bool leading = b.age < leaderTime;
    const float grown = b.age * leaderSpeed;
    const float f = leading ? 0 : flash(b, leaderTime, true);
    for (uint8_t k = 0; k < b.count; k++) {
      const Segment& s = b.seg[k];
      const int step = s.c1 >= s.c0 ? 1 : -1;
      for (int c = s.c0, n = 0;; c += step, n++) {
        const float dist = s.d0 + n;
        float v;
        if (leading) {
          if (dist > grown) break;
          v = 0.25f + 0.45f * clamp01(1.0f - (grown - dist) / 3.0f);
        } else {
          v = f;
        }
        out[grid_.led(s.strip, static_cast<uint16_t>(c))] += boltColor * (v * s.weight * b.strength);
        if (c == s.c1) break;
      }
    }
  }
}

}  // namespace lc
