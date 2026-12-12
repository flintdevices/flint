# Device Finder — design spec

Date: 2026-12-11
Status: approved, ready for implementation plan

## Problem

Flint has no way to physically locate a specific Wi-Fi device (a hidden
camera, a rogue AP, an unknown client plugged into your own network) by
walking toward it. The Flipper One's "Wi-Fi analyzer" flow was used as the
reference: list networks (including hidden ones) → list the devices
connected to a chosen network → pick one → get real-time proximity feedback
(beeping faster as RSSI improves), like a metal detector.

This is for authorized use only: locating your own hardware, or testing a
network you own or are authorized to test (AGENTS.md).

## Out of scope

**Radio Detector** (raw RF energy per 2.4 GHz channel, no packet decoding,
seen on the Flipper as a spectrum/waterfall view with a directional-antenna
workflow) is a separate, harder feature. The CYW43439 Wi-Fi chip on
CardputerZero has no HAL-confirmed API for per-channel raw energy /
channel-busy-time today — it needs a real-hardware spike before it can be
designed. It is **not** part of this spec; an issue is opened for it
separately once this spec is implemented.

## Scope of this change

1. New tool `tools/wifi/device_finder.py` ("Device Finder").
2. New shared module `tools/wifi/_airodump.py`: airodump-ng CSV parsing and
   OUI lookup, extracted from `tools/wifi/station_scan.py` (behavior
   unchanged there — pure refactor).
3. **Discontinue** `tools/wifi/sigmon.py` ("Signal Monitor"). Its one job —
   graph a Wi-Fi target's RSSI over time — is superseded by Device Finder's
   "Hunt" screen, which does the same thing plus manual target selection,
   hidden-network support, and audio feedback. Keeping both would mean two
   tools tracking Wi-Fi RSSI over time through two different mechanisms.
4. One-line fix in `tools/wifi/wifi_scan.py`: render `<hidden>` instead of a
   blank string for an AP with an empty SSID (same label convention the
   airodump parser already uses). Found while working the hidden-network
   path; small enough to bundle rather than file separately.

## Why passive monitor mode, not active scan

The Flipper's flow sends no probe requests — it listens for beacon and
data frames in monitor mode (passive), which is how it sees hidden
networks' BSSID/channel/encryption (SSID field empty) and their clients'
traffic without ever associating. flint's `station_scan.py` already does
exactly this via `airodump-ng` in monitor mode, writing a CSV with two
sections: APs (from beacons) and clients (from data frames, matched to
their AP by BSSID). Device Finder reuses that mechanism for its whole
lifecycle instead of mixing it with `ctx.hal.wifi_scan()` (which is an
active `iw scan` — sends probe requests, and would require flipping the
interface between managed and monitor mid-flow).

## Architecture

```
tools/wifi/_airodump.py        <- extracted: _parse_airodump_csv, _oui_lookup
tools/wifi/station_scan.py     <- imports from _airodump.py (no behavior change)
tools/wifi/device_finder.py    <- new tool, imports from _airodump.py
```

`DeviceFinder` is one `@flint_tool` using `NavigationMixin`, same pattern as
`StationScanTool`. One monitor-mode interface + one `airodump-ng` subprocess
for the tool's entire lifetime (started in `init()`, torn down in
`deinit()`), writing CSV to `/tmp/flint_devfinder*.csv`.

### State machine (`_nav_init` states)

```
"networks"  -- OK --------------> "clients"
            -- KEY1 (Hunt) ------> "hunt" (target = the AP itself)
"clients"   -- OK --------------> "hunt" (target = the chosen client MAC)
"hunt"      -- ESC --------------> back to the screen that opened it
```

`ESC` from "networks" exits the tool (tears down monitor mode).

### Screen: Networks

- Reads the CSV's AP section (`aps: dict[bssid, {essid, channel, encryption}]`).
- `ScrollableTable`: BSSID, ESSID (`<hidden>` when empty, same convention as
  the parser already uses), channel, encryption. Sorted by first-seen order
  (airodump doesn't give RSSI for APs mid-sweep the way `iw scan` does —
  only channel hop count — so no RSSI column here; RSSI only becomes
  meaningful once the Hunt screen focuses on one target and polls faster).
- Action bar: `OK` → Clients, `KEY1` "Hunt" → Hunt screen with the AP as
  target.
- Empty state: "No networks found yet — scanning…" (monitor mode channel
  hopping takes a few seconds to see everything; not a dead end).

### Screen: Clients

- Reads the CSV's client section filtered to `bssid == selected AP's bssid`.
- Reuses `station_scan.py`'s column layout (MAC, vendor via `_oui_lookup`,
  power, packets) minus the AP/ESSID column (redundant — already filtered
  to one AP).
- Action bar: `OK` → Hunt screen with this client's MAC as target. `ESC` →
  back to Networks (stays in the same monitor session, no restart).
- Empty state: "No devices connected to this network yet" (guidance, not a
  dead end — per the rich-visuals product requirement) with a `KEY1`
  "Hunt network" shortcut as a fallback (in case the device IS the AP, not
  a client of it, and the user drilled into Clients before realizing that).

### Screen: Hunt

- Same CSV, same subprocess — no new monitor-mode session. Only change:
  re-invokes/updates airodump with `--write-interval 1` the moment Hunt is
  entered (the default 5 s cadence is too slow for "beeps noticeably faster
  as I get closer"); Networks/Clients don't need that cadence.
- A dedicated reader thread looks up the current RSSI for the target MAC
  every tick:
  - AP target → `aps[bssid]` section (airodump keeps a rolling power
    figure as part of the AP line, distinct from the per-client power used
    for clients — verify the exact CSV field during implementation; the
    existing station_scan parser only captures AP `essid`/`channel`/
    `encryption` today, so this needs a small addition in `_airodump.py`,
    not a new mechanism).
  - Client target → `clients` section, `power` field already parsed.
  - No reading seen for >5 s → treat as "no signal" (weakest beep, no
    crash, no spinner-forever).
- A separate beeper thread owns the audio: compute the next interval/pitch
  from the latest RSSI (see mapping below), call `ctx.hal.sound_beep(freq,
  duration)` (blocking — the whole point of its own thread), then sleep any
  remainder of the interval before looping. Started in Hunt's screen-enter,
  stopped on `ESC` out of Hunt (not on tool `deinit` only — going back to
  Clients/Networks must silence it).
- Visuals: `SignalMeter` (WEAK/FAIR/STRONG word, not a bare dBm number) as
  the primary read, `RadarPulse` animated at the same cadence as the beep
  (so the screen alone — no audio — still communicates "getting
  closer/colder"), big "FOUND" state text at the top end of the range.
  `TAB` toggles a secondary `LineChart` view of recent RSSI samples
  (migrated from `sigmon.py` — same widget, same ring-buffer-of-samples
  idea) for anyone who wants the trend instead of/alongside the audio.

#### RSSI → beep mapping (pure function, unit-testable without threads)

Linear interpolation, clamped:

| RSSI | Interval between beeps | Tone |
|---|---|---|
| ≤ -90 dBm (or no reading) | 1.4 s | 700 Hz |
| -60 dBm | ~0.5 s | ~1100 Hz |
| ≥ -35 dBm | ~0.12 s ("FOUND") | 1800 Hz |

```python
def rssi_to_beep(rssi: int | None) -> tuple[float, int]:
    """-> (interval_seconds, freq_hz)"""
```

### Error handling

- No monitor-capable interface / helper failure → same `MonitorGate` pattern
  as `station_scan.py` (shows a guided alert, not a stack trace).
- Target disappears from the CSV entirely (left the area, powered off) →
  Hunt screen falls back to the "no signal" beep cadence rather than
  freezing on the last known value.

## Testing

- `tests/test_device_finder.py`: registry contract (`init`/`deinit`/
  `render`/`on_key` per `tools/CLAUDE.md`), state transitions between the
  three screens (mocked CSV fixtures, same approach as
  `tests/test_station_scan.py`), and the pure `rssi_to_beep` mapping
  (table-driven, no threads/mocking needed).
- `tests/test_airodump.py`: the extracted parser, migrated from the
  relevant cases currently in `tests/test_station_scan.py` (parser tests
  move with the code; `station_scan`-specific tests stay put and now import
  from `_airodump`).
- Delete `tests/test_sigmon.py` along with `tools/wifi/sigmon.py`.
- `tests/test_wifi_scan.py`: one new case for the `<hidden>` render fix.

## Migration / cleanup checklist (sigmon removal)

- Delete `tools/wifi/sigmon.py`, `tests/test_sigmon.py`.
- `README.md`: remove the `sigmon` row, add `device_finder`.
- `docs/roadmap-features.md`: update the "Real-time RSSI Monitor" row to
  point at `tools/wifi/device_finder.py` (superseded, not dropped).
- `tools/scripts/capture_screenshots.py`: replace the `_TO_SIGMON` nav
  helper and its screenshot tags with a Device Finder equivalent.
- `CHANGELOG`/release notes: call out the replacement explicitly (tool
  removed, not just added) per the project's PR-description convention of
  listing every tool directly or indirectly affected.

## Tools affected (for the eventual PR description)

- **Directly**: `tools/wifi/device_finder.py` (new), `tools/wifi/sigmon.py`
  (removed), `tools/wifi/station_scan.py` (refactor import only),
  `tools/wifi/wifi_scan.py` (one-line render fix).
- **Indirectly**: none beyond the above — no HAL, pixie widget, or
  `flint/ui/` changes are needed; `sound_beep`, `wifi_monitor_mode`,
  `SignalMeter`, `RadarPulse`, `LineChart`, `ScrollableTable`, and
  `NavigationMixin` are all used as they exist today.

## Follow-up (not in this spec)

Open a GitHub issue in `flintdevices/issues-internal` for the Radio
Detector (2.4 GHz raw-energy spectrum view): needs a real-hardware spike on
the CYW43439 to determine whether any channel-busy/noise-level API exists
before it can be designed.
