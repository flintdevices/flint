# Evil Portal — Persistent Background Service

**Date:** 2026-06-13
**Status:** Approved

## Goal

Allow the Evil Portal to keep running after the user exits the tool screen, mirroring the pattern established by `web_server`. The AP, DHCP/DNS, and HTTP credential capture remain active in the background; the user can re-enter the screen at any time to monitor or stop.

## Reference Pattern

`flint/web/runtime.py` → `WebServerRuntime(BackgroundServiceRuntime)` is the canonical example. This design follows it exactly.

## Architecture

### New file: `flint/wifi/evil_portal_runtime.py`

`EvilPortalRuntime(BackgroundServiceRuntime)` — process-wide singleton, decorated with `@flint_background_service`.

**State:**
- `running: bool`
- `ssid: str`
- `iface: str`
- `template: str`
- `credentials: list[dict]` — captured credentials, appended thread-safely
- `_http_server: http.server.HTTPServer | None`
- `_lock: threading.Lock` — guards `credentials`
- `_ICON = chr(0xF1EB)` — fa-wifi, shown in status bar while active

**Public methods:**
- `start(ssid, iface, template, allow_internet, ctx)` — moves network setup + HTTP server loop here (extracted from `EvilPortalTool._start_portal`). Sets `running = True`, calls `_add_icon()`.
- `stop(ctx)` — tears down AP, flushes iptables, stops HTTP server, calls `_remove_icon()`, sets `running = False`.
- `add_credential(ip, fields, ctx)` — thread-safe append + HAL storage write.
- `should_autostart(ctx) -> bool` — always `False` (portal never autostarts).
- `autostart(ctx) -> None` — no-op.

**Module-level singleton:**
```python
EVIL_PORTAL_RUNTIME = EvilPortalRuntime()
```

### Changes to `tools/wifi/evil_portal.py`

**`init(ctx)`:**
- Calls `EVIL_PORTAL_RUNTIME.bind_status_icons(ctx.status_icons)`.
- If `EVIL_PORTAL_RUNTIME.running` → `_nav_init("STATUS")` (skip CONFIG).
- Else → `_nav_init("CONFIG")` as today.

**`deinit(ctx)`:**
- No-op. Portal keeps running.

**`_on_key_status`:**
- `BACK` → `self._nav_pop()` only (portal keeps running).
- `OK` → `EVIL_PORTAL_RUNTIME.stop(ctx)` + `self._nav_pop()`.

**`_render_status_main` / `_render_creds_table`:**
- Read `ssid`, `iface`, `credentials` from `EVIL_PORTAL_RUNTIME` instead of `self`.

**Key hints on STATUS screen:**
- Running: `[("◄ ►", "Screens"), ("OK", "Stop"), ("BACK", "Exit")]`
- Stopped: `[("BACK", "Exit")]` (can't happen — STATUS only reachable when running)

**`_start_portal` / `_stop_portal` / `_capture_credential`:**
- Removed from the tool class. Logic lives in `EvilPortalRuntime`.

## Navigation Flow

```
Re-enter while running:  init() → _nav_init("STATUS") → STATUS screen
Re-enter while stopped:  init() → _nav_init("CONFIG") → CONFIG screen (normal flow)

STATUS + OK  → stop portal → _nav_pop() → CONFIG → BACK → exit tool
STATUS + BACK → _nav_pop() → CONFIG → BACK → exit tool (portal still running)
```

## Status Bar

`EvilPortalRuntime._ICON = chr(0xF1EB)` (fa-wifi) appears in the status bar via `ServiceRegistry` while the AP is active. Removed on `stop()`.

## Error Handling

- If `start()` fails mid-way, `stop()` is called in the `finally` block (existing behaviour preserved).
- Error message stored in `EVIL_PORTAL_RUNTIME.error: str | None`, displayed in STATUS screen.

## Testing

- `tests/test_evil_portal_runtime.py` — unit tests for `start`/`stop`/`add_credential` with mock HAL.
- Existing `evil_portal` tool tests updated to mock `EVIL_PORTAL_RUNTIME`.

## Files Changed

| File | Action |
|------|--------|
| `flint/wifi/evil_portal_runtime.py` | Create |
| `tools/wifi/evil_portal.py` | Modify |
| `tests/test_evil_portal_runtime.py` | Create |
