#pragma once
#include <stdint.h>
#include <stddef.h>
#include <string.h>

// Temporary output-only override. No effects, EEPROM, palette or master state are changed.
class StripTest {
 public:
  static constexpr uint32_t leaseMs = 2000;
  bool start(int strip, int r, int g, int b, int percent, int strips, uint32_t now) {
    if (strip < 0 || strip >= strips || r < 0 || r > 255 || g < 0 || g > 255 ||
        b < 0 || b > 255 || percent < 1 || percent > 25) return false;
    strip_ = strip;
    rgb_[0] = static_cast<uint8_t>(r * percent / 100);
    rgb_[1] = static_cast<uint8_t>(g * percent / 100);
    rgb_[2] = static_cast<uint8_t>(b * percent / 100);
    refreshed_ = now;
    return true;
  }
  void stop() { strip_ = -1; }
  bool apply(uint8_t* frame, int strips, int ledsPerStrip, uint32_t now) {
    if (strip_ < 0) return false;
    if (strip_ >= strips || static_cast<uint32_t>(now - refreshed_) >= leaseMs) {
      stop();
      return false;
    }
    memset(frame, 0, static_cast<size_t>(strips) * ledsPerStrip * 3);
    for (int i = strip_ * ledsPerStrip; i < (strip_ + 1) * ledsPerStrip; ++i)
      memcpy(frame + i * 3, rgb_, 3);
    return true;
  }
 private:
  int strip_ = -1;
  uint8_t rgb_[3] = {};
  uint32_t refreshed_ = 0;
};
