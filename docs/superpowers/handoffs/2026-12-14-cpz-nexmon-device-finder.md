# CPZ Nexmon / Device Finder Failure — Handoff

**Captured:** 2026-12-14, approximately 10:43 -03  
**Device:** `pi@cpz` (M5Stack CardputerZero)  
**Repository:** `/home/marivaldo/git/flint`, branch `develop`

## Purpose and Safety Constraints

The user requests that another agent continue diagnosis. The CPZ may be powered
off later, so this file records the current failure state and the sequence that
led to it.

- The user owns the device and authorized passive/active Wi-Fi testing, but
  explicitly coordinated each deploy and cleanup action.
- **Do not run another scan, `nexutil`, monitor-status probe, channel command,
  or radio IOCTL without asking first.** Both Nexmon monitor-on and monitor-off
  commands have timed out in the current boot.
- The user reports Wi-Fi is currently unusable and only a reboot restores it.
  Do not reboot, activate firmware, or restore stock firmware without fresh
  coordination.
- Do not overwrite or replace the stock backup. Its expected SHA-256 is
  `4130a8b89245a210633738dce32f811100bba3d6ae757b1b3aeed6998b0c8c93`.
- Last read-only checks showed no kernel `-110`, SDIO timeout, or MMC removal.
  That is not proof the Nexmon control path is healthy.
- The last authorized cleanup attempt has already been used. It called the
  installed HAL's `wifi_nexmon_swap(False)` once and returned
  `nexutil -m0 timed out after 3 seconds`. Do not repeat it automatically.

## Current Device State

Read-only snapshot at `2026-12-14T10:42:53-03:00`:

- Uptime: about 48 minutes. `APPLaunch.service` active; Flint remains running
  in the Wi-Fi menu.
- User says Wi-Fi is not working and requires reboot to recover.
- Preference: `monitor_source=onboard`.
- NetworkManager reports:
  - `GENERAL.NM-MANAGED=no`
  - `GENERAL.STATE=10 (unmanaged)`
  - `GENERAL.REASON=75 (device unmanaged by explicit user decision)`
- `ip link` reports `wlan0` as `UP,LOWER_UP`; sysfs `operstate` is `up`.
  This does not mean NetworkManager manages it or that Wi-Fi connectivity
  works.
- NetworkManager service is active. The `rfkill` executable is not installed.
- Kernel log contains normal boot/firmware lines only; no `-110`, SDIO timeout,
  or `mmc1` removal was present.
- Current live firmware hash is
  `25c4cda31d832c009a4ac89561cf89dea644e30d850db9dfdbe26cb3cd3842c7`
  (the patched Nexmon image). Stock backup hash remains
  `4130a8b89245a210633738dce32f811100bba3d6ae757b1b3aeed6998b0c8c93`.
- Installed files match the current local source:
  - `/opt/flint/flint/hal/real/wifi.py`:
    `12c56e775a5fc762b576eefe08ef47f5e19bfc9fff8cc88f9a5b24867fa96c29`
  - `/opt/flint/tools/wifi/_iface.py`:
    `107d3303a45f70433146a0c8f405dc7c9d41e826a18076607e11322419eb82c2`
  - `/opt/flint/tools/wifi/device_finder.py`:
    `5824840dcb15abc964b2bd42ab3831faef0f463dd2255691ac9f21dedc6b5452`
  - `/usr/lib/flint/helpers/flint-nexmon-toggle`:
    `1ac059f85663dfaa2933e0b00cdd6e661044cf878f0238ff7246234ac4af8383`
- One timed-out `nexutil` child remains as a zombie:
  `PID 6436`, `PPID 6305` (APPLaunch), state `Z`, about 14m51s old at the
  snapshot. APPLaunch logs identify PID 6305 as a child subreaper.
- No reboot has occurred since these latest failures.

## User-Reported Symptoms

Latest UI result after deploying the per-window capture code:

> “erro após checar o state do nexmon:
> flint-nexmon-toggle failed: nexutil -m1 timed out after 3 seconds”

This occurs before packet capture or channel hopping begins. The current
`promisc=False` per-window implementation therefore has **not** been exercised
on hardware in the latest run.

Earlier runs with monitor-on succeeding reached Device Finder scanning, then
showed:

> `channel hop: flint-nexmon-toggle channel failed: nexutil channel 6 timed out after 3 seconds`

The user observed scanning for a while before that error. In one run, the
kernel recorded one `entered promiscuous mode` at dmesg timestamp
`1150.901418` and one `left promiscuous mode` at `1204.417697`; no kernel
`-110` appeared in that capture window.

## Timeline and Deployments

All times below are local device time (`-03:00`) where available.

1. A fresh reboot loaded Nexmon firmware 7.95.49. The stock backup and live
   Nexmon hashes were verified.
2. The original windowed sweep used separate Scapy sockets with default
   promiscuous mode. Historical diagnostics showed repeated promisc
   open/close; an earlier cold run logged
   `BRCMF_C_SET_PROMISC failed, err=-110` after the second capture close.
3. A persistent Scapy socket with `promisc=True` was deployed. Device Finder
   scanned for about 53 seconds, then channel 6 timed out. Dmesg showed one
   promisc entry/exit and no `-110`.
4. A persistent socket opened with `promisc=False` was deployed. The same
   channel-6 timeout occurred; the following dmesg window had no new events.
   This rules out promiscuous membership alone as a sufficient explanation.
5. The sweep was changed to open a non-promiscuous socket per 2-second window,
   close it, wait 3 seconds, then set the next channel. This version was
   deployed.
6. A HAL cleanup change was then deployed: after successful Nexmon `-m0`,
   restore wlan0 to NetworkManager-managed mode; avoid a duplicate
   managed-mode command in `wifi_disable()`.
7. After that deploy, Device Finder failed at `nexutil -m1` before capture.
   NetworkManager audit entries at `10:29:22` show `wireless-enabled:on`
   succeeded, followed by `wlan0 managed=false` succeeding.
8. The user authorized one HAL-mediated cleanup call. `wifi_nexmon_swap(False)`
   then failed with `nexutil -m0 timed out after 3 seconds`. The NetworkManager
   audit at `10:36:21` records another `managed=false` request failing with
   `Not authorized to perform this operation`. Because `-m0` failed, the
   HAL's new `managed=yes` step was not reached.
9. At `10:42:53`, NetworkManager still reported wlan0 unmanaged; the user
   reports Wi-Fi is down until reboot. No further radio actions have been
   performed.

Earlier NetworkManager audit records also show:

- `10:02:38`: radio enabled and wlan0 marked unmanaged, both successful.
- `10:17:38`: same, both successful.
- `10:29:22`: same, both successful.
- `10:36:21`: request to mark wlan0 unmanaged denied as unauthorized.

## Diagnostic Evidence

### NetworkManager and interface state

The latest non-mutating `nmcli` query used the correct property name,
`GENERAL.NM-MANAGED` (not `GENERAL.MANAGED`, which this installed nmcli rejects).
It returned unmanaged, state 10, reason 75. `ip link` showed the interface
administratively up and lower-layer up, while the user reports no Wi-Fi
connectivity.

The most important transition is that monitor entry does:

1. `nmcli radio wifi on`
2. `nmcli device set wlan0 managed no`
3. `flint-nexmon-toggle on` (`nexutil -m1`)

The first two operations succeeded at 10:29:22; the third timed out. No
managed-mode restoration follows this failed activation.

### Kernel / firmware

- Dmesg has no `brcmfmac -110`, SDIO timeout, or MMC removal corresponding to
  the latest `-m1` or `-m0` timeouts.
- The live firmware and stock backup hashes remain unchanged and correct.
- This supports “bounded userspace helper timeout with uncertain firmware
  state,” not a confirmed kernel-level SDIO wedge.
- No `nexutil` status query has been made during the current failure state.

### Child process cleanup

`ps` showed zombie `nexutil` PID 6436 parented to APPLaunch PID 6305. The helper
source's `terminate_child()` (`packaging/helpers/flint-nexmon-toggle.c:40-50`)
sends SIGTERM, waits 100 ms, sends SIGKILL, then calls `waitpid(..., WNOHANG)`
only while the result is `-1/EINTR`. If the child is still alive at that
instant, `waitpid` returns 0 and the helper can exit without reaping it. Given
APPLaunch's logged `subreaper=1`, this is a plausible explanation for the
orphaned zombie. It is not yet proven to cause the Wi-Fi failure, but should be
reviewed and covered by a focused test.

## Current Code and Relevant Paths

- `flint/hal/real/wifi.py`
  - `nexmon_swap(True)` powers Wi-Fi on, marks wlan0 unmanaged, then invokes
    the bounded `-m1` helper.
  - If `-m1` times out, it raises without restoring managed mode. This is
    currently a known gap: monitor state may be indeterminate, so automatic
    `-m0` rollback was deliberately not attempted.
  - `nexmon_swap(False)` now restores managed mode only after `-m0` succeeds.
    In the observed cleanup attempt, `-m0` timed out, so managed=yes did not
    run.
  - `beacon_capture_session()` opens `L2ListenSocket(..., promisc=False)`.
- `tools/wifi/_iface.py`: each onboard window sets its channel, opens one
  capture session, captures 2 seconds, closes the session, waits 3 seconds,
  and only then advances the channel.
- `tools/wifi/device_finder.py:142-163`: `_mon_iface` is assigned only after
  `enter_monitor_mode()` returns. If `-m1` times out, `_mon_iface` stays unset;
  `deinit()` at lines 256-264 therefore does not call `exit_monitor_mode()`.
  That leaves NetworkManager unmanaged after the failed entry.
- `packaging/helpers/flint-nexmon-toggle.c:17-20`: Nexmon child deadline is
  3000 ms. Channel, `-m1`, and `-m0` use that bounded runner.
- `adr/architecture/0040-nexmon-windowed-channel-scanning.md`: records
  previous sweep decisions and hardware outcomes.
- `adr/architecture/0036-radio-off-stops-nexmon-monitor.md`: records radio /
  monitor ordering and managed-state expectations.

## Local Changes and Verification

The latest local tree includes the prior Wi-Fi Manager probe/recovery work,
capture-session API, Device Finder diagnostics, NexmonGate checking text fix,
per-window non-promiscuous capture, and managed-state cleanup. The current
cleanup change was deployed and is present on the device (hashes above).

Focused verification after the local changes:

```text
238 passed, 1 existing Pillow deprecation warning
make lint — passed
git diff --check — passed
```

The full test suite was not rerun, per the user's focused-tests-only request.
No commit has been made. Preserve the existing dirty worktree; do not reset,
clean, or overwrite unrelated Wi-Fi Manager changes.

## Reproduction Notes

### Reproduce the latest observed UI error (after a reboot/recovery)

The exact current boot state should not be disturbed to reproduce it. The user
reports Wi-Fi only returns after reboot. If they later authorize a reboot and
reproduction:

1. Before opening Flint, start read-only logs over Ethernet:

   ```bash
   ssh pi@cpz 'timeout 120s dmesg --color=never --follow-new | grep --line-buffered -Ei "brcmfmac|sdio|mmc1"'
   ```

   In another read-only terminal:

   ```bash
   ssh pi@cpz 'journalctl -fu NetworkManager -o short-iso'
   ```

2. Launch Flint from APPLaunch. With `monitor_source=onboard`, open
   **Wi-Fi → Device Finder** once.
3. Record whether the screen:
   - stays at “Checking nexmon state,”
   - shows `nexutil -m1 timed out after 3 seconds`, or
   - starts scanning and later shows the channel-6 timeout.
4. Record the exact UI text and approximate elapsed time. Stop after the first
   timeout; do not retry in the same boot.
5. Collect only read-only dmesg, NetworkManager audit logs, hashes, interface
   sysfs state, and process state. Do not query Nexmon monitor status.

### Historical channel-hop reproduction

With earlier deployed versions, `-m1` succeeded and Device Finder captured
beacons before `nexutil channel 6 timed out after 3 seconds` appeared after
roughly 53 seconds. A persistent socket with `promisc=True` produced one
promisc enter/exit; persistent `promisc=False` still timed out. The latest
per-window implementation has not reached capture on hardware yet because
`-m1` timed out first.

## Unknowns and Competing Hypotheses

1. Why both `nexutil -m1` and `-m0` can exceed 3 seconds without a matching
   kernel `-110` or SDIO log.
2. Whether a timed-out `-m1` partially changes monitor state before the helper
   kills `nexutil`.
3. Whether the repeated NetworkManager unmanaged state is a cause or only a
   consequence of failed Nexmon entry. It is confirmed that the current
   failed-entry path does not restore managed mode.
4. Whether changing channel while any AF_PACKET socket is open causes the
   historical channel timeout. The two persistent-socket variants failed;
   the latest per-window version is still unverified on hardware.
5. Whether the `nexutil` zombie is caused by `terminate_child()`'s
   non-blocking wait and whether repeated timeouts accumulate more zombies.
6. Whether the NetworkManager `Not authorized` audit at 10:36:21 is caused by
   attempting `managed=false` on an already-unmanaged device or by a broader
   polkit/session issue.

## Next-Agent Checklist

- Start with this file and the current `git status`; preserve all uncommitted
  work.
- Do not call `nexutil`, `wifi_nexmon_active()`, `wifi_nexmon_swap()`, channel
  setters, or start a capture without explicit user authorization.
- Do not attempt `nmcli device set wlan0 managed yes` alone while monitor state
  is uncertain; NetworkManager can reassociate wlan0 and interfere with Nexmon.
- Do not reboot or activate/restore firmware without explicit coordination.
- Investigate the failed-entry control flow: `nexmon_swap(True)` marks wlan0
  unmanaged before `-m1`, and `DeviceFinderTool._worker()` does not set
  `_mon_iface` or run exit cleanup when `enter_monitor_mode()` raises.
- Review `terminate_child()` and add a focused regression test for waiting
  after SIGKILL; do not conflate this process cleanup issue with the radio
  timeout root cause.
- If another hardware attempt is approved, use one run only, collect dmesg and
  NetworkManager audit logs first, and stop at the first timeout.
- The latest one-shot `-m0` cleanup attempt was already authorized and failed;
  do not repeat it without asking.

## Repository and Branch State

- Worktree: `/home/marivaldo/git/flint`
- Branch: `develop`
- Changes are uncommitted. Wi-Fi Manager design/spec files and unrelated dirty
  changes predated this handoff; preserve all local diffs and do not reset or
  discard them.
- This handoff is an added repository document:
  `docs/superpowers/handoffs/2026-12-14-cpz-nexmon-device-finder.md`.

## Continuation — 2026-12-14, later the same day

The device was rebooted by the user, then Device Finder was run again under
the deployed per-window + 3-second-settle design from this handoff. The same
class of failure reproduced immediately: `channel hop: flint-nexmon-toggle
channel failed: nexutil channel 1 timed out after 3 seconds`.

Read-only evidence gathered on the fresh boot (uptime ~5 minutes):

- No `brcmfmac -110`, SDIO, or MMC log entries at all this boot — not even a
  promiscuous-mode log line, consistent with the current non-promiscuous
  per-window capture.
- SSH to `cpz` goes over USB Ethernet (`eth0`, `r8152`), not `wlan0` — device
  reachability over SSH does not imply Wi-Fi/Nexmon health.
- `wlan0` was `NM-MANAGED: no` (reason 75) but still held its prior DHCP IP
  (leftover kernel state, not NetworkManager activity).
- With the user's explicit one-time authorization, a bounded, read-only
  `flint-nexmon-toggle status` probe (no mode/channel change) was run and
  **also timed out** (`nexutil status timed out after 3 seconds`). This is
  new evidence: the firmware's command path was fully dead, not merely slow
  to accept a chanspec change.

This is the fourth distinct onboard-sweep mitigation (across this and the
earlier handoff history) to hit this same class of failure with zero kernel
evidence, and the failure remains intermittent (a 2026-12-13 run completed
116 channel changes over 10 minutes with none). Per the user's direction, the
response was a mitigation that reduces exposure rather than another blind
timing tweak:

- `tools/wifi/_iface.py`: `_POST_CAPTURE_SETTLE_S` raised 3.0 → 5.0s; new
  `_MAX_CHANNEL_CHANGES_PER_SWEEP = 60` stops hopping (keeps listening on the
  last channel, no more `nexutil channel` calls) once a sweep has made that
  many chanspec changes. See the ADR-0040 2026-12-14 amendment for full
  reasoning.
- New test: `test_windowed_sweep_stops_hopping_after_max_channel_changes` in
  `tests/test_wifi_iface_monitor_source.py`.
- Verified: targeted wifi/device-finder test files (118 tests) and
  `make lint` both pass. Full suite not rerun (focused-tests convention).
  No hardware verification yet — this change has **not** been deployed or
  exercised on `cpz`.

This does not fix the underlying wedge — it only bounds how many chanspec
IOCTLs one session can issue, and a session can still hit the wedge before
reaching the cap. `exit_monitor_mode()` can still time out afterward; that
is pre-existing, tolerated behavior (`DeviceFinder.deinit` swallows it), not
something this change touches. Recovery from an actual wedge still requires
a reboot.

### Next-agent checklist (continuation)

- Do not deploy or exercise this change on hardware without the user's
  explicit go-ahead; the device may need a reboot first if the current
  session is already wedged from the status probe above (unconfirmed either
  way — no further Nexmon calls were made after the probe).
- If/when hardware-verifying: expect graceful single-channel degradation
  after 60 chanspec changes (~20 cycles through channels 1/6/11) rather than
  a hard stop; confirm this shows up correctly in Device Finder's network
  list (still populates, just stops gaining new-channel networks).
- The deeper, still-open question is unchanged from the original handoff:
  why `nexutil` IOCTLs (including plain status reads) can hang indefinitely
  on this firmware with no kernel-level trace, and whether that is fixable
  at all from userspace, or is a hard limitation of the nexmon CYW43439
  patch that should be documented as a known limitation of
  `monitor_source=onboard` channel hopping rather than chased further.
