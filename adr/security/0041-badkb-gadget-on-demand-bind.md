# ADR-0041

Title: BadKB USB HID gadget binds to the UDC on demand, not at boot
Status: Accepted
Category: Security
Tags: [security, usb-gadget, configfs, hid, badkb, hal, packaging]
Keywords: flint-hid-gadget, UDC, dwc2, ADB, --bind, --unbind, postrm
Related: ADR-0032 (setuid HID gadget identity helper)
Date: 2026-12-15

## Context

`flint-hid-gadget.service` (`packaging/postinst`) built the BadKB USB HID
gadget at boot and bound it to the CardputerZero's single `dwc2` UDC (USB
Device Controller) unconditionally, regardless of whether the BadKB tool was
ever opened. The right-side USB-C port's stock ADB gadget needs that same
single UDC; with flint's HID gadget already bound to it, ADB could never bind
and the host saw only a `flint BadKB` keyboard. `packaging/postrm` also never
tore down the service, the udev rule, or `/etc/flint/hid-gadget.conf`, so
`apt purge flint` did not restore ADB either. Reported as
flintdevices/flint#342.

## Decision

1. `flint-hid-gadget.service`'s boot script still builds the gadget's
   configfs tree (identity strings, HID report descriptor, function/config
   symlink) so it is ready to use, but **no longer writes to its `UDC`
   file** — the gadget exists but stays unbound at boot.
2. The `flint-hid-gadget` setuid helper (ADR-0032) gains two argument-less
   verbs alongside its existing 4-arg identity-reconfigure form:
   - `--bind`: writes the first entry of `/sys/class/udc` to the gadget's
     `UDC` file. Tolerant of "no UDC present" (Host/Slave switch in Host
     mode) — same WARN-and-succeed behavior the boot script used to have.
   - `--unbind`: writes an empty line to `UDC`. Always best-effort; a
     no-op on an already-unbound gadget or a missing gadget directory.
3. `HidPort` gains `bind_gadget()` / `unbind_gadget()`. `RealHidHAL` calls
   the helper with the matching verb and raises `FlintHWUnavailableError`
   on a non-zero exit; `MockHidHAL` tracks a `bound` boolean instead of
   touching any filesystem.
4. `BadKbTool.init()` spawns a daemon thread that calls
   `ctx.hal.hid_bind_gadget()` (kept off the main loop so `init()` stays
   under its 16ms budget; privileged helper calls are not free). `deinit()`
   calls `ctx.hal.hid_unbind_gadget()` directly — both are best-effort and
   swallow any exception, since a missing UDC or HAL error must never block
   the tool from opening or closing.
5. `packaging/postrm` (`remove | purge`) now also disables and deletes
   `flint-hid-gadget.service`, deletes `/lib/udev/rules.d/99-flint-hid.rules`,
   writes an empty line to the gadget's `UDC` file directly (postrm already
   runs as root) so ADB is restored immediately without a reboot, and
   removes `/etc/flint` on `purge`.

## Alternatives Considered

1. **Leave the service always-enabled but gate the bind on a settings
   toggle checked at boot.** Rejected: a user who has never opened BadKB
   Settings still gets the default-bound behavior unless the toggle
   defaults to "off", and a boot-time decision can't release the UDC again
   without a reboot once BadKB is done using it — the actual complaint is
   that this should track BadKB's own open/close lifecycle.
2. **`systemctl start`/`stop flint-hid-gadget.service` from the tool.**
   Rejected for the same reason ADR-0032 rejected it for identity changes:
   flint runs unprivileged, and a unit-scoped polkit/sudoers rule is harder
   to audit than a single-purpose setuid binary with a fixed, validated
   argv.
3. **Tear down the whole gadget tree on unbind instead of just the `UDC`
   file.** Rejected: unnecessary — an unbound gadget already releases the
   UDC, and configfs itself is volatile (wiped every boot), so there is no
   benefit to also removing the identity/function nodes, only more
   privileged filesystem operations to get right.

## Consequences

- Stock USB ADB on the right-side USB-C port works again by default; the
  BadKB gadget only takes the UDC while its tool is actually on screen.
- A device upgrading from an affected version needs one reboot after
  upgrading for the fix to take effect — configfs is volatile, so the old,
  already-bound gadget persists until its next reboot regardless of the new
  `postinst` running.
- `purge` now restores ADB immediately (no reboot needed) by unbinding the
  live gadget directly, in addition to disabling the service for future
  boots.
- `BadKbTool.init()`/`deinit()` now depend on `HidPort.bind_gadget()` /
  `unbind_gadget()` in addition to `hid_inject()`; both must stay
  best-effort, as the tool must remain usable in the emulator (no gadget at
  all) and with the Host/Slave switch in Host mode (no UDC to bind).

## Verification

Covered by `tests/test_hal_hid.py` (mock + real `RealHidHAL` helper argv/
error paths) and `tests/test_badkb_tool.py` (`init()` binds, `deinit()`
unbinds, both tolerate HAL exceptions). Real-hardware verification of ADB
recovery (reboot after upgrade, and `apt purge` without a reboot) is still
needed on a CardputerZero — not yet performed as of this ADR.
