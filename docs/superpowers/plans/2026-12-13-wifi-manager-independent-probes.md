# Wi-Fi Manager Independent Probes Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Keep Wi-Fi radio and firmware state accurate and recoverable when monitor-status or optional USB-adapter probes are slow or fail.

**Architecture:** Split the Wi-Fi Manager's current all-or-nothing background probe into radio, firmware, and monitor domains. Load radio and firmware state without waiting for adapter enumeration; probe monitor details only while the Monitor view is active. Keep Nexmon monitor mode session-owned, separate its errors from Firmware, and serialize radio transitions.

**Tech Stack:** Python, pytest, mock HAL, existing Pixie screens/widgets.

**Spec:** `docs/superpowers/specs/2026-12-13-wifi-manager-probe-recovery-design.md`

## Global Constraints

- Keep all hardware access behind `ctx.hal`; do not add direct driver calls from tools.
- Do not change the HAL contract or add dependencies.
- Nexmon monitor mode remains per-capture-session; never use generic `iw` monitor toggles on onboard `wlan0`.
- `make lint` and `make test` must pass.
- Documentation and comments remain in English.

## Review Focus

- Missing `iw` / failed adapter enumeration must not erase already-read radio or firmware state. Test in Task 1.
- A Nexmon monitor-status timeout must not prevent Firmware Restore. Test in Task 1.
- Source preference changes during an active monitor probe must produce a snapshot for the latest source. Test in Task 2.
- Onboard `wlan0` must never be passed to generic monitor/managed helpers. Test in Task 2.
- Repeated `OK` during radio transition must not launch concurrent HAL operations. Test in Task 3.
- Network scans and USB monitor-mode changes must wait while a radio transition is active. Test in Task 3.
- Device Finder must preserve and display the full channel-hop helper error. Test in Task 5.

---

### Task 1: Independent radio and firmware state

**Files:**
- Modify: `tools/wifi/wifi_manager.py`
- Modify: `tools/wifi/_firmware_view.py`
- Test: `tests/test_wifi_manager_monitor_source.py`
- Test: `tests/test_wifi_hub.py`

**Interfaces:**
- Produce snapshot flags/errors `radio_probed`, `firmware_probed`, `radio_error`, and `firmware_error`.
- Produce `_start_radio_probe(ctx)` and `_start_firmware_probe(ctx)` background entry points; neither calls `wifi_interfaces()` or `wifi_nexmon_active()`.
- `FirmwareView.apply(state)` consumes only `firmware_error`, `fw_active`, `pending_reboot`, and `firmware_probed`; a monitor error must not transition Firmware to an unrecoverable error screen.

- [x] **Step 1: Add failing tests for independent state**

Add tests proving:
- Initial radio/firmware probes complete even when `wifi_interfaces()` would raise.
- Initial Status rendering displays a loading state instead of the default “off” state before `radio_probed`.
- A monitor error in the snapshot does not prevent an active firmware state from reaching `ready` or exposing Restore.

- [x] **Step 2: Run the focused tests and verify failure**

Run: `FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_wifi_manager_monitor_source.py tests/test_wifi_hub.py -q`

Expected: new tests fail because the current single probe calls `wifi_interfaces()` before committing any state and Firmware consumes the shared error.

- [x] **Step 3: Implement separate radio and firmware probes**

In `tools/wifi/wifi_manager.py`, initialize domain-specific probe flags and errors, start radio and firmware probes from `init()`, and publish each result under `_monitor_lock` as soon as its own probe finishes. Remove adapter enumeration and Nexmon monitor-status IOCTL from initial Status/Firmware loading. Render explicit loading text until each domain is probed.

In `tools/wifi/_firmware_view.py`, use `firmware_error` only; do not make a monitor/adapter failure suppress the Firmware action state.

- [x] **Step 4: Run focused tests and verify pass**

Run: `FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_wifi_manager_monitor_source.py tests/test_wifi_hub.py -q`

Expected: PASS; radio and firmware snapshots remain usable when optional monitor probes fail.

### Task 2: Monitor-source-specific probing and controls

**Files:**
- Modify: `tools/wifi/wifi_manager.py`
- Modify: `tools/wifi/_monitor_view.py`
- Test: `tests/test_wifi_monitor_view.py`
- Test: `tests/test_wifi_manager_monitor_source.py`

**Interfaces:**
- Produce `_start_monitor_probe(ctx)` and `_probe_monitor(ctx, source)`; this is the only probe path that calls `wifi_interfaces()` or `wifi_nexmon_active()`.
- Monitor snapshot keys: `monitor_probed`, `monitor_error`, `source_pref`, `monitor_on`, `monitor_iface`, and `interfaces`.
- USB adapter toggles continue through `wifi_monitor_mode()` / `wifi_disable_monitor_mode()`. Onboard Nexmon remains read-only in Settings and is controlled by capture sessions.

- [x] **Step 1: Add failing tests for source-specific behavior**

Add tests proving:
- Status/Firmware initialization does not call `wifi_interfaces()` or `wifi_nexmon_active()`.
- Opening Monitor with `source_pref="onboard"` queries Nexmon status but does not enumerate `iw` interfaces or run generic monitor helpers.
- Dongle mode filters adapter rows to USB-capable interfaces before allowing generic toggles.
- A failed/slow monitor probe does not overwrite radio/firmware snapshots.
- Changing source while a monitor probe is in flight schedules or coalesces a probe for the latest preference.

- [x] **Step 2: Run the focused tests and verify failure**

Run: `FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_wifi_monitor_view.py tests/test_wifi_manager_monitor_source.py -q`

Expected: new tests fail because the current monitor probe runs globally and generic toggles accept every listed interface.

- [x] **Step 3: Implement view-scoped monitor probing**

Start `_start_monitor_probe(ctx)` only when entering/refreshing Monitor. Publish monitor-specific errors without changing radio/firmware fields. For onboard mode, show Nexmon monitor state and session-owned guidance, with no generic `iw` toggle. For dongle mode, expose only USB-capable interfaces to generic toggle handlers.

If a source change happens during a probe, coalesce a follow-up probe using the latest `PrefsStore` value rather than committing a stale source snapshot.

- [x] **Step 4: Run focused tests and verify pass**

Run: `FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_wifi_monitor_view.py tests/test_wifi_manager_monitor_source.py -q`

Expected: PASS; onboard state uses no generic helper and dongle toggles remain functional.

### Task 3: Serialize radio state transitions

**Files:**
- Modify: `tools/wifi/wifi_manager.py`
- Test: `tests/test_wifi_manager.py`
- Test: `tests/test_wifi_hub.py`
- Test: `tests/test_wifi_monitor_view.py`

**Interfaces:**
- Add `_radio_busy: bool`, set synchronously before creating an enable/disable worker and clear in that worker's `finally`.
- Keep `_scanning` scoped to network scans; it must not be used as the radio-operation or probe lock.

- [x] **Step 1: Add a failing repeated-toggle test**

Add tests that block the first `wifi_disable()`/`wifi_enable()` call, send `OK` again before release, and assert only one HAL transition is started; attempt a network scan and USB monitor-mode change during that transition and assert neither starts.

- [x] **Step 2: Run the focused test and verify failure**

Run: `FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_wifi_manager.py tests/test_wifi_monitor_view.py -k 'repeated or radio_transition' -q`

Expected: FAIL because every `OK` currently starts a new worker while `_status` still has its old value.

- [x] **Step 3: Guard the radio transition**

Set `_radio_busy` on the input thread before starting the worker, ignore repeated toggles while busy, and clear the flag in `_do_enable()` / `_do_disable()` even when the HAL raises. While busy, do not start network scans or generic USB monitor-mode changes; show an updating indicator.

- [x] **Step 4: Run focused tests and verify pass**

Run: `FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_wifi_manager.py tests/test_wifi_hub.py tests/test_wifi_monitor_view.py -q`

Expected: PASS; repeated input yields one transition, overlapping network/monitor operations are suppressed, and existing radio behavior remains intact.

### Task 4: Record the revised probe decision and verify the suite

**Files:**
- Modify: `adr/architecture/0035-wifi-settings-hub-consolidation.md`
- Modify: `adr/INDEX.md`

- [x] **Step 1: Amend ADR-0035**

Append an amendment describing per-domain/per-view probes, isolated errors, and the rule that onboard monitor mode is session-owned while generic toggles are for USB adapters. Update the ADR index summary.

- [x] **Step 2: Run the focused Wi-Fi regression suite**

Run: `FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_wifi_manager.py tests/test_wifi_hub.py tests/test_wifi_monitor_view.py tests/test_wifi_manager_monitor_source.py tests/test_wifi_manager_monitor_view.py -q`

Expected: PASS.

- [ ] **Step 3: Run repository verification**

Run at final verification after all scoped tasks and hardware follow-up: `make lint` and `make test`.

Expected: both commands exit 0. Full-suite verification remains pending per
the user's instruction to run focused suites only for now.

### Task 5: Preserve Device Finder channel-hop diagnostics

**Files:**
- Modify: `tools/wifi/device_finder.py`
- Test: `tests/test_device_finder.py`

**Interfaces:**
- Keep the complete exception from `wifi_nexmon_set_channel()` in
  `DeviceFinder._error`.
- Render the error in the existing error state as a wrapped alert, preserving
  the `ESC` Exit hint.

- [x] **Step 1: Add failing tests for the full diagnostic**

Use a long channel-helper failure (`nexutil channel 11 timed out after 3 seconds`) and assert that the stored error retains the suffix and the rendered error wraps it across lines so the suffix remains visible.

- [x] **Step 2: Run the focused tests and verify failure**

Run: `FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_device_finder.py -k 'channel_hop' -q`

Expected: FAIL because the worker truncates the message to 40 characters and the error view renders a single clipped line.

- [x] **Step 3: Preserve and wrap the complete helper error**

Remove the 40-character truncation in the onboard hop callback and use the existing `draw_alert(..., variant="error")` primitive in the error state, sized above the existing `ESC` footer.

- [x] **Step 4: Run focused Device Finder tests**

Run: `FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_device_finder.py -q`

Expected: PASS.

## Hardware Follow-up

After code verification, re-run the Wi-Fi Manager on `cpz` through Ethernet, first checking that missing `iw` no longer hides radio/firmware state or blocks Restore. Do not trigger another reboot as part of the Manager test. If approved, deploy the Device Finder diagnostic and repeat its cold-start radio test; do not retry an errored sweep until the current error screen has been exited cleanly.
