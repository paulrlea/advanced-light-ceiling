#include "Waterfall.h"

namespace lc {

Waterfall::Waterfall()
    : Effect(params_, kCount),
      params_{
          makeParam("scroll_cm_s", "How fast the history flows along the strips", 10, 400, 90),
          makeParam("contrast", "Higher = only the loudest moments show brightly", 0.5f, 4, 1.6f),
          makeParam("fade", "How much older history dims toward the far end", 0, 1, 0.5f),
          makeParam("normalize", "Even out the bands so treble shows as well as bass", 0, 1, 0.4f),
          makeParam("mirror", "1 = bass on the middle strips, L to one side and R to the other", 0, 1, 1, 1),
          makeParam("reverse", "1 = history flows the other way along the strips", 0, 1, 0, 1),
          makeParam("color_by_level", "1 = colour shows loudness; 0 = colour shows the band", 0, 1, 0, 1),
      } {}

void Waterfall::begin(const Layout& layout) {
  grid_.build(layout);
  normalizer_.reset();
  rows_.assign(static_cast<size_t>(grid_.length()) * grid_.strips(), 0.0f);
  markers_.assign(grid_.length(), 0.0f);
  live_.assign(grid_.strips(), 0.0f);
  liveMarker_ = 0;
  newest_ = 0;
  rowFrac_ = 0;
}

float Waterfall::row(uint16_t age, uint16_t strip) const {
  const uint16_t n = grid_.length();
  const uint16_t r = static_cast<uint16_t>((newest_ + n - age % n) % n);
  return rows_[static_cast<size_t>(r) * grid_.strips() + strip];
}

float Waterfall::marker(uint16_t age) const {
  const uint16_t n = grid_.length();
  return markers_[(newest_ + n - age % n) % n];
}

void Waterfall::render(const Layout& layout, const AudioFrame& audio, const AudioFeatures& features,
                       const RenderContext& ctx, Rgb* out) {
  (void)features;
  (void)layout;
  const uint16_t strips = grid_.strips();
  const uint16_t length = grid_.length();
  if (strips == 0 || length < 2) return;
  const Palette& pal = paletteOf(ctx);

  AudioFrame bands;
  normalizer_.apply(audio, bands, p(kNormalize), 6.0f, ctx.dtS);
  const uint8_t nb = bands.numBands;
  const bool mirror = on(kMirror);

  // Gather the loudest moment of each strip's band range into the row being built, so short hits
  // still show when rows are slower than audio frames.
  for (uint16_t s = 0; s < strips && nb > 0; s++) {
    float u;  // 0 = bass, 1 = treble
    bool left = true;
    if (mirror) {
      const float centre = (strips - 1) * 0.5f;
      u = strips > 1 ? std::fabs(s - centre) / maxf(centre, 0.5f) : 0.0f;
      left = s < centre;
      if (strips % 2 == 1 && s == static_cast<uint16_t>(centre)) u = 0;
    } else {
      u = strips > 1 ? static_cast<float>(s) / (strips - 1) : 0.0f;
    }
    // Map to a range of bands (log-spaced already), so every band lands on some strip.
    const int slots = mirror ? (strips + 1) / 2 : strips;
    int first = static_cast<int>(u * (slots - 1) + 0.5f) * nb / slots;
    int last = (static_cast<int>(u * (slots - 1) + 0.5f) + 1) * nb / slots;
    if (last <= first) last = first + 1;
    if (last > nb) last = nb;
    float level = 0;
    for (int b = first; b < last; b++) {
      const float v = mirror ? (left ? bands.left[b] : bands.right[b]) : 0.5f * (bands.left[b] + bands.right[b]);
      level = maxf(level, v);
    }
    live_[s] = maxf(live_[s], level);
  }
  if (ctx.triggerPressed) liveMarker_ = maxf(liveMarker_, 0.4f + 0.6f * ctx.triggerVelocity);
  if (ctx.triggerHeld) liveMarker_ = maxf(liveMarker_, 0.5f * ctx.triggerVelocity);

  // Scroll: one row per LED of movement.
  rowFrac_ += p(kScroll) / grid_.pitchCm() * ctx.dtS;
  int pushed = 0;
  while (rowFrac_ >= 1.0f && pushed++ < length) {
    rowFrac_ -= 1.0f;
    newest_ = static_cast<uint16_t>((newest_ + 1) % length);
    for (uint16_t s = 0; s < strips; s++) {
      // Stored after the contrast curve, so render() needs no pow() per LED.
      rows_[static_cast<size_t>(newest_) * strips + s] = std::pow(clamp01(live_[s]), p(kContrast));
      live_[s] = 0;
    }
    markers_[newest_] = liveMarker_;
    liveMarker_ = 0;
  }
  if (rowFrac_ >= 1.0f) rowFrac_ = 0;

  const float fade = p(kFade);
  const bool reverse = on(kReverse);
  const bool byLevel = on(kColorByLevel);
  const Rgb white{1, 1, 1};
  for (uint16_t s = 0; s < strips; s++) {
    float u = 0;
    if (!byLevel) {
      if (mirror) {
        const float centre = (strips - 1) * 0.5f;
        u = strips > 1 ? std::fabs(s - centre) / maxf(centre, 0.5f) : 0.0f;
      } else {
        u = strips > 1 ? static_cast<float>(s) / (strips - 1) : 0.0f;
      }
    }
    const float live = std::pow(clamp01(live_[s]), p(kContrast));
    for (uint16_t c = 0; c < length; c++) {
      // Rows move smoothly: cell c shows the history between two rows.
      const float pos = static_cast<float>(c) - rowFrac_;
      float level, mark;
      if (pos < 0) {
        const float w = pos + 1.0f;  // partly the live row sliding in
        level = row(0, s) * w + live * (1.0f - w);
        mark = marker(0) * w + liveMarker_ * (1.0f - w);
      } else {
        const uint16_t a = static_cast<uint16_t>(pos);
        const float w = pos - a;
        const uint16_t b = a + 1 < length ? a + 1 : a;
        level = row(a, s) * (1.0f - w) + row(b, s) * w;
        mark = marker(a) * (1.0f - w) + marker(b) * w;
      }
      const float age = static_cast<float>(c) / (length - 1);
      const float v = level * (1.0f - fade * age);
      Rgb color = pal.sample(byLevel ? v : u) * v;
      if (mark > 0) color = mixRgb(color, white, clamp01(mark));
      out[grid_.led(s, reverse ? static_cast<uint16_t>(length - 1 - c) : c)] = color;
    }
  }
}

}  // namespace lc
