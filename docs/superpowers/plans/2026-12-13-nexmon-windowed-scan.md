# Nexmon Windowed Scan Implementation Plan

> **For agentic workers:** Implement inline, task by task. Follow TDD: each
> behavior change starts with a failing test and is verified before moving on.

**Goal:** Stop onboard Nexmon channel changes from running during beacon capture, preventing the observed intermittent CYW43439 SDIO `-110` wedge.

**Architecture:** Add an optional timeout to the HAL beacon-sniff method. Replace the background 1 Hz channel hopper with a blocking sweep that sets a channel, captures for 2 seconds, waits 3 seconds after capture completion, then advances. Device Finder, Beacon Monitor, and Evil Twin Detect share this sweep; dongle behavior remains unchanged.

**Tech Stack:** Python 3.13, pytest, Scapy, existing `FlintHAL` Wi-Fi port, `nexutil` helper.

## Global Constraints

- All hardware access stays behind the HAL; no direct driver calls from tools.
- Long operations remain on tool worker threads; `init()` stays non-blocking.
- `deinit()` remains idempotent and stops/joins workers before disabling monitor mode.
- Preserve the 3-second post-capture settle documented in `packaging/helpers/flint-nexmon-toggle.c`.
- Run `make lint` and `make test` before hardware deployment.

---

### Task 1: Add a bounded beacon-sniff window to the HAL

**Files:**
- Modify: `flint/hal/ports.py`
- Modify: `flint/hal/base.py`
- Modify: `flint/hal/composite.py`
- Modify: `flint/hal/real/wifi.py`
- Modify: `flint/hal/mock/wifi.py`
- Test: `tests/test_hal_wifi_sniff_beacons.py`

**Interface produced:**
```python
wifi_sniff_beacons(
    interface: str,
    on_beacon: Callable[[dict], None],
    stop_flag: Callable[[], bool],
    timeout: float | None = None,
) -> None
```

- [x] Add a real-HAL test that replaces `scapy.all.sniff`, calls `sniff_beacons(..., timeout=2.0)`, and asserts the Scapy call received `timeout=2.0`.
- [x] Run `FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_hal_wifi_sniff_beacons.py -q`; confirm the new test fails because the timeout parameter is not accepted/forwarded.
- [x] Add the optional timeout to the Wi-Fi port, abstract HAL, composite forwarding, real Scapy call, and mock method. Keep the default `None` so existing callers retain indefinite sniff behavior.
- [x] Re-run the focused test file; confirm all beacon-sniff tests pass.

### Task 2: Replace the continuous hopper with a tested windowed sweep

**Files:**
- Modify: `tools/wifi/_iface.py`
- Test: `tests/test_wifi_iface_monitor_source.py`

**Interface produced:**
```python
run_onboard_channel_sweep(
    ctx: Any,
    sniff_window: Callable[[Callable[[], bool], float], None],
    stop_flag: Callable[[], bool],
    on_error: Callable[[Exception], None],
) -> None
```

- [x] Add a sweep test whose fake channel setter and fake sniff callback record events, stop after one three-channel cycle, and assert the order is `set(1), sniff(2.0), set(6), sniff(2.0), set(11), sniff(2.0)`.
- [x] Add a failure test where setting channel 6 raises; assert the callback receives that exception and channel 11 is never set.
- [x] Add a stop test proving a stop request during the post-capture settle prevents the next channel change while the settle still completes before monitor teardown.
- [x] Run `FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_wifi_iface_monitor_source.py -q`; verify the new tests fail against the old continuous-hopper API.
- [x] Implement `_ONBOARD_SNIFF_WINDOW_S = 2.0`, `_POST_CAPTURE_SETTLE_S = 3.0`, and the blocking sweep. After each capture window, complete the full settle interval even if stop was requested; then return without another channel change. Report the first channel-set exception and return.
- [x] Run the focused file and confirm the new and existing monitor-source tests pass.

### Task 3: Migrate onboard beacon consumers and stop their workers cleanly

**Files:**
- Modify: `tools/wifi/device_finder.py`
- Modify: `tools/wifi/beacon_monitor.py`
- Modify: `tools/wifi/evil_twin_detect.py`
- Test: `tests/test_device_finder.py`
- Test: `tests/test_beacon_monitor.py`
- Test: `tests/test_evil_twin_detect.py`

- [x] Update consumer tests to replace `start_onboard_channel_hop` with `run_onboard_channel_sweep`; verify each consumer forwards its existing stop condition, sniff callback, and channel error callback.
- [x] Run `FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_device_finder.py tests/test_beacon_monitor.py tests/test_evil_twin_detect.py -q`; confirm tests fail because consumers still use the old hopper.
- [x] Change only the onboard path to call the windowed sweep. Keep dongle scanning on its existing path.
- [x] In Device Finder, retain a worker-thread reference; on `deinit()`, signal stop and join the worker before calling `exit_monitor_mode()`. Remove the obsolete `_stop_hop` lifecycle.
- [x] Confirm channel-change exceptions still reach each tool's existing error state and stop the sweep.
- [x] Re-run the three focused tool test files; confirm they pass.

### Task 4: Full verification and hardware validation

**Files:**
- Modify: `docs/superpowers/specs/2026-12-13-nexmon-reliability-and-deploy-design.md`
- Create: `adr/architecture/0040-nexmon-windowed-channel-scanning.md`
- Modify: `adr/INDEX.md`

- [x] Search for remaining `start_onboard_channel_hop` callers and update/remove obsolete tests; verify all onboard beacon consumers use `run_onboard_channel_sweep`.
- [x] Run `make lint`.
- [x] Run `SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy make test`.
- [x] Record the windowed-scan hardware decision in ADR-0040 and add its index row.
- [x] Deploy the current source to `cpz` with `make deploy HOST=pi@cpz` after confirming the device is reachable and the user preference remains onboard.
- [x] Run the real Device Finder sweep on hardware for at least 10 minutes; record channel-window timings, kernel `-110` count, helper timeouts, final monitor teardown, and wlan0 NetworkManager state.
- [x] Exercise Beacon Monitor and Evil Twin Detect briefly to verify each uses bounded capture windows and exits cleanly.
