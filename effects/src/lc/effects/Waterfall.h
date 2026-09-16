#pragma once

#include <vector>

#include "../BandNormalizer.h"
#include "../Effect.h"
#include "../StripGrid.h"

namespace lc {

// A scrolling spectrogram: each strip is a slice of the spectrum and the music's recent history
// scrolls along it, newest at one end. The pad drops a bright marker line into the stream.
class Waterfall : public Effect {
 public:
  Waterfall();
  const char* name() const override { return "Waterfall"; }
  const char* description() const override {
    return "Scrolling spectrogram: each strip is a band range, history flows along it. Pad marks a line.";
  }
  const char* triggerLabel() const override { return "Marker"; }
  void begin(const Layout& layout) override;
  void render(const Layout& layout, const AudioFrame& audio, const AudioFeatures& features,
              const RenderContext& ctx, Rgb* out) override;

 private:
  enum { kScroll, kContrast, kFade, kNormalize, kMirror, kReverse, kColorByLevel, kCount };
  Param params_[kCount];

  StripGrid grid_;
  BandNormalizer normalizer_;
  std::vector<float> rows_;     // ring buffer: length rows x strips, level 0-1 after contrast
  std::vector<float> markers_;  // ring buffer: marker brightness per row
  std::vector<float> live_;     // the row being gathered (max level so far), per strip
  float liveMarker_ = 0;
  uint16_t newest_ = 0;         // ring index of the newest completed row
  float rowFrac_ = 0;           // 0-1 progress toward the next row

  float row(uint16_t age, uint16_t strip) const;
  float marker(uint16_t age) const;
};

}  // namespace lc
