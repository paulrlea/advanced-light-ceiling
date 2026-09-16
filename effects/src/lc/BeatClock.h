#pragma once

#include "AudioFeatures.h"
#include "Types.h"

namespace lc {

// A beat counter for effects with a `bpm` knob. It runs at the set tempo; with kick sync on, each
// detected kick near a beat pulls the phase toward it, so a roughly set BPM stays in time with
// the music instead of drifting off. Use one per effect and reset it in begin().
//
//   clock_.update(p(kBpm), on(kKickSync), features, ctx.dtS);
//   if (clock_.newBeat()) ...;               // once per beat
//   float phase = clock_.phase();            // 0-1 through the current beat
class BeatClock {
 public:
  // Kicks further than this from a beat (in beats) are ignored, so off-beat kicks don't drag it.
  static constexpr float kSyncWindow = 0.3f;
  // How much of the error one kick corrects. Low enough that a missed or extra kick barely shows.
  static constexpr float kSyncGain = 0.35f;

  void reset() {
    beats_ = 0;
    lastBeat_ = -1;
    newBeat_ = false;
  }

  void update(float bpm, bool kickSync, const AudioFeatures& features, float dtS) {
    const double beatsPerS = maxf(bpm, 1.0f) / 60.0;
    beats_ += beatsPerS * dtS;
    if (kickSync && features.bassHit) {
      // Where the kick actually was: it may have arrived a moment before this LED frame.
      const double kick = beats_ - features.secondsSinceBassHit * beatsPerS;
      const double error = kick - std::floor(kick + 0.5);  // -0.5 .. 0.5, 0 = right on a beat
      if (error > -kSyncWindow && error < kSyncWindow) beats_ -= error * kSyncGain;
    }
    // Count each beat once, even when a correction nudges the phase back across a boundary.
    const int64_t beat = static_cast<int64_t>(std::floor(beats_));
    newBeat_ = beat > lastBeat_;
    if (newBeat_) lastBeat_ = beat;
  }

  double beats() const { return beats_; }  // beats since reset, fractional
  float phase() const { return static_cast<float>(beats_ - std::floor(beats_)); }
  int64_t beatIndex() const { return lastBeat_; }
  bool newBeat() const { return newBeat_; }  // a beat started on this frame

 private:
  double beats_ = 0;
  int64_t lastBeat_ = -1;
  bool newBeat_ = false;
};

}  // namespace lc
