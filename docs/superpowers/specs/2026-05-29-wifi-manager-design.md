# WiFi Manager Tool — Design Spec

**Date:** 2026-05-29  
**Status:** Approved

---

## Overview

A single tool `wifi_manager` under `tools/wifi/` that consolidates radio toggle and network management into one screen. Two navigable views: **STATUS** and **NETWORKS**.

---

## HAL Changes

### New methods on `FlintHAL` (`flint/hal/base.py`)

```python
@abstractmethod
def wifi_enable(self) -> None: ...

@abstractmethod
def wifi_disable(self) -> None: ...

@abstractmethod
def wifi_status(self) -> dict:
    """Returns {"enabled": bool, "connected_ssid": str | None, "ip": str | None}"""
    ...
```

### Real implementation (`flint/hal/real/wifi.py`)

| Method | Command |
|---|---|
| `wifi_enable` | `nmcli radio wifi on` |
| `wifi_disable` | `nmcli radio wifi off` |
| `wifi_status` | `nmcli -t -f WIFI radio` + `nmcli -t -f NAME,IP4.ADDRESS connection show --active` |

### Mock implementation (`flint/hal/mock/wifi.py`)

Internal state: `_enabled: bool = True`, `_connected_ssid: str | None = None`.

- `enable()` → `_enabled = True`
- `disable()` → `_enabled = False`, `_connected_ssid = None`
- `status()` → returns dict from internal state; `ip` is a fake `"192.168.1.42"` when connected
- `connect(ssid, password)` → `_connected_ssid = ssid` (ignores password in mock)
- `disconnect()` → `_connected_ssid = None`

Also add `wifi_enable`, `wifi_disable`, `wifi_status` delegation in `flint/hal/factory.py`.

---

## Tool

**File:** `tools/wifi/wifi_manager.py`  
**Class:** `WifiManagerTool` decorated with `@flint_tool`

```python
id       = "wifi_manager"
name     = "WiFi Manager"
category = "WiFi"
icon     = ""  # fa-wifi
```

### Internal state

```python
_view: Literal["status", "networks"]  # default "status"
_status: dict           # {"enabled": bool, "connected_ssid": str|None, "ip": str|None}
_aps: list[dict]        # last scan results
_scanning: bool
_connecting: bool
_error: str | None
_cursor: int            # selected index in NETWORKS list
_editor: StringEditor | None   # active when entering password
_modal: Modal | None           # active when confirming disconnect
_pending_ap: dict | None       # ap awaiting password confirmation
```

---

## Views

### STATUS view (default)

```
┌─────────────────────────────────────┐
│ WiFi Manager                        │
├─────────────────────────────────────┤
│ RADIO    [  ON  ]                   │
│                                     │
│ CONNECTED TO                        │
│ FlintLab                            │
│ 192.168.1.42                        │
│                                     │
│ (or: NOT CONNECTED)                 │
├─────────────────────────────────────┤
│ [OK] Toggle  [K1] Networks  [BACK]  │
└─────────────────────────────────────┘
```

- OK → toggles radio (calls `wifi_enable` or `wifi_disable` in thread)
- KEY1 → switches to NETWORKS view
- After disabling radio: `_aps = []`, view stays on STATUS

### NETWORKS view

```
┌─────────────────────────────────────┐
│ WiFi Manager                        │
├─────────────────────────────────────┤
│ ▶ FlintLab          -45dBm [CONN]   │
│   GuestNetwork      -62dBm WPA2     │
│   NETGEAR-5G        -71dBm WPA3     │
│   xfinitywifi       -80dBm OPEN     │
│   TP-Link_2EF0      -55dBm WPA2     │
├─────────────────────────────────────┤
│ [OK] Connect  [K1] Status  [K2] Scan│
└─────────────────────────────────────┘
```

- Connected network pinned to top, highlighted in SUCCESS color with `[CONN]` badge
- UP/DOWN → move `_cursor`
- OK on OPEN network → connect directly (thread)
- OK on secured network → open `StringEditor` inline for password entry
- OK on `[CONN]` network → open `Modal("Disconnect?", ssid)` YES/NO
- KEY1 → switch to STATUS view
- KEY2 → new scan (thread), shows "SCANNING..." in place of list
- If radio is OFF: show "RADIO IS OFF" message, no list rendered

---

## Connection flow

```
OK on OPEN network
  → _connecting = True
  → thread: hal.wifi_connect(ssid, "")
  → success: hal.wifi_status() → update _status
  → error: _error = str(e)
  → _connecting = False

OK on secured network
  → _editor = StringEditor(label="Password")
    Note: StringEditor does not support masked input; password is shown in plaintext on screen.
  → user types password, confirms with OK
  → same flow as OPEN with captured password

OK on [CONN] network
  → _modal = Modal("Disconnect?", ssid)
  → YES: thread: hal.wifi_disconnect() → hal.wifi_status() → update _status
  → NO: close modal

Radio toggle (STATUS view, OK)
  → if enabled: thread: hal.wifi_disable()
  → if disabled: thread: hal.wifi_enable()
  → after: hal.wifi_status() → update _status
```

All blocking operations run in `daemon=True` threads. `render()` never blocks.

---

## Error handling

- Any exception from connect/disconnect/toggle/scan → `_error = str(e)`, rendered in ERROR color below content
- `_error` is cleared on next OK, KEY2 (scan), or toggle action
- Radio OFF + NETWORKS view → "RADIO IS OFF" message, no crash

---

## Tests (`tests/tools/wifi/test_wifi_manager.py`)

| Test | Verifies |
|---|---|
| `test_init_fetches_status` | `init()` calls `wifi_status()` and populates `_status` |
| `test_toggle_disables_radio` | OK on STATUS when ON → calls `wifi_disable()` |
| `test_toggle_enables_radio` | OK on STATUS when OFF → calls `wifi_enable()` |
| `test_navigate_to_networks` | KEY1 in STATUS → `_view == "networks"` |
| `test_connect_open_network` | OK on OPEN AP → calls `wifi_connect(ssid, "")` |
| `test_connect_secured_opens_editor` | OK on WPA2 AP → `_editor is not None` |
| `test_disconnect_opens_modal` | OK on connected AP → `_modal is not None` |
| `test_networks_view_radio_off` | NETWORKS with radio OFF → no crash, correct message |
| `test_error_displayed_on_connect_fail` | exception on connect → `_error` populated |
| `test_deinit_is_idempotent` | `deinit()` called twice → no exception |
| `test_render_status_view` | `render()` on STATUS → no exception |
| `test_render_networks_view` | `render()` on NETWORKS → no exception |

All tests use `MockWifiHAL` and a 320×170 PIL `Image`. No hardware required.

---

## Files changed

| File | Change |
|---|---|
| `flint/hal/base.py` | Add `wifi_enable`, `wifi_disable`, `wifi_status` abstract methods |
| `flint/hal/real/wifi.py` | Implement the three new methods |
| `flint/hal/mock/wifi.py` | Implement with internal state simulation |
| `flint/hal/factory.py` | Delegate the three new methods |
| `tools/wifi/wifi_manager.py` | New tool (main deliverable) |
| `tests/tools/wifi/test_wifi_manager.py` | New test file |
