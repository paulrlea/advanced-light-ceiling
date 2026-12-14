#include "Catalog.h"

#include "Effects.h"

namespace lc {

namespace {

// FNV-1a, 32-bit: tiny, no dependencies, and identical on the Teensy and the PC.
constexpr uint32_t kFnvOffset = 2166136261u;
constexpr uint32_t kFnvPrime = 16777619u;

void hashBytes(uint32_t& h, const void* data, size_t length) {
  const uint8_t* bytes = static_cast<const uint8_t*>(data);
  for (size_t i = 0; i < length; i++) {
    h ^= bytes[i];
    h *= kFnvPrime;
  }
}

void hashText(uint32_t& h, const char* text) {
  if (!text) return;
  size_t length = 0;
  while (text[length]) length++;
  hashBytes(h, text, length);
  hashBytes(h, "\x1f", 1);  // separator, so "ab" + "c" differs from "a" + "bc"
}

void hashFloat(uint32_t& h, float value) {
  hashBytes(h, &value, sizeof(value));  // both targets are little-endian IEEE-754 float
}

}  // namespace

uint32_t catalogHash() {
  uint32_t h = kFnvOffset;
  const uint8_t count = effectCount();
  hashBytes(h, &count, sizeof(count));
  for (uint8_t e = 0; e < count; e++) {
    Effect* effect = effectAt(e);
    hashText(h, effect->name());
    // The pad B8 trigger and the signature palette change what the panel shows and sends.
    hashText(h, effect->triggerLabel() ? effect->triggerLabel() : "");
    const int8_t signature = effect->signaturePalette();
    hashBytes(h, &signature, sizeof(signature));
    for (uint8_t i = 0; i < effect->paramCount(); i++) {
      const Param& prm = effect->param(i);
      hashText(h, prm.name);
      hashFloat(h, prm.minValue);
      hashFloat(h, prm.maxValue);
      hashFloat(h, prm.defaultValue);
      hashFloat(h, prm.step);
    }
  }
  // Palettes are chosen by index (`set palette N`), so their order is part of the contract.
  const uint8_t palettes = paletteCount();
  hashBytes(h, &palettes, sizeof(palettes));
  // The custom palette's name changes at run time; its slot is what the panel relies on.
  for (uint8_t i = 0; i < palettes; i++) hashText(h, i == kPaletteCustom ? "Custom" : paletteName(i));
  return h;
}

}  // namespace lc
