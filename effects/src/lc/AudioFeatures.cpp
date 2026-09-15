#include "AudioFeatures.h"

namespace lc {

namespace {

constexpr float kRangeAverageS = 0.4f;
constexpr float kFluxAverageS = 0.5f;
constexpr float kOnsetMinJump = 0.02f;   // ignores tiny wiggles in quiet passages
constexpr float kOnsetDeviations = 2.5f;
constexpr float kOnsetRefractoryS = 0.1f;
constexpr float kBassHitRefractoryS = 0.12f;

float meanOf(const float* a, const float* b, uint8_t from, uint8_t to) {
  if (to <= from) return 0;
  float sum = 0;
  for (uint8_t i = from; i < to; i++) sum += 0.5f * (a[i] + b[i]);
  return sum / (to - from);
}

}  // namespace

void visualizerBandEdgesHz(uint8_t numBands, float* edgesHz) {
  constexpr float fs = 24000000.0f / 544;
  constexpr float n = 2048.0f;
  constexpr float fLow = 40.0f, fHigh = 16000.0f;
  long prev = -1;
  for (uint8_t i = 0; i <= numBands; i++) {
    float f = fLow * std::pow(fHigh / fLow, static_cast<float>(i) / numBands);
    long bin = std::lround(f * n / fs);
    if (i > 0 && bin <= prev) bin = prev + 1;
    if (bin > n / 2) bin = static_cast<long>(n / 2);
    edgesHz[i] = bin * fs / n;
    prev = bin;
  }
}

void AudioAnalyzer::reset() {
  f_ = AudioFeatures();
  hasPrev_ = false;
  bassAvg_ = midAvg_ = trebleAvg_ = 0;
  fluxAvg_ = fluxDev_ = 0;
}

void AudioAnalyzer::configure(uint8_t numBands) {
  numBands_ = numBands;
  if (numBands == 32) {
    float edges[33];
    visualizerBandEdgesHz(32, edges);
    bassEnd_ = midEnd_ = 0;
    for (uint8_t b = 0; b < 32; b++) {
      if (edges[b] < 250.0f) bassEnd_ = b + 1;
      if (edges[b] < 4000.0f) midEnd_ = b + 1;
    }
  } else {
    bassEnd_ = numBands / 3;
    midEnd_ = static_cast<uint8_t>(2 * numBands / 3);
  }
  hasPrev_ = false;
}

const AudioFeatures& AudioAnalyzer::update(const AudioFrame& audio, float dtS) {
  const uint8_t n = audio.numBands;
  if (n != numBands_) configure(n);
  if (dtS < 0) dtS = 0;

  f_.level = meanOf(audio.left, audio.right, 0, n);
  f_.bass = meanOf(audio.left, audio.right, 0, bassEnd_);
  f_.mid = meanOf(audio.left, audio.right, bassEnd_, midEnd_);
  f_.treble = meanOf(audio.left, audio.right, midEnd_, n);

  const float rangeA = 1.0f - std::exp(-dtS / kRangeAverageS);
  f_.bassRise = f_.bass - bassAvg_;
  f_.midRise = f_.mid - midAvg_;
  f_.trebleRise = f_.treble - trebleAvg_;
  bassAvg_ += (f_.bass - bassAvg_) * rangeA;
  midAvg_ += (f_.mid - midAvg_) * rangeA;
  trebleAvg_ += (f_.treble - trebleAvg_) * rangeA;

  float total = 0;
  for (uint8_t b = 0; b < n; b++) {
    float up = 0;
    if (hasPrev_) {
      up = 0.5f * (maxf(audio.left[b] - prevLeft_[b], 0.0f) + maxf(audio.right[b] - prevRight_[b], 0.0f));
    }
    f_.flux[b] = up;
    total += up;
    prevLeft_[b] = audio.left[b];
    prevRight_[b] = audio.right[b];
  }
  hasPrev_ = true;
  f_.totalFlux = n ? total / n : 0;

  f_.secondsSinceOnset += dtS;
  f_.secondsSinceBassHit += dtS;

  const float jump = f_.totalFlux - fluxAvg_;
  f_.onset = jump > kOnsetMinJump && jump > kOnsetDeviations * fluxDev_ &&
             f_.secondsSinceOnset > kOnsetRefractoryS;
  f_.onsetStrength = f_.onset ? clamp01(jump / maxf(4.0f * fluxDev_, 0.05f)) : 0.0f;
  if (f_.onset) f_.secondsSinceOnset = 0;
  const float fluxA = 1.0f - std::exp(-dtS / kFluxAverageS);
  fluxAvg_ += (f_.totalFlux - fluxAvg_) * fluxA;
  fluxDev_ += (std::fabs(jump) - fluxDev_) * fluxA;

  f_.bassHit = f_.bassRise > kBassHitRise && f_.secondsSinceBassHit > kBassHitRefractoryS;
  if (f_.bassHit) f_.secondsSinceBassHit = 0;
  return f_;
}

}  // namespace lc
