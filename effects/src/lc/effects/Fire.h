#pragma once

#include <vector>

#include "../Effect.h"
#include "../StripGrid.h"

namespace lc {

// Flames rise along every strip from one end (or both): each strip is a column of heat that
// sparks at the base, drifts upward and cools. Bass feeds the fire; the pad makes it flare.
class Fire : public Effect {
 public:
  Fire();
  const char* name() const override { return "Fire"; }
  const char* description() const override {
    return "Flames rise along the strips from one end; bass feeds them. Pad flares, hold to roar.";
  }
  int8_t signaturePalette() const override { return kPaletteFire; }
  const char* triggerLabel() const override { return "Flare"; }
  bool playsInSilence() const override { return true; }
  void begin(const Layout& layout) override;
  void render(const Layout& layout, const AudioFrame& audio, const AudioFeatures& features,
              const RenderContext& ctx, Rgb* out) override;

 private:
  enum { kHeight, kSparking, kBassFuel, kIdle, kSpeed, kBothEnds, kFarEnd, kCount };
  Param params_[kCount];

  // The heat simulation runs at a fixed rate, so it looks the same at any LED frame rate.
  static constexpr float kStepHz = 60.0f;

  StripGrid grid_;
  std::vector<float> heat_;  // strips x cells, 0-1; cell 0 is the base of the flame
  static constexpr uint32_t kSeed = 0xF1AE0001u;
  Rng rng_{kSeed};
  float stepDebt_ = 0;
  float fuel_ = 0;   // smoothed bass drive
  float flare_ = 0;  // pad envelope

  void step(uint16_t cells);
};

}  // namespace lc
