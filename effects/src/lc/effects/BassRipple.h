#pragma once

#include "../Effect.h"

namespace lc {

// Each bass hit launches an expanding ring of light across the ceiling; the
// mid bands add a dim colour wash underneath.
class BassRipple : public Effect {
 public:
  BassRipple();
  const char* name() const override { return "Bass ripple"; }
  const char* description() const override {
    return "Bass hits send rings of light outward; mids set a dim background wash.";
  }
  void begin(const Layout& layout) override;
  void render(const Layout& layout, const AudioFrame& audio, const AudioFeatures& features,
              const RenderContext& ctx, Rgb* out) override;

 private:
  enum { kThreshold, kSpeed, kWidth, kDecay, kHueStep, kBackground, kRandomOrigin, kCount };
  Param params_[kCount];

  struct Ring {
    float x, y;
    double born;
    float strength, hue;
    bool active;
  };
  static constexpr int kMaxRings = 8;
  Ring rings_[kMaxRings];

  double lastSpawn_ = -1e9;
  float hue_ = 0;
  uint32_t rng_ = 0x9E3779B9u;

  float random01();
  void spawn(const Layout& layout, double now, float strength);
};

}  // namespace lc
