# Wi-Fi hub consolidation — design spec

Date: 2026-12-12
Status: approved, ready for implementation plan

## Problem

Two independent problems, found together while debugging the NEXMON screen on
real hardware.

### 1. Radio power and onboard monitor mode are not coordinated

On the previous boot (`journalctl -b -1` on `cpz2`) the user turned the Wi-Fi
radio off from the Wi-Fi Settings tool while nexmon monitor mode was active on
`wlan0`. The kernel then wedged the SDIO bus:

```
13:18:17  nmcli radio wifi off (uid 1000 — flint)
13:18:25  brcmf_proto_bcdc_msg failed w/status -110   (ETIMEDOUT)
13:18:32  brcmf_proto_bcdc_msg failed w/status -110
13:18:40  brcmf_proto_bcdc_msg failed w/status -110
13:19:14  powerfail-suo: SysRq U: emergency remount filesystems readonly
13:21:07  reboot
```

After that, `flint-nexmon-toggle status` (the helper behind
`wifi_nexmon_active()`) blocks past its 10 s timeout — exactly the error seen
in the NEXMON screen.

Root cause: `RealWifiHAL.disable()` (`flint/hal/real/wifi.py`) runs
`nmcli radio wifi off` unconditionally. It never stops nexmon monitor mode and
never returns `wlan0` to NetworkManager management. The onboard monitor is
turned on per capture session by the sniffing tools, but **nothing couples it
to the radio power state**. `disable()` also silently swallows NetworkManager's
"not managed" error, hiding the invalid state.

The inverse gap exists too: `nexmon_swap(True)` assumes the radio is already
on. Starting a sniffer while the radio is off re-creates the invalid state.

### 2. Wi-Fi setup is fragmented across three tools

- `tools/wifi/wifi_manager.py` — `Settings` (radio, networks, a read-only
  Monitor Setup view with source + guide + QR).
- `tools/wifi/monitor_mode.py` — `Monitor Mode` (USB adapter managed/monitor
  switching).
- `tools/wifi/nexmon.py` — `NEXMON` (onboard firmware Activate/Restore,
  reboot-gated).

The user has to know which of the three owns a given piece of state, and the
three screens can disagree (e.g. Settings says "UNAVAILABLE" while Monitor
Mode happily switches an adapter).

## Goals

1. Enforce the invariant **radio OFF ⇒ onboard monitor OFF** in the HAL, not
   in the UI, so every caller gets it.
2. Make `nexmon_swap(True)` establish a valid state (radio on) before turning
   monitor mode on.
3. Consolidate the three setup tools into one `Settings` tool under the `WiFi`
   category with four views: **Status, Networks, Monitor, Firmware**.
4. One owner for the state snapshot; no HAL I/O on the render/init hot path.

## Non-goals

- Changing how capture tools enable/disable monitor mode around their own
  sessions (`tools/wifi/_iface.py` stays the entry point).
- The NEXMON Sniffer (`tools/wifi/nexmon_monitor.py`) — it is a capture tool,
  not setup, and stays separate.
- Hardening the Device Finder's background concurrency (see "Known secondary
  issues").
- Making monitor mode persistent on the onboard chip. It remains per-session
  (ADR-0033).

## Invariant

```
radio OFF  ⇒  onboard nexmon monitor OFF
```

Enforced by `RealWifiHAL.disable()` / `nexmon_swap()`. `MockWifiHAL` mirrors it
so tests see the same behavior.

## Scope

Files:

- `tools/wifi/wifi_manager.py` — the single `@flint_tool`
  (`id="wifi_manager"`, `name="Settings"`, `category="WiFi"`). Owns Status,
  Networks and Monitor, and routes input for Firmware.
- `tools/wifi/_monitor_view.py` — Monitor view (source selector, adapter list
  and mode switching, firmware status line).
- `tools/wifi/_firmware_view.py` — port of the `nexmon.py` state machine
  (gate / activate_warn / activating / activate_done / pending_reboot / ready /
  restore_warn / restoring / restore_done / error).
- Remove `tools/wifi/monitor_mode.py` and `tools/wifi/nexmon.py` (their IDs
  disappear from the registry; no alias).

Keep `tools/wifi/nexmon_monitor.py`.

## Architecture

```
tools/wifi/wifi_manager.py     @flint_tool Settings — owns HubState + probe + routing
tools/wifi/_monitor_view.py    MonitorView  (source, adapters, firmware status)
tools/wifi/_firmware_view.py   FirmwareView (firmware lifecycle state machine)
```

`WifiManagerTool` keeps the `NavigationMixin` stack (`status` is the root;
`networks`, `monitor`, `firmware` are pushed on top). `BACK`/`ESC` pops back to
Status. The Monitor and Firmware views are plain controller objects composed
into the tool; they never import `flint.shell.*` and never draw raw PIL.

## Key model (ADR-0022, strict)

TAB is reserved by the design system for field focus (and the virtual
keyboard's Shift). It is **not** used for view navigation here; only the
password editor consumes TAB. Slots are `KEY1`–`KEY4` = physical `4`–`7`;
`8` stays free (slots are contiguous, ADR-0022). Labels are ≤6 characters.

| View | OK | Slots (4–7) | Arrows | ESC |
|---|---|---|---|---|
| Status | Toggle radio | 4 Radio · 5 Nets · 6 Setup · 7 Firm | — | Exit |
| Networks | Connect / disconnect | 4 Join · 5 Scan | ▲▼ list, ◀ back | Back |
| Monitor | Toggle selected adapter mode | 4 Source · 5 Detect · 6 Firm | ▲▼ select, ◀▶ toggle mode | Back |
| Firmware | Activate | 4 Reset (restore) | — | Back |

Every screen stays operable with `OK` + `ESC` + arrows for its primary action;
slots are the documented, visible path to the other views and secondary
actions. Each screen draws **one** footer (action bar when it binds a slot,
text hints otherwise) — never both.

## State model

`WifiManagerTool` holds a single immutable snapshot:

```python
@dataclass(frozen=True)
class HubState:
    status: dict            # wifi_status()
    monitor_source: str     # PrefsStore.monitor_source: "dongle" | "onboard"
    fw_active: bool         # wifi_nexmon_fw_active()
    pending_reboot: bool    # wifi_nexmon_activation_pending_reboot()
    monitor_on: bool        # wifi_nexmon_active(), guarded (see below)
    monitor_iface: str | None
    interfaces: list[dict]  # wifi_interfaces() for the adapter list
    error: str | None
```

A single background worker builds the snapshot and swaps it atomically under a
lock:

```python
state = probe(ctx)          # all shell-outs happen here
with self._lock:
    self._state = state
```

- `render()` reads the snapshot once; it performs no HAL calls and no
  `PrefsStore.load()` (today `_render_monitor` reads prefs and lazily builds
  the QR in `render()`; both move out).
- `monitor_on` is only probed when `fw_active and status["enabled"]`. This is
  precisely the pair that wedges the bus when read the wrong way, so the guard
  is part of the state model, not a view detail.
- `init()` starts the worker and returns; it never blocks.
- Every mutating action (radio, source toggle, adapter mode, detect, firmware
  activate/restore) re-runs the probe.
- The probe is also the only place that calls `wifi_status()` /
  `wifi_monitor_iface()` / `wifi_interfaces()` / `wifi_nexmon_active()` —
  all of them shell out.

## Views

### Status

Unchanged layout (MANAGED / MONITOR / RADIO blocks, connection + IP + channel +
RSSI), plus the fourth slot. `OK` and slot 4 both toggle the radio through
`ctx.hal.wifi_disable()` / `wifi_enable()`. A failed `disable()` now surfaces
the HAL error instead of pretending success; the snapshot is re-probed.

### Networks

Unchanged: AP table, scan, connect/disconnect, password editor. If radio is
off, it shows "RADIO IS OFF" and only the back hint, as today.

### Monitor

Replaces the read-only Monitor Setup view and the `Monitor Mode` tool.

- Top: source (USB Dongle / Onboard nexmon) with an active/not-active badge.
- Adapter list (always shown when `wifi_interfaces()` returns rows): a simple
  two-line list (`wlan1 USB`, `managed|monitor`) rendered by the tool, not
  `ListMenuScreen` (that widget owns the whole screen and footer, and cannot
  be embedded under the source block).
  - ▲▼ selects, `OK`/◀▶ switches managed↔monitor via
    `wifi_monitor_mode()` / `wifi_disable_monitor_mode()`.
  - One switch operation at a time; a busy row shows "Switching…".
- Firmware line: for the onboard source, `FW: active | reboot pending | not
  active — see Firm`. For the dongle source, the selected adapter and mode.
- The long guide and the QR code move to `help_text` (URL as text). This is a
  deliberate trade-off: the Monitor view is now interactive and needs the
  vertical space. If the QR is still wanted on-device, it can be generated
  once in `init()` and shown only in the empty-dongle state — explicitly out
  of scope for the first implementation.

### Firmware

Direct port of `tools/wifi/nexmon.py`, including `StepTracker` and the warning
copy. Differences:

- It consumes `fw_active` / `pending_reboot` / `monitor_on` from `HubState`
  instead of probing `wifi_nexmon_active()` itself.
- `BACK` pops to Status (via `NavigationMixin`) instead of returning `"BACK"`
  to exit the whole tool, except where the existing flow intentionally exits.
- Activate/Restore keep the reboot-gated flow and the "Recommended: keep eth0
  connected" warnings.
- `wifi_nexmon_activate_firmware()` / `wifi_nexmon_restore_firmware()` do not
  touch the live image until reboot, so they are allowed while monitor is on.
  The view still shows monitor state; it never toggles it.

## HAL changes

### `RealWifiHAL.disable()`

```python
def disable(self) -> None:
    if self.nexmon_fw_active():                 # filesystem hash, no SDIO I/O
        try:
            monitor_on = self.nexmon_active()   # helper call — may time out
        except FlintHWUnavailableError as e:
            raise FlintHWUnavailableError(
                f"cannot turn Wi-Fi radio off: {e}"
            )
        if monitor_on:
            try:
                self.nexmon_swap(False)
            except FlintHWUnavailableError as e:
                raise FlintHWUnavailableError(
                    f"cannot turn Wi-Fi radio off: {e}"
                )
        code, out = self._exec(["nmcli", "device", "set", "wlan0", "managed", "yes"])
        if code != 0:
            raise FlintHWUnavailableError(f"nmcli manage wlan0 failed: {out.strip()}")
    code, out = self._exec(["nmcli", "radio", "wifi", "off"])
    if code != 0:
        raise FlintHWUnavailableError(f"nmcli radio wifi off failed: {out.strip()}")
```

Behavior change: the old code swallowed `"failed to set"` / `"not managed"`.
That was the silent path into the wedge; it is removed. If the monitor state
cannot be read or stopped, the radio stays on and the user sees an error.

### `RealWifiHAL.nexmon_swap(True)`

Keep the existing firmware guard first (cheap, and stock firmware must never
trigger radio changes), then establish the radio:

1. `nmcli radio wifi on` — hard failure on non-zero.
2. `nmcli device set wlan0 managed no` — best-effort, unchanged (issue #176).
3. `flint-nexmon-toggle on` — hard failure.

`nexmon_swap(False)` is unchanged (managed no + toggle off); the radio is not
turned off there. `disable()` is the only path that powers the radio down, and
it is now safe.

### Mock parity

`MockWifiHAL`:

- `disable()` sets `_nexmon_monitor_active = False` before `_enabled = False`.
- `nexmon_swap(True)` sets `_enabled = True` after the firmware guard.
- `restore_firmware()` already clears monitor state.

No other mock behavior changes.

## Migration and compatibility

- Tool IDs `monitor_mode` and `nexmon` are removed from the registry. They are
  not referenced by prefs, CLI, or the web server (checked: only declarations,
  tests, docs, and the `NEXMON` gate copy mention them).
- The hub keeps `id="wifi_manager"` and `name="Settings"`; the category `WiFi`
  already provides the context ("WiFi › Settings").
- `flint/ui/nexmon_unavailable.py` and `flint/ui/monitor_source_gate.py` user
  copy changes `Wi-Fi > Nexmon` to `Wi-Fi > Settings > Firmware`.
- `tools/scripts/capture_screenshots.py` navigation (`_TO_WIFI_SETTINGS`) is
  updated for the new slot layout.
- `help_text` for the hub is rewritten to describe all four views.

## Test plan

HAL:

- `tests/test_hal_real_wifi_nexmon.py`: update `nexmon_swap(True)` call-list to
  include `["nmcli", "radio", "wifi", "on"]` first; add:
  - swap-on turns the radio on;
  - swap-on refuses on stock firmware / pending reboot without touching nmcli;
  - `disable()` stops monitor + re-manages wlan0 before radio off;
  - `disable()` hard-fails (radio stays on) when `nexmon_active()` times out;
  - `disable()` with no monitor active still re-manages wlan0.
- `tests/test_hal_real_wifi.py`: radio off no longer swallows "not managed".
- Mock behavior tests (new or existing): disable stops monitor; swap-on sets
  radio on.

Tool:

- `tests/test_wifi_manager.py`, `tests/test_wifi_manager_monitor_source.py`,
  `tests/test_wifi_manager_monitor_view.py`: adapt to `HubState`, the new slots
  and the Monitor/Firmware views.
- `tests/test_monitor_mode_tool.py`: rewrite against `_monitor_view` (adapter
  list, mode switch, detect).
- `tests/test_nexmon.py`: rewrite against `_firmware_view` / the hub.
- `tests/test_nexmon_monitor.py`: must keep passing unchanged (consumer path).
- `tests/test_action_bar_labels.py`: picks up new literals; all must be ≤6
  chars.
- `tests/test_registry.py`: assert `wifi_manager` exists and `nexmon` /
  `monitor_mode` do not.

## Docs and ADRs

- New ADR-0035: "Wi-Fi Settings hub — merge Settings, Monitor Mode and NEXMON
  firmware into one tool." Records the four-view layout and the key model.
- New ADR-0036: "Radio power and onboard monitor mode are mutually exclusive;
  the HAL enforces the coupling." Records the incident and the hard-failure
  policy.
- Amend ADR-0033's "two isolated tools" note: firmware management is still a
  separate view with its own risk surface; it is no longer a separate tool.
- Update `docs/` references to the removed tools if any remain.

## Rollout

1. **HAL coordination** + tests. This alone fixes the `-110` incident and is
   shippable independently.
2. **Hub consolidation** + tests + docs/ADRs.
3. **Known secondary issues** (separate change/issue): serialize `nexutil`
   access between the channel-hop loop and Device Finder's `rssi-mac` polling;
   kill the helper's process group on timeout so an orphaned `nexutil` cannot
   hold the SDIO bus; reduce Device Finder's `nmcli ... managed no` churn.

## Risks and open questions

- Removing two tool IDs is a user-visible menu change. It is intentional; no
  compatibility alias is kept.
- The Monitor view drops the inline QR/guide. If on-device review shows the
  empty-dongle state needs it, generate it once in `init()` and show it only
  when there are no adapters.
- `nmcli radio wifi on` in `nexmon_swap(True)` is a behavior change: a sniffer
  started while the radio is off will turn the radio on. This is the chosen
  policy (a valid monitor session requires the radio).
- Whether `nmcli radio wifi off` after `managed yes` reliably avoids the
  firmware-level wedge is confirmed by the journal root cause but must be
  re-verified on hardware with a real capture session before shipping.
- `nmcli radio wifi off` is global, not scoped to `wlan0`. The old code
  swallowed `"not managed"` partly because a device can be unmanaged; after
  re-managing `wlan0`, a failure caused only by an unmanaged USB dongle must
  not block the onboard radio-off. Verify on hardware and, if needed, treat
  "not managed" as a soft failure **after** confirming `wlan0` is managed —
  never before the monitor is stopped.

## Affected tools (PR checklist)

Directly changed: the `Settings` hub (`wifi_manager.py`); `monitor_mode.py`
and `nexmon.py` are removed; the Sniffer (`nexmon_monitor.py`) is kept but
shares `nexmon_swap()`.

Indirectly affected via the HAL coupling: every onboarding monitor consumer
that calls `_iface.enter_monitor_mode()` / `exit_monitor_mode()` /
`nexmon_swap()` — `probe_scan`, `packet_monitor`, `pwnagotchi`, `mac_tracker`,
`evil_twin_detect`, `device_finder`, `station_scan`, `nexmon_monitor` — plus
anything that calls `wifi_disable()` (only the hub today).
