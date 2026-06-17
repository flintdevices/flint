# ADR 0006 — setuid C wrappers for ip link interface mode changes

**Date:** 2026-06-17
**Status:** Accepted
**Category:** Security

## Context

Monitor mode setup requires `ip link set <iface> down/up` and `iw dev <iface> set type
monitor/managed`. The `airmon-ng` path (preferred) handles this when available and gains
`cap_net_admin` via SETCAP (ADR 0005 companion). The fallback path, used when airmon-ng
is absent, calls the generic `/sbin/ip` binary directly — which currently requires root.

## Decision

Create two minimal setuid C wrappers (`flint-iface-monitor`, `flint-iface-managed`)
installed in `/usr/lib/flint/helpers/` with `root:root 4755`. Each wrapper accepts exactly
one argument (a validated interface name) and performs one fixed sequence of `ip link` +
`iw` calls via `execv()` — no shell, no string interpolation.

The HAL's fallback path in `monitor_mode()` and `disable_monitor_mode()` calls these
wrappers instead of `ip link` directly.

## Alternatives rejected

**`setcap cap_net_admin=eip /sbin/ip`:** The generic `ip` binary performs any network
administration operation. Granting `cap_net_admin` to it would allow any process that can
exec `ip` to perform arbitrary network reconfiguration. Attack surface is too broad.

**`netdev` group + udev rules:** On some configurations `netdev` group grants `ip link`
access; on others it does not. Behavior is distribution-dependent and not reliable across
Debian, Ubuntu, and Raspbian targets.

**sudo + sudoers entry:** Requires editing `/etc/sudoers`, adds a dependency on sudo being
present and configured, and is harder to audit than a binary with a fixed argv.

## Consequences

The wrappers are small (< 100 lines C each), statically compiled, and auditable. The setuid
attack surface is minimal: one fixed operation, one validated argument. Adding new interface
operations requires a new wrapper binary — this is intentional friction against scope creep.

Audit: `ls -la /usr/lib/flint/helpers/` should show `-rwsr-xr-x root root` on both files.
