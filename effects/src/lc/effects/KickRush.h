#pragma once

#include "../Effect.h"
#include "../StripGrid.h"

namespace lc {

// Dark until a hard kick, which sends a white bar racing down the full length of every strip at
// once, so the room seems to stretch. Harder kicks are brighter; the threshold picks how hard.
class KickRush : public Effect {
 public:
  KickRush();
  const char* name() const override { return "Kick rush"; }
  const char* description() const override {
    return "Dark, until hard kicks send a fast white bar down the length of every strip.";
  }
  const char* triggerLabel() const override { return "Rush"; }
  void begin(const Layout& layout) override;
  void render(const Layout& layout, const AudioFrame& audio, const AudioFeatures& features,
              const RenderContext& ctx, Rgb* out) override;

 private:
  enum { kThreshold, kSpeed, kLength, kFade, kTint, kReverse, kBothEnds, kCount };
  Param params_[kCount];

  struct Bar {
    double born;
    float strength;
    float color;  // palette position, for tint
    bool active;
  };
  static constexpr int kMaxBars = 8;
  Bar bars_[kMaxBars];

  StripGrid grid_;
  double lastRush_ = -1e9;
  float color_ = 0;

  void launch(double now, float strength);
};

}  // namespace lc
