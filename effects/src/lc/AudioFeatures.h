#pragma once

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

  // Bass hit: bassRise crossing kBassHitRise (kicks), at most every 0.12 s.
  bool bassHit = false;
  float secondsSinceBassHit = 1e6f;
};

// Band ranges follow the Visualizer sketch's 32-band layout (edges 43 Hz - 16 kHz); for other
// band counts they fall back to splitting the bands into thirds.
class AudioAnalyzer {
 public:
  static constexpr float kBassHitRise = 0.1f;

  void reset();
  const AudioFeatures& update(const AudioFrame& audio, float dtS);
  const AudioFeatures& features() const { return f_; }

 private:
  void configure(uint8_t numBands);

  AudioFeatures f_;
  uint8_t numBands_ = 0;
  uint8_t bassEnd_ = 0, midEnd_ = 0;  // bass = [0, bassEnd), mid = [bassEnd, midEnd), treble = [midEnd, n)
  float prevLeft_[kMaxBands] = {};
  float prevRight_[kMaxBands] = {};
  bool hasPrev_ = false;
  float bassAvg_ = 0, midAvg_ = 0, trebleAvg_ = 0;
  float fluxAvg_ = 0, fluxDev_ = 0;
};

// Lower edge in Hz of each band of the Visualizer sketch's layout (mirrors setupBands() in
// Visualizer.ino: 44117.6 Hz, N = 2048, 40 Hz - 16 kHz, at least one bin per band).
// edgesHz must hold numBands + 1 values.
void visualizerBandEdgesHz(uint8_t numBands, float* edgesHz);

}  // namespace lc
