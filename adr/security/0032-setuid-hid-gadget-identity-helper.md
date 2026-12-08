# ADR-0032

Title: setuid helper to reconfigure the BadKB USB HID gadget's identity (manufacturer/product/VID/PID)
Status: Accepted
Category: Security
Tags: [security, setuid, usb-gadget, configfs, hid, badkb, hal, packaging]
Keywords: flint-hid-gadget, configfs, usb_gadget, idVendor, idProduct, UDC unbind rebind, hid-gadget.conf
Related: ADR-0006, ADR-0019, ADR-0021
Date: 2026-12-08

## Context

BadUSB was renamed BadKB (the category now anticipates a future BLE transport alongside
USB — see roadmap item 13.6/22.1 "BadUSB via BLE (BadKB)"). Its new Settings screen
(`tools/badusb/badkb_settings.py`) lets the user change the gadget's manufacturer string,
product string, and USB VID/PID — mirroring the Flipper Zero Momentum firmware's Bad USB/BLE
config screen.

The gadget is created at boot by `flint-hid-gadget.service` (`packaging/postinst`), a
`root`-run `systemd` oneshot that writes `idVendor`, `idProduct`, and the manufacturer/product
strings into a configfs gadget at `/sys/kernel/config/usb_gadget/flint-hid`, then binds it to
a UDC (USB Device Controller). flint itself always runs unprivileged (this document's own
threat model). Two problems follow from wanting runtime changes, not just boot-time ones:

1. **configfs is root-only.** `/sys/kernel/config/usb_gadget/flint-hid/*` is root:root —
   writing `idVendor`/`idProduct`/the string files requires root, same as every other
   privileged operation in this codebase (ADR-0006, ADR-0019, ADR-0021).
2. **A gadget's identity files are only writable while it is unbound from its UDC.** Writing
   them while bound fails with `EBUSY`. Applying a change live means: unbind, rewrite, rebind
   — a fixed atomic sequence, exactly the shape ADR-0006's wrappers already use for network
   operations.

## Decision

A new setuid C wrapper, `flint-hid-gadget`, installed in `/usr/lib/flint/helpers/` as
`root:root 4755` (same mechanism as the six ADR-0006 wrappers and `flint-cap-overlay`,
ADR-0019):

```
flint-hid-gadget <manufacturer> <product> <vid> <pid>
```

Unlike every existing wrapper, it calls no other binary (`execv()` of nothing) — it writes
directly to five fixed configfs/filesystem paths:

1. Unbind: write an empty line to `.../flint-hid/UDC` (best-effort; already-unbound is a
   harmless no-op).
2. Write `idVendor`, `idProduct` (as `0x<hex>`), `strings/0x409/manufacturer`,
   `strings/0x409/product`.
3. Rebind: write the first entry of `/sys/class/udc` to `UDC`. If none exists (Host/Slave
   switch in Host mode), the identity is still written — it takes effect once a UDC appears
   (switch flipped, or next boot), matching the existing `flint-hid-gadget.service`'s own
   "WARN: no UDC found" tolerance.
4. Persist the four values to `/etc/flint/hid-gadget.conf` as shell-sourceable
   `KEY='value'` lines, so `flint-hid-gadget.service`'s boot script (now sourcing that file
   before falling back to its hardcoded defaults) recreates the gadget with the same identity
   on the next boot.

**Validation before any write:** `vid`/`pid` must be exactly 4 hex digits; `manufacturer`/
`product` must be printable ASCII (`0x20`–`0x7e`), 1–32 bytes, and excluded from containing
`'` (the persisted config single-quotes each value verbatim once that's enforced). Invalid
input exits with status 2 and writes nothing.

The HAL gains `hid_configure_gadget(manufacturer, product, vid, pid)` on `HidPort`
(`flint/hal/base.py`, `flint/hal/ports.py`, `flint/hal/composite.py`). `RealHidHAL` validates
the same allowlist again (defense in depth) and calls the helper via the injected `exec_fn`
(the same `sys_hal.exec` composition root pattern as `RealWifiHAL`/`RealBtHAL`), raising
`FlintHWUnavailableError` on a non-zero exit. `MockHidHAL` records the call for tests instead
of touching any filesystem.

`BadKbConfigStore` (`tools/badusb/_config.py`) persists the same four fields plus `layout`
and `connection` to `~/.flint/badkb.json` for the Settings screen's own display — a separate,
unprivileged, user-owned file from `/etc/flint/hid-gadget.conf`, which only the privileged
helper (running as root) ever writes.

## Alternatives Considered

1. **Shell out to `echo ... > configfs-path` via a setuid *shell script*.** Rejected: the
   kernel does not honor the setuid bit on a `#!` script (the exact reason ADR-0006 rejected
   routing monitor mode through `airmon-ng`), so this cannot work regardless of validation.

2. **`systemctl restart flint-hid-gadget.service` from flint.** Requires either running flint
   as root (violates the threat model) or a polkit/sudoers rule scoped to one unit — harder to
   audit than a single-purpose binary with a fixed, validated argv (ADR-0006's own rejection of
   a `sudoers.d/flint` allowlist applies identically here). It would also restart in place
   rather than doing the unbind/rewrite/rebind this ADR specifies, and offers no path to
   validate manufacturer/product/vid/pid before they reach configfs.

3. **Apply only at next boot (write `/etc/flint/hid-gadget.conf` from an unprivileged
   path, skip live reconfiguration).** Simpler, but means every identity change needs a
   reboot before it is visible to a connected host — a materially worse experience than the
   Flipper Zero reference behavior this screen is modeled on, for a problem the existing
   wrapper pattern already solves cleanly.

## Consequences

- Seven setuid binaries now exist in `/usr/lib/flint/helpers/`; `flint-hid-gadget` is the only
  one that touches configfs directly instead of `execv()`-ing another binary.
- `packaging/postinst`'s `flint-hid-gadget.service` sources `/etc/flint/hid-gadget.conf` (if
  present) before its hardcoded manufacturer/product/VID/PID defaults, so a saved Settings
  change survives a reboot without re-running the Settings screen.
- `Makefile`'s `build-helpers`/`build-helpers-arm64`/`build-helpers-armhf` and all three `deb`
  targets gained `flint-hid-gadget` alongside the existing six helpers.
- A gadget identity change momentarily disconnects/re-enumerates the USB link (the unbind/
  rebind is visible to the connected host) — acceptable and expected for an identity change,
  unlike `hid_inject`'s keystroke path which must never unbind.
