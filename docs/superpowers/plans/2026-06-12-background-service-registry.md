# Background Service Registry Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace manual per-service boilerplate in `main.py` with a `ServiceRegistry` that auto-registers decorated singletons and drives `bind_status_icons` + `autostart_all` in two calls.

**Architecture:** A `@flint_background_service` decorator marks a `BackgroundServiceRuntime` subclass; the base `__init__` auto-registers the instance in `ServiceRegistry` at construction time. Each service implements `should_autostart(ctx)` and `autostart(ctx)`. `main.py` calls `ServiceRegistry.bind_status_icons` and `ServiceRegistry.autostart_all` once.

**Tech Stack:** Python 3.11+, pytest, existing `flint.core.background_service.BackgroundServiceRuntime`

---

## File Map

| Action | Path | Responsibility |
|--------|------|----------------|
| Create | `flint/core/service_registry.py` | `ServiceRegistry` singleton + `flint_background_service` decorator |
| Modify | `flint/core/background_service.py` | Add abstract `should_autostart` / `autostart`; auto-register in `__init__` |
| Modify | `flint/core/context.py` | Add optional `registry` field to `FlintContext` |
| Modify | `flint/web/runtime.py` | Add decorator + implement `should_autostart` / `autostart` |
| Modify | `flint/ble/findmy_runtime.py` | Add decorator + implement `should_autostart` / `autostart` |
| Modify | `flint/main.py` | Replace 4 manual blocks with 2 registry calls |
| Modify | `tests/test_background_service.py` | Add tests for auto-registration and new abstract methods |
| Create | `tests/test_service_registry.py` | Tests for `ServiceRegistry` |

---

### Task 1: `ServiceRegistry` core + decorator

**Files:**
- Create: `flint/core/service_registry.py`
- Create: `tests/test_service_registry.py`

- [ ] **Step 1: Write failing tests**

```python
# tests/test_service_registry.py
import os
os.environ["FLINT_MOCK_HAL"] = "1"

import pytest
from flint.core.service_registry import ServiceRegistry, flint_background_service
from flint.core.background_service import BackgroundServiceRuntime


def _make_service(name="Svc"):
    """Return a fresh decorated subclass + instance without polluting the registry."""
    @flint_background_service
    class _Svc(BackgroundServiceRuntime):
        _ICON = chr(0xF000)
        def should_autostart(self, ctx): return False
        def autostart(self, ctx): pass
    _Svc.__name__ = name
    return _Svc


def setup_function():
    ServiceRegistry._instances.clear()


def test_decorator_registers_instance_on_construction():
    Svc = _make_service()
    instance = Svc()
    assert instance in ServiceRegistry._instances


def test_register_twice_is_idempotent():
    Svc = _make_service()
    instance = Svc()
    ServiceRegistry.register(instance)  # second call
    assert ServiceRegistry._instances.count(instance) == 1


def test_bind_status_icons_reaches_all_services():
    Svc = _make_service()
    svc = Svc()
    icons: list = []
    ServiceRegistry.bind_status_icons(icons)
    svc._add_icon()
    assert chr(0xF000) in icons


def test_autostart_all_calls_autostart_when_should():
    calls = []

    @flint_background_service
    class _AutoSvc(BackgroundServiceRuntime):
        _ICON = chr(0xF001)
        def should_autostart(self, ctx): return True
        def autostart(self, ctx): calls.append("started")

    _AutoSvc()
    ServiceRegistry.autostart_all(ctx=object())
    assert calls == ["started"]


def test_autostart_all_skips_when_should_not():
    calls = []

    @flint_background_service
    class _SkipSvc(BackgroundServiceRuntime):
        _ICON = chr(0xF002)
        def should_autostart(self, ctx): return False
        def autostart(self, ctx): calls.append("started")

    _SkipSvc()
    ServiceRegistry.autostart_all(ctx=object())
    assert calls == []


def test_autostart_all_continues_after_exception():
    second_calls = []

    @flint_background_service
    class _FailSvc(BackgroundServiceRuntime):
        _ICON = chr(0xF003)
        def should_autostart(self, ctx): return True
        def autostart(self, ctx): raise RuntimeError("boom")

    @flint_background_service
    class _OkSvc(BackgroundServiceRuntime):
        _ICON = chr(0xF004)
        def should_autostart(self, ctx): return True
        def autostart(self, ctx): second_calls.append("ok")

    _FailSvc()
    _OkSvc()
    ServiceRegistry.autostart_all(ctx=object())  # must not raise
    assert second_calls == ["ok"]


def test_undecorated_class_not_registered():
    class _Plain(BackgroundServiceRuntime):
        _ICON = chr(0xF005)
        def should_autostart(self, ctx): return False
        def autostart(self, ctx): pass

    _Plain()
    for svc in ServiceRegistry._instances:
        assert not isinstance(svc, _Plain)
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_service_registry.py -v
```
Expected: `ImportError` or `ModuleNotFoundError` — `service_registry` does not exist yet.

- [ ] **Step 3: Create `flint/core/service_registry.py`**

```python
"""Process-wide registry for background service singletons."""
from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from flint.core.background_service import BackgroundServiceRuntime


class ServiceRegistry:
    _instances: list["BackgroundServiceRuntime"] = []

    @classmethod
    def register(cls, instance: "BackgroundServiceRuntime") -> None:
        if instance not in cls._instances:
            cls._instances.append(instance)

    @classmethod
    def bind_status_icons(cls, icons: list) -> None:
        for svc in cls._instances:
            svc.bind_status_icons(icons)

    @classmethod
    def autostart_all(cls, ctx) -> None:
        for svc in cls._instances:
            try:
                if svc.should_autostart(ctx):
                    svc.autostart(ctx)
            except Exception as exc:
                print(f"[services] autostart failed for {type(svc).__name__}: {exc}", flush=True)


def flint_background_service(cls):
    """Mark a BackgroundServiceRuntime subclass for auto-registration on instantiation."""
    cls._flint_background_service = True
    return cls
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_service_registry.py -v
```
Expected: all 7 tests PASS.

- [ ] **Step 5: Commit**

```bash
git add flint/core/service_registry.py tests/test_service_registry.py
git commit -m "feat(core): add ServiceRegistry and @flint_background_service decorator"
```

---

### Task 2: Wire auto-registration into `BackgroundServiceRuntime`

**Files:**
- Modify: `flint/core/background_service.py`
- Modify: `tests/test_background_service.py`

- [ ] **Step 1: Write failing tests**

Add to `tests/test_background_service.py` (after existing tests):

```python
from flint.core.service_registry import ServiceRegistry, flint_background_service


def setup_function():
    ServiceRegistry._instances.clear()


def test_decorated_subclass_auto_registers():
    @flint_background_service
    class _AutoReg(BackgroundServiceRuntime):
        _ICON = chr(0xF010)
        def should_autostart(self, ctx): return False
        def autostart(self, ctx): pass

    instance = _AutoReg()
    assert instance in ServiceRegistry._instances


def test_plain_subclass_not_auto_registered():
    class _NoReg(BackgroundServiceRuntime):
        _ICON = chr(0xF011)
        def should_autostart(self, ctx): return False
        def autostart(self, ctx): pass

    instance = _NoReg()
    assert instance not in ServiceRegistry._instances
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_background_service.py -v -k "auto_reg"
```
Expected: FAIL — `_AutoReg()` not in registry because `__init__` doesn't register yet.

- [ ] **Step 3: Update `BackgroundServiceRuntime.__init__` to auto-register**

Replace `__init__` in `flint/core/background_service.py`:

```python
    def __init__(self) -> None:
        self._status_icons: list | None = None
        if getattr(self.__class__, "_flint_background_service", False):
            from flint.core.service_registry import ServiceRegistry
            ServiceRegistry.register(self)
```

Also add the two abstract methods at the bottom of the class (before the closing of the class body):

```python
    from abc import abstractmethod

    @abstractmethod
    def should_autostart(self, ctx) -> bool:
        """Return True if this service should start automatically at boot."""
        ...

    @abstractmethod
    def autostart(self, ctx) -> None:
        """Start the service in a background thread. Called only when should_autostart returns True."""
        ...
```

Full updated `flint/core/background_service.py`:

```python
"""Base class for process-wide background service singletons.

Owns icon list binding and add/remove so every background service
(web server, FindMy beacon, …) gets consistent status-bar icon management.
"""
from __future__ import annotations

from abc import ABC, abstractmethod


class BackgroundServiceRuntime(ABC):
    """Process-wide singleton that keeps a background service running across tool screens.

    Subclasses set ``_ICON`` to a single character (e.g. ``chr(0xF0AC)``) and
    call ``_add_icon()`` / ``_remove_icon()`` when their service starts or stops.

    Decorated with ``@flint_background_service`` to auto-register in ``ServiceRegistry``.
    """

    _ICON: str = ""

    def __init__(self) -> None:
        self._status_icons: list | None = None
        if getattr(self.__class__, "_flint_background_service", False):
            from flint.core.service_registry import ServiceRegistry
            ServiceRegistry.register(self)

    def bind_status_icons(self, icons: list) -> None:
        """Attach the shell's shared icon list so service status is reflected globally."""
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

    @abstractmethod
    def should_autostart(self, ctx) -> bool:
        """Return True if this service should start automatically at boot."""
        ...

    @abstractmethod
    def autostart(self, ctx) -> None:
        """Start the service in a background thread. Called only when should_autostart returns True."""
        ...
```

- [ ] **Step 4: Fix existing test helper** — `_ConcreteService` in `tests/test_background_service.py` now needs the two abstract methods to be concrete:

```python
class _ConcreteService(BackgroundServiceRuntime):
    _ICON = chr(0xF111)  # fa-circle

    def should_autostart(self, ctx) -> bool:
        return False

    def autostart(self, ctx) -> None:
        pass
```

- [ ] **Step 5: Run all background_service tests**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_background_service.py -v
```
Expected: all tests PASS.

- [ ] **Step 6: Run full test suite to catch broken subclasses**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest -x -q 2>&1 | head -40
```
Expected: any `TypeError: Can't instantiate abstract class` failures point to subclasses that need the two new methods added. Fix those before continuing.

- [ ] **Step 7: Commit**

```bash
git add flint/core/background_service.py tests/test_background_service.py
git commit -m "feat(core): auto-register decorated services in BackgroundServiceRuntime.__init__"
```

---

### Task 3: Add `registry` field to `FlintContext`

**Files:**
- Modify: `flint/core/context.py`

- [ ] **Step 1: Add field**

In `flint/core/context.py`, add the import and field:

```python
# At top, inside TYPE_CHECKING block:
    from flint.core.registry import Registry

# In the FlintContext dataclass, after `remote_input`:
    registry: Optional["Registry"] = None
```

Full updated `flint/core/context.py`:

```python
from __future__ import annotations
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Optional

if TYPE_CHECKING:
    from flint.hal.base import FlintHAL
    from flint.hal.capabilities import DeviceCapabilities
    from flint.input.remote_input import RemoteInput
    from flint.web.screen_cast import ScreenCast
    from flint.ui.theme import Theme as ThemeType
    from flint.ui.nav_stack import NavStack
    from flint.core.registry import Registry


@dataclass
class FlintContext:
    hal: "FlintHAL"
    tool_id: str = ""
    _extra: dict = field(default_factory=dict)
    screen_cast: Optional["ScreenCast"] = None
    remote_input: Optional["RemoteInput"] = None
    registry: Optional["Registry"] = None
    theme: "ThemeType" = field(default_factory=lambda: _default_theme())
    status_icons: list = field(default_factory=list)
    nav: Optional["NavStack"] = None

    @property
    def capabilities(self) -> "DeviceCapabilities":
        return self.hal.capabilities()


def _default_theme() -> "ThemeType":
    from flint.ui.theme import Theme
    return Theme()
```

- [ ] **Step 2: Run tests**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_main.py -v
```
Expected: PASS (field is optional with default `None`, no existing callers break).

- [ ] **Step 3: Commit**

```bash
git add flint/core/context.py
git commit -m "feat(core): add optional registry field to FlintContext"
```

---

### Task 4: Implement `should_autostart` / `autostart` on `WebServerRuntime`

**Files:**
- Modify: `flint/web/runtime.py`
- Modify: `tests/test_web_server_tool.py` (add autostart tests)

- [ ] **Step 1: Write failing tests**

Add to `tests/test_web_server_tool.py` (or create `tests/test_web_runtime.py` if that file doesn't cover runtime):

```python
# tests/test_web_runtime.py
import os
os.environ["FLINT_MOCK_HAL"] = "1"

from unittest.mock import MagicMock, patch
from flint.core.service_registry import ServiceRegistry
from flint.web.runtime import WebServerRuntime


def setup_function():
    ServiceRegistry._instances.clear()


def _ctx(autostart_val="0"):
    ctx = MagicMock()
    ctx.hal.storage_get.return_value = autostart_val
    ctx.screen_cast = MagicMock()
    ctx.remote_input = MagicMock()
    ctx.registry = MagicMock()
    return ctx


def test_should_autostart_false_by_default():
    r = WebServerRuntime()
    assert not r.should_autostart(_ctx("0"))


def test_should_autostart_true_when_storage_set():
    r = WebServerRuntime()
    assert r.should_autostart(_ctx("1"))


def test_should_autostart_true_when_env_set(monkeypatch):
    monkeypatch.setenv("FLINT_WEB", "1")
    # Reload config to pick up env var — simplest: pass ctx that returns "0" storage
    r = WebServerRuntime()
    # WEB_AUTO is read at import time, so we patch it directly
    with patch("flint.web.runtime.WEB_AUTO", True):
        assert r.should_autostart(_ctx("0"))


def test_autostart_calls_web_start():
    r = WebServerRuntime()
    ctx = _ctx("1")
    with patch("flint.web.runtime.web_start") as mock_start:
        r.autostart(ctx)
    mock_start.assert_called_once_with(ctx.registry, ctx.screen_cast, ctx.remote_input, hal=ctx.hal)


def test_web_runtime_registered_in_service_registry():
    # The module-level RUNTIME singleton should be registered
    from flint.web.runtime import RUNTIME
    assert RUNTIME in ServiceRegistry._instances
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_web_runtime.py -v
```
Expected: FAIL — `should_autostart` / `autostart` not yet implemented; `RUNTIME` not in registry.

- [ ] **Step 3: Update `flint/web/runtime.py`**

```python
"""Shared web-server runtime state."""
from __future__ import annotations

import asyncio

from flint.config import WEB_AUTO
from flint.core.background_service import BackgroundServiceRuntime
from flint.core.service_registry import flint_background_service


@flint_background_service
class WebServerRuntime(BackgroundServiceRuntime):
    _ICON = chr(0xF0AC)  # fa-globe

    def __init__(self) -> None:
        super().__init__()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._running = False
        self.ip = ""
        self.port = 0

    @property
    def running(self) -> bool:
        return self._running

    def mark_running(self, loop: asyncio.AbstractEventLoop, ip: str, port: int) -> None:
        self._loop = loop
        self.ip = ip
        self.port = port
        self._running = True
        self._add_icon()

    def mark_stopped(self) -> None:
        self._running = False
        self._loop = None
        self._remove_icon()

    def request_stop(self) -> None:
        if self._loop and self._running:
            self._loop.call_soon_threadsafe(self._loop.stop)

    def should_autostart(self, ctx) -> bool:
        if WEB_AUTO:
            return True
        try:
            return ctx.hal.storage_get(None, "web_server", "autostart") == "1"
        except Exception:
            return False

    def autostart(self, ctx) -> None:
        from flint.web.autostart import start as web_start
        web_start(ctx.registry, ctx.screen_cast, ctx.remote_input, hal=ctx.hal)


RUNTIME = WebServerRuntime()
```

- [ ] **Step 4: Run tests**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_web_runtime.py tests/test_web_server_tool.py -v
```
Expected: all PASS.

- [ ] **Step 5: Commit**

```bash
git add flint/web/runtime.py tests/test_web_runtime.py
git commit -m "feat(web): implement should_autostart/autostart on WebServerRuntime"
```

---

### Task 5: Implement `should_autostart` / `autostart` on `FindMyRuntime`

**Files:**
- Modify: `flint/ble/findmy_runtime.py`
- Modify: `tests/test_findmy_runtime.py`

- [ ] **Step 1: Write failing tests**

Add to `tests/test_findmy_runtime.py`:

```python
from unittest.mock import MagicMock, patch
from flint.core.service_registry import ServiceRegistry


def setup_function():
    ServiceRegistry._instances.clear()


def _ctx(beacon_val="0"):
    ctx = MagicMock()
    ctx.hal.storage_get.return_value = beacon_val
    return ctx


def test_should_autostart_false_by_default():
    r = FindMyRuntime()
    assert not r.should_autostart(_ctx("0"))


def test_should_autostart_true_when_storage_set():
    r = FindMyRuntime()
    assert r.should_autostart(_ctx("1"))


def test_should_autostart_returns_false_on_exception():
    r = FindMyRuntime()
    ctx = MagicMock()
    ctx.hal.storage_get.side_effect = OSError("no storage")
    assert not r.should_autostart(ctx)


def test_autostart_calls_findmy_start():
    r = FindMyRuntime()
    ctx = _ctx("1")
    with patch("flint.ble.findmy_runtime.findmy_start") as mock_start:
        r.autostart(ctx)
    mock_start.assert_called_once_with(ctx.hal)


def test_findmy_runtime_registered_in_service_registry():
    from flint.ble.findmy_runtime import FINDMY_RUNTIME
    assert FINDMY_RUNTIME in ServiceRegistry._instances
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_findmy_runtime.py -v -k "autostart"
```
Expected: FAIL.

- [ ] **Step 3: Update `flint/ble/findmy_runtime.py`**

```python
"""Process-wide singleton tracking FindMy beacon state."""
from __future__ import annotations

from flint.core.background_service import BackgroundServiceRuntime
from flint.core.service_registry import flint_background_service


@flint_background_service
class FindMyRuntime(BackgroundServiceRuntime):
    _ICON = chr(0xF3C5)  # fa-map-marker

    def __init__(self) -> None:
        super().__init__()
        self._active = False

    @property
    def active(self) -> bool:
        return self._active

    def mark_active(self) -> None:
        self._active = True
        self._add_icon()

    def mark_stopped(self) -> None:
        self._active = False
        self._remove_icon()

    def should_autostart(self, ctx) -> bool:
        try:
            return ctx.hal.storage_get(None, "findmy_beacon", "beacon_active") == "1"
        except Exception:
            return False

    def autostart(self, ctx) -> None:
        from flint.ble.findmy_autostart import start as findmy_start
        findmy_start(ctx.hal)


FINDMY_RUNTIME = FindMyRuntime()
```

- [ ] **Step 4: Run tests**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_findmy_runtime.py tests/test_findmy_beacon.py -v
```
Expected: all PASS.

- [ ] **Step 5: Commit**

```bash
git add flint/ble/findmy_runtime.py tests/test_findmy_runtime.py
git commit -m "feat(ble): implement should_autostart/autostart on FindMyRuntime"
```

---

### Task 6: Simplify `main.py`

**Files:**
- Modify: `flint/main.py`
- Modify: `tests/test_main.py`

- [ ] **Step 1: Write a test verifying the registry calls happen**

Add to `tests/test_main.py`:

```python
from unittest.mock import patch, MagicMock


def test_build_context_sets_registry():
    from flint.core.registry import Registry
    ctx = build_context()
    # registry is not set by build_context — it's set in main() after discover()
    # This test verifies the field exists and defaults to None
    assert ctx.registry is None


def test_main_binds_and_autostarts_via_registry(monkeypatch):
    """main() must call ServiceRegistry.bind_status_icons and autostart_all."""
    from flint.core.service_registry import ServiceRegistry

    bind_calls = []
    autostart_calls = []

    monkeypatch.setattr(ServiceRegistry, "bind_status_icons", lambda icons: bind_calls.append(icons))
    monkeypatch.setattr(ServiceRegistry, "autostart_all", lambda ctx: autostart_calls.append(ctx))

    # Patch the main loop so main() exits immediately
    with patch("flint.main._run_loop", return_value=False):
        from flint.main import main
        try:
            main()
        except SystemExit:
            pass

    assert len(bind_calls) == 1
    assert len(autostart_calls) == 1
```

> Note: If `_run_loop` is not the right hook point, adapt the patch target to whatever exits the `main()` loop cleanly. Check `flint/main.py` for the loop structure and patch the inner loop callable.

- [ ] **Step 2: Identify exact lines to replace in `main.py`**

Lines 112–134 in `flint/main.py`:

```python
        from flint.web.runtime import RUNTIME
        RUNTIME.bind_status_icons(ctx.status_icons)  # globe icon reflects server state

        from flint.ble.findmy_runtime import FINDMY_RUNTIME
        FINDMY_RUNTIME.bind_status_icons(ctx.status_icons)

        web_auto = WEB_AUTO
        if not web_auto:
            # Persisted on-device toggle (set from the Web Server tool screen).
            try:
                web_auto = ctx.hal.storage_get(None, "web_server", "autostart") == "1"
            except Exception:
                web_auto = False
        if web_auto:
            from flint.web.autostart import start as web_start
            web_start(registry, screen_cast, remote_input, hal=ctx.hal)

        try:
            _beacon_auto = ctx.hal.storage_get(None, "findmy_beacon", "beacon_active") == "1"
        except Exception:
            _beacon_auto = False
        if _beacon_auto:
            from flint.ble.findmy_autostart import start as findmy_start
            findmy_start(ctx.hal)
```

Replace with:

```python
        ctx.registry = registry

        from flint.core.service_registry import ServiceRegistry
        ServiceRegistry.bind_status_icons(ctx.status_icons)
        ServiceRegistry.autostart_all(ctx)
```

Also remove the now-unused `WEB_AUTO` import from `flint/config.py` imports at the top of `main.py` if it's only used in the deleted block. Check with:

```bash
grep -n "WEB_AUTO" flint/main.py
```

If the only remaining reference is the import line, remove it.

- [ ] **Step 3: Apply the change**

Edit `flint/main.py` to replace the 23-line block with the 4-line replacement above.

- [ ] **Step 4: Run tests**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_main.py -v
```
Expected: all PASS.

- [ ] **Step 5: Run full suite**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest -q 2>&1 | tail -20
```
Expected: no new failures.

- [ ] **Step 6: Run lint**

```bash
make lint
```
Expected: no errors.

- [ ] **Step 7: Commit**

```bash
git add flint/main.py tests/test_main.py
git commit -m "refactor(main): replace manual service blocks with ServiceRegistry (issue #156)"
```

---

## Final verification

- [ ] `make lint` — clean
- [ ] `make test` — all green
- [ ] Confirm `main.py` no longer imports `RUNTIME`, `FINDMY_RUNTIME`, `WEB_AUTO`, `web_start`, or `findmy_start` directly
