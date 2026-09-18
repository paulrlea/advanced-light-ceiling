#include "AudioFeatures.h"

namespace lc {

namespace {

struct TuningField {
  const char* name;
  float AnalyzerTuning::*field;
  float minValue, maxValue;
};

const TuningField kTuningFields[AnalyzerTuning::kCount] = {
    {"range_average_s", &AnalyzerTuning::rangeAverageS, 0.05f, 5.0f},
    {"flux_average_s", &AnalyzerTuning::fluxAverageS, 0.05f, 5.0f},
    {"onset_min_jump", &AnalyzerTuning::onsetMinJump, 0.0f, 0.5f},
    {"onset_deviations", &AnalyzerTuning::onsetDeviations, 0.5f, 10.0f},
    {"onset_refractory_s", &AnalyzerTuning::onsetRefractoryS, 0.02f, 1.0f},
    {"bass_hit_rise", &AnalyzerTuning::bassHitRise, 0.005f, 1.0f},
    {"bass_hit_refractory_s", &AnalyzerTuning::bassHitRefractoryS, 0.02f, 1.0f},
    {"kick_model", &AnalyzerTuning::kickModel, 0.0f, 1.0f},
    {"kick_threshold", &AnalyzerTuning::kickThreshold, 0.02f, 0.98f},
    {"snare_threshold", &AnalyzerTuning::snareThreshold, 0.02f, 0.98f},
    {"hat_threshold", &AnalyzerTuning::hatThreshold, 0.02f, 0.98f},
    {"hit_refractory_s", &AnalyzerTuning::hitRefractoryS, 0.02f, 1.0f},
};

float meanOf(const float* a, const float* b, uint8_t from, uint8_t to) {
  if (to <= from) return 0;
  float sum = 0;
  for (uint8_t i = from; i < to; i++) sum += 0.5f * (a[i] + b[i]);
  return sum / (to - from);
}

}  // namespace

const char* AnalyzerTuning::name(uint8_t i) { return i < kCount ? kTuningFields[i].name : ""; }
float AnalyzerTuning::minValue(uint8_t i) { return i < kCount ? kTuningFields[i].minValue : 0.0f; }
float AnalyzerTuning::maxValue(uint8_t i) { return i < kCount ? kTuningFields[i].maxValue : 0.0f; }
float AnalyzerTuning::get(uint8_t i) const { return i < kCount ? this->*(kTuningFields[i].field) : 0.0f; }
void AnalyzerTuning::set(uint8_t i, float value) {
  if (i < kCount) this->*(kTuningFields[i].field) = clampf(value, kTuningFields[i].minValue, kTuningFields[i].maxValue);
}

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
  drums_.reset();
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

  const AnalyzerTuning& t = tuning_;
  const float rangeA = 1.0f - std::exp(-dtS / t.rangeAverageS);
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
  f_.onset = jump > t.onsetMinJump && jump > t.onsetDeviations * fluxDev_ &&
             f_.secondsSinceOnset > t.onsetRefractoryS;
  f_.onsetStrength = f_.onset ? clamp01(jump / maxf(4.0f * fluxDev_, 0.05f)) : 0.0f;
  if (f_.onset) f_.secondsSinceOnset = 0;
  const float fluxA = 1.0f - std::exp(-dtS / t.fluxAverageS);
  fluxAvg_ += (f_.totalFlux - fluxAvg_) * fluxA;
  fluxDev_ += (std::fabs(jump) - fluxDev_) * fluxA;

  f_.secondsSinceKickHit += dtS;
  f_.secondsSinceSnareHit += dtS;
  f_.secondsSinceHatHit += dtS;
  f_.kickHit = f_.snareHit = f_.hatHit = false;
  if (n == DrumModel::kBands) {
    for (uint8_t b = 0; b < n; b++) mono_[b] = 0.5f * (audio.left[b] + audio.right[b]);
    drums_.update(mono_, dtS);
    f_.kickProb = drums_.kickProb;
    f_.snareProb = drums_.snareProb;
    f_.hatProb = drums_.hatProb;
    f_.kickHit = f_.kickProb > t.kickThreshold && f_.secondsSinceKickHit > t.hitRefractoryS;
    f_.snareHit = f_.snareProb > t.snareThreshold && f_.secondsSinceSnareHit > t.hitRefractoryS;
    f_.hatHit = f_.hatProb > t.hatThreshold && f_.secondsSinceHatHit > t.hitRefractoryS;
    if (f_.kickHit) f_.secondsSinceKickHit = 0;
    if (f_.snareHit) f_.secondsSinceSnareHit = 0;
    if (f_.hatHit) f_.secondsSinceHatHit = 0;
  } else {
    f_.kickProb = f_.snareProb = f_.hatProb = 0;
  }

  const bool useModel = t.kickModel >= 0.5f && n == DrumModel::kBands;
  f_.bassHit = useModel ? f_.kickHit && f_.secondsSinceBassHit > t.bassHitRefractoryS
                        : f_.bassRise > t.bassHitRise && f_.secondsSinceBassHit > t.bassHitRefractoryS;
  if (f_.bassHit) f_.secondsSinceBassHit = 0;
  return f_;
}

}  // namespace lc
