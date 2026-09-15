#include "Effect.h"

#include <cstring>

namespace lc {

int Effect::findParam(const char* name) const {
  for (uint8_t i = 0; i < paramCount_; i++)
    if (std::strcmp(params_[i].name, name) == 0) return i;
  return -1;
}

void Effect::setParam(uint8_t i, float value) {
  if (i >= paramCount_) return;
  Param& prm = params_[i];
  value = clampf(value, prm.minValue, prm.maxValue);
  if (prm.step > 0) value = prm.minValue + std::round((value - prm.minValue) / prm.step) * prm.step;
  prm.value = clampf(value, prm.minValue, prm.maxValue);
}

void Effect::resetParams() {
  for (uint8_t i = 0; i < paramCount_; i++) params_[i].value = params_[i].defaultValue;
}

}  // namespace lc
