# ADR-0005

Title: Apply cap_net_raw to the Python venv interpreter
Status: Accepted
Category: Security
Tags: [security, capabilities, scapy, setcap, packaging]
Keywords: cap_net_raw, setcap, venv, scapy, postinst, flint-caps.service, raw socket
Summary: Apply cap_net_raw=eip to /opt/flint/.venv/bin/python3 via setcap in the .deb postinst. A flint-caps.service systemd oneshot reapplies the capability on every boot, surviving pip reinstalls that would otherwise strip it.
Related: ADR-0006
Date: 2026-06-17

---

## Context

flint uses scapy for Wi-Fi packet operations: probe request sniffing, beacon sniffing,
PMKID capture, and deauth injection. Scapy opens raw sockets directly from Python, which
requires `CAP_NET_RAW` on the calling process. Without it, all scapy-based tools fail
when flint runs unprivileged (APPLaunch or shell without sudo).

## Decision

Apply `cap_net_raw=eip` to `/opt/flint/.venv/bin/python3` via `setcap` in the `.deb`
`postinst`. A `flint-caps.service` systemd oneshot reapplies the bit on every boot,
surviving any pip reinstall or venv recreation that would otherwise strip it.

## Alternatives

1. **Subprocess C helpers for each scapy operation:** Wrapping every scapy call (sniff,
   sendp) in a dedicated setuid C binary would require a custom pcap-reading IPC protocol
   and would break scapy's streaming sniff API. High complexity, low benefit.

2. **Require sudo:** Acceptable for development but not for APPLaunch or any deployment
   where the flint user is unprivileged. Rejected as the end-state.

3. **setcap on the system python3:** Would affect all Python scripts on the system, not
   only flint. Rejected — the venv interpreter is scoped to `/opt/flint/.venv/`.

## Risk accepted

Any Python script runnable via `/opt/flint/.venv/bin/python3` gains `CAP_NET_RAW`.
Mitigations:
- The venv is owned by root and not writable by the flint user.
- No shell access to the venv interpreter is exposed via flint's attack surface.
- The web server (`flint/web/`) runs in-process and does not expose arbitrary code execution.

## Consequences

scapy-based tools work unprivileged. The capability is lost if the venv is deleted and
recreated without reinstalling the `.deb` — `flint-caps.service` handles the normal case
(pip install/upgrade); a full venv recreation requires `dpkg-reconfigure flint` or reinstall.
