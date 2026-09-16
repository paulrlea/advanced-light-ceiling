#pragma once

#include <vector>

#include "../Effect.h"

namespace lc {

// Waves shoot across the strips on each kick, bouncing back the other way on the next one. The
// bass note steers the colour and a dim glow column, so a rolling bassline slides them across.
//
// Why not a low-end spectrum: the Teensy's FFT bins are 21.5 Hz wide, and on real hard dance the
// bass sits in the lowest two bands (43-86 Hz) almost all the time (calibration/), so a roll moves
// only a band or two. The pitch estimate here is a heavily weighted centroid of the lowest bands,
// smoothed: enough to follow a roll's direction, not to name a note.
class BounceRoll : public Effect {
 public:
  BounceRoll();
  const char* name() const override { return "Bounce roll"; }
  const char* description() const override {
    return "Waves shoot across the strips on kicks, bouncing back and forth; the bass note steers colour.";
  }
  const char* triggerLabel() const override { return "Roll"; }
  void begin(const Layout& layout) override;
  void render(const Layout& layout, const AudioFrame& audio, const AudioFeatures& features,
              const RenderContext& ctx, Rgb* out) override;

 private:
  enum { kThreshold, kCrossS, kWidth, kTrail, kBow, kGlow, kGlideS, kAlternate, kAlong, kCount };
  Param params_[kCount];

  struct Wave {
    double born;
    float strength;
    float color;  // palette position when launched (the bass pitch)
    bool leftToRight;
    bool active;
  };
  static constexpr int kMaxWaves = 6;
  Wave waves_[kMaxWaves];

  std::vector<float> travel_;  // per LED: 0-1 along the direction waves travel
  std::vector<float> side_;    // per LED: -1..1 across it, for the bow
  bool builtAlong_ = false;
  bool nextLeftToRight_ = true;
  double lastWave_ = -1e9;
  float pitch_ = 0.3f;         // smoothed bass pitch, 0 = lowest band
  float lowLevel_ = 0;         // smoothed low-end level
  float pitchTarget_ = 0.3f;   // from the latest audio frame
  float lowTarget_ = 0;

  void place(const Layout& layout, bool along);
  void launch(double now, float strength);
};

}  // namespace lc
