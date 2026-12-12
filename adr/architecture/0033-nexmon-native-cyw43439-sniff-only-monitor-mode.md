# ADR-0033

Title: nexmon native CYW43439 monitor mode — prebuilt firmware, sniff-only, isolated tool
Status: Accepted
Category: Architecture
Tags: [wifi, nexmon, monitor-mode, cyw43439, packaging]
Keywords: nexmon, monitor mode, CYW43439, SDIO, brcmfmac, firmware, sniff, radiotap
Summary: Native monitor mode on the CardputerZero's onboard CYW43439 chip is
now supported, passive-only, via a prebuilt nexmon firmware fetched from a
flintdevices/nexmon fork at .deb build time. No injection, no DKMS, no kernel
patch. Ships as two new isolated tools — firmware management and monitor-mode
consumption kept separate — not a retrofit of the 14 existing USB-dongle
monitor tools.
Related: ADR-0018 (USB dongle only — still the default/primary path), ADR-0006
(setuid helper pattern)
Date: 2026-12-08

---

## Context

ADR-0018 removed nexmon from flint entirely: every prior attempt (ADR-0015,
ADR-0016) assumed the onboard chip was a BCM43430A1 and never worked on real
CardputerZero hardware, so the USB dongle (MT7612U/AR9271) became the sole
monitor-mode path and the chip identity in project memory/ADRs went stale.

A deep re-investigation on 2026-12-08, explicitly disregarding the prior
"not possible" conclusion, found the real onboard chip is a **CYW43439**
(firmware 7.95.75), not a BCM43430A1. nexmon does publish a monitor-mode
patch for this chip (firmware build `7_95_49_2271bb6`) for the mainline Linux
`brcmfmac` driver via the standard `NL80211_CMD_VENDOR` dispatch
(`nexutil` built with `USE_VENDOR_CMD=1`) — no kernel patch, no DKMS.

A real-hardware spike (via an independent eth0 rescue path, to recover from
any SDIO lockup) confirmed:

- `nexutil -m1` (monitor, no radiotap) works against stock, unpatched kernel
  6.18 — raw 802.11 frames arrive directly on `wlan0` itself (no `mon0`-style
  separate interface; `iw ... type monitor` stays `EOPNOTSUPP` since nexmon
  bypasses that abstraction entirely).
- `nexutil -m2` (monitor + radiotap) **crashes the SDIO bus** on this exact
  chip/firmware/driver combination (`wsec_key error`, `bus is down`, `mmc1:
  card 0001 removed`). Recovery requires a full reboot, not `unbind`/`bind`,
  and can take up to ~2.5 minutes instead of the usual ~30s.
- No `injection.c` patch exists for this chip/firmware — transmit-side attacks
  (deauth, beacon spam, EAPOL injection) are out of scope for this chip,
  unconditionally.
- Toggling monitor mode against the stock (unpatched) firmware risks the same
  SDIO hang, matching a previously-documented incident on different hardware
  (see project memory on the RPi 3B+ nexmon guard).

The patch only exists for firmware build 7.95.49 (not the device's shipped
7.95.75), so using it means **downgrading** the onboard chip's firmware.

## Decision

1. **Firmware is prebuilt in a separate fork, not vendored in this repo.**
   Any nexmon-side changes (the `.DELETE_ON_ERROR:` Makefile fix, the CI
   workflow, armhf cross-toolchain library-path fixes) go to
   `flintdevices/nexmon`, branch `flint-cpz`. A GitHub Actions workflow on an
   `ubuntu-24.04-arm` runner builds and publishes three artifacts (patched
   `.bin`, `.clm_blob`, `nexutil`) to a tagged GitHub Release
   (`cpz-7.95.49-<shortsha>`).
2. **`make deb-arm64` fetches those artifacts at build time** (`curl`, pinned
   to a release tag) and embeds them under `/usr/lib/flint/nexmon/` — never
   committed as binaries in the flint repo. Scoped to `deb-arm64` only
   (CardputerZero); the armhf/RPi 3B build is a different chip and unaffected.
3. **`postinst` backs up whatever SDIO firmware is live** before the device
   ever runs the nexmon-patched build (hash-compared against the patched
   firmware so repeated installs/upgrades never overwrite a real stock
   backup with the patched one), so Restore always has a genuine stock copy.
4. **HAL surface is five `WifiPort` methods**
   (`nexmon_fw_active`/`nexmon_activate_firmware`/`nexmon_restore_firmware`/
   `nexmon_active`/`nexmon_swap`), each backed by a setuid C helper following
   the ADR-0006 pattern (fixed argv, no shell interpolation). `nexmon_swap()`
   refuses to toggle monitor mode unless `nexmon_fw_active()` is confirmed
   true first — the same SDIO-hang guard mentioned above, enforced in both
   `RealWifiHAL` and `MockWifiHAL`.
5. **Only `-m1` (no radiotap) is ever invoked.** The toggle helper has no
   argument path that reaches `-m2`; it is not a configuration option.
6. **No frame injection is exposed.** This is a passive sniffer only.
7. **Ships as two new, isolated tools (category WiFi), with firmware
   management and monitor-mode consumption deliberately separated:**
   - `tools/wifi/nexmon.py` ("Nexmon") owns only the firmware lifecycle —
     Activate and Restore (reusing the pre-0018 warning→run→reboot-notice
     screen pattern) — since both are reboot-gated and risky enough to
     deserve one dedicated place. It does **not** toggle monitor mode
     itself.
   - `tools/wifi/nexmon_monitor.py` ("Nexmon Sniffer") is a *consumer*: it
     turns nexmon monitor mode on for its own capture session and off when
     it stops (`wifi_nexmon_swap`), exactly like the existing USB-dongle
     tools turn their own monitor mode on/off around a capture session
     (`tools/wifi/packet_monitor.py`). It gates on firmware being active via
     a new `NexmonGate` (`flint/ui/nexmon_unavailable.py`, mirroring the
     dongle path's `MonitorGate`) and, when blocked, tells the user to go
     activate it in the Nexmon tool first — rather than offering its own
     Activate/Restore flow.
   - Both reuse the existing generic `wifi_sniff_packets` HAL method
     pointed at `wlan0` for the frame-rate counter. Neither touches or
     extends the 14 existing USB-dongle monitor-mode tools, `MonitorGate`,
     or `wifi_manager.py`'s dongle-based Monitor Setup screen — those stay
     exactly as ADR-0018 left them. Any future consumer tool that needs
     nexmon monitor mode follows the same `NexmonGate`-plus-pointer pattern
     instead of duplicating firmware-management UI.
8. **ADR-0018's decision is not reversed.** The USB dongle remains flint's
   default, primary, injection-capable monitor-mode path. This ADR adds a
   second, narrower, CardputerZero-only, sniff-only path alongside it.

## Consequences

- Users on CardputerZero gain a no-extra-hardware way to passively sniff
  802.11 frames, at the cost of a firmware downgrade (7.95.75 → 7.95.49) and
  a mandatory reboot between Activate and first use.
- The 14 existing monitor-mode tools (deauth, beacon spam, handshake capture,
  etc.) still require a USB dongle — porting them to the native sniff-only
  path is explicitly out of scope here and tracked as a backlog GitHub issue,
  since several of them need injection, which this chip cannot do at all.
- A `.deb` build now has a network dependency for `deb-arm64`
  (`fetch-nexmon-artifacts`) that the other two `.deb` targets don't have.
  CI build failures on that step must not be silently ignored.
- Any future nexmon firmware update (new chip revision, new flint-cpz build)
  requires manually publishing a new GitHub Release and bumping
  `NEXMON_RELEASE_TAG` in the flint `Makefile` — there is no automatic
  "latest" resolution, by design (build reproducibility).

## Alternatives Considered

1. **Vendor the firmware binaries directly in the flint repo.** Rejected:
   keeps the repo free of binary blobs and a manual-commit step out of the
   release flow, at the cost of requiring network access during
   `deb-arm64` builds (acceptable — CI already needs network for everything
   else).
2. **Full DKMS-based install (the pre-ADR-0018 approach, ADR-0016).**
   Rejected: adds a kernel module build/install step for a device that never
   needs one here — the firmware-swap-only path achieves the same outcome
   (monitor mode on this chip) with far less moving machinery and no
   kernel-version coupling.
3. **Retrofit the 14 existing monitor-mode tools onto this native path now.**
   Rejected for this change: most of them use injection (deauth, beacon
   spam, EAPOL inject, evil twin's deauth step), which this chip's nexmon
   patch does not support at all. Retrofitting would need a per-tool
   capability split (sniff-only vs. needs-injection) that is better designed
   once, as its own backlog item, than rushed alongside this firmware/HAL
   work.

## Amendment — 2026-12-12 (ADR-0035)

The firmware-lifecycle tool in item 7 is no longer a standalone
`tools/wifi/nexmon.py`. It became the **Firmware** view of the Settings hub
(`tools/wifi/wifi_manager.py` + `tools/wifi/_firmware_view.py`), reached via
`Wi-Fi > Settings > Firmware` (slot 7 on the Status view). The
`nexmon_monitor.py` consumer tool and its `NexmonGate` pointer are unchanged
apart from that path. The principle in item 7 — firmware lifecycle separate
from monitor-mode consumption — still holds; the firmware side is now a
shared Settings view instead of its own tool entry.

## Amendment — 2026-12-12 (issue #181: injection is feasible)

The "no injection, unconditionally" rationale below is **superseded, not the
product decision**. A real-hardware investigation (issue #181) wrote the
missing injection path and verified transmission over the air:

- The upstream-reserved `NEX_INJECT_FRAME=408` (`nexioctls.h`) is now
  implemented in this chip's `wlc_ioctl_hook`, mirroring BCM43430a1's
  `sendframe.c`: `pkt_buf_get_skb` → `wlc_d11hdrs` → `wlc_get_txh_info` →
  `wlc_txfifo` (ROM wrappers `0x8929FC` / `0x82B8FC` / `0x834194`), with the
  scb written to the pktpool `pkttag` slot at `p+0x28` (load-bearing — the
  43439 `sk_buff` has no named `scb` field; omitting it crashes the firmware
  on first frame). See `flintdevices/nexmon` branch `flint-cpz`, commit
  `619a2d22`.
- Proven: an injected probe request (`SSID "FLINT42"`) from the cpz `wlan0`
  (`f0:40:af:90:2c:80`, channel 4) was captured by an independent ESP32 radio
  (Bruce/Marauder sniffer). Deauth/EAPOL/beacon-spam frame formats still need
  per-attack verification; only raw management-frame TX is proven so far.
- **Not production-ready for sustained injection.** In `-m1` monitor mode each
  injected frame leaks its packet (the TX-complete path never frees it in
  monitor mode), so the packet pool exhausts after ~8–16 frames and
  `pkt_buf_get_skb` blocks forever — the SDIO bus wedges (`brcmf_proto_bcdc_msg
  failed w/status -110`) and needs a reboot. Managed-associated injection is
  stable (90+ frames) but is channel-/AP-bound, so it cannot drive deauth/beacon
  spam on arbitrary channels. Manual free/deferred free/`txpktpend=0` all fail
  (crash or not fixed). Tracked as a follow-up; until the TX-complete leak is
  fixed in the firmware, deauth/beacon-spam/eapol-inject stay dongle-only.

Corrections to the body: "transmit-side attacks are out of scope, unconditionally",
"this chip cannot do [injection] at all", and "this chip's nexmon patch does not
support [injection] at all" are all wrong as capability statements (they were only
"no upstream `injection.c` exists"). The decisions/scope they backed are unchanged:
flint still ships this path **sniff-only** (Decision item 6), the USB dongle remains
the default injection-capable path (Decision item 8, ADR-0018), and per-tool
retrofitting for on-chip injection stays a backlog item (Alternatives item 3).
