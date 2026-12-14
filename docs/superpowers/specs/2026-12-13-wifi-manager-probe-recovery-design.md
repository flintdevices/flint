# Wi-Fi Manager probe and recovery design

## Intent

Make Wi-Fi Settings report radio and firmware state promptly and accurately,
even when optional adapter discovery or Nexmon monitor-status IOCTLs fail. A
temporary SDIO/status failure must not hide the stock-firmware Restore action.
Keep Nexmon available; preserve the rule that onboard monitor mode is owned by
the capture session, not by generic `iw` interface toggles.

## Findings

- `WifiManagerTool._probe_all()` currently runs radio status, firmware checks,
  Nexmon monitor status, and interface discovery sequentially, then commits all
  values together. Any exception discards every successful result.
- On `cpz`, the timed probe completed in 0.277 s, but the final
  `wifi_interfaces()` call failed because `iw` is not installed. The manager
  therefore retained defaults (`radio off`, firmware inactive) despite the
  running Nexmon firmware and connected WLAN. `FirmwareView` receives the same
  global error and exposes Retry/Exit instead of Restore.
- Real HAL subprocesses can each wait up to 10 seconds; Nexmon status has a
  separate 3-second helper deadline. A slow optional query can consequently
  delay all three displayed state groups.
- `MonitorView._toggle()` always calls generic monitor/managed helpers. Those
  helpers use `iw`; they are not the Nexmon `wifi_nexmon_swap()` path.
- The radio toggle does not reject repeated `OK` presses while an operation or
  initial probe is in flight, so multiple workers can issue overlapping state
  changes.
- A 10-minute rendered Device Finder run on `cpz` completed 120 channel
  changes and found 14 networks without a kernel `-110`. This does not rule
  out the intermittent scan failure, so this UI design does not claim to fix
  that failure.
- A cold-start Device Finder run after a controlled reboot found networks for
  several seconds, then reported `Channel hop: flint-nexmon-toggle channel`.
  The Device Finder truncates that helper error to 40 characters, so the
  timeout/failure reason is currently hidden. Kernel logs showed two complete
  2-second capture windows and no `brcmfmac -110`; the exact channel-helper
  result still needs to be exposed before changing the scan timing.

## Approaches

1. **Keep the aggregate probe and isolate exceptions.** Smallest change; an
   `iw` failure would no longer erase radio/firmware state, but slow adapter
   discovery or Nexmon status would still delay the initial screen.
2. **Probe by view and publish independent state domains (chosen).** Status
   and file-based firmware state load independently; adapter discovery and
   monitor status run only for the Monitor view. This removes optional work
   from the initial/recovery path while keeping per-domain errors visible.
3. **Disable onboard Nexmon in Settings.** Rejected because the user wants to
   retain Nexmon and ADR-0033 assigns onboard monitor mode to capture sessions.

## Design

- Replace the single all-or-nothing probe with independently published radio,
  firmware, and monitor snapshots, each with its own loading/error state.
- On entry, load radio status and Nexmon firmware-on-disk state. Do not query
  `wifi_interfaces()` or `wifi_nexmon_active()` as prerequisites for displaying
  these values.
- Entering Monitor starts its own background probe:
  - USB-dongle adapter enumeration failures are reported in Monitor only.
  - For the onboard source, query Nexmon monitor status separately. A failure
    means “status unavailable”; it must not block Firmware or Restore.
  - Do not send generic `iw` monitor/managed operations to onboard `wlan0`.
    Nexmon monitor mode remains per-capture-session, consistent with ADR-0033.
    Generic toggles remain available for eligible external adapters.
- Entering Firmware relies on file-based firmware state and remains usable
  while Nexmon status is unavailable. Restore still copies stock firmware and
  follows the existing reboot flow.
- Show an explicit loading state rather than rendering the default “radio
  off” or “firmware inactive” values before their probes complete.
- Serialize radio on/off actions and ignore repeated primary actions while a
  transition is active. Do not start a network scan or USB monitor-mode
  toggle while that transition is active. If the monitor-source preference
  changes during a probe, refresh using the latest preference rather than
  leaving a stale snapshot.
- Keep current monitor behavior and the 2-second capture / 3-second settle
  channel sweep unchanged in this UI-focused change. Do not modify firmware
  binaries or HAL contracts.
- Update ADR-0035 with the per-view probe and recovery behavior.

## Verification

- Tests prove a failed/slow `wifi_interfaces()` call does not discard radio or
  firmware state.
- Tests prove a Nexmon status timeout does not block the Firmware Restore
  flow.
- Tests prove onboard Monitor never calls generic `wifi_monitor_mode()` /
  `wifi_disable_monitor_mode()` for `wlan0`, while dongle toggles remain
  functional.
- Tests prove repeated radio-toggle input cannot start concurrent operations,
  and that a source change during probing is reflected in the next snapshot.
- Run `make lint` and `make test`.

## Scope and limits

Directly affected tool: `tools/wifi/wifi_manager.py`.

This design fixes Settings recovery and state reporting; it does not claim the
intermittent Device Finder channel-hop failure is solved. The UI should retain
and wrap the complete helper diagnostic, but the underlying radio failure
remains a separate follow-up.
