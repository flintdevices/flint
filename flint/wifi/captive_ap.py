"""Shared hostapd + dnsmasq + NAT setup for rogue-AP tools (Evil Portal,
Evil Twin) — bringing up a captive AP that serves DHCP and NATs/redirects
traffic to a local HTTP server.

Extracted 2026-12-24 after the exact same three bugs were found and fixed
twice, independently, in evil_portal and evil_twin, all confirmed on
hardware with a ComFast CF-922AC (mt76x2u) dongle:

1. The system's own dnsmasq.service (DNS cache, unrelated to NetworkManager)
   is enabled by default and binds 0.0.0.0:53 on every interface, so the
   portal's own dnsmasq always fails to bind with "Address already in use"
   unless that service is stopped first.
2. dnsmasq's default DHCP lease file (/var/lib/misc/dnsmasq.leases) lives in
   a root-owned directory the unprivileged flint user can't write to
   ("cannot open ... dnsmasq.leases") — every dnsmasq config needs its own
   `dhcp-leasefile=` line pointing somewhere flint-writable.
3. `ctx.hal.wifi_nat_up()`'s underlying setuid helper needs its real uid
   raised to 0 (not just effective uid) before exec'ing iptables, or
   iptables' nft backend silently refuses to run at all (see
   packaging/helpers/flint-nat-up.c) — already fixed at that layer, not
   something a caller of this module needs to handle.
"""
from __future__ import annotations

import time
from pathlib import Path
from typing import Any

_NETWORK_SERVICES = ("NetworkManager", "networking", "dhcpcd")


def stop_network_services(hal: Any) -> None:
    """Stop whichever network manager owns wlan interfaces, plus the
    system's own dnsmasq.service. Call before claiming the AP interface —
    NetworkManager otherwise races hostapd for control of the nl80211
    socket (intermittent "nl80211: deinit ifname=<iface>")."""
    for service in _NETWORK_SERVICES:
        code, _ = hal.sys_exec(["sudo", "systemctl", "stop", service])
        if code == 0:
            break
    hal.sys_exec(["sudo", "systemctl", "stop", "dnsmasq"])


def restore_network_services(hal: Any) -> None:
    """Mirror of stop_network_services(), called on teardown. The system
    dnsmasq.service restart is unconditional — unlike the managers above,
    it isn't one of several alternatives, it always needs restoring."""
    for service in _NETWORK_SERVICES:
        code, _ = hal.sys_exec(["sudo", "systemctl", "restart", service])
        if code == 0:
            break
    hal.sys_exec(["sudo", "systemctl", "restart", "dnsmasq"])


def writable_leasefile_line(path: str) -> str:
    """A `dhcp-leasefile=` dnsmasq config line pointing at a flint-writable
    path. Every dnsmasq config this module's callers write must include
    this — see module docstring, point 2."""
    return f"dhcp-leasefile={path}\n"


def kill_by_pidfile(pidfile: str, hal: Any) -> None:
    """Kill the process named in `pidfile` and wait for it to actually
    release its sockets. Sending SIGTERM doesn't mean it has exited yet —
    a quick stop+restart (e.g. retrying right after a failure) otherwise
    races the old process's shutdown and hits "Address already in use"
    (confirmed on hardware)."""
    try:
        pid = Path(pidfile).read_text().strip()
        if pid.isdigit():
            hal.sys_exec(["kill", pid])
            for _ in range(20):  # up to ~2s
                code, _ = hal.sys_exec(["kill", "-0", pid])
                if code != 0:
                    break
                time.sleep(0.1)
            else:
                hal.sys_exec(["kill", "-9", pid])
        Path(pidfile).unlink(missing_ok=True)
    except (FileNotFoundError, OSError):
        pass


def start_hostapd(hal: Any, conf_path: str, pidfile: str) -> None:
    code, out = hal.sys_exec(["hostapd", "-B", "-P", pidfile, conf_path])
    if code != 0:
        raise RuntimeError(f"hostapd failed: {out[:80]}")


def start_dnsmasq(hal: Any, conf_path: str, pidfile: str) -> None:
    code, out = hal.sys_exec([
        "dnsmasq", f"--conf-file={conf_path}", f"--pid-file={pidfile}",
    ])
    if code != 0:
        raise RuntimeError(f"dnsmasq failed: {out[:80]}")


def teardown_captive_ap(
    hal: Any, iface: str, hostapd_pidfile: str, dnsmasq_pidfile: str,
) -> None:
    """Full teardown: kill hostapd/dnsmasq, release NAT and the AP
    interface, then hand the network stack back. Used both for a clean
    stop and for a failed setup's cleanup path — a partial failure (e.g.
    hostapd succeeds but dnsmasq fails) must not leave hostapd running and
    NetworkManager stopped with no cleanup, which otherwise leaves the
    device with no working WiFi until manually recovered."""
    kill_by_pidfile(hostapd_pidfile, hal)
    kill_by_pidfile(dnsmasq_pidfile, hal)
    hal.wifi_nat_down()
    hal.wifi_ap_down(iface)
    restore_network_services(hal)
