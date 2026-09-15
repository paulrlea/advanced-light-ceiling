#pragma once

#include <vector>

#include "Types.h"

namespace lc {

enum class StripAxis : uint8_t { Horizontal = 0, Vertical = 1 };

// Parallel strips on a grid. LED index order is the wiring order: strip 0 first,
// then strip 1, ... With serpentine wiring every odd strip runs backwards.
struct GridConfig {
  uint16_t stripCount = 8;
  uint16_t ledsPerStrip = 75;
  float pitchCm = 100.0f / 30.0f;  // LED spacing along a strip
  float spacingCm = 15.0f;         // distance between adjacent strips
  float originXCm = 0.0f;          // corner where strip 0 begins
  float originYCm = 0.0f;
  StripAxis axis = StripAxis::Horizontal;
  bool serpentine = true;
  uint8_t outputs = 1;  // data lines; whole strips are split evenly between them
};

struct LedInfo {
  float x, y;             // cm, room coordinates
  uint16_t strip;
  uint16_t indexInStrip;  // position along the strip in wiring order
  uint8_t output;
};

class Layout {
 public:
  // Returns false (and leaves the layout empty) for a config with no strips, LEDs or outputs.
  bool buildGrid(const GridConfig& config);

  size_t size() const { return leds_.size(); }
  const LedInfo& operator[](size_t i) const { return leds_[i]; }
  const GridConfig& grid() const { return grid_; }

  float minX() const { return minX_; }
  float minY() const { return minY_; }
  float width() const { return maxX_ - minX_; }
  float height() const { return maxY_ - minY_; }

  // Position within the LED bounding box, 0-1. A zero-size extent maps to 0.5.
  float normX(float x) const { return width() > 0 ? (x - minX_) / width() : 0.5f; }
  float normY(float y) const { return height() > 0 ? (y - minY_) / height() : 0.5f; }

 private:
  GridConfig grid_;
  std::vector<LedInfo> leds_;
  float minX_ = 0, minY_ = 0, maxX_ = 0, maxY_ = 0;
};

}  // namespace lc
