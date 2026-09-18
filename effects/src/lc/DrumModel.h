#pragma once

#include "Types.h"

namespace lc {

// Learned kick, snare and hat detection on the 32 band levels: the boosted trees in DrumModelData.h,
// trained by sim/export_drum_model.py on the DJ's library and measured by sim/detector_lab.py.
//
// Each audio frame it builds the same 205 features detector_lab.features() does (each band's level,
// its change over 1, 2, 4 and 8 frames, the mean rise of nine runs of bands, and each run against
// its own ~1 s average), walks the trees, and turns the scores into probabilities. The kick and hat
// models judge the frame two frames after a hit's first frame (~23 ms), the snare model four
// (~46 ms), so that is when the probabilities peak.
class DrumModel {
 public:
  static constexpr int kBands = 32;
  static constexpr int kHistory = 9;  // the current frame and the 8 before it

  void reset();
  // levels: the 32 band levels (L and R averaged). Updates kickProb/snareProb/hatProb.
  void update(const float* levels, float dtS);

  float kickProb = 0, snareProb = 0, hatProb = 0;

 private:
  void computeFeatures(float dtS);
  float history_[kHistory][kBands] = {};
  int newest_ = 0;    // ring index of the current frame
  int frames_ = 0;    // frames seen so far (caps at kHistory)
  float slow_[9] = {};
  bool slowStarted_ = false;
  float features_[256] = {};
};

}  // namespace lc
