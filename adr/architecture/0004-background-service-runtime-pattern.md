# ADR 0004: Background Service Runtime Pattern

**Status:** Accepted  
**Date:** 2026-06-13  
**Category:** Architecture

---

## Context

Several flint tools operate hardware that should remain active after the user navigates away from the tool screen. The first example was `web_server` (HTTP + WebSocket server), and the second is `evil_portal` (rogue AP + DHCP/DNS + HTTP credential capture).

Before this pattern was established, tools were the sole owners of their runtime state. This meant:

- `deinit()` stopped all associated hardware whenever the user pressed BACK.
- Re-entering the tool restarted from scratch.
- There was no way to indicate "something is running in the background" in the shell status bar.

This created a poor UX for services that are intentionally long-lived.

---

## Decision

Introduce a **Background Service Runtime** abstraction:

### 1. `BackgroundServiceRuntime` base class (`flint/core/background_service.py`)

Abstract base for process-wide service singletons. Owns status-bar icon management (`_add_icon` / `_remove_icon`). Subclasses declare `_ICON`, implement `should_autostart` and `autostart`.

### 2. `@flint_background_service` decorator (`flint/core/service_registry.py`)

Registers a subclass in `ServiceRegistry` at class definition time. `ServiceRegistry` iterates all registered services at shell startup to call `autostart` on those that return `True` from `should_autostart`.

### 3. Module-level singleton

Each background service exposes one module-level singleton (e.g. `EVIL_PORTAL_RUNTIME = EvilPortalRuntime()`). Tools and the registry hold a reference to the same object.

### 4. Tool becomes a thin UI shell

The tool file (`tools/<cat>/<id>.py`) handles only rendering and key dispatch. It holds no runtime state beyond UI state (scroll offset, selected screen index). Its `deinit()` is a no-op. `init()` reads the singleton's `running` flag and navigates to the appropriate starting view.

### 5. Navigation on re-entry

```
Portal running  → init() → _nav_init("STATUS")   (user sees live status)
Portal stopped  → init() → _nav_init("CONFIG")   (user sees config)

STATUS + BACK → _nav_pop()             (exit screen, portal keeps running)
STATUS + OK   → runtime.stop() + _nav_pop()   (stop then exit)
```

### 6. Status bar icon

The runtime calls `_add_icon()` when the service starts and `_remove_icon()` when it stops. Icons appear in the shell status bar via the shared `status_icons` list, bound at `init()` time by `runtime.bind_status_icons(ctx.status_icons)`.

---

## Consequences

**Benefits:**

- Services survive screen navigation — no accidental teardown on BACK.
- Status bar icon gives system-wide visibility when a service is active.
- Tool files are shorter and simpler; no business logic duplication.
- `autostart` hook enables services to start at boot without user interaction.
- HAL access in worker threads remains safe because the runtime, not the tool, holds the context reference during background operation.

**Trade-offs:**

- Process-wide singletons: if the module is imported, the singleton is created. Tests must reset the singleton between test cases (use an autouse fixture that resets all `_*` fields before and after each test).
- `bind_status_icons` must be called every time the tool's `init()` runs, because the status icon list reference may change between sessions.
- The runtime's `start()` must guard against double-start (check `self._running` early and return if already running).
- `stop()` must be idempotent — safe to call even when not running.

---

## Reference Implementations

| Service | Runtime file | Tool file |
|---------|-------------|-----------|
| Web Server | `flint/web/runtime.py` (`WebServerRuntime`) | `tools/system/web_server_tool.py` |
| Evil Portal | `flint/wifi/evil_portal_runtime.py` (`EvilPortalRuntime`) | `tools/wifi/evil_portal.py` |

---

## Pattern Checklist (for future services)

- [ ] Create `<module>/runtime.py` with a class inheriting `BackgroundServiceRuntime`
- [ ] Decorate the class with `@flint_background_service`
- [ ] Define `_ICON` (single Unicode glyph shown in status bar)
- [ ] Implement `start(...)`, `stop(ctx)`, `should_autostart(ctx)`, `autostart(ctx)`
- [ ] Call `_add_icon()` in `start()`, `_remove_icon()` in `stop()` and `finally` blocks
- [ ] Create module-level singleton: `RUNTIME = MyRuntime()`
- [ ] Tool `init()`: call `runtime.bind_status_icons(ctx.status_icons)` then branch on `runtime.running`
- [ ] Tool `deinit()`: no-op
- [ ] Tests: autouse fixture resets all `_*` fields on the singleton before/after each test
