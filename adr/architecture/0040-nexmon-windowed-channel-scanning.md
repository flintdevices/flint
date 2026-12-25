# ADR-0040

Title: Onboard Nexmon channel scans use bounded capture windows
Status: Accepted
Category: Architecture
Tags: [wifi, nexmon, monitor-mode, reliability, sdio]
Keywords: CYW43439, chanspec, channel hop, beacon capture, brcmf_proto_bcdc_msg -110
Summary: Onboard scans set a channel only between bounded beacon captures. Each
capture lasts 2 seconds and is followed by a 3-second settle before the next
channel change. Each window uses a non-promiscuous HAL packet socket that is
closed before the settle and next channel change.
Related: ADR-0033 (Nexmon monitor mode), ADR-0036 (radio and monitor coupling),
ADR-0038 (bounded Nexmon helper processes)
Date: 2026-12-13

---

## Context

Continuous channel hopping while Scapy held a beacon-capture socket eventually
wedged the CYW43439 SDIO bus on `cpz`. In a rendering Device Finder
reproduction, 185 channel changes succeeded; the 186th helper call, setting
channel 11, timed out after about 3 seconds. The kernel logged
`brcmf_proto_bcdc_msg failed w/status -110` during that call. No RSSI poll or
other Nexmon helper call was active. Earlier 90-second CLI scans had passed,
showing the failure is intermittent.

The Nexmon helper documents that changing chanspec within about 3 seconds of a
capture ending can also wedge SDIO. Serializing helper processes does not
prevent the firmware-level failure when a channel change occurs during an
active capture.

## Decision

Onboard beacon consumers use one shared windowed sweep:

1. Set one of channels 1, 6, or 11.
2. Capture beacons for a bounded 2-second window.
3. Wait the full 3-second post-capture settle interval.
4. Advance to the next channel and repeat until stopped.

The final settle also completes when stopping, so monitor mode is not toggled
off immediately after a capture. Device Finder, Beacon Monitor, and Evil Twin
Detect share this onboard sweep. USB-dongle scanning remains unchanged.

### Amendment — 2026-12-14: persistent capture socket

A cold-start run showed two successful 2-second Scapy windows, followed about
0.5 seconds after the second window by `BRCMF_C_SET_PROMISC failed, err=-110`,
before the next channel change. Scapy's ordinary `sniff()` opens and closes its
packet socket for each call; that repeatedly toggles promiscuous mode on the
onboard interface.

Two later hardware runs kept a socket open across windows. With Scapy's
default `promisc=True`, one promiscuous-mode entry/exit occurred and
`nexutil -k6` timed out after about 53 seconds, without a kernel `-110`. Setting
`promisc=False` prevented the kernel promiscuous-mode events, but the channel
timeout still occurred. This points to the open packet socket itself, rather
than only promiscuous membership, as a possible conflict with chanspec changes.
The sweep now opens a non-promiscuous HAL socket for one 2-second window, closes
it, waits the existing 3-second settle, then changes channel. This latest
approach still needs user-coordinated hardware verification.

### Amendment — 2026-12-14: hop cap after a reproduced wedge on the per-window design

A fresh-boot `cpz` run with the per-window + 3-second-settle design still
reproduced the failure: `nexutil channel 1 timed out after 3 seconds`, with
no kernel `brcmfmac -110`, SDIO, or MMC log at all. A follow-up read-only
`flint-nexmon-toggle status` probe (no mode or channel change) also timed
out, showing the firmware's command path was fully dead, not just slow to
accept a chanspec change — matching the user's report that only a reboot
restores it. This is the fourth distinct mitigation (plain Scapy sockets,
persistent `promisc=True`, persistent `promisc=False`, the current per-window
design) to hit this same class of failure, and none of them produces a
matching kernel-level error to debug further.

Because the wedge is intermittent and not reliably tied to a fixed channel,
hop count, or settle duration (an earlier 12-13 run completed 116 channel
changes over 10 minutes with no failure), no in-session retry or timing
change can be proven to prevent it, and none can recover from it once the
firmware's command path is dead. The only available lever is reducing how
many chanspec IOCTLs a single sweep issues:

- `_POST_CAPTURE_SETTLE_S` increased from 3.0 to 5.0 seconds.
- A new `_MAX_CHANNEL_CHANGES_PER_SWEEP` (60) caps chanspec changes per
  sweep. Once reached, the sweep stops hopping and keeps listening on the
  last channel set, with no further `nexutil channel` calls or settle waits,
  for the rest of that tool session.

This remains a mitigation, not a fix: a session can still hit the wedge
before reaching the cap, and `exit_monitor_mode()` (`nexutil -m0`) itself can
time out afterward, which the caller already tolerates (`DeviceFinder.deinit`
swallows that exception). Recovery from an actual wedge still requires a
device reboot.

### Amendment — 2026-12-15: root cause found and fixed upstream; mitigations reverted

The 5-second settle, the 60-change hop cap, and the `ctx.ui_fps_cap` render-loop
throttle (added across the two amendments above) were all timing mitigations
for a wedge that turned out to have nothing to do with timing. Root-caused on
real hardware: `wl_monitor_hook()` in the nexmon firmware patch
(`flintdevices/nexmon`, `patches/bcm43439a0/7_95_49_2271bb6/nexmon/src/monitormode.c`)
ran the issue #180/#181 diagnostic chain-walk unconditionally on every
received frame, in every monitor submode — including `MONITOR_IEEE80211`
(`-m1`), the only mode flint ever uses. That walk dereferences ROM-adjacent
structures the file's own #180 comment already documented as capable of
hanging the firmware on a bad read; running it on every passively-received
frame turned a rare diagnostic risk into a traffic-dependent hang. Fixed
upstream by gating the block to `MONITOR_RADIOTAP` (`flintdevices/nexmon@0cc66be0`,
never used by flint) — see `flintdevices/issues-internal#184` for the full
investigation.

Validated on `cpz`: a 7.5-minute headless `flint-cli` run and an ~8-minute
real on-device-UI run (actual navigation to Device Finder, not the CLI path),
both clean, the second finding 5 real networks with normal channel hopping.
One post-fix real-UI attempt did still wedge with a real kernel `-110`, but
that run's test methodology was flawed (see the issue); a corrected repeat of
the same real-UI path was clean for the full ~8 minutes.

With the actual cause fixed, the three timing mitigations are no longer
needed and have been reverted in `tools/wifi/_iface.py`:

- `_POST_CAPTURE_SETTLE_S` back to its original `3.0` (from `5.0`).
- `_MAX_CHANNEL_CHANGES_PER_SWEEP` removed — sweeps hop indefinitely again.
- The `ctx.ui_fps_cap` throttle during the sweep removed.

The design is otherwise unchanged: one shared channel at a time, a bounded
2-second capture window, the 3-second settle before the next channel change.

## Consequences

- No onboard channel change is issued while a beacon capture window is open.
- Each 2-second capture uses a non-promiscuous packet socket that is closed
  before the 3-second settle and the next channel change.
- A complete three-channel cycle takes approximately 15 seconds. Networks
  discovered in earlier windows remain visible while later channels are
  scanned.
- Stop/exit can take up to 5 seconds for the active capture and settle to end
  before monitor mode is disabled.
- Channel-setting failures still stop the sweep and reach the tool's error
  state; the 3-second helper deadline remains the bounded failure path.
- The design reduces the observed unsafe overlap but cannot guarantee the
  proprietary firmware is free from other SDIO failure modes; hardware
  verification remains required.

## Alternatives considered

1. **Keep continuous hopping but use a longer interval.** Rejected because it
   still changes channel during an active capture, the hardware-reproduced
   failure condition.
2. **Disable automatic hopping.** Rejected because Device Finder would only
   discover networks on the radio's current channel.
3. **Keep a single capture and serialize `nexutil`.** Rejected because the
   reproduction had no concurrent helper call; serialization alone did not
   prevent the firmware-level wedge.

## Verification

On 2026-12-13, the framebuffer-rendering Device Finder ran for 10 minutes on
`cpz`: 116 channel changes, no helper failures, no kernel `-110` events, 14
networks found, clean monitor teardown, and wlan0 reconnected to `Casita`.
Beacon Monitor and Evil Twin Detect each ran for 30 seconds in onboard mode
with no errors. The monitor-status helper returned `0` afterward.

## Amendment — 2026-12-25: optional channel lock

The sweep accepts `locked_channel()`. While it returns a channel, the radio is
set to it once and no further chanspec IOCTL is issued. Window and settle
timing are unchanged. Device Finder uses this while a network is open or being
hunted. Hardware verification is still required.
