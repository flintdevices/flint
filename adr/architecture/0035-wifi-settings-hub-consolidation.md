# ADR-0035

Title: Consolidate Wi-Fi Settings, Monitor Mode, and Nexmon into one hub
Status: Accepted
Category: Architecture
Tags: [wifi, ui, navigation, monitor-mode, nexmon, tool-registry]
Keywords: settings hub, wifi_manager, monitor mode, nexmon, action slots, ADR-0022
Summary: `wifi_manager` ("Settings") becomes the single Wi-Fi hub with four
views — Status, Networks, Monitor, Firmware. The standalone `monitor_mode`
and `nexmon` tools are absorbed and removed; `nexmon_monitor` stays a
separate consumer. Navigation follows ADR-0022 strictly: arrows stay inside a
view, slots 4–7 switch views, TAB only moves focus, ESC goes back.
Related: ADR-0022 (number-row slots and positional footer), ADR-0033
(nexmon firmware), ADR-0036 (radio/monitor invariant)
Date: 2026-12-12

---

## Context

By the end of 2026-12 flint had three Wi-Fi entries that all described the
same physical setup from different angles:

- `tools/wifi/wifi_manager.py` — "Settings": radio on/off, network list and
  connection, plus a read-only "Monitor Setup" screen (source toggle + QR
  guide).
- `tools/wifi/monitor_mode.py` — "Monitor Mode": listed adapters, toggled
  monitor/managed, picked the dongle-vs-onboard source.
- `tools/wifi/nexmon.py` — "Nexmon": activated/restored the onboard nexmon
  firmware and told the user to reboot.

The split produced three independent probes of the same HAL state, three
places that had to agree on what "monitor source" meant, and a navigation
problem: from Settings the user had to leave the tool to reach Monitor Mode
or Nexmon, then come back. Monitor mode itself is one concept with two
sources (USB dongle or onboard nexmon), not two tools.

## Decision

**One hub, four views.** `WifiManagerTool` keeps its id (`wifi_manager`),
name (`Settings`), and category (`WiFi`). Its view stack is:

| View | Owns |
|---|---|
| Status | Radio on/off, connected network, monitor summary |
| Networks | Scan, join, disconnect (unchanged logic) |
| Monitor | Source (dongle/onboard), adapter list, monitor/managed toggle |
| Firmware | Nexmon Activate / Restore (reboot-gated) |

**Absorb and remove.** `tools/wifi/monitor_mode.py` and
`tools/wifi/nexmon.py` are deleted. Their ids (`monitor_mode`, `nexmon`) are
not kept as aliases — there is no compatibility shim for tool ids.

**`nexmon_monitor` stays separate.** It is a capture-session consumer, not a
settings screen; it continues to gate on `NexmonGate` and toggle nexmon
monitor mode around its own run.

**Navigation is ADR-0022, not a second model.** The hub existed with a
`RIGHT`-to-Networks gesture and scrollable monitor text. Both are removed:

- arrows (`UP`/`DOWN`/`LEFT`/`RIGHT`) move inside the current view only;
- the number-row slots switch views from Status and expose the current
  view's actions;
- `TAB` only moves focus between fields; it never navigates;
- `ESC` (`BACK`) always goes back, and exits from Status.

Slot labels (max 6 characters, ADR-0022):

| View | Slots |
|---|---|
| Status | `Radio`, `Nets`, `Setup`, `Firm` |
| Networks | `Join`, `Scan` |
| Monitor | `Source`, `Detect`, `Firm` |
| Firmware | `Reset` |

**One probe, one snapshot.** A single background `_probe_all()` reads
`wifi_status`, the monitor source preference, nexmon firmware state, monitor
state, and `wifi_interfaces()` under `_monitor_lock`. Each view receives the
same dict snapshot (`source_pref`, `fw_active`, `pending_reboot`,
`monitor_on`, `interfaces`, `error`, slot geometry). Views never call
`wifi_nexmon_active()` themselves.

**Code layout.** No `tools/wifi/hub/` subpackage. The hub stays in
`tools/wifi/wifi_manager.py` with private sibling modules:

- `tools/wifi/_monitor_view.py` — `MonitorView`
- `tools/wifi/_firmware_view.py` — `FirmwareView`

The leading underscore matches the existing `tools/wifi/_iface.py` helper
convention and keeps the modules out of tool discovery.

## Consequences

- The Wi-Fi category shows one "Settings" entry plus the sniffing tools.
  Users no longer bounce between three settings screens to enable a source
  and then start a capture.
- Every view shares the hub's probe and error surface; a HAL error is shown
  once, not three slightly different ways.
- Removing the old ids is a breaking change for anything that navigated by
  id. This is intentional: tool ids are UI wiring, not a stable API.
- `tests/test_wifi_hub.py` guards the consolidation (registry shape, slot
  mapping, monitor toggle, firmware gate, radio-off-stops-monitor).
- The Monitor view drops the inline QR/install guide; that prose moves to
  `help_text` so the adapter list and the source badge stay visible. This is
  a deliberate trade-off, not an oversight.
- `make lint` keeps the action-bar label budget (48 px) enforced.
