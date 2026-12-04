#pragma once

#include "../Effect.h"
#include "../StripGrid.h"

namespace lc {

// A beat-synced build. Every kick drops a bar of light from the far end of the strips; it falls
// and lands on top of the stack at the near end. Once the ceiling is full, every kick lifts the
// top bar away again, and when it is empty it starts filling. The pad adds a bar by hand.
class KickStack : public Effect {
 public:
  KickStack();
  const char* name() const override { return "Kick stack"; }
  const char* description() const override {
    return "Each kick drops a bar that stacks up until the ceiling is full, then each kick takes one away.";
  }
  const char* triggerLabel() const override { return "Add"; }
  void begin(const Layout& layout) override;
  void render(const Layout& layout, const AudioFrame& audio, const AudioFeatures& features,
              const RenderContext& ctx, Rgb* out) override;

  // For tests: bars resting on the stack, and whether the next kick adds (true) or removes one.
  int stacked() const { return stacked_; }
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
  int stacked_ = 0;   // bars resting on the stack
  int inFlight_ = 0;  // bars falling toward the stack, counted as already claimed
  bool filling_ = true;
  int holdLeft_ = 0;
  int bars_ = 8;
  double lastKick_ = -1e9;
  float colorBase_ = 0;

  void kick(double now);
  void launch(double now, int slot, bool rising);
  void drawBar(float lo, float hi, Rgb color, Rgb* out) const;
};

}  // namespace lc
