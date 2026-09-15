#pragma once

#include "../Effect.h"

namespace lc {

// Diagnostic: a comet runs through the LEDs in wiring order, coloured by data
// output, with strip starts green and ends red. Checks layout mapping and wiring.
class WiringTest : public Effect {
 public:
  WiringTest();
  const char* name() const override { return "Wiring test"; }
  const char* description() const override {
    return "Comet follows LED index order, coloured per output; strip starts green, ends red.";
  }
  void render(const Layout& layout, const AudioFrame& audio, const AudioFeatures& features,
              const RenderContext& ctx, Rgb* out) override;

 private:
  enum { kSpeed, kTail, kShowEnds, kCount };
  Param params_[kCount];
};

}  // namespace lc
