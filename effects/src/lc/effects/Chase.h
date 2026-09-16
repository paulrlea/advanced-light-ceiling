#pragma once

#include <vector>

#include "../BeatClock.h"
#include "../Effect.h"
#include "../StripGrid.h"

namespace lc {

// Bars of light chase from strip to strip in time with the bpm knob: a sweep, a bounce, a pair
// running out from the centre, or a fill. Kicks punch the brightness; the pad reverses direction.
class Chase : public Effect {
 public:
  Chase();
  const char* name() const override { return "Chase"; }
  const char* description() const override {
    return "Bars chase across the strips on the beat: sweep, bounce, centre-out or fill. Pad reverses.";
  }
  const char* triggerLabel() const override { return "Reverse"; }
  bool playsInSilence() const override { return true; }
  void begin(const Layout& layout) override;
  void render(const Layout& layout, const AudioFrame& audio, const AudioFeatures& features,
              const RenderContext& ctx, Rgb* out) override;

 private:
  enum { kBpm, kStepsPerBeat, kPattern, kTail, kWidth, kReact, kKickSync, kGlide, kAlong, kCount };
  Param params_[kCount];
  enum Pattern { kSweep = 0, kBounce, kCentreOut, kFill };

  BeatClock clock_;
  StripGrid grid_;
  std::vector<float> lanePos_;  // per LED: position in lanes (strip index, or bar slots along)
  float lanes_ = 1;
  bool builtAlong_ = false;
  double pos_ = 0;       // lanes travelled, signed by direction
  double lastBeats_ = 0;
  int direction_ = 1;
  float kick_ = 0;

  void place(const Layout& layout, bool along);
};

}  // namespace lc
