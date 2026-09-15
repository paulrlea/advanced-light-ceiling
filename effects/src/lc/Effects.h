#pragma once

#include "Effect.h"

namespace lc {

// Registry of built-in effects. To add one: create lc/effects/YourEffect.{h,cpp}
// and add an instance to the list in Effects.cpp.
uint8_t effectCount();
Effect* effectAt(uint8_t index);

}  // namespace lc
