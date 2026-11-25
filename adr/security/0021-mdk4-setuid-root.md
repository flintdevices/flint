# ADR-0021

Title: setuid root on the vendor mdk4 binary (not setcap) for Beacon Spam
Status: Accepted
Category: Security
Tags: [security, setuid, mdk4, beacon-spam, wifi, packaging, capabilities]
Keywords: mdk4, geteuid, setuid, setcap, cap_net_raw, cap_net_admin, beacon_spam, osdep_start, flint-community#3
Summary: mdk4 checks `geteuid() != 0` and refuses to run under file capabilities alone, then calls `setuid(getuid())` itself right after opening the raw socket. postinst raises the vendor /usr/sbin/mdk4 binary to setuid root (4755), the same way it already handles flint's own wrappers, instead of `setcap`. Elevation is bounded by mdk4's own internal privilege drop.
Related: ADR-0005, ADR-0006
Date: 2026-11-25

---

## Context

`tools/wifi/beacon_spam.py` runs `mdk4 <iface> b -f <ssid_file> -c <channel>` via
`hal.sys_spawn()` as the unprivileged flint user. On device this failed with
`ERR: mdk4 exit 1`, and — once the tool's subprocess output was surfaced (see the UI fix in
this same change) — the real message from mdk4 itself:

```
ERROR: mdk4 requires root privileges.
```

(reported in flint-community#3, reproduced on a Cardputer Zero / Debian ARM64 install with
mdk4 4.2 from `/usr/sbin/mdk4`).

mdk4's `main()` (`src/mdk4.c`, aircrack-ng/mdk4) checks `geteuid() != 0` unconditionally
before doing anything else, and dies with that exact message if it isn't 0. This is a literal
effective-UID check — it does **not** consult `getuid()`, libcap, or any `CAP_NET_RAW` /
`CAP_NET_ADMIN` bit. `setcap cap_net_raw,cap_net_admin=eip /usr/sbin/mdk4` (the pattern
`postinst` already uses for `arp-scan`, `iw`, `nmap`) grants capabilities but never changes
`geteuid()`, so it cannot satisfy this check — confirmed by reading the upstream source, not
by capability semantics alone.

Immediately after this check, mdk4 calls `osdep_start()` to open the raw 802.11 socket, then
calls `setuid(getuid())` to drop back to the invoking user's real UID for the rest of its
run. In other words: mdk4 is written to be installed setuid root and to self-drop privilege
once the socket is open — this is also how Kali/aircrack-ng traditionally ship it.

This is a different shape of problem from the `airmon-ng` case in ADR-0006's amendment:
`airmon-ng` is a `#!` shell script, where the kernel ignores the setuid bit entirely (no
elevation is possible regardless of ownership/mode), so it was removed as a monitor-mode path
outright. `mdk4` is a real ELF binary, so a `root:root 4755` setuid bit is honored by the
kernel exactly as designed, and the binary's own code immediately narrows that elevation back
down. Setuid-root is viable here where it was not for `airmon-ng`.

## Decision

Raise `/usr/sbin/mdk4` to `root:root 4755` in `postinst`, in the same block that already
raises flint's own setuid helpers (ADR-0006) — not in the `setcap` loop, since `setcap` cannot
satisfy mdk4's `geteuid()` check. Guarded by `[ -f /usr/sbin/mdk4 ]`, since mdk4 is an optional
system package flint does not install (same convention as `arp-scan` / `iw` / `nmap`).

Also reapply the bit from `flint-caps.service`'s `ExecStart`, alongside the existing `setcap`
reapplication: an `apt` upgrade of the `mdk4` package overwrites the file and resets its mode
to the package's shipped `0755`, which would silently regress this fix on the next `mdk4`
version bump without a flint action to restore it.

Document the row in `docs/privilege-model.md`'s capability map under its own heading, distinct
from flint's wrapper table (`mdk4` is vendor code audited upstream, not code this project wrote
or can change — the self-drop-after-open behavior is relied on, not re-implemented).

`beacon_spam.py` needed no change to run privileged — it already calls `mdk4` by argv through
`hal.sys_spawn()` with no shell. The gap was purely in `postinst` provisioning.

## Alternatives Considered

1. **`setcap cap_net_raw,cap_net_admin=eip /usr/sbin/mdk4`** *(rejected)*: does not satisfy
   `geteuid() != 0`; confirmed by reading `src/mdk4.c` — not a theory to test on hardware.

2. **A flint-authored setuid wrapper (`flint-mdk4-run`), per the ADR-0006 pattern** *(rejected,
   for now)*: mdk4 already performs its own bounded privilege drop immediately after opening
   the socket, so a wrapper would add a second mechanism doing the same job the vendor binary
   already does, for no reduction in exposure. Revisit if a future mdk4 use needs tighter argv
   validation than `beacon_spam._build_argv()` already provides (fixed flags, a
   ParamScreen-typed channel/iface/mode).

3. **Run beacon_spam's mdk4 call through `sudo`** *(rejected)*: same objection as ADR-0006
   Alternative 3 — requires sudo present and configured, harder to audit than a fixed-mode
   binary.

## Consequences

- One more setuid-root binary beyond flint's own six wrappers, but it is vendor code flint
  does not author or patch; the audit surface is "does mdk4 still self-drop after
  `osdep_start()`", checked against upstream source, not against flint's own code.
- `postinst` and `flint-caps.service` must both raise and reapply the bit — an upgrade of the
  system `mdk4` package resets it, same risk class as `hostapd`/`dnsmasq` losing their
  capability bits on reinstall (ADR-0005).
- Unlike flint's own wrappers, there is no argv validation layer between flint and mdk4 beyond
  `beacon_spam._build_argv()`'s own typed, fixed-shape construction (mode/channel/iface come
  from `ParamScreen`, not raw user text).
- Verified by reading upstream mdk4 source (`geteuid()` check, then `setuid(getuid())` after
  `osdep_start()`); not yet re-verified against the reporter's physical hardware after this
  change ships — flagged back to them in flint-community#3.
