# WiFi Manager UI Refresh — Design Spec

**Date:** 2026-06-25  
**Status:** Approved

---

## Overview

The current `WifiManagerTool` Status View wastes ~40px of vertical space and forces the user to navigate to a separate Monitor View just to see monitor mode state. This spec covers a focused UI refresh: a denser Status View with three named sections, and a slimmed-down Monitor View that drops duplicated state.

No new features. No architectural changes beyond extending `wifi_status()`.

---

## Status View — `_render_status`

Three vertical sections separated by single-pixel dividers. Each section opens with a short accent-colored label.

### MANAGED

Shows the managed-mode Wi-Fi connection state.

| State | Rendered content |
|---|---|
| Radio OFF | `RADIO OFF` in ERROR color |
| Radio ON, not connected | `NOT CONNECTED` in muted |
| Radio ON, connected | `● SSID` in SUCCESS + IP in muted, same line |

### MONITOR

Shows monitor interface availability and nexmon status.

| State | Rendered content |
|---|---|
| iface available | `wlan1mon  USB Dongle` (iface in fg, source in muted) + `nexmon: active` in SUCCESS or `nexmon: inactive` in muted on the next line |
| No iface | `UNAVAILABLE` in ERROR |
| Toggling | `TOGGLING...` in WARNING (only visible when entering Monitor View — not duplicated here) |

### RADIO

Shows radio on/off plus channel, band, and RSSI when a connection is active.

| State | Rendered content |
|---|---|
| OFF | `OFF` in ERROR |
| ON, not connected | `ON` in SUCCESS |
| ON, connected | `ON · ch36 · 5GHz · -48dBm` in SUCCESS (channel/RSSI from extended `wifi_status()`) |

Band is derived from channel: channels 1–14 → 2.4 GHz, 36+ → 5 GHz.

### Key hints

```
[OK] Radio  [▶] Networks  [TAB] Monitor  [BACK] Back
```

---

## Monitor View — `_render_monitor`

The top status block (SOURCE / IFACE rows) is removed — that state is now in Status View. The view becomes: a compact nexmon toggle header, a divider, and the scrollable installation guide.

### Nexmon header block

```
NEXMON   [ inactive ]   [OK] toggle
         not installed — read guide below
```

- Label in accent color
- Badge: SUCCESS if active, muted if inactive, ERROR if toggle errored
- `[OK] toggle` hint inline, rendered in muted (dimmed appearance when nexmon not installed)
- Secondary line below badge: installation status or last error (truncated to 48 chars)
- When toggling: badge shows `TOGGLING...` in WARNING

### Guide section

Unchanged from current implementation: divider line, then `_MONITOR_GUIDE_LINES` scrolled by `_monitor_scroll`, headings in accent, body in muted, 6 visible lines, 11px line height.

### Key hints

```
[▲▼] Scroll  [BACK] Back
```

If nexmon is installed, prepend `[OK] Toggle`.

---

## HAL — `wifi_status()` extension

Extend the return dict with two optional fields:

```python
{
    "enabled": bool,
    "connected_ssid": str | None,
    "ip": str | None,
    "channel": int | None,   # added
    "rssi": int | None,      # added
}
```

Both fields are `None` when not connected or when the value cannot be determined.

### Mock (`flint/hal/mock/wifi.py`)

When `_connected_ssid` is set, look up the AP in `_MOCK_APS` and return its `channel` and `rssi`. When not connected, both are `None`.

### Real (`flint/hal/real/wifi.py`)

Parse `iw dev wlan0 link` output:
- `freq: 5180` → channel (use standard channel/freq mapping) and band
- `signal: -48 dBm` → rssi as int

Return `None` for both if the command fails or returns "Not connected".

### Backward compatibility

Existing consumers of `wifi_status()` that ignore unknown dict keys are unaffected. No consumer currently reads `channel` or `rssi` from this dict.

---

## Edge states summary

| Condition | MANAGED | MONITOR | RADIO |
|---|---|---|---|
| Radio OFF | `RADIO OFF` ERROR | normal | `OFF` ERROR |
| ON, disconnected | `NOT CONNECTED` muted | normal | `ON` SUCCESS |
| ON, connected | `● SSID  IP` | normal | `ON · ch · GHz · dBm` |
| No monitor iface | — | `UNAVAILABLE` ERROR | — |
| Nexmon toggling | — | `TOGGLING...` WARNING | — |
| Toggle error | — | error message line | — |

---

## Out of scope

- Monitor View "console de ataque" with tool shortcuts (deferred)
- Channel hopping display
- AP-level stats (TX rate, noise floor)
- Any change to Networks View or key routing

---

## Files affected

| File | Change |
|---|---|
| `tools/wifi/wifi_manager.py` | Refactor `_render_status`, slim `_render_monitor` |
| `flint/hal/base.py` | Extend `wifi_status()` docstring with new fields |
| `flint/hal/mock/wifi.py` | Return `channel`/`rssi` in `wifi_status()` mock |
| `flint/hal/real/wifi.py` | Parse `iw dev wlan0 link` for channel/rssi |
| `tests/test_wifi_manager.py` | Update status render tests; add section assertions |
