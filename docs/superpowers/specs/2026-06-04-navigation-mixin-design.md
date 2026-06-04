# NavigationMixin Design

**Date:** 2026-06-04
**Status:** Approved

## Problem

`on_key` must return the string `"BACK"` for the shell to navigate out of a tool when the user presses ESC/BACK. Tools with internal view stacks (e.g. list → detail) must only return `"BACK"` when already at the root view; otherwise they navigate back internally. This logic is implemented ad-hoc in every tool and is frequently omitted, causing the ESC key to stop working. 19 tools were fixed manually in a prior session.

## Goal

Centralise the "am I at root?" check in a single reusable mixin so no tool ever has to re-implement it. Adopt the mixin across all applicable tools. Update project skills to enforce the pattern at review time.

---

## Architecture

### New file: `flint/core/nav_mixin.py`

`NavigationMixin` is a small mixin class. A tool optionally inherits from it. It owns a `list[str]` view stack and exposes:

| Member | Signature | Description |
|---|---|---|
| `_nav_init` | `(root: str) -> None` | Reset stack to `[root]`. Call from `init()`. |
| `_nav_push` | `(view: str) -> None` | Enter a sub-view. |
| `_nav_pop` | `() -> str \| None` | Exit current view. Returns `"BACK"` when already at root; `None` otherwise. |
| `current_view` | `-> str` (property) | Name of the currently active view (`_nav_stack[-1]`). |

The `FlintTool` Protocol in `flint/core/tool.py` is **not changed**. The mixin is opt-in and purely an implementation helper.

The view stack is only ever touched from the main thread (`on_key`, `render`). No locking is needed.

### Implementation

```python
class NavigationMixin:
    _nav_stack: list[str]

    def _nav_init(self, root: str) -> None:
        self._nav_stack = [root]

    def _nav_push(self, view: str) -> None:
        self._nav_stack.append(view)

    def _nav_pop(self) -> str | None:
        if len(self._nav_stack) > 1:
            self._nav_stack.pop()
            return None
        return "BACK"

    @property
    def current_view(self) -> str:
        return self._nav_stack[-1]
```

---

## Migration

### Patterns identified across the codebase

| Pattern | Example tools | Action |
|---|---|---|
| `_view: str` (root + detail) | `multissid_tracker`, `probe_scan`, `wifi_manager` | Migrate |
| `_active: str` (linear flow WARN→CONFIG→STATUS) | `beacon_spam`, `wifi_deauth`, `handshake_capture`, `karma`, `wps_attack`, `evil_portal`, `dns_spoof`, `evil_twin` | Migrate |
| `_detail_view: bool` | `station_scan` | Migrate (bool → push/pop) |
| `_view_idx: int` (LEFT/RIGHT carousel, no BACK nesting) | `sysmon`, `anomaly_detector` | **Do not migrate.** No push/pop semantics. BACK already correct. |
| `_state: str/enum` (complex state machine) | `file_manager`, `nrf24_mousejack`, `tvbgone`, `nfc_scan` | **Audit only.** Confirm BACK is correctly handled. Migrate only if a real bug is found. |

### Migration pattern per tool

**Step 1 — Class declaration:**
```python
# before
class MyTool:

# after
from flint.core.nav_mixin import NavigationMixin

class MyTool(NavigationMixin):
```

**Step 2 — `__init__` and `init`:**
```python
# before
self._view = "devices"   # or self._active = "WARN", self._detail_view = False

# after (in init(), not __init__)
self._nav_init("devices")
```
Remove the field from `__init__` entirely; `_nav_stack` is owned by the mixin.

**Step 3 — Entering a sub-view:**
```python
# before
self._view = "detail"

# after
self._nav_push("detail")
```

**Step 4 — Returning to previous view:**
```python
# before (internal back)
self._view = "devices"

# after
self._nav_pop()   # returns None here; tool ignores it
```

**Step 5 — BACK key handler:**
```python
# before
elif key == "BACK":
    if self._view == "detail":
        self._view = "devices"
    else:
        return "BACK"

# after
elif key == "BACK":
    return self._nav_pop()
```

**Step 6 — `render()` branches:**
```python
# before
if self._view == "detail":

# after
if self.current_view == "detail":
```

### Linear-flow tools (`_active`)

For tools with WARN → CONFIG → STATUS flow, WARN is the root:
```python
self._nav_init("WARN")

# entering CONFIG from WARN:
self._nav_push("CONFIG")

# entering STATUS from CONFIG:
self._nav_push("STATUS")

# BACK from STATUS → returns to CONFIG:
return self._nav_pop()   # → None

# BACK from CONFIG → returns to WARN... wait:
```

**Important nuance for WARN → CONFIG → STATUS:** These are linear flows, not a detail drill-down. BACK from CONFIG should exit the tool (go back to the menu), not return to WARN. In these tools the correct BACK behaviour is:
- From WARN: exit tool (`"BACK"`)
- From CONFIG: exit tool (`"BACK"`)  ← not return to WARN
- From STATUS: stop operation and return to CONFIG (or exit)

For these tools, NavigationMixin is used with a **flat** stack of depth 1 (only the root). State transitions between WARN/CONFIG/STATUS are made via `_nav_init` calls (re-root) rather than push/pop. This keeps the BACK behaviour correct:

```python
def _enter_config(self, ctx):
    self._nav_init("CONFIG")   # re-root; BACK from here exits tool

def _enter_status(self, ctx):
    self._nav_push("STATUS")   # push; BACK from here returns to CONFIG
```

Each tool's specific semantics determine whether a transition is a `_nav_init` (re-root, BACK exits) or `_nav_push` (push, BACK returns).

---

## Testing

New file: `tests/test_nav_mixin.py`

Tests to cover:
- `current_view` returns root after `_nav_init`
- `_nav_push` changes `current_view`
- `_nav_pop` with depth > 1 returns `None` and updates `current_view`
- `_nav_pop` at root returns `"BACK"` and `current_view` stays at root
- `_nav_init` on a dirty stack resets it cleanly

No changes to existing tool tests. Migration is a refactor of already-correct BACK logic.

---

## Skill updates

### `~/.claude/skills/tool-logic-review/SKILL.md`

Add to the BACK-key review checklist:
- If the tool inherits `NavigationMixin`: verify `_nav_init` is called in `init()` (not `__init__`). Verify every sub-view entry uses `_nav_push`. Verify the BACK handler returns `self._nav_pop()`. Verify `render()` branches on `self.current_view`.
- If the tool does NOT use `NavigationMixin`: verify every code path that could handle BACK explicitly returns `"BACK"` when at the root view and only `None` otherwise.

### `~/.claude/skills/shell-tool-implementation/SKILL.md`

Add a note: `ShellTool` subclasses are single-view. Do not use `NavigationMixin` for shell tools.

---

## Files changed (summary)

| File | Change |
|---|---|
| `flint/core/nav_mixin.py` | **New** — mixin implementation |
| `tests/test_nav_mixin.py` | **New** — unit tests |
| `flint/core/tool.py` | No change |
| `tools/wifi/multissid_tracker.py` | Migrate |
| `tools/wifi/probe_scan.py` | Migrate |
| `tools/wifi/station_scan.py` | Migrate |
| `tools/wifi/wifi_manager.py` | Migrate |
| `tools/wifi/beacon_spam.py` | Migrate |
| `tools/wifi/wifi_deauth.py` | Migrate |
| `tools/wifi/handshake_capture.py` | Migrate |
| `tools/wifi/karma.py` | Migrate |
| `tools/wifi/wps_attack.py` | Migrate |
| `tools/wifi/evil_portal.py` | Migrate |
| `tools/net/dns_spoof.py` | Migrate |
| `tools/wifi/evil_twin.py` | Migrate |
| `tools/net/cctv_scanner.py` | Audit only (LEFT/RIGHT carousel, BACK already correct) |
| `tools/system/sysmon.py` | Audit only (carousel) |
| `tools/net/anomaly_detector.py` | Audit only (carousel) |
| `tools/system/file_manager.py` | Audit only (complex state machine) |
| `tools/rf/nrf24_mousejack.py` | Audit only (complex state machine) |
| `tools/ir/tvbgone.py` | Audit only (complex state machine) |
| `tools/nfc/nfc_scan.py` | Audit only (complex state machine) |
| `~/.claude/skills/tool-logic-review/SKILL.md` | Update review checklist |
| `~/.claude/skills/shell-tool-implementation/SKILL.md` | Add note re: shell tools |

---

## Non-goals

- No changes to `AppShell`, `ToolScreen`, `NavStack`, or the `FlintTool` protocol.
- No changes to `ShellTool` or any shell tool YAML.
- No new UI components.
- No HAL changes.
