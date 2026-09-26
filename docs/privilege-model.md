# Privilege Model

flint runs as an unprivileged user. Elevated privileges are held only by specific binaries,
not the flint process itself.

## Threat model

- flint runs on an offensive security device exposed to hostile networks.
- The web server (`flint/web/`) runs in the same process — a parser vulnerability must not
  yield elevated access.
- User input is untrusted. `hal_sys_exec` always receives `argv[]` — no shell interpolation.

## Architecture

```
┌─────────────────────────────────┐
│  flint process (unprivileged)   │
│  user: flint / pi               │
│  no CAP_NET_*, no setuid        │
└────────────┬────────────────────┘
             │ hal_sys_exec(argv[])
    ┌────────┴──────────────────────────────────────┐
    │                                               │
    ▼                                               ▼
┌──────────────────────────────┐   ┌──────────────────────────────┐
│ SETCAP binaries              │   │ setuid wrappers              │
│ airmon-ng  cap_net_raw+admin │   │ /usr/lib/flint/helpers/      │
│ arp-scan   cap_net_raw+admin │   │ flint-iface-monitor <iface>  │
│ iw         cap_net_raw+admin │   │ flint-iface-managed <iface>  │
│ nmap       cap_net_raw+admin │   └──────────────────────────────┘
└──────────────────────────────┘

┌──────────────────────────────────────────────────────┐
│ Python venv interpreter                              │
│ /opt/flint/.venv/bin/python3   cap_net_raw=eip       │
│ (for scapy raw socket operations)                    │
└──────────────────────────────────────────────────────┘
```

## Capability map

| Binary | Capability | Justification |
|--------|-----------|---------------|
| `/usr/sbin/airmon-ng` | `cap_net_raw,cap_net_admin=eip` | Monitor mode setup via nl80211 |
| `/usr/sbin/arp-scan` | `cap_net_raw,cap_net_admin=eip` | Raw Ethernet frames for ARP |
| `/usr/sbin/iw` | `cap_net_raw,cap_net_admin=eip` | nl80211 channel/mode queries |
| `/usr/bin/nmap` | `cap_net_raw,cap_net_admin=eip` | SYN scan and raw packet probes |
| `/opt/flint/.venv/bin/python3` | `cap_net_raw=eip` | scapy raw socket sniffing (probe/beacon/PMKID/deauth) |
| `/usr/lib/flint/helpers/flint-iface-monitor` | setuid root | `ip link set type monitor` — see wrapper contract |
| `/usr/lib/flint/helpers/flint-iface-managed` | setuid root | `ip link set type managed` — see wrapper contract |
| `/usr/lib/flint/helpers/flint-ap-up` | setuid root | `ip link set`, `ip addr add` require CAP_NET_ADMIN |
| `/usr/lib/flint/helpers/flint-ap-down` | setuid root | `ip addr flush` requires CAP_NET_ADMIN |
| `/usr/lib/flint/helpers/flint-nat-up` | setuid root | `iptables`, `sysctl` require CAP_NET_ADMIN + root |
| `/usr/lib/flint/helpers/flint-nat-down` | setuid root | `iptables`, `sysctl` require CAP_NET_ADMIN + root |
| `/usr/lib/flint/helpers/flint-cap-overlay` | setuid root | `dtoverlay` (loads the Cap NFC SPI overlay so `/dev/spidev0.2` exists) requires root — see ADR-0019 |
| `hostapd` | `cap_net_raw,cap_net_admin,cap_net_bind_service=eip` | AP daemon needs raw socket bind and netlink; cap_net_admin alone fails nl80211 interface init on brcmfmac (confirmed on hardware) — cap_net_raw is also required |
| `dnsmasq` | `cap_net_raw,cap_net_bind_service,cap_net_admin=eip` | DHCP/DNS daemon needs privileged port bind; cap_net_raw is required for DHCP lease ping checks / raw socket use (confirmed on hardware: "missing required capability NET_RAW" without it) |

## Wrapper contract

Most wrappers take a validated interface name (`flint-ap-up` also takes a gateway CIDR); `flint-nat-down` and
`flint-cap-overlay` take no arguments and reject any. `flint-cap-overlay` loads one fixed device-tree
overlay (`spi0-spidev2-gpio22-overlay`) with a compile-time argv and a fixed `PATH`.

**Validation rules:** characters `[a-z0-9_-]`, length 1–15, not `"lo"`.

**No shell.** Each wrapper calls `execv()` with a literal argv — the interface name is never
interpolated into a shell string.

**One fixed operation per binary.** `flint-iface-monitor` does exactly:
`ip link set <iface> down && iw dev <iface> set type monitor && ip link set <iface> up`.
`flint-iface-managed` does the same with `type managed`.

**Audit:**
```bash
ls -la /usr/lib/flint/helpers/
# should show: -rwsr-xr-x root root flint-iface-monitor
#              -rwsr-xr-x root root flint-iface-managed
```

## How to add a new privileged binary

When adding a tool that wraps a binary needing `cap_net_raw` or `cap_net_admin`:

1. Add a `setcap` call to the `ExecStart` line of `flint-caps.service` in `packaging/postinst`.
2. Add the same `setcap` call to the immediate block in `postinst` (runs at install time).
3. Add a row to the capability map table above.
4. Update this document.

## What is NOT covered

- **Bluetooth** — operations still require `netdev` group membership. Tracked separately.
- **Web server process isolation** — `flint/web/` shares the flint process. Future work.

## Capability reapplication

`flint-caps.service` (a systemd oneshot) reapplies all capability bits on every boot.
This means capability bits survive pip reinstalls that would otherwise strip `setcap` from the
Python interpreter.

Verify:
```bash
systemctl status flint-caps.service
getcap /opt/flint/.venv/bin/python3
getcap /usr/sbin/airmon-ng
```
