# Individual strip troubleshooting

In the simulator, enable **Drive the Teensy**, wait for it to connect, then use
**Strip troubleshooting** immediately below the Teensy controls:

1. Select **Strip 1–10**, counted **left to right** in the ceiling preview.
2. Choose **Red**, **Green**, **Blue** or **White** and a test brightness (default 10%, maximum 25%).
3. Click **Light selected strip**. All other ceiling strips go dark.
4. Change strip/color/brightness while testing, or click **Stop / normal effect**.

Each selection is one physical 2-metre strip (60 LEDs), not a two-strip output pair.
With the installed layout, Strip 1 is wiring strip 9 on pin 28; Strip 10 is wiring
strip 0 on pin 26. The selector follows `reverse_strips` in the simulator layout.
Serpentine direction does not affect a whole-strip solid-color test.

Without Drive the Teensy this is a local preview. Live testing requires firmware
advertising `striptest 1` and matching strip count, length, output count and ordering.
The simulator reports a mismatch rather than guessing an address range.

The test is a temporary output override. The normal effect keeps running behind it;
its parameters, palette, master brightness and saved EEPROM state are not replaced.
Stopping returns to that effect at its current time. Normal controls can still change
the underlying effect while testing. DMX fixtures retain their normal controls.

Closing the simulator or disabling Drive the Teensy sends an explicit stop. Firmware
also expires the test after **2 seconds without a refresh**, covering unplugged USB
or an application crash. The simulator refreshes it every 500 ms while testing.

The installed firmware corrects mixed color order at its final output: red and green
are swapped on all of physical strips 5 and 6, plus the first half of physical strip 4
from its data input (left-to-right numbering). This also applies during strip tests;
the simulator preview continues to show the intended logical color.

## Protocol and checks

`striptest STRIP R G B PERCENT` uses a zero-based **wiring-order** strip index,
RGB values 0–255 and brightness 1–25%. `striptest off` restores normal rendering.
The firmware's hello message advertises support and layout dimensions. A test is
never saved, and reboot starts with no diagnostic override.

Run `python sim/strip_test_check.py` for hardware-free UI, mask and routing checks.
