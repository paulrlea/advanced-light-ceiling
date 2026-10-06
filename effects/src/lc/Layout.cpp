#include "Layout.h"

namespace lc {

bool Layout::buildGrid(const GridConfig& c) {
  leds_.clear();
  minX_ = minY_ = maxX_ = maxY_ = 0;
  if (c.stripCount == 0 || c.ledsPerStrip == 0 || c.outputs == 0 || c.pitchCm <= 0) return false;

  grid_ = c;
  leds_.reserve(static_cast<size_t>(c.stripCount) * c.ledsPerStrip);
  for (uint16_t s = 0; s < c.stripCount; s++) {
    const bool reversed = (c.serpentine && (s % 2 == 1)) != c.reverseAlong;
    const uint16_t row = c.reverseStrips ? static_cast<uint16_t>(c.stripCount - 1 - s) : s;
    for (uint16_t k = 0; k < c.ledsPerStrip; k++) {
      uint16_t cell = reversed ? static_cast<uint16_t>(c.ledsPerStrip - 1 - k) : k;
      float along = (cell + 0.5f) * c.pitchCm;
      float across = row * c.spacingCm;
      LedInfo led;
      if (c.axis == StripAxis::Horizontal) {
        led.x = c.originXCm + along;
        led.y = c.originYCm + across;
      } else {
        led.x = c.originXCm + across;
        led.y = c.originYCm + along;
      }
      led.strip = s;
      led.indexInStrip = k;
      led.output = static_cast<uint8_t>(static_cast<uint32_t>(s) * c.outputs / c.stripCount);
      leds_.push_back(led);
    }
  }

  minX_ = maxX_ = leds_[0].x;
  minY_ = maxY_ = leds_[0].y;
  for (const LedInfo& led : leds_) {
    if (led.x < minX_) minX_ = led.x;
    if (led.x > maxX_) maxX_ = led.x;
    if (led.y < minY_) minY_ = led.y;
    if (led.y > maxY_) maxY_ = led.y;
  }
  return true;
}

}  // namespace lc
