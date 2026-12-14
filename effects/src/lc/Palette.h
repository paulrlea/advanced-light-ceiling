#pragma once

#include "Types.h"

namespace lc {

// Colour palettes: 16-step gradients in linear light that effects sample instead of choosing
// hues themselves. lc::Show hands the active one to effects as ctx.palette, so one key press on
// the control panel recolours whatever is running.
//
// The first kMultiPaletteCount are multi-colour palettes (the MPK's black keys); the rest are
// single colour families running deep -> full -> pale (the white keys).
constexpr uint8_t kPaletteSize = 16;

struct Palette {
  Rgb colors[kPaletteSize];
  bool loops = false;  // the last colour leads back into the first (Rainbow)

  // u = 0-1 from one end of the gradient to the other (clamped).
  Rgb sample(float u) const;
  // For colours that scroll forever: any u, never a seam. Looping palettes wrap around;
  // the others run 0 -> 1 -> 0 every 2 units of u.
  Rgb cycle(float u) const;
};

enum PaletteId : uint8_t {
  // Multi-colour (black keys, low to high)
  kPaletteRainbow = 0,
  kPaletteSunset,
  kPaletteOcean,
  kPaletteAurora,
  kPaletteFire,
  kPaletteLava,
  kPaletteNeon,
  kPaletteIce,
  kPaletteCandy,
  kPaletteClub,
  // Colour families (white keys, low to high)
  kPaletteRed,
  kPaletteOrange,
  kPaletteAmber,
  kPaletteYellow,
  kPaletteLime,
  kPaletteGreen,
  kPaletteMint,
  kPaletteCyan,
  kPaletteSky,
  kPaletteBlue,
  kPaletteIndigo,
  kPaletteViolet,
  kPaletteMagenta,
  kPalettePink,
  kPaletteWarmWhite,
  // Set at run time (`custompalette` over USB), so new colour schemes need no firmware.
  // Starts as Christmas.
  kPaletteCustom,
  kPaletteCount
};

constexpr uint8_t kMultiPaletteCount = kPaletteRed;  // Rainbow .. Club
constexpr int8_t kNoPalette = -1;

uint8_t paletteCount();
const char* paletteName(uint8_t index);
// Out-of-range indices return palette 0.
const Palette& paletteAt(uint8_t index);
inline bool paletteIsFamily(uint8_t index) {
  return index >= kMultiPaletteCount && index != kPaletteCustom;
}

// The run-time palette: a name (up to 23 characters) and 2-6 sRGB 0xRRGGBB stops, spread end to
// end like the built-in ones. Returns false (and changes nothing) if the stops are out of range.
constexpr uint8_t kMaxCustomStops = 6;
bool setCustomPalette(const char* name, const uint32_t* rgb, uint8_t count);

// out = a blended t of the way from a to b (t 0-1). out may alias a or b.
void blendPalettes(const Palette& a, const Palette& b, float t, Palette& out);

// The palette an effect should use: ctx.palette, or Rainbow outside lc::Show.
inline const Palette& paletteOf(const RenderContext& ctx) {
  return ctx.palette ? *ctx.palette : paletteAt(kPaletteRainbow);
}

}  // namespace lc
