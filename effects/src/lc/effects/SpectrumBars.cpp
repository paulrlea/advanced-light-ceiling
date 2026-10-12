#include "SpectrumBars.h"

namespace lc {

SpectrumBars::SpectrumBars()
    : Effect(params_, kCount),
      params_{
          makeParam("bands_along_y", "0 = bands run left to right, 1 = front to back", 0, 1, 0, 1),
          makeParam("mirror", "1 = bass in the middle, L on one side and R on the other; 0 = L+R, bass at one edge",
                    0, 1, 1, 1),
          makeParam("color_offset", "Where in the palette the bass band's colour sits (0-1)", 0, 1, 0),
          makeParam("color_span", "How much of the palette the bands cover, bass to treble", 0, 1, 1),
          makeParam("saturation", "0 = white bars, 1 = fully coloured", 0, 1, 0.9f),
          makeParam("softness", "Width of the fade at the end of each bar", 0, 0.5f, 0.15f),
          makeParam("floor", "Dim glow on unlit LEDs so the layout stays visible", 0, 0.3f, 0.02f),
          makeParam("normalize", "Even out the bands: tame constant bass, lift constantly quiet treble", 0, 1, 0),
          makeParam("normalize_time_s", "Seconds of music the normalization averages over", 0.5f, 60, 4),
          makeParam("from_end", "1 = bars grow from one end of the strips; 0 = from the centre line", 0, 1, 0, 1),
          makeParam("reverse", "With from_end on: bars grow from the other end", 0, 1, 0, 1),
      } {}

void SpectrumBars::begin(const Layout& layout) {
  (void)layout;
  normalizer_.reset();
}

void SpectrumBars::render(const Layout& layout, const AudioFrame& audio, const AudioFeatures& features,
                          const RenderContext& ctx, Rgb* out) {
  (void)features;
  AudioFrame bands;
  normalizer_.apply(audio, bands, p(kNorm), p(kNormTime), ctx.dtS);

  const uint8_t nb = bands.numBands;
  const bool alongY = p(kAxis) >= 0.5f;
  const bool mirror = p(kMirror) >= 0.5f;
  const bool fromEnd = on(kFromEnd), reverse = on(kReverse);
  const float softness = maxf(p(kSoftness), 0.001f);
  const float floorLevel = p(kFloor);
  const Palette& pal = paletteOf(ctx);
  const Rgb white{1, 1, 1};

  for (size_t i = 0; i < layout.size(); i++) {
    if (nb == 0) {
      out[i] = {0, 0, 0};
      continue;
    }
    const LedInfo& led = layout[i];
    float u = alongY ? layout.normY(led.y) : layout.normX(led.x);  // band axis
    float w = alongY ? layout.normX(led.x) : layout.normY(led.y);  // bar growth axis

    float bandPos = mirror ? std::fabs(u - 0.5f) * 2.0f : u;
    int band = static_cast<int>(bandPos * nb);
    if (band >= nb) band = nb - 1;
    float level;
    if (mirror)
      level = (u < 0.5f ? bands.left : bands.right)[band];
    else
      level = 0.5f * (bands.left[band] + bands.right[band]);

    // How far up its bar this LED sits, 0 at the bar's base - 1 at full height.
    const float height = fromEnd ? (reverse ? 1.0f - w : w) : std::fabs(w - 0.5f) * 2.0f;
    float intensity = clamp01((level - height) / softness);
    float bandFrac = nb > 1 ? static_cast<float>(band) / (nb - 1) : 0.0f;
    const Rgb color = mixRgb(white, pal.cycle(p(kColorOffset) + p(kColorSpan) * bandFrac), p(kSaturation));
    out[i] = color * (floorLevel + (1.0f - floorLevel) * intensity);
  }
}

}  // namespace lc
