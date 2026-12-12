# ADR-0006

Title: setuid C wrappers for privileged network operations (monitor mode and AP lifecycle)
Status: Accepted
Category: Security
Tags: [security, setuid, monitor-mode, ap, hostapd, dnsmasq, iptables, hal, packaging]
Keywords: airmon-ng, setuid, ip link, ip addr, iptables, sysctl, iw, monitor mode, flint-iface-monitor, flint-iface-managed, flint-ap-up, flint-ap-down, flint-nat-up, flint-nat-down, cap_net_admin, cap_net_bind_service
Summary: Minimal setuid C wrappers in /usr/lib/flint/helpers/ cover all privileged network operations — monitor/managed mode switching and AP lifecycle (IP config, NAT, IP forwarding). Each wrapper performs one fixed atomic sequence with validated arguments via execv(), no shell. The wrappers are the ONLY monitor-mode path; airmon-ng is never used.
Related: ADR-0005, ADR-0001
Date: 2026-06-17
Amended: 2026-11-25 (airmon-ng rejected as a monitor-mode path; flint-community#4)

---

## Context

flint requires two classes of privileged network operations:

**Monitor mode** (original scope): `ip link set <iface> down/up` and `iw dev <iface> set
type monitor/managed`. Originally the HAL preferred `airmon-ng` when installed and used the wrappers only as a
fallback; see *Amendment* below — that preference was a bug.

**AP lifecycle** (expanded scope): Three tools (evil_portal, karma, evil_twin) share an
identical privileged sequence to bring up a rogue AP:

1. `ip link set <iface> up`
2. `ip addr flush dev <iface>`
3. `ip addr add <gateway>/24 dev <iface>`
4. `iptables -t nat -F` + PREROUTING/POSTROUTING rules
5. `sysctl -w net.ipv4.ip_forward=1`

And a matching teardown:

1. `iptables -t nat -F`
2. `ip addr flush dev <iface>`
3. `sysctl -w net.ipv4.ip_forward=0`

All require `CAP_NET_ADMIN` or root. Without wrappers these calls fail with
`RTNETLINK answers: Operation not permitted` when flint runs unprivileged.

`hostapd` and `dnsmasq` are long-lived daemons managed by the tools via PID files — they
are not wrapped. Instead they gain `cap_net_bind_service,cap_net_admin=eip` via `setcap`
in `postinst` and `flint-caps.service` (consistent with ADR-0005).

## Decision

Setuid C wrappers installed in `/usr/lib/flint/helpers/` as `root:root 4755`:

| Wrapper | Arguments | Operations |
|---|---|---|
| `flint-iface-monitor` | `<iface>` | `ip link set down` + `iw set type monitor` + `ip link set up` |
| `flint-iface-managed` | `<iface>` | `ip link set down` + `iw set type managed` + `ip link set up` |
| `flint-ap-up` | `<iface> <gateway_cidr>` | `ip link set up` + `ip addr flush` + `ip addr add` |
| `flint-ap-down` | `<iface>` | `ip addr flush` |
| `flint-nat-up` | `<iface>` | `iptables -t nat -F` + PREROUTING (80→80, 53→53) + MASQUERADE + `sysctl ip_forward=1` |
| `flint-nat-down` | — | `iptables -t nat -F` + `sysctl ip_forward=0` |

Input validation enforced in C before any `execv`:
- `<iface>`: matches `^[a-zA-Z0-9_-]{1,15}$`, no path separators
- `<gateway_cidr>`: matches `^\d{1,3}(\.\d{1,3}){3}/\d{1,2}$`, octet range checked

For monitor mode the wrappers are the **only** path. The HAL (`RealWifiHAL.monitor_mode()` /
`disable_monitor_mode()`) always calls `flint-iface-monitor` / `flint-iface-managed`; it
never probes for or invokes `airmon-ng`. A failing wrapper raises `FlintHWUnavailableError`
carrying the wrapper's output — there is no silent fallback to another tool.

The HAL exposes wrapper calls through new functions (`wifi_ap_up`, `wifi_ap_down`). Tools
call the HAL — never the wrappers directly.

`hostapd` and `dnsmasq` gain `cap_net_bind_service,cap_net_admin=eip` via `setcap` in
`postinst` and `flint-caps.service`.

## Alternatives Considered

1. **`setcap cap_net_admin=eip /sbin/ip` and `/sbin/iptables`:** Generic binaries with broad
   capability grant allow any process to reconfigure the network arbitrarily. Attack surface
   too broad.

2. **`netdev` group + udev rules:** Behavior is distribution-dependent and not reliable across
   Debian, Ubuntu, and Raspbian targets.

3. **`sudoers.d/flint` allowlist:** Requires sudo present and configured, harder to audit
   than a binary with a fixed argv.

4. **`airmon-ng` (aircrack-ng) with `setcap cap_net_raw,cap_net_admin=eip`** *(rejected
   2026-11-25)*: `airmon-ng` is a `#!` shell script. The kernel ignores file capabilities on
   scripts, and the script itself exits with `Run it as root` on a UID check, so no capability
   grant can make it work for an unprivileged flint. The original HAL selected it whenever
   `which airmon-ng` succeeded, which made monitor mode fail on every install where
   `aircrack-ng` (a `Recommends`) was present. It also bypassed the validated-argv guarantee
   of the wrappers.

## Consequences

- Six setuid binaries total in `/usr/lib/flint/helpers/`, each < 100 lines C, statically
  compiled and auditable.
- evil_portal, karma, and evil_twin replace direct `ip`/`iptables`/`sysctl` calls with
  `ctx.hal.wifi_ap_up()` / `ctx.hal.wifi_ap_down()` HAL calls.
- NAT rules are fixed (port 80 → 80, port 53 → 53). Tools needing different redirect rules
  must request a new wrapper — intentional friction against scope creep.
- `run-dev` and `postinst` must install all six wrappers.
- `postinst` and `flint-caps.service` must add `setcap` for `hostapd` and `dnsmasq`.
- Audit: `ls -la /usr/lib/flint/helpers/` must show `-rwsr-xr-x root root` on all six files.

## Amendment — 2026-11-25 (flint-community#4)

- **Decision change:** `airmon-ng` is removed from the monitor-mode path entirely (see
  Alternative 4). The HAL no longer checks for its presence.
- The `airmon_ng` shell tool was removed: every action (including `check`) hits the root UID
  check, so it could not run unprivileged. It is replaced by the `monitor_mode` tool
  (`tools/wifi/monitor_mode.py`), which lists monitor-capable adapters through the new HAL
  call `wifi_interfaces()` and switches them via `wifi_monitor_mode()` /
  `wifi_disable_monitor_mode()` — i.e. through the wrappers, never directly.
- `postinst`, `flint-caps.service` and `make sync-live` no longer `setcap` `airmon-ng`.
  `aircrack-ng` stays a `Recommends` for `aireplay-ng` / `airodump-ng`. Installs upgraded
  from earlier versions keep a harmless leftover capability on the script.
- Guard: `tests/test_hal_real_wifi.py` asserts the HAL calls the wrappers and never
  `airmon-ng`, even when `which airmon-ng` succeeds.
- Hardware caveat: the wrappers use `ip` + `iw ... set type monitor`. Out-of-tree USB
  drivers (e.g. rtl88x2bu on the TP-Link Archer T3U Plus from the report) may not support
  that sequence; this is unverified on hardware and not covered by this decision.

## Amendment — 2026-12-12 (ADR-0035)

The `monitor_mode` tool (`tools/wifi/monitor_mode.py`) referenced above was
absorbed into the Settings hub as its **Monitor** view
(`tools/wifi/_monitor_view.py`, `Wi-Fi > Settings > Monitor`). It still
lists adapters through `wifi_interfaces()` and switches them via
`wifi_monitor_mode()` / `wifi_disable_monitor_mode()` — i.e. through the
wrappers, never directly. The wrapper-only rule is unchanged.
