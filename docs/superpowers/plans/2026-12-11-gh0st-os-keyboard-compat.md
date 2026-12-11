# Gh0st OS Keyboard Detection & Permission Fix Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Fix flint's physical keyboard detection so it works under Gh0st OS (and any other sandboxed APPLaunch-compatible launcher), per issue #306, by reading the launcher-provided env vars, scanning `/dev/input` by device capability instead of by name, and failing loudly instead of silently — plus declaring the Gh0st network permission flint already needs.

**Architecture:** `flint/input/evdev_input.py`'s `_auto_detect_device()` currently only checks `FLINT_KEYBOARD_DEVICE`, then matches `/sys/class/input/*/device/name` against the literal string `"tca8418"`, then falls back to a hardcoded `/dev/input/event3`. Under Gh0st OS the keyboard is exposed as `gh0st app keyboard` at a different event number, so every one of those checks fails and flint silently reads the wrong (or no) device. This plan reorders detection to: `FLINT_KEYBOARD_DEVICE` → `APPLAUNCH_LINUX_KEYBOARD_DEVICE` → `LV_LINUX_KEYBOARD_DEVICE` → the stock CardputerZero by-path node → a capability-based scan of `/dev/input/event*` (any device that reports `EV_KEY` with a letter key, regardless of its advertised name). It also makes `EvdevInput._reader()` log once instead of swallowing every exception forever, and exposes a `keyboard_available` flag instead of guessing a device that doesn't exist. Finally, `flint.desktop` gains the `X-Gh0st-Permissions=network` key the Gh0st app contract requires for flint's networking tools.

**Tech Stack:** Python 3.13, `evdev`, `pytest` (existing test style: `os.environ["FLINT_MOCK_HAL"] = "1"` at top of file, `monkeypatch`/`caplog` fixtures).

**Out of scope (not part of this plan — see the audit discussion for why):** the single-root-helper redesign (point 7 of the Gh0st devs' comment), the boot-time `flint-caps.service`/`flint-console.service` lifecycle rework (point 8), removing the `input` group grant (point 9), `SYN_DROPPED`/press-state reset (point 4), the venv `--copies` fix, and the nexmon `dpkg-divert` fix. Those are separate, larger or unrelated changes and were intentionally left out when the user asked to plan items 1, 2, 3 and 5 only.

---

## File Structure

- Modify: `flint/input/evdev_input.py` — detection order, capability-based scan, reader logging.
- Create: `tests/test_evdev_input.py` — all new tests for detection and reader behavior.
- Modify: `flint.desktop` — add the Gh0st permission key.
- Create: `tests/test_desktop_entry.py` — asserts the key is present.

No other files change. `tests/test_input_keycodes.py` already imports `_EVDEV_KEY_MAP` from `evdev_input.py` — that symbol is untouched by this plan, so that test keeps passing unmodified.

---

## Task 1: Environment-variable priority + stock by-path in `_auto_detect_device`

Reorders detection so the launcher's own env vars (which Gh0st and stock APPLaunch both set) win before any filesystem guessing, and adds the stock CardputerZero by-path node as a fast, reliable check before scanning.

**Files:**
- Modify: `flint/input/evdev_input.py:66-83` (`_auto_detect_device`)
- Test: `tests/test_evdev_input.py` (new file)

- [ ] **Step 1: Write the failing tests**

Create `tests/test_evdev_input.py`:

```python
import os
os.environ["FLINT_MOCK_HAL"] = "1"

import flint.input.evdev_input as evdev_input_mod
from flint.input.evdev_input import _auto_detect_device

_ENV_VARS = (
    "FLINT_KEYBOARD_DEVICE",
    "APPLAUNCH_LINUX_KEYBOARD_DEVICE",
    "LV_LINUX_KEYBOARD_DEVICE",
)


def _clear_env(monkeypatch):
    for var in _ENV_VARS:
        monkeypatch.delenv(var, raising=False)


def test_auto_detect_prefers_flint_env_var(monkeypatch):
    _clear_env(monkeypatch)
    monkeypatch.setenv("FLINT_KEYBOARD_DEVICE", "/dev/input/event9")
    monkeypatch.setenv("APPLAUNCH_LINUX_KEYBOARD_DEVICE", "/dev/input/event1")
    assert _auto_detect_device() == "/dev/input/event9"


def test_auto_detect_falls_back_to_applaunch_env_var(monkeypatch):
    _clear_env(monkeypatch)
    monkeypatch.setenv("APPLAUNCH_LINUX_KEYBOARD_DEVICE", "/dev/input/event5")
    assert _auto_detect_device() == "/dev/input/event5"


def test_auto_detect_falls_back_to_lv_env_var(monkeypatch):
    _clear_env(monkeypatch)
    monkeypatch.setenv("LV_LINUX_KEYBOARD_DEVICE", "/dev/input/event7")
    assert _auto_detect_device() == "/dev/input/event7"


def test_auto_detect_uses_stock_by_path_when_present(monkeypatch):
    _clear_env(monkeypatch)
    monkeypatch.setattr(
        evdev_input_mod.os.path, "exists",
        lambda p: p == evdev_input_mod._STOCK_BY_PATH,
    )
    assert _auto_detect_device() == evdev_input_mod._STOCK_BY_PATH
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_evdev_input.py -v`
Expected: `test_auto_detect_falls_back_to_applaunch_env_var`, `test_auto_detect_falls_back_to_lv_env_var` and `test_auto_detect_uses_stock_by_path_when_present` FAIL (the env vars aren't read yet and `_STOCK_BY_PATH` doesn't exist — `AttributeError`). `test_auto_detect_prefers_flint_env_var` passes already (no regression expected there).

- [ ] **Step 3: Replace `_auto_detect_device` with the new priority order**

In `flint/input/evdev_input.py`, replace:

```python
def _auto_detect_device() -> str:
    device = os.environ.get("FLINT_KEYBOARD_DEVICE", "")
    if device:
        return device
    try:
        entries = os.listdir("/sys/class/input")
    except OSError:
        entries = [f"event{i}" for i in range(8)]
    for name in sorted(entries):
        if not name.startswith("event"):
            continue
        try:
            with open(f"/sys/class/input/{name}/device/name") as f:
                if "tca8418" in f.read().lower():
                    return f"/dev/input/{name}"
        except Exception:
            pass
    return "/dev/input/event3"
```

with:

```python
# Stock CardputerZero's TCA8418 keyboard, exposed at a stable by-path node
# regardless of which /dev/input/eventN it enumerates as.
_STOCK_BY_PATH = "/dev/input/by-path/platform-3f804000.i2c-event"

# Both stock APPLaunch and Gh0st OS set these to name the keyboard device the
# launcher has already granted this app access to — trust them before any
# filesystem guessing (see flint issue #306).
_LAUNCHER_ENV_VARS = (
    "FLINT_KEYBOARD_DEVICE",
    "APPLAUNCH_LINUX_KEYBOARD_DEVICE",
    "LV_LINUX_KEYBOARD_DEVICE",
)


def _auto_detect_device() -> str | None:
    for var in _LAUNCHER_ENV_VARS:
        device = os.environ.get(var, "")
        if device:
            return device
    if os.path.exists(_STOCK_BY_PATH):
        return _STOCK_BY_PATH
    return _scan_for_keyboard()
```

(`_scan_for_keyboard` is added in Task 2 — leave a `NameError`-free stub for now by proceeding straight to Task 2 before running the full suite; the two tasks are meant to land as one commit if done back-to-back, but each has its own test checkpoint.)

- [ ] **Step 4: Run the tests again**

Run: `FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_evdev_input.py -v`
Expected: still FAILs at collection/call time with `NameError: name '_scan_for_keyboard' is not defined` for any test that doesn't hit an earlier `return`. This is expected — continue directly to Task 2 before committing.

## Task 2: Capability-based `/dev/input` scan

Replaces the old `/sys/class/input/*/device/name` string match (which breaks for any renamed or virtual keyboard device, including Gh0st's `gh0st app keyboard`) with a scan that opens each `/dev/input/eventN` and checks whether it actually reports `EV_KEY` events for a letter key — true for any real keyboard, regardless of name.

**Files:**
- Modify: `flint/input/evdev_input.py` (add `_scan_for_keyboard`, right after `_auto_detect_device`)
- Test: `tests/test_evdev_input.py` (same file as Task 1)

- [ ] **Step 1: Write the failing tests**

Append to `tests/test_evdev_input.py`:

```python
def test_auto_detect_scans_dev_input_by_capability(monkeypatch):
    _clear_env(monkeypatch)
    monkeypatch.setattr(evdev_input_mod.os.path, "exists", lambda p: False)
    monkeypatch.setattr(evdev_input_mod.os, "listdir", lambda p: ["event0", "event1", "js0"])

    import evdev

    class FakeDevice:
        def __init__(self, path):
            self.path = path

        def capabilities(self):
            if self.path == "/dev/input/event1":
                return {evdev.ecodes.EV_KEY: [evdev.ecodes.KEY_A, evdev.ecodes.KEY_ENTER]}
            return {evdev.ecodes.EV_KEY: [evdev.ecodes.KEY_VOLUMEUP]}

        def close(self):
            pass

    monkeypatch.setattr(evdev, "InputDevice", FakeDevice)
    assert _auto_detect_device() == "/dev/input/event1"


def test_auto_detect_returns_none_when_nothing_found(monkeypatch):
    _clear_env(monkeypatch)
    monkeypatch.setattr(evdev_input_mod.os.path, "exists", lambda p: False)
    monkeypatch.setattr(evdev_input_mod.os, "listdir", lambda p: ["event0"])

    import evdev

    class FakeDevice:
        def __init__(self, path):
            pass

        def capabilities(self):
            return {evdev.ecodes.EV_KEY: [evdev.ecodes.KEY_VOLUMEUP]}

        def close(self):
            pass

    monkeypatch.setattr(evdev, "InputDevice", FakeDevice)
    assert _auto_detect_device() is None


def test_auto_detect_skips_unreadable_device(monkeypatch):
    _clear_env(monkeypatch)
    monkeypatch.setattr(evdev_input_mod.os.path, "exists", lambda p: False)
    monkeypatch.setattr(evdev_input_mod.os, "listdir", lambda p: ["event0", "event1"])

    import evdev

    class FakeDevice:
        def __init__(self, path):
            if path == "/dev/input/event0":
                raise PermissionError("denied")
            self.path = path

        def capabilities(self):
            return {evdev.ecodes.EV_KEY: [evdev.ecodes.KEY_A]}

        def close(self):
            pass

    monkeypatch.setattr(evdev, "InputDevice", FakeDevice)
    assert _auto_detect_device() == "/dev/input/event1"


def test_scan_returns_none_when_evdev_unavailable(monkeypatch):
    import sys
    monkeypatch.setitem(sys.modules, "evdev", None)
    assert evdev_input_mod._scan_for_keyboard() is None
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_evdev_input.py -v`
Expected: all four FAIL with `AttributeError: module 'flint.input.evdev_input' has no attribute '_scan_for_keyboard'`.

- [ ] **Step 3: Implement `_scan_for_keyboard`**

In `flint/input/evdev_input.py`, add right after `_auto_detect_device`:

```python
def _scan_for_keyboard() -> str | None:
    try:
        import evdev
    except ImportError:
        return None
    try:
        entries = sorted(os.listdir("/dev/input"))
    except OSError:
        return None
    for name in entries:
        if not name.startswith("event"):
            continue
        path = f"/dev/input/{name}"
        try:
            device = evdev.InputDevice(path)
            keys = device.capabilities().get(evdev.ecodes.EV_KEY, [])
            device.close()
        except (OSError, PermissionError):
            continue
        if evdev.ecodes.KEY_A in keys:
            return path
    return None
```

- [ ] **Step 4: Run all tests to verify they pass**

Run: `FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_evdev_input.py tests/test_input_keycodes.py tests/test_input_modifiers.py tests/test_input_long_press.py -v`
Expected: all PASS. (The keycodes/modifiers/long-press files already import from `evdev_input.py` — run them together to catch any import-time regression.)

- [ ] **Step 5: Lint**

Run: `make lint`
Expected: clean (checks the `str | None` return type annotations are consistent with mypy).

- [ ] **Step 6: Commit**

```bash
git add flint/input/evdev_input.py tests/test_evdev_input.py
git commit -m "fix(input): detect keyboard via launcher env vars and capability scan

Stock APPLaunch and Gh0st OS both export APPLAUNCH_LINUX_KEYBOARD_DEVICE /
LV_LINUX_KEYBOARD_DEVICE naming the keyboard device; read those before any
filesystem guessing. Replace the /sys/class/input name match on \"tca8418\"
(which breaks under Gh0st OS, where the device is named \"gh0st app
keyboard\") with a capability-based scan of /dev/input/event* that accepts
any device reporting EV_KEY for a letter key.

Fixes #306

Co-Authored-By: Claude Sonnet 5 <noreply@anthropic.com>"
```

## Task 3: Stop silent failure in `EvdevInput._reader` — log once, expose `keyboard_available`

Today `_reader()` swallows every exception (including a missing `evdev` module) and retries forever every 0.5s with zero signal. This task makes it log once per failure state and exposes a `keyboard_available` attribute instead of blindly guessing a device that may not exist (the old `/dev/input/event3` fallback is gone as of Task 1 — `_auto_detect_device` can now return `None`).

**Files:**
- Modify: `flint/input/evdev_input.py:1-6` (imports), `:148-184` (`EvdevInput` class)
- Test: `tests/test_evdev_input.py` (same file)

- [ ] **Step 1: Write the failing tests**

Append to `tests/test_evdev_input.py`:

```python
import logging
import sys

from flint.input.evdev_input import EvdevInput


def test_reader_logs_once_and_returns_when_no_device_found(caplog):
    inp = EvdevInput.__new__(EvdevInput)
    inp._device_path = None
    inp.keyboard_available = False
    with caplog.at_level(logging.WARNING, logger=evdev_input_mod.__name__):
        inp._reader()
    assert sum("no keyboard" in r.message.lower() for r in caplog.records) == 1


def test_reader_logs_once_when_evdev_module_unavailable(monkeypatch, caplog):
    monkeypatch.setitem(sys.modules, "evdev", None)
    inp = EvdevInput.__new__(EvdevInput)
    inp._device_path = "/dev/input/event0"
    with caplog.at_level(logging.WARNING, logger=evdev_input_mod.__name__):
        inp._reader()
    assert sum("evdev module not available" in r.message for r in caplog.records) == 1


def test_reader_logs_open_failure_once_not_every_retry(monkeypatch, caplog):
    import evdev

    call_count = {"n": 0}

    class AlwaysFailsDevice:
        def __init__(self, path):
            call_count["n"] += 1
            raise OSError("no such device")

    monkeypatch.setattr(evdev, "InputDevice", AlwaysFailsDevice)

    sleep_calls = {"n": 0}

    def fake_sleep(_):
        sleep_calls["n"] += 1
        if sleep_calls["n"] >= 3:
            raise SystemExit  # breaks the infinite retry loop for the test

    monkeypatch.setattr(evdev_input_mod.time, "sleep", fake_sleep)

    inp = EvdevInput.__new__(EvdevInput)
    inp._device_path = "/dev/input/event0"
    inp._press_times = {}
    inp._locks = set()
    inp._q = evdev_input_mod.queue.SimpleQueue()

    with caplog.at_level(logging.WARNING, logger=evdev_input_mod.__name__):
        try:
            inp._reader()
        except SystemExit:
            pass

    assert call_count["n"] == 3
    assert inp.keyboard_available is False
    assert sum("unavailable" in r.message for r in caplog.records) == 1


def test_init_sets_keyboard_available_false_when_no_device(monkeypatch):
    monkeypatch.setattr(evdev_input_mod, "_auto_detect_device", lambda: None)
    inp = EvdevInput()
    inp._thread.join(timeout=1)
    assert inp.keyboard_available is False
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_evdev_input.py -v`
Expected: the four new tests FAIL — `EvdevInput` has no `keyboard_available` attribute yet, and `_reader` doesn't log.

- [ ] **Step 3: Add logging and `keyboard_available` to `EvdevInput`**

In `flint/input/evdev_input.py`, add to the top imports:

```python
import os
import time
import threading
import queue
import logging
from flint.input.base import Input
from flint.input.keycodes import SYM_LAYER, FN_LAYER

_log = logging.getLogger(__name__)
```

Replace the `EvdevInput` class body:

```python
class EvdevInput(Input):
    """Physical TCA8418 keyboard reader via evdev. Background thread."""

    def __init__(self):
        self._q: queue.SimpleQueue = queue.SimpleQueue()
        self._press_times: dict[int, float] = {}
        self._locks: set[str] = set()
        self._device_path = _auto_detect_device()
        self.keyboard_available = self._device_path is not None
        self._thread = threading.Thread(target=self._reader, daemon=True)
        self._thread.start()

    def _reader(self):
        if self._device_path is None:
            _log.warning("no keyboard device found — physical input disabled")
            return
        try:
            import evdev
        except ImportError:
            _log.warning("evdev module not available — physical input disabled")
            return
        device = None
        logged_open_failure = False
        while True:
            try:
                if device is None:
                    device = evdev.InputDevice(self._device_path)
                    self.keyboard_available = True
                    logged_open_failure = False
                for event in device.read_loop():
                    if event.type != evdev.ecodes.EV_KEY:
                        continue
                    _process_key_event(
                        self._q, self._press_times, event, time.monotonic(), self._locks
                    )
            except Exception as exc:
                device = None
                self.keyboard_available = False
                if not logged_open_failure:
                    _log.warning("keyboard device %s unavailable: %s", self._device_path, exc)
                    logged_open_failure = True
                time.sleep(0.5)

    def get_key(self) -> str | None:
        try:
            return self._q.get_nowait()
        except queue.Empty:
            return None
```

- [ ] **Step 4: Run all input tests to verify they pass**

Run: `FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_evdev_input.py tests/test_input.py tests/test_input_keycodes.py tests/test_input_modifiers.py tests/test_input_long_press.py tests/test_text_input.py -v`
Expected: all PASS.

- [ ] **Step 5: Full test suite + lint**

Run: `make test && make lint`
Expected: both clean. (`make test` runs headless with `SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy` per AGENTS.md — no pygame window should appear.)

- [ ] **Step 6: Commit**

```bash
git add flint/input/evdev_input.py tests/test_evdev_input.py
git commit -m "fix(input): log keyboard failures once instead of failing silently

_reader() previously swallowed every exception, including a missing evdev
module, and retried every 0.5s forever with no signal anywhere. Log once per
failure state and expose EvdevInput.keyboard_available so callers can tell
a missing keyboard from one that's merely still being opened.

Co-Authored-By: Claude Sonnet 5 <noreply@anthropic.com>"
```

## Task 4: Declare the Gh0st network permission in `flint.desktop`

Gh0st OS's sandboxed app contract gates privileged capabilities behind `X-Gh0st-Permissions` in the `.desktop` file. flint's networking tools (Wi-Fi/BT scanning, HTTP server, etc.) need `network`; flint doesn't read gamepads or mice, so no `keyboard` permission is needed here — the keyboard is already granted via the by-path device node per Task 1, not via this key.

**Files:**
- Modify: `flint.desktop`
- Test: `tests/test_desktop_entry.py` (new file)

- [ ] **Step 1: Write the failing test**

Create `tests/test_desktop_entry.py`:

```python
import configparser
from pathlib import Path

DESKTOP_FILE = Path(__file__).resolve().parent.parent / "flint.desktop"


def test_desktop_entry_declares_gh0st_network_permission():
    parser = configparser.ConfigParser(strict=False)
    parser.read(DESKTOP_FILE)
    entry = parser["Desktop Entry"]
    assert entry.get("X-Gh0st-Permissions") == "network"
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_desktop_entry.py -v`
Expected: FAIL — `assert None == "network"`.

- [ ] **Step 3: Add the permission key**

In `flint.desktop`, replace:

```
[Desktop Entry]
Name=Flint
Exec=/usr/bin/flint
Terminal=false
Icon=share/images/flint.png
Type=Application
```

with:

```
[Desktop Entry]
Name=Flint
Exec=/usr/bin/flint
Terminal=false
Icon=share/images/flint.png
Type=Application
X-Gh0st-Permissions=network
```

- [ ] **Step 4: Run the test to verify it passes**

Run: `FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_desktop_entry.py -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add flint.desktop tests/test_desktop_entry.py
git commit -m "chore(packaging): declare Gh0st OS network permission in flint.desktop

Gh0st OS's sandboxed app contract requires X-Gh0st-Permissions to list the
capabilities an app needs; flint's networking tools need it declared or the
sandbox denies them. See flint issue #306 comment for the Gh0st app
contract reference.

Co-Authored-By: Claude Sonnet 5 <noreply@anthropic.com>"
```

---

## Final verification (after all four tasks)

- [ ] Run: `make test`
  Expected: full suite clean, no regressions in `tests/test_input*.py` or `tests/test_text_input.py`.
- [ ] Run: `make lint`
  Expected: clean (`ruff` + `mypy` + `import-linter` + custom guards).
- [ ] Manually re-read `flint/input/evdev_input.py` top to bottom once: confirm `_EVDEV_KEY_MAP`, `_process_key_event`, `_apply_modifiers` are untouched (only `_auto_detect_device`, the new `_scan_for_keyboard`, and the `EvdevInput` class changed).

This plan does not touch real hardware and cannot be verified against a real Gh0st OS install from here — the reporter of #306 (or anyone with a Gh0st OS device) should confirm on real hardware once merged, per the "real-hardware verification order" in AGENTS.md (flint-cli first, screen last).
