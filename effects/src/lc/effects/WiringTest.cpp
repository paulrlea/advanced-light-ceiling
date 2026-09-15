#include "WiringTest.h"

namespace lc {

WiringTest::WiringTest()
    : Effect(params_, kCount),
      params_{
          makeParam("speed_leds_s", "How many LEDs per second the comet moves", 5, 600, 60),
          makeParam("tail_leds", "Comet length in LEDs", 1, 150, 20, 1),
          makeParam("show_ends", "1 = mark each strip's first LED green and last LED red", 0, 1, 1, 1),
      } {}

void WiringTest::render(const Layout& layout, const AudioFrame& audio, const AudioFeatures& features,
                        const RenderContext& ctx, Rgb* out) {
  (void)audio;
  (void)features;
  const size_t n = layout.size();
  if (n == 0) return;
  const float tail = p(kTail);
  const float head = static_cast<float>(std::fmod(ctx.timeS * p(kSpeed), static_cast<double>(n)));
  const uint8_t outputs = layout.grid().outputs;
  const bool showEnds = p(kShowEnds) >= 0.5f;
  const uint16_t lastInStrip = static_cast<uint16_t>(layout.grid().ledsPerStrip - 1);

  for (size_t i = 0; i < n; i++) {
    const LedInfo& led = layout[i];
    float dist = head - static_cast<float>(i);
    if (dist < 0) dist += static_cast<float>(n);
    float intensity = dist < tail ? 1.0f - dist / tail : 0.0f;
    out[i] = hsv(static_cast<float>(led.output) / outputs, 0.9f, intensity);
    if (showEnds && led.indexInStrip == 0) out[i] += Rgb{0, 0.3f, 0};
    if (showEnds && led.indexInStrip == lastInStrip) out[i] += Rgb{0.3f, 0, 0};
  }
}

}  // namespace lc
