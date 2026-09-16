#pragma once

#include <vector>

#include "../Effect.h"

namespace lc {

// Left and right push light in from opposite ends of the ceiling: each channel's loudness sets
// how far its side reaches, and kicks send waves racing inward. Where the two sides meet, they
// flare. The pad sends a wave from each end to collide in the middle.
class StereoCollide : public Effect {
 public:
  StereoCollide();
  const char* name() const override { return "Stereo collide"; }
  const char* description() const override {
    return "Left and right push in from opposite ends and flare where they meet; hits send waves.";
  }
  const char* triggerLabel() const override { return "Clash"; }
  void begin(const Layout& layout) override;
  void render(const Layout& layout, const AudioFrame& audio, const AudioFeatures& features,
              const RenderContext& ctx, Rgb* out) override;

 private:
  enum { kReach, kSmooth, kPulse, kSpeed, kWidth, kFlare, kAcross, kCount };
  Param params_[kCount];

  struct Wave {
    double born;
    float strength;
    uint8_t side;  // 0 = starts at the left end, 1 = at the right end
    bool active;
  };
  static constexpr int kMaxWaves = 16;
  Wave waves_[kMaxWaves];

  std::vector<float> along_;  // 0-1 from the left end to the right end, per LED
  bool builtAcross_ = false;
  float spanCm_ = 1;
  float left_ = 0, right_ = 0;  // smoothed channel levels

  void launch(double now, uint8_t side, float strength);
  void place(const Layout& layout, bool across);
};

}  // namespace lc
