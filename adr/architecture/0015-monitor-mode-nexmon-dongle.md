# ADR-0015: Monitor Mode via nexmon + USB Dongle

**Date:** 2026-06-25
**Status:** Superseded by [ADR-0018](0018-remove-nexmon-usb-dongle-only.md) — nexmon removed entirely, dongle-first policy kept

## Context

The CYW43438 (BCM43438) chip used in CardputerZero and RPi 3B+ does not support
monitor mode out of the box. Fourteen WiFi tools require monitor mode and were
failing with FlintHWUnavailableError on these devices with no user guidance.

Two viable paths: (1) nexmon firmware patching of the native chip, (2) USB dongles
with native monitor mode support (MT7612U / AR9271).

## Decision

Support both paths with a dongle-first policy:

1. `wifi_monitor_iface()` probes available interfaces and returns the best one:
   USB dongle (mt76x2u / ath9k_htc driver) takes priority over nexmon native chip.
   Dongle reason: operates independently from managed mode; no firmware swap needed.

2. Nexmon is supported as a runtime firmware swap via `wifi_nexmon_swap(bool)`,
   delegated to the `flint-nexmon-swap` setuid helper (ADR-0006 pattern).
   While nexmon is active, wlan0 cannot connect to networks or act as an AP.

3. `DeviceCapabilities` gains `has_monitor_mode` and `has_csi` flags computed
   at startup by probing the live WiFi HAL. Tools use `has_monitor_mode` to show
   an incompatibility screen rather than crash or hide themselves.

4. `wifi_csi_capture()` is added to the HAL contract for future use by
   human_detector.py (CSI-based motion detection). Not consumed in this iteration.

## Consequences

- Tools are always visible in the menu; incompatibility is shown inline.
- Users with a USB dongle get seamless operation with no tradeoffs.
- Users without a dongle can install nexmon; flint guides them via the WiFi
  Settings Monitor Setup view.
- Nexmon on CYW43438 makes managed mode unavailable while monitor mode is active
  (single radio, firmware limitation). This is documented in the UI.
- CSI capture requires nexmon + nexmon_csi (makecsiparams) — a separate optional
  install documented in the Monitor Setup guide.
