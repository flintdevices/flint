# Nexmon Reliability and Deploy Parity Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Fix the stale-helper/channel-hop failure, bound Nexmon helper waits, clarify manual source mismatches, and make `make deploy` reproduce the arm64 runtime installation and `postinst` without building a `.deb`.

**Architecture:** Keep `Prefs.monitor_source` as explicit user intent. Gate and tool workers will distinguish that choice from hardware availability; the shared channel hopper will report failures to its consumers. The setuid C helper will own a bounded child-process deadline. Deployment will stage the arm64 runtime payload, compile helpers natively on the target, run the canonical `packaging/postinst`, and restart APPLaunch safely.

**Tech Stack:** Python 3, C11/POSIX process APIs, Make, Bash, pytest, SSH/rsync, systemd user services.

## Global Constraints

- All hardware access remains through the HAL; the tool C helper invokes only the fixed `nexutil` argv.
- Source selection remains manual and the real `pi` preference stays `dongle`.
- The helper deadline is 3 seconds; `RealSysHAL.exec` retains its existing 10-second outer timeout.
- `make deploy` does not generate a `.deb` and does not run `apt update` or install dependencies on every deploy.
- `make lint` and `make test` must pass before final commit/push.
- Final integration sequence: commit on `develop`, push to `origin`, then run `make deploy HOST=pi@cpz` and verify on the device.

---

### Task 1: Make source mismatch and Device Finder readiness explicit

**Files:**
- Modify: `flint/ui/monitor_source_gate.py`
- Modify: `flint/ui/monitor_unavailable.py` or the source-gate-specific renderer
- Modify: `tools/wifi/device_finder.py`
- Modify: `tools/wifi/wifi_manager.py`
- Modify: `flint/display/factory.py`
- Modify: `packaging/flint.wrapper`
- Test: `tests/test_monitor_source_gate.py`
- Test: `tests/test_device_finder.py`
- Test: `tests/test_wifi_manager_monitor_source.py`
- Test: `tests/test_wayland_display.py`
- Test: `tests/test_packaging_deploy.py`

**Interfaces:**
- `MonitorSourceGate.check(ctx)` continues to select the configured source from `PrefsStore`; it also probes the alternate source in its worker and exposes its availability for guidance.
- The Device Finder UI worker checks `monitor_source_ready(ctx)` before `enter_monitor_mode`; an unavailable configured source sets a user-facing error and returns without trying `wlan0` as a dongle fallback.
- `WifiManagerTool._probe_all()` calls `wifi_nexmon_active()` only when `source == "onboard"`, firmware is active, and the Wi-Fi radio is enabled.
- `FLINT_DISPLAY_BACKEND` accepts `auto`, `framebuffer`, or `wayland`; the packaged APPLaunch wrapper defaults it to `framebuffer`, while direct Python runs default to `auto`.
- `make deploy-fast` remains a distinct source-only target with no helper, Nexmon asset, or `postinst` updates.

- [ ] **Step 1: Add a regression test for the source-mismatch gate**

Add a test in `tests/test_monitor_source_gate.py` with `Prefs(monitor_source="dongle")`, `wifi_monitor_iface() -> None`, and `wifi_nexmon_fw_active() -> True`. Assert the gate remains blocked, records onboard as available, and renders guidance naming the selected USB source plus Wi-Fi Settings → Monitor → Source. Assert it never changes the preference.

- [ ] **Step 2: Run the focused test and confirm it fails**

Run: `FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_monitor_source_gate.py -q`
Expected: the new availability/guidance assertions fail because the current gate probes only the selected source and renders the generic USB-only message.

- [ ] **Step 3: Add a regression test for Device Finder's UI preflight**

In `tests/test_device_finder.py`, set the isolated preference to `dongle`, monkeypatch `monitor_source_ready` to return `False`, and assert `_worker("wlan0")` ends with an explanatory error without calling `wifi_monitor_mode` or `wifi_nexmon_swap`.

- [ ] **Step 4: Add a regression test for the Settings status query**

In `tests/test_wifi_manager_monitor_source.py`, use a fake HAL whose `wifi_nexmon_active` raises if called. With source `dongle`, run `_probe_all` and assert it completes without calling `wifi_nexmon_active`; with source `onboard`, active firmware, and enabled radio, assert it calls the method exactly once.

- [ ] **Step 5: Run the three new tests and confirm they fail**

Run: `FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_monitor_source_gate.py tests/test_device_finder.py tests/test_wifi_manager_monitor_source.py -q`
Expected: failures identify the missing alternate-source state, Device Finder preflight, and unnecessary dongle-mode status query.

- [ ] **Step 6: Implement the source behavior**

Probe both source availabilities in the gate worker without performing a monitor toggle. Render a source-specific message when the selected source is unavailable and the alternate is ready. In the Device Finder worker, return before entering monitor mode when the selected source is unavailable. In `_probe_all`, gate Nexmon status on `source == "onboard"`.

- [ ] **Step 7: Run focused tests**

Run: `FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_monitor_source_gate.py tests/test_device_finder.py tests/test_wifi_manager_monitor_source.py -q`
Expected: PASS.

- [ ] **Step 8: Add display-backend override tests**

In `tests/test_wayland_display.py`, verify that `FLINT_DISPLAY_BACKEND=framebuffer` wins over `WAYLAND_DISPLAY=wayland-0`, that explicit `wayland` works without a `WAYLAND_DISPLAY` variable, and that absent override keeps the existing auto-detected Wayland behavior. In `tests/test_packaging_deploy.py`, assert the packaged wrapper defaults `FLINT_DISPLAY_BACKEND` to `framebuffer`.

- [ ] **Step 9: Run the display-backend tests and confirm they fail**

Run: `FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_wayland_display.py tests/test_packaging_deploy.py::test_make_deploy_rebuilds_helpers_and_runs_postinst -q`
Expected: framebuffer/Wayland override assertions and the wrapper default assertion fail.

- [ ] **Step 10: Implement backend override without changing direct-run defaults**

In `flint/display/factory.py`, validate `FLINT_DISPLAY_BACKEND` against `auto`, `framebuffer`, and `wayland`; preserve headless and e-ink routing; explicitly select the requested backend; and leave existing environment detection for `auto`. In `packaging/flint.wrapper`, set `FLINT_DISPLAY_BACKEND="${FLINT_DISPLAY_BACKEND:-framebuffer}"` and recover Wayland variables only when a non-framebuffer backend is explicitly requested.

- [ ] **Step 11: Run display-routing tests**

Run: `FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_wayland_display.py tests/test_packaging_deploy.py -q`
Expected: PASS.

### Task 2: Surface channel-hop failures in all consumers

**Files:**
- Modify: `tools/wifi/_iface.py`
- Modify: `tools/wifi/device_finder.py`
- Modify: `tools/wifi/beacon_monitor.py`
- Modify: `tools/wifi/evil_twin_detect.py`
- Test: `tests/test_wifi_iface_monitor_source.py`
- Test: `tests/test_device_finder.py`
- Test: `tests/test_beacon_monitor.py`
- Test: `tests/test_evil_twin_detect.py`

**Interfaces:**
- Change the helper signature to `start_onboard_channel_hop(ctx: Any, on_error: Callable[[Exception], None]) -> Callable[[], None]`.
- On the first channel-set exception, the hop thread calls `on_error(exc)` once and returns; its caller owns stopping the capture worker and presenting the error.

- [ ] **Step 1: Replace the old retry-and-swallow test**

In `tests/test_wifi_iface_monitor_source.py`, replace `test_channel_hop_tolerates_hal_failures` with a callback test: make `wifi_nexmon_set_channel` raise `FlintHWUnavailableError("transient")`, wait for the callback, then assert only one channel call occurred after additional loop intervals.

- [ ] **Step 2: Run the focused test and confirm it fails**

Run: `FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_wifi_iface_monitor_source.py::test_channel_hop_reports_failure_and_stops -q`
Expected: FAIL because the helper currently swallows the exception and retries.

- [ ] **Step 3: Add consumer error tests**

For each consumer, monkeypatch the hopper to invoke its callback with `FlintHWUnavailableError("nexutil channel timed out")`. Assert the tool records that message and sets its existing stop/running state so capture exits. Do not assert UI pixels.

- [ ] **Step 4: Run consumer tests and confirm they fail**

Run: `FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_device_finder.py tests/test_beacon_monitor.py tests/test_evil_twin_detect.py -q`
Expected: FAIL because none of the consumers currently receives a hopper failure.

- [ ] **Step 5: Implement callback and consumer wiring**

Make `_iface._loop` report the first failed channel change and exit. Pass callbacks from Device Finder, Beacon Monitor, and Evil Twin Detect that set each tool's existing error field and stop its capture loop. Keep the 3-second post-hop settle delay and idempotent stop closure.

- [ ] **Step 6: Run focused tests**

Run: `FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_wifi_iface_monitor_source.py tests/test_device_finder.py tests/test_beacon_monitor.py tests/test_evil_twin_detect.py -q`
Expected: PASS.

### Task 3: Bound `nexutil` execution in the C helper

**Files:**
- Modify: `packaging/helpers/flint-nexmon-toggle.c`
- Create: `tests/test_nexmon_toggle_helper.py`

**Interfaces:**
- Keep CLI actions `status`, `on`, `off`, `channel`, and `rssi-mac` unchanged.
- Define the production `NEXUTIL` path behind `#ifndef NEXUTIL` so the C test can compile against a temporary fake executable without changing setuid runtime behavior.
- Every child/read/wait operation returns within 3 seconds plus a short termination grace period; timeout returns nonzero and an action-specific stderr message.

- [ ] **Step 1: Add a C helper test harness**

Create a pytest fixture that writes an executable fake `nexutil`, compiles `flint-nexmon-toggle.c` with `cc -Wall -Wextra -O2 -DNEXUTIL=\"<fake-path>\"`, and runs helper actions with `subprocess.run(..., capture_output=True, text=True, timeout=5)`.

- [ ] **Step 2: Add channel-argument and timeout assertions**

The fast fake records each argv element. Assert `flint-nexmon-toggle channel 6` invokes `-k6/20` as one argument and exits 0. A blocking fake sleeps for 10 seconds; assert `on` exits nonzero within 5 seconds and stderr contains `timed out`. A deterministic shim that keeps the capture pipe readable while advancing a fake monotonic clock must also make `status` time out during the read-drain loop.

- [ ] **Step 3: Run the tests and confirm they fail**

Run: `FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_nexmon_toggle_helper.py -q`
Expected: the channel-argv assertion passes against the current source, guarding the already-correct `-k6/20` format; the blocking-child and continuously-readable-pipe tests fail because the C helper currently waits without a deadline check in every read path.

- [ ] **Step 4: Implement deadline-aware process and pipe handling**

Add shared child helpers that establish a child process group, monitor pipe readiness and child exit against a monotonic deadline, and on expiry send TERM then KILL to the group without an unbounded blocking read or `waitpid`. Use the same bounded path for text capture and exact-byte capture. Keep argv arrays and the fixed production `NEXUTIL` path.

- [ ] **Step 5: Run helper tests and compile with warnings enabled**

Run: `FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_nexmon_toggle_helper.py -q`
Expected: PASS; the timeout test completes under 5 seconds.

Run: `cc -Wall -Wextra -O2 -static -o /tmp/flint-nexmon-toggle packaging/helpers/flint-nexmon-toggle.c`
Expected: successful compile with no warnings.

### Task 4: Make deploy reproduce arm64 runtime installation

**Files:**
- Modify: `Makefile`
- Create: `packaging/deploy.sh`
- Modify: `adr/INDEX.md`
- Create: `adr/infrastructure/0037-deploy-mirrors-arm64-package-install.md`
- Create: `adr/architecture/0039-applaunch-framebuffer-display-selection.md`
- Create: `adr/security/0038-bounded-nexmon-helper-processes.md`
- Test: Make dry-run plus target deployment verification

**Interfaces:**
- `make deploy HOST=pi@cpz` stages payload and pinned Nexmon assets, then invokes `packaging/deploy.sh <staging-root>` remotely as root.
- `packaging/deploy.sh` installs package runtime files, compiles all names in `HELPER_NAMES` with target `cc -static`, installs binaries, and invokes the staged `packaging/postinst`.
- The Make recipe stops APPLaunch and always restarts it through an exit trap.

- [ ] **Step 1: Add a deployment dry-run check before changing the recipe**

Capture the current deployment command with `make -n deploy HOST=pi@cpz`. Use this as a baseline for verifying that the final target includes staging, helper compilation, APPLaunch stop/restart, and `postinst` execution.

- [ ] **Step 2: Implement the target-side deploy script**

Start the script with `set -euo pipefail`, reject a missing staging root or missing `cc`, and create the required parent directories before installing files. Mirror the arm64 `.deb` runtime paths exactly: rsync `flint/`, `tools/`, and `pixie/` into `/opt/flint`; copy `pyproject.toml`, `flint.desktop`, and the image into `/opt/flint`; install `packaging/flint.wrapper` as `/usr/bin/flint`; install the APPLaunch desktop entry/icon and CodeGotchi hook under `/usr/share`; and install the staged Nexmon `.bin`, `.clm_blob`, and `nexutil` under `/usr/lib/flint/nexmon`. For each `*.c` in staged `packaging/helpers/`, derive the helper basename, run `cc -Wall -Wextra -O2 -static -o <staged-build-output> <source>`, then `install -o root -g root -m 0755` it under `/usr/lib/flint/helpers`. After the runtime payload and helpers are in place, run `bash <staging-root>/packaging/postinst`, remove stale `/opt/flint/build` and `*.egg-info`, then run `/opt/flint/.venv/bin/pip install --quiet --no-deps --force-reinstall /opt/flint`. Do not invoke `dpkg-deb`, `apt`, or a `.deb`.

- [ ] **Step 3: Update `make deploy` to stage and invoke the script**

Add `fetch-nexmon-artifacts` as a prerequisite; rsync the staged runtime files plus `dist/nexmon`; detect whether APPLaunch is active; register its restart trap before attempting to stop it; then stop it without swallowing failures. In the privileged command, create `/var/tmp/flint-deploy.XXXXXX`, rsync the user stage into it with `--safe-links`, chown it to root, remove group/world write bits, and invoke `deploy.sh` from that snapshot. Remove both staging trees through traps. Keep `deploy-fast` unchanged and preserve the `HOST` validation.

- [ ] **Step 4: Verify the Make recipe without connecting to the device**

Run: `make -n deploy HOST=pi@cpz` and `make -n deploy-fast HOST=pi@cpz`.
Expected: `deploy` shows the pinned Nexmon fetch, rsync staging, root snapshot, APPLaunch stop/restart traps, root deploy script, and cleanup, with no `dpkg-deb` or apt command. `deploy-fast` still shows only the original source sync and Python reinstall.

- [ ] **Step 5: Record deployment and helper decisions**

Add ADR-0037 for deploy parity, ADR-0038 for bounded Nexmon helper children, and ADR-0039 for the packaged APPLaunch framebuffer selection; add all rows to `adr/INDEX.md`. Record that deploy assumes dependencies are already installed and that source preference remains manual.

### Task 5: Full verification, commit, push, and device deployment

**Files:** all files listed in Tasks 1–4.

- [ ] **Step 1: Run focused regressions**

Run:
`FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_monitor_source_gate.py tests/test_device_finder.py tests/test_wifi_manager_monitor_source.py tests/test_wifi_iface_monitor_source.py tests/test_beacon_monitor.py tests/test_evil_twin_detect.py tests/test_nexmon_toggle_helper.py -q`
Expected: PASS.

- [ ] **Step 2: Run repository-wide checks**

Run `make lint`, then `make test`.
Expected: both exit 0.

- [ ] **Step 3: Review branch and changes**

Run `git status --short`, `git diff --check`, `git diff`, and `git log --oneline -10`. Confirm the current branch is `develop`; stage only the intended spec, plan, ADR, code, tests, and Makefile files.

- [ ] **Step 4: Commit and push**

Create the three commits following the repository convention:

```bash
git commit -m "fix(wifi): harden Nexmon channel hopping and helpers"
git commit -m "fix(display): use framebuffer in APPLaunch wrapper"
git commit -m "feat(deploy): mirror arm64 package install"
git push origin develop
```

Confirm the pushed commit hashes before deploying.

- [ ] **Step 5: Deploy the pushed revision to `cpz`**

Run: `make deploy HOST=pi@cpz`.
Expected: target helper compilation, staged asset install, `postinst` completion, and APPLaunch restart all succeed.

- [ ] **Step 6: Verify the target and restore temporary state**

Confirm the installed helper's SHA-256 matches a fresh target build from the pushed C source. Launch Flint through APPLaunch and confirm its screen replaces the loading view. Run Device Finder CLI/UI logic for a short interval with a temporary `onboard` preference; require successful channel changes and discovered networks, then restore/remove only the temporary profile. Confirm `/home/pi/.flint/prefs.json` still says `dongle`, `wlan0` is NetworkManager-managed, no helper process remains, and SSH is still available over `eth0`.
