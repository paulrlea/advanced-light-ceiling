#include "Palette.h"

namespace lc {

namespace {

struct Stops {
  const char* name;
  uint8_t count;
  uint32_t rgb[6];  // sRGB 0xRRGGBB, as a colour picker shows it
};

// Multi-colour palettes, in PaletteId order after Rainbow (which is built from hues).
const Stops kMulti[] = {
    {"Rainbow", 0, {}},
    {"Sunset", 4, {0x2A0845, 0xC2185B, 0xFF5E3A, 0xFFB347}},
    {"Ocean", 4, {0x001F54, 0x0353A4, 0x00A6C0, 0x7FFFD4}},
    {"Aurora", 4, {0x00FF87, 0x00B3A4, 0x3A0CA3, 0xB517FF}},
    {"Fire", 5, {0x5A0000, 0xFF2000, 0xFF8C00, 0xFFD23F, 0xFFF4C0}},
    {"Lava", 4, {0x4A0010, 0xD00000, 0xFF6A00, 0xE0007A}},
    {"Neon", 4, {0xFF00C8, 0x7A00FF, 0x00E5FF, 0x39FF14}},
    {"Ice", 4, {0x0B1E6E, 0x1E6FFF, 0x7FDBFF, 0xE8FBFF}},
    {"Candy", 4, {0xFF6FB5, 0xC58BFF, 0x7FE7FF, 0x9DFFB0}},
    {"Club", 4, {0x6A00FF, 0x0033FF, 0xFF0040, 0xFF00AA}},
};

// Colour families: hue in degrees, run deep -> full -> pale. Warm white has its own stops.
struct Family {
  const char* name;
  float hueDeg;
};
const Family kFamilies[] = {
    {"Red", 0},     {"Orange", 22}, {"Amber", 38},  {"Yellow", 55},  {"Lime", 85},
    {"Green", 120}, {"Mint", 155},  {"Cyan", 185},  {"Sky", 205},    {"Blue", 232},
    {"Indigo", 255}, {"Violet", 275}, {"Magenta", 300}, {"Pink", 330},
};
const Stops kWarmWhite = {"Warm white", 3, {0x5C2E00, 0xFFB870, 0xFFF1DC}};

// The run-time palette (kPaletteCustom), Christmas until the panel sends another.
char customName[24] = "Christmas";
Stops custom = {customName, 4, {0xC8102E, 0x0B6623, 0xFFC93C, 0xFFF1DC}};

float srgbToLinear(uint8_t v) { return std::pow(v / 255.0f, 2.2f); }

Rgb fromHex(uint32_t rgb) {
  return {srgbToLinear(static_cast<uint8_t>(rgb >> 16)), srgbToLinear(static_cast<uint8_t>(rgb >> 8)),
          srgbToLinear(static_cast<uint8_t>(rgb))};
}

Rgb mix(Rgb a, Rgb b, float t) { return mixRgb(a, b, t); }

// Spreads `count` colours evenly over the 16 steps (end to end).
void fill(Palette& p, const Rgb* stops, uint8_t count) {
  for (uint8_t k = 0; k < kPaletteSize; k++) {
    const float pos = static_cast<float>(k) / (kPaletteSize - 1) * (count - 1);
    uint8_t j = static_cast<uint8_t>(pos);
    if (j >= count - 1) j = count - 2;
    p.colors[k] = mix(stops[j], stops[j + 1], pos - j);
  }
}

void fillStops(Palette& p, const Stops& s) {
  Rgb stops[6];
  for (uint8_t j = 0; j < s.count; j++) stops[j] = fromHex(s.rgb[j]);
  fill(p, stops, s.count);
}

Palette table[kPaletteCount];
bool built = false;

void build() {
  // Rainbow: evenly spaced hues around the wheel, so it loops.
  for (uint8_t k = 0; k < kPaletteSize; k++) table[kPaletteRainbow].colors[k] = hsv(static_cast<float>(k) / kPaletteSize, 1, 1);
  table[kPaletteRainbow].loops = true;
  for (uint8_t i = 1; i < kMultiPaletteCount; i++) fillStops(table[i], kMulti[i]);
  for (uint8_t f = 0; f < sizeof(kFamilies) / sizeof(kFamilies[0]); f++) {
    const float hue = kFamilies[f].hueDeg / 360.0f;
    const Rgb stops[3] = {hsv(hue, 1, 0.12f), hsv(hue, 1, 1), hsv(hue, 0.4f, 1)};
    fill(table[kMultiPaletteCount + f], stops, 3);
  }
  fillStops(table[kPaletteWarmWhite], kWarmWhite);
  fillStops(table[kPaletteCustom], custom);
  built = true;
}

}  // namespace

Rgb Palette::sample(float u) const {
  const float pos = clamp01(u) * (kPaletteSize - 1);
  uint8_t k = static_cast<uint8_t>(pos);
  if (k >= kPaletteSize - 1) return colors[kPaletteSize - 1];
  return mix(colors[k], colors[k + 1], pos - k);
}

Rgb Palette::cycle(float u) const {
  if (loops) {
    const float pos = (u - std::floor(u)) * kPaletteSize;
    uint8_t k = static_cast<uint8_t>(pos);
    if (k >= kPaletteSize) k = kPaletteSize - 1;
    return mix(colors[k], colors[(k + 1) % kPaletteSize], pos - k);
  }
  const float w = u * 0.5f - std::floor(u * 0.5f);  // 0-1 every 2 units
  return sample(w < 0.5f ? 2.0f * w : 2.0f - 2.0f * w);
}

uint8_t paletteCount() { return kPaletteCount; }

const char* paletteName(uint8_t index) {
  if (index < kMultiPaletteCount) return kMulti[index].name;
  if (index < kPaletteWarmWhite) return kFamilies[index - kMultiPaletteCount].name;
  if (index == kPaletteWarmWhite) return kWarmWhite.name;
  if (index == kPaletteCustom) return customName;
  return "";
}

const Palette& paletteAt(uint8_t index) {
  if (!built) build();
  return table[index < kPaletteCount ? index : 0];
}

bool setCustomPalette(const char* name, const uint32_t* rgb, uint8_t count) {
  if (count < 2 || count > kMaxCustomStops) return false;
  for (uint8_t j = 0; j < count; j++)
    if (rgb[j] > 0xFFFFFF) return false;
  if (!built) build();
  uint8_t n = 0;
  for (; name && name[n] && n < sizeof(customName) - 1; n++) customName[n] = name[n];
  customName[n] = 0;
  custom.count = count;
  for (uint8_t j = 0; j < count; j++) custom.rgb[j] = rgb[j];
  fillStops(table[kPaletteCustom], custom);
  return true;
}

void blendPalettes(const Palette& a, const Palette& b, float t, Palette& out) {
  t = clamp01(t);
  for (uint8_t k = 0; k < kPaletteSize; k++) out.colors[k] = mix(a.colors[k], b.colors[k], t);
  out.loops = t < 0.5f ? a.loops : b.loops;
}

}  // namespace lc
