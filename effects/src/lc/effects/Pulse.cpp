#include "Pulse.h"

namespace lc {

Pulse::Pulse()
    : Effect(params_, kCount),
      params_{
          // name (snake_case, units last), plain-language description, min, max, default[, step]
          makeParam("base", "Brightness that follows overall loudness", 0, 1, 0.5f),
          makeParam("flash", "Extra brightness added on each hit", 0, 1, 0.5f),
          makeParam("flash_decay_s", "How quickly a flash fades", 0.02f, 2, 0.25f),
          makeParam("position", "Where in the palette the colour sits (0-1)", 0, 1, 0.2f),
          makeParam("color_swing", "How far the colour moves along the palette when treble outweighs bass", 0,
                    0.5f, 0.25f),
          makeParam("edge_fade", "0 = even across the ceiling, 1 = dark at the edges", 0, 1, 0.4f),
      } {}

void Pulse::begin(const Layout& layout) {
  // Precompute anything that depends only on LED positions.
  const float cx = layout.minX() + 0.5f * layout.width();
  const float cy = layout.minY() + 0.5f * layout.height();
  float farthest = 0;
  edgeDistance_.resize(layout.size());
  for (size_t i = 0; i < layout.size(); i++) {
    float dx = layout[i].x - cx, dy = layout[i].y - cy;
    edgeDistance_[i] = std::sqrt(dx * dx + dy * dy);
    farthest = maxf(farthest, edgeDistance_[i]);
  }
  for (float& d : edgeDistance_) d = farthest > 0 ? d / farthest : 0;
  flash_ = 0;
}

void Pulse::render(const Layout& layout, const AudioFrame& audio, const AudioFeatures& features,
                   const RenderContext& ctx, Rgb* out) {
  (void)audio;  // this effect only needs the summary features

  // State that evolves over time must use ctx.dtS, never assume a frame rate:
  // the Teensy runs ~86 frames/s, the simulator whatever the PC manages.
  flash_ *= std::exp(-ctx.dtS / p(kFlashDecay));
  if (features.onset) flash_ = maxf(flash_, features.onsetStrength);
  // The manual trigger: one frame with triggerPressed per press of the pad.
  if (ctx.triggerPressed) flash_ = maxf(flash_, ctx.triggerVelocity / maxf(p(kFlash), 0.2f));

  // LEDs are linear in light and eyes are not: squaring makes the loudness response
  // look proportional instead of washed out at low levels.
  const float loud = features.level * features.level;
  const float brightness = clamp01(p(kBase) * loud * 2.0f + p(kFlash) * flash_);
  // Colours come from the palette (paletteOf), so the panel's colour keys recolour the effect.
  const float position = p(kPosition) + p(kSwing) * clampf(features.treble - features.bass + 0.5f, 0, 1);
  const Rgb color = paletteOf(ctx).cycle(position);

  const float fade = p(kEdgeFade);
  for (size_t i = 0; i < layout.size(); i++) {
    const float edge = 1.0f - fade * edgeDistance_[i] * edgeDistance_[i];
    out[i] = color * (brightness * edge);
  }
}

}  // namespace lc
