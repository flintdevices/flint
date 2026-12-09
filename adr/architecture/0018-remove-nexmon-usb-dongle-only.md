# ADR-0018

Title: Remove nexmon — USB dongle is the only monitor-mode path
Status: Accepted
Category: Architecture
Tags: [wifi, monitor-mode, hal, nexmon, removal]
Keywords: nexmon, monitor mode, USB dongle, BCM43430A1, DKMS, CardputerZero
Summary: Nexmon support is removed from flint entirely. Monitor mode is now
exclusively provided by a USB WiFi dongle (MT7612U / AR9271); the onboard
chip never enters monitor mode. Supersedes ADR-0015 and ADR-0016.
Related: ADR-0015, ADR-0016
Date: 2026-09-24

---

## Correction (2026-12-08)

The *decision* below stands — USB dongle is still the only working monitor-mode
path, and native-chip monitor mode remains unshipped. But two factual claims in
the Context/rationale were wrong, verified by direct SSH inspection of the live
CardputerZero on 2026-12-08:

- **Chip identity.** The onboard Wi-Fi chip is **CYW43439 / BCM43439** (dmesg
  `chip BCM43439/5`, SDIO `04b4:bd3d`), stock firmware **`cyfmac43439-sdio.bin`
  v7.95.75 (0a0104c CY, Nov 2023)**, on a "Compute Module 0 Rev 1.0" (bcm2837),
  kernel 6.18.39 — **not** BCM43430A1 / firmware 7.45.96.s1 as recorded on
  2026-09-24. The unit was either re-imaged or misidentified then.
- **nexmon coverage.** Upstream nexmon **does** list this silicon
  (`bcm43439a0`, firmware `7_95_49`, `patches/bcm43439a0/7_95_49_2271bb6/nexmon/`
  with `monitormode.c`): monitor mode + RadioTap are marked supported, **frame
  injection is not** (no `injection.c`). So "no upstream patch exists for the
  chip" was false.

Why the decision is nonetheless unchanged — the real blockers to using it on
this device:

1. nexmon's `bcm43439a0` support is **Pico-SDK / RP2040-only** (companion repo
   `pico-nexmon`, dormant since Jan 2024, ships only ROM/console/ioctl apps — no
   monitor app). **No Linux / brcmfmac / SDIO path exists or is documented** for
   this chip; the firmware repackaging from nexmon's output into a
   brcmfmac-loadable `cyfmac43439-sdio.bin` is unproven and would be first-of-its-kind.
2. **Firmware build mismatch:** device runs 7.95.75; the patch targets 7.95.49
   (offsets are per-build).
3. **Kernel mismatch:** nexmon tops out at kernel 5.15; device runs 6.18.
4. **No injection** for this chip — even a successful port yields passive
   sniffing only, so the offensive Wi-Fi tools still require a USB dongle.

A native-chip revisit is therefore a genuine firmware+driver R&D effort
(monitor-only), de-risked by first proving a nexmon-patched 43439 firmware can
load under brcmfmac/SDIO at all. See memory `project-cpz-wifi-chip-is-cyw43439`.

## Context

ADR-0015 and ADR-0016 built nexmon support for the onboard WiFi chip as an
alternative to a USB dongle, on the assumption that it worked (or could be
made to work) on real CardputerZero hardware. Every "PROVEN on hardware"
claim behind that work — 1732 frames captured, monitor mode confirmed, 67 fps
sustained capture — was validated exclusively on a Raspberry Pi 3B+ dev rig
(`flint-rpi3b-cpz-image`, chip BCM43455c0), never on the real M5Stack
CardputerZero (Compute Module Zero, chip BCM43430A1).

Direct verification on real CardputerZero hardware (SSH to a Compute Module
Zero unit, 2026-09-24) confirmed the onboard chip is BCM43430A1, as ADR-0016
assumed. But:

- The DKMS installer flint ships (`flintdevices/nexmon-install`, cloned live
  by `packaging/flint-nexmon-install`) has been a BCM43455-only project since
  its first commit — it hard-requires
  `/lib/firmware/cypress/cyfmac43455-sdio-standard.bin` and aborts
  immediately on any other chip. It was never going to work on CardputerZero
  regardless of kernel version.
- The stock firmware on the real device is `7.45.96.s1`. Upstream nexmon's
  public patches for `bcm43430a1` only cover `7.45.41.26` and `7.45.41.46` —
  no released patch matches this firmware build. Porting one is real
  firmware reverse-engineering work (patch offsets are firmware-build
  specific), not a config change.
- flint's own `RealWifiHAL.nexmon_activate_firmware()` and
  `packaging/flint-nexmon-activate` were also hardcoded to the 43455
  firmware paths — a second, independent reason the activation flow could
  never have worked on the real device even with a matching driver.
- CardputerZero is a portable, WiFi-only device with no exposed Ethernet or
  confirmed physical recovery surface, unlike the RPi 3B+ bench rig. A
  firmware-swap feature that has never been validated on the real chip/
  firmware combination, on a device with no confirmed recovery path if the
  swap misbehaves, is not something to ship as a live feature.

Given a working nexmon path for the real device would require sourcing or
building a new firmware patch with no upstream precedent, re-validating the
kernel driver against that firmware, and re-proving the SDIO-hang safety
guard (ADR-0016) on real hardware with no confirmed recovery surface, the
cost/risk no longer matches the value: USB dongles already give every WiFi
tool full monitor mode support today, with none of these risks.

## Decision

Remove nexmon from flint entirely. USB dongle (MT7612U / AR9271) is the only
supported path to monitor mode going forward.

1. **HAL contract shrinks.** `nexmon_installed`, `nexmon_active`,
   `nexmon_swap`, `nexmon_firmware_active`, `nexmon_activate_firmware`,
   `csi_available`, `csi_capture` are removed from `WifiPort`, `FlintHAL`,
   `CompositeHAL`, and both `RealWifiHAL`/`MockWifiHAL`. `monitor_iface()`
   only ever probes for a USB dongle driver now.
2. **`DeviceCapabilities.has_monitor_mode` and `.has_csi` are removed.**
   Both had exactly one purpose (support the removed features) and zero
   remaining consumers; keeping an unused boot-time flag around risks a
   future caller trusting stale state instead of a live HAL probe.
3. **The 14 WiFi tools gate on a live check, not a boot-time flag.** A new
   `MonitorGate` helper (`flint/ui/monitor_unavailable.py`) probes
   `ctx.hal.wifi_monitor_iface()` in a background thread from each tool's
   `init()`, so a dongle plugged in after flint started is picked up without
   a restart — the old `ctx.capabilities.has_monitor_mode` read was computed
   once at boot and could never see a dongle plugged in later. The
   unavailable screen gained a `[OK] Check again` action to re-probe without
   leaving the tool.
4. **`wifi_manager.py`'s Monitor Setup view becomes a read-only dongle status
   screen** (connected/not connected, interface name, install guide) — no
   install/activate/toggle/restore actions, since USB dongles need none of
   that. The "monitor mode active blocks managed WiFi" guard in the Networks
   view is removed too: a USB dongle operates on its own interface,
   independent of the onboard chip's managed connection, so there is nothing
   to block.
5. **All nexmon packaging is removed**: `packaging/flint-nexmon-{install,
   restore,activate}`, `packaging/helpers/flint-nexmon-swap.c`, the
   corresponding Makefile build/copy/sudoers rules, and the `flint-nexmon-*`
   entries in `postinst`.

## Consequences

- CardputerZero users need a USB dongle for the 14 monitor-mode tools —
  there is no built-in-chip fallback. This was already the *only actually
  working* path on real hardware; the change makes that explicit instead of
  advertising an unproven one.
- No more firmware-swap risk on the onboard chip: nothing in flint can hang
  the SDIO bus or brick `wlan0` anymore.
- Less surface to maintain: ~7 HAL methods, 3 packaging scripts, 1 setuid
  helper, and a 4-state install/activate/toggle/restore UI flow are gone.
- If native-chip monitor mode is ever revisited, it starts from zero: no
  upstream nexmon patch exists for BCM43430A1 firmware 7.45.96.s1, so a
  patch would need to be built and independently validated on real
  CardputerZero hardware before any code lands — see the HAL backlog memory
  entry from the 2026-09-24 investigation for the full technical trail.

## Alternatives Considered

- **Port the kernel-6.18 patch and add chip detection, ship as "beta."**
  Rejected: the kernel patch was never the blocker — the missing firmware
  patch for 7.45.96.s1 is, and there is no shortcut around that; shipping an
  installer that still hard-fails isn't a beta, it's the same broken feature
  with different wrapping.
- **Downgrade the device's stock firmware to 7.45.41.x to match the existing
  upstream patch.** Rejected for this ADR's scope: plausible in principle,
  but unvalidated, changes firmware outside flint's own packaging, and still
  needs the SDIO-hang safety guard re-proven on real hardware before it
  could ship — a larger, separate effort than "remove the broken feature."
- **Keep nexmon code behind a feature flag, off by default.** Rejected:
  dead code with no working path and no test coverage on real hardware is a
  liability (the exact "confidently wrong README table" this ADR is
  responding to), not a convenience.
