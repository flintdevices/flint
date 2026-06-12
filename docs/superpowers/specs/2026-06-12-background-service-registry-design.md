# Background Service Registry

**Date:** 2026-06-12
**Issue:** #156

## Problem

`main.py` manually handles each background service with its own import, storage read, and `start()` call. Adding a new service requires editing `main.py`. The two existing services (`WebServerRuntime`, `FindMyRuntime`) already share `BackgroundServiceRuntime` but nothing coordinates them.

## Goal

`main.py` calls two methods regardless of how many services exist:

```python
ServiceRegistry.bind_status_icons(ctx.status_icons)
ServiceRegistry.autostart_all(ctx)
```

New services register themselves via `@flint_background_service` — no `main.py` edit required.

## Architecture

### `flint/core/service_registry.py` (new)

Process-wide singleton. Holds a list of `BackgroundServiceRuntime` instances.

```python
class ServiceRegistry:
    _instances: list[BackgroundServiceRuntime] = []

    @classmethod
    def register(cls, instance: BackgroundServiceRuntime) -> None: ...

    @classmethod
    def bind_status_icons(cls, icons: list) -> None:
        for svc in cls._instances:
            svc.bind_status_icons(icons)

    @classmethod
    def autostart_all(cls, ctx) -> None:
        for svc in cls._instances:
            if svc.should_autostart(ctx):
                svc.autostart(ctx)

def flint_background_service(cls):
    """Marks the class for auto-registration on instantiation."""
    cls._flint_background_service = True
    return cls
```

Registration happens in `BackgroundServiceRuntime.__init__`: if the class has `_flint_background_service = True`, it calls `ServiceRegistry.register(self)`. This ensures the singleton instance (not the class) is registered at the moment it is constructed.

### `flint/core/background_service.py` (modified)

Add two abstract methods:

```python
@abstractmethod
def should_autostart(self, ctx) -> bool: ...

@abstractmethod
def autostart(self, ctx) -> None: ...
```

`__init__` calls `ServiceRegistry.register(self)` when `_flint_background_service` is set.

### `flint/web/runtime.py` (modified)

- Add `@flint_background_service` decorator to `WebServerRuntime`
- Implement `should_autostart`: reads `storage_get("web_server", "autostart") == "1"` (with `WEB_AUTO` env override)
- Implement `autostart`: calls `web/autostart.start(registry, screen_cast, remote_input, hal=ctx.hal)` — needs `registry`, `screen_cast`, `remote_input` from ctx

### `flint/ble/findmy_runtime.py` (modified)

- Add `@flint_background_service` decorator to `FindMyRuntime`
- Implement `should_autostart`: reads `storage_get("findmy_beacon", "beacon_active") == "1"`
- Implement `autostart`: calls `findmy_autostart.start(ctx.hal)`

### `flint/main.py` (modified)

Remove:
- `RUNTIME.bind_status_icons(ctx.status_icons)`
- `FINDMY_RUNTIME.bind_status_icons(ctx.status_icons)`
- web autostart `if` block (4 lines)
- FindMy autostart `if` block (4 lines)

Add:
```python
from flint.core.service_registry import ServiceRegistry
ServiceRegistry.bind_status_icons(ctx.status_icons)
ServiceRegistry.autostart_all(ctx)
```

## Context object

`autostart(ctx)` receives `FlintContext`. Web server autostart also needs `registry`, `screen_cast`, and `remote_input` — these are already attributes of `FlintContext` or passed alongside it in `main.py`. If they are not on `FlintContext` today, `WebServerRuntime` can store them at bind time via a new `bind_runtime_deps(registry, screen_cast, remote_input)` call in `main.py`, keeping the `autostart(ctx)` signature uniform.

## Error handling

Each service's `autostart` catches its own exceptions (current behaviour preserved). `autostart_all` does not propagate exceptions from individual services — one failing service must not block others.

## Testing

- Unit test `ServiceRegistry.register` / `autostart_all` with a mock service
- Unit test `WebServerRuntime.should_autostart` with mocked `storage_get`
- Unit test `FindMyRuntime.should_autostart` with mocked `storage_get`
- Existing integration tests for both services must continue to pass unchanged

## Out of scope

- Service stop/restart coordination
- Service health monitoring
- Ordering guarantees between services
