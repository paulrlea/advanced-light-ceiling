#pragma once

#include "../BandNormalizer.h"
#include "../Effect.h"

namespace lc {

// Classic analyzer bars laid out across the ceiling. Bands run along one axis; each bar grows
// outward from the centre line of the other axis, or from one end of it (from_end).
class SpectrumBars : public Effect {
 public:
  SpectrumBars();
  const char* name() const override { return "Spectrum bars"; }
  const char* description() const override {
    return "Frequency bands side by side; each bar grows from the centre line, or one end, with its level.";
  }
  void begin(const Layout& layout) override;
  void render(const Layout& layout, const AudioFrame& audio, const AudioFeatures& features,
              const RenderContext& ctx, Rgb* out) override;

 private:
  enum { kAxis, kMirror, kColorOffset, kColorSpan, kSaturation, kSoftness, kFloor, kNorm, kNormTime, kFromEnd, kReverse, kCount };
  Param params_[kCount];
  BandNormalizer normalizer_;
};

}  // namespace lc
