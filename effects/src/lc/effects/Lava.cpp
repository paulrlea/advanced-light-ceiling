#include "Lava.h"

#include "../StripGrid.h"

namespace lc {

Lava::Lava()
    : Effect(params_, kCount),
      params_{
          makeParam("blobs", "How many blobs are in the lamp", 2, 10, 5, 1),
          makeParam("size_cm", "Size of each blob", 15, 150, 45),
          makeParam("speed", "How fast the blobs drift", 0.01f, 1, 0.1f),
          makeParam("glow", "Brightness of the background between blobs", 0, 0.5f, 0.1f),
          makeParam("bass_swell", "How much the bass makes the blobs swell", 0, 1, 0.3f),
          makeParam("edge", "0 = crisp blob edges, 1 = very soft", 0.05f, 1, 0.35f),
      } {
  Rng rng(0x1A7A0001u);
  for (Blob& b : blobs_) {
    b.fx = rng.range(0.13f, 0.37f);
    b.fy = rng.range(0.11f, 0.31f);
    b.px = rng.range(0, 2 * kPi);
    b.py = rng.range(0, 2 * kPi);
    b.size = rng.range(0.7f, 1.25f);
  }
}

void Lava::begin(const Layout& layout) {
  x_.resize(layout.size());
  y_.resize(layout.size());
  for (size_t i = 0; i < layout.size(); i++) {
    x_[i] = layout[i].x - layout.minX();
    y_[i] = layout[i].y - layout.minY();
  }
  w_ = maxf(layout.width(), 1.0f);
  h_ = maxf(layout.height(), 1.0f);
  heat_ = 0;
  swell_ = 0;
  lampTime_ = 0;
}

void Lava::render(const Layout& layout, const AudioFrame& audio, const AudioFeatures& features,
                  const RenderContext& ctx, Rgb* out) {
  (void)audio;
  const Palette& pal = paletteOf(ctx);

  heat_ += ((ctx.triggerHeld ? 0.4f + 0.6f * ctx.triggerVelocity : 0.0f) - heat_) *
           (1.0f - std::exp(-ctx.dtS / (ctx.triggerHeld ? 0.4f : 1.5f)));
  const float swellTau = features.bass > swell_ ? 0.06f : 0.5f;
  swell_ += (features.bass - swell_) * (1.0f - std::exp(-ctx.dtS / swellTau));

  lampTime_ += p(kSpeed) * (1.0f + 2.5f * heat_) * ctx.dtS;
  if (lampTime_ > 10000.0) lampTime_ -= 10000.0;
  const float t = static_cast<float>(lampTime_) * 2.0f * kPi;

  const int count = static_cast<int>(p(kBlobs));
  const float radius = p(kSize) * (1.0f + 0.35f * p(kBassSwell) * swell_ + 0.3f * heat_);
  for (int k = 0; k < count; k++) {
    const Blob& b = blobs_[k];
    // Wander over the whole lamp, edge to edge.
    bx_[k] = (0.5f + 0.5f * std::sin(t * b.fx + b.px)) * w_;
    by_[k] = (0.5f + 0.5f * std::sin(t * b.fy + b.py)) * h_;
    const float r = radius * b.size;
    r2_[k] = r * r;
  }

  const float edge = p(kEdge);
  const float glow = p(kGlow);
  for (size_t i = 0; i < layout.size(); i++) {
    // Metaball field: each blob adds r^2 / d^2, so nearby blobs merge smoothly.
    float field = 0;
    for (int k = 0; k < count; k++) {
      const float dx = x_[i] - bx_[k], dy = y_[i] - by_[k];
      field += r2_[k] / (dx * dx + dy * dy + 1.0f);
    }
    // Inside a blob (field > 1) is lit; the edge softness sets how wide the transition is.
    const float inside = clamp01((field - 1.0f + edge) / (2.0f * edge));
    const float body = inside * inside * (3.0f - 2.0f * inside);
    const float core = clamp01((field - 1.0f) * 0.25f);  // hotter colour deep inside big merges
    const Rgb blob = pal.sample(0.35f + 0.65f * core);
    const Rgb back = pal.sample(0.0f) * glow;
    out[i] = mixRgb(back, blob, body);
  }
}

}  // namespace lc
