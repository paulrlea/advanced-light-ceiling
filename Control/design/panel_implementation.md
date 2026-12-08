# LightCeiling panel — implementation spec

Implements artboards **2a** (resting, knob-just-turned) and **2b** (two-tap confirm) from
`Panel Concepts.dc.html` in `Control/panel/`. Target: PySide6 Qt Widgets, `linuxfb`, 1280×720,
scalable to ≤1920×1080. Read this with the artboards open; where they disagree, this file wins.

Files touched: `panel/ui.py` (rewrite of the widget tree and painters), `panel/model.py`
(reserved strobe, two-tap arming, bank B labels), `panel/mpk_map.json` (unchanged),
`Control/effect_catalog.json` (one new global param).

---

## 1. Design tokens

### Colour (hex, no alpha anywhere — no translucency stacks)

| Token | Hex | Use |
|---|---|---|
| `BG` | `#161413` | Window ground |
| `CELL` | `#232120` | Pad fill (unselected, non-empty), page segment fill |
| `CELL_HOT` | `#2A2523` | Knob cell fill for ~1.2 s after that knob moves; armed pad fill |
| `RULE` | `#37332F` | 2 px rules between major sections |
| `RULE_IN` | `#2A2725` | 2 px dividers between cells inside a section; empty-pad border |
| `TRACK` | `#33302E` | Knob ring track, meter track |
| `RING` | `#CFCAC7` | Knob ring fill, resting |
| `INK` | `#F8F4F4` | Values, effect name, pad labels |
| `DIM` | `#9B9797` | All 10–12 px chrome: `K1`–`K8` tags, units, captions, joystick labels (6.35:1) |
| `DESC` | `#8A8683` | Parameter descriptions, mono annotations (5.09:1) |
| `EMPTY` | `#807C7A` | Empty-slot em dashes and empty pad numbers/labels |
| `A_RED` | `#FF563C` | Bank A identity, selected effect fill, hot knob ring + value, armed pad, countdown |
| `B_GREEN` | `#78DC8C` | Bank B identity, toggle-on pad fill, preset loaded, status OK |
| `RESERVED` | `#FFB042` | Always-live controls (pad A5 strobe, K1 strobe rate); preset-modified state |
| `BAD` | `#F06464` | Link/controller down |
| `RESERVED_FILL` | `#241F1A` | Fill behind a reserved pad |
| `STROBE_CELL` | `#1D1917` | Fill behind the K1 cell |
| `DISPLAY_OFF` | `#1F1D1C` | Unlit cell of the ceiling display |

Text on a filled pad (`A_RED`, `B_GREEN`, `RESERVED`) is `BG` `#161413`, not white; the pad
number on a filled pad is `BG` at 65 % blended against the fill (precompute, don't use alpha).

**Contrast floor:** every text colour above is ≥4.5:1 on `BG`. Do not introduce anything dimmer
than `#807C7A` for text. Nothing below 10 px, nothing below 12 px that must be read while
performing.

### Type

Archivo (Debian/Armbian package `fonts-archivo`; falls back to DejaVu Sans — the layout is
metric-tolerant, all boxes size from the grid not from text). Weights 400/500/600/700/800.

| Role | px @720p | Weight | Tracking |
|---|---|---|---|
| Effect name (above display) | 21 | 800 | −0.01em |
| Knob value | 28 | 800 | −0.01em |
| Pad label | 14.5 | 700 | 0 |
| Status value (`TEENSY · LINKED`) | 12 | 700 | 0 |
| Knob name | 12.5 | 600 | 0 |
| Pad state line (`ON`, `WARM BARS`) | 11 | 700 | 0.08em |
| Message lane, joystick labels | 11.5 | 600 | 0.06–0.08em |
| Knob unit, description | 10.5 / 11 | 600 / 400 | 0.1em / 0 |
| Bank caption (`BANK A`) | 12.5 | 800 | 0.16em |
| Section caption (`CEILING DISPLAY`) | 10 | 600 | 0.16em |
| Mono annotations | 10.5 | 400 | 0.06em |

All captions are upper-case; parameter names stay `snake_case` lower-case. Everything is flush
left. Radius is **0** everywhere — `QPainter.fillRect`, never `drawRoundedRect`.

### Spacing

4 px base. Section padding 12/16 px, cell padding 12/14 px, pad grid gap 5 px, knob cell gap 8 px.
Rules are **2 px** — at odd scale factors round the rule width to even px so it stays crisp.

---

## 2. Layout geometry at 1280×720 (artboard 2a)

```
0                                        552 554                                   1280
├───────────────────────────────────────────┴──────────────────────────────────────────┤
│ STATUS STRIP                                                                h 34    │
├══════════════════════════════════════════════════════════════════════════════════════┤ 2px RULE
│ LEFT COLUMN                              ║ RIGHT COLUMN                              │
│ BANK A caption            h 24           ║ KNOB GRID  4 cols × 2 rows of 168         │
│ BANK A pads 4×2 (66 h, 5 gap)  h 137     ║                                    h 336  │
│ BANK B caption            h 24           ╟──────────────────────────────────────────┤
│ BANK B pads 4×2                h 137     ║ EFFECT NAME + PRESET TAG           h ~26  │
│ RESERVED BLOCK        fills remainder    ║ DESCRIPTION                        h ~15  │
│                            ≥ 170         ║ ── 2px RULE_IN ──                         │
│                                          ║ CEILING DISPLAY 24×8       fills ~180     │
│                                          ╟══ 2px RULE_IN ═══════════════════════════┤
│                                          ║ KEY STRIP  caption + 20 h bar      h 56   │
├══════════════════════════════════════════════════════════════════════════════════════┤ 2px RULE
│ MESSAGE LANE (0–552)                     ║ JOYSTICK 4 cells × 181                h 34│
└──────────────────────────────────────────────────────────────────────────────────────┘
```

Fixed: status strip 34, knob rows 168, key strip 56, bottom bar 34, left column 552, rules 2.
Elastic: the reserved block (left) and the ceiling display (right) absorb the remainder — they
are the two `stretch: 1` items. At 720p that is ~284 and ~180 respectively.

**Qt structure** (replaces the current `PanelWindow` layout):

```
QVBoxLayout(margins 0, spacing 0)
├ StatusStrip            fixed 34 + bottom rule
├ QHBoxLayout stretch 1
│ ├ QVBoxLayout width 552   ─ BankCaption A / PadGrid A / BankCaption B / PadGrid B / RoomStatus(stretch 1)
│ └ QVBoxLayout stretch 1   ─ KnobGrid(fixed 336) / EffectLine(fixed 56) / FixturePanel(stretch 1) / KeyStrip(fixed 56)
└ QHBoxLayout            ─ MessageLane(width 552) / JoyRow(stretch 1), fixed 34 + top rule
```

Rules are painted by the parent as 2 px `fillRect`, not as widget borders, so a child repaint
never has to redraw them.

---

## 3. Components

### 3.1 Knob cell (8 of them, 181 × 168 at 720p)

```
┌ 12 px padding ─────────────────────────┐
│ K2  hue_start                          │  tag DIM 10px/0.12em + name 12.5px 600
│                                        │  8 px gap
│  ◯  0.66                               │  ring 52 square, 11 px gap, value 28px 800
│      s                                 │  unit DIM 10.5px under the value
│                                        │  8 px gap
│ Colour of the bass band, 0-1 …         │  description DESC 11px, wraps to 2 lines
└────────────────────────────────────────┘
```

- **Ring:** centre (26, 26), r = 22, pen width 4.5 (round to 4 below 1.0× scale), butt cap.
  Track full circle in `TRACK`; fill is an arc from 12 o'clock clockwise through
  `360° × setting.fraction()`, i.e. `QPainter.drawArc(rect, 90*16, -int(360*16*frac))`.
  Zero fraction draws nothing (no minimum stub — the ring being empty is information).
- **Hot state** (this knob moved < `HIGHLIGHT_S` = 1.2 s ago): cell fill `CELL_HOT`, ring fill and
  value in `A_RED`, name in `INK`. Nothing else changes, nothing moves.
- **Value text:** `Setting.text()` as today, but split — number in the value line, unit on the
  line below. Integers print without decimals (`27 dB`, `120 ms`), floats to 2 dp.
- **Empty slot** (page has fewer than 8 knobs): tag `K8` in `DIM`, name and value are `—` in
  `EMPTY`, ring track only, no description. It must read as empty, never blank.
- **K1 is reserved** (§4.1): fill `STROBE_CELL`, name `strobe_bpm` in `RESERVED`, ring in
  `RESERVED`, unit line `BPM · RESERVED`. It never changes with page or effect.
- Names up to 17 chars fit at 12.5 px; if a longer name arrives, shrink in 0.5 px steps to 10 px
  then elide right. Never wrap a name.

### 3.2 Pad (16 of them, 132 × 66)

```
┌ 6/9 px padding ───────┐
│ 5                     │  number 10px 700/0.1em, top-left
│                       │
│ STROBE                │  label 14.5px 700, bottom
│ HOLD · 128 BPM        │  state 11px 700/0.08em
└───────────────────────┘
```

Five appearances, all flat fills with a 2 px border:

| Appearance | Fill | Border | Number | Label | State |
|---|---|---|---|---|---|
| Empty | none (`BG`) | `RULE_IN` | `EMPTY` | `—` `EMPTY` | — |
| Idle | `CELL` | `TRACK` | `DIM` | `INK` | `DIM` |
| Selected effect | `A_RED` | `A_RED` | `BG` 65 % | `BG` | `BG` 80 % |
| Toggle on | `B_GREEN` | `B_GREEN` | `BG` 65 % | `BG` | `BG` 80 % |
| Reserved (A5) | `RESERVED_FILL` | `RESERVED` | `RESERVED` | `INK` | `RESERVED` |
| Armed (two-tap) | `CELL_HOT` | `A_RED` | `A_RED` | `INK` | `A_RED` |

Physical order on screen is the hardware order: **pads 5–8 on the top row, 1–4 below**. Bank A and
bank B are both always drawn, at equal weight; identity is carried by the 2 px caption rule above
each grid (`A_RED` / `B_GREEN`), not by dimming one of them — the software cannot know which bank
the controller is on, so it must not imply it. A pressed pad (`model.pads_down`) gets the border
2 px brighter for as long as it is held; no other feedback.

### 3.3 Status item (status strip)

`8 × 8` square + role caption (`CEILING` / `CONTROL`, `DIM` 10.5 px/0.12em) + value (`INK` 12 px
700). Square is `B_GREEN` when connected, `RESERVED` for dry run, `BAD` for an error. The value
text is the link/controller string (`TEENSY · LINKED`, `NO LINK (DRY RUN)`,
`SERIAL ERROR: DEVICE DISCONNECTED`, `NO CONTROLLER (NOT FOUND)`) upper-cased.

Right-aligned in the same strip: the three page segments, 5/9 px padding, 2 px gaps — current page
filled `A_RED` with `BG` text 800, the others `CELL` with `DIM` 600. This is always visible, so
the operator never has to remember where a page cycle lands.

### 3.4 Ceiling display (the reclaimed space)

24 × 8 grid of cells, `grid gap 2`, filling the pane; each cell is one flat `fillRect`. It is a
stand-in for the real ceiling: colour from the effect's own output if the Teensy streams it
(`b` at reduced rate), otherwise from the panel's own copy of band levels. Unlit cells
`DISPLAY_OFF`.

- Repaint at **≤30 Hz**, and only this pane — it is ~700 × 180 px, the largest moving area on the
  screen, and the only one allowed to move continuously.
- It must be removable in one switch (`--display off` / a config flag) without relayout: the pane
  collapses and the reserved block and knob grid keep their sizes. Measure the panel with it on
  and off on the Potato before keeping it (PANEL_PLAN.md pass criteria).
- Above it, in the same pane: the effect name (21 px 800), the preset tag
  (`PRESET · WARM BARS` in `B_GREEN`; `WARM BARS · MODIFIED` in `RESERVED` when
  `model.modified`), and the one-line effect description in `DESC`. The name lives here, not in a
  header — it sits next to the picture of what it is doing.

### 3.5 Key strip

Caption (`KEYS · UNMAPPED, LIGHT AS PLAYED`) + a 20 px bar of 25 equal cells, 2 px gaps. Unmapped:
every cell `#262322`, each C `#3A3634`. A played key lights `INK` for as long as it is held.
When the keys get mapped to hue (see 1c in the concepts file), each cell takes its
hue at 38 % saturation for the lower octave and 62 % for the upper; keep the caption line for the
mapping name.

### 3.6 Message lane

Left half of the bottom bar, width 552. Dormant: `MESSAGES · K1 STROBE RATE AND PAD A5 STROBE ARE
LIVE ON EVERY PAGE` in `DIM` 11.5 px — the lane is never empty, so its 34 px never reflows.
Active: an 8 × 8 square in `A_RED` (or `B_GREEN` for a save, `BAD` for a failure) + the message in
`INK` 11.5 px 700. Messages come from `model.message`; hold for 3 s, then fall back to the dormant
line. One message at a time, no queue, no animation.

### 3.7 Joystick row

Right half of the bottom bar: 4 equal cells, 2 px `RULE_IN` dividers, glyph (`◀ ▶ ▲ ▼`) + label
in `DIM`. While a direction is pushed, fill the cell `CELL_HOT` behind a proportional bar of
width `cell.width × amount` in `TRACK`, and set glyph + label to `INK`. Up/down are proportional;
left/right are triggers and just flash for 150 ms.

---

## 4. Model changes

### 4.1 Reserved strobe controls (pad A5 + K1)

Two controls are always live, whatever effect or knob page is selected, so a manual strobe is
always one movement away.

1. Add to `effect_catalog.json` → `global_params`:

```json
{ "name": "strobe_bpm", "description": "Manual strobe rate",
  "min": 40, "max": 1000, "default": 128, "step": 4, "unit": "BPM" }
```

   Regenerate with `panel/gen_catalog.py` rather than hand-editing if the generator owns the file.

2. `model.py`:

```python
RESERVED_KNOB = 0        # K1, on every page
STROBE_PAD = 4           # bank A pad 5, on every effect page

def page_settings(self, page=None):
    """K1 is the reserved strobe rate; the page's own knobs start at K2."""
    strobe = self.setting("strobe_bpm", "global")
    settings = self.knob_settings(page)
    bank = 0 if page not in (None, self.page) else min(self.knob_bank, self.knob_banks(page) - 1)
    return [strobe] + settings[bank * 7:(bank + 1) * 7]
```

   `knob_banks()` divides by **7**, not 8, for the same reason. `Spectrum bars` has exactly 7
   continuous params, so it still fits one group.

3. `_bank_a()`: pad index `STROBE_PAD` is a momentary strobe — on press send
   `strobe on <bpm>`, on release send `strobe off`; never select an effect. Effects therefore
   occupy bank A pads 1–4 and 6–7, with pad 8 paging (`effect_pads()` must skip index 4 and 7).
   With 12–16 effects this gives 6 per page; `effect_pages()` becomes
   `ceil(len(effects) / 6)`.

### 4.2 Two-tap effect selection

A single pad tap no longer changes the effect — it arms it, and a second tap on the *same* pad
within 5 s commits. Any other pad, or the timeout, cancels.

```python
ARM_S = 5.0

# in __init__
self.armed_effect = None            # (effect_index, armed_at) or None

def _bank_a(self, index):
    ...
    effect = self.effect_pads()[index]
    if effect is None or effect.index == self.effect_index:
        self.armed_effect = None
        return
    now = time.monotonic()
    if self.armed_effect and self.armed_effect[0] == effect.index \
            and now - self.armed_effect[1] <= ARM_S:
        self.armed_effect = None
        self.select_effect(effect.index)
        return
    self.armed_effect = (effect.index, now)
    self.message = f"tap pad {index + 1} again for {effect.name}"
    self._emit("pads")

def arm_remaining(self):
    if not self.armed_effect:
        return None
    left = ARM_S - (time.monotonic() - self.armed_effect[1])
    return left if left > 0 else None
```

- The **joystick** keeps single-action prev/next (it is already a deliberate push, and the operator
  is watching the ceiling) — do not arm it.
- The armed pad paints in the armed appearance (§3.2) with its state line showing
  `TAP AGAIN · 3.4 s`, counted down at 4 Hz — one pad repaint per tick, nothing else.
- The message lane shows `TAP PAD 2 AGAIN FOR BASS RIPPLE` plus a countdown bar (width
  `remaining / ARM_S`) in `A_RED`.
- The ceiling keeps running the current effect until the commit; the display pane says so
  (`STILL SHOWING THE LIVE EFFECT UNTIL CONFIRMED`).
- Expiry has to repaint the pad and the lane once: extend the existing 250 ms `_refresh` tick to
  clear `armed_effect` and emit `pads` when `arm_remaining()` returns `None`.

### 4.3 Bank B labels

`KNOB_PAGE_PAD` (B7) shows its **destination**, not its current value:
`f"page\n→ {PAGES[(PAGES.index(self.page) + 1) % 3].upper()}"`. A blind cycle becomes a
predictable tap.

`NEXT_PAGE_PAD` (B8) is a **third preset slot** whenever the current page fits in one knob group
and one toggle page, and reverts to `GROUP 2/2` paging when it does not:

```python
def b8_role(self):
    return "page" if self.knob_banks() > 1 or self.toggle_pages() > 1 else "preset"
```

`PRESET_PADS` becomes `(4, 5, 7)` when `b8_role() == "preset"`; `PRESET_SLOTS` follows. The pad
label always states which role it currently has, so the operator never guesses.

---

## 5. Repaint discipline

Keep the existing dirty-set + 30 Hz flush from `ui.py`; the design is built so that every frequent
change is confined to one small widget:

| Event | Repaints | Area at 720p |
|---|---|---|
| Knob turned | that knob cell | 181 × 168 |
| Highlight expiry (1.2 s) | that knob cell, once | 181 × 168 |
| Pad pressed / toggled / armed | that pad | 132 × 66 |
| Arm countdown (4 Hz) | armed pad + message lane | 132 × 66 + 552 × 34 |
| Joystick | one joystick cell | 181 × 34 |
| Effect selected | both pad grids, knob grid, display pane header | most of the screen, once |
| Page changed | knob grid, bank B grid, status segments | ~2/3, once |
| Ceiling display (≤30 Hz) | display pane only | ~700 × 180 |
| Status text | status strip | 1280 × 34 |

Full-window repaints happen only on resize. Nothing else may repaint on a timer: the status strip
keeps the existing "compare a state tuple, repaint only on change" guard (it cost 14 % of a core
when it repainted unconditionally). No transitions, gradients, shadows or translucency anywhere —
a state change is a colour change, applied on the next flush.

Burn-in: the display pane and the message lane are the only large persistent bright areas, and
both are mostly dark. Do not add a static bright field.

---

## 6. Scaling to other resolutions

One factor `s = height / 720`, applied to every px value in this document, with two rules: round
rule widths and gaps to even integers (minimum 2), and round font pixel sizes to integers with a
floor of 10 px. Column widths are proportions, not constants: left column `552/1280 = 43.1 %`,
knob grid rows `168/720 = 23.3 %` each. No layout reflows between 720p and 1080p — the same cells
get bigger.

Below 600 px high, degrade in this order: (1) drop knob descriptions, (2) drop the key strip,
(3) drop the ceiling display, (4) drop the reserved block. Never drop a value, a pad label or a
status item.

---

## 7. States to implement and check

| State | What must be true |
|---|---|
| Resting, effect page, all connected | Both status squares green, EFFECT segment filled, K1 amber, pad A5 amber, pad A1 red-filled, message lane dormant |
| Knob just turned | Exactly one knob cell in `CELL_HOT` with red ring + value; reverts after 1.2 s; message lane names the change (`K4 SATURATION · 0.90 → 0.94`) |
| Effect armed (two-tap) | Armed pad outlined red with live countdown, lane countdown bar, no change to the display or the knob values |
| Sound page | SOUND segment filled, K1 still `strobe_bpm`, K2–K6 = range/gamma/attack/release/normtime, K7–K8 empty, bank B toggle row shows `norm` only |
| Sparse effect (Sparkle) | K2–K6 filled, K7–K8 empty dashes, all four bank B toggle pads empty — reads sparse, not broken |
| Trouble | Both status squares `BAD` with the real error strings; everything else unchanged and still readable — a dead link must not restyle the panel |
| More knobs than fit | B8 shows `GROUP 2/2`, knob grid shows group 2, status segment unchanged |

Checks to add to `panel_check.py` (headless, no Qt): `page_settings()[0].name == "strobe_bpm"` on
every page; a single bank A tap does not change `effect_index` but sets `armed_effect`; a second
tap within `ARM_S` does; a tap after `ARM_S` re-arms instead of switching; `b8_role()` flips with
a 10-param effect; pad A5 press/release emits strobe commands and never an effect change.
Add a `--screenshot` run per state in §7 and diff against the artboards.

---

## 8. Open items for the implementer

1. **Strobe protocol.** `strobe on <bpm>` / `strobe off` do not exist in the Teensy protocol yet
   (PANEL_PLAN.md §protocol). Until they do, drive it as `set strobe_bpm` + `set strobe 1|0`.
2. **Display source.** The ceiling display needs either the reduced-rate `b` band stream or a
   local copy of the effect's output. Until one exists, draw it from the panel's last band levels
   and mark it clearly as a stand-in.
3. **Preset slot 3** changes the file naming (`slot3.json`) — harmless, but the simulator's preset
   folder convention should stay compatible.
4. **Arm window.** 5 s per the brief owner; if it feels long in use, 3 s is the next value to try.
   It is one constant (`ARM_S`).


## 2026-12 rebuild notes

- The reserved block is now the **LiveBlock**: tempo from the kicks (median interval, a skipped
  kick counts as two beats), a kick lamp and count, bass level, the ceiling's colour, effect and
  brightness, and the room lighting at a glance. It reads the `# dmx` cue lines through
  `panel/live.py` (`link.on_live`), so it needs no new firmware command and works without DMX.
- `paint_pad` and `paint_knob` are module functions shared with the Room lighting page
  (`dmx/widgets.py`), so both pages are one component set.
- A painted **ModeBar** at the bottom says whether the MPK drives the ceiling or the room
  (B7+B8 / F8); the status strip shows `ROOM · <page>` while the room page is up.

## 2026-12-08 party DMX

- The LiveBlock (kick counter) and the still preview grid are gone. Bottom left is **RoomStatus**:
  the room look in big type, Rainbow/Strobe/Blackout/Auto badges, brightness (mod wheel), adapter
  state, phone address, setup PIN and tempo. Bottom right is the **EffectLine** (effect name,
  preset, description, armed target) over the **FixturePanel**: one tile per fixture in its live
  colour and level, grouped Wash / Beams / Effects.
- With `--dmx`, Bank B shows the room looks (`Room.pad_states()`); while A8 is held it shows the
  ceiling's Bank B again and the caption says CEILING EXTRAS. The ModeBar, F8/F9 and the room
  dialog are gone: the room has no mode to switch into.
