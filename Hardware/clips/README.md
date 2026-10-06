# Channel clips

Clips and standoffs for mounting the LED channel to the ceiling. The channel is the Muzata U1SW
(Amazon B072LQXPYS): an aluminium U, **17 × 7 mm** outside, with a milky diffuser. Both sizes were
measured and match the listing.

All clips use the same **claw**. It holds the channel's back and both sides, and a ridge on each arm
snaps into the round groove along the channel's outer wall. **Nothing goes over the diffuser:** the
arm tips stop 0.8 mm below the channel top.

## Parts (`clips.py`)

The channel parts use the claw 11 profile, which had the best feel in round 3. It's claw 8 with the ridge
0.15 mm deeper than the groove, so the arms stay sprung and keep squeezing the channel.

```
.venv-cad/Scripts/python.exe Hardware/clips/clips.py
```

This writes `out/spacer.stl`, `connector.stl`, `organizer.stl`, `emt_clip.stl`, and the earlier
organizer designs `organizer_trough.stl`, `organizer_flap_0.6.stl` and `organizer_flap_0.8.stl`, plus `.step`
copies for Fusion and `emt_assembly.step` (spacer + EMT clip + conduit, in place).

- **Print orientation:** print them as exported, with the cross-section on the bed, the same way as
  the test pieces. Use PETG: the arms bend 2.4% going in.

| Part | Length along channel | Channel back to ceiling | Footprint on bed | Print height |
|---|---|---|---|---|
| Spacer | 25.4 mm | 12.7 mm | 20.4 × 18.9 mm | 25.4 mm |
| Connector | 127 mm | doesn't reach (12 mm base) | 20.4 × 18.2 mm | 127 mm |
| Cable organizer | 15 mm | 12.7 mm (its top) | 19.6 × 18.9 mm | 15 mm |
| Trough / flap organizers | 15 mm | 12.7 mm (their top) | 20.4 × 18.9 mm | 15 mm |
| EMT clip | (bolts onto a spacer) | conduit centre 29.6 mm, clip top 41.5 mm | 30.7 × 32.8 mm | 20.4 mm |

- **Spacer:**
  - **Height:** 12.7 mm from the channel back to its top. It was 25.4 mm until the EMT conduit
    added its own drop.
  - **Screw:** one pan-head #8 (or M4) screw into a ceiling anchor or joist, through a 4.6 mm
    hole.
  - **Counterbore:** a 9.5 mm counterbore runs 6.7 mm down from the channel pad, leaving a 6 mm
    floor. A #8 × 1-1/4" screw gives about 25 mm of bite in the ceiling, and a #8 × 1/2" screw
    goes into an EMT clip.
  - **Order of work:** screw the spacer up first, then snap the channel in. Pan or washer heads
    only: a flat (countersunk) head would wedge the 6 mm floor.
  - **Holes print without support:** both holes are teardrops, pointed upward as printed.
- **Connector:**
  - **Joint:** butt the two channel ends together at the V notches on both sides of the base,
    which mark the middle.
  - **Base depth:** the base is 12 mm deep, rather than the test clips' 8 mm, only so the 127 mm
    print stands steady. A brim is still worth using. It must stay under the spacer's 12.7 mm, or
    the connector will hit the ceiling or the EMT clip. `clips.py` refuses to build if any part
    is taller than the spacers.
- **Cable organizer (`organizer.stl`):** the C-tray style again, now half as tall: 12.7 mm from the
  channel back to its top.
  - **Shape:** a closed wall on one side, the top wall over the cables, and on the other side a lip
    and a short wall. The opening between the lip and the short wall is 2 mm, with 0.8 mm lead-in
    chamfers on the outside.
  - **Loading:** push cables through the opening. The top wall flexes and springs back.
  - **Corner:** the corner between the closed wall and the top wall is rounded, 3 mm outside and
    1.4 mm inside. All the walls are 1.6 mm.
  - **Flex:** a rough beam estimate puts the flex at the opening about the same as the 25.4 mm
    print, which gave about 3 mm of give.
  - **Cable space:** 137 mm² in all:
    - **Main space:** 16.4 mm wide × 5.5 mm tall.
    - **Pocket:** the claw's pad is hollowed into an 11.8 × 3.9 mm pocket that opens into the cable
      space. It leaves a 1.6 mm roof under the channel and 1.6 mm walls beside the relief slots.
      The 1.5 mm of plastic under each slot, where the arms root, is kept.
  - **Claw:** to fit the height, the claw has 1.2 mm arms on 3.5 mm relief slots, rather than
    claw 11's 1.6 mm arms and 6 mm slots. It keeps claw 11's ridge.
    - **Force:** about 93% of claw 11's, since force goes with (thickness / length)³.
    - **Bend:** 3.0% going in, against 2.4%, since bend goes with thickness / length².
    - **Not printed yet:** check the grip on the first print.
- **Trough organizer (`organizer_trough.stl`):** an earlier low design, kept for comparison: a clip
  12.7 mm from the channel back to its top.
  - **Cable space:** cut into the base as a trough that opens toward the ceiling. Cables drop in
    from above, and gravity keeps them at the bottom of the trough, next to the channel.
  - **Trough shape:** 134 mm² of cable space, about 57% of the earlier 25.4 mm C tray. It has two
    parts:
    - **Narrow lower part:** 11 mm wide, cut down through the pad. It leaves a 2 mm roof under the
      channel and 2 mm walls beside the relief slots.
    - **Wide upper part:** 16.4 mm wide, below the slots.
  - **Retention:** 2 mm lips at the open face narrow the opening to 12.4 mm, so cables don't slide
    out sideways.
  - **Arm roots:** 2 mm of plastic is kept under each relief slot, so the arms root much as they do
    in the test claws. The pad around them is now hollow, though, so the squeeze may feel a little
    softer than claw 11. Print one and check before printing a batch.
- **Organizer with flap (`organizer_flap_*`):** the trough organizer with a compliant flap closing the
  trough.
  - **Flap:** 13.2 mm long, rooted on one outer wall. Its tip rests 1 mm over a ledge on the other
    side, with a 0.4 mm gap so the two print apart.
  - **Loading:** push cables in through the 12.2 mm opening under the flap. The flap bends into the
    trough and springs back.
  - **Retention:** pulling a cable out presses the flap onto the ledge, which stops it.
  - **Unloading:** press the flap tip in with a finger and the cables come out.
  - **Cable space:** 96 mm² behind the flap.
  - **Why one long flap:** two flaps meeting in the middle would each be half as long and bend
    about twice as much.
  - **Thickness:** to pass a 5 mm cable, the flap bends 2.8% at 0.6 mm thick and 3.8% at 0.8 mm.
    PETG takes both, but the 0.8 mm flap may take a slight set over many cycles. Print both and keep
    whichever feels right.
- **EMT clip:** hangs a channel from 1/2" EMT conduit (17.93 mm OD) running across the channels.
  - **Attachment:** it bolts onto a spacer rather than replacing it. A combined part would need the
    claw and the conduit ring to bend in planes at right angles, and in a one-piece print one of
    them would have to bend across its layers, where PETG is weak. As two prints, both bend within
    their layers.
  - **Fit to the spacer:** the clip sits on the spacer's ceiling face. Two cheeks drop 4 mm over
    the spacer's ends, so it can't turn.
  - **Screw:** the spacer's own screw holds it: a #8 × 1/2" pan head driven up from the spacer's
    counterbore into a 3.3 mm pilot. That gives about 6.7 mm of thread in the clip. Fit the clip
    before you snap the channel in.
  - **Ring:** a 17.8 mm bore with a 3 mm wall. The bore grips the 17.93 mm conduit by about
    0.065 mm per side.
    - **Why 17.8:** the 18.0 mm print needed a sheet of printer paper lining it to grip properly.
    - **Opening:** it faces sideways, along the channel, so the weight hangs on the closed top of
      the ring, not on the snap.
    - **Gap:** the gap between the rounded lips is held at the 15.19 mm that printed right; the
      opening angle is worked out from it. The ring spreads about 2.7 mm to pass the conduit.
  - **Height:** the conduit centre ends up 29.6 mm above the channel back.
  - **Assembly check:** `clips.py` places the clip on a spacer around a modelled conduit and
    reports any collision. The spacer comes out at zero; the conduit overlap is the intended grip.

## Claw test pieces (`claw_test.py`)

```
.venv-cad/Scripts/python.exe Hardware/clips/claw_test.py --check
```

This writes `out/claw_<n>.stl` for every variant, plus one plate per test round
(`claw_test_plate`, `claw_round2_plate`, `claw_round3_plate`). `--check` also lays each profile over
a model of the channel, in its seated position, and reports any overlap.

- **Print orientation:** print them as exported, with the cross-section flat on the bed. Each piece
  is 8 mm long. The arms then bend within a layer, which is their strong direction.
- **Labels:** the variant number is engraved on the top face of the base.

**Round 1** (groove heights relative to the caliper reading):

| # | Ridge engagement | Groove height | Arm | What it tests |
|---|---|---|---|---|
| 1 | 0.8 mm | as measured | 1.6 mm | nominal |
| 2 | 0.6 mm | as measured | 1.6 mm | shallow ridge: easier in, weaker hold |
| 3 | 1.0 mm | as measured | 1.6 mm | ridge fills the groove depth: firmest hold |
| 4 | 0.8 mm | +0.3 mm (toward diffuser) | 1.6 mm | groove sits higher than measured |
| 5 | 0.8 mm | −0.3 mm (toward back) | 1.6 mm | groove sits lower than measured |
| 6 | 0.8 mm | as measured | 1.2 mm | thinner arms: softer snap |

All have 0.1 mm side clearance between the arm and the channel wall.

**Round 1 result (2026-10-01):** 4 fit best, and the groove looked a little higher still. Round 2
(`out/claw_round2_plate.stl`) moves the ridge 0.4 mm higher and tries each ridge depth there:

| # | Ridge engagement | Groove height | Arm |
|---|---|---|---|
| 7 | 0.6 mm | +0.4 mm | 1.6 mm |
| 8 | 0.8 mm | +0.4 mm | 1.6 mm |
| 9 | 1.0 mm | +0.4 mm | 1.6 mm |

**Round 2 result:** 8 fits best and is the baseline, but its grip is weak. The groove model now
sits at 8's height (0.4 mm above the caliper reading), so in the script rounds 1–2 carry `dy`
values 0.4 lower than the heights tested; their geometry is unchanged.

**Round 3** (`out/claw_round3_plate.stl`): claw 8 again for comparison, plus four ways to grip
harder. Each changes one thing, except 12:

| # | Change from 8 | Effect | Snap-in bend |
|---|---|---|---|
| 8 | none | baseline | 1.7% |
| 10 | arms 2.0 mm (from 1.6) | about 2× the force to push in and pull out; no squeeze once seated | 2.1% |
| 11 | ridge 0.15 mm deeper than the groove, 40° ramp | arms stay sprung outward 0.15 mm: constant squeeze, no rattle | 2.4% |
| 12 | arms 1.8 mm, ridge 0.1 mm deeper, 40° ramp | stiffer arms plus squeeze | 2.6% |
| 13 | holding flank 70° (from 55°) | harder to pull out, push-in unchanged | 1.7% |

- **Why 11 and 12 have a 40° ramp:** in this groove, a straight line from the floor to the top lip
  runs at about 34°. A 35° ramp on a nose that bottoms out therefore lands on the lip. A squeeze
  applied there would push the channel out of the clip. With 40°, only the nose touches when
  seated; `--check` tests this with the arm sprung outward.
- **Material:** 12 bends 2.6% going in, right at PLA's limit. Print round 3 in PETG, or expect 12
  to take a set or crack in PLA.

### Geometry

- **Groove model:** the groove spans **1.27 mm to 4.27 mm below the channel top** (a 3 mm wide
  chord), 1.0 mm deep. That puts its centre 4.23 mm above the channel back, with a 1.625 mm radius.
  The calipers read 1.67–4.67 mm; round 2 test fits moved it up 0.4 mm.
- **Ridge shape:** a 0.4 mm rounded nose with straight flanks.
  - The upper flank, 35° from vertical, is the ramp the channel's bottom corner rides over when you
    press it in (`LEAD_IN`).
  - The lower flank, 55° from vertical, does the holding (`HOLD`).
  - Both flanks stay inside the groove's arc, so the nose can seat. Variants can override either
    angle.
- **Relief slots:** the arms flex from 6 mm below the channel back. Slots beside the centre pad set
  this, and the pad also clears the channel's corner radii. Arms rooted at the channel back would
  bend about 8% to snap over a 0.8 mm ridge, which breaks PLA. Rooted lower, the arms bend 1.3–2.2%
  (see the table `claw_test.py` prints).
  - **Cost:** the base is 8 mm deep under the channel. That depth will hold the standoff later.

## What to check on the test pieces

1. **Press-in:** does the channel go in by hand, and does it click?
2. **Pull-out:** how hard is it to pull out? Compare each piece against 8.
3. **Seating:** does it sit flush on the pad with no rattle? Check this especially for 11 and 12,
   which should feel snug.
4. **Diffuser:** does the diffuser still snap in and out with the channel clipped?
