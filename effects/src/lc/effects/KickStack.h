#pragma once

#include "../Effect.h"
#include "../StripGrid.h"

namespace lc {

// A beat-synced build. Every kick drops a bar of light from the far end of the strips; it falls
// and lands on top of the stack at the near end. Once the ceiling is full it pulses on each kick
// for `hold_kicks` kicks, then every kick drops the bottom bar out of the near end, so the stack
// empties from the end it started at, and when it is empty it starts filling again. The pad
// stands in for a kick.
class KickStack : public Effect {
 public:
  KickStack();
  const char* name() const override { return "Kick stack"; }
  const char* description() const override {
    return "Each kick drops a bar that stacks up until the ceiling is full, pulses on the kicks, then empties from the other end.";
  }
  const char* triggerLabel() const override { return "Add"; }
  void begin(const Layout& layout) override;
  void render(const Layout& layout, const AudioFrame& audio, const AudioFeatures& features,
              const RenderContext& ctx, Rgb* out) override;

  // For tests: bars resting on the stack, and whether the next kick adds (true) or removes one.
  int stacked() const { return stacked_; }
  int lowest() const { return low_; }  // slot of the bottom resting bar
  bool filling() const { return filling_; }

 private:
  enum { kBars, kFallS, kThreshold, kHoldKicks, kGap, kSpread, kFlash, kReverse, kCount };
  Param params_[kCount];

  // A bar in the air: falling onto slot `slot`, or leaving from it (rising back up and fading).
  struct Flyer {
    double born;
    int slot;
    float color;
    bool rising;
    bool active;
  };
  static constexpr int kMaxFlyers = 12;
  static constexpr int kMaxBars = 24;
  Flyer flyers_[kMaxFlyers];
  double landedAt_[kMaxBars];

  StripGrid grid_;
  int stacked_ = 0;   // bars resting on the stack, in slots low_ .. low_ + stacked_ - 1
  int low_ = 0;       // emptying takes bars from this end, so the stack moves up as it goes
  int inFlight_ = 0;  // bars falling toward the stack, counted as already claimed
  bool filling_ = true;
  int holdLeft_ = 0;
  int bars_ = 8;
  double lastKick_ = -1e9;
  double pulseAt_ = -1e9;  // last kick while held full
  float colorBase_ = 0;

  void kick(double now);
  void launch(double now, int slot, bool rising);
  void drawBar(float lo, float hi, Rgb color, Rgb* out) const;
};

}  // namespace lc
