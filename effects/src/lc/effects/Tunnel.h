#pragma once

#include <vector>

#include "../BeatClock.h"
#include "../Effect.h"

namespace lc {

// Concentric rings rush toward the centre in time with the bpm knob, each in its own colour, and
// every kick shoves them back out. The pad fires a bright pulse outward from the middle.
class Tunnel : public Effect {
 public:
  Tunnel();
  const char* name() const override { return "Tunnel"; }
  const char* description() const override {
    return "Rings rush into the centre on the beat and kicks push them back. Pad fires a pulse outward.";
  }
  const char* triggerLabel() const override { return "Pulse"; }
  bool playsInSilence() const override { return true; }
  void begin(const Layout& layout) override;
  void render(const Layout& layout, const AudioFrame& audio, const AudioFeatures& features,
              const RenderContext& ctx, Rgb* out) override;

 private:
  enum { kBpm, kRings, kRingsPerBeat, kThickness, kPunch, kLevel, kKickSync, kRound, kOutward, kCount };
  Param params_[kCount];

  BeatClock clock_;
  std::vector<float> square_, round_;  // per LED: distance from the centre, 0 centre - 1 edge
  float kick_ = 0;
  double pulseBorn_ = -1e9;
  float pulseStrength_ = 0;
};

}  // namespace lc
