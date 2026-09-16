#pragma once

#include "Types.h"

namespace lc {

// A fingerprint of what this build can be told to do: every effect's name, and every
// parameter's name, range, default and step. Values are deliberately excluded - it
// identifies the *shape* of the controls, not their current settings.
//
// The control panel keeps its own catalog of the same information (Control/effect_catalog.json)
// so it can draw pads and knobs before it has talked to anything. If that catalog and the
// running firmware disagree - effects added, renamed or reordered since the panel's copy was
// generated - pads and knobs silently point at the wrong things. Comparing this hash turns that
// into a visible warning.
uint32_t catalogHash();

}  // namespace lc
