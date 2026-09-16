#pragma once

#include <vector>

#include "../Effect.h"

namespace lc {

// A lava lamp: soft blobs drift slowly, merge and split over a dim glow. Bass swells them a
// little; the pad heats the lamp so the blobs grow and hurry while it's held.
class Lava : public Effect {
 public:
  Lava();
  const char* name() const override { return "Lava"; }
  const char* description() const override {
    return "Lava lamp: slow blobs drift, merge and split over a dim glow. Pad heats it up.";
  }
  int8_t signaturePalette() const override { return kPaletteLava; }
  const char* triggerLabel() const override { return "Heat"; }
  bool playsInSilence() const override { return true; }
  void begin(const Layout& layout) override;
  void render(const Layout& layout, const AudioFrame& audio, const AudioFeatures& features,
              const RenderContext& ctx, Rgb* out) override;

 private:
  enum { kBlobs, kSize, kSpeed, kGlow, kBassSwell, kEdge, kCount };
  Param params_[kCount];

  static constexpr int kMaxBlobs = 10;
  struct Blob {
    float fx, fy;     // wander frequencies (cycles per unit of lamp time)
    float px, py;     // phases
    float size;       // relative radius
  };
  Blob blobs_[kMaxBlobs];
  float bx_[kMaxBlobs], by_[kMaxBlobs], r2_[kMaxBlobs];  // this frame: position cm, radius squared

  std::vector<float> x_, y_;  // LED positions relative to the layout's corner, cm
  float w_ = 1, h_ = 1;
  double lampTime_ = 0;
  float heat_ = 0;
  float swell_ = 0;
};

}  // namespace lc
