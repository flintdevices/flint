# CodeGotchi Sessions Screen Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a `ContextMenu` pixie widget, refactor `file_manager.py` to use it, extend `GotchiRuntime` to track multiple concurrent sessions, and add a Sessions screen to the CodeGotchi tool.

**Architecture:** Bottom-up — widget first, then runtime data model, then protocol, then UI. Each layer is tested independently before the next is built. The `ContextMenu` widget lives entirely in `pixie/` (no `flint.*` imports). Session tracking is added to `GotchiRuntime` behind `_lock`. The new Sessions screen is screen index 1 in the CodeGotchi carousel.

**Tech Stack:** Python 3.13, Pillow, pixie widget kit, asyncio TCP server, pytest.

---

## File Map

| Action | File | Responsibility |
|--------|------|----------------|
| Create | `pixie/widgets/context_menu.py` | New reusable overlay widget |
| Modify | `pixie/widgets/__init__.py` | Export `ContextMenu` |
| Create | `tests/test_context_menu.py` | Unit tests for ContextMenu |
| Create | `flint/gotchi/session.py` | `SessionInfo` dataclass |
| Modify | `flint/gotchi/runtime.py` | Add session tracking, `tick_sessions`, `sessions_snapshot`, `dismiss_session` |
| Modify | `flint/gotchi/protocol.py` | Pass `conn_id` to callbacks |
| Create | `tests/test_gotchi_sessions.py` | Unit tests for session lifecycle |
| Modify | `tools/system/file_manager.py` | Replace inline action menu with `ContextMenu` |
| Modify | `tools/companion/codegotchi.py` | Add Sessions screen (index 1) |

---

### Task 1: `ContextMenu` widget

**Files:**
- Create: `pixie/widgets/context_menu.py`
- Modify: `pixie/widgets/__init__.py`
- Test: `tests/test_context_menu.py`

- [ ] **Step 1: Write failing tests**

Create `tests/test_context_menu.py`:

```python
import os
os.environ.setdefault("FLINT_MOCK_HAL", "1")

from pixie.widgets.context_menu import ContextMenu


def _make_menu(items=None):
    calls = []
    menu = ContextMenu(
        title="TEST",
        items=items or ["Alpha", "Beta", "Gamma"],
        on_select=lambda item: calls.append(item),
    )
    return menu, calls


def test_active_on_creation():
    menu, _ = _make_menu()
    assert menu.active is True


def test_ok_calls_on_select_and_closes():
    menu, calls = _make_menu()
    menu.on_key("OK")
    assert calls == ["Alpha"]
    assert menu.active is False


def test_down_moves_focus_then_ok_selects_second():
    menu, calls = _make_menu()
    menu.on_key("DOWN")
    menu.on_key("OK")
    assert calls == ["Beta"]
    assert menu.active is False


def test_up_wraps_to_last():
    menu, calls = _make_menu()
    menu.on_key("UP")
    menu.on_key("OK")
    assert calls == ["Gamma"]
    assert menu.active is False


def test_down_wraps_past_last():
    menu, calls = _make_menu()
    menu.on_key("DOWN")
    menu.on_key("DOWN")
    menu.on_key("DOWN")  # wraps back to index 0
    menu.on_key("OK")
    assert calls == ["Alpha"]


def test_back_closes_without_callback():
    menu, calls = _make_menu()
    menu.on_key("BACK")
    assert calls == []
    assert menu.active is False


def test_dismiss_closes_without_callback():
    menu, calls = _make_menu()
    menu.dismiss()
    assert calls == []
    assert menu.active is False


def test_render_does_not_crash():
    from unittest.mock import MagicMock
    from PIL import Image
    menu, _ = _make_menu()
    img = Image.new("RGB", (320, 170))
    draw = MagicMock()
    draw.textlength = MagicMock(return_value=40.0)
    menu.render(draw, img)
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_context_menu.py -v
```

Expected: `ModuleNotFoundError: No module named 'pixie.widgets.context_menu'`

- [ ] **Step 3: Create `pixie/widgets/context_menu.py`**

```python
from __future__ import annotations

from typing import Callable, TYPE_CHECKING

from pixie.font import load_font
from pixie.tokens import (
    BG_ELEVATED, STONE_600, TEXT_INVERSE, TEXT_PRIMARY,
    VOID, TEXT_SIZE, CYAN_500, TEXT_MUTED,
)

if TYPE_CHECKING:
    from PIL import Image
    from pixie.render_target import RenderTarget
    from pixie.theme_provider import ThemeProvider


class ContextMenu:
    """Focusable action-list overlay. Closed by OK (calls on_select) or BACK."""

    def __init__(
        self,
        title: str,
        items: list[str],
        on_select: Callable[[str], None],
    ) -> None:
        self._title = title
        self._items = list(items)
        self._on_select = on_select
        self._focus = 0
        self._active = True

    @property
    def active(self) -> bool:
        return self._active

    def dismiss(self) -> None:
        self._active = False

    def on_key(self, key: str) -> None:
        if not self._items:
            if key == "BACK":
                self._active = False
            return
        if key == "DOWN":
            self._focus = (self._focus + 1) % len(self._items)
        elif key == "UP":
            self._focus = (self._focus - 1) % len(self._items)
        elif key == "OK":
            item = self._items[self._focus]
            self._active = False
            self._on_select(item)
        elif key == "BACK":
            self._active = False

    def render(
        self,
        draw: "RenderTarget",
        img: "Image.Image",
        theme: "ThemeProvider | None" = None,
    ) -> None:
        w, h = img.width, img.height
        pad_x, pad_y = 24, 40
        box_x0, box_y0 = pad_x, pad_y
        box_x1, box_y1 = w - pad_x, h - pad_y

        accent = theme.accent if theme else CYAN_500
        muted = theme.muted if theme else TEXT_MUTED

        draw.rectangle([0, 0, w, h], fill=VOID)
        draw.rectangle([box_x0, box_y0, box_x1, box_y1], fill=BG_ELEVATED)
        draw.rectangle([box_x0, box_y0, box_x1, box_y1], outline=STONE_600, width=1)

        font_sm = load_font(TEXT_SIZE["sm"])
        font_xs = load_font(TEXT_SIZE["xs"])

        draw.text((box_x0 + 8, box_y0 + 5), self._title, fill=accent, font=font_sm)
        draw.line([(box_x0, box_y0 + 18), (box_x1, box_y0 + 18)], fill=STONE_600, width=1)

        row_h = TEXT_SIZE["sm"] + 4
        y = box_y0 + 22
        for i, item in enumerate(self._items):
            focused = i == self._focus
            if focused:
                draw.rectangle(
                    [box_x0 + 2, y - 1, box_x1 - 2, y + row_h - 1],
                    fill=accent,
                )
            draw.text(
                (box_x0 + 8, y),
                item,
                font=font_xs,
                fill=TEXT_INVERSE if focused else TEXT_PRIMARY,
            )
            y += row_h
```

- [ ] **Step 4: Export from `pixie/widgets/__init__.py`**

Read the file first, then add `ContextMenu` to the exports alongside `Modal`:

```python
from pixie.widgets.context_menu import ContextMenu
```

- [ ] **Step 5: Run tests — all must pass**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_context_menu.py -v
```

Expected: all 8 tests pass.

- [ ] **Step 6: Lint**

```bash
.venv/bin/ruff check pixie/widgets/context_menu.py
```

Expected: no errors.

- [ ] **Step 7: Commit**

```bash
git add pixie/widgets/context_menu.py pixie/widgets/__init__.py tests/test_context_menu.py
git commit -m "feat(pixie): add ContextMenu overlay widget"
```

---

### Task 2: Refactor `file_manager.py` to use `ContextMenu`

**Files:**
- Modify: `tools/system/file_manager.py`

- [ ] **Step 1: Run existing file manager tests to capture baseline**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/ -k "file_manager or file_mgr" -v
```

Note which tests exist and that they all pass. If none exist, the baseline is "lint passes."

- [ ] **Step 2: Add import and replace `_action_items` / `_action_focus` fields**

In `tools/system/file_manager.py`:

Add import near the top with other pixie widget imports:
```python
from pixie.widgets.context_menu import ContextMenu
```

In `FileManagerTool.__init__`, replace:
```python
        self._action_items: list[str] = []
        self._action_focus: FocusRing = FocusRing(1)
```
with:
```python
        self._context_menu: ContextMenu | None = None
```

- [ ] **Step 3: Rewrite `_enter_action_menu`**

Replace the existing `_enter_action_menu` method body:

```python
    def _enter_action_menu(self) -> None:
        entry = self._browser.focused_entry if self._browser else None
        is_dir = entry.is_dir if entry else True
        if is_dir:
            items = ["New Folder", "Rename", "Move", "Details", "Delete"]
        else:
            items = ["New Folder", "Open/Edit", "Rename", "Move", "Details", "Delete"]
        name = entry.name if entry else ""
        title = name[:26] + "…" if len(name) > 26 else name
        self._context_menu = ContextMenu(
            title=title or "ACTIONS",
            items=items,
            on_select=lambda action: self._dispatch_action(self._ctx, action),
        )
        self._state = _State.ACTION_MENU
```

- [ ] **Step 4: Rewrite `_on_key_action_menu`**

Replace the existing method:

```python
    def _on_key_action_menu(self, ctx: FlintContext, key: str) -> str | tuple | None:
        if self._context_menu and self._context_menu.active:
            self._context_menu.on_key(key)
            if not self._context_menu.active:
                self._state = _State.BROWSE
        elif key == "BACK":
            self._state = _State.BROWSE
        return None
```

- [ ] **Step 5: Replace `_render_action_menu` call in `render()`**

Find the `_render_action_menu(c, img, t)` call in `render()` and replace with:

```python
            if self._context_menu and self._context_menu.active:
                self._context_menu.render(c, img, theme=t)
```

- [ ] **Step 6: Delete the now-dead `_render_action_menu` method**

Remove the entire `_render_action_menu` method (lines starting with `def _render_action_menu`).

- [ ] **Step 7: Remove unused `FocusRing` import if no longer used**

Check if `FocusRing` is still used elsewhere in the file:

```bash
grep -n "FocusRing" tools/system/file_manager.py
```

If only the import line remains, remove it.

- [ ] **Step 8: Lint and test**

```bash
.venv/bin/ruff check tools/system/file_manager.py
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/ -v
```

Expected: lint clean, all existing tests pass.

- [ ] **Step 9: Commit**

```bash
git add tools/system/file_manager.py
git commit -m "refactor(file-manager): replace inline action menu with ContextMenu widget"
```

---

### Task 3: `SessionInfo` dataclass

**Files:**
- Create: `flint/gotchi/session.py`

- [ ] **Step 1: Create `flint/gotchi/session.py`**

```python
from __future__ import annotations

import time
from dataclasses import dataclass, field

_CLAUDE_TOOLS = frozenset({
    "Bash", "Read", "Edit", "Write", "Agent", "WebFetch", "WebSearch",
    "TodoWrite", "NotebookEdit", "ToolSearch", "Skill",
})

_OPENCODE_TOOLS = frozenset({
    "shell", "read_file", "write_file", "edit_file", "list_directory",
    "search_files", "grep",
})


def infer_client(tool_name: str) -> str:
    if tool_name in _CLAUDE_TOOLS:
        return "claude"
    if tool_name in _OPENCODE_TOOLS:
        return "opencode"
    return "unknown"


@dataclass
class SessionInfo:
    id: str
    client: str = "unknown"
    started_at: float = field(default_factory=time.monotonic)
    tool_calls: int = 0
    last_tool: str = ""
    status: str = "active"
    ended_at: float | None = None

    def elapsed_seconds(self) -> float:
        end = self.ended_at if self.ended_at is not None else time.monotonic()
        return end - self.started_at

    def elapsed_label(self) -> str:
        secs = int(self.elapsed_seconds())
        if secs < 60:
            return f"{secs}s"
        minutes = secs // 60
        if minutes < 60:
            return f"{minutes}m"
        return f"{minutes // 60}h {minutes % 60}m"
```

- [ ] **Step 2: Lint**

```bash
.venv/bin/ruff check flint/gotchi/session.py
```

Expected: no errors.

- [ ] **Step 3: Commit**

```bash
git add flint/gotchi/session.py
git commit -m "feat(gotchi): add SessionInfo dataclass with client inference"
```

---

### Task 4: Session lifecycle tests

**Files:**
- Create: `tests/test_gotchi_sessions.py`

- [ ] **Step 1: Write tests**

Create `tests/test_gotchi_sessions.py`:

```python
import os
os.environ.setdefault("FLINT_MOCK_HAL", "1")

import time
import threading

from flint.gotchi.session import SessionInfo, infer_client
from flint.gotchi.stats import GotchiStats


# --- infer_client ---

def test_infer_claude_bash():
    assert infer_client("Bash") == "claude"

def test_infer_claude_read():
    assert infer_client("Read") == "claude"

def test_infer_opencode_shell():
    assert infer_client("shell") == "opencode"

def test_infer_unknown():
    assert infer_client("some_mystery_tool") == "unknown"


# --- SessionInfo ---

def test_session_elapsed_label_seconds():
    s = SessionInfo(id="1.2.3.4:9000")
    s.started_at = time.monotonic() - 30
    assert s.elapsed_label() == "30s"

def test_session_elapsed_label_minutes():
    s = SessionInfo(id="1.2.3.4:9000")
    s.started_at = time.monotonic() - 125
    assert s.elapsed_label() == "2m"

def test_session_elapsed_label_hours():
    s = SessionInfo(id="1.2.3.4:9000")
    s.started_at = time.monotonic() - 3690
    assert s.elapsed_label() == "1h 1m"


# --- GotchiRuntime session tracking ---

def _make_runtime():
    from flint.gotchi.runtime import GotchiRuntime
    rt = GotchiRuntime.__new__(GotchiRuntime)
    rt._status_icons = None
    rt._running = False
    rt._stats = GotchiStats()
    rt._session_tool_calls = 0
    rt._status = "idle"
    rt._last_tool = ""
    rt._ctx = None
    rt._thread = None
    rt._loop = None
    rt._error = None
    rt._lock = threading.Lock()
    rt._approval_pending = False
    rt._approval_context = ""
    rt._approval_result = []
    rt._approval_event = None
    rt._approval_started_at = 0.0
    rt._sessions = {}
    return rt


def test_on_tool_event_creates_session():
    rt = _make_runtime()
    rt.on_tool_event("10.0.0.1:5000", "Bash")
    sessions = rt.sessions_snapshot()
    assert len(sessions) == 1
    s = sessions[0]
    assert s.id == "10.0.0.1:5000"
    assert s.client == "claude"
    assert s.tool_calls == 1
    assert s.last_tool == "Bash"
    assert s.status == "active"


def test_on_tool_event_increments_existing_session():
    rt = _make_runtime()
    rt.on_tool_event("10.0.0.1:5000", "Bash")
    rt.on_tool_event("10.0.0.1:5000", "Read")
    sessions = rt.sessions_snapshot()
    assert len(sessions) == 1
    assert sessions[0].tool_calls == 2
    assert sessions[0].last_tool == "Read"


def test_two_concurrent_sessions():
    rt = _make_runtime()
    rt.on_tool_event("10.0.0.1:5000", "Bash")
    rt.on_tool_event("10.0.0.2:6000", "shell")
    sessions = rt.sessions_snapshot()
    assert len(sessions) == 2
    ids = {s.id for s in sessions}
    assert ids == {"10.0.0.1:5000", "10.0.0.2:6000"}


def test_on_session_end_marks_ended():
    rt = _make_runtime()
    rt.on_tool_event("10.0.0.1:5000", "Bash")
    rt.on_session_end("10.0.0.1:5000")
    sessions = rt.sessions_snapshot()
    assert sessions[0].status == "ended"
    assert sessions[0].ended_at is not None


def test_tick_sessions_removes_old_ended():
    rt = _make_runtime()
    rt.on_tool_event("10.0.0.1:5000", "Bash")
    rt.on_session_end("10.0.0.1:5000")
    # Backdate ended_at beyond TTL
    rt._sessions["10.0.0.1:5000"].ended_at = time.monotonic() - 601
    rt.tick_sessions()
    assert rt.sessions_snapshot() == []


def test_tick_sessions_keeps_recent_ended():
    rt = _make_runtime()
    rt.on_tool_event("10.0.0.1:5000", "Bash")
    rt.on_session_end("10.0.0.1:5000")
    rt.tick_sessions()
    assert len(rt.sessions_snapshot()) == 1


def test_dismiss_session_removes_it():
    rt = _make_runtime()
    rt.on_tool_event("10.0.0.1:5000", "Bash")
    rt.dismiss_session("10.0.0.1:5000")
    assert rt.sessions_snapshot() == []


def test_sessions_snapshot_returns_copy():
    rt = _make_runtime()
    rt.on_tool_event("10.0.0.1:5000", "Bash")
    snap1 = rt.sessions_snapshot()
    rt.on_tool_event("10.0.0.2:6000", "Read")
    snap2 = rt.sessions_snapshot()
    assert len(snap1) == 1
    assert len(snap2) == 2


def test_backward_compat_last_tool():
    rt = _make_runtime()
    rt.on_tool_event("10.0.0.1:5000", "Bash")
    assert rt.last_tool == "Bash"


def test_backward_compat_session_tool_calls():
    rt = _make_runtime()
    rt.on_tool_event("10.0.0.1:5000", "Bash")
    rt.on_tool_event("10.0.0.1:5000", "Read")
    assert rt.session_tool_calls == 2
```

- [ ] **Step 2: Run tests — expect failures**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_gotchi_sessions.py -v
```

Expected: failures because `GotchiRuntime` doesn't have `_sessions`, `sessions_snapshot`, `dismiss_session`, `tick_sessions`, and `on_tool_event`/`on_session_end` don't accept `conn_id` yet.

- [ ] **Step 3: Commit failing tests**

```bash
git add tests/test_gotchi_sessions.py
git commit -m "test(gotchi): failing tests for multi-session tracking"
```

---

### Task 5: Extend `GotchiRuntime` with session tracking

**Files:**
- Modify: `flint/gotchi/runtime.py`

- [ ] **Step 1: Add import and `_sessions` field**

At the top of `flint/gotchi/runtime.py`, add:

```python
from flint.gotchi.session import SessionInfo, infer_client
```

In `GotchiRuntime.__init__`, add after `self._approval_started_at = 0.0`:

```python
        self._sessions: dict[str, SessionInfo] = {}
```

- [ ] **Step 2: Update `on_tool_event` signature and body**

Replace the existing `on_tool_event` method:

```python
    def on_tool_event(self, conn_id: str, tool_name: str) -> None:
        with self._lock:
            today = date.today().isoformat()
            self._stats = start_session(self._stats, today)
            self._session_tool_calls += 1
            self._last_tool = tool_name
            self._status = "thinking"
            if self._ctx is not None:
                save_stats(self._ctx.hal, self._ctx, self._stats)
            if conn_id not in self._sessions:
                self._sessions[conn_id] = SessionInfo(
                    id=conn_id,
                    client=infer_client(tool_name),
                )
            sess = self._sessions[conn_id]
            sess.tool_calls += 1
            sess.last_tool = tool_name
            sess.status = "active"
```

- [ ] **Step 3: Update `on_session_end` signature and body**

Replace the existing `on_session_end` method:

```python
    def on_session_end(self, conn_id: str) -> None:
        with self._lock:
            calls = self._session_tool_calls
            self._stats = end_session(self._stats, calls)
            self._session_tool_calls = 0
            self._status = "idle"
            if self._ctx is not None:
                save_stats(self._ctx.hal, self._ctx, self._stats)
            if conn_id in self._sessions:
                import time as _time
                self._sessions[conn_id].status = "ended"
                self._sessions[conn_id].ended_at = _time.monotonic()
```

- [ ] **Step 4: Add `tick_sessions`, `sessions_snapshot`, `dismiss_session`**

Add these three methods after `on_session_end`:

```python
    _SESSION_ENDED_TTL = 600.0  # 10 minutes

    def tick_sessions(self) -> None:
        import time as _time
        now = _time.monotonic()
        with self._lock:
            to_remove = [
                sid for sid, s in self._sessions.items()
                if s.status == "ended"
                and s.ended_at is not None
                and now - s.ended_at >= self._SESSION_ENDED_TTL
            ]
            for sid in to_remove:
                del self._sessions[sid]

    def sessions_snapshot(self) -> list[SessionInfo]:
        with self._lock:
            return list(self._sessions.values())

    def dismiss_session(self, conn_id: str) -> None:
        with self._lock:
            self._sessions.pop(conn_id, None)
```

- [ ] **Step 5: Call `tick_sessions` from `tick_approval_timeout`**

At the end of `tick_approval_timeout`, add:

```python
        self.tick_sessions()
```

- [ ] **Step 6: Run session tests**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_gotchi_sessions.py -v
```

Expected: all tests pass.

- [ ] **Step 7: Run full test suite**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/ -v
```

Expected: all tests pass. (The protocol change comes next — `_run_servers` still passes the old callbacks but they now expect `conn_id`; that will be fixed in Task 6.)

- [ ] **Step 8: Commit**

```bash
git add flint/gotchi/runtime.py flint/gotchi/session.py
git commit -m "feat(gotchi): multi-session tracking in GotchiRuntime"
```

---

### Task 6: Update protocol to pass `conn_id`

**Files:**
- Modify: `flint/gotchi/protocol.py`
- Modify: `flint/gotchi/runtime.py` (only `_run_servers`)

- [ ] **Step 1: Update `run_server` in `protocol.py`**

The `handle` coroutine gets the peer address from `writer.get_extra_info("peername")`. Update `run_server`:

```python
async def run_server(
    port: int,
    on_tool: Callable[[str, str], None],       # (conn_id, tool_name)
    on_session_end: Callable[[str], None],     # (conn_id)
    ready_event: asyncio.Event | None = None,
) -> None:
    async def handle(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        peername = writer.get_extra_info("peername")
        conn_id = f"{peername[0]}:{peername[1]}" if peername else "unknown"
        try:
            while True:
                line = await reader.readline()
                if not line:
                    break
                parsed = parse_message(line.decode(errors="replace"))
                if parsed is None:
                    continue
                event_type, payload = parsed
                if event_type == "tool":
                    on_tool(conn_id, payload)
                elif event_type == "session_end":
                    on_session_end(conn_id)
        finally:
            writer.close()
            await writer.wait_closed()

    server = await asyncio.start_server(handle, "0.0.0.0", port, reuse_address=True)
    if ready_event is not None:
        ready_event.set()
    async with server:
        await server.serve_forever()
```

- [ ] **Step 2: Run full test suite**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/ -v
```

Expected: all tests pass. The approval tests don't touch `run_server`, so they're unaffected.

- [ ] **Step 3: Lint**

```bash
.venv/bin/ruff check flint/gotchi/protocol.py flint/gotchi/runtime.py
```

Expected: no errors.

- [ ] **Step 4: Commit**

```bash
git add flint/gotchi/protocol.py flint/gotchi/runtime.py
git commit -m "feat(gotchi): pass conn_id through TCP protocol to session callbacks"
```

---

### Task 7: Sessions screen in CodeGotchi

**Files:**
- Modify: `tools/companion/codegotchi.py`

- [ ] **Step 1: Add imports**

At the top of `tools/companion/codegotchi.py`, add:

```python
from pixie.widgets.context_menu import ContextMenu
from flint.gotchi.session import SessionInfo
from pixie.widgets.scrollable_table import ScrollableTable
```

- [ ] **Step 2: Update carousel constants**

Replace:

```python
_SCREENS = 3
_SCREEN_LABELS = ["Status", "Stats", "Install"]
```

with:

```python
_SCREENS = 4
_SCREEN_LABELS = ["Status", "Sessions", "Stats", "Install"]
```

- [ ] **Step 3: Add sessions state to `__init__`**

In `CodeGotchiTool.__init__`, add after `self._approval_modal`:

```python
        self._sessions_table: ScrollableTable = ScrollableTable(
            columns=["CLIENT", "CALLS", "TIME"],
            col_widths=[156, 56, 60],
        )
        self._sessions_menu: ContextMenu | None = None
        self._sessions_selected_id: str = ""
```

- [ ] **Step 4: Reset sessions state in `deinit`**

In `deinit`, add:

```python
        self._sessions_table.rows = []
        self._sessions_table.scroll_offset = 0
        self._sessions_menu = None
        self._sessions_selected_id = ""
```

- [ ] **Step 5: Add `_render_sessions` method**

Add this method after `_render_status`:

```python
    def _render_sessions(self, c: ScaledDraw, img, rt, body_y, font_sm, _t) -> None:
        from flint.ui.key_hints import HINT_H
        from flint.ui.primitives import HEADER_H
        sessions = rt.sessions_snapshot()
        rows = []
        for s in sessions:
            client_label = s.client + "@" + s.id.split(":")[0]
            if len(client_label) > 20:
                client_label = client_label[:19] + "…"
            time_label = "ended" if s.status == "ended" else s.elapsed_label()
            rows.append([client_label, str(s.tool_calls), time_label])
        self._sessions_table.rows = rows

        w, h = img.width, img.height
        table_y = HEADER_H + 2
        table_h = h - HEADER_H - HINT_H - 2

        if not rows:
            c.text(
                (w // 2 - 30, body_y - 6),
                "No sessions",
                font=font_sm,
                fill=_t.muted,
            )
            return

        self._sessions_table.render(c, img, rect=(0, table_y, w, table_h))
```

- [ ] **Step 6: Wire screen 1 into `render`**

In the `render` method, find the block:

```python
        if self._screen == 0:
            self._render_status(c, stats, rt, body_y, font_sm, font_base, _t)
        elif self._screen == 1:
            self._render_stats(c, stats, tier, w, body_y, font_sm, font_base, _t)
        else:
            self._render_install(c, img, font_sm, font_base, _t)
```

Replace with:

```python
        if self._sessions_menu and self._sessions_menu.active:
            self._sessions_menu.render(c, img, theme=_t)
        elif self._screen == 0:
            self._render_status(c, stats, rt, body_y, font_sm, font_base, _t)
        elif self._screen == 1:
            self._render_sessions(c, img, rt, body_y, font_sm, _t)
        elif self._screen == 2:
            self._render_stats(c, stats, tier, w, body_y, font_sm, font_base, _t)
        else:
            self._render_install(c, img, font_sm, font_base, _t)
```

- [ ] **Step 7: Update key hints for screen 1**

In `render`, the hints block currently reads:

```python
        hints = [("◄ ►", "Screen"), ("BACK", "Exit")]
        if self._screen == 0 and rt.error:
            hints.insert(0, ("OK", "Clear"))
        elif rt.connected:
            hints.insert(0, ("OK", "Stop"))
        else:
            hints.insert(0, ("OK", "Start"))
```

Replace with:

```python
        hints = [("◄ ►", "Screen"), ("BACK", "Exit")]
        if self._screen == 0 and rt.error:
            hints.insert(0, ("OK", "Clear"))
        elif self._screen == 1:
            hints.insert(0, ("▲▼", "Scroll"))
            if rt.sessions_snapshot():
                hints.insert(0, ("OK", "Actions"))
        elif rt.connected:
            hints.insert(0, ("OK", "Stop"))
        else:
            hints.insert(0, ("OK", "Start"))
```

- [ ] **Step 8: Update `on_key` to handle sessions screen**

In `on_key`, find the block after the approval-modal guard:

```python
        if key in ("OK", "KEY1"):
            if self._screen == 0 and rt.error:
                ...
```

Before that block, add context menu gate:

```python
        if self._sessions_menu and self._sessions_menu.active:
            self._sessions_menu.on_key(key)
            return None
```

Then update the OK handler block:

```python
        if key in ("OK", "KEY1"):
            if self._screen == 0 and rt.error:
                with rt._lock:
                    rt._error = None
            elif self._screen == 1:
                sessions = rt.sessions_snapshot()
                idx = self._sessions_table.scroll_offset
                # scroll_offset tracks top visible row; for single-selection use it directly
                if 0 <= idx < len(sessions):
                    s = sessions[idx]
                    self._sessions_selected_id = s.id
                    title = (s.client + "@" + s.id.split(":")[0])[:26]
                    self._sessions_menu = ContextMenu(
                        title=title,
                        items=["Dismiss"],
                        on_select=self._on_session_action,
                    )
            elif rt.connected:
                rt.stop()
            else:
                rt.start(ctx)
            return None
```

Add the `_on_session_action` helper method:

```python
    def _on_session_action(self, action: str) -> None:
        rt = CODEGOTCHI_RUNTIME
        if action == "Dismiss":
            rt.dismiss_session(self._sessions_selected_id)
```

Update `UP`/`DOWN` in `on_key` to route to the table when on screen 1:

```python
        if key in ("RIGHT", "DOWN"):
            if self._screen == 1 and key == "DOWN":
                self._sessions_table.on_key("DOWN")
            else:
                self._screen = (self._screen + 1) % _SCREENS
        elif key in ("LEFT", "UP"):
            if self._screen == 1 and key == "UP":
                self._sessions_table.on_key("UP")
            else:
                self._screen = (self._screen - 1) % _SCREENS
```

- [ ] **Step 9: Run full test suite**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/ -v
```

Expected: all tests pass.

- [ ] **Step 10: Lint**

```bash
.venv/bin/ruff check tools/companion/codegotchi.py
```

Expected: no errors.

- [ ] **Step 11: Commit**

```bash
git add tools/companion/codegotchi.py
git commit -m "feat(codegotchi): add Sessions screen with per-row ContextMenu"
```

---

## Self-Review

**Spec coverage:**
- ✅ `ContextMenu` widget (Task 1)
- ✅ File manager refactor (Task 2)
- ✅ `SessionInfo` dataclass with client inference (Task 3)
- ✅ Session lifecycle: create, update, end, TTL expiry, dismiss (Tasks 4–5)
- ✅ Protocol `conn_id` threading (Task 6)
- ✅ Sessions screen, ScrollableTable, ContextMenu with Dismiss (Task 7)
- ✅ Backward-compat `last_tool`, `session_tool_calls` properties (tested in Task 4)

**Placeholder scan:** No TBDs, no "handle edge cases", all code blocks are complete.

**Type consistency:**
- `on_tool_event(conn_id: str, tool_name: str)` — consistent across Tasks 4, 5, 6.
- `on_session_end(conn_id: str)` — consistent across Tasks 4, 5, 6.
- `sessions_snapshot() -> list[SessionInfo]` — defined Task 5, tested Task 4, used Task 7.
- `dismiss_session(conn_id: str)` — defined Task 5, tested Task 4, called Task 7.
- `tick_sessions()` — defined Task 5, tested Task 4.
- `ContextMenu(title, items, on_select)` — defined Task 1, used Tasks 2 and 7.
- `ScrollableTable.scroll_offset` used as selected-row index in Task 7 — this is the same field used for scrolling; it points to the first visible row, which is also the "selected" row in the single-selection model used here.
