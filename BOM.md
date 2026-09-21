# LightCeiling: bill of materials and cost

Cost documentation for one 20 m installation (600 WS2815 LEDs at 30/m), plus the audio front
end, the Teensy, and the control panel. Prices are US retail as of 2026-09-17 unless the row
says otherwise. Two columns matter:

- **Paid / on hand:** what this build actually cost, from the owner's records where known.
  `est.` means the figure is a current-price estimate, not a receipt. Replace those with the
  real invoice numbers as you find them.
- **Retail reference:** what the same part costs today from a mainstream US vendor, for anyone
  rebuilding the project without Alibaba pricing.

## Summary

| Group | Paid / on hand | Retail reference |
|---|---:|---:|
| LEDs and diffusers (20 m) | $85 | $178 |
| Power and wiring | $59 | $71 |
| Controller and audio front end | $58 | $58 |
| Control panel (Le Potato + MPK) | $159 | $159 |
| Assembly (protoboard, connectors) | $21 | $21 |
| **Total, one installation** | **≈ $380** | **≈ $490** |
| Optional: custom PCB instead of protoboard | +$25 bare / +$60 assembled | |
| Optional: panel screen, microSD, 5 V supply (not listed by owner) | +$65 | |

The paid figures for strips and diffuser channel come from the owner (Alibaba strips, channel at
about $45 for 20 m). Everything else is current retail, which is close to what a 2025–26 purchase
would have cost. A second installation of the same size needs another copy of the first three
groups only (about $200 with Alibaba strips); the panel and the Teensy can be shared or duplicated.

## LEDs and diffusers

| Item | Qty | Unit | Paid / on hand | Retail reference | Notes |
|---|---:|---:|---:|---:|---|
| WS2815 12 V RGB strip, 30 LEDs/m, IP30, 5 m reel | 4 reels (20 m) | est. $2.00/m Alibaba | $40 est. | $108 (BTF-LIGHTING, Amazon, $26.99 per 5 m) | Bought on Alibaba at the best available pricing; typical small-order quotes run $1.50–3.00/m. 40 m is on hand in total, enough for the two planned rooms. |
| Aluminium LED channel with milky diffuser, 1 m lengths | 20 | ≈ $2.25 | $45 (owner's figure) | $70 (StarlandLed 10-pack, $33–36 per pack, 2 packs) | Owner's number covers 20 m. Amazon 10-packs include end caps and clips. |
| **Subtotal** | | | **$85** | **$178** | |

## Power and wiring

| Item | Qty | Unit | Paid / on hand | Retail reference | Notes |
|---|---:|---:|---:|---:|---|
| 12 V 200 W switching power supply (Mean Well LRS-200-12 class) | 1 | $26–29 | $29 est. | $29 (TRC Electronics $29.06; Walmart $25.74) | Generic 200 W 16.7 A units run $20–23. Full white on 600 LEDs is about 180 W at 0.3 W/LED (README), so this is sized with little headroom; the strobe and white effects will hit it. |
| 20 AWG 2-conductor wire, 100 ft spool | 1 | $30 | $30 (owner's figure) | $30 | Fine for data plus ground and for short 12 V feeds. A 15 A full-white feed needs heavier wire from the supply to each injection point (16 AWG or better); the simulator's voltage-drop item in the README's next steps will size this. |
| **Subtotal** | | | **$59** | **$71** | Retail column adds $12 for 25 ft of 16 AWG feeder wire, not yet bought. |

## Controller and audio front end

| Item | Qty | Unit | Paid / on hand | Retail reference | Notes |
|---|---:|---:|---:|---:|---|
| Teensy 4.1 (no headers) | 1 | $31.50 | $31.50 | $31.50 (SparkFun) | PJRC now sells through SparkFun. Add about $2 for header strips if soldered. |
| PCM1808 24-bit stereo ADC module | 1 | $7–8 | $8 est. | $8 (Amazon, $6.99–8.05) | On hand, but **not in the current signal chain**: the README front end feeds the Teensy's own ADCs. Listed as a spare or future upgrade. Siqma sells bare modules at $1.45 with a 5-piece minimum. |
| SN74AHCT125N quad level shifter, DIP | 3 | $0.40–0.95 | $2.50 est. | $2.50 (DigiKey/Mouser) | 3.3 V to 5 V data buffers for the strip data lines. |
| Front-end passives: 2× 1 µF film, 4× 100 k, 2× 10 k, 2× 10 k bias, 10 µF, 2× 1 nF | 1 set | | $8 est. | $8 | Per README schematic. Film caps are the only non-trivial cost (about $0.50 each). |
| BAT54S clamp diodes (D1/D2, not yet fitted) | 2 | $0.15–0.30 | $1 est. | $1 (DigiKey) | README open item. |
| RCA panel-mount jacks | 2 | $1.50–3.00 | $5 est. | $5 (Tinkersphere $1.49; Switchcraft $4.75) | Audio input from the PC headphone jack. |
| USB cable, micro-B (Teensy) | 1 | $2 | $2 est. | $2 | |
| **Subtotal** | | | **$58** | **$58** | |

## Control panel

| Item | Qty | Unit | Paid / on hand | Retail reference | Notes |
|---|---:|---:|---:|---:|---|
| Libre Computer Le Potato AML-S905X-CC, 2 GB | 1 | $60 | $60 | $60 (Amazon, 2026-09-17) | No Wi-Fi/Bluetooth on board (README). |
| Akai MPK Mini MK3 | 1 | $99 | $99 | $99 (Sweetwater, Guitar Center; $85 B&H; $119 list) | Successor MPK Mini IV is $99 too, but the panel's MIDI mapping was measured on the MK3. |
| **Subtotal** | | | **$159** | **$159** | |

Not listed by the owner but needed to run the panel; add if they were bought for this project:

| Item | Retail | Notes |
|---|---:|---|
| HDMI screen for the Potato (7–10 in, 1024×600 or 1024×768) | ≈ $48 | Panel was tested at 1024×768 on the Potato. |
| microSD card, 32 GB | ≈ $8 | Armbian boots from it; the plan is a read-only filesystem. |
| 5 V 2.5 A micro-USB supply for the Potato | ≈ $8 | |
| USB-A to USB-B cable for the MPK | ≈ $2 | Ships with the MPK. |

## Assembly

| Item | Qty | Paid / on hand | Retail reference | Notes |
|---|---:|---:|---:|---|
| Double-sided protoboard (pack) | 1 | $9 est. | $9 | Current build. |
| 3-pin JST SM strip connector pairs | 10–20 sets | $12 est. | $12 (about $0.70 per set in bulk; $1.75 at SparkFun) | One per strip end plus spares. |
| **Subtotal** | | **$21** | **$21** | |

### Custom PCB (under consideration)

A 2-layer board up to 100 × 100 mm from JLCPCB is $2 for 5 pieces plus shipping, so a bare board
run lands around **$20–30 delivered**. Having JLCPCB assemble it (their $8 setup plus per-joint
charges, using in-stock parts) for a board with three level shifters, the front-end passives and
connectors typically comes to **$40–80 for 5 boards**; the Teensy 4.1 and PCM1808 stay as
socketed modules. Budget **$25 bare or $60 assembled** for the first revision, and assume a second
revision. Two rooms means the second board is nearly free once the design exists.

## Sources

- WS2815 retail: [BTF-LIGHTING WS2815 5 m 150 LED, Amazon](https://www.amazon.com/dp/B07LG5S6DK)
  $26.99 (2026-09-17). Alibaba market rate: [Alibaba WS2815 buying guide](https://www.alibaba.com/price-comparison/ws2815-led-strip-12v-supplier).
- Diffuser channel: [StarlandLed 10 × 1 m V channel, Amazon](https://www.amazon.com/dp/B01LL3S006) $33.19,
  U-shape $35.99.
- Power supply: [TRC Electronics LRS-200-12](https://www.trcelectronics.com/products/mean-well-lrs-200-12)
  $29.06; [Walmart](https://www.walmart.com/ip/Mean-Well-LRS-200-12-Power-Supply-200W-12V/5768554541) $25.74;
  generic ultra-slim 200 W at [superlightingled](https://www.superlightingled.com/dc12v-200w-167a-led-ultra-slim-switching-power-supply-p-1839.html) $22.99.
- Teensy 4.1: [SparkFun](https://www.sparkfun.com/teensy-4-1.html) $31.50.
- PCM1808 modules: [Amazon listings](https://www.amazon.com/dp/B0925CBM5T) $6.99–8.05;
  [Siqma](https://store.siqma.com/pcm1808-stereo-adc.html) $1.45, minimum 5.
- SN74AHCT125N: [DigiKey](https://www.digikey.com/en/products/detail/texas-instruments/SN74AHCT125N/375798),
  [Mouser](https://www.mouser.com/ProductDetail/Texas-Instruments/SN74AHCT125N?qs=1wQRf3HkBjyxwrHMwAiMfw%3D%3D) $0.40–0.95.
- BAT54S: [DigiKey](https://www.digikey.com/en/products/detail/smc-diode-solutions/BAT54S/5993791) $0.30 single.
- RCA jacks: [Tinkersphere](https://tinkersphere.com/audio/1548-panel-mount-rca-connector.html) $1.49;
  [Switchcraft at Amp Parts Direct](https://shop.amppartsdirect.com/products/chassis-mount-rca-jack) $4.75.
- Le Potato 2 GB: [Amazon](https://www.amazon.com/dp/B074P6BNGZ) $60.00 (2026-09-17).
- MPK Mini MK3: [Equipboard price roundup](https://equipboard.com/items/akai-professional-mpk-mini-mk3)
  ($85–119, average $95); [Guitar Center](https://www.guitarcenter.com/Akai-Professional/MPK-mini-mk3-Keyboard-Controller-Grey-1500000376026.gc) $99.
- JST SM connectors: [SparkFun pigtail](https://www.sparkfun.com/products/14575) $1.75;
  bulk sets from [superlightingled](https://www.superlightingled.com/3-pin-jst-connector-led-power-male-to-female-sm-wire-cable-adapter-for-ws2812b-ws2812-ws2811-led-light-strip-1-pair-p-2699.html) from $0.69.
- Screens: [7 in HDMI touchscreens for Pi](https://www.amazon.com/Raspberry-Capacitive-Touch-Screen-Monitor/dp/B07QKSSQ66), about $48 average.
- Custom PCB: [JLCPCB pricing](https://jlcpcb.com/blog/custom-pcb-cost), [PCBA cost breakdown](https://jlcpcb.com/blog/pcba-cost-breakdown).

## Keeping this current

Replace every `est.` with the real number when the receipt turns up, and add the purchase date.
When a part changes (a different power supply, the PCB), update the row and the summary table
together. Prices here are snapshots and go stale; the sources list says where each came from.
