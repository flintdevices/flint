# ADR-0019

Title: setuid helper to load the Cap SPI device-tree overlay without root or sudoers
Status: Proposed
Category: Security
Tags: [security, setuid, nfc, cap-bus, device-tree, packaging, appstore]
Keywords: flint-cap-overlay, dtoverlay, spi0-spidev2-gpio22-overlay, spidev0.2, ST25R3916, CapSpiResolver, setuid, sudoers, AppStore validator
Summary: The NFC cap needs /dev/spidev0.2, which only exists after a root-only, non-persistent dtoverlay load. A minimal setuid helper (no arguments, fixed argv) does exactly that, so flint stays unprivileged and ships nothing under sudoers.
Related: ADR-0006, ADR-0007
Date: 2026-09-25

---

## Context

The M5Stack Cap CC1101+NFC exposes its ST25R3916 on `/dev/spidev0.2` (kernel CS2 on GPIO22). That node exists only while the BSP overlay `spi0-spidev2-gpio22-overlay` is loaded. The overlay is not persistent (it is gone after every reboot) and loading it with `dtoverlay` requires root.

flint runs as `pi`, so on a fresh boot `CapSpiResolver` raised `CapSpiUnavailable`. `RealNfcHAL.capabilities()` swallowed that exception, and the NFC Scan screen reported "No NFC hardware detected" (issue #65, reproduced on device).

The vendor demo (`Cap-CC1101-NFC`) solves this by running the whole app as root through a `sudoers.d` NOPASSWD rule. That is not an option here: flint's process hosts a web server on hostile networks (see `docs/privilege-model.md`), and issue #202 documents that the CardputerZero AppStore validator rejects `etc/sudoers.d/` payloads and any maintainer script that mentions `/etc/sudoers`.

## Decision

Add `flint-cap-overlay`, a setuid-root C helper in `/usr/lib/flint/helpers/`, following ADR-0006:

- Takes **no arguments** and rejects any.
- Overlay name, overlay directory and every binary path are compile-time constants; nothing caller-controlled reaches `execve()`. The environment is replaced with a fixed `PATH`.
- Calls `setuid(0)` before running `dtoverlay`: under setuid only the effective uid is 0, and `dtoverlay` checks the real uid ("Must be run as root"). Confirmed on device.
- Runs the same command as the vendor app: `/usr/bin/timeout --signal=KILL 5s /usr/bin/dtoverlay -d /boot/firmware/overlays spi0-spidev2-gpio22-overlay`.
- Idempotent: exits 0 immediately if `/dev/spidev0.2` already exists; fails clearly if the `.dtbo` is missing.
- Treats the device node appearing (waited up to 2 s) as the success signal, not the `dtoverlay` exit code — the vendor README notes the BSP can misreport in both directions.
- After the node appears, waits (bounded, non-fatal) for udev to relax its mode: a fresh node is `root:root 0600` for a few ms before becoming `root:spi 0660`, and returning early made the caller's `open()` fail with EACCES (observed on device).
- No lock file. A lock in the sticky `/run/lock` would let any local user block root through `fs.protected_regular` by pre-creating it; the node-as-truth check already makes concurrent runs safe.

Shipped as plain 0755 and raised to setuid root by `postinst` in place, like the other helpers (the store forbids setuid bits in the payload). No sudoers reference anywhere.

`CapOverlay` gains an optional `helper` name. `CapSpiResolver` uses `dtoverlay` directly when already root, otherwise the overlay's helper, otherwise raises `CapSpiUnavailable` with an actionable message. `capabilities()` now returns the failure reason under `"error"` and the tool displays it.

## Consequences

- NFC works as `pi` after any reboot, with no root process and no sudoers.
- One more setuid binary. Attack surface is minimal (zero arguments, constants only), but it deserves the same security review ADR-0006's helpers get.
- The overlay stays loaded until reboot, including after flint is uninstalled (same as the vendor app).
- If the BSP fails to apply the overlay at runtime, the helper fails and the real reason is shown; the fallback remains a manual `dtoverlay=` line in `/boot/firmware/config.txt` plus a reboot. Not automated.
- Verified on device (pi, CardputerZero): with `setuid(0)` the helper loads the overlay as an unprivileged caller, is idempotent, and rejects arguments. Not yet verified: the full cold-boot path through flint's NFC screen with the final helper, and the udev-permission wait against a genuinely unloaded overlay. Status stays Proposed until that is confirmed.
- Whether the AppStore validator accepts one more setuid helper is unverified beyond the six existing precedents.

## Alternatives Considered

1. **Vendor model: run flint as root via a sudoers rule.** Rejected: contradicts the privilege model and is blocked by the store validator (#202).
2. **`dtoverlay=spi0-spidev2-gpio22-overlay` in `/boot/firmware/config.txt` from `postinst`.** Rejected as the primary path: needs a reboot after install, edits a boot file the package does not own (`postrm` must revert), and loads the overlay even without the cap. Kept as the documented manual fallback.
3. **`flint-caps.service` (root oneshot) loading the overlay at boot.** Not chosen: adds a boot-time root unit for a peripheral that may not be plugged in, and #202 mentions the store applies root-service checks, whose exact rules I have not seen.
