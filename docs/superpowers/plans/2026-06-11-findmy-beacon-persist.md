# FindMy Beacon — Persistent State & Background Runtime Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make the FindMy Beacon keep advertising after screen exit, persist config and active state across sessions, and show a status bar icon globally.

**Architecture:** A `BackgroundServiceRuntime` base class in `flint/core/` owns icon list binding and add/remove. `WebServerRuntime` and a new `FindMyRuntime` both inherit from it. `main.py` binds the icon list and auto-resumes the beacon at boot. The tool's `deinit()` becomes UI-only — the radio keeps running.

**Tech Stack:** Python 3.13, PIL, `flint.hal` (bt_findmy_advertise/stop, storage_get/set), pytest.

---

## File Map

| Action | Path | Responsibility |
|--------|------|----------------|
| Create | `flint/core/background_service.py` | `BackgroundServiceRuntime` base class |
| Create | `flint/ble/__init__.py` | package marker |
| Create | `flint/ble/findmy_runtime.py` | `FindMyRuntime` + `FINDMY_RUNTIME` singleton |
| Create | `flint/ble/findmy_autostart.py` | boot-time beacon resume |
| Modify | `flint/web/runtime.py` | inherit from `BackgroundServiceRuntime` |
| Modify | `flint/main.py` | bind + autostart `FINDMY_RUNTIME` |
| Modify | `tools/ble/findmy_beacon.py` | persist config/state, delegate to runtime, no-op deinit |
| Create | `tests/test_background_service.py` | unit tests for base class |
| Create | `tests/test_findmy_runtime.py` | unit tests for `FindMyRuntime` |
| Modify | `tests/test_findmy_beacon.py` | update existing tests for new behavior |

---

## Task 1: `BackgroundServiceRuntime` base class

**Files:**
- Create: `flint/core/background_service.py`
- Create: `tests/test_background_service.py`

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_background_service.py
import pytest
from flint.core.background_service import BackgroundServiceRuntime


class _ConcreteService(BackgroundServiceRuntime):
    _ICON = chr(0xF111)


def test_bind_status_icons_stores_reference():
    svc = _ConcreteService()
    icons: list = []
    svc.bind_status_icons(icons)
    svc._add_icon()
    assert chr(0xF111) in icons


def test_add_icon_idempotent():
    svc = _ConcreteService()
    icons: list = []
    svc.bind_status_icons(icons)
    svc._add_icon()
    svc._add_icon()
    assert icons.count(chr(0xF111)) == 1


def test_remove_icon_clears():
    svc = _ConcreteService()
    icons: list = []
    svc.bind_status_icons(icons)
    svc._add_icon()
    svc._remove_icon()
    assert chr(0xF111) not in icons


def test_remove_icon_tolerates_missing():
    svc = _ConcreteService()
    icons: list = []
    svc.bind_status_icons(icons)
    svc._remove_icon()  # must not raise


def test_no_icons_bound_add_does_nothing():
    svc = _ConcreteService()
    svc._add_icon()  # no list bound — must not raise


def test_no_icons_bound_remove_does_nothing():
    svc = _ConcreteService()
    svc._remove_icon()  # no list bound — must not raise
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_background_service.py -v
```

Expected: `ModuleNotFoundError: No module named 'flint.core.background_service'`

- [ ] **Step 3: Implement `BackgroundServiceRuntime`**

```python
# flint/core/background_service.py
from __future__ import annotations


class BackgroundServiceRuntime:
    """Base for process-wide singleton runtimes that show a status bar icon."""

    _ICON: str  # subclass must define

    def __init__(self) -> None:
        self._status_icons: list | None = None

    def bind_status_icons(self, icons: list) -> None:
        self._status_icons = icons

    def _add_icon(self) -> None:
        if self._status_icons is not None and self._ICON not in self._status_icons:
            self._status_icons.append(self._ICON)

    def _remove_icon(self) -> None:
        if self._status_icons is not None:
            try:
                self._status_icons.remove(self._ICON)
            except ValueError:
                pass
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_background_service.py -v
```

Expected: 6 PASSED

- [ ] **Step 5: Commit**

```bash
git add flint/core/background_service.py tests/test_background_service.py
git commit -m "feat(core): add BackgroundServiceRuntime base class"
```

---

## Task 2: Migrate `WebServerRuntime` to inherit from base

**Files:**
- Modify: `flint/web/runtime.py`

- [ ] **Step 1: Run existing web server tests to establish baseline**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_web_server_tool.py -v
```

Expected: all PASSED (note the count for comparison after refactor)

- [ ] **Step 2: Replace icon management in `WebServerRuntime`**

Open `flint/web/runtime.py`. The current file has:
- module-level `_ICON = chr(0xF0AC)`
- `self._status_icons: list | None = None` in `__init__`
- `bind_status_icons` method
- inline `if self._status_icons is not None and _ICON not in ...` in `mark_running`
- inline `try: self._status_icons.remove(_ICON)` in `mark_stopped`

Replace the entire file with:

```python
"""Shared web-server runtime state.

The autostart path (flint/main.py) and Web Server tool screen
(tools/system/web_server_tool.py) may bring the server up. They run in
different threads with different event loops, so a process-wide singleton is
the single source of truth for "is the web server running, where, and how do
I stop it".

Without this, the tool screen showed STATUS: STOPPED while an autostart server
was actually serving, and pressing START would try to bind an already-used port.
"""
from __future__ import annotations

import asyncio

from flint.core.background_service import BackgroundServiceRuntime

_ICON = chr(0xF0AC)  # fa-globe


class WebServerRuntime(BackgroundServiceRuntime):
    _ICON = _ICON

    def __init__(self) -> None:
        super().__init__()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._running: bool = False
        self.ip: str = ""
        self.port: int = 0

    @property
    def running(self) -> bool:
        return self._running

    def mark_running(
        self, loop: asyncio.AbstractEventLoop, ip: str, port: int
    ) -> None:
        self._loop = loop
        self._running = True
        self.ip = ip
        self.port = port
        self._add_icon()

    def mark_stopped(self) -> None:
        self._running = False
        self._remove_icon()

    def request_stop(self) -> None:
        if self._loop is not None:
            self._loop.call_soon_threadsafe(self._loop.stop)


RUNTIME = WebServerRuntime()
```

- [ ] **Step 3: Run web server tests to confirm no regressions**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_web_server_tool.py -v
```

Expected: same count as Step 1, all PASSED

- [ ] **Step 4: Commit**

```bash
git add flint/web/runtime.py
git commit -m "refactor(web): inherit WebServerRuntime from BackgroundServiceRuntime"
```

---

## Task 3: `FindMyRuntime` singleton

**Files:**
- Create: `flint/ble/__init__.py`
- Create: `flint/ble/findmy_runtime.py`
- Create: `tests/test_findmy_runtime.py`

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_findmy_runtime.py
import pytest
from flint.ble.findmy_runtime import FindMyRuntime

_ICON = chr(0xF3C5)


@pytest.fixture
def runtime():
    rt = FindMyRuntime()
    return rt


def test_initially_not_active(runtime):
    assert not runtime.active


def test_mark_active_sets_flag(runtime):
    runtime.mark_active()
    assert runtime.active


def test_mark_stopped_clears_flag(runtime):
    runtime.mark_active()
    runtime.mark_stopped()
    assert not runtime.active


def test_mark_active_adds_icon(runtime):
    icons: list = []
    runtime.bind_status_icons(icons)
    runtime.mark_active()
    assert _ICON in icons


def test_mark_stopped_removes_icon(runtime):
    icons: list = []
    runtime.bind_status_icons(icons)
    runtime.mark_active()
    runtime.mark_stopped()
    assert _ICON not in icons


def test_mark_stopped_without_active_is_safe(runtime):
    icons: list = []
    runtime.bind_status_icons(icons)
    runtime.mark_stopped()  # must not raise
    assert not runtime.active
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_findmy_runtime.py -v
```

Expected: `ModuleNotFoundError: No module named 'flint.ble'`

- [ ] **Step 3: Create the package and runtime**

```python
# flint/ble/__init__.py
```

```python
# flint/ble/findmy_runtime.py
from __future__ import annotations

from flint.core.background_service import BackgroundServiceRuntime


class FindMyRuntime(BackgroundServiceRuntime):
    _ICON = chr(0xF3C5)  # fa-location-dot

    def __init__(self) -> None:
        super().__init__()
        self._active: bool = False

    @property
    def active(self) -> bool:
        return self._active

    def mark_active(self) -> None:
        self._active = True
        self._add_icon()

    def mark_stopped(self) -> None:
        self._active = False
        self._remove_icon()


FINDMY_RUNTIME = FindMyRuntime()
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_findmy_runtime.py -v
```

Expected: 6 PASSED

- [ ] **Step 5: Commit**

```bash
git add flint/ble/__init__.py flint/ble/findmy_runtime.py tests/test_findmy_runtime.py
git commit -m "feat(ble): add FindMyRuntime singleton"
```

---

## Task 4: `findmy_autostart.py` — boot-time beacon resume

**Files:**
- Create: `flint/ble/findmy_autostart.py`

No new test file needed — this is a thin orchestrator; its behavior is covered by integration in Task 6 (main.py). The individual pieces it calls (`_generate_keypair`, `bt_findmy_advertise`, `FINDMY_RUNTIME.mark_active`) are each tested separately.

- [ ] **Step 1: Create `findmy_autostart.py`**

```python
# flint/ble/findmy_autostart.py
"""Boot-time FindMy beacon resume.

Called from flint/main.py when storage indicates the beacon was active at
last shutdown. Mirrors the pattern of flint/web/autostart.py.
"""
from __future__ import annotations

from flint.ble.findmy_runtime import FINDMY_RUNTIME

_TAG_TYPES = ["AirTag", "Samsung", "Tile"]
_INTERVALS = [1, 2, 5, 10]  # seconds


def start(hal) -> None:
    """Load persisted config, generate a keypair, and start advertising."""
    try:
        tag_idx = int(hal.storage_get(None, "findmy_beacon", "tag_type") or "0")
        interval_idx = int(hal.storage_get(None, "findmy_beacon", "interval_idx") or "1")
    except (TypeError, ValueError):
        tag_idx = 0
        interval_idx = 1

    import threading
    threading.Thread(target=_advertise, args=(hal, tag_idx, interval_idx), daemon=True).start()


def _advertise(hal, tag_idx: int, interval_idx: int) -> None:
    try:
        from cryptography.hazmat.primitives.asymmetric import ec
        from cryptography.hazmat.backends import default_backend

        private_key = ec.generate_private_key(ec.SECP224R1(), default_backend())
        pub_x = private_key.public_key().public_numbers().x.to_bytes(28, byteorder="big")

        from tools.ble.findmy_beacon import (
            _build_apple_payload,
            _build_samsung_payload,
            _build_tile_payload,
            _mac_from_key,
            _TAG_APPLE,
            _TAG_SAMSUNG,
        )

        mac_bytes = bytearray(pub_x[:6])
        mac_bytes[0] |= 0xC0
        mac = ":".join(f"{b:02X}" for b in mac_bytes)

        tag = _TAG_TYPES[tag_idx % len(_TAG_TYPES)]
        if tag == _TAG_APPLE:
            payload = _build_apple_payload(pub_x)
        elif tag == _TAG_SAMSUNG:
            payload = _build_samsung_payload(pub_x)
        else:
            payload = _build_tile_payload(pub_x)

        interval_ms = _INTERVALS[interval_idx % len(_INTERVALS)] * 1000
        hal.bt_findmy_advertise(payload, mac, interval_ms)
        FINDMY_RUNTIME.mark_active()
    except Exception:
        pass  # autostart failure is silent — user can re-arm from the tool
```

- [ ] **Step 2: Run full test suite to confirm nothing broken**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest -v
```

Expected: all PASSED

- [ ] **Step 3: Commit**

```bash
git add flint/ble/findmy_autostart.py
git commit -m "feat(ble): add findmy_autostart for boot-time beacon resume"
```

---

## Task 5: Update `tools/ble/findmy_beacon.py`

**Files:**
- Modify: `tools/ble/findmy_beacon.py`

This is the largest change. We touch: `__init__`, `init`, `deinit`, `_toggle_beacon`, `on_key` (config persistence), and `render`.

- [ ] **Step 1: Write new/updated tests first**

Add these tests to `tests/test_findmy_beacon.py`. The existing tests stay — update only `test_on_key_tab_toggles_beacon` and `test_on_key_key1_toggles_beacon` to use `FINDMY_RUNTIME.active` instead of `tool._beacon_active`:

```python
# Add at the top of test_findmy_beacon.py (after existing imports):
import time
from flint.ble.findmy_runtime import FINDMY_RUNTIME

# Add this fixture:
@pytest.fixture(autouse=True)
def _reset_runtime():
    FINDMY_RUNTIME._active = False
    FINDMY_RUNTIME._status_icons = None
    yield
    FINDMY_RUNTIME._active = False
    FINDMY_RUNTIME._status_icons = None


# Replace test_on_key_tab_toggles_beacon:
def test_on_key_tab_toggles_beacon(tool, ctx):
    tool.init(ctx)
    time.sleep(0.15)
    assert not FINDMY_RUNTIME.active
    tool.on_key(ctx, "TAB")
    assert FINDMY_RUNTIME.active
    tool.on_key(ctx, "TAB")
    assert not FINDMY_RUNTIME.active
    tool.deinit(ctx)


# Replace test_on_key_key1_toggles_beacon:
def test_on_key_key1_toggles_beacon(tool, ctx):
    tool.init(ctx)
    time.sleep(0.15)
    tool.on_key(ctx, "KEY1")
    assert FINDMY_RUNTIME.active
    tool.deinit(ctx)


# Add new tests:
def test_deinit_does_not_stop_beacon(tool, ctx):
    tool.init(ctx)
    time.sleep(0.15)
    tool.on_key(ctx, "TAB")
    assert FINDMY_RUNTIME.active
    tool.deinit(ctx)
    assert FINDMY_RUNTIME.active  # radio keeps running


def test_config_persisted_on_tag_change(tool, ctx):
    tool.init(ctx)
    tool._cursor = 0
    tool.on_key(ctx, "RIGHT")
    saved = ctx.hal.storage_get(None, "findmy_beacon", "tag_type")
    assert saved == str(tool._tag_type_idx)
    tool.deinit(ctx)


def test_config_persisted_on_interval_change(tool, ctx):
    tool.init(ctx)
    tool._cursor = 1
    tool.on_key(ctx, "RIGHT")
    saved = ctx.hal.storage_get(None, "findmy_beacon", "interval_idx")
    assert saved == str(tool._interval_idx)
    tool.deinit(ctx)


def test_config_persisted_on_tx_power_change(tool, ctx):
    tool.init(ctx)
    tool._cursor = 2
    tool.on_key(ctx, "RIGHT")
    saved = ctx.hal.storage_get(None, "findmy_beacon", "tx_power_idx")
    assert saved == str(tool._tx_idx)
    tool.deinit(ctx)


def test_config_loaded_on_reinit(tool, ctx):
    ctx.hal.storage_set(None, "findmy_beacon", "tag_type", "2")
    ctx.hal.storage_set(None, "findmy_beacon", "interval_idx", "3")
    ctx.hal.storage_set(None, "findmy_beacon", "tx_power_idx", "1")
    tool.init(ctx)
    assert tool._tag_type_idx == 2
    assert tool._interval_idx == 3
    assert tool._tx_idx == 1
    tool.deinit(ctx)


def test_beacon_active_persisted_on_toggle(tool, ctx):
    tool.init(ctx)
    time.sleep(0.15)
    tool.on_key(ctx, "TAB")
    assert ctx.hal.storage_get(None, "findmy_beacon", "beacon_active") == "1"
    tool.on_key(ctx, "TAB")
    assert ctx.hal.storage_get(None, "findmy_beacon", "beacon_active") == "0"
    tool.deinit(ctx)


def test_beacon_resumes_on_init_if_was_active(tool, ctx):
    ctx.hal.storage_set(None, "findmy_beacon", "beacon_active", "1")
    tool.init(ctx)
    time.sleep(0.15)
    assert FINDMY_RUNTIME.active
    tool.deinit(ctx)


def test_status_icon_bound_on_init(tool, ctx):
    ctx.status_icons = []
    tool.init(ctx)
    time.sleep(0.15)
    tool.on_key(ctx, "TAB")
    assert chr(0xF3C5) in ctx.status_icons
    tool.deinit(ctx)
```

- [ ] **Step 2: Run new tests to verify they fail**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_findmy_beacon.py -v
```

Expected: new tests FAIL, existing tests PASS

- [ ] **Step 3: Update `tools/ble/findmy_beacon.py`**

Replace `__init__`, `init`, `deinit`, `_toggle_beacon`, the LEFT/RIGHT cursor handler in `on_key`, and the `render` status read:

```python
# In FindMyBeaconTool:

def __init__(self) -> None:
    self._tag_type_idx: int = 0
    self._interval_idx: int = 1  # 2s default
    self._tx_idx: int = 0
    self._pub_key_x: bytes | None = None
    self._mac: str = "??:??:??:??:??:??"
    self._error: str | None = None
    self._cursor: int = 0
    self._ctx: Any = None
    self._lock = threading.Lock()

def init(self, ctx) -> None:
    from flint.ble.findmy_runtime import FINDMY_RUNTIME
    self._ctx = ctx
    self._error = None
    FINDMY_RUNTIME.bind_status_icons(ctx.status_icons)

    # Load persisted config.
    def _load_int(key: str, default: int) -> int:
        try:
            return int(ctx.hal.storage_get(None, self.id, key) or default)
        except (TypeError, ValueError):
            return default

    self._tag_type_idx = _load_int("tag_type", 0)
    self._interval_idx = _load_int("interval_idx", 1)
    self._tx_idx = _load_int("tx_power_idx", 0)

    # If beacon was active before exit but not currently advertising, re-arm.
    beacon_was_active = ctx.hal.storage_get(None, self.id, "beacon_active") == "1"
    if beacon_was_active and not FINDMY_RUNTIME.active:
        self._pub_key_x = None
        self._mac = "GENERATING..."
        threading.Thread(target=self._generate_key_and_resume, daemon=True).start()
    elif not FINDMY_RUNTIME.active:
        self._pub_key_x = None
        self._mac = "GENERATING..."
        threading.Thread(target=self._generate_key, daemon=True).start()
    # else: beacon already running from autostart — pub_key unknown in this
    # session but MAC display will show placeholder until user regenerates.

def _generate_key_and_resume(self) -> None:
    """Generate keypair, advertise, and mark runtime active."""
    try:
        _, pub_x = _generate_keypair()
        with self._lock:
            self._pub_key_x = pub_x
            self._mac = _mac_from_key(pub_x)
        mac, payload = self._build_beacon_for_tag(self._tag_type_idx)
        interval_ms = self._INTERVALS[self._interval_idx] * 1000
        self._ctx.hal.bt_findmy_advertise(payload, mac, interval_ms)
        from flint.ble.findmy_runtime import FINDMY_RUNTIME
        FINDMY_RUNTIME.mark_active()
        self._error = None
    except Exception as e:
        self._error = str(e)

def deinit(self, ctx) -> None:
    # UI-only reset. Radio keeps running.
    self._error = None
    self._cursor = 0

def _toggle_beacon(self) -> None:
    from flint.ble.findmy_runtime import FINDMY_RUNTIME
    with self._lock:
        if FINDMY_RUNTIME.active:
            try:
                self._ctx.hal.bt_findmy_stop()
            except Exception as e:
                self._error = str(e)
            FINDMY_RUNTIME.mark_stopped()
            self._ctx.hal.storage_set(None, self.id, "beacon_active", "0")
        else:
            try:
                mac, payload = self._build_beacon_for_tag(self._tag_type_idx)
                interval_ms = self._INTERVALS[self._interval_idx] * 1000
                self._ctx.hal.bt_findmy_advertise(payload, mac, interval_ms)
                FINDMY_RUNTIME.mark_active()
                self._ctx.hal.storage_set(None, self.id, "beacon_active", "1")
                self._error = None
            except Exception as e:
                self._error = str(e)
```

In `on_key`, replace the LEFT/RIGHT cursor block to add `storage_set` calls after each config change:

```python
elif key in ("LEFT", "RIGHT"):
    delta = 1 if key == "RIGHT" else -1
    if self._cursor == 0:
        self._tag_type_idx = (self._tag_type_idx + delta) % len(self._TAG_TYPES)
        self._ctx.hal.storage_set(None, self.id, "tag_type", str(self._tag_type_idx))
    elif self._cursor == 1:
        self._interval_idx = (self._interval_idx + delta) % len(self._INTERVALS)
        self._ctx.hal.storage_set(None, self.id, "interval_idx", str(self._interval_idx))
    elif self._cursor == 2:
        self._tx_idx = (self._tx_idx + delta) % len(self._TX_POWERS)
        self._ctx.hal.storage_set(None, self.id, "tx_power_idx", str(self._tx_idx))
    elif self._cursor == 3:
        try:
            _, pub_x = _generate_keypair()
            with self._lock:
                self._pub_key_x = pub_x
                self._mac = _mac_from_key(pub_x)
            from flint.ble.findmy_runtime import FINDMY_RUNTIME
            if FINDMY_RUNTIME.active:
                self._ctx.hal.bt_findmy_stop()
                FINDMY_RUNTIME.mark_stopped()
                self._toggle_beacon()
        except Exception as e:
            self._error = str(e)
```

In `render`, replace the two status lines:

```python
from flint.ble.findmy_runtime import FINDMY_RUNTIME
status_color = SUCCESS if FINDMY_RUNTIME.active else TEXT_MUTED
status_text = "ACTIVE" if FINDMY_RUNTIME.active else "IDLE"
```

- [ ] **Step 4: Run all findmy beacon tests**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_findmy_beacon.py -v
```

Expected: all PASSED

- [ ] **Step 5: Commit**

```bash
git add tools/ble/findmy_beacon.py tests/test_findmy_beacon.py
git commit -m "feat(tools): persist findmy beacon config and state, no-op deinit"
```

---

## Task 6: Wire `FINDMY_RUNTIME` into `main.py`

**Files:**
- Modify: `flint/main.py`

- [ ] **Step 1: Add bind + autostart block after the web server block**

In `flint/main.py`, locate this block (around line 112–125):

```python
from flint.web.runtime import RUNTIME
RUNTIME.bind_status_icons(ctx.status_icons)  # globe icon reflects server state

web_auto = WEB_AUTO
if not web_auto:
    try:
        web_auto = ctx.hal.storage_get(None, "web_server", "autostart") == "1"
    except Exception:
        web_auto = False
if web_auto:
    from flint.web.autostart import start as web_start
    web_start(registry, screen_cast, remote_input, hal=ctx.hal)
```

Immediately after that block, add:

```python
from flint.ble.findmy_runtime import FINDMY_RUNTIME
FINDMY_RUNTIME.bind_status_icons(ctx.status_icons)

try:
    _beacon_auto = ctx.hal.storage_get(None, "findmy_beacon", "beacon_active") == "1"
except Exception:
    _beacon_auto = False
if _beacon_auto:
    from flint.ble.findmy_autostart import start as findmy_start
    findmy_start(ctx.hal)
```

- [ ] **Step 2: Run full test suite**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest -v
```

Expected: all PASSED

- [ ] **Step 3: Run lint**

```bash
make lint
```

Expected: no errors

- [ ] **Step 4: Commit**

```bash
git add flint/main.py
git commit -m "feat(main): bind FindMyRuntime and autostart beacon on boot"
```

---

## Task 7: Final verification

- [ ] **Step 1: Run the full test suite**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest -v
```

Expected: all PASSED

- [ ] **Step 2: Run lint**

```bash
make lint
```

Expected: clean

- [ ] **Step 3: Smoke test in emulator**

```bash
make run
```

Open `FindMy Beacon` tool. Toggle beacon ON. Press BACK. Re-enter the tool — status should show `ACTIVE`. Toggle OFF. Press BACK. Re-enter — status should show `IDLE`. Check that the status bar icon appears when active and disappears when stopped.

- [ ] **Step 4: Final commit if any fixups needed, then tag clean**

```bash
git add -p
git commit -m "fix(findmy_beacon): <describe fixup if any>"
```
