#pragma once

#include "DrumModel.h"
#include "Types.h"

namespace lc {

// Musical features derived from the band levels, computed once per frame by
// AudioAnalyzer so every effect sees the same values on the Teensy and in the simulator.
// All levels are 0-1 on the same scale as AudioFrame bands; in true silence everything is 0.
struct AudioFeatures {
  float level = 0;   // mean of all bands, both channels
  float bass = 0;    // mean of bands starting below 250 Hz
  float mid = 0;     // 250 Hz - 4 kHz
  float treble = 0;  // above 4 kHz

  // How far each range sits above its own ~0.4 s average (negative when getting quieter).
  float bassRise = 0;
  float midRise = 0;
  float trebleRise = 0;

  // Positive frame-to-frame change per band (L and R averaged), and its mean over all bands.
  float flux[kMaxBands] = {};
  float totalFlux = 0;

  // Onset: a sudden jump in totalFlux against its recent average (drums, note attacks).
  bool onset = false;          // true only on the frame it is detected
  float onsetStrength = 0;     // 0-1 size of that jump (0 on other frames)
  float secondsSinceOnset = 1e6f;

  // Bass hit: a kick. From the learned kick detector below when AnalyzerTuning::kickModel is on
  // (the default), otherwise bassRise crossing bassHitRise; at most every bassHitRefractoryS.
  bool bassHit = false;
  float secondsSinceBassHit = 1e6f;

  // Learned drum detection (lc::DrumModel, 32-band layouts only): the probability that a kick,
  // snare/clap or hat just happened, and one-shot hits when it crosses the class's threshold, at
  // most every hitRefractoryS. Kicks and hats are reported ~23 ms after the hit, snares ~46 ms.
  float kickProb = 0, snareProb = 0, hatProb = 0;
  bool kickHit = false, snareHit = false, hatHit = false;
  float secondsSinceKickHit = 1e6f, secondsSinceSnareHit = 1e6f, secondsSinceHatHit = 1e6f;
};

// The analyzer's detection constants. Kept together so they can be measured against real music
// (sim/calibrate.py sweeps them through the simulator's C API) and so genre profiles can differ.
struct AnalyzerTuning {
  float rangeAverageS = 0.4f;       // window of the bass/mid/treble averages that *Rise compares against
  float fluxAverageS = 0.5f;        // window of the flux average and deviation onsets compare against
  float onsetMinJump = 0.02f;       // flux jump an onset needs at least (ignores wiggles in quiet passages)
  float onsetDeviations = 2.5f;     // ... and in units of the flux's recent deviation
  float onsetRefractoryS = 0.1f;    // shortest time between onsets
  float bassHitRise = 0.1f;         // bassRise a bass hit needs (when kickModel is off)
  float bassHitRefractoryS = 0.12f; // shortest time between bass hits
  float kickModel = 1.0f;           // 1: bassHit comes from the learned kick detector, 0: from bassRise
  float kickThreshold = 0.6f;       // probabilities a kick / snare / hat hit needs
  float snareThreshold = 0.46f;
  float hatThreshold = 0.64f;
  float hitRefractoryS = 0.08f;     // shortest time between hits of one kind

  // Name, min, max of each field in order, for tools that set them by name.
  static constexpr uint8_t kCount = 12;
  static const char* name(uint8_t i);
  static float minValue(uint8_t i);
  static float maxValue(uint8_t i);
  float get(uint8_t i) const;
  void set(uint8_t i, float value);  // clamped to the field's range
};

// Band ranges follow the Visualizer sketch's 32-band layout (edges 43 Hz - 16 kHz); for other
// band counts they fall back to splitting the bands into thirds.
class AudioAnalyzer {
 public:
  void reset();
  const AudioFeatures& update(const AudioFrame& audio, float dtS);
  const AudioFeatures& features() const { return f_; }

  AnalyzerTuning& tuning() { return tuning_; }
  const AnalyzerTuning& tuning() const { return tuning_; }

 private:
  void configure(uint8_t numBands);

  AnalyzerTuning tuning_;
  AudioFeatures f_;
  uint8_t numBands_ = 0;
  uint8_t bassEnd_ = 0, midEnd_ = 0;  // bass = [0, bassEnd), mid = [bassEnd, midEnd), treble = [midEnd, n)
  float prevLeft_[kMaxBands] = {};
  float prevRight_[kMaxBands] = {};
  bool hasPrev_ = false;
  float bassAvg_ = 0, midAvg_ = 0, trebleAvg_ = 0;
  float fluxAvg_ = 0, fluxDev_ = 0;
  DrumModel drums_;
  float mono_[kMaxBands] = {};
};

// Lower edge in Hz of each band of the Visualizer sketch's layout (mirrors setupBands() in
// Visualizer.ino: 44117.6 Hz, N = 2048, 40 Hz - 16 kHz, at least one bin per band).
// edgesHz must hold numBands + 1 values.
void visualizerBandEdgesHz(uint8_t numBands, float* edgesHz);

}  // namespace lc
