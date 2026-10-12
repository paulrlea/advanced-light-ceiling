#include "FrequencyRings.h"

namespace lc {

namespace {
constexpr float kInnerRadius = 0.04f;  // the lowest band's ring, as a fraction of the farthest LED
constexpr float kGate = 0.04f;         // a peak below this counts as silence
constexpr float kReleaseS = 0.12f;     // how fast the ring dims when the peak falls away
constexpr float kNormTimeS = 8.0f;     // seconds of music the normalization averages over
constexpr float kSwitchMargin = 0.05f; // a new band must beat the followed one by 5% to take over
constexpr int kLutSteps = 64;          // background lookup: steps across the frequency range

inline float maxc(float a, float b) { return a > b ? a : b; }
}  // namespace

FrequencyRings::FrequencyRings()
    : Effect(params_, kCount),
      params_{
          makeParam("level", "Brightness", 0.05f, 1, 0.9f),
          makeParam("width_cm", "How wide the ring is, measured along the strips", 5, 120, 30),
          makeParam("window_bands", "Neighbouring bands the ring's position averages over: 0 = exact band", 0, 4,
                    1),
          makeParam("glide_s", "How long the ring takes to follow a change of frequency", 0.005f, 0.3f, 0.04f),
          makeParam("normalize", "Even out the bands so bass doesn't always win", 0, 1, 0.6f),
          makeParam("trail_s", "Fading echo the ring leaves as it moves (long trails wash out on busy music)", 0, 1, 0),
          makeParam("background", "Faint rings for every band at its own level", 0, 0.5f, 0.08f),
          makeParam("invert", "1 = treble in the middle, bass at the edge", 0, 1, 0, 1),
          makeParam("oval", "Rings this many times wider across the strips than along them; 1 = circles", 1, 4,
                    2),
          makeParam("low_hz", "Lowest frequency shown (the centre ring); try 150 for vocals", 40, 1000, 40, 5),
          makeParam("high_hz", "Highest frequency shown (the outer ring); try 4000 for vocals", 500, 16000, 16000,
                    100),
          makeParam("vocals", "1 = follow the vocal estimate instead of the whole mix (PC audio or the Teensy)", 0,
                    1, 0, 1),
      } {}

void FrequencyRings::buildRadii(const Layout& layout) {
  // Distances in cm, with the across-strip direction shrunk by `oval`: the rings come out wider
  // across the strips than along them, so each one crosses more strips (detail across strips is
  // coarse; along them it is fine). oval = 1 gives true circles.
  const float cx = layout.minX() + 0.5f * layout.width();
  const float cy = layout.minY() + 0.5f * layout.height();
  const bool stripsAlongY = layout.grid().axis == StripAxis::Vertical;
  const float squeeze = 1.0f / p(kOval);
  const size_t n = layout.size();
  radius_.resize(n);
  maxRadiusCm_ = 1.0f;
  for (size_t i = 0; i < n; i++) {
    float dx = layout[i].x - cx, dy = layout[i].y - cy;
    if (stripsAlongY)
      dx *= squeeze;
    else
      dy *= squeeze;
    radius_[i] = std::sqrt(dx * dx + dy * dy);
    maxRadiusCm_ = maxf(maxRadiusCm_, radius_[i]);
  }
  for (float& r : radius_) r /= maxRadiusCm_;
  builtOval_ = p(kOval);
}

void FrequencyRings::begin(const Layout& layout) {
  buildRadii(layout);
  trail_.assign(layout.size(), Rgb{0, 0, 0});
  normalizer_.reset();
  usedVocals_ = on(kVocals);
  pos_ = target_ = 0;
  lastRingR_ = -1;
  bright_ = targetBright_ = 0;
  numBands_ = 0;
  held_ = 0xFF;
}

void FrequencyRings::setBands(uint8_t numBands) {
  numBands_ = numBands > kMaxBands ? kMaxBands : numBands;
  float edges[kMaxBands + 1];
  visualizerBandEdgesHz(numBands_, edges);
  for (uint8_t b = 0; b < numBands_; b++)
    logCentre_[b] = 0.5f * (std::log(maxf(edges[b], 1.0f)) + std::log(maxf(edges[b + 1], 1.0f)));
  held_ = 0xFF;
}

// Fractional band index at a log frequency, interpolating between band centres.
float FrequencyRings::bandAtLog(float logHz) const {
  if (numBands_ < 2 || logHz <= logCentre_[0]) return 0.0f;
  for (uint8_t b = 1; b < numBands_; b++)
    if (logHz <= logCentre_[b]) return b - 1 + (logHz - logCentre_[b - 1]) / (logCentre_[b] - logCentre_[b - 1]);
  return numBands_ - 1.0f;
}

// Log frequency at a fractional band index.
float FrequencyRings::logAtBand(float band) const {
  if (numBands_ < 2) return logCentre_[0];
  const int b0 = static_cast<int>(clampf(std::floor(band), 0.0f, numBands_ - 2.0f));
  return logCentre_[b0] + (logCentre_[b0 + 1] - logCentre_[b0]) * clamp01(band - b0);
}

void FrequencyRings::render(const Layout& layout, const AudioFrame& audio, const AudioFeatures& features,
                            const RenderContext& ctx, Rgb* out) {
  (void)features;
  if (p(kOval) != builtOval_) buildRadii(layout);  // the knob moved
  const float dt = ctx.dtS;
  // With the vocals pad on, follow the vocal estimate instead of the whole mix.
  const bool vocals = on(kVocals);
  if (vocals != usedVocals_) {
    normalizer_.reset();  // the two inputs have different long-term balances
    usedVocals_ = vocals;
  }
  AudioFrame vocalFrame;
  if (vocals) {
    vocalFrame.numBands = audio.numBands;
    vocalFrame.agcRefDb = audio.agcRefDb;
    for (uint8_t b = 0; b < audio.numBands; b++) vocalFrame.left[b] = vocalFrame.right[b] = audio.vocal[b];
  }
  const AudioFrame& source = vocals ? vocalFrame : audio;
  AudioFrame bands;
  normalizer_.apply(source, bands, p(kNorm), kNormTimeS, dt);

  if (bands.numBands != numBands_) setBands(bands.numBands);

  // The frequency range on the knobs, as log Hz, and the bands whose centres fall inside it.
  const float logLo = std::log(p(kLowHz));
  const float logHi = std::log(maxf(p(kHighHz), 1.5f * p(kLowHz)));
  int first = 0, last = numBands_ - 1;
  while (first < last && logCentre_[first] < logLo) first++;
  while (last > first && logCentre_[last] > logHi) last--;
  if (held_ != 0xFF && (held_ < first || held_ > last)) held_ = 0xFF;  // the range moved off it

  // Find the peak once per audio frame.
  if (ctx.audioFresh) {
    float peak = 0, sum = 0;
    float pick[kMaxBands];  // normalized but unclipped, so two loud bands don't tie at 1
    for (uint8_t b = 0; b < numBands_; b++) {
      levels_[b] = 0.5f * (bands.left[b] + bands.right[b]);
      pick[b] = 0.5f * (source.left[b] + source.right[b]) * normalizer_.gain(b, p(kNorm));
      if (b < first || b > last) continue;
      peak = maxf(peak, levels_[b]);
      sum += levels_[b];
    }
    if (peak >= kGate && numBands_ > 1) {
      // The loudest band in range wins, but the band it already follows keeps it unless beaten
      // by a margin, so two near-equal peaks don't flicker.
      int best = first;
      for (int b = first + 1; b <= last; b++)
        if (pick[b] > pick[best]) best = b;
      if (held_ != 0xFF && pick[best] < pick[held_] * (1.0f + kSwitchMargin)) best = held_;
      held_ = static_cast<uint8_t>(best);
      // Interpolate within a window around it: a level-weighted centroid of the neighbouring
      // bands (only what stands above half the peak), tapering to nothing at the window's edge.
      const float window = p(kWindow);
      const float top = pick[best];
      const int span = static_cast<int>(window) + 1;
      float wSum = 0, uSum = 0;
      for (int b = best - span; b <= best + span; b++) {
        if (b < first || b > last) continue;
        const float dist = std::fabs(static_cast<float>(b - best));
        const float taper = clamp01(1.0f - dist / (window + 0.5f));
        const float w = maxf(pick[b] - 0.5f * top, 0.0f) * taper;
        wSum += w;
        uSum += w * b;
      }
      const float bandPos = wSum > 0 ? uSum / wSum : static_cast<float>(best);
      target_ = clamp01((logAtBand(bandPos) - logLo) / (logHi - logLo));
      // Bright when one band stands out; dimmer when the whole range is level.
      const float mean = sum / (last - first + 1);
      const float standOut = clamp01((peak - mean) / peak * 1.6f);
      targetBright_ = clamp01(peak * 1.5f) * (0.35f + 0.65f * standOut);
    } else {
      targetBright_ = 0;  // silence: keep the position, fade out
    }
  }

  const float glide = p(kGlide);
  pos_ += (target_ - pos_) * (1.0f - std::exp(-dt / glide));
  const float brightTau = targetBright_ > bright_ ? (glide < 0.02f ? glide : 0.02f) : kReleaseS;
  bright_ += (targetBright_ - bright_) * (1.0f - std::exp(-dt / brightTau));

  const Palette& pal = paletteOf(ctx);
  const bool invert = on(kInvert);
  const float level = p(kLevel);
  const float background = p(kBackground);
  const float halfWidth = maxf(0.5f * p(kWidth) / maxRadiusCm_, 0.005f);
  const float ringR = kInnerRadius + (1.0f - kInnerRadius) * (invert ? 1.0f - pos_ : pos_);
  const Rgb ringColor = pal.sample(pos_) * (level * bright_);
  const float trailDecay = p(kTrail) > 0.001f ? std::exp(-dt / p(kTrail)) : 0.0f;
  // For the background rings: which band (fractional) sits at each step across the range.
  float bandAt[kLutSteps + 1];
  for (int k = 0; k <= kLutSteps; k++)
    bandAt[k] = bandAtLog(logLo + (logHi - logLo) * static_cast<float>(k) / kLutSteps);

  // With a trail, the ring covers everything it swept through since the last frame, so the
  // trail is an unbroken path at any LED frame rate. Without one, that sweep would itself
  // depend on the frame rate (longer at low rates), so the ring is drawn where it is.
  const bool sweep = trailDecay > 0 && lastRingR_ >= 0;
  const float sweepLo = sweep && lastRingR_ < ringR ? lastRingR_ : ringR;
  const float sweepHi = sweep && lastRingR_ > ringR ? lastRingR_ : ringR;
  lastRingR_ = ringR;

  for (size_t i = 0; i < layout.size(); i++) {
    const float r = radius_[i];
    // The ring.
    const float d = (r < sweepLo ? sweepLo - r : (r > sweepHi ? r - sweepHi : 0.0f)) / halfWidth;
    float v = clamp01(1.0f - d);
    Rgb c = ringColor * (v * v);
    // Faint rings for every band: this LED's band, interpolated, at its own level.
    if (background > 0 && numBands_ > 0) {
      float u = clamp01((r - kInnerRadius) / (1.0f - kInnerRadius));
      if (invert) u = 1.0f - u;
      const float lf = u * kLutSteps;
      const int k = static_cast<int>(lf) < kLutSteps ? static_cast<int>(lf) : kLutSteps - 1;
      const float bf = bandAt[k] + (bandAt[k + 1] - bandAt[k]) * (lf - k);
      const uint8_t b0 = static_cast<uint8_t>(bf);
      const uint8_t b1 = b0 + 1 < numBands_ ? b0 + 1 : b0;
      const float lv = levels_[b0] + (levels_[b1] - levels_[b0]) * (bf - b0);
      c += pal.sample(u) * (level * background * lv * lv);
    }
    // The echo: the brighter of now and the fading afterimage, per channel.
    Rgb& t = trail_[i];
    t = t * trailDecay;
    c = {maxc(c.r, t.r), maxc(c.g, t.g), maxc(c.b, t.b)};
    t = c;
    out[i] = c;
  }
}

}  // namespace lc
