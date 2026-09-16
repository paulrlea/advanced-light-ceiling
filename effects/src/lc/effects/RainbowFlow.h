#pragma once

#include <vector>

#include "../BeatClock.h"
#include "../Effect.h"

namespace lc {

// The palette as a gradient laid across the room, scrolling smoothly, or stepping once per beat
// at the tempo on the bpm knob. The pad jumps the colours halfway round.
class RainbowFlow : public Effect {
 public:
  RainbowFlow();
  const char* name() const override { return "Rainbow flow"; }
  const char* description() const override {
    return "Palette gradient scrolling across the room, smoothly or one step per beat. Pad jumps it.";
  }
  int8_t signaturePalette() const override { return kPaletteRainbow; }
  const char* triggerLabel() const override { return "Jump"; }
  bool playsInSilence() const override { return true; }
  void begin(const Layout& layout) override;
  void render(const Layout& layout, const AudioFrame& audio, const AudioFeatures& features,
              const RenderContext& ctx, Rgb* out) override;

 private:
  enum { kSpeed, kRepeats, kAngle, kLevel, kBpm, kStep, kOnBeat, kKickSync, kCount };
  Param params_[kCount];

  BeatClock clock_;
  std::vector<float> dx_, dy_;  // LED position from the centre, -1..1 of the larger half-size
  double drift_ = 0;            // smooth-scroll offset
  float jumpTarget_ = 0, jump_ = 0;
};

}  // namespace lc
