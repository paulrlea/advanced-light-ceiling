# Strip assembly, wiring and wire sizing

How the default ceiling goes up: 10 × 2 m WS2815 strips (30 LEDs/m) in aluminium channel, hung
from four runs of 1/2" EMT conduit, 30.5 cm apart. Start with [BUILD_GUIDE.md](../BUILD_GUIDE.md)
for the parts list and the order of work. The printed parts are described in
[clips/README.md](clips/README.md).

**Directions used here:** strips run **south → north**. South is the end where data enters
(the "bottom" in the README and in the simulator's picture). Conduits run east–west across the
strips. Strip positions are numbered **1–10 left to right as you look up at the ceiling**, as in
the README's output table.

## Layout

```
                 north: strip tops (2.00 m)
   1   2   3   4   5   6   7   8   9  10        position, left → right looking up
   |   |   |   |   |   |   |   |   |   |
 ==+===+===+===+===+===+===+===+===+===+==  1.75 m   conduit 4
   |   |   |   |   |   |   |   |   |   |
 ==+===+===+===+===+===+===+===+===+===+==  1.25 m   conduit 3
   |   |   |   |   |   |   |   |   |   |    1.00 m   channel joint (printed connector)
 ==+===+===+===+===+===+===+===+===+===+==  0.75 m   conduit 2
   |   |   |   |   |   |   |   |   |   |
 ==+===+===+===+===+===+===+===+===+===+==  0.25 m   conduit 1  ← wire bundle
   |   |   |   |   |   |   |   |   |   |
                 south: strip starts, data in (0.00 m)
 <-------------- 9 × 30.5 cm = 274.5 cm -------------->
```

| Item | Value | Notes |
|---|---|---|
| Strips | 10 × 2.00 m, 60 LEDs each | 600 LEDs |
| Strip spacing | 30.5 cm centre to centre | Array 274.5 cm wide, centred in a 366 cm (12 ft) room |
| Strip length in the room | 200 cm, centred | 83 cm from each wall in a 366 cm room |
| Conduits | 4, at 0.25 / 0.75 / 1.25 / 1.75 m from the south end | 50 cm apart; each 1 m channel piece sits on two of them |
| Conduit length | one 10 ft (305 cm) stick each | About 13 cm past the outer strips on each side. Trim if you like |
| Channel face below the ceiling | ≈ 4.6 cm with the conduit strapped flush | Conduit centre 9 mm down, then 29.6 mm to the channel back (clips README), then 7 mm of channel |

The simulator and firmware assume exactly this geometry (`sim/layouts/default.json`,
`ceilingGrid()` in `Visualizer.ino`). If you change the spacing or count, change both; see
[Other sizes](../BUILD_GUIDE.md#other-sizes).

## Hanging the conduit

How the EMT is held up is your choice: whatever suits the ceiling. The default is **1/2" EMT
straps** (one-hole or two-hole) screwed into joists or anchors. **Drop-ceiling grid clips** and
**suspension line** (kite line) have also been used.

- **Support spacing:** a strap at least every ~1 m along each conduit, plus one within ~15 cm of
  each end.
- **Level and parallel:** the four conduits must be parallel and 50 cm apart, or the channels
  won't seat squarely in the clips. Snap chalk lines for the conduits and mark the 10 strip
  centrelines across them before drilling anything.
- **Suspended conduit:** if it hangs on line, keep the drop identical on all four, or the strips
  will tilt along their length.

## Printed parts per channel

Each 2 m strip lives in **two 1 m channel pieces** butted together:

```
south 0 m            0.5 m              1.0 m              1.5 m            2.0 m north
  |================ channel 1 ===========|=========== channel 2 ===============|
  |-- ½ diffuser --|-------------- 1 m diffuser --------------|-- ½ diffuser --|
         ↑ conduit 1 (0.25)    ↑ conduit 2 (0.75)  ↑ connector   ↑ conduit 3 (1.25)  ↑ conduit 4 (1.75)
```

- **Connector:** one per strip, centred on the channel joint at 1.0 m (V notches mark the middle).
- **EMT clip + spacer:** one pair at each conduit crossing, so four per strip. Screw each EMT clip
  onto its spacer first (#8 × 1/2" pan head, up through the spacer's counterbore), then snap the
  clip onto the conduit, then snap the channel into the spacer's claw.
- **Staggered diffuser:** cut half of the diffusers in two (10 × 1 m → 20 × 0.5 m) and lay each
  strip's diffuser as **½ + 1 + ½**. The diffuser joints then fall at 0.5 m and 1.5 m, away from
  the channel joint at 1.0 m, so no seam in the diffuser sits on the channel seam. It uses no
  extra diffuser: 20 m of channel still takes 20 m of diffuser.
- **Cable organizers:** on the backs of the channels wherever wires run along a strip (see the two
  wiring options below), about one every 20–30 cm.

## Preparing the strips

- **Cutting:** WS2815 at 30/m can be cut between any two LEDs, on the marked pads. A 2 m strip is
  60 LEDs.
- **From 5 m reels:** each reel gives two 2 m strips plus a 1 m offcut. Ten strips take five
  reels, or four reels plus two strips each spliced from two 1 m offcuts. Put a splice at 1.0 m,
  where the channel joint is anyway, and solder all four pads across the joint.
- **Direction:** the arrows on the strip point away from the data input. With Option B the 1st
  strip of each pair points **north** and the 2nd **south**. With Option A every strip points
  **north**.
- **The four pads:** WS2815 has +12 V, GND, DI (data) and BI (backup data). Pigtail wire colours
  differ between sellers, so read the pad labels, not the wire colours.
  - **BI on the first strip of each output:** tie it to GND. The controller sends DATA and GND only.
  - **Strip-to-strip jumpers:** carry both DO → DI and BO → BI, so one dead LED doesn't blank the
    rest of the chain.
- **Into the channel:** peel the backing and stick the strip into the two channel pieces as one
  piece, LEDs centred, running straight over the joint. Seat the connector over the joint first,
  so the two pieces stay aligned while the strip goes in. Bring the pigtails out of the channel
  ends.
- **Bench test before hanging:** run each strip on the controller with `LED_Test` (mode 1 comet,
  mode 2 markers). A bad LED is far easier to deal with on a table.

## Wiring

**Which strip is which:** each of the five controller outputs drives one pair of neighbouring
strips. The 1st strip of each pair is the right-hand one as you look up, the 2nd is the left-hand
one:

| Position (left → right) | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | 10 |
|---|---|---|---|---|---|---|---|---|---|---|
| Teensy pin | 28 | 28 | 24 | 24 | 25 | 25 | 27 | 27 | 26 | 26 |
| Strip on that output | 2nd | 1st | 2nd | 1st | 2nd | 1st | 2nd | 1st | 2nd | 1st |

That's the firmware's `LED_PINS = {26, 27, 25, 24, 28}` (outputs right to left). If you wire the
pins differently, change the list rather than rewiring, and confirm with the Wiring test effect
(see [First light](../BUILD_GUIDE.md#first-light)).

**The bundle:** the controller and the 12 V supply sit off one end of **conduit 1** (0.25 m). All
feeds (12 V, GND and data) run along that conduit, zip-tied every ~30 cm. At each strip a feed
leaves the bundle and runs about 30 cm (1 ft) south along the back of the channel, in an
organizer, to the strip's input end.

### Option B: one feed per pair (recommended)

The 1st strip runs south → north, a short jumper crosses at the north end, and the 2nd strip runs
north → south. One cable per pair carries 12 V, GND and data.

```
        1st strip (A)               2nd strip (B)
north   ●───┐                   ┌───●       short jumper: 12 V, GND, DO→DI, BO→BI
  c4 ═══╪═══╧═══════════════════╧═══╪═══    (about 0.8 m via conduit 4)
        │ ▲                         │ ▼
        │ │                         │
  c1 ═══╪═╪═ bundle ════════════════╪═══
south   ● data + 12 V in            ● end of chain
```

- **Feeds:** 5 cables, each 12 V + GND + DATA, to the south end of each pair's 1st strip.
- **Jumper:** at the north end, along the 1st strip's back to conduit 4, across, and back up the
  2nd strip: 0.25 + 0.30 + 0.25 m, so cut it at about 1 m. It carries the 2nd strip's whole
  current (1.5 A) as well as data.
- **Firmware:** set `g.serpentine = true;` in `ceilingGrid()` (`Visualizer/Visualizer.ino`) and
  `"serpentine": true` in `sim/layouts/default.json`. The effects library already reverses every
  odd strip when it's set, which is exactly this pairing. Nothing else changes. (The firmware
  ships with `false` because the first ceiling is wired as Option A.)
- **Organizers:** the feed's 30 cm at the south end and the jumper runs at the north ends: about
  3 per pair, 15 in all.
- **Why one feed is enough:** a pair is a lighter load than a strip reel that's routinely powered
  from one end. Strip voltage drop goes with current × distance, added up along the strip:

  | | Current in | Current × distance |
  |---|---:|---:|
  | 5 m reel, 30 LEDs/m, fed from one end | 3.75 A | 9.4 A·m |
  | 5 m reel, 60 LEDs/m, fed from one end | 7.5 A | 18.8 A·m |
  | **One pair here** (4 m at 30/m, plus the jumper) | 3.0 A | 6.0 A·m |

  Sellers describe a 5 m WS2815 reel as fine powered from one end. The reports of needing power at
  both ends come from 60/m strips. **Not yet built on a ceiling:** the
  [bench test](#bench-test-for-option-b) is a quick check worth doing first.

### Option A: one feed per strip (the first ceiling)

The first ceiling is wired this way. Every strip runs south → north with its own power feed. It
needs twice the feeds and a long return jumper, but has the least voltage drop.

```
        1st strip (A)               2nd strip (B)
north   ●─────┐  DO/BO out            ●
        │     │  jumper runs back     │
  c4 ═══╪═════╧══ crosses on c4 ══════╪═══   jumper: data + BO→BI + GND
        │                       │     │
        │                       └───► │      ... then south along B's back
  c1 ═══╪═══ bundle ════════════╤═════╪═══
south   ● data + 12 V in        └───► ● data (from jumper) + 12 V (own feed) in
```

- **Feeds:** 10 power feeds (12 V + GND), one to the south end of every strip. Five data feeds
  (DATA + GND) go to the 1st strip of each pair.
- **Return jumper:** from the north end of the 1st strip it runs south along that strip's back to
  conduit 4, crosses to the 2nd strip along the conduit, then runs south along the 2nd strip's back
  to its input end. That's about 0.25 + 0.30 + 1.75 m, so cut it at 2.5 m. It carries DO → DI,
  BO → BI and GND, not power.
- **Firmware:** `serpentine = false` (as shipped).
- **Organizers:** 1st strip 0–0.25 m and 1.75–2.0 m, 2nd strip 0–1.75 m: about 9 per pair, 45 in
  all.

## Wire sizing

**Load:** 0.3 W per LED at full white (strip listing; not yet measured on this ceiling). That
gives:

| | LEDs | Full white | Current at 12 V |
|---|---:|---:|---:|
| One strip | 60 | 18 W | 1.5 A |
| One pair | 120 | 36 W | 3.0 A |
| Whole ceiling | 600 | 180 W | 15 A |

The firmware scales any frame estimated over 160 W down to 160 W (`POWER_LIMIT_W`), so the whole
ceiling stays under about 13.3 A. One pair can still sit at full white.

**Feed length:** with the supply 1 m off the end of conduit 1, the farthest strip's feed is
1 m + 2.75 m along the conduit + 0.25 m down the strip, about **4 m one way**. The table uses that
worst case. The current flows out and back, so the loop is 8 m.

| Feed | Current | 22 AWG | 20 AWG | 18 AWG | 16 AWG |
|---|---:|---:|---:|---:|---:|
| Option B, per pair | 3.0 A | 1.27 V | 0.80 V | **0.50 V** | 0.32 V |
| Option A, per strip | 1.5 A | 0.64 V | **0.40 V** | 0.25 V | 0.16 V |

Copper resistance: 22 AWG 53, 20 AWG 33, 18 AWG 21, 16 AWG 13 mΩ per metre of conductor.

- **Option B:** 18 AWG for the 12 V and GND of each feed. Use 16 AWG if the supply sits farther
  off than 1 m.
- **Option A:** 20 AWG two-conductor for every feed (what's installed).
- **Data:** any 22–20 AWG. Run a GND wire with every data line (the PCB's pigtails carry DATA +
  GND). Fit the series resistor at the driving end; the PCB has 100 Ω. The longest data run without
  one glitched on the first ceiling.
- **Data run length:** controller to the first LED is up to ~4 m, and Option A's return jumper is
  ~2.5 m. Both are under WS2815's 5 m between-pixels figure.
- **Supply to fuse block:** up to 15 A. Use 14 AWG and keep it short (under 1 m).

### Voltage drop in the strip itself

The strip's own copper rails drop voltage too. That figure isn't measured yet. A guess of 0.15–0.35
Ω per metre (both rails together) for a 10 mm strip gives:

| Feed arrangement | Copper the current crosses | Strip drop at full white |
|---|---|---:|
| Option B: pair fed at the 1st strip's start | 3 A tapering to 0 over 4 m, plus the jumper | 1.1–2.3 V |
| Option B, fed at the jumper end instead | each strip 1.5 A tapering to 0 over 2 m | 0.2–0.5 V |
| Option A: each strip fed at one end | 1.5 A tapering to 0 over 2 m | 0.2–0.5 V |

For Option B, add the feed drop from the wire table (0.50 V on 18 AWG): the far end of the chain
sits roughly 1.6–2.8 V low, and only at full white. In normal use the effects draw far less. If the
far end ever shows colour drifting warm (redder), which is the failure people report, feed the pair
at the jumper end: bring the 12 V/GND to the north junction (run the power bundle on conduit 4),
and run only DATA + GND to the 1st strip's south end.

### Bench test for Option B

A quick check on one pair, wired as it will be, before the ceiling goes up:

1. Lay out one pair with its real jumper and a 4 m feed of the gauge you'll use.
2. Flash `LED_Test`, select mode 4 (flat white) and press `+` up to 255. That's 36 W on this pair.
3. Measure 12 V to GND at the supply, at the 1st strip's input, at the jumper, and at the 2nd
   strip's last LED.
4. Look at the last LED next to the first: is the white the same?

If the colour holds, Option B is fine as drawn. If not, use the jumper-end feed above. Record the
numbers here either way, so the table above stops being a guess.

## Fusing and the supply

- **Fuse each feed.** A 200 W, 12 V supply's overcurrent protection trips at roughly 17–22 A. A
  short on a 20 AWG feed would carry that until the wire cooks. Feed the strips through a blade-fuse
  block next to the supply (ATC/ATO, with a GND bus):
  - **Option B:** 5 positions, a **5 A** fuse each.
  - **Option A:** 10 positions, a **3 A** fuse each.
- **Supply:** 12 V, 200 W (Mean Well LRS-200-12 class), see [BOM.md](../BOM.md). Full white is
  180 W, and the firmware's 160 W limit keeps the supply below its rating.
- **Mains side:** these supplies have open screw terminals. Mount the supply where the mains
  terminals can't be touched, use a grounded cord, and have the mains connection done by someone
  qualified if you aren't.
- **Common ground:** run one wire from the supply's V− to the controller's `GND_PSU` terminal
  (J10). The controller is powered from USB, and the strips share only ground with it.

## Order of work (strips)

1. Print the parts: 40 spacers, 40 EMT clips, 10 connectors and the organizers (PETG; see
   [clips/README.md](clips/README.md)).
2. Bench-test every strip (`LED_Test`). For Option B, also do the
   [bench test](#bench-test-for-option-b) on one pair.
3. Mark the ceiling: the four conduit lines 50 cm apart and the ten strip centrelines 30.5 cm apart.
4. Hang the four conduits.
5. Screw an EMT clip onto each spacer and snap one onto each conduit at every strip crossing.
6. Build each strip: two channel pieces, the connector over the joint, the strip stuck in with its
   arrows the right way, and the pigtails out of the ends.
7. Snap each channel into its four spacers. Check that every strip input that takes a feed is at the south end.
8. Run the bundle along conduit 1, then the feeds down the strips in the organizers, then the
   jumpers. Fuses out until everything is connected.
9. Snap the diffusers in, ½ + 1 + ½.
10. First light, from [BUILD_GUIDE.md](../BUILD_GUIDE.md#first-light).
