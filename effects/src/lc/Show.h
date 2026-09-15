#pragma once

#include <vector>

#include "AudioFeatures.h"
#include "Effect.h"
#include "Layout.h"

namespace lc {

// Runs the selected effect on one layout: owns the audio analyzer and the colour
// buffer. The simulator's DLL and the Teensy LED firmware both drive effects through
// this class, so they behave identically.
class Show {
 public:
  // Returns false for an invalid config (see Layout::buildGrid).
  bool setGrid(const GridConfig& config);
  const Layout& layout() const { return layout_; }

  bool selectEffect(uint8_t index);
  uint8_t effectIndex() const { return effectIndex_; }
  Effect* effect();

  // Renders one frame into bytes (3 per LED, RGB order).
  void render(const AudioFrame& audio, double timeS, float dtS, float brightness, uint8_t* bytes);
  const AudioFeatures& features() const { return analyzer_.features(); }

 private:
  Layout layout_;
  AudioAnalyzer analyzer_;
  std::vector<Rgb> colors_;
  RenderContext ctx_;
  uint8_t effectIndex_ = 0;
};

}  // namespace lc
