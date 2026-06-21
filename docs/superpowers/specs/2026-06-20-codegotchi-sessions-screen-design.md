# CodeGotchi Sessions Screen — Design Spec

Date: 2026-06-20
Status: Approved

---

## Overview

Add a `ContextMenu` widget to pixie, refactor `file_manager.py` to use it, then add a Sessions screen to the CodeGotchi tool that lists active and recently-ended Claude Code / OpenCode sessions with per-row context menu actions.

---

## 1. New Widget: `ContextMenu` (`pixie/widgets/context_menu.py`)

A focusable overlay that presents a vertical list of string actions. Follows the same visual contract as `Modal` and `InfoPanel`: VOID backdrop, BG_ELEVATED box, accent title, STONE_600 separator line.

**Interface:**

```python
class ContextMenu:
    def __init__(
        self,
        title: str,
        items: list[str],
        on_select: Callable[[str], None],
    ) -> None: ...

    @property
    def active(self) -> bool: ...

    def dismiss(self) -> None: ...
    def on_key(self, key: str) -> None: ...
    def render(self, draw, img, theme=None) -> None: ...
```

**Behaviour:**
- `UP` / `DOWN` cycle focus through items (wraps).
- `OK` calls `on_select(focused_item)` then sets `active = False`.
- `BACK` sets `active = False` without calling `on_select`.
- Always consumes all keys while active (callers must gate their own `on_key` behind `menu.active`).
- `dismiss()` sets `active = False` imperatively (mirrors `Modal.dismiss()`).

**Visual layout** (same overlay dimensions as `Modal`):
```
┌─────────────────────────────────┐  pad_x=24, pad_y=40
│ TITLE                           │  accent, font_sm, y+6
│─────────────────────────────────│  STONE_600 line at y+18
│  Item A                         │  focused: accent fill, TEXT_INVERSE text
│  Item B  ◄ focused              │
│  Item C                         │  unfocused: no fill, fg text
└─────────────────────────────────┘
```

**Zero `flint.*` imports** — lives entirely in `pixie/`.

---

## 2. Refactor: `tools/system/file_manager.py`

Remove the inline action menu implementation and replace with `ContextMenu`.

**Changes:**
- Remove `_action_items: list[str]`, `_action_focus: FocusRing`, `_render_action_menu()`, `_on_key_action_menu()`.
- Add `_context_menu: ContextMenu | None`.
- `_enter_action_menu()` instantiates `ContextMenu(title="ACTIONS", items=[...], on_select=self._dispatch_action)`.
- `_state == _State.ACTION_MENU` block in `on_key` becomes: `if self._context_menu and self._context_menu.active: self._context_menu.on_key(key); return None`.
- When context menu closes (`not active`), transition back to `_State.BROWSE`.
- `render()` renders context menu overlay last (same position as before).
- `_State.ACTION_MENU` enum value stays — keeps the state machine explicit.

**No functional change** to existing actions (New Folder, Open/Edit, Rename, Move, Details, Delete).

---

## 3. Runtime Changes: `flint/gotchi/runtime.py`

### 3a. `SessionInfo` dataclass

```python
@dataclass
class SessionInfo:
    id: str               # "ip:port" — unique per TCP connection
    client: str           # "claude" | "opencode" | "unknown"
    started_at: float     # time.monotonic()
    tool_calls: int = 0
    last_tool: str = ""
    status: str = "active"   # "active" | "ended"
    ended_at: float | None = None
```

Client is inferred from the first `TOOL:` payload: if the tool name matches known Claude Code tools (`Bash`, `Read`, `Edit`, `Write`, `Agent`, ...) it is tagged `"claude"`; OpenCode sends different names. Unknown stays `"unknown"`. This is best-effort — label can be wrong.

### 3b. `GotchiRuntime` additions

```python
_sessions: dict[str, SessionInfo]   # keyed by conn_id, guarded by _lock
_SESSION_ENDED_TTL = 600.0          # 10 minutes
```

- `on_tool_event(conn_id: str, tool_name: str)` — updates existing session or creates new `SessionInfo`.
- `on_session_end(conn_id: str)` — marks session `status="ended"`, sets `ended_at`.
- `tick_sessions()` — removes sessions where `status == "ended"` and `monotonic() - ended_at >= TTL`. Called from `tick_approval_timeout()` path (already called every frame by `render()`).
- `sessions_snapshot() -> list[SessionInfo]` — returns a shallow copy of values under lock.

### 3c. Backward-compat properties

`status`, `last_tool`, `session_tool_calls` continue to reflect the **most recently active session** so the existing Status screen needs no changes.

### 3d. Protocol change (`flint/gotchi/protocol.py`)

`run_server` passes `conn_id = f"{host}:{port}"` to callbacks:

```python
on_tool: Callable[[str, str], None]     # (conn_id, tool_name)
on_session_end: Callable[[str], None]   # (conn_id)
```

The server derives `conn_id` from `writer.get_extra_info("peername")`.

---

## 4. Sessions Screen (`tools/companion/codegotchi.py`)

### 4a. Carousel change

```python
_SCREENS = 4
_SCREEN_LABELS = ["Status", "Sessions", "Stats", "Install"]
```

Screen indices: 0=Status, 1=Sessions, 2=Stats, 3=Install.

### 4b. New state in `CodeGotchiTool`

```python
_sessions_scroll: int = 0
_sessions_menu: ContextMenu | None = None
_sessions_selected: int = 0   # row index when menu opened
```

### 4c. Rendering (`_render_sessions`)

Uses `ScrollableTable` with columns and widths sized for 320px:

```
CLIENT          CALLS   TIME
claude@10.0.1   42      8m
opencode@10.0.2  7      2m   ← ended rows: muted text
```

Column layout: CLIENT=160px, CALLS=56px, TIME=remaining.

`TIME` shows elapsed since `started_at` formatted as `Xm` or `Xh Ym`. Ended sessions show `ended` in the TIME column in muted color.

Empty state: centered text "No sessions" in muted color.

### 4d. Key handling for screen 1

```
UP / DOWN  → scroll table (and track _sessions_selected)
OK         → open ContextMenu for focused row
◄ ►        → change screen (same as other screens)
BACK       → exit tool
```

When `_sessions_menu` is active, all keys route to it first.

### 4e. Context menu actions

Initial actions:
- **Dismiss** — removes the session from `_sessions` in the runtime (calls `rt.dismiss_session(conn_id)`) and closes the menu.

The menu title shows the client identifier truncated to 28 chars.

---

## 5. Testing

- `tests/test_context_menu.py` — unit tests for `ContextMenu`: key navigation, OK calls callback, BACK closes without callback, dismiss().
- `tests/test_gotchi_sessions.py` — unit tests for `SessionInfo` lifecycle: `on_tool_event` creates session, `on_session_end` marks ended, `tick_sessions` removes after TTL, `sessions_snapshot` returns copy under lock.
- File manager refactor: existing file manager tests must continue to pass unchanged (no new tests needed, behavior is identical).

---

## 6. Out of Scope

- Bidirectional protocol (sending commands to a session).
- Client auto-detection beyond best-effort tool-name heuristic.
- Persisting session history across restarts.
- More context menu actions beyond Dismiss (reserved for future bidirectional work).
