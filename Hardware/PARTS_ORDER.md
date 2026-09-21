# Controller board: parts to order

One order covering **two boards plus spares**, with common values in moderate quantities. Every part
is matched to the footprint in the schematic; where the first-pass footprint was wrong for the real
part, the footprint was changed (see the last column). Prepared 2026-09-20.

- **To order:** upload [digikey_bom.csv](digikey_bom.csv) to DigiKey (Lists → upload a file) and map its
  columns: Quantity, DigiKey Part Number, Manufacturer Part Number, Manufacturer, Customer Reference,
  Description. The DigiKey number is filled in only where the manufacturer number alone is ambiguous. It holds
  the 18 lines below that have a part number; standoffs, RCA jacks and DIP sockets are not in it.
- **Checked online on 2026-09-20:** that each manufacturer part number exists, and the body size and
  lead spacing where the table gives them.
- **Not checked:** stock and price. The total is a rough estimate (about $60–80 before shipping), not
  a quote. All of these are ordinary catalogue parts at DigiKey and Mouser.
- **Already on hand** (not in this order): Teensy 4.1, PCM1808 module, 3 × SN74AHCT125N, DIP-14
  sockets, 4-pin JST SM pigtails (22 AWG), 20 AWG two-conductor wire, 22 AWG solid wire.

## Buying from Amazon kits instead (added 2026-09-20)

Everything on this board can come from hobby kits and packs; nothing here is demanding. What has to be
right is mechanical, so read the listing for these numbers before buying. Listings come and go, so
the table gives what to search for and what to check, not product links.

| Part | Search for | Check in the listing | If it's off |
|---|---|---|---|
| Resistors | "metal film resistor kit 1% 1/4W" | Has 10 Ω, 100 Ω, 4.7 k, 10 k, 100 k. Two boards use 24 × 100 k and 16 × 100 Ω; kits give 10–30 per value | Add a 100-pack of 100 k. 4.7 k is fine in place of 4.75 k |
| 100 nF, 1 nF, 820 pF ceramics | "monolithic ceramic capacitor kit 5.08mm 50V" | **5.08 mm pitch** (some kits are 2.54 mm). Kits rarely have 820 pF; 680 pF or 1 nF will do | 2.54 mm parts can be splayed to fit, less neatly |
| 1 µF coupling (C1, C2) | the electrolytic kit below | 1 µF at 50 V is normally Ø5 × 11 mm (Ø4 mm also fits) | **Positive lead toward R9/R10**, the biased side; the board marks it |
| 10 µF, 100 µF electrolytics | "electrolytic capacitor kit" | 10 µF ≈ Ø5 mm, 100 µF ≈ Ø5–6.3 mm at 16–35 V | Lead spacing is forgiving: 2.0 vs 2.5 mm bends by hand. Avoid Ø8 mm and larger |
| Clamp diodes (D1–D4) | "BAT85 schottky diode" (or BAT43, 1N5711) | Small glass DO-35 signal Schottky, 4 per board | **Not** the 1N5817/1N5819 found in diode kits: those leak microamps, which through the 115 kΩ bias network shifts the ADC bias by up to a volt. A 1N4148 pair is a usable last resort (it clamps at 0.6 V instead of 0.3 V, sharing the job with the Teensy's own protection diodes behind the 10 k resistor) |
| Level shifter | "SN74AHCT125N" | DIP-14, **AHCT or HCT** (both read a 3.3 V input as high when run at 5 V). Plain HC and AHC do not | Three are on hand and one board needs two, so this can wait |
| Teensy and module sockets | "2.54mm female header 1x40" plus an assorted female header kit | Single row, straight, 2.54 mm | A 1×40 cuts down to 1×24 with flush cutters (the cut destroys one position, so one strip gives one 24) |
| Male headers | "2.54mm male header 1x40 breakaway" | – | – |
| Ground terminal (J10) | "5.08mm 2 pin PCB screw terminal" (KF301-2P) | **5.08 mm** pitch | 5.0 mm also fits a two-pin footprint |
| Standoffs, RCA jacks | "M3 standoff kit", "RCA panel mount jack insulated" | – | – |

- **The one quality trade-off:** kit ceramics don't state their dielectric, so the 1 nF anti-alias
  capacitors will probably not be C0G. For the Teensy's 12-bit ADC that is below anything
  measurable here; it would only matter for a precision audio path, and the PCM1808 path doesn't
  use C3/C4 at all.
- **What the electrolytic and the BAT85s do to the DC bias:** both leak a little. The capacitor's
  data-sheet figure (3 µA) is at its full 50 V; at the 1.65 V it sees here expect well under
  0.1 µA once it has been powered for a few minutes, and the two diodes leak in opposite
  directions and largely cancel. Through the 100 k bias resistor that is a few millivolts off
  1.65 V, more when hot. `ADC_Check` prints the DC level per channel, so it is easy to see.
- **Why an electrolytic is acceptable for C1/C2:** the coupling corner is 1.6 Hz, so at the lowest
  band the visualizer uses (43 Hz) under 4% of the signal appears across the capacitor, and its
  imperfections barely register. The DC across it is a steady 1.65 V in a known direction.

## Resistors (1/4 W metal film, 1%, axial)

Yageo MFR-25 series, body 6.3 × 2.4 mm. Footprint `R_Axial_DIN0207_L6.3mm_D2.5mm_P10.16mm_Horizontal`
(legs bent to 10.16 mm = 0.4 in).

| Value | Part number | Per board | Used for | Order |
|---|---|---:|---|---:|
| 100 k | MFR-25FBF52-100K | 12 | R1, R2, R7, R8, R22–R29 | 100 |
| 10 k | MFR-25FBF52-10K | 5 | R9–R12, R30 | 100 |
| 100 Ω | MFR-25FBF52-100R | 8 | R14–R21 | 100 |
| 10 Ω | MFR-25FBF52-10R | 1 | R13 | 10 |
| 4.75 k | MFR-25FBF52-4K75 | 0–4 | R3–R6, only for a DJ-mixer input (−6 dB). The 1% series has no 4.7 k (E96 values); two equal resistors give −6 dB either way | 10 |
| 0 Ω | none needed | 2 | R3, R4: fit a wire link (an offcut resistor leg) | – |

## Capacitors

| Value | Part number | Size, lead spacing | Per board | Used for | Order | Footprint |
|---|---|---|---:|---|---:|---|
| 1 µF 50 V electrolytic | Panasonic ECA-1HM010 (or any Ø5 mm 1 µF from a kit) | Ø5 × 11 mm, 2.0 mm | 2 | C1, C2 | 10 | `CP_Radial_D5.0mm_P2.00mm`. **Changed 2026-09-20 from a film capacitor** (see below). Positive lead toward R9/R10, as the board's + mark shows |
| 1 nF 50 V C0G | TDK FG28C0G1H102JNT06 | 4 × 2.5 × 5.5 mm, 5 mm | 2 | C3, C4 | 10 | `C_Disc_D5.0mm_W2.5mm_P5.00mm` |
| 820 pF 50 V C0G | TDK FG28C0G1H821JNT06 | same series | 0–2 | C3, C4 when the attenuator is fitted | 5 | same |
| 100 nF 50 V X7R | TDK FG28X7R1H104KNT06 | 4 × 2.5 × 5.5 mm, 5 mm | 3 | C7, C8, C9 | 25 | same |
| 10 µF 50 V electrolytic | Panasonic ECA-1HM100 | Ø5 × 11 mm, 2.0 mm | 1 | C5 | 10 | `CP_Radial_D5.0mm_P2.00mm` |
| 100 µF 25 V electrolytic | Panasonic ECA-1EM101 | Ø6.3 × 11.2 mm, 2.5 mm | 2 | C6, C10 | 10 | `CP_Radial_D6.3mm_P2.50mm` |

**Ceramics at DigiKey (2026-09-20).** The three TDK FG28 parts matched only DigiKey numbers ending
`-3-ND`, which is tape-and-box packaging sold by the full box, so they would not go in the cart.
`digikey_bom.csv` uses Vishay's K series instead, same 5 mm lead spacing and a body no bigger:
K102J15C0GF5TH5 (1 nF C0G), K821J15C0GF5TH5 (820 pF C0G), K104K15X7RF5TH5 (100 nF X7R). The 100 nF
number was checked on DigiKey; the two C0G numbers follow the series' numbering (K101J15C0GF5TH5 is
the 100 pF part) and were not found directly. If either fails to match, filter DigiKey's ceramic
capacitors for: through hole, radial, 5 mm lead spacing, C0G/NP0, 50 V, cut tape or bulk, in stock.
The TDK parts remain fine from a distributor that sells them singly (Mouser, TME).

**A line DigiKey called a duplicate.** SN74AHCT125N has more than one listing (DigiKey's own
stock and Marketplace sellers), so the sheet gives DigiKey's number for it: `296-4655-5-ND` (tube).
The same happened to BAT54SLT1G (`BAT54SLT1GOSCT-ND`), which the board no longer uses.

**Back-ordered at DigiKey on 2026-09-20, and what fits instead.** The holes are fixed by the board, so
a substitute has to match the lead spacing and stay inside the body outline; value and voltage have
slack (nothing here sees more than 5 V). `digikey_bom.csv` carries the first choice of each.

| Back-ordered | First choice | Second choice | Must match |
|---|---|---|---|
| WIMA MKS2C041001F00KSSD (1 µF film) | KEMET R82DC4100AA60K: 7.2 × 5 × 10 mm, the same case | TDK/EPCOS B32529C0105K189 (or K000): 7.3 × 4.5 × 9.5 mm | 5 mm lead spacing, body ≤ 7.2 × 5.5 mm, polyester or polypropylene film |
| Panasonic ECA-1HM100 (10 µF) | Panasonic EEU-FC1H100L: Ø5 × 11 mm, 2.0 mm | Nichicon UVR1H100MDD: Ø5 × 11 mm, 2.0 mm | 2.0 mm lead spacing, Ø5 mm, 10 µF, 16 V or more |
| Panasonic ECA-1EM101 (100 µF) | Panasonic EEU-FM1E101: Ø6.3 × 11.2 mm, 2.5 mm | any 100 µF 25–35 V part listed as Ø6.3 mm, 2.5 mm | 2.5 mm lead spacing, Ø6.3 mm |

- **Avoid Panasonic part numbers ending in S, SB or SH** (EEU-FC1E101S and the like): their leads are
  pre-formed to 5 mm spacing and won't fit the 2.0 / 2.5 mm holes.
- **Avoid 100 µF at 16 V:** usually Ø5 mm with 2.0 mm spacing.
- **Not substitutes:** Nichicon UVR1E101MED and Panasonic EEU-FC1H100 are listed as obsolete.
- Dimensions of all six substitutes were checked online; their stock was not.

- **C0G for the 1 nF:** it sits in the audio path as the anti-alias capacitor, and C0G doesn't change
  value with voltage or temperature the way X7R does.
- **Don't substitute a 100 µF 16 V part:** those are usually Ø5 mm with 2.0 mm lead spacing and won't
  fit the 2.5 mm holes.
- **820 pF part number:** follows the series' numbering (821 = 820 pF); the 1 nF and 100 nF numbers
  were checked directly, this one was not.

## Semiconductors

| Part | Part number | Per board | Order | Notes |
|---|---|---:|---:|---|
| Small-signal Schottky, DO-35 | Vishay BAT85S-TAP (or BAT43, BAT42, 1N5711) | 4 | 15 | D1–D4, two per channel. **Changed 2026-09-20 from one SOT-23 BAT54S per channel**, so the board is now all through-hole. Footprint `D_DO-35_SOD27_P7.62mm_Horizontal` |
| Level shifter, DIP-14 | TI SN74AHCT125N | 2 | 3 | Four needed for two boards, three on hand; this leaves two spare |

## Sockets, headers, terminal

| Part | Part number | Per board | Order | Notes |
|---|---|---:|---:|---|
| Female header 1×24 | Sullins PPTC241LFBN-RC | 2 | 5 | Teensy socket rows |
| Female header 1×6 | Sullins PPTC061LFBN-RC | 2 | 5 | PCM1808 module, top and bottom rows |
| Female header 1×3 | Sullins PPTC031LFBN-RC | 1 | 3 | PCM1808 module, LIN/GND/RIN |
| Male header 1×40, breakaway | Sullins PRPC040SAAN-RC | ≈ 3 | 10 | Teensy pins (48), module pins (15), J1/J11/J12 (10); more only if the breakout rows J13/J14 get populated |
| Screw terminal, 2-pos, 5.08 mm | Phoenix Contact 1715721 (MKDS 1,5/2-5,08) | 1 | 3 | J10 `GND_PSU`. Takes 26–16 AWG, so the 20 AWG wire fits. Footprint **changed** to `TerminalBlock_Phoenix_MKDS-1,5-2-5.08_1x02_P5.08mm_Horizontal` |
| DIP-14 socket | any | 2 | 0 | On hand; count them (four needed for two boards) |
| M3 standoffs, screws, nuts | any nylon or brass kit | 4 | 1 kit | H1–H4 |
| RCA jacks, panel mount, insulated | any | 2 | 4 | Only if not already on hand |

## Wire and how it lands on the board

| Connection | Wire | Footprint / hole | Fit |
|---|---|---|---|
| Strip outputs J2–J9 | JST SM pigtail, 22 AWG stranded (conductor ≈ 0.8 mm) | `SolderWire-0.5sqmm…_D0.9mm_OD2.1mm_Relief`: **1.15 mm** drilled hole (the 0.9 in the name is the wire diameter it is drawn for), 2.1 mm strain-relief hole | Fits as assigned. Thread the wire up through the relief hole, then down into the pad |
| `GND_PSU` J10 | 20 AWG stranded | screw terminal | Fits (26–16 AWG) |
| Audio header J1 to the RCA jacks | 22 AWG solid (0.64 mm), twisted, kept short | 1.0 mm header holes | Solder the three wires straight into the J1 holes, or fit a male header and use a 3-pin housing. Shielded cable is better if the run is more than ~15 cm |
| Anything plugged into the breakout rows | 22 AWG solid | standard header | Solid 22 AWG also pushes directly into a female header if one is fitted instead of pins |

**20 AWG fits too.** The exported drill file shows these pads at 1.15 mm, and 20 AWG stranded is
about 0.95 mm, so either gauge goes in. (An earlier version of this note read the footprint name's
0.9 mm as the hole size and said 20 AWG would not fit; that was wrong.)

## Before ordering the boards themselves

Check each bought part against its footprint by printing the board 1:1 and laying the parts on it.
The two that matter most are the film capacitors (body width) and the PCM1808 module (hole
positions were measured from a photo).

## Sources

- [WIMA MKS2 1 µF 63 V, 5 × 10 × 7.2 mm, 5 mm pitch (TME)](https://www.tme.com/us/en-us/details/mks2-1u_63/tht-film-capacitors/wima/mks2c041001f00kssd/)
- [TDK FG28C0G1H103JNT06 product page (series dimensions)](https://product.tdk.com/en/search/capacitor/ceramic/lead-mlcc/info?part_no=FG28C0G1H103JNT06),
  [TDK FG series catalogue](https://product.tdk.com/system/files/dam/doc/product/capacitor/ceramic/lead-mlcc/catalog/leadmlcc_halogenfree_fg_en.pdf)
- [TDK FG28X7R1H104KNT06 (DigiKey)](https://www.digikey.com/en/products/detail/tdk-corporation/FG28X7R1H104KNT06/5803202)
- [Panasonic ECA-1EM101 (Newark)](https://www.newark.com/panasonic/eca-1em101/aluminum-electrolytic-capacitor/dp/17T5004),
  [Panasonic ECA-1HM100 (Octopart)](https://octopart.com/part/panasonic/ECA1HM100)
- [Yageo MFR-25FBF52-100K (DigiKey)](https://www.digikey.com/en/products/detail/yageo/MFR-25FBF52-100K/13473),
  [Yageo MFR datasheet](https://yageogroup.com/content/Resource%20Library/Datasheet/YAGEO-MFR_DATASHEET.pdf)
- [Phoenix Contact 1715721, MKDS 1,5/2-5,08](https://www.phoenixcontact.com/en-pc/products/pcb-terminal-block-mkds-15-2-508-1715721)
- [Sullins PPTC241LFBN-RC](https://www.digikey.com/en/products/detail/sullins-connector-solutions/PPTC241LFBN-RC/810162),
  [PPTC061LFBN-RC](https://www.digikey.com/en/products/detail/sullins-connector-solutions/PPTC061LFBN-RC/810145),
  [PPTC031LFBN-RC](https://www.digikey.com/en/products/detail/sullins-connector-solutions/PPTC031LFBN-RC/810143),
  [PRPC040SAAN-RC](https://www.digikey.com/en/products/detail/sullins-connector-solutions/PRPC040SAAN-RC/2775214)
