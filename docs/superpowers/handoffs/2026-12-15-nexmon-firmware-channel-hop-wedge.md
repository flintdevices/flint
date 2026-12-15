# Handoff: fix the Nexmon firmware wedge at the root (not flint-side mitigation)

Date: 2026-12-15
Scope: `flintdevices/nexmon`, branch `flint-cpz` (local clone: `~/git/nexmon`, cpz clone: `~/nexmon`)
Related: `docs/superpowers/handoffs/2026-12-14-cpz-nexmon-device-finder.md` (original bug report + flint-side mitigation attempts), ADR-0040 (`adr/architecture/0040-nexmon-windowed-channel-scanning.md`)

## Goal

Two flint-side mitigations have been tried, hardware-tested, and both still let the
bug reproduce quickly. The next step is **not** another flint-side timing tweak — it's
root-causing the hang inside the Nexmon firmware patch itself. This has been done before
on this exact chip/patch (issues #176–#181, see "Prior art" below); this handoff is
written for whoever picks that work back up.

## Symptom (unchanged since the original handoff)

With onboard CYW43439 + the Nexmon `flint-cpz` patched firmware active, opening
Wi-Fi → Device Finder (or Beacon Monitor / Evil Twin Detect — same shared sweep code,
`tools/wifi/_iface.py::run_onboard_channel_sweep`) reliably wedges the firmware within
the first 1-3 channel hops:

```
channel hop: flint-nexmon-toggle channel failed: nexutil channel <N> timed out after 3 seconds
```

After the wedge, **every** subsequent nexmon command hangs too — including a bare
read-only `flint-nexmon-toggle status` probe. `dmesg` stays clean (no `brcmfmac -110`,
no SDIO/MMC errors). The only known recovery is a full device reboot.

## What's been ruled out (today's work, both on real hardware)

1. **Kernel/SDIO driver bug** — `dmesg` clean in every reproduction; `ip link show wlan0`
   still reports the interface present (`mode DORMANT`), just unresponsive to nexmon
   commands. This points at the firmware (or the nexmon-installed hooks inside it), not
   `brcmfmac` or the SDIO bus controller.
2. **flint Python-side race/timing** — `_iface.py` was changed twice and both changes were
   deployed to `cpz` and tested via the **real on-device UI** (WS screen-cast + key
   injection, not `flint-cli`, to match the user's exact repro path):
   - Mitigation 1 (committed, not yet merged): raise `_POST_CAPTURE_SETTLE_S` to 5.0s and
     cap at 60 channel changes per sweep (stop hopping, keep listening on last channel).
     Still reproduced (channel 1 → 6 timeout, early).
   - Mitigation 2 (committed, not yet merged): additionally throttle the main render loop
     via `ctx.ui_fps_cap = 2.0` during the sweep (same pattern as the NFC emulation
     GIL-starvation fix in `tools/nfc/nfc.py`), to rule out render-loop GIL contention
     delaying the nexmon subprocess call past its 3s bound. Measured CPU during the test:
     3-6% baseline, brief spikes to 32-55%, never sustained near 95%. **Still reproduced**
     (2nd hop → channel 6 timeout, then 3rd hop → channel 11 timeout on retry after reboot).
   - Conclusion: CPU/GIL contention is not the dominant cause. The 3s timeout itself is not
     being missed because the host is busy — the firmware itself is not responding.
3. **flint-cli vs real UI discrepancy** — confirmed both paths (`tools/wifi/device_finder.py`
   `init()` line ~139 and `cli_run()` line ~288) spawn the exact same
   `threading.Thread(target=self._worker, args=(self._iface,))`. Not a UI-only bug.

Per `superpowers:systematic-debugging`, 3+ fix attempts failed (this is the 5th across
both sessions, counting last session's socket/promisc variants) — this is the trigger to
stop patching symptoms and go architectural, which is what this handoff is for.

## Working hypothesis: the bug is inside the nexmon patch's RX hot path

Local clone: `~/git/nexmon`, branch `flint-cpz`, patch source at
`patches/bcm43439a0/7_95_49_2271bb6/nexmon/src/`.

Two nexmon-installed hooks are relevant:

- **`wlc_ioctl_hook()`** (`ioctl.c`, installed via
  `GenericPatch4(wlc_ioctl_hook, wlc_ioctl_hook + 1)` — a trampoline over the firmware's
  own `wlc_ioctl()`). It dispatches custom `NEX_*` IOCTLs (RSSI/MAC side-channel, RAM peek,
  chain-walk diagnostics, frame-injection attempt) and falls through
  (`ioctl.c:219`, `ret = wlc_ioctl(wlc, cmd, arg, len, wlc_if);`) to the **original,
  unmodified** firmware logic for everything else — which includes the standard
  chanspec-SET IOVAR that `nexutil -k<channel>/20` (i.e. `flint-nexmon-toggle channel`)
  uses. So every single IOCTL, including plain channel changes, passes through this
  patched trampoline first.

- **`wl_monitor_hook()`** (`monitormode.c`, installed via
  `BLPatch(flash_patch_76, wl_monitor_hook)`) runs on **every received frame** while
  monitor mode is active (this is true under passive `-m1`, which is the only mode flint
  uses — `-m2`/radiotap is already known to crash the SDIO bus and is never exposed to
  flint). This hook does non-trivial work per frame: it calls `resolve_chained_dev()`,
  which walks a chain of ROM-resident pointers to support the issue #180/#181 diagnostics.
  **The patch's own source comment documents that reading through part of this exact
  pointer chain was previously observed, live on hardware, to hang the firmware** — that
  finding is what issue #180's fix (`resolve_chained_dev`, `eefc7eaa`) was built around.

The open question is **whether that chain-walk / diagnostic code still runs
unconditionally in the current `flint-cpz` branch's RX hot path**, even under `-m1`, where
flint only needs RSSI/MAC/channel info and never needed the #180/#181 diagnostics at all.
If so, it's a plausible direct cause: an occasional per-frame read into a bad/stale pointer
in that chain would explain why the wedge is RF-traffic-dependent (only trips when a frame
with the right/wrong timing arrives) and why it wedges the whole firmware state afterward
(a stuck or faulted firmware core, not a one-off bad IOVAR) rather than just failing one
command.

A secondary, not-yet-ruled-out hypothesis: **reentrancy between the two hooks**. This
firmware is single-core and cooperatively scheduled. If `wlc_ioctl_hook()` (triggered by
our channel-set IOCTL) and `wl_monitor_hook()` (triggered by an in-flight RX frame) can
run concurrently or interleaved without protecting shared state, a channel-set arriving
while a frame is mid-processing could corrupt shared firmware state. This matches issue
#176's original finding ("setting chanspec right after a capture session ends...
reproducibly hangs the SDIO bus") and today's new finding that even unrelated status reads
hang afterward — consistent with corrupted shared state, not a single bad command.

**Neither hypothesis has been confirmed yet** — this is source-code-informed speculation,
not a verified root cause. `patch.c` (hook installation mechanism, `GenericPatch4`/`BLPatch`
addresses) and `version.c` were not yet fully read when this handoff was written; read them
first if more hook-installation context is needed.

## Prior art — this kind of firmware RE work has already succeeded here

The `flint-cpz` branch git log (`~/git/nexmon`, remote `flintdevices/nexmon`) shows this
exact hook has already been actively debugged and extended for related firmware hangs:

```
619a2d22 fix(bcm43439a0): route NEX_INJECT_FRAME through the d11 TX path
2622b85d fix(bcm43439a0): drop local NEX_INJECT_FRAME redefinition...
4d9a8039 feat(bcm43439a0): implement (untested) frame injection via wlan0's own xmit
6987f3d4 feat(bcm43439a0): add bounded RAM-only peek IOCTL for #181 call-graph tracing
eefc7eaa fix(bcm43439a0): resolve NULL-pointer in -m2 xmit chain -- not sufficient alone (#180)
f2f508c1 feat(bcm43439a0): extend RSSI/MAC side-channel with chanspec/datarate/mcs/noise/frametype (#177)
a63c5c50 feat(bcm43439a0): firmware-side MAC filter for the RSSI/MAC side-channel (#178)
3e15fae7 feat(bcm43439a0): capture xmit-chain pointer values via custom IOCTL (#180)
026f132d feat(bcm43439a0): expose per-frame RSSI + source MAC via custom IOCTL
```

Note: this is **newer** than what project memory currently says ("#181 injection confirmed
infeasible") — memory is stale here and should be re-verified against this log, not trusted
as current truth, before making claims about what's already been tried.

Useful existing infrastructure for the next debugging pass:
- A **bounded, RAM-only peek IOCTL** (`NEX_PEEK_RAM`/`NEX_SET_PEEK_ADDR` in `ioctl.c`,
  added for #181 call-graph tracing) already exists — this is a safe way to inspect live
  firmware state without a rebuild+reflash+reboot cycle per iteration.
- The #180/#181 diagnostic `chain_*` globals in `monitormode.c` already instrument the
  exact pointer-chain walk under suspicion here.

## Recommended next steps

1. Read `monitormode.c`'s `wl_monitor_hook()` in full and confirm whether the
   `resolve_chained_dev()` / `chain_*` diagnostic block still executes unconditionally on
   every RX frame, or whether it's (or can cheaply be) gated to only run when explicitly
   requested (e.g. only when a `NEX_PEEK_RAM`-style debug flag is set). If it's
   unconditional, that's the prime suspect — guard it off for normal `-m1` operation and
   retest.
2. In parallel/if (1) doesn't resolve it: use the existing `NEX_PEEK_RAM` IOCTL to probe
   firmware state live (no rebuild needed) immediately before/during a channel-hop, to try
   to catch the exact moment of corruption — e.g. poll a watchdog/heartbeat counter
   incremented at the top of `wlc_ioctl_hook()` and `wl_monitor_hook()` to detect
   reentrancy directly, rather than inferring it from timing correlation alone.
3. Build + flash a diagnostic-only patch (whichever of the above is chosen) and repeat the
   **exact same real-UI repro** used today: Wi-Fi → Device Finder, driven via the Web
   Server tool's `/ws/screen` remote control (script at
   `/tmp/claude-1000/s/463354714062/scratchpad/ws_remote.py` in this session's scratchpad —
   recreate it if gone; supports `snapshot` and `key <TOKEN> [...] [--wait=N] [--snap=...]`
   against the real on-device UI), while collecting CPU% (`/proc/stat` sampling — no
   `mpstat` on this device) and `dmesg` in parallel, exactly as done today.
4. **Safety**: firmware changes on this chip carry the same risk class as the #180/-m2 SDIO
   bus hang already documented — have a reboot plan ready for every flash+test cycle. Do
   not attempt `-m2`/radiotap under any circumstance; it's already confirmed to crash the
   SDIO bus and is out of scope entirely.
5. If root-causing in firmware turns out to be impractical in reasonable time, fall back to
   the three options already raised with the user (remove channel-hop entirely for onboard,
   document as a known hardware limitation and ship with the hop-cap/throttle as-is, or
   continue investigating) — but that decision is the user's, not something to default into.

## Outstanding from the flint-side work (uncommitted as of this handoff)

- `tools/wifi/_iface.py` — both mitigations (settle=5.0s + 60-hop cap; `ctx.ui_fps_cap`
  throttle) are implemented and unit-tested but **not yet committed to git**.
- `tests/test_wifi_iface_monitor_source.py` — new tests for both mitigations, passing
  (14/14 targeted, 120/120 broader targeted run including device_finder/beacon_monitor/
  evil_twin_detect/hal_real_wifi_nexmon).
- `adr/architecture/0040-nexmon-windowed-channel-scanning.md` — has the settle+cap
  amendment; the `ui_fps_cap` mitigation and its real-UI test failure are **not yet**
  documented there.
- `docs/superpowers/handoffs/2026-12-14-cpz-nexmon-device-finder.md` — has the settle+cap
  continuation; the `ui_fps_cap` mitigation and real-UI findings are **not yet** added there
  either (this new file covers them instead, from the firmware-RE angle).
- A full `make test` run was interrupted by the user mid-session and not re-run; `make lint`
  passed clean both times a code change was made.
- The user's earlier request to commit/push/close PR #341/`make ship` is **on hold** pending
  a decision on whether to ship flint-side mitigations that don't actually fix the
  underlying wedge — do not resume that flow without the user's explicit go-ahead, since the
  firmware investigation materially changes the situation.
