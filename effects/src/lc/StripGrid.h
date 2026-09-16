#pragma once

#include <vector>

#include "Layout.h"
#include "Types.h"

namespace lc {

// Deterministic random numbers (xorshift32), identical on the Teensy and the PC.
struct Rng {
  uint32_t state = 0x2545F491u;
  explicit Rng(uint32_t seed = 0x2545F491u) : state(seed ? seed : 1u) {}
  float next01() {
    state ^= state << 13;
    state ^= state >> 17;
    state ^= state << 5;
    return (state >> 8) / 16777216.0f;
  }
  float range(float lo, float hi) { return lo + (hi - lo) * next01(); }
  // 0 .. n-1
  uint32_t below(uint32_t n) {
    uint32_t v = static_cast<uint32_t>(next01() * n);
    return v < n ? v : n - 1;
  }
};

// The layout as rows of LEDs in space: strip s, cell c = the c-th LED from the strip's start
// edge, whatever the wiring direction (serpentine strips run backwards in index order).
// For effects that move along strips (rain, fire) or step across them (chases).
class StripGrid {
 public:
  void build(const Layout& layout) {
    const GridConfig& g = layout.grid();
    strips_ = g.stripCount;
    length_ = g.ledsPerStrip;
    pitchCm_ = g.pitchCm;
    spacingCm_ = g.spacingCm;
    alongY_ = g.axis == StripAxis::Vertical;
    order_.assign(static_cast<size_t>(strips_) * length_, 0);
    for (size_t i = 0; i < layout.size(); i++) {
      const LedInfo& led = layout[i];
      const bool reversed = g.serpentine && (led.strip % 2 == 1);
      const uint16_t cell = reversed ? static_cast<uint16_t>(length_ - 1 - led.indexInStrip) : led.indexInStrip;
      order_[static_cast<size_t>(led.strip) * length_ + cell] = static_cast<uint32_t>(i);
    }
  }

  uint16_t strips() const { return strips_; }
  uint16_t length() const { return length_; }  // LEDs per strip
  float pitchCm() const { return pitchCm_; }
  float spacingCm() const { return spacingCm_; }
  bool alongY() const { return alongY_; }  // strips run along y (vertical axis)
  float lengthCm() const { return length_ * pitchCm_; }
  float widthCm() const { return strips_ > 1 ? (strips_ - 1) * spacingCm_ : 0.0f; }

  size_t led(uint16_t strip, uint16_t cell) const { return order_[static_cast<size_t>(strip) * length_ + cell]; }

  // Adds a streak to one strip: a head at `head` cells (fractional, so it moves smoothly between
  // LEDs) with a tail `tail` cells long behind it, fading out. direction +1 = the tail lies
  // toward lower cells (the streak moves toward higher cells), -1 = the other way.
  void addStreak(uint16_t strip, float head, float tail, int direction, Rgb color, Rgb* out) const {
    if (strip >= strips_) return;
    tail = maxf(tail, 0.5f);
    const float back = head - direction * tail;
    const float lo = direction > 0 ? back : head - 1.0f;
    const float hi = direction > 0 ? head + 1.0f : back;
    int first = static_cast<int>(std::floor(lo));
    int last = static_cast<int>(std::ceil(hi));
    if (first < 0) first = 0;
    if (last > length_ - 1) last = length_ - 1;
    for (int c = first; c <= last; c++) {
      const float behind = (head - c) * direction;  // cells behind the head (negative = ahead)
      float w;
      if (behind < 0)
        w = 1.0f + behind;  // the head's leading edge, anti-aliased
      else
        w = 1.0f - behind / tail;
      if (w <= 0) continue;
      out[led(strip, static_cast<uint16_t>(c))] += color * (w * w);
    }
  }

 private:
  std::vector<uint32_t> order_;
  uint16_t strips_ = 0, length_ = 0;
  float pitchCm_ = 1, spacingCm_ = 1;
  bool alongY_ = false;
};

}  // namespace lc
