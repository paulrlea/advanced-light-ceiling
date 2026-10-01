# Controller enclosure

A printed base tray and cover that hold the controller PCB, a Le Potato and four panel RCA jacks.
The two jack pairs are wired in parallel to J1, so the box also works as the RCA splitter. Designed
2026-09-30 for a Bambu X1 Carbon.

- **Source:** `enclosure.py` (build123d). Every dimension is a named parameter at the top of the file.
- **Outputs (`out/`):**
  - `base.stl` and `cover.stl`, already in print orientation.
  - `base.step` and `cover.step`, in assembly position, to open in Fusion.
  - `rca_coupon.stl`, a hole-size test plate for the jacks.
- **Rebuild** from the repo root:
  ```
  .venv-cad/Scripts/python.exe Hardware/enclosure/enclosure.py --check
  ```
  `--check` also tests the box against dummy boards and lists any collisions.
- **Preview renders:** add `--dummies`, then run
  `blender -b -P Hardware/enclosure/render.py`. It writes PNGs to `out/preview/` (ignored by git).
- **First-time setup:** the venv is `python -m venv .venv-cad` followed by `pip install build123d`.

## Layout

Outside: **179.5 × 136.5 × 34 mm**. The base is 8.2 mm tall and the cover 25.8 mm. Walls are 2 mm,
the floor and top 2 mm.

| Wall | What's there |
|---|---|
| Front | 8 strip-output wire slots in the base (left), 4 RCA jacks marked L R L R (right) |
| Back | Teensy USB cable entry (left), Le Potato USB ×4 + Ethernet (right) |
| Right | Le Potato micro-USB power, HDMI, audio/AV |
| Left | Supply wire slot in the base, level with J10 (`GND_PSU`) |

Inside, the controller PCB sits on the left in the same orientation as in KiCad: the Teensy's USB
end faces the back and the strip outputs face the front. The Le Potato sits on the right, turned so
its USB end faces the back and its HDMI side faces the right wall. The space in front of the Le
Potato (47 mm) takes the rear parts of the jacks. Vent slots in the cover sit over the Le Potato.

**The joint is just below the Le Potato's top surface** (0.4 mm under it). So every port and
cable opening is a notch open at the cover's bottom edge, and the cover lowers straight down over
connectors that hang past the board edge. A 2 mm lip on the base locates the cover.

**The Teensy's micro-USB stays inside.** There are 30 mm between the Teensy's USB socket and the
back wall, so a straight micro-USB plug fits inside the box. A fit check against an 11 × 7.5 ×
26 mm plug and its 4.5 mm cable passes. The cable from a Le Potato USB port runs outside and back in
through a 6 mm notch behind the Teensy; a 20–30 cm USB-A to micro-USB cable will do. With a
right-angle plug, `TEENSY_USB_CLEAR` can come down and the box gets shorter.

**Wire slots** are U-shaped cuts in the base walls, open at the top. The wires drop in, and the
cover's wall closes the slots when it goes on, so the board lifts out with its wires attached.
- **Strip outputs:** one 4 mm slot per output, in line with its pad pair, bottom at 2.5 mm above the
  floor. The pigtail's DATA and GND lie side by side in the slot (22 AWG). The wires leave the
  board from underneath through the relief holes, so they run straight out under the board edge.
- **Supply:** one 4.6 mm slot in the left wall, level with J10. It takes two 20 AWG wires side by
  side.
- **J10 has two ground pins and nothing else.** The board has no 12 V input, so a 12 V wire brought
  in here has nowhere to land on it.

## Measured vs. assumed: check before printing

| Item | Source | Confidence |
|---|---|---|
| Controller PCB outline, mounting holes, Teensy and strip-pad positions | read from `LightCeiling.kicad_pcb` | exact |
| Teensy height (8.5 mm socket + 2.54 mm header spacer) | Sullins PPTC socket in `PARTS_ORDER.md` | Amazon headers are usually the same 8.5 mm |
| PCM1808 module top ≈ 27 mm above the floor (6 mm of parts on the module) | guess | 3 mm spare under the cover. **Measure the module** |
| Le Potato holes, port positions and heights | **assumed to match the Raspberry Pi 3B drawing** (Libre sells it as Pi 3B-case compatible; holes 58 × 49 mm confirmed by Libre) | Cutouts have 1–3 mm margin. **Check with calipers**: `POT_SIDE_PORTS`, `POT_END_CUT` |
| RCA jack panel hole | test coupon printed 2026-09-30 | 10.0 mm fits |

Put **both white
washers on the outside**, between the jack's hex and the wall: a 2 mm wall leaves enough thread
for the nut and the solder lug inside.

## Hardware

| Qty | Part | Where |
|---|---|---|
| 4 | M3 × 6 self-tapping (or machine screws with `INSERTS = True` and M3 heat-set inserts) | controller PCB to base |
| 4 | M2.5 × 6 self-tapping | Le Potato to base |
| 4 | M3 × 16, pan or socket head | from under the base, up into the cover |
| 4 | RCA panel jacks (2 red, 2 black) | front wall |

Self-tapping pilots are 2.5 mm (M3) and 2.1 mm (M2.5). `INSERTS = True` switches every screw hole
to heat-set insert size (4.0 / 3.5 mm).

## Printing (X1C)

- **Material:** PETG, or PLA if the box stays somewhere cool. Use ASA if it goes near hot lights or
  in an attic.
- **Orientation:** as exported (base floor-down, cover top-down). **No supports needed:**
  - The cover's notches open upward as it prints.
  - The jack holes are teardrops; the point is hidden under the washer.
- **Settings:** 0.2 mm layers. Use 5 wall loops so the 2 mm walls print solid; that matters around
  the jack nuts.

## Assembly notes

- **J1:** fit a male header with a 3-pin housing on the jack wires instead of soldering them in.
  The jacks live in the cover, so the cover then lifts off. Run one twisted 3-wire lead from J1 and
  split it at the jacks:
  - each L to both L jacks, each R to both R jacks;
  - one ground wire to all four jack lugs.
- **Strip pigtails and the supply wires:** lay them in their base slots before the cover goes on.
  The JST housings stay outside the box.
- **Teensy USB:** plug the micro-USB into the Teensy and lay its cable in the back notch before
  the cover goes on. The notch is open at the bottom.
