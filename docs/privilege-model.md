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
┌──────────────────────────────┐   ┌──────────────────────────────┐   ┌──────────────────────────────┐
│ SETCAP binaries              │   │ setuid wrappers (flint-owned) │   │ setuid vendor binaries       │
│ arp-scan   cap_net_raw+admin │   │ flint-iface-monitor <iface>  │   │ mdk4  (self-drops after open)│
│ iw         cap_net_raw+admin │   │ flint-iface-managed <iface>  │   └──────────────────────────────┘
│ nmap       cap_net_raw+admin │   │ flint-hid-gadget <m> <p>...  │
│ airodump-ng cap_net_raw+admin│   └──────────────────────────────┘
└──────────────────────────────┘

┌──────────────────────────────────────────────────────┐
│ Python venv interpreter                              │
│ /opt/flint/.venv/bin/python3                         │
│   cap_net_raw=eip             (scapy raw sockets)    │
│   cap_net_bind_service=eip    (Evil Portal :80)      │
└──────────────────────────────────────────────────────┘
```

## Capability map

| Binary | Capability | Justification |
|--------|-----------|---------------|
| `/usr/sbin/arp-scan` | `cap_net_raw,cap_net_admin=eip` | Raw Ethernet frames for ARP |
| `/usr/sbin/iw` | `cap_net_raw,cap_net_admin=eip` | nl80211 channel/mode queries |
| `/usr/bin/nmap` | `cap_net_raw,cap_net_admin=eip` | SYN scan and raw packet probes |
| `/usr/sbin/airodump-ng` | `cap_net_raw,cap_net_admin=eip` | Opens a `PF_PACKET` socket on the monitor-mode interface to capture 802.11 frames (Device Finder's USB-dongle AP/client discovery); without it the process exits immediately with "Operation not permitted" and the caller never sees an error — confirmed on hardware with a ComFast CF-922AC (mt76x2u) |
| `/opt/flint/.venv/bin/python3` | `cap_net_raw,cap_net_bind_service=eip` | scapy raw socket sniffing (probe/beacon/PMKID/deauth); Evil Portal's embedded HTTP server binding port 80 — without `cap_net_bind_service`, `HTTPServer(("0.0.0.0", 80), ...)` raises `PermissionError` every time (confirmed on hardware) |
| `/usr/lib/flint/helpers/flint-iface-monitor` | setuid root | `ip link set type monitor` — see wrapper contract |
| `/usr/lib/flint/helpers/flint-iface-managed` | setuid root | `ip link set type managed` — see wrapper contract |
| `/usr/lib/flint/helpers/flint-ap-up` | setuid root | `ip link set`, `ip addr add` require CAP_NET_ADMIN |
| `/usr/lib/flint/helpers/flint-ap-down` | setuid root | `ip addr flush` requires CAP_NET_ADMIN |
| `/usr/lib/flint/helpers/flint-nat-up` | setuid root | `iptables`, `sysctl` require CAP_NET_ADMIN + root |
| `/usr/lib/flint/helpers/flint-nat-down` | setuid root | `iptables`, `sysctl` require CAP_NET_ADMIN + root |
| `/usr/lib/flint/helpers/flint-cap-overlay` | setuid root | `dtoverlay` (loads the Cap NFC SPI overlay so `/dev/spidev0.2` exists) requires root — see ADR-0019 |
| `/usr/lib/flint/helpers/flint-hid-gadget` | setuid root | Reconfigures the BadKB USB HID gadget's identity (manufacturer/product/VID/PID) in configfs; configfs string/ID files require root and the gadget must be unbound from its UDC while writing them — see ADR-0032 |
| `hostapd` | `cap_net_raw,cap_net_admin,cap_net_bind_service=eip` | AP daemon needs raw socket bind and netlink; cap_net_admin alone fails nl80211 interface init on brcmfmac (confirmed on hardware) — cap_net_raw is also required |
| `dnsmasq` | `cap_net_raw,cap_net_bind_service,cap_net_admin=eip` | DHCP/DNS daemon needs privileged port bind; cap_net_raw is required for DHCP lease ping checks / raw socket use (confirmed on hardware: "missing required capability NET_RAW" without it) |
| `/usr/sbin/mdk4` | setuid root (4755) | Checks `geteuid() != 0` itself ("mdk4 requires root privileges."); file capabilities cannot satisfy that check. Calls `setuid(getuid())` internally right after opening the raw socket, so elevation is bounded by mdk4's own code, not by flint — see ADR-0021. Vendor binary, not a flint wrapper: optional like `arp-scan`/`iw`/`nmap`, guarded by `[ -f /usr/sbin/mdk4 ]`. |

## Wrapper contract

Most wrappers take a validated interface name (`flint-ap-up` also takes a gateway CIDR); `flint-nat-down` and
`flint-cap-overlay` take no arguments and reject any. `flint-cap-overlay` loads one fixed device-tree
overlay (`spi0-spidev2-gpio22-overlay`) with a compile-time argv and a fixed `PATH`. `flint-hid-gadget`
takes `<manufacturer> <product> <vid> <pid>` and performs no `execv()` at all — it writes directly to
fixed configfs paths under `/sys/kernel/config/usb_gadget/flint-hid` and to `/etc/flint/hid-gadget.conf`.

**Validation rules:** characters `[a-z0-9_-]`, length 1–15, not `"lo"`. `flint-hid-gadget` instead
requires `vid`/`pid` to be exactly 4 hex digits and `manufacturer`/`product` to be printable ASCII,
1–32 bytes, no `'` (the persisted config file single-quotes each value).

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

- **Web server process isolation** — `flint/web/` shares the flint process. Future work.

## Bluetooth

BLE tools (`findmy_beacon`, `ble_spam`, …) go through `RealBtHAL`, which runs `hcitool`
via `sudo` (relies on the default `pi` user's passwordless sudo, not a capability bit).

Some images/overlays leave the Bluetooth radio soft rfkill-blocked, which makes `hci0`
stay `DOWN` (`bluetoothctl show` reports `PowerState: off-blocked`) — every HCI command
then fails with no visible error reaching the user (confirmed on hardware, 2026-11-30).
`postinst` clears the soft block on every rfkill device of type `bluetooth` at install
time, and `flint-caps.service` reapplies it on every boot, since `systemd-rfkill` can
otherwise restore a persisted blocked state across reboots.

## Capability reapplication

`flint-caps.service` (a systemd oneshot) reapplies all capability bits on every boot.
This means capability bits survive pip reinstalls that would otherwise strip `setcap` from the
Python interpreter.

Verify:
```bash
systemctl status flint-caps.service
getcap /opt/flint/.venv/bin/python3
ls -la /usr/sbin/mdk4   # should show -rwsr-xr-x root root (if mdk4 is installed)
```

## A note on vendor binaries that need root, not capabilities

Not every privileged binary accepts `setcap`. Some check `geteuid() != 0` directly in their
own code (not a kernel capability check at all), and no file capability can satisfy that.
Read the binary's source (or disassemble it) before assuming `setcap` will work — `mdk4` is
the current example (ADR-0021). If a vendor binary needs real root and is a genuine ELF
executable that drops privilege on its own after acquiring what it needs, raising it to
`root:root 4755` next to flint's own wrappers — guarded by a file-existence check if it is
optional — is preferable to writing a new flint-owned wrapper around code we don't control.

## Device-node access via udev

Some hardware is reached through a device file (`/dev/...`) rather than a
binary that needs capabilities. For those, a udev rule grants group ownership
instead of setcap/setuid — the device file itself becomes group-readable/
writable, and the target user is added to that group at install time.

| Device | Group | Rule file | Justification |
|--------|-------|-----------|----------------|
| `/dev/hidg*` | `flint-hid` | `/lib/udev/rules.d/99-flint-hid.rules` | USB HID gadget output for the BadKB tool (`hid_inject`) — root-owned (0600) by default |

### How to add a new device-node rule

1. Create a dedicated system group in `postinst` (`groupadd --system <name>`)
   rather than reusing an unrelated one like `video`/`gpio` — keep capability
   boundaries legible.
2. Add the target user to that group (`usermod -aG <name> "$TARGET_USER"`).
3. Write a rule under `/lib/udev/rules.d/`: `KERNEL=="<pattern>", MODE="0660", GROUP="<name>"`.
4. `udevadm control --reload-rules && udevadm trigger` so it applies without a reboot.
5. Add a row to the table above and document the device in this file.
