# ADR-0016: Nexmon DKMS — Monitor Mode Activation Model Change

**Date:** 2026-06-25
**Status:** Superseded by [ADR-0018](0018-remove-nexmon-usb-dongle-only.md) — nexmon removed entirely; never validated on real CardputerZero
**Supersedes (partially):** ADR-0015 — nexmon firmware-swap sections only; dongle-first
policy and `has_monitor_mode` capability flag remain unchanged.

## Context

ADR-0015 assumed nexmon would be installed via binary firmware swap: the
`flint-nexmon-swap` setuid helper would overwrite `/lib/firmware/brcm/*.bin`
and a reboot would load the patched firmware. The HAL implementation followed
this model.

Validation on RPi 3B+ (BCM43455c0, kernel 6.18.33) showed three problems with
that model:

1. **Upstream nexmon only reaches kernel 6.6.** The `brcmfmac` kernel module in
   upstream nexmon uses APIs (`del_timer_sync`, `from_timer`, `cfg80211_ops`
   signatures) removed in kernels 6.16–6.18. No upstream support for 6.18.

2. **RPi 3B+ stock firmware (7.45.265) has no nexmon patch.** Upstream nexmon
   tops out at `7_45_241` for BCM43455c0. Binary-swap approach has no firmware
   to swap to.

3. **`flint-nexmon-swap` helper is not shipped by the DKMS installer.** Kali
   Linux's `brcmfmac-nexmon-dkms` package (the production installer via
   `flintdevices/nexmon-install`) installs a DKMS kernel module and replaces the
   firmware via `update-alternatives`. No `flint-nexmon-swap` binary exists on
   these systems. Calling it raises `FlintHWUnavailableError` immediately.

Additionally two bugs were found in the HAL:

- `nexmon_installed()` checked `/usr/local/sbin/nexutil`; DKMS installs put
  `nexutil` at `/usr/local/bin/nexutil`.
- `nexmon_active()` used `nexutil -m ≥ 13`; USE_VENDOR_CMD builds return 1
  unconditionally regardless of interface mode.

## Decision

Adopt the DKMS-based nexmon model as the primary path:

1. **No firmware swap at runtime.** The DKMS installer (`flintdevices/nexmon-install`)
   replaces the firmware once at install time via `update-alternatives`. The nexmon
   firmware is always active after install; no reboot is needed to enable it.

2. **Monitor mode = `iw` + `nexutil -m1`, not `flint-nexmon-swap`.**
   `wifi_monitor_mode()` for a nexmon interface now runs:
   ```
   ip link set <iface> down
   iw dev <iface> set type monitor
   ip link set <iface> up
   nexutil -I <iface> -m1
   ```
   Reverting (`wifi_disable_monitor_mode()`) runs the same sequence with
   `type managed` and `-m0`. Instantaneous; no reboot.

3. **`wifi_nexmon_swap(enable)` is kept as the public API** (used by
   `wifi_manager.py`), but now delegates to `monitor_mode` / `disable_monitor_mode`
   instead of calling `flint-nexmon-swap`.

4. **`nexmon_installed()` checks both binary paths:**
   `/usr/local/bin/nexutil` (DKMS installs) and `/usr/local/sbin/nexutil`
   (legacy binary-swap installs), plus the legacy `.bak` sentinel.

5. **`nexmon_active()` checks the kernel interface mode** via
   `iw dev <iface> info | grep "type monitor"` instead of `nexutil -m`.

6. **`csi_available()` returns False on DKMS installs** because `makecsiparams`
   is not installed and the D10 firmware does not export per-subcarrier CSI via
   UDP. RSSI-per-frame capture still works through `wifi_sniff_beacons()` / scapy
   (synthetic Ethernet frames injected by the nexmon driver contain signed RSSI at
   byte offset 30).

## Kernel 6.18 porting

Six kernel API changes between 6.12 and 6.18 prevented the Kali DKMS source
from compiling. All fixes are mechanical renames:

| File | Change |
|---|---|
| `cfg80211.c`, `btcoex.c` | `del_timer_sync` → `timer_delete_sync` (×4) |
| `cfg80211.c`, `btcoex.c` | `from_timer` → `timer_container_of` (×2) |
| `cfg80211.c` | `set_wiphy_params`: added `int radio_idx` param, `s32→int` |
| `cfg80211.c` | `set_tx_power`: added `int radio_idx`, `s32→int` |
| `cfg80211.c` | `get_tx_power`: added `int radio_idx, unsigned int link_id`, `s32→int` |
| `sdio.c`, `bcmsdh.c` | `SDIO_DEVICE_ID_BROADCOM_CYPRESS_43752` → `SDIO_DEVICE_ID_BROADCOM_43752` |

These are shipped as `driver/kernel-6.18-porting.patch` in the
`flintdevices/nexmon-install` repo. `install.sh` auto-applies the patch for
kernels ≥ 6.16 before DKMS build.

## Validated configuration

| Component | Value |
|---|---|
| Device | Raspberry Pi 3B+ |
| Chip | BCM43455c0 (BCM4345/6) |
| Firmware | 7.45.189 (nexmon.org/csi: a975-dirty-1) |
| Kernel | 6.18.33+rpt-rpi-v8 |
| DKMS driver | brcmfmac-nexmon 6.12.2 + kernel-6.18-porting.patch |
| Monitor mode | Confirmed (`iw dev wlan0 info` → `type monitor`) |
| Frame capture | 67 fps, 265 valid 802.11 frames in 3.9 s via tcpdump |
| RSSI extraction | Confirmed (signed byte at offset 30 of nexmon wrapper frame) |

## Consequences

- Toggle in WiFi Settings Monitor Setup is now instant (no reboot).
- `flint-nexmon-swap` helper (ADR-0006) is no longer invoked for nexmon; it
  remains in the package for legacy binary-swap installs but is a no-op on
  DKMS systems.
- CardputerZero (BCM43430A1) on kernel 6.18 is untested; the same DKMS
  porting patch is expected to be needed. Until validated, kernel ≤ 6.6 is
  required for CardputerZero nexmon support.
- CSI subcarrier extraction (original `csi_capture()` contract) remains
  unimplemented. RSSI-per-frame via `sniff_beacons()` is the available
  approximation.
