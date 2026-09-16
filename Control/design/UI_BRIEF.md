# Design brief: LightCeiling control panel screen

**For:** a visual redesign of the panel screen (Claude Design or similar). The current screen is
functional but was laid out by hand while building the plumbing; this asks for a proper design.

**Give the designer:** this file, the reference images in this folder, and
[../PANEL_PLAN.md](../PANEL_PLAN.md) for background.

---

## 1. What this screen is

A permanently-on display for an LED ceiling. An **Akai MPK mini mk3** (8 knobs, 8 pads × 2 banks,
a joystick, 25 keys) is the only input. A Teensy 4.1 runs the audio processing and the lights; a
Le Potato single-board computer runs this screen and forwards settings to the Teensy.

**The screen is output only.** The controller's own pads and display can't be lit by software, so
this screen is the only place the operator can see what anything is set to. Nothing on it is
clickable: there is no mouse, no touch and no keyboard in normal use.

**Its one job:** answer, at a glance, "what will this knob or pad do, and what is it set to now?"

## 2. Who's using it, and where

- **One person**, standing or sitting with the MPK in front of them, in a room lit mainly by the
  ceiling they're adjusting. Often dim, sometimes flashing.
- **Glances, not reading.** Their attention is on the lights. They look down to find a control or
  check a value, for a second at a time.
- **Distance:** roughly an arm's length to 1.5 m from the screen. (Confirm before finalizing.)
- **Two modes of use:** *setting up*, where they hunt for a parameter and watch a number, and
  *performing*, where they need effect names and states readable from further away.

## 3. Hard constraints

| Constraint | Detail |
|---|---|
| **Canvas** | Design at **1280×720**. The final display is undecided but will be ≤1920×1080 and likely smaller, so the layout must survive scaling and not depend on a 4K-ish pixel budget |
| **Renderer** | Qt Widgets, painted on the CPU on a 4-core Cortex-A53 with no usable GPU |
| **Cost model** | Large repainted areas are the expensive thing. Full-screen repaint is ~30/s; small regions are effectively free. Frequent movement must stay confined to small areas |
| **No animation budget** | Transitions, blurs, shadows, gradients over large areas and anything continuously animating across the screen are out. A brief highlight on one cell is fine |
| **Always on** | It runs for hours. Avoid anything that could burn in, and don't rely on the viewer having just looked away |
| **Dark** | The room is dark. No large light-coloured fields |
| **No input affordances** | Nothing should look tappable or clickable, because nothing is |

## 4. What has to be on screen

Everything below is live and must be visible **without paging on the screen itself** (the pads
page, the screen shouldn't hide things).

**a. Status** — three things that are usually boring and occasionally critical:
- Link to the ceiling: connected / dry run / error text.
- Controller: connected, or why not.
- One transient message, e.g. `saved preset 1`, `preset 2 is empty (hold to save)`, `knobs: sound`.

**b. What's playing** — the selected effect's name and one-line description, and whether a preset
is loaded and whether it's been modified since.

**c. The eight knobs.** For each: its number (K1–K8), parameter name, current value with unit, a
sense of where that sits in its range, and a short description. Knob names and values change
whenever the page or effect changes, and the knob just turned should stand out briefly.
- Names are `snake_case`, up to 17 characters (`normalize_time_s`).
- Values look like `0.66`, `30 dB`, `120 ms`, `4.00 s`, `1.2 s`.
- Descriptions run up to ~80 characters ("1 = bass in the middle, L on one side and R on the
  other; 0 = L+R, bass at one edge").
- A page can have fewer than 8; empty slots must read as empty, not broken.

**d. The two pad banks**, 8 pads each, arranged as on the hardware: **pads 5–8 on top, 1–4 below**.
- **Bank A:** the effect list. One pad is the current effect.
- **Bank B, fixed positions:** pads 1–4 on/off settings (each shows its name and on/off, and reads
  as lit when on), 5–6 preset slots (named or empty), 7 the knob page (`knobs: effect`), 8 "more"
  paging, which is often inactive.
- Only one bank is physically selected at a time, and the software can't tell which — so **both are
  shown**, with the last-used one emphasised.

**e. The joystick's four directions** and what each does: previous effect, next effect, brightness
boost, dim. Up and down are proportional, so they can show how far they're pushed.

**f. The 25 keys.** Currently unmapped: they just light as played. Low priority, and a candidate
for shrinking or dropping — but they will get a job later (a colour picker or triggers), so leave
room for labels beneath them.

## 5. Real content to lay out

Effects and their controls (this is the entire real dataset today):

| Effect | Knobs | Knob parameters | Pad toggles |
|---|---|---|---|
| Spectrum bars | 7 | hue_start, hue_span, saturation, softness, floor, normalize, normalize_time_s | bands_along_y, mirror |
| Bass ripple | 6 | threshold, speed_cm_s, width_cm, decay_s, hue_step, background | random_origin |
| Pulse | 6 | base, flash, flash_decay_s, hue, hue_swing, edge_fade | — |
| Wiring test | 2 | speed_leds_s, tail_leds | show_ends |
| Sparkle | 5 | rate_per_s, burst, fade_s, size_cm, hue | — |

The other two knob pages:

| Setting | Range | Meaning |
|---|---|---|
| range | 6–80 dB | Loudness span from dark to full |
| gamma | 0.25–6 | Contrast curve (1 = linear in dB) |
| attack | 1–500 ms | How fast bars rise |
| release | 12–2000 ms | How fast bars fall |
| normtime | 0.5–60 s | Averaging window for normalization |
| brightness | 0–1 | Master brightness of the ceiling |

**Plan for growth:** effects will multiply (a dozen or more), each with up to ~10 parameters, and
names will get longer. A design that only works with five effects isn't finished.

## 6. States to draw

Please produce artboards for:
1. **Resting**, effect page, everything connected. The default view.
2. **A knob just turned** — the highlight state, with a value mid-range.
3. **Sound page**, showing that the knobs now control something else entirely.
4. **A sparse effect** (Sparkle: 5 knobs, no toggles) — how emptiness looks.
5. **Trouble**: the ceiling link down and the controller unplugged, both at once.
6. Optional: **an effect with more knobs than fit**, showing group 2 of 2.

## 7. Direction, not requirements

- The current screen is a **labelled map of the controller** — pads left, knobs right, joystick and
  keys along the bottom. That spatial match is the strongest idea in it: the operator looks at the
  thing shaped like what their hands are on. Keep it, or beat it with something better.
- **Values should dominate names.** Today they're nearly equal weight, and in use it's the number
  and the bar you actually look for.
- **The description text is useful when learning and noise when performing.** Consider a size or
  contrast hierarchy that lets it recede, rather than dropping it.
- **The header is currently the weakest part:** status, effect name, preset state and messages all
  compete in one band.
- The sibling tool (`sim/simulator.py`) is a conventional dark Qt app — no need to match it, this
  screen has a different job.

## 8. What's cheap and what isn't, technically

Useful to know while designing; nothing here is a veto.
- **Cheap:** flat fills, rounded rectangles, 1–2 px strokes, text, simple bars and meters, per-cell
  highlight colours, a colour accent per state.
- **Affordable:** a small live spectrum strip (~30 fps) if it earns its place, since it's a small
  area. Everything else that moves should be rare or tiny.
- **Expensive:** anything full-width that repaints continuously, gradients over big areas,
  translucency stacks, drop shadows, animated transitions between pages.
- **Fonts:** whatever the system has. Assume a standard sans (DejaVu Sans on the Potato). If you
  want a specific face, name a widely packaged one and say what it's for.
- **Colour:** specify hex values. Current palette is background `#0E0F12`, panel `#1A1C22`, text
  `#E8E9EE`, dim `#8A8E98`, accent `#3CBEFF`, warning `#FFB042`, good `#78DC8C`, bad `#F06464`.

## 9. Deliverables that would help most

1. **Artboards** for the states in §6 at 1280×720.
2. **A spec sheet:** palette with hex values, type scale in pixels at 1280×720, spacing/grid rule,
   corner radii, stroke widths, and the rule for how everything scales at other sizes.
3. **Component sketches** for the repeated pieces: a knob cell, a pad, a status item.
4. **A note on hierarchy:** what should be readable at 2 m, at 1 m, and only up close.

## 10. Open questions for you to answer as you design

- Does the **spatial map** of the controller survive, or is a plain "current settings" dashboard
  clearer once the user knows the hardware?
- **Both banks at once, or one?** Showing both is honest (the software can't know which bank is
  selected) but doubles the pad area.
- How much room do the **keys** deserve while unmapped?
- Is there a better home for the **transient message** than a line under the title?

## References in this folder

| File | What it is |
|---|---|
| `current_effect_page.png` | The current screen at 1280×720: effect page, one knob just turned, a toggle on |
| `current_sound_page.png` | The same screen with the knobs on the sound page |
| `current_sparkle_offline.png` | A sparse effect (5 knobs, no toggles) with both links down — the empty and error states in one |
| `../KeyboardConfig.png` | The MPK's own editor: the physical arrangement of pads, knobs and joystick |
| `../effect_catalog.json` | The live data behind the screen: every effect, parameter, range and default |
| `../PANEL_PLAN.md` | Architecture, the full control mapping, performance measurements |
| `../MPK_MINI_3.md` | What the controller sends, and why the screen must show all state |
