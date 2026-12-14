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
