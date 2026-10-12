#pragma once

#include <vector>

#include "../Effect.h"

namespace lc {

// A slow whirlpool seen from above: spiral arms turn around the middle of the ceiling while their
// colours flow inward and vanish into a dark centre, so the room seems to drain into the distance.
// Music can lift and hurry it a little. Hold the pad to warp: everything falls in faster.
class Vortex : public Effect {
 public:
  Vortex();
  const char* name() const override { return "Vortex"; }
  const char* description() const override {
    return "Spiral arms turn and their colours flow into a dark centre. Hold the pad to warp inward.";
  }
  const char* triggerLabel() const override { return "Warp"; }
  int8_t signaturePalette() const override { return kPaletteOcean; }
  bool playsInSilence() const override { return true; }
  void begin(const Layout& layout) override;
  void render(const Layout& layout, const AudioFrame& audio, const AudioFeatures& features,
              const RenderContext& ctx, Rgb* out) override;

 private:
  enum { kLevel, kArms, kTwist, kSpin, kZoom, kThickness, kReact, kCount };
  Param params_[kCount];

  // Per LED, precomputed: angle around the centre in turns (-0.5..0.5), log of the distance, and
  // how much the dark centre dims it (0 at the middle - 1 outside it).
  std::vector<float> turn_, logR_, hole_;
  double spin_ = 0;   // turns the arms have rotated
  double fall_ = 0;   // how far the colours have flowed inward
  float loud_ = 0;    // smoothed loudness
  float swell_ = 0;   // kick envelope
  float warp_ = 0;    // pad envelope, 0-1
};

}  // namespace lc
