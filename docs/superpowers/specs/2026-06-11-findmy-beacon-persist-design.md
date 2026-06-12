# FindMy Beacon — Persistent State & Background Runtime

**Date:** 2026-06-11
**Status:** Approved

## Problem

The FindMy Beacon tool stops advertising when the user exits the screen (`deinit()` calls `bt_findmy_stop()`). Config (tag type, interval, TX power) and active state reset on every open. Neither survives a session exit.

## Goals

1. Beacon keeps advertising after screen exit (same pattern as web server).
2. Config and active state persist across sessions via `ctx.hal.storage_get/set`.
3. A status bar icon signals the beacon is active globally, including on autostart at boot.

---

## Architecture

### `flint/core/background_service.py` — new

Base class extracted from `WebServerRuntime`'s icon-management logic:

```python
class BackgroundServiceRuntime:
    _ICON: str  # subclass defines

    def bind_status_icons(self, icons: list) -> None: ...
    def _add_icon(self) -> None: ...    # appends _ICON if not present
    def _remove_icon(self) -> None: ... # removes _ICON, ignores ValueError
```

### `flint/web/runtime.py` — modified

`WebServerRuntime` inherits from `BackgroundServiceRuntime`. Drops its own copy of `_status_icons`, `bind_status_icons`, and inline add/remove calls. No behavior changes.

### `flint/ble/findmy_runtime.py` — new

```python
class FindMyRuntime(BackgroundServiceRuntime):
    _ICON = chr(0xF3C5)  # fa-location-dot

    @property
    def active(self) -> bool: ...

    def mark_active(self) -> None: ...   # sets flag + adds icon
    def mark_stopped(self) -> None: ...  # clears flag + removes icon

FINDMY_RUNTIME = FindMyRuntime()
```

Owns only the active bit. Config stays in the tool screen.

### `flint/ble/findmy_autostart.py` — new

Called from `main.py` at boot when `beacon_active == "1"`. Loads config from storage, generates keypair, calls `bt_findmy_advertise`, calls `FINDMY_RUNTIME.mark_active()`.

### `flint/main.py` — modified

After the existing web server bind/autostart block:

```python
from flint.ble.findmy_runtime import FINDMY_RUNTIME
FINDMY_RUNTIME.bind_status_icons(ctx.status_icons)

try:
    beacon_active = ctx.hal.storage_get(None, "findmy_beacon", "beacon_active") == "1"
except Exception:
    beacon_active = False

if beacon_active:
    from flint.ble.findmy_autostart import start as findmy_start
    findmy_start(ctx.hal)
```

### `tools/ble/findmy_beacon.py` — modified

**`init(ctx)`:**
1. Load persisted config from storage (`tag_type`, `interval_idx`, `tx_power_idx`).
2. Call `FINDMY_RUNTIME.bind_status_icons(ctx.status_icons)`.
3. If `storage_get("beacon_active") == "1"` and `not FINDMY_RUNTIME.active`: start worker thread → `bt_findmy_advertise` → `FINDMY_RUNTIME.mark_active()`.

**`deinit(ctx)`:**
- UI-only reset: clear cursor, error, in-progress state.
- Does **not** call `bt_findmy_stop()`.
- Does **not** clear `FINDMY_RUNTIME.active`.

**`_toggle_beacon()`:**
- Stop branch: `bt_findmy_stop()` → `FINDMY_RUNTIME.mark_stopped()` → `storage_set("beacon_active", "0")`.
- Start branch: `bt_findmy_advertise` succeeds → `FINDMY_RUNTIME.mark_active()` → `storage_set("beacon_active", "1")`.

**Config changes:** `storage_set` the changed key immediately on every field change.

**`render()`:** reads `FINDMY_RUNTIME.active` instead of `self._beacon_active`.

---

## Storage keys

All stored under `tool_id = "findmy_beacon"`:

| Key | Values | Default |
|---|---|---|
| `tag_type` | `"0"` / `"1"` / `"2"` (index into `_TAG_TYPES`) | `"0"` |
| `interval_idx` | `"0"`–`"3"` | `"0"` |
| `tx_power_idx` | `"0"`–`"3"` | `"0"` |
| `beacon_active` | `"0"` / `"1"` | `"0"` |

---

## New files

| File | Purpose |
|---|---|
| `flint/core/background_service.py` | `BackgroundServiceRuntime` base class |
| `flint/ble/__init__.py` | new package |
| `flint/ble/findmy_runtime.py` | `FindMyRuntime` + `FINDMY_RUNTIME` singleton |
| `flint/ble/findmy_autostart.py` | boot-time beacon resume |

## Modified files

| File | Change |
|---|---|
| `flint/web/runtime.py` | inherit from `BackgroundServiceRuntime` |
| `flint/main.py` | bind + autostart `FINDMY_RUNTIME` |
| `tools/ble/findmy_beacon.py` | persist config/state, delegate active to runtime, no-op `deinit` |

---

## Out of scope

- Stopping the beacon from outside the tool screen (no global stop mechanism needed yet).
- Multiple simultaneous FindMy beacons.
- Key rotation on a timer.
