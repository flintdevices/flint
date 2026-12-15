# ADR-0036

Title: Radio OFF must stop onboard nexmon monitor mode first
Status: Accepted
Category: Architecture
Tags: [hal, wifi, nexmon, monitor-mode, reliability, sdio]
Keywords: brcmf_proto_bcdc_msg -110, radio off, managed yes, nexmon swap, ADR-0033
Summary: The HAL enforces one invariant — radio OFF implies onboard nexmon
monitor OFF. `wifi_disable()` stops an active nexmon monitor session before
turning the radio off, restores managed mode, and fails hard instead of
swallowing helper errors. `wifi_nexmon_swap(True)` turns the radio on before
entering monitor mode. Both real and mock HALs implement the same order.
Related: ADR-0033 (nexmon firmware), ADR-0035 (Settings hub)
Date: 2026-12-12

---

## Context

On a CardputerZero (cpz2, only `wlan0`) the Settings tool could turn the
radio off while the onboard nexmon monitor session was still active. The
next attempt to read nexmon status wedged: `flint-nexmon-toggle status`
blocked for more than 10 s and the kernel logged repeated

```
brcmf_proto_bcdc_msg failed w/status -110
```

followed by an emergency remount and a reboot. `journalctl -b -1` shows the
`nmcli radio wifi off` at 13:18:17, the `-110` burst at 13:18:25/32/40, the
emergency remount at 13:19:14, and the reboot at 13:21:07. Because cpz2 has
only `wlan0`, the wedge also takes SSH down — there is no remote rescue path.

The old `RealWifiHAL.disable()` called `nmcli radio wifi off` and swallowed
the "not managed" error from the follow-up `nmcli device set ... managed
yes`. Nothing coordinated with the nexmon monitor toggle. `nexmon_swap()`
likewise did not consider the radio state.

## Decision

**Invariant: `radio OFF` ⇒ onboard nexmon monitor OFF.** It is enforced in
the HAL, not in a tool, so every caller (Settings, sniffers, future tools)
gets the same ordering.

`RealWifiHAL.disable()` now runs, in order:

1. If nexmon firmware is active, read `nexmon_active()`; a timeout or error
   is a hard failure (no "assume off").
2. If monitor is active, call `nexmon_swap(False)`.
3. `nmcli device set wlan0 managed yes` — failures propagate.
4. `nmcli radio wifi off`.

`RealWifiHAL.nexmon_swap(True)` now runs:

1. Refuse if nexmon firmware is not active (existing ADR-0033 guard).
2. `nmcli radio wifi on` — failures propagate.
3. `nmcli device set wlan0 managed no`.
4. Toggle monitor on.

`RealWifiHAL.nexmon_swap(False)` now runs:

1. `nmcli device set wlan0 managed no` — best effort, since wlan0 may already
   be unmanaged.
2. Toggle monitor off; failures propagate and managed mode is not restored
   while monitor state is uncertain.
3. `nmcli device set wlan0 managed yes` — failures propagate.

`RealWifiHAL.disable()` avoids repeating the managed=yes transition after
`nexmon_swap(False)`, but still restores managed mode when monitor is already
off. This also ensures capture tools that stop Nexmon directly return wlan0 to
NetworkManager.

**Mock parity.** `MockWifiHAL.disable()` clears
`_nexmon_monitor_active`; `MockWifiHAL.nexmon_swap(True)` sets `_enabled`.
A PR that changes one without the other is rejected by the HAL contract
tests.

**No error swallowing.** The old `disable()` ignored the managed-mode
failure. That is exactly the state that lets a monitor interface survive a
radio-off. Errors are surfaced to the tool and shown to the user.

## Consequences

- Turning the radio off from Settings now stops an onboard monitor session
  first. A capture tool that is running sees its monitor interface disappear;
  its existing error path reports that instead of the device wedging.
- `nmcli radio wifi on` is a prerequisite for `nexmon_swap(True)`, so a
  monitor tool started with the radio off brings the radio back on instead
  of toggling `nexmon -m1` on a down interface.
- `tests/test_hal_real_wifi_nexmon.py` asserts the exact command order and
  the hard-failure paths; `tests/test_hal_mock_wifi.py` asserts mock parity.
- The invariant is only verifiable end-to-end on real CYW43439 hardware.
  The unit tests cover ordering and error propagation; the `-110` wedge
  itself must be confirmed on a device with a reboot/watchdog rescue plan,
  because cpz2 can lose SSH during the failure.
- Tools should not attempt to turn the radio off and leave monitor mode on;
  the HAL now makes that impossible rather than silently unsafe.
