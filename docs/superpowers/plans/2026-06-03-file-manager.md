# File Manager Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a `FileManagerTool` to `tools/system/` that lets users browse, rename, move, delete, inspect, and edit text files on the device.

**Architecture:** A thin `FileManagerTool` delegates navigation to the existing `FileBrowserScreen` (extended with three small additions) and owns a `_State` enum state machine that mounts modals and an editor on top. Long press (`LONG_OK`) is added as infrastructure in the input layer — no existing tools are modified.

**Tech Stack:** Python stdlib (`pathlib`, `hashlib`, `threading`), PIL/Pillow, existing flint widgets (`Modal`, `StringEditor`, `StatsGrid`, `StatCard`), `FileBrowserScreen`, `FocusRing`, `draw_tool_header`, `draw_alert`, `render_key_hints`.

---

## File Map

| File | Action | Responsibility |
|---|---|---|
| `flint/input/evdev_input.py` | Modify | Add key-up tracking + `LONG_OK` emission |
| `flint/input/keyboard_input.py` | Modify | Add key-up timing + `LONG_OK` emission |
| `flint/ui/screens/file_browser_screen.py` | Modify | Add `focused_entry` property, forward `ACTION` signal |
| `tools/system/file_manager.py` | Create | `FileManagerTool` — full state machine |
| `tests/test_input_long_press.py` | Create | Unit tests for long press timing |
| `tests/test_file_browser_screen.py` | Modify | Tests for new `focused_entry` + `ACTION` signal |
| `tests/test_file_manager.py` | Create | Full tool tests (state machine, operations, editor) |

---

## Task 1: Long press in `evdev_input.py`

**Files:**
- Modify: `flint/input/evdev_input.py`
- Create: `tests/test_input_long_press.py`

- [ ] **Step 1: Write the failing test**

```python
# tests/test_input_long_press.py
import os
os.environ["FLINT_MOCK_HAL"] = "1"

import time
import pytest

_LONG_THRESHOLD = 0.5  # seconds — must match implementation


class _FakeEvent:
    def __init__(self, type_: int, code: int, value: int):
        self.type = type_
        self.code = code
        self.value = value


def _make_evdev_reader():
    """Return an EvdevInput instance without starting the reader thread."""
    from flint.input import evdev_input as mod
    import queue

    class _NoThreadEvdevInput:
        """EvdevInput without the background thread, for unit testing."""
        def __init__(self):
            self._q = queue.SimpleQueue()
            self._press_times: dict[int, float] = {}

        def _process_event(self, event, now: float) -> None:
            mod._process_key_event(self._q, self._press_times, event, now)

        def get_key(self):
            try:
                return self._q.get_nowait()
            except Exception:
                return None

    return _NoThreadEvdevInput()


def test_short_ok_press_emits_ok():
    reader = _make_evdev_reader()
    t0 = 1000.0
    reader._process_event(_FakeEvent(1, 28, 1), t0)          # key-down OK
    reader._process_event(_FakeEvent(1, 28, 0), t0 + 0.1)    # key-up < 500ms
    assert reader.get_key() == "OK"
    assert reader.get_key() is None


def test_long_ok_press_emits_long_ok():
    reader = _make_evdev_reader()
    t0 = 1000.0
    reader._process_event(_FakeEvent(1, 28, 1), t0)
    reader._process_event(_FakeEvent(1, 28, 0), t0 + 0.6)    # >= 500ms
    assert reader.get_key() == "LONG_OK"
    assert reader.get_key() is None


def test_non_ok_key_up_is_discarded():
    reader = _make_evdev_reader()
    t0 = 1000.0
    reader._process_event(_FakeEvent(1, 103, 1), t0)          # key-down UP
    reader._process_event(_FakeEvent(1, 103, 0), t0 + 1.0)   # key-up UP (long)
    assert reader.get_key() == "UP"   # normal UP emitted on key-down
    assert reader.get_key() is None   # no LONG_UP


def test_repeat_event_does_not_reset_press_time():
    reader = _make_evdev_reader()
    t0 = 1000.0
    reader._process_event(_FakeEvent(1, 28, 1), t0)           # key-down
    reader._process_event(_FakeEvent(1, 28, 2), t0 + 0.2)    # key-repeat
    reader._process_event(_FakeEvent(1, 28, 0), t0 + 0.6)    # key-up — still >= 500ms from t0
    assert reader.get_key() == "LONG_OK"
```

- [ ] **Step 2: Run test to verify it fails**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_input_long_press.py -v
```

Expected: `ImportError` or `AttributeError` — `_process_key_event` does not exist yet.

- [ ] **Step 3: Refactor `evdev_input.py` to extract `_process_key_event`**

Replace the `_reader` loop body with a call to a new module-level function so it can be tested without a real device or thread:

```python
# flint/input/evdev_input.py
import os
import time
import threading
import queue
from flint.input.base import Input

_REPEAT_KEYS = {"UP", "DOWN"}
_LONG_PRESS_KEYS = {"OK"}
_LONG_PRESS_THRESHOLD = 0.5  # seconds

_EVDEV_KEY_MAP = {
    103: "UP",
    108: "DOWN",
    105: "LEFT",
    106: "RIGHT",
    28:  "OK",
    1:   "BACK",
    14:  "BACKSPACE",
    15:  "TAB",
    57:  " ",
    2:   "1",
    3:   "2",
    4:   "3",
    5:   "4", 6: "5", 7: "6", 8: "7", 9: "8", 10: "9", 11: "0",
    16: "q", 17: "w", 18: "e", 19: "r", 20: "t", 21: "y", 22: "u", 23: "i", 24: "o", 25: "p",
    30: "a", 31: "s", 32: "d", 33: "f", 34: "g", 35: "h", 36: "j", 37: "k", 38: "l",
    44: "z", 45: "x", 46: "c", 47: "v", 48: "b", 49: "n", 50: "m",
    52: ".", 12: "-", 13: "=", 26: "[", 27: "]", 39: ";", 40: "'", 41: "`", 43: "\\", 51: ",", 53: "/",
}


def _auto_detect_device() -> str:
    device = os.environ.get("FLINT_KEYBOARD_DEVICE", "")
    if device:
        return device
    for i in range(8):
        try:
            with open(f"/sys/class/input/event{i}/device/name") as f:
                if "tca8418" in f.read().lower():
                    return f"/dev/input/event{i}"
        except Exception:
            pass
    return "/dev/input/event3"


def _process_key_event(
    q: queue.SimpleQueue,
    press_times: dict[int, float],
    event,
    now: float,
) -> None:
    """Process one evdev EV_KEY event. Mutates press_times, appends to q."""
    # value 0 = key-up, 1 = key-down, 2 = key-repeat
    if event.value == 0:
        # key-up: check for long press
        key = _EVDEV_KEY_MAP.get(event.code)
        if key and key in _LONG_PRESS_KEYS:
            pressed_at = press_times.pop(event.code, now)
            if now - pressed_at >= _LONG_PRESS_THRESHOLD:
                q.put(f"LONG_{key}")
            # else: short press was already emitted on key-down; nothing to do
        else:
            press_times.pop(event.code, None)
        return

    if event.value not in (1, 2):
        return

    key = _EVDEV_KEY_MAP.get(event.code)
    if not key:
        return

    if event.value == 1:
        # key-down: record time
        press_times[event.code] = now
        # emit immediately unless it's a long-press candidate
        # (for long-press keys we emit on key-up)
        if key not in _LONG_PRESS_KEYS:
            q.put(key)
        # repeat-eligible keys are also emitted on key-down
    else:
        # key-repeat (value == 2): only emit for repeat-eligible keys
        if key in _REPEAT_KEYS:
            q.put(key)


class EvdevInput(Input):
    """Physical TCA8418 keyboard reader via evdev. Background thread."""

    def __init__(self):
        self._q: queue.SimpleQueue = queue.SimpleQueue()
        self._press_times: dict[int, float] = {}
        self._device_path = _auto_detect_device()
        self._thread = threading.Thread(target=self._reader, daemon=True)
        self._thread.start()

    def _reader(self):
        try:
            import evdev
        except ImportError:
            return
        device = None
        while True:
            try:
                if device is None:
                    device = evdev.InputDevice(self._device_path)
                for event in device.read_loop():
                    if event.type != evdev.ecodes.EV_KEY:
                        continue
                    _process_key_event(self._q, self._press_times, event, time.monotonic())
            except Exception:
                device = None
                time.sleep(0.5)

    def get_key(self) -> str | None:
        try:
            return self._q.get_nowait()
        except queue.Empty:
            return None
```

- [ ] **Step 4: Run tests**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_input_long_press.py -v
```

Expected: all 4 tests PASS.

- [ ] **Step 5: Run full test suite to check no regressions**

```bash
make test
```

Expected: all tests PASS.

- [ ] **Step 6: Commit**

```bash
git add flint/input/evdev_input.py tests/test_input_long_press.py
git commit -m "feat(input): add LONG_OK long-press support to evdev input"
```

---

## Task 2: Long press in `keyboard_input.py` (pygame)

**Files:**
- Modify: `flint/input/keyboard_input.py`
- Modify: `tests/test_input_long_press.py`

- [ ] **Step 1: Add pygame long press tests**

Append to `tests/test_input_long_press.py`:

```python
def _make_pygame_reader():
    """Return a KeyboardInput-like object that processes events without pygame running."""
    from flint.input import keyboard_input as mod
    import queue

    class _FakePygameInput:
        def __init__(self):
            self._pending: list[str] = []
            self._pressed: set[int] = set()
            self._press_times: dict[int, float] = {}

        def process_event(self, event_type: int, key: int, unicode_: str, now: float) -> None:
            mod._process_pygame_event(
                self._pending, self._pressed, self._press_times, event_type, key, unicode_, now
            )

        def get_key(self):
            if self._pending:
                return self._pending.pop(0)
            return None

    return _FakePygameInput()


_KEYDOWN = 768   # pygame.KEYDOWN constant value
_KEYUP   = 769   # pygame.KEYUP constant value
_K_RETURN = 13   # pygame.K_RETURN


def test_pygame_short_ok_emits_ok():
    reader = _make_pygame_reader()
    t0 = 1000.0
    reader.process_event(_KEYDOWN, _K_RETURN, "", t0)
    reader.process_event(_KEYUP,   _K_RETURN, "", t0 + 0.1)
    assert reader.get_key() == "OK"
    assert reader.get_key() is None


def test_pygame_long_ok_emits_long_ok():
    reader = _make_pygame_reader()
    t0 = 1000.0
    reader.process_event(_KEYDOWN, _K_RETURN, "", t0)
    reader.process_event(_KEYUP,   _K_RETURN, "", t0 + 0.6)
    assert reader.get_key() == "LONG_OK"
    assert reader.get_key() is None
```

- [ ] **Step 2: Run to verify it fails**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_input_long_press.py::test_pygame_long_ok_emits_long_ok -v
```

Expected: `AttributeError` — `_process_pygame_event` does not exist.

- [ ] **Step 3: Refactor `keyboard_input.py`**

```python
# flint/input/keyboard_input.py
import time
from flint.input.base import Input

try:
    import pygame
    _PYGAME_KEY_MAP = {
        pygame.K_UP:        "UP",
        pygame.K_DOWN:      "DOWN",
        pygame.K_LEFT:      "LEFT",
        pygame.K_RIGHT:     "RIGHT",
        pygame.K_RETURN:    "OK",
        pygame.K_BACKSPACE: "BACKSPACE",
        pygame.K_ESCAPE:    "BACK",
        pygame.K_TAB:       "TAB",
        pygame.K_F1:        "KEY1",
        pygame.K_F2:        "KEY2",
        pygame.K_F3:        "KEY3",
        pygame.K_F4:        "KEY4",
        pygame.K_F5:        "KEY5",
    }
    _KEYDOWN = pygame.KEYDOWN
    _KEYUP   = pygame.KEYUP
except ImportError:
    _PYGAME_KEY_MAP = {}
    _KEYDOWN = 768
    _KEYUP   = 769


_REPEAT_KEYS = {"UP", "DOWN"}
_LONG_PRESS_KEYS = {"OK"}
_LONG_PRESS_THRESHOLD = 0.5  # seconds
_REPEAT_DELAY_MS = 400
_REPEAT_INTERVAL_MS = 80


def _process_pygame_event(
    pending: list,
    pressed: set,
    press_times: dict,
    event_type: int,
    key: int,
    unicode_: str,
    now: float,
) -> None:
    if event_type == _KEYUP:
        pressed.discard(key)
        mapped = _PYGAME_KEY_MAP.get(key)
        if mapped and mapped in _LONG_PRESS_KEYS:
            pressed_at = press_times.pop(key, now)
            if now - pressed_at >= _LONG_PRESS_THRESHOLD:
                pending.append(f"LONG_{mapped}")
        else:
            press_times.pop(key, None)
        return

    if event_type != _KEYDOWN:
        return

    is_repeat = key in pressed
    pressed.add(key)

    mapped = _PYGAME_KEY_MAP.get(key)
    if mapped:
        if mapped in _LONG_PRESS_KEYS:
            if not is_repeat:
                press_times[key] = now
            # do NOT emit on key-down for long-press keys; wait for key-up
        elif is_repeat and mapped not in _REPEAT_KEYS:
            pass  # suppress non-repeat-eligible repeats
        else:
            pending.append(mapped)
    elif not is_repeat and unicode_ and unicode_.isprintable():
        pending.append(unicode_)


class KeyboardInput(Input):
    """Reads pygame keyboard events for emulator mode."""

    def __init__(self):
        self._pending: list[str] = []
        self._pressed: set[int] = set()
        self._press_times: dict[int, float] = {}
        try:
            import pygame
            pygame.key.set_repeat(_REPEAT_DELAY_MS, _REPEAT_INTERVAL_MS)
        except Exception:
            pass

    def get_key(self) -> str | None:
        try:
            import pygame
        except ImportError:
            return None

        for event in pygame.event.get((pygame.KEYDOWN, pygame.KEYUP)):
            _process_pygame_event(
                self._pending, self._pressed, self._press_times,
                event.type, event.key, getattr(event, "unicode", ""), time.monotonic()
            )

        if self._pending:
            return self._pending.pop(0)
        return None
```

- [ ] **Step 4: Run long press tests**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_input_long_press.py -v
```

Expected: all 6 tests PASS.

- [ ] **Step 5: Run full suite**

```bash
make test
```

Expected: all tests PASS.

- [ ] **Step 6: Commit**

```bash
git add flint/input/keyboard_input.py tests/test_input_long_press.py
git commit -m "feat(input): add LONG_OK long-press support to pygame keyboard input"
```

---

## Task 3: Extend `FileBrowserScreen`

**Files:**
- Modify: `flint/ui/screens/file_browser_screen.py`
- Modify: `tests/test_file_browser_screen.py`

- [ ] **Step 1: Write the failing tests**

Append to `tests/test_file_browser_screen.py`:

```python
def test_focused_entry_returns_current_entry(tmp_tree):
    screen, _ = _make_browser(tmp_tree)
    # First entry is ".."
    entry = screen.focused_entry
    assert entry is not None
    assert entry.name == ".."


def test_focused_entry_returns_none_on_empty_dir(tmp_path):
    screen, _ = _make_browser(tmp_path)
    # tmp_path is empty and is root, so no ".." either
    assert screen.focused_entry is None


def test_key1_returns_action_in_file_mode(tmp_tree):
    screen, _ = _make_browser(tmp_tree, mode="file")
    result = screen.on_key("KEY1")
    assert result == "ACTION"


def test_long_ok_returns_action(tmp_tree):
    screen, _ = _make_browser(tmp_tree, mode="file")
    result = screen.on_key("LONG_OK")
    assert result == "ACTION"


def test_key1_returns_action_in_dir_mode(tmp_tree):
    # Previously KEY1 called on_select in dir mode; now it returns "ACTION"
    screen, selected = _make_browser(tmp_tree, mode="dir")
    result = screen.on_key("KEY1")
    assert result == "ACTION"
    assert selected == []  # on_select NOT called — caller decides what to do
```

- [ ] **Step 2: Run to verify they fail**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_file_browser_screen.py::test_focused_entry_returns_current_entry tests/test_file_browser_screen.py::test_long_ok_returns_action -v
```

Expected: `AttributeError: 'FileBrowserScreen' object has no attribute 'focused_entry'`.

- [ ] **Step 3: Apply changes to `FileBrowserScreen`**

Add `focused_entry` property and update `on_key` to handle `KEY1` and `LONG_OK` uniformly. Replace the existing `on_key` and add the property:

```python
    @property
    def focused_entry(self) -> "_Entry | None":
        if not self._entries:
            return None
        return self._entries[self._focus.index]

    def on_key(self, key: str) -> str | None:
        if key == "UP":
            self._focus.move_prev()
            self._clamp_scroll()
            return None
        if key == "DOWN":
            self._focus.move_next()
            self._clamp_scroll()
            return None
        if key == "OK":
            return self._handle_ok()
        if key == "BACK":
            return self._handle_back()
        if key in ("KEY1", "LONG_OK"):
            return "ACTION"
        return None
```

Also update the `render` key hints to remove the old `KEY1` dir-mode hint (the tool will provide its own hints):

```python
        hints = [("▲▼", "Scroll"), ("OK", "Open"), ("BACK", "Back")]
        render_key_hints(draw, img, hints=hints)
```

- [ ] **Step 4: Run the new tests**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_file_browser_screen.py -v
```

Expected: all tests PASS (including the 5 new ones).

- [ ] **Step 5: Run full suite**

```bash
make test
```

Expected: all tests PASS.

- [ ] **Step 6: Commit**

```bash
git add flint/ui/screens/file_browser_screen.py tests/test_file_browser_screen.py
git commit -m "feat(ui): extend FileBrowserScreen with focused_entry and ACTION signal"
```

---

## Task 4: `FileManagerTool` — skeleton + BROWSE state

**Files:**
- Create: `tools/system/file_manager.py`
- Create: `tests/test_file_manager.py`

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_file_manager.py
import os
os.environ["FLINT_MOCK_HAL"] = "1"

import pytest
from pathlib import Path
from PIL import Image

from flint.core.context import FlintContext
from flint.display.config import ScaledDraw
from flint.hal.factory import get_hal
from flint.ui.theme import Theme


def _make_ctx():
    return FlintContext(hal=get_hal())


def _render(tool, ctx=None):
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img, Theme())
    return img


def test_tool_has_required_attributes():
    from tools.system.file_manager import FileManagerTool
    t = FileManagerTool()
    assert t.id == "file_manager"
    assert t.name == "File Manager"
    assert t.category == "System"


def test_init_creates_browser(tmp_path):
    from tools.system.file_manager import FileManagerTool, _State
    t = FileManagerTool()
    ctx = _make_ctx()
    t._root = tmp_path  # override root for test isolation
    t.init(ctx)
    assert t._state == _State.BROWSE
    assert t._browser is not None


def test_back_in_browse_returns_back(tmp_path):
    from tools.system.file_manager import FileManagerTool
    t = FileManagerTool()
    ctx = _make_ctx()
    t._root = tmp_path
    t.init(ctx)
    result = t.on_key(ctx, "BACK")
    assert result == "BACK"


def test_render_browse_does_not_raise(tmp_path):
    from tools.system.file_manager import FileManagerTool
    t = FileManagerTool()
    ctx = _make_ctx()
    t._root = tmp_path
    t.init(ctx)
    _render(t, ctx)  # must not raise


def test_deinit_is_idempotent(tmp_path):
    from tools.system.file_manager import FileManagerTool
    t = FileManagerTool()
    ctx = _make_ctx()
    t._root = tmp_path
    t.init(ctx)
    t.deinit(ctx)
    t.deinit(ctx)  # must not raise
```

- [ ] **Step 2: Run to verify they fail**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_file_manager.py -v
```

Expected: `ModuleNotFoundError: No module named 'tools.system.file_manager'`.

- [ ] **Step 3: Create skeleton `FileManagerTool`**

```python
# tools/system/file_manager.py
from __future__ import annotations

from enum import Enum, auto
from pathlib import Path
from typing import TYPE_CHECKING

from PIL import Image

from flint.core.tool import flint_tool
from flint.display.config import ScaledDraw
from flint.ui.screens.file_browser_screen import FileBrowserScreen

if TYPE_CHECKING:
    from flint.core.context import FlintContext
    from flint.ui.theme import Theme


class _State(Enum):
    BROWSE = auto()
    ACTION_MENU = auto()
    RENAME = auto()
    MOVE = auto()
    DETAILS = auto()
    EDITOR = auto()


@flint_tool
class FileManagerTool:
    id = "file_manager"
    name = "File Manager"
    category = "System"
    icon = chr(0xF07C)  # fa-folder-open

    def __init__(self) -> None:
        self._root: Path = Path.home()
        self._state: _State = _State.BROWSE
        self._browser: FileBrowserScreen | None = None
        self._ctx: FlintContext | None = None

    def init(self, ctx: FlintContext) -> None:
        self._ctx = ctx
        self._state = _State.BROWSE
        self._browser = FileBrowserScreen(
            root=self._root,
            title="FILE MANAGER",
        )

    def deinit(self, ctx: FlintContext) -> None:
        self._browser = None
        self._state = _State.BROWSE

    def on_key(self, ctx: FlintContext, key: str) -> str | None:
        if self._state == _State.BROWSE:
            return self._on_key_browse(ctx, key)
        return None

    def _on_key_browse(self, ctx: FlintContext, key: str) -> str | None:
        assert self._browser is not None
        if key == "BACK":
            result = self._browser.on_key("BACK")
            if result == "BACK":
                return "BACK"
            return None
        result = self._browser.on_key(key)
        if result == "ACTION":
            self._enter_action_menu()
        elif key == "OK" and self._browser.focused_entry and not self._browser.focused_entry.is_dir:
            self._enter_action_menu()
        return None

    def _enter_action_menu(self) -> None:
        self._state = _State.ACTION_MENU

    def render(self, draw: ScaledDraw, img: Image.Image, theme: Theme = None) -> None:
        from flint.ui.theme import Theme as _Theme
        t = theme or _Theme()
        if self._state == _State.BROWSE:
            assert self._browser is not None
            self._browser.render(draw, img, t)
```

- [ ] **Step 4: Run tests**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_file_manager.py -v
```

Expected: all 5 tests PASS.

- [ ] **Step 5: Run full suite**

```bash
make test
```

Expected: all tests PASS.

- [ ] **Step 6: Commit**

```bash
git add tools/system/file_manager.py tests/test_file_manager.py
git commit -m "feat(system): add FileManagerTool skeleton with BROWSE state"
```

---

## Task 5: ACTION_MENU state

**Files:**
- Modify: `tools/system/file_manager.py`
- Modify: `tests/test_file_manager.py`

- [ ] **Step 1: Write the failing tests**

Append to `tests/test_file_manager.py`:

```python
def test_ok_on_file_enters_action_menu(tmp_path):
    from tools.system.file_manager import FileManagerTool, _State
    (tmp_path / "hello.txt").write_text("hi")
    t = FileManagerTool()
    ctx = _make_ctx()
    t._root = tmp_path
    t.init(ctx)
    # navigate to file (it's after ".." in the list)
    t.on_key(ctx, "DOWN")   # move to hello.txt
    t.on_key(ctx, "OK")
    assert t._state == _State.ACTION_MENU


def test_action_signal_enters_action_menu(tmp_path):
    from tools.system.file_manager import FileManagerTool, _State
    t = FileManagerTool()
    ctx = _make_ctx()
    t._root = tmp_path
    t.init(ctx)
    t.on_key(ctx, "KEY1")
    assert t._state == _State.ACTION_MENU


def test_back_in_action_menu_returns_to_browse(tmp_path):
    from tools.system.file_manager import FileManagerTool, _State
    t = FileManagerTool()
    ctx = _make_ctx()
    t._root = tmp_path
    t.init(ctx)
    t.on_key(ctx, "KEY1")
    assert t._state == _State.ACTION_MENU
    t.on_key(ctx, "BACK")
    assert t._state == _State.BROWSE


def test_action_menu_for_dir_excludes_open_edit(tmp_path):
    from tools.system.file_manager import FileManagerTool
    (tmp_path / "subdir").mkdir()
    t = FileManagerTool()
    ctx = _make_ctx()
    t._root = tmp_path
    t.init(ctx)
    t.on_key(ctx, "DOWN")   # focus subdir
    t.on_key(ctx, "KEY1")
    assert "Open/Edit" not in t._action_items


def test_action_menu_for_file_includes_open_edit(tmp_path):
    from tools.system.file_manager import FileManagerTool
    (tmp_path / "hello.txt").write_text("hi")
    t = FileManagerTool()
    ctx = _make_ctx()
    t._root = tmp_path
    t.init(ctx)
    t.on_key(ctx, "DOWN")   # focus hello.txt
    t.on_key(ctx, "KEY1")
    assert "Open/Edit" in t._action_items


def test_render_action_menu_does_not_raise(tmp_path):
    from tools.system.file_manager import FileManagerTool
    t = FileManagerTool()
    ctx = _make_ctx()
    t._root = tmp_path
    t.init(ctx)
    t.on_key(ctx, "KEY1")
    _render(t, ctx)  # must not raise
```

- [ ] **Step 2: Run to verify they fail**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_file_manager.py::test_ok_on_file_enters_action_menu tests/test_file_manager.py::test_action_menu_for_file_includes_open_edit -v
```

Expected: `AttributeError: 'FileManagerTool' object has no attribute '_action_items'`.

- [ ] **Step 3: Implement ACTION_MENU in `FileManagerTool`**

Add the following imports at the top of `tools/system/file_manager.py`:

```python
from flint.display.config import _default_font
from flint.display.theme import (
    BG_ELEVATED, CYAN_500, STONE_700, TEXT_INVERSE, TEXT_MUTED, TEXT_PRIMARY,
    TEXT_SIZE, VOID,
)
from flint.ui.focus import FocusRing
from flint.ui.key_hints import render_key_hints, HINT_H
from flint.ui.primitives import draw_tool_header, HEADER_H
```

Add to `FileManagerTool.__init__`:

```python
        self._action_items: list[str] = []
        self._action_focus: FocusRing = FocusRing(1)
```

Add/update these methods:

```python
    def _enter_action_menu(self) -> None:
        entry = self._browser.focused_entry if self._browser else None
        is_dir = entry.is_dir if entry else True
        if is_dir:
            self._action_items = ["Rename", "Move", "Details", "Delete"]
        else:
            self._action_items = ["Open/Edit", "Rename", "Move", "Details", "Delete"]
        self._action_focus = FocusRing(len(self._action_items))
        self._state = _State.ACTION_MENU

    def _on_key_action_menu(self, ctx: FlintContext, key: str) -> str | None:
        if key == "BACK":
            self._state = _State.BROWSE
            return None
        if key == "UP":
            self._action_focus.move_prev()
            return None
        if key == "DOWN":
            self._action_focus.move_next()
            return None
        if key == "OK":
            action = self._action_items[self._action_focus.index]
            self._dispatch_action(ctx, action)
        return None

    def _dispatch_action(self, ctx: FlintContext, action: str) -> None:
        if action == "Rename":
            self._state = _State.RENAME
        elif action == "Move":
            self._state = _State.MOVE
        elif action == "Details":
            self._state = _State.DETAILS
        elif action == "Delete":
            self._state = _State.BROWSE  # placeholder — Task 7 fills this
        elif action == "Open/Edit":
            self._state = _State.EDITOR

    def _render_action_menu(self, draw: ScaledDraw, img: Image.Image, theme) -> None:
        w, h = img.width, img.height
        pad_x, pad_y = 40, 30
        box_x0, box_y0 = pad_x, pad_y
        box_x1, box_y1 = w - pad_x, h - pad_y

        draw.rectangle([0, 0, w, h], fill=VOID)
        draw.rectangle([box_x0, box_y0, box_x1, box_y1], fill=BG_ELEVATED)
        draw.rectangle([box_x0, box_y0, box_x1, box_y1], outline=STONE_700, width=1)

        font = _default_font(TEXT_SIZE["sm"])
        draw.text((box_x0 + 8, box_y0 + 4), "ACTIONS", fill=CYAN_500, font=font)
        draw.line([(box_x0, box_y0 + 16), (box_x1, box_y0 + 16)], fill=STONE_700, width=1)

        row_h = TEXT_SIZE["sm"] + 4
        y = box_y0 + 20
        for i, item in enumerate(self._action_items):
            focused = self._action_focus.is_focused(i)
            if focused:
                draw.rectangle([box_x0 + 2, y - 1, box_x1 - 2, y + row_h - 1], fill=CYAN_500)
            draw.text(
                (box_x0 + 8, y),
                item,
                font=font,
                fill=TEXT_INVERSE if focused else TEXT_PRIMARY,
            )
            y += row_h

        render_key_hints(draw, img, hints=[("▲▼", "Select"), ("OK", "Confirm"), ("BACK", "Cancel")])
```

Update `on_key`:

```python
    def on_key(self, ctx: FlintContext, key: str) -> str | None:
        if self._state == _State.BROWSE:
            return self._on_key_browse(ctx, key)
        if self._state == _State.ACTION_MENU:
            return self._on_key_action_menu(ctx, key)
        return None
```

Update `render`:

```python
    def render(self, draw: ScaledDraw, img: Image.Image, theme=None) -> None:
        from flint.ui.theme import Theme as _Theme
        t = theme or _Theme()
        if self._state == _State.BROWSE:
            assert self._browser is not None
            self._browser.render(draw, img, t)
        elif self._state == _State.ACTION_MENU:
            assert self._browser is not None
            self._browser.render(draw, img, t)
            self._render_action_menu(draw, img, t)
```

- [ ] **Step 4: Run tests**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_file_manager.py -v
```

Expected: all tests PASS.

- [ ] **Step 5: Run full suite**

```bash
make test
```

Expected: all tests PASS.

- [ ] **Step 6: Commit**

```bash
git add tools/system/file_manager.py tests/test_file_manager.py
git commit -m "feat(file-manager): implement ACTION_MENU state with action list overlay"
```

---

## Task 6: RENAME state

**Files:**
- Modify: `tools/system/file_manager.py`
- Modify: `tests/test_file_manager.py`

- [ ] **Step 1: Write the failing tests**

Append to `tests/test_file_manager.py`:

```python
def _enter_rename(tmp_path, filename="hello.txt"):
    from tools.system.file_manager import FileManagerTool, _State
    (tmp_path / filename).write_text("content")
    t = FileManagerTool()
    ctx = _make_ctx()
    t._root = tmp_path
    t.init(ctx)
    t.on_key(ctx, "DOWN")   # focus file
    t.on_key(ctx, "KEY1")   # action menu
    # select Rename (index 1 — Open/Edit is 0)
    t.on_key(ctx, "DOWN")
    t.on_key(ctx, "OK")
    assert t._state == _State.RENAME
    return t, ctx, tmp_path


def test_rename_enters_rename_state(tmp_path):
    _enter_rename(tmp_path)


def test_rename_ok_renames_file(tmp_path):
    from tools.system.file_manager import _State
    t, ctx, root = _enter_rename(tmp_path)
    # editor pre-filled with "hello.txt"; commit as-is
    result = t.on_key(ctx, "OK")
    assert t._state == _State.BROWSE


def test_rename_actually_renames_on_disk(tmp_path):
    from tools.system.file_manager import _State
    t, ctx, root = _enter_rename(tmp_path, "old.txt")
    # clear the editor and type new name
    editor = t._rename_editor
    for _ in range(len("old.txt")):
        editor.on_key("BACKSPACE")
    for ch in "new.txt":
        editor.on_key(ch)
    t.on_key(ctx, "OK")
    assert (root / "new.txt").exists()
    assert not (root / "old.txt").exists()


def test_rename_back_cancels(tmp_path):
    from tools.system.file_manager import _State
    t, ctx, root = _enter_rename(tmp_path)
    t.on_key(ctx, "BACK")
    assert t._state == _State.BROWSE
    assert (root / "hello.txt").exists()


def test_rename_empty_name_shows_error(tmp_path):
    t, ctx, root = _enter_rename(tmp_path)
    editor = t._rename_editor
    for _ in range(len("hello.txt")):
        editor.on_key("BACKSPACE")
    t.on_key(ctx, "OK")
    assert t._error is not None
    assert "empty" in t._error.lower()


def test_rename_render_does_not_raise(tmp_path):
    t, ctx, _ = _enter_rename(tmp_path)
    _render(t, ctx)
```

- [ ] **Step 2: Run to verify they fail**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_file_manager.py::test_rename_enters_rename_state -v
```

Expected: state stays `ACTION_MENU` — `_dispatch_action` sets RENAME but rendering and on_key not implemented.

- [ ] **Step 3: Implement RENAME state**

Add imports to `tools/system/file_manager.py`:

```python
from flint.ui.widgets.string_editor import StringEditor
from flint.display.config import DISPLAY_WIDTH, DISPLAY_HEIGHT
```

Add to `__init__`:

```python
        self._rename_editor: StringEditor | None = None
        self._rename_target: Path | None = None
        self._error: str | None = None
```

Update `_dispatch_action`:

```python
    def _dispatch_action(self, ctx: FlintContext, action: str) -> None:
        entry = self._browser.focused_entry if self._browser else None
        if action == "Rename" and entry:
            self._rename_target = entry.path
            self._rename_editor = StringEditor(entry.name)
            self._state = _State.RENAME
        elif action == "Move":
            self._state = _State.MOVE
        elif action == "Details":
            self._state = _State.DETAILS
        elif action == "Delete":
            self._state = _State.BROWSE  # placeholder — Task 7
        elif action == "Open/Edit":
            self._state = _State.EDITOR
```

Add `_on_key_rename`:

```python
    def _on_key_rename(self, ctx: FlintContext, key: str) -> str | None:
        assert self._rename_editor is not None
        if key == "BACK":
            self._rename_editor = None
            self._rename_target = None
            self._state = _State.BROWSE
            return None
        if key == "OK":
            new_name = self._rename_editor.value.strip()
            if not new_name:
                self._error = "Name cannot be empty"
                return None
            assert self._rename_target is not None
            new_path = self._rename_target.parent / new_name
            try:
                self._rename_target.rename(new_path)
            except OSError as exc:
                self._error = str(exc)
                return None
            self._rename_editor = None
            self._rename_target = None
            self._state = _State.BROWSE
            if self._browser:
                self._browser._cwd = self._browser._cwd  # trigger reload
                self._browser._load_entries()
            return None
        result = self._rename_editor.on_key(key)
        return None
```

Add `_render_rename`:

```python
    def _render_rename(self, draw: ScaledDraw, img: Image.Image, theme) -> None:
        assert self._rename_editor is not None
        w, h = img.width, img.height
        pad_x, pad_y = 30, 45
        box_x0, box_y0 = pad_x, pad_y
        box_x1, box_y1 = w - pad_x, h - pad_y

        from flint.display.theme import BG_ELEVATED, CYAN_500, STONE_700, TEXT_PRIMARY, TEXT_SIZE
        from flint.display.config import _default_font

        draw.rectangle([0, 0, w, h], fill=VOID)
        draw.rectangle([box_x0, box_y0, box_x1, box_y1], fill=BG_ELEVATED)
        draw.rectangle([box_x0, box_y0, box_x1, box_y1], outline=STONE_700, width=1)

        font = _default_font(TEXT_SIZE["sm"])
        draw.text((box_x0 + 8, box_y0 + 4), "RENAME", fill=CYAN_500, font=font)
        draw.line([(box_x0, box_y0 + 16), (box_x1, box_y0 + 16)], fill=STONE_700, width=1)
        draw.text((box_x0 + 8, box_y0 + 22), self._rename_editor.display, fill=TEXT_PRIMARY, font=font)

        render_key_hints(draw, img, hints=[("◄►", "Cursor"), ("▲▼", "Char"), ("OK", "Save"), ("BACK", "Cancel")])
```

Update `on_key`:

```python
    def on_key(self, ctx: FlintContext, key: str) -> str | None:
        if self._state == _State.BROWSE:
            return self._on_key_browse(ctx, key)
        if self._state == _State.ACTION_MENU:
            return self._on_key_action_menu(ctx, key)
        if self._state == _State.RENAME:
            return self._on_key_rename(ctx, key)
        return None
```

Update `render`:

```python
    def render(self, draw: ScaledDraw, img: Image.Image, theme=None) -> None:
        from flint.ui.theme import Theme as _Theme
        t = theme or _Theme()
        if self._state == _State.BROWSE:
            assert self._browser is not None
            self._browser.render(draw, img, t)
        elif self._state == _State.ACTION_MENU:
            assert self._browser is not None
            self._browser.render(draw, img, t)
            self._render_action_menu(draw, img, t)
        elif self._state == _State.RENAME:
            assert self._browser is not None
            self._browser.render(draw, img, t)
            self._render_rename(draw, img, t)
```

- [ ] **Step 4: Run tests**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_file_manager.py -v
```

Expected: all tests PASS.

- [ ] **Step 5: Run full suite**

```bash
make test
```

Expected: all tests PASS.

- [ ] **Step 6: Commit**

```bash
git add tools/system/file_manager.py tests/test_file_manager.py
git commit -m "feat(file-manager): implement RENAME state with StringEditor"
```

---

## Task 7: DELETE state (Modal confirmation)

**Files:**
- Modify: `tools/system/file_manager.py`
- Modify: `tests/test_file_manager.py`

- [ ] **Step 1: Write the failing tests**

Append to `tests/test_file_manager.py`:

```python
def _enter_delete(tmp_path, is_dir=False):
    from tools.system.file_manager import FileManagerTool, _State
    if is_dir:
        (tmp_path / "subdir").mkdir()
    else:
        (tmp_path / "hello.txt").write_text("content")
    t = FileManagerTool()
    ctx = _make_ctx()
    t._root = tmp_path
    t.init(ctx)
    t.on_key(ctx, "DOWN")    # focus item
    t.on_key(ctx, "KEY1")    # action menu
    # Delete is last item; navigate to it
    for _ in range(len(t._action_items) - 1):
        t.on_key(ctx, "DOWN")
    t.on_key(ctx, "OK")      # select Delete
    return t, ctx, tmp_path


def test_delete_shows_modal(tmp_path):
    from tools.system.file_manager import _State
    t, ctx, _ = _enter_delete(tmp_path)
    assert t._modal is not None and t._modal.active


def test_delete_confirmed_removes_file(tmp_path):
    from tools.system.file_manager import _State
    t, ctx, root = _enter_delete(tmp_path)
    t.on_key(ctx, "OK")   # confirm YES
    assert not (root / "hello.txt").exists()
    assert t._state == _State.BROWSE


def test_delete_cancelled_keeps_file(tmp_path):
    from tools.system.file_manager import _State
    t, ctx, root = _enter_delete(tmp_path)
    t.on_key(ctx, "BACK")   # cancel
    assert (root / "hello.txt").exists()
    assert t._state == _State.BROWSE


def test_delete_non_empty_dir_shows_error(tmp_path):
    from tools.system.file_manager import FileManagerTool, _State
    outer = tmp_path / "outer"
    outer.mkdir()
    (outer / "file.txt").write_text("x")
    t = FileManagerTool()
    ctx = _make_ctx()
    t._root = tmp_path
    t.init(ctx)
    t.on_key(ctx, "DOWN")    # focus outer
    t.on_key(ctx, "KEY1")
    for _ in range(len(t._action_items) - 1):
        t.on_key(ctx, "DOWN")
    t.on_key(ctx, "OK")      # select Delete
    t.on_key(ctx, "OK")      # confirm
    assert t._error is not None
    assert "not empty" in t._error.lower()


def test_delete_render_with_modal_does_not_raise(tmp_path):
    t, ctx, _ = _enter_delete(tmp_path)
    _render(t, ctx)
```

- [ ] **Step 2: Run to verify they fail**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_file_manager.py::test_delete_shows_modal -v
```

Expected: `AttributeError: 'FileManagerTool' object has no attribute '_modal'`.

- [ ] **Step 3: Implement DELETE in `FileManagerTool`**

Add import:

```python
from flint.ui.widgets.modal import Modal
```

Add to `__init__`:

```python
        self._modal: Modal | None = None
        self._delete_target: Path | None = None
```

Update `_dispatch_action` — replace the Delete placeholder:

```python
        elif action == "Delete" and entry:
            self._delete_target = entry.path
            label = entry.name + ("/" if entry.is_dir else "")
            self._modal = Modal(
                "DELETE",
                f"Delete {label}?\nThis cannot be undone.",
                confirm="YES",
                cancel="NO",
                on_result=self._on_delete_result,
            )
```

Add `_on_delete_result`:

```python
    def _on_delete_result(self, confirmed: bool) -> None:
        self._modal = None
        if not confirmed or self._delete_target is None:
            self._delete_target = None
            self._state = _State.BROWSE
            return
        target = self._delete_target
        self._delete_target = None
        try:
            if target.is_dir():
                target.rmdir()
            else:
                target.unlink()
        except OSError as exc:
            msg = str(exc)
            if "Directory not empty" in msg or exc.errno == 39:
                self._error = "Directory not empty"
            else:
                self._error = msg
        if self._browser:
            self._browser._load_entries()
        self._state = _State.BROWSE
```

Update `on_key` to intercept modal first:

```python
    def on_key(self, ctx: FlintContext, key: str) -> str | None:
        if self._modal and self._modal.active:
            self._modal.on_key(key)
            return None
        if self._state == _State.BROWSE:
            return self._on_key_browse(ctx, key)
        if self._state == _State.ACTION_MENU:
            return self._on_key_action_menu(ctx, key)
        if self._state == _State.RENAME:
            return self._on_key_rename(ctx, key)
        return None
```

Update `render` to draw modal overlay last:

```python
    def render(self, draw: ScaledDraw, img: Image.Image, theme=None) -> None:
        from flint.ui.theme import Theme as _Theme
        t = theme or _Theme()
        if self._state == _State.BROWSE:
            assert self._browser is not None
            self._browser.render(draw, img, t)
        elif self._state == _State.ACTION_MENU:
            assert self._browser is not None
            self._browser.render(draw, img, t)
            self._render_action_menu(draw, img, t)
        elif self._state == _State.RENAME:
            assert self._browser is not None
            self._browser.render(draw, img, t)
            self._render_rename(draw, img, t)

        if self._modal and self._modal.active:
            self._modal.render(draw, img)
        elif self._error:
            from flint.ui.primitives import draw_alert
            draw_alert(img, (0, 0, img.width, 16), self._error, variant="error")
```

Add a key to clear errors in `_on_key_browse` (any key clears error):

```python
    def _on_key_browse(self, ctx: FlintContext, key: str) -> str | None:
        if self._error:
            self._error = None
            return None
        ...  # rest unchanged
```

- [ ] **Step 4: Run tests**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_file_manager.py -v
```

Expected: all tests PASS.

- [ ] **Step 5: Run full suite**

```bash
make test
```

Expected: all tests PASS.

- [ ] **Step 6: Commit**

```bash
git add tools/system/file_manager.py tests/test_file_manager.py
git commit -m "feat(file-manager): implement DELETE state with Modal confirmation"
```

---

## Task 8: MOVE state

**Files:**
- Modify: `tools/system/file_manager.py`
- Modify: `tests/test_file_manager.py`

- [ ] **Step 1: Write the failing tests**

Append to `tests/test_file_manager.py`:

```python
def test_move_enters_move_state(tmp_path):
    from tools.system.file_manager import FileManagerTool, _State
    (tmp_path / "hello.txt").write_text("content")
    t = FileManagerTool()
    ctx = _make_ctx()
    t._root = tmp_path
    t.init(ctx)
    t.on_key(ctx, "DOWN")
    t.on_key(ctx, "KEY1")
    # Move is index 2 for files (Open/Edit=0, Rename=1, Move=2)
    t.on_key(ctx, "DOWN")
    t.on_key(ctx, "DOWN")
    t.on_key(ctx, "OK")
    assert t._state == _State.MOVE


def test_move_key1_moves_file(tmp_path):
    from tools.system.file_manager import FileManagerTool, _State
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "hello.txt").write_text("content")
    dest = tmp_path / "dest"
    dest.mkdir()
    t = FileManagerTool()
    ctx = _make_ctx()
    t._root = tmp_path / "src"
    t.init(ctx)
    t.on_key(ctx, "DOWN")   # focus hello.txt
    t.on_key(ctx, "KEY1")
    t.on_key(ctx, "DOWN")
    t.on_key(ctx, "DOWN")
    t.on_key(ctx, "OK")     # enter MOVE
    # _move_browser is now showing tmp_path/src root; navigate to dest
    # Simulate selecting dest by directly setting it:
    t._move_browser._cwd = dest
    t._move_browser._load_entries()
    t.on_key(ctx, "KEY1")   # "Move here"
    assert (dest / "hello.txt").exists()
    assert not (tmp_path / "src" / "hello.txt").exists()
    assert t._state == _State.BROWSE


def test_move_back_cancels(tmp_path):
    from tools.system.file_manager import FileManagerTool, _State
    (tmp_path / "hello.txt").write_text("content")
    t = FileManagerTool()
    ctx = _make_ctx()
    t._root = tmp_path
    t.init(ctx)
    t.on_key(ctx, "DOWN")
    t.on_key(ctx, "KEY1")
    t.on_key(ctx, "DOWN")
    t.on_key(ctx, "DOWN")
    t.on_key(ctx, "OK")
    t.on_key(ctx, "BACK")
    assert t._state == _State.BROWSE
    assert (tmp_path / "hello.txt").exists()


def test_move_render_does_not_raise(tmp_path):
    from tools.system.file_manager import FileManagerTool, _State
    (tmp_path / "hello.txt").write_text("content")
    t = FileManagerTool()
    ctx = _make_ctx()
    t._root = tmp_path
    t.init(ctx)
    t.on_key(ctx, "DOWN")
    t.on_key(ctx, "KEY1")
    t.on_key(ctx, "DOWN")
    t.on_key(ctx, "DOWN")
    t.on_key(ctx, "OK")
    _render(t, ctx)
```

- [ ] **Step 2: Run to verify they fail**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_file_manager.py::test_move_enters_move_state -v
```

Expected: state stays BROWSE — MOVE not implemented yet.

- [ ] **Step 3: Implement MOVE state**

Add to `__init__`:

```python
        self._move_browser: FileBrowserScreen | None = None
        self._move_target: Path | None = None
```

Update `_dispatch_action` — replace the Move stub:

```python
        elif action == "Move" and entry:
            self._move_target = entry.path
            self._move_browser = FileBrowserScreen(
                root=self._browser._cwd if self._browser else Path.home(),
                title=f"MOVE: {entry.name}",
                mode="dir",
            )
            self._state = _State.MOVE
```

Add `_on_key_move`:

```python
    def _on_key_move(self, ctx: FlintContext, key: str) -> str | None:
        assert self._move_browser is not None
        if key == "BACK":
            self._move_browser = None
            self._move_target = None
            self._state = _State.BROWSE
            return None
        if key in ("KEY1", "ACTION"):
            dest_dir = self._move_browser._cwd
            assert self._move_target is not None
            new_path = dest_dir / self._move_target.name
            try:
                self._move_target.rename(new_path)
            except OSError as exc:
                import errno
                if exc.errno == errno.EXDEV:
                    self._error = "Cannot move across devices"
                else:
                    self._error = str(exc)
            self._move_browser = None
            self._move_target = None
            self._state = _State.BROWSE
            if self._browser:
                self._browser._load_entries()
            return None
        self._move_browser.on_key(key)
        return None
```

Update `on_key`:

```python
        if self._state == _State.MOVE:
            return self._on_key_move(ctx, key)
```

Update `render` — add MOVE branch:

```python
        elif self._state == _State.MOVE:
            assert self._move_browser is not None
            self._move_browser.render(draw, img, t)
            render_key_hints(draw, img, hints=[("▲▼", "Scroll"), ("OK", "Enter"), ("KEY1", "Move here"), ("BACK", "Cancel")])
```

- [ ] **Step 4: Run tests**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_file_manager.py -v
```

Expected: all tests PASS.

- [ ] **Step 5: Run full suite**

```bash
make test
```

Expected: all tests PASS.

- [ ] **Step 6: Commit**

```bash
git add tools/system/file_manager.py tests/test_file_manager.py
git commit -m "feat(file-manager): implement MOVE state with dir picker"
```

---

## Task 9: DETAILS state

**Files:**
- Modify: `tools/system/file_manager.py`
- Modify: `tests/test_file_manager.py`

- [ ] **Step 1: Write the failing tests**

Append to `tests/test_file_manager.py`:

```python
def _enter_details(tmp_path):
    from tools.system.file_manager import FileManagerTool, _State
    (tmp_path / "hello.txt").write_text("content")
    t = FileManagerTool()
    ctx = _make_ctx()
    t._root = tmp_path
    t.init(ctx)
    t.on_key(ctx, "DOWN")
    t.on_key(ctx, "KEY1")
    # Details is index 3 for files
    for _ in range(3):
        t.on_key(ctx, "DOWN")
    t.on_key(ctx, "OK")
    assert t._state == _State.DETAILS
    return t, ctx, tmp_path


def test_details_enters_details_state(tmp_path):
    _enter_details(tmp_path)


def test_details_back_returns_to_browse(tmp_path):
    from tools.system.file_manager import _State
    t, ctx, _ = _enter_details(tmp_path)
    t.on_key(ctx, "BACK")
    assert t._state == _State.BROWSE


def test_details_md5_eventually_populated(tmp_path):
    import time
    t, ctx, root = _enter_details(tmp_path)
    # Wait for background thread (up to 2 seconds)
    deadline = time.time() + 2.0
    while time.time() < deadline and not t._details_ready:
        time.sleep(0.05)
    assert t._details_ready
    assert t._details_md5 is not None
    assert len(t._details_md5) == 32  # MD5 hex digest


def test_details_render_does_not_raise(tmp_path):
    t, ctx, _ = _enter_details(tmp_path)
    _render(t, ctx)
```

- [ ] **Step 2: Run to verify they fail**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_file_manager.py::test_details_enters_details_state -v
```

Expected: state stays BROWSE — DETAILS not dispatched yet.

- [ ] **Step 3: Implement DETAILS state**

Add imports:

```python
import hashlib
import threading
import time
```

Add to `__init__`:

```python
        self._details_path: Path | None = None
        self._details_size: str = ""
        self._details_mtime: str = ""
        self._details_ctime: str = ""
        self._details_md5: str | None = None
        self._details_ready: bool = False
```

Update `_dispatch_action` — replace Details stub:

```python
        elif action == "Details" and entry:
            self._enter_details(entry.path)
```

Add `_enter_details` and `_compute_md5`:

```python
    def _enter_details(self, path: Path) -> None:
        self._details_path = path
        self._details_md5 = None
        self._details_ready = False
        try:
            stat = path.stat()
            size = stat.st_size
            if size < 1024:
                self._details_size = f"{size} B"
            elif size < 1024 * 1024:
                self._details_size = f"{size / 1024:.1f} KB"
            else:
                self._details_size = f"{size / (1024*1024):.1f} MB"
            self._details_mtime = time.strftime("%b %d %H:%M", time.localtime(stat.st_mtime))
            self._details_ctime = time.strftime("%b %d %H:%M", time.localtime(stat.st_ctime))
        except OSError:
            self._details_size = "?"
            self._details_mtime = "?"
            self._details_ctime = "?"
        self._state = _State.DETAILS
        if path.is_file():
            threading.Thread(target=self._compute_md5, args=(path,), daemon=True).start()
        else:
            self._details_md5 = "N/A"
            self._details_ready = True

    def _compute_md5(self, path: Path) -> None:
        try:
            h = hashlib.md5()
            with path.open("rb") as f:
                for chunk in iter(lambda: f.read(65536), b""):
                    h.update(chunk)
            self._details_md5 = h.hexdigest()
        except OSError:
            self._details_md5 = "error"
        self._details_ready = True
```

Add `_on_key_details` and `_render_details`:

```python
    def _on_key_details(self, ctx: FlintContext, key: str) -> str | None:
        if key == "BACK":
            self._state = _State.BROWSE
        return None

    def _render_details(self, draw: ScaledDraw, img: Image.Image, theme) -> None:
        from flint.display.config import _default_font
        from flint.display.theme import TEXT_SIZE, CYAN_500
        from flint.ui.widgets.stat_card import StatCard
        from flint.ui.widgets.stats_grid import StatsGrid

        draw_tool_header(draw, img, "DETAILS")
        w, h = img.width, img.height
        font = _default_font(TEXT_SIZE["sm"])
        name = self._details_path.name if self._details_path else ""
        draw.text((4, HEADER_H + 3), name, fill=CYAN_500, font=font)

        md5_display = (self._details_md5[:8] + "…") if self._details_md5 else "Computing…"

        grid = StatsGrid(cards=[
            StatCard("SIZE",     self._details_size),
            StatCard("MODIFIED", self._details_mtime),
            StatCard("MD5",      md5_display),
            StatCard("CREATED",  self._details_ctime),
        ])
        top = HEADER_H + TEXT_SIZE["sm"] + 8
        grid.render(draw, img, rect=(4, top, w - 8, h - top - HINT_H - 4))

        render_key_hints(draw, img, hints=[("BACK", "Back")])
```

Update `on_key` and `render` to add DETAILS branch:

```python
        if self._state == _State.DETAILS:
            return self._on_key_details(ctx, key)
```

```python
        elif self._state == _State.DETAILS:
            self._render_details(draw, img, t)
```

- [ ] **Step 4: Run tests**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_file_manager.py -v
```

Expected: all tests PASS.

- [ ] **Step 5: Run full suite**

```bash
make test
```

Expected: all tests PASS.

- [ ] **Step 6: Commit**

```bash
git add tools/system/file_manager.py tests/test_file_manager.py
git commit -m "feat(file-manager): implement DETAILS state with MD5 and file metadata"
```

---

## Task 10: EDITOR state

**Files:**
- Modify: `tools/system/file_manager.py`
- Modify: `tests/test_file_manager.py`

- [ ] **Step 1: Write the failing tests**

Append to `tests/test_file_manager.py`:

```python
def _enter_editor(tmp_path, content="line one\nline two\nline three"):
    from tools.system.file_manager import FileManagerTool, _State
    f = tmp_path / "edit_me.txt"
    f.write_text(content)
    t = FileManagerTool()
    ctx = _make_ctx()
    t._root = tmp_path
    t.init(ctx)
    t.on_key(ctx, "DOWN")   # focus edit_me.txt
    t.on_key(ctx, "KEY1")   # action menu
    t.on_key(ctx, "OK")     # Open/Edit (index 0)
    return t, ctx, tmp_path, f


def test_editor_enters_editor_state(tmp_path):
    import time
    from tools.system.file_manager import _State
    t, ctx, _, _ = _enter_editor(tmp_path)
    deadline = time.time() + 2.0
    while time.time() < deadline and not t._lines_ready:
        time.sleep(0.05)
    assert t._state == _State.EDITOR
    assert t._lines_ready


def test_editor_loads_lines(tmp_path):
    import time
    t, ctx, _, _ = _enter_editor(tmp_path, "alpha\nbeta\ngamma")
    deadline = time.time() + 2.0
    while time.time() < deadline and not t._lines_ready:
        time.sleep(0.05)
    assert t._lines == ["alpha", "beta", "gamma"]


def test_editor_binary_file_shows_error(tmp_path):
    from tools.system.file_manager import FileManagerTool, _State
    import time
    f = tmp_path / "bin.dat"
    f.write_bytes(b"hello\x00world")
    t = FileManagerTool()
    ctx = _make_ctx()
    t._root = tmp_path
    t.init(ctx)
    t.on_key(ctx, "DOWN")
    t.on_key(ctx, "KEY1")
    t.on_key(ctx, "OK")
    deadline = time.time() + 2.0
    while time.time() < deadline and not t._lines_ready:
        time.sleep(0.05)
    assert t._editor_error is not None
    assert "binary" in t._editor_error.lower()


def test_editor_truncates_at_500_lines(tmp_path):
    import time
    content = "\n".join(f"line {i}" for i in range(600))
    t, ctx, _, _ = _enter_editor(tmp_path, content)
    deadline = time.time() + 2.0
    while time.time() < deadline and not t._lines_ready:
        time.sleep(0.05)
    assert len(t._lines) == 500
    assert t._editor_truncated


def test_editor_key1_saves(tmp_path):
    import time
    t, ctx, _, f = _enter_editor(tmp_path, "original")
    deadline = time.time() + 2.0
    while time.time() < deadline and not t._lines_ready:
        time.sleep(0.05)
    t._lines[0] = "changed"
    t._editor_dirty = True
    t.on_key(ctx, "KEY1")
    assert f.read_text() == "changed"
    from tools.system.file_manager import _State
    assert t._state == _State.BROWSE


def test_editor_back_with_dirty_shows_modal(tmp_path):
    import time
    t, ctx, _, _ = _enter_editor(tmp_path)
    deadline = time.time() + 2.0
    while time.time() < deadline and not t._lines_ready:
        time.sleep(0.05)
    t._editor_dirty = True
    t.on_key(ctx, "BACK")
    assert t._modal is not None and t._modal.active


def test_editor_back_clean_returns_to_browse(tmp_path):
    import time
    from tools.system.file_manager import _State
    t, ctx, _, _ = _enter_editor(tmp_path)
    deadline = time.time() + 2.0
    while time.time() < deadline and not t._lines_ready:
        time.sleep(0.05)
    t.on_key(ctx, "BACK")
    assert t._state == _State.BROWSE


def test_editor_render_does_not_raise(tmp_path):
    import time
    t, ctx, _, _ = _enter_editor(tmp_path)
    deadline = time.time() + 2.0
    while time.time() < deadline and not t._lines_ready:
        time.sleep(0.05)
    _render(t, ctx)
```

- [ ] **Step 2: Run to verify they fail**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_file_manager.py::test_editor_enters_editor_state -v
```

Expected: `AttributeError` — `_lines_ready` not on tool.

- [ ] **Step 3: Implement EDITOR state**

Add to `__init__`:

```python
        self._editor_path: Path | None = None
        self._lines: list[str] = []
        self._lines_ready: bool = False
        self._editor_dirty: bool = False
        self._editor_error: str | None = None
        self._editor_truncated: bool = False
        self._editor_focus: FocusRing = FocusRing(1)
        self._line_editor: StringEditor | None = None
```

Update `_dispatch_action` — replace Open/Edit stub:

```python
        elif action == "Open/Edit" and entry and not entry.is_dir:
            self._enter_editor_state(entry.path)
```

Add `_enter_editor_state` and `_load_file`:

```python
    def _enter_editor_state(self, path: Path) -> None:
        self._editor_path = path
        self._lines = []
        self._lines_ready = False
        self._editor_dirty = False
        self._editor_error = None
        self._editor_truncated = False
        self._line_editor = None
        self._state = _State.EDITOR
        threading.Thread(target=self._load_file, args=(path,), daemon=True).start()

    def _load_file(self, path: Path) -> None:
        try:
            raw = path.read_bytes()
            if b"\x00" in raw[:512]:
                self._editor_error = "Binary file — cannot edit"
                self._lines_ready = True
                return
            text = raw.decode("utf-8", errors="replace")
            lines = text.splitlines()
            if len(lines) > 500:
                lines = lines[:500]
                self._editor_truncated = True
            self._lines = lines
        except OSError as exc:
            self._editor_error = str(exc)
        self._editor_focus = FocusRing(max(1, len(self._lines)))
        self._lines_ready = True
```

Add `_on_key_editor` and `_render_editor`:

```python
    def _on_key_editor(self, ctx: FlintContext, key: str) -> str | None:
        if self._line_editor is not None:
            result = self._line_editor.on_key(key)
            if result is True:   # OK — commit
                idx = self._editor_focus.index
                self._lines[idx] = self._line_editor.value
                self._editor_dirty = True
                self._line_editor = None
            elif result is False:  # BACK — cancel
                self._line_editor = None
            return None

        if key == "BACK":
            if self._editor_dirty:
                self._modal = Modal(
                    "UNSAVED",
                    "Discard changes?",
                    confirm="YES",
                    cancel="NO",
                    on_result=self._on_discard_result,
                )
            else:
                self._state = _State.BROWSE
            return None
        if key == "KEY1":
            self._save_editor()
            return None
        if key == "UP":
            self._editor_focus.move_prev()
            return None
        if key == "DOWN":
            self._editor_focus.move_next()
            return None
        if key == "OK" and self._lines:
            idx = self._editor_focus.index
            self._line_editor = StringEditor(self._lines[idx])
            return None
        return None

    def _save_editor(self) -> None:
        if self._editor_path is None:
            return
        try:
            self._editor_path.write_text("\n".join(self._lines))
            self._editor_dirty = False
        except OSError as exc:
            self._error = str(exc)
        self._state = _State.BROWSE
        if self._browser:
            self._browser._load_entries()

    def _on_discard_result(self, confirmed: bool) -> None:
        self._modal = None
        if confirmed:
            self._editor_dirty = False
            self._state = _State.BROWSE

    def _render_editor(self, draw: ScaledDraw, img: Image.Image, theme) -> None:
        from flint.display.config import _default_font
        from flint.display.theme import TEXT_SIZE, CYAN_500, TEXT_MUTED, BG_SECONDARY

        w, h = img.width, img.height
        title = (self._editor_path.name if self._editor_path else "EDITOR")
        if self._editor_dirty:
            title += "  [modified]"
        if self._editor_truncated:
            title += "  [truncated]"
        draw_tool_header(draw, img, title)

        font = _default_font(TEXT_SIZE["xs"])
        top = HEADER_H + 2
        row_h = TEXT_SIZE["xs"] + 3
        visible = max(1, (h - top - HINT_H - 2) // row_h)

        if self._editor_error:
            from flint.ui.primitives import draw_alert
            draw_alert(img, (0, top, w, top + 16), self._editor_error, variant="error")
        elif not self._lines_ready:
            draw.text((4, top + 4), "Loading…", fill=TEXT_MUTED, font=font)
        else:
            scroll = max(0, self._editor_focus.index - visible + 1)
            for i in range(visible):
                abs_i = scroll + i
                if abs_i >= len(self._lines):
                    break
                focused = self._editor_focus.is_focused(abs_i)
                y = top + i * row_h
                if focused:
                    draw.rectangle([0, y - 1, w, y + row_h - 1], fill=BG_SECONDARY)
                num = f"{abs_i + 1:3d} "
                line_text = (
                    self._line_editor.display
                    if (focused and self._line_editor)
                    else self._lines[abs_i]
                )
                draw.text((2, y), num, fill=TEXT_MUTED, font=font)
                draw.text((26, y), line_text, fill=CYAN_500 if focused else theme.fg, font=font)

        if self._line_editor:
            render_key_hints(draw, img, hints=[("◄►", "Cursor"), ("▲▼", "Char"), ("OK", "Confirm"), ("BACK", "Cancel")])
        else:
            render_key_hints(draw, img, hints=[("▲▼", "Line"), ("OK", "Edit"), ("KEY1", "Save"), ("BACK", "Cancel")])
```

Update `on_key` and `render`:

```python
        if self._state == _State.EDITOR:
            return self._on_key_editor(ctx, key)
```

```python
        elif self._state == _State.EDITOR:
            self._render_editor(draw, img, t)
```

- [ ] **Step 4: Run tests**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_file_manager.py -v
```

Expected: all tests PASS.

- [ ] **Step 5: Run full suite**

```bash
make test
```

Expected: all tests PASS.

- [ ] **Step 6: Lint**

```bash
make lint
```

Fix any reported issues, then:

```bash
git add tools/system/file_manager.py tests/test_file_manager.py
git commit -m "feat(file-manager): implement EDITOR state with line editing and save"
```

---

## Task 11: Final integration — lint, full test, smoke

**Files:** None new.

- [ ] **Step 1: Run full lint**

```bash
make lint
```

Fix all reported issues before continuing.

- [ ] **Step 2: Run full test suite**

```bash
make test
```

Expected: all tests PASS. If any fail, fix before continuing.

- [ ] **Step 3: Verify tool appears in registry**

```bash
FLINT_MOCK_HAL=1 .venv/bin/python -c "
from flint.core.registry import ToolRegistry
r = ToolRegistry()
r.discover('tools')
tool = r.get('file_manager')
print('OK:', tool.name, tool.category)
"
```

Expected output: `OK: File Manager System`

- [ ] **Step 4: Smoke render**

```bash
FLINT_MOCK_HAL=1 .venv/bin/python -c "
import os; os.environ['FLINT_MOCK_HAL'] = '1'
from pathlib import Path
from PIL import Image
from flint.core.context import FlintContext
from flint.display.config import ScaledDraw
from flint.hal.factory import get_hal
from flint.ui.theme import Theme
from tools.system.file_manager import FileManagerTool

ctx = FlintContext(hal=get_hal())
t = FileManagerTool()
t.init(ctx)
img = Image.new('RGB', (320, 170))
draw = ScaledDraw(img)
t.render(draw, img, Theme())
img.save('/tmp/file_manager_smoke.png')
print('Smoke render saved to /tmp/file_manager_smoke.png')
"
```

- [ ] **Step 5: Final commit**

```bash
git add -u
git commit -m "chore(file-manager): final lint fixes and smoke test"
```
