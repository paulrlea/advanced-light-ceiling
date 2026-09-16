#include "BeatTiles.h"

namespace lc {

BeatTiles::BeatTiles()
    : Effect(params_, kCount),
      params_{
          makeParam("tiles_across", "Tiles across the strips", 1, 16, 5, 1),
          makeParam("tiles_along", "Tiles along the strips", 1, 16, 6, 1),
          makeParam("per_kick", "Tiles lit by each kick", 1, 8, 4, 1),
          makeParam("fade_s", "How long a lit tile takes to fade", 0.05f, 3, 0.7f),
          makeParam("onset_tiles", "Chance that other hits (snares, hats) light a dimmer tile", 0, 1, 0.5f),
          makeParam("color_step", "Colour change per kick (0 = every tile a random colour)", 0, 0.5f, 0.08f),
          makeParam("gaps", "1 = dark lines between tiles", 0, 1, 1, 1),
      } {
  for (Tile& t : tiles_) t = Tile{0, 0};
  for (int16_t& k : lastLit_) k = -1;
}

void BeatTiles::assignTiles(const Layout& layout) {
  const uint8_t across = static_cast<uint8_t>(p(kAcross));
  const uint8_t along = static_cast<uint8_t>(p(kAlong));
  const bool gaps = on(kGaps);
  tileOf_.assign(layout.size(), -1);
  const uint16_t strips = grid_.strips();
  const uint16_t length = grid_.length();
  for (uint16_t s = 0; s < strips; s++) {
    // Strips split as evenly as possible; a gap is the last LED of each tile along the strip.
    const uint16_t ta = static_cast<uint16_t>(static_cast<uint32_t>(s) * across / strips);
    for (uint16_t c = 0; c < length; c++) {
      const uint16_t tb = static_cast<uint16_t>(static_cast<uint32_t>(c) * along / length);
      const bool edge = gaps && along > 1 && c + 1 < length &&
                        static_cast<uint16_t>(static_cast<uint32_t>(c + 1) * along / length) != tb;
      if (edge) continue;
      tileOf_[grid_.led(s, c)] = static_cast<int16_t>(ta * 16 + tb);
    }
  }
  // Across the strips a whole strip is the only gap there is, so only give one up when each tile
  // has at least three strips.
  if (gaps && across > 1 && strips / across >= 3) {
    for (uint16_t s = 0; s + 1 < strips; s++) {
      const uint16_t ta = static_cast<uint16_t>(static_cast<uint32_t>(s) * across / strips);
      const uint16_t next = static_cast<uint16_t>(static_cast<uint32_t>(s + 1) * across / strips);
      if (next != ta)
        for (uint16_t c = 0; c < length; c++) tileOf_[grid_.led(s, c)] = -1;
    }
  }
  builtAcross_ = across;
  builtAlong_ = along;
  builtGaps_ = gaps;
}

void BeatTiles::begin(const Layout& layout) {
  grid_.build(layout);
  assignTiles(layout);
  rng_ = Rng(kSeed);
  for (Tile& t : tiles_) t = Tile{0, 0};
  for (int16_t& k : lastLit_) k = -1;
  color_ = 0;
}

void BeatTiles::light(int count, float level) {
  const uint8_t across = builtAcross_, along = builtAlong_;
  const int total = across * along;
  if (total <= 0) return;
  const float step = p(kColorStep);
  if (step > 0) color_ += step;
  int16_t lit[8];
  int litCount = 0;
  for (int n = 0; n < count && n < 8; n++) {
    int16_t tile = -1;
    for (int attempt = 0; attempt < 6; attempt++) {  // prefer tiles that weren't just lit
      const uint16_t a = static_cast<uint16_t>(rng_.below(across));
      const uint16_t b = static_cast<uint16_t>(rng_.below(along));
      tile = static_cast<int16_t>(a * 16 + b);
      bool recent = false;
      for (int16_t k : lastLit_) recent = recent || k == tile;
      for (int k = 0; k < litCount; k++) recent = recent || lit[k] == tile;
      if (!recent || total <= count) break;
    }
    Tile& t = tiles_[tile];
    t.level = maxf(t.level, level);
    t.color = step > 0 ? color_ + rng_.range(-0.04f, 0.04f) : rng_.next01();
    lit[litCount++] = tile;
  }
  for (int k = 0; k < 8; k++) lastLit_[k] = k < litCount ? lit[k] : -1;
}

void BeatTiles::render(const Layout& layout, const AudioFrame& audio, const AudioFeatures& features,
                       const RenderContext& ctx, Rgb* out) {
  (void)audio;
  if (static_cast<uint8_t>(p(kAcross)) != builtAcross_ || static_cast<uint8_t>(p(kAlong)) != builtAlong_ ||
      on(kGaps) != builtGaps_)
    assignTiles(layout);
  const Palette& pal = paletteOf(ctx);

  // Kick tiles light near full: bass level sits high on every dense mix, so scaling by it made tiles
  // dim without telling kicks apart. How hard the bass jumped does (calibration/).
  if (features.bassHit) light(static_cast<int>(p(kPerKick)), clamp01(0.8f + 1.2f * features.bassRise));
  else if (features.onset && rng_.next01() < p(kOnsetTiles)) light(1, 0.45f + 0.3f * features.onsetStrength);
  if (ctx.triggerPressed) light(1, 0.4f + 0.6f * ctx.triggerVelocity);

  const float decay = std::exp(-ctx.dtS / p(kFade));
  for (Tile& t : tiles_) t.level = t.level < 0.004f ? 0.0f : t.level * decay;

  for (size_t i = 0; i < layout.size(); i++) {
    const int16_t tile = tileOf_[i];
    if (tile < 0 || tiles_[tile].level <= 0) {
      out[i] = Rgb{0, 0, 0};
      continue;
    }
    const Tile& t = tiles_[tile];
    out[i] = pal.cycle(t.color) * (t.level * t.level);
  }
}

}  // namespace lc
