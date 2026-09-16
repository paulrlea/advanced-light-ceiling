#pragma once

#include <vector>

#include "../Effect.h"
#include "../StripGrid.h"

namespace lc {

// Northern lights: soft ribbons of colour that fold and drift slowly across the ceiling.
// Music can lift the glow; the pad sends a bright surge rippling through the curtains.
class Aurora : public Effect {
 public:
  Aurora();
  const char* name() const override { return "Aurora"; }
  const char* description() const override {
    return "Slow folding ribbons of colour drifting across the ceiling. Pad sends a bright surge.";
  }
  int8_t signaturePalette() const override { return kPaletteAurora; }
  const char* triggerLabel() const override { return "Surge"; }
  bool playsInSilence() const override { return true; }
  void begin(const Layout& layout) override;
  void render(const Layout& layout, const AudioFrame& audio, const AudioFeatures& features,
              const RenderContext& ctx, Rgb* out) override;

 private:
  enum { kGlow, kScale, kSpeed, kSharpness, kColorDrift, kReact, kCount };
  Param params_[kCount];

  // Slow-varying fields (the warp, the veil and the colour) are evaluated every kKnot LEDs along
  // each strip and interpolated, so only the fine folds cost a noise lookup per LED.
  static constexpr uint16_t kKnot = 5;
  StripGrid grid_;
  std::vector<float> knots_;  // per strip, per knot: warp, veil, hue
  float alongSpan_ = 1;
  double z_ = 0;         // noise time
  double colorZ_ = 0;
  double surgeBorn_ = -1e9;
  float surgeStrength_ = 0;
  float loud_ = 0;
};

}  // namespace lc
