#pragma once

#include <vector>

#include "../Effect.h"

namespace lc {

// House lights: a steady wash in the current palette, optionally spread across the room,
// drifting and breathing. Loudness can lift it; the trigger bumps it to full while held.
class Solid : public Effect {
 public:
  Solid();
  const char* name() const override { return "Solid"; }
  const char* description() const override {
    return "Steady colour wash from the palette; can spread, drift and breathe. Pad bumps it to full.";
  }
  const char* triggerLabel() const override { return "Bump"; }
  bool playsInSilence() const override { return true; }
  void begin(const Layout& layout) override;
  void render(const Layout& layout, const AudioFrame& audio, const AudioFeatures& features,
              const RenderContext& ctx, Rgb* out) override;

 private:
  enum { kLevel, kPosition, kSpread, kDrift, kBreathe, kBreatheS, kReact, kCount };
  Param params_[kCount];

  std::vector<float> diagonal_;  // 0-1 across the room, corner to corner
  double drift_ = 0;             // palette offset accumulated from the drift speed
  double breathePhase_ = 0;      // 0-1 cycles
  float bump_ = 0;
  float loud_ = 0;
};

}  // namespace lc
