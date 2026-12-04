#pragma once

#include <vector>

#include "../BeatClock.h"
#include "../Effect.h"
#include "../StripGrid.h"

namespace lc {

// A snake that builds across the ceiling: it runs up the first strip, turns, runs back down the
// next, and so on, back and forth, growing until the ceiling is full. Then its tail follows the
// same path and clears it, and the next snake starts from the other side. It moves at the bpm
// (kept in time by kicks), each kick shoves it forward, and the pad is a turbo.
class Snake : public Effect {
 public:
  Snake();
  const char* name() const override { return "Snake"; }
  const char* description() const override {
    return "A snake winds back and forth across the strips on the beat, filling the ceiling, then clears it.";
  }
  const char* triggerLabel() const override { return "Turbo"; }
  bool playsInSilence() const override { return true; }
  void begin(const Layout& layout) override;
  void render(const Layout& layout, const AudioFrame& audio, const AudioFeatures& features,
              const RenderContext& ctx, Rgb* out) override;

  // For tests: head and tail along the path, in LEDs from where this pass started.
  float head() const { return static_cast<float>(head_); }
  float tail() const { return static_cast<float>(tail_); }

 private:
  enum { kBpm, kStripsPerBeat, kKickPush, kLength, kTailFade, kHeadGlow, kSpread, kKickSync, kCount };
  Param params_[kCount];

  StripGrid grid_;
  BeatClock clock_;
  std::vector<uint32_t> path_;  // LED index of each step along the back-and-forth path
  double head_ = 0, tail_ = 0, lastBeats_ = 0;
  float surge_ = 0;   // kick shove still to travel, in LEDs
  float kick_ = 0;    // kick brightness envelope
  bool clearing_ = false;
  bool backward_ = false;  // this pass runs the path from its far end
  float colorBase_ = 0;

  size_t at(size_t step) const { return path_[backward_ ? path_.size() - 1 - step : step]; }
  void restart();
};

}  // namespace lc
