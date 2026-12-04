# DMX integration design draft

Status: design reference, 2026-11-02. A first implementation now exists; see
[DMX setup and usage](dmx/README.md). The design below includes later extensions.
The initial implementation retains the existing panel serial owner and adds a separate
DMX worker, rather than moving serial ownership into a new service. It uses opt-in
cue polling; shared beat-phase movement, crossfades, fog and scanner maintenance
commands remain future work. Deployment/image settings are unchanged.

## Scope and intended experience

Extend the existing Le Potato control panel to coordinate four seven-channel RGB
PAR lights and two Martin Roboscan 518 scanners with the LED ceiling. Keep audio
analysis and strip rendering on the Teensy. Add fixture control on the Potato,
using OLA and the existing Jhoinrch USB-DMX adapter (Amazon ASIN B0D5YN6PMG), subject
to a hardware compatibility test. Support additional fixture profiles and fog later.

Everyday operation should use named scenes, colors, intensity, and movement controls.
DMX channel numbers belong in setup and diagnostics, not the performance workflow.
The ceiling must continue operating if DMX output or the Potato fails.

Confirmed by the owner: four PARs, two Martin Roboscan 518s, and the PAR channel
functions below. The scanner mapping proposed here is from Martin's RoboScan Pro
518 documentation; confirm the units' exact revision and active mode before output.

## Initial patch: one universe

Addresses are one-based. Use OLA universe 1. Names describe proposed positions and
can be changed after installation. Physical cable order does not determine addresses.

| Fixture | Profile | Start address | Occupied addresses |
| --- | --- | ---: | --- |
| PAR 1 | Generic RGB + dimmer, 7ch | 1 | 1-7 |
| PAR 2 | Generic RGB + dimmer, 7ch | 8 | 8-14 |
| PAR 3 | Generic RGB + dimmer, 7ch | 15 | 15-21 |
| PAR 4 | Generic RGB + dimmer, 7ch | 22 | 22-28 |
| Scanner left | Roboscan 518, proposed Mode 3 | 101 | 101-109 |
| Scanner right | Roboscan 518, proposed Mode 3 | 110 | 110-118 |

This uses 46 of 512 channels. Addresses 29-100 and 119-512 remain unassigned.
Reserve space for expansion without giving future, unknown fixtures active profiles.
Each fixture receives its own address so grouping, alternation, and mirrored motion
remain software choices. Validate overlaps and universe bounds before accepting edits.

## PAR profile

This corrects the earlier conversation's provisional mapping: channel 5 is strobe,
and channel 6 is macro/function selection.

| Relative channel | Function | Proposed use |
| ---: | --- | --- |
| 1 | Master dimmer, dark to bright | Overall intensity, envelopes and blackout |
| 2 | Red dimmer | Palette or manual RGB |
| 3 | Green dimmer | Palette or manual RGB |
| 4 | Blue dimmer | Palette or manual RGB |
| 5 | General strobe, slow to fast | Verified off value in normal scenes |
| 6 | Macro/function selection | Verified manual RGB value in normal scenes |
| 7 | Function/strobe speed associated with macros | Verified inactive value in normal scenes |

Map normalized brightness and RGB to 0-255. Preserve color ratios when applying
brightness; apply each master exactly once. Support per-fixture brightness and color
trim because the PARs and strips will not necessarily look identical at equal RGB.

The function names are owner-supplied. Exact channel 5-7 ranges are not established
by this draft. Store their off/manual values as unresolved until checked, and prevent
live activation of an unverified profile. Do not guess that zero disables everything.
Use software dimmer envelopes for synchronized pulses; leave built-in sound and
macro programs disabled for normal operation. Hardware strobe remains optional.

## Scanner profile

Target Mode 3: nine channels, 16-bit pan/tilt, tracking. Martin also documents
seven-channel Mode 1 and nine-channel Mode 2; those require different profiles.

| Relative channel | Mode 3 function |
| ---: | --- |
| 1 | Strobe / stand-alone / reset / lamp commands |
| 2 | Mechanical dimmer |
| 3 | Color wheel |
| 4 | Gobo selection and rotation |
| 5 | Effects wheel |
| 6 | Pan coarse |
| 7 | Pan fine |
| 8 | Tilt coarse |
| 9 | Tilt fine |

Source: [Martin user manual, DMX protocol appendix](https://www.martin.com/en-US/site_elements/user-manual-eef00dc0-97e5-4492-a909-793a00b34952).
Confirm exact value tables and the applicable lamp-command correction before encoding
them. Martin lists a lamp on/off erratum on its
[product downloads page](https://www.martin.com/en-US/products/roboscan-pro-518).

Expose named colors, gobos, positions, and motion patterns. Map ceiling colors to a
curated nearest wheel color; use hysteresis and minimum dwell time to avoid constant
wheel changes. Do not interpolate across color, gobo, or command ranges as if they
were continuous RGB channels. Encode mechanical dimming using its actual value curve.

Commission each scanner with inversion, center, pan/tilt limits, movement speed limits,
and named positions. Patterns operate inside that calibrated envelope. Blackout closes
the beam while retaining position; it does not reset the fixture or switch off its lamp.
Lamp on/off and reset are explicit maintenance actions, excluded from scene interpolation,
randomization, reconnect replay, and ordinary MIDI controls.

Factory Martin polarity differs from standard DMX. Verify whether these units have
been modified. For original wiring, use the documented pin-2/pin-3 reversal at the
standard/Martin boundary, normal cables between scanners, and a 120-ohm terminator
at the chain end. Reverse again if returning to standard-polarity fixtures. See the
installation section of the Martin manual.

Proposed chain: USB-DMX -> four PARs -> polarity adapter -> two scanners -> terminator.

## Architecture and synchronization

```text
Audio -> Teensy: shared analysis + strip effects -> LED ceiling
             | timestamped cues / authoritative show state
             v
Panel + MIDI -> local control bridge -> DMX scene engine -> OLA -> USB-DMX -> fixtures
             | ceiling commands
             +---------------------> Teensy
```

OLA's [FTDI plugin](https://docs.openlighting.org/ola/conf/ola-ftdidmx.conf.html)
supports host-timed Open DMX-style adapters. FT232R identification alone does not
prove compatibility with this specific cable. Start at 30 DMX frames/s, test under
normal workload, and consider 40 only after measurements. Keep the output backend
replaceable so a buffered USB interface or network DMX output can be added later.

Use a separate local service for the control bridge and DMX engine. It owns the sole
Teensy serial connection; the panel talks to it over local IPC. Reuse the existing link
and reconciliation logic rather than letting two processes open the same serial port.
OLA remains the hardware-output service. UI redraws must not schedule DMX frames.

The current panel sends `q` to suppress streaming. Add an opt-in, versioned cue protocol
and matching parser; preserve existing commands and the BND1 diagnostic format.
Include device boot/session ID, monotonic timestamp, sequence number, audio energy,
hit counters with recent timestamps, active effect/palette, and relevant manual state.
Latch events at analysis time: sampling a one-frame boolean at 30 Hz would lose hits.
Use latest-value semantics for continuous state and bounded, deduplicated events for hits.
Never block audio or strip rendering on USB telemetry; bound bandwidth and drop stale
telemetry rather than delaying the Teensy.

Stage one synchronization follows actual kick/onset cues and active palette. Stage two
adds an authoritative shared beat phase/beat count for multi-beat movement. Current
BeatClock instances are effect-local; sending only BPM is insufficient for phase lock.
Choose and document a shared-clock integration before migrating participating effects.
Do not claim automatic tempo detection from the existing manually set BPM clock.

Map device time to host monotonic time, detect reboot/wrap, and reset synchronization
on a new session. Interpolate continuous motion between updates. Measure cue-to-light
latency and jitter; exact simultaneous strip/fixture flashes are not guaranteed by DMX.
Do not replay old musical triggers after reconnect. Native fixture strobes are not
assumed phase-locked; software pulses must respect the tested DMX refresh rate.

## User interface and scenes

Add a Fixtures setup page and a Room performance page within the current panel.
Keep existing ceiling controls and MIDI bindings intact by default. Fixture controls
use a clearly labeled page/bank, with mappings reviewed against the current MPK map.

Setup provides profile/mode selection, address, name, group, individual identify/test,
brightness trim, scanner aiming, and visible connection/verification status. Address
changes update the old range to its profile-defined inactive state before releasing it.

Performance controls: scene, room intensity, PAR intensity, scanner intensity,
follow-ceiling/fixed color, pulse amount, movement pattern/size/rate, and blackout.
Groups include all PARs, alternating PAR pairs, both scanners, and individual fixtures.

| Scene | Ceiling | PARs | Scanners |
| --- | --- | --- | --- |
| Ambient | Selected gentle effect | Steady matching wash | Fixed position or closed beam |
| Groove | Selected rhythmic effect | Kick pulse | Slow mirrored sweep |
| Chase | Selected chase effect | Four-fixture sequence | Beat-stepped saved positions |
| Build | Selected effect with saved settings | Increasing pulse intensity | Increasing bounded motion |
| Blackout | Explicit ceiling blackout action | Dimmer off | Beam closed, position retained |

These are proposed presets, not claims about existing automatic build detection.
Scene recall stores ceiling settings, fixture behaviors, group levels and transition
times; it never contains lamp/reset commands. Preserve the pre-blackout scene for an
explicit restore. A room master multiplies group/fixture levels without overwriting
their saved values. Manual overrides remain visible and clearable.

## State, failures, and startup

- Persist a versioned patch, validated profiles, calibration, and scenes. Keep live
  output authorization, held strobe, and future fog arming transient.
- Retain the project's established ceiling/panel reconciliation semantics. Reconnecting
  DMX must not overwrite an already running ceiling with stale scene settings.
- Start DMX in a verified dark state. No automatic lamp strike, reset, fog, or strobe.
- On stale audio cues, decay reactive envelopes and stop generating new hit events.
  Static scenes can remain active; show a stale-cue indication.
- On panel heartbeat loss, clear held actions and transition to the configured dark
  state while the control service remains available. On service shutdown, send that
  state before closing output when possible.
- A process crash, USB disconnect, or power loss may prevent any final frame; fixtures
  may retain their last look. Software cannot guarantee blackout after physical loss.
  Test and record each fixture's DMX-loss behavior and OLA's retained-output behavior.
- Require explicit resume after output reconnection. Never replay queued maintenance
  commands. Keep output and cue status separately visible.

Future fog support needs a fixture-specific off value, explicit arm, bounded burst,
cooldown, maximum output, and stop action. It stays disarmed after restart/reconnect
and is excluded from automatic music reactions by default.

## Proposed code organization

| Location | Responsibility |
| --- | --- |
| `Control/dmx/profiles/` | Versioned fixture definitions and verification metadata |
| `Control/dmx/patch.py` | Address validation, groups, calibration |
| `Control/dmx/engine.py` | Scene evaluation, envelopes, motion, channel assembly |
| `Control/dmx/output.py` | OLA backend and recording/null backend |
| `Control/dmx/service.py` | Serial ownership, IPC, scheduling, heartbeat handling |
| `Control/panel/` | Setup/performance UI and service client |
| `Visualizer/Visualizer.ino`, `effects/src/lc/` | Cue export and subsequent shared timing |
| `sim/` | Matching telemetry and fixture preview/test sources |
| `Control/deploy/` | Optional service installation and OLA configuration |

These paths are proposed, not implemented. Keep configuration separate from generated
catalogs. Introduce deployment changes as a later opt-in update, coordinated with the
ongoing hardware/SD-image work. Verify OLA and Python binding availability on the actual
ARM64 distribution before pinning package names or provisioning changes.

## Delivery stages and acceptance criteria

1. **Adapter and fixture commissioning.** Detect the USB device, verify OLA output
   with one PAR, record manual/strobe-off values, then verify scanner mode, revision,
   polarity, dimmer and aiming. Record actual observations rather than inferred support.
2. **Offline engine and profiles.** Build the patch validator, null output and preview.
   Test overlaps, bounds, coarse/fine encoding, dimmer endpoints, command exclusion,
   scene transitions, and blackout without energizing fixtures.
3. **Static integrated control.** Add service/IPC, fixture setup, group controls and
   saved scenes. Verify reconnect ownership and all six fixtures independently.
4. **Musical synchronization.** Implement versioned telemetry in firmware and simulator;
   test missed/duplicate events, reboot, stale data, and palette changes. Add beat-phase
   movement after shared-clock work. Measure physical alignment and jitter.
5. **Deployment and endurance.** Install optional services on the Potato. Exercise MIDI,
   UI, serial and DMX together; test unplug/replug and process failures. Confirm strip
   rendering remains unaffected and no maintenance commands are emitted accidentally.

For panel/link changes run the existing panel, simulator-link, and state/reconnect
checks. Firmware/effects changes require the Teensy compile check and applicable
effect checks. Hardware acceptance requires a sustained six-fixture run, observed
smooth fades/movement, and recorded startup, blackout and disconnect behavior.

## References and unresolved details

- [Adapter supplied by owner](https://www.amazon.com/dp/B0D5YN6PMG): Linux/OLA operation
  and isolation remain unverified.
- Owner-supplied PAR profile and supporting links:
  [Pioneer DJ forum](https://forums.pioneerdj.com/hc/en-us/community/posts/900001398543-PAR-LED-18x3w-RGB-7-Channel),
  [CL007 document](https://www.studocu.com/latam/document/universidad-valle-del-momboy/introduccion-al-css/manual-big-dipper-cl007/107506214).
  These do not establish an exact model match; use the supplied channel functions as
  the draft specification and verify value ranges on the actual fixtures.
- [Martin product/manual downloads](https://www.martin.com/en-US/products/roboscan-pro-518):
  verify each scanner's mode, firmware/protocol revision, lamp erratum and wiring.
- [OLA FTDI plugin](https://docs.openlighting.org/ola/conf/ola-ftdidmx.conf.html) and
  [Python API](https://www.openlighting.org/ola/developer-documentation/python-api/).
- Installation positions, aiming limits, desired default scene, and performance MIDI
  bindings remain configurable decisions; they do not block offline development.
