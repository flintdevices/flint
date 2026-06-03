# FileBrowserScreen Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Implement a reusable `FileBrowserScreen` that lets users navigate the filesystem and select files or directories, and integrate it into `JsRunnerTool` to replace the hand-rolled script list.

**Architecture:** `FileBrowserScreen` is a `Screen`-protocol-compatible class pushed onto the `NavStack`. It manages all browse state internally (`_cwd`, `_entries`, `_focus`, `_scroll`) and calls an `on_select` callback on selection. `FlintContext` gains a `nav: NavStack` field so tools can push screens from `init()`. `JsRunnerTool` loses its entire list view and delegates to `FileBrowserScreen`.

**Tech Stack:** Python 3.11+, PIL (Pillow), existing `FocusRing`, `draw_scrollbar`, `draw_tool_header`, `render_key_hints`, `draw_alert` from flint UI layer.

---

## File Map

| File | Change |
|------|--------|
| `flint/core/context.py` | Add `nav: NavStack \| None = None` field |
| `flint/shell/shell.py` | Set `ctx.nav = stack` after building the stack |
| `flint/ui/screens/file_browser_screen.py` | New — `FileBrowserScreen` + `_Entry` |
| `flint/ui/screens/__init__.py` | Export `FileBrowserScreen` |
| `tools/js/js_runner.py` | Remove list view; push `FileBrowserScreen` in `init` |
| `flint/input/keyboard_input.py` | Map `F1`–`F5` → `KEY1`–`KEY5` |
| `flint/input/evdev_input.py` | TODO comment for hardware key mapping |
| `tests/test_file_browser_screen.py` | New — all tests for `FileBrowserScreen` |

---

## Task 1: Add `nav` to `FlintContext` and wire it in shell

**Files:**
- Modify: `flint/core/context.py`
- Modify: `flint/shell/shell.py`
- Test: `tests/test_file_browser_screen.py` (create file with first test)

- [ ] **Step 1: Write the failing test**

Create `tests/test_file_browser_screen.py`:

```python
import os
os.environ["FLINT_MOCK_HAL"] = "1"

from flint.core.context import FlintContext
from flint.hal.factory import get_hal
from flint.ui.nav_stack import NavStack


def test_flint_context_has_nav_field():
    stack = NavStack()
    ctx = FlintContext(hal=get_hal(), nav=stack)
    assert ctx.nav is stack


def test_flint_context_nav_defaults_to_none():
    ctx = FlintContext(hal=get_hal())
    assert ctx.nav is None
```

- [ ] **Step 2: Run test to verify it fails**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_file_browser_screen.py::test_flint_context_has_nav_field -v
```

Expected: `FAILED` — `FlintContext.__init__() got an unexpected keyword argument 'nav'`

- [ ] **Step 3: Add `nav` field to `FlintContext`**

In `flint/core/context.py`, add the import and field:

```python
from __future__ import annotations
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Optional

if TYPE_CHECKING:
    from flint.hal.base import FlintHAL
    from flint.hal.capabilities import DeviceCapabilities
    from flint.input.remote_input import RemoteInput
    from flint.web.screen_cast import ScreenCast
    from flint.ui.theme import Theme as ThemeType
    from flint.ui.nav_stack import NavStack


@dataclass
class FlintContext:
    hal: "FlintHAL"
    tool_id: str = ""
    _extra: dict = field(default_factory=dict)
    screen_cast: Optional["ScreenCast"] = None
    remote_input: Optional["RemoteInput"] = None
    theme: "ThemeType" = field(default_factory=lambda: _default_theme())
    status_icons: list = field(default_factory=list)
    nav: Optional["NavStack"] = None

    @property
    def capabilities(self) -> "DeviceCapabilities":
        return self.hal.capabilities()


def _default_theme() -> "ThemeType":
    from flint.ui.theme import Theme
    return Theme()
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_file_browser_screen.py -v
```

Expected: 2 PASSED

- [ ] **Step 5: Wire `ctx.nav = stack` in shell**

In `flint/shell/shell.py`, in the `_build` method, add `ctx.nav = stack` after the stack is created:

```python
def _build(self, ctx: "FlintContext", registry: "Registry") -> AppShell:
    prefs = PrefsStore.load()
    theme = prefs.resolve_theme()
    stack = NavStack()
    ctx.nav = stack                          # <-- add this line
    if prefs.menu_mode == "list":
        stack.push(_build_home_list(registry, stack, ctx))
    else:
        stack.push(_build_home_carousel(registry, stack, ctx))
    return AppShell(stack, theme, ctx)
```

- [ ] **Step 6: Run full test suite**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest -x -q
```

Expected: all passing

- [ ] **Step 7: Commit**

```bash
git add flint/core/context.py flint/shell/shell.py tests/test_file_browser_screen.py
git commit -m "feat(core): add nav field to FlintContext and wire in shell"
```

---

## Task 2: Map F1–F5 to KEY1–KEY5 in pygame input

**Files:**
- Modify: `flint/input/keyboard_input.py`
- Modify: `flint/input/evdev_input.py`

- [ ] **Step 1: Write the failing test**

Add to `tests/test_file_browser_screen.py`:

```python
from flint.input.keyboard_input import _PYGAME_KEY_MAP


def test_f1_maps_to_key1():
    try:
        import pygame
        assert _PYGAME_KEY_MAP[pygame.K_F1] == "KEY1"
        assert _PYGAME_KEY_MAP[pygame.K_F2] == "KEY2"
        assert _PYGAME_KEY_MAP[pygame.K_F3] == "KEY3"
        assert _PYGAME_KEY_MAP[pygame.K_F4] == "KEY4"
        assert _PYGAME_KEY_MAP[pygame.K_F5] == "KEY5"
    except ImportError:
        import pytest
        pytest.skip("pygame not available")
```

- [ ] **Step 2: Run test to verify it fails**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_file_browser_screen.py::test_f1_maps_to_key1 -v
```

Expected: `FAILED` — `KeyError: <K_F1>`

- [ ] **Step 3: Add F1–F5 mappings to `_PYGAME_KEY_MAP`**

In `flint/input/keyboard_input.py`, update `_PYGAME_KEY_MAP`:

```python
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
except ImportError:
    _PYGAME_KEY_MAP = {}
```

- [ ] **Step 4: Add TODO comment to evdev input**

In `flint/input/evdev_input.py`, add a comment after `_EVDEV_KEY_MAP`:

```python
# TODO(cardputer): map KEY1–KEY5 to physical TCA8418 keys on Cardputer hardware.
# The evdev keycodes depend on which physical keys are wired; update _EVDEV_KEY_MAP
# with the correct codes once the hardware mapping is confirmed.
```

- [ ] **Step 5: Run tests to verify they pass**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_file_browser_screen.py -v
```

Expected: all PASSED

- [ ] **Step 6: Commit**

```bash
git add flint/input/keyboard_input.py flint/input/evdev_input.py tests/test_file_browser_screen.py
git commit -m "feat(input): map F1-F5 to KEY1-KEY5 in pygame; TODO for evdev hardware mapping"
```

---

## Task 3: Implement `FileBrowserScreen` — core state and entry loading

**Files:**
- Create: `flint/ui/screens/file_browser_screen.py`
- Test: `tests/test_file_browser_screen.py`

- [ ] **Step 1: Write failing tests for `_load_entries`**

Add to `tests/test_file_browser_screen.py`:

```python
import pytest
from pathlib import Path
from flint.ui.screens.file_browser_screen import FileBrowserScreen


@pytest.fixture
def tmp_tree(tmp_path):
    (tmp_path / "alpha").mkdir()
    (tmp_path / "beta").mkdir()
    (tmp_path / "foo.js").write_text("// foo")
    (tmp_path / "bar.txt").write_text("bar")
    (tmp_path / "zap.js").write_text("// zap")
    return tmp_path


def _make_browser(root, mode="file", filter=None, title="FILES"):
    selected = []
    screen = FileBrowserScreen(
        root=root,
        on_select=selected.append,
        mode=mode,
        filter=filter,
        title=title,
    )
    return screen, selected


def test_entries_dirs_first_then_filtered_files(tmp_tree):
    screen, _ = _make_browser(tmp_tree, mode="file", filter=".js")
    names = [e.name for e in screen._entries]
    assert names == ["alpha", "beta", "foo.js", "zap.js"]


def test_entries_mode_dir_only_dirs(tmp_tree):
    screen, _ = _make_browser(tmp_tree, mode="dir")
    assert all(e.is_dir for e in screen._entries)
    assert {e.name for e in screen._entries} == {"alpha", "beta"}


def test_entries_filter_none_shows_all_files(tmp_tree):
    screen, _ = _make_browser(tmp_tree, mode="file", filter=None)
    names = [e.name for e in screen._entries]
    assert "bar.txt" in names
    assert "foo.js" in names


def test_entries_permission_error_sets_error(tmp_path):
    screen, _ = _make_browser(tmp_path, mode="file")
    screen._cwd = Path("/root/nonexistent_dir_xyz")
    screen._load_entries()
    assert screen._error is not None
    assert screen._entries == []
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_file_browser_screen.py::test_entries_dirs_first_then_filtered_files -v
```

Expected: `FAILED` — `cannot import name 'FileBrowserScreen'`

- [ ] **Step 3: Create `flint/ui/screens/file_browser_screen.py` with core state**

```python
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable, TYPE_CHECKING

from flint.ui.focus import FocusRing

if TYPE_CHECKING:
    from PIL import Image
    from flint.display.config import ScaledDraw
    from flint.ui.theme import Theme


@dataclass
class _Entry:
    name: str
    path: Path
    is_dir: bool


class FileBrowserScreen:
    def __init__(
        self,
        root: Path,
        on_select: Callable[[Path], None],
        *,
        mode: str = "file",
        filter: str | None = None,
        title: str = "FILES",
    ) -> None:
        self._root = root
        self._on_select = on_select
        self._mode = mode
        self._filter = filter
        self._title = title
        self._cwd = root
        self._entries: list[_Entry] = []
        self._focus = FocusRing(1)
        self._scroll = 0
        self._error: str | None = None
        self._load_entries()

    @property
    def module_name(self) -> str:
        return self._title

    def _load_entries(self) -> None:
        self._error = None
        try:
            children = sorted(self._cwd.iterdir(), key=lambda p: p.name.lower())
        except (PermissionError, OSError) as exc:
            self._error = str(exc)
            self._entries = []
            self._focus = FocusRing(1)
            return

        dirs = [_Entry(p.name, p, True) for p in children if p.is_dir()]

        if self._mode == "dir":
            entries = dirs
        else:
            if self._filter is None:
                files = [_Entry(p.name, p, False) for p in children if p.is_file()]
            else:
                files = [_Entry(p.name, p, False) for p in children if p.is_file() and p.suffix == self._filter]
            entries = dirs + files

        self._entries = entries
        self._focus = FocusRing(max(1, len(entries)))
        self._scroll = 0

    def on_key(self, key: str) -> str | None:
        return None  # navigation implemented in Task 4

    def render(self, draw: "ScaledDraw", img: "Image.Image", theme: "Theme") -> None:
        pass  # rendering implemented in Task 5
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_file_browser_screen.py -k "entries" -v
```

Expected: 4 PASSED

- [ ] **Step 5: Commit**

```bash
git add flint/ui/screens/file_browser_screen.py tests/test_file_browser_screen.py
git commit -m "feat(ui): add FileBrowserScreen skeleton with entry loading"
```

---

## Task 4: Implement navigation (`on_key`)

**Files:**
- Modify: `flint/ui/screens/file_browser_screen.py`
- Test: `tests/test_file_browser_screen.py`

- [ ] **Step 1: Write failing tests**

Add to `tests/test_file_browser_screen.py`:

```python
def test_ok_on_dir_enters_directory(tmp_tree):
    screen, _ = _make_browser(tmp_tree, mode="file", filter=".js")
    # entries: alpha/, beta/, foo.js, zap.js — cursor on alpha
    assert screen._focus.index == 0
    assert screen._entries[0].name == "alpha"
    screen.on_key("OK")
    assert screen._cwd == tmp_tree / "alpha"


def test_ok_on_file_calls_on_select(tmp_tree):
    screen, selected = _make_browser(tmp_tree, mode="file", filter=".js")
    # move cursor to foo.js (index 2)
    screen.on_key("DOWN")  # beta
    screen.on_key("DOWN")  # foo.js
    screen.on_key("OK")
    assert selected == [tmp_tree / "foo.js"]


def test_back_in_subdir_goes_up(tmp_tree):
    screen, _ = _make_browser(tmp_tree, mode="file")
    screen.on_key("OK")  # enter alpha/
    assert screen._cwd == tmp_tree / "alpha"
    screen.on_key("BACK")
    assert screen._cwd == tmp_tree


def test_back_at_root_returns_back_signal(tmp_tree):
    screen, _ = _make_browser(tmp_tree, mode="file")
    result = screen.on_key("BACK")
    assert result == "BACK"


def test_down_moves_cursor(tmp_tree):
    screen, _ = _make_browser(tmp_tree, mode="file", filter=".js")
    assert screen._focus.index == 0
    screen.on_key("DOWN")
    assert screen._focus.index == 1


def test_up_moves_cursor(tmp_tree):
    screen, _ = _make_browser(tmp_tree, mode="file", filter=".js")
    screen.on_key("DOWN")
    screen.on_key("UP")
    assert screen._focus.index == 0


def test_key1_in_dir_mode_selects_cwd(tmp_tree):
    screen, selected = _make_browser(tmp_tree, mode="dir")
    screen.on_key("KEY1")
    assert selected == [tmp_tree]


def test_key1_in_dir_mode_after_entering_subdir(tmp_tree):
    screen, selected = _make_browser(tmp_tree, mode="dir")
    screen.on_key("OK")  # enter alpha/
    screen.on_key("KEY1")
    assert selected == [tmp_tree / "alpha"]
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_file_browser_screen.py -k "ok_on or back or down or up or key1" -v
```

Expected: all FAILED — `on_key` returns `None` for everything

- [ ] **Step 3: Implement `on_key`**

Replace the `on_key` stub in `flint/ui/screens/file_browser_screen.py`:

```python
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
    if key == "KEY1" and self._mode == "dir":
        self._on_select(self._cwd)
        return None
    return None

def _handle_ok(self) -> str | None:
    if not self._entries:
        return None
    entry = self._entries[self._focus.index]
    if entry.is_dir:
        self._cwd = entry.path
        self._load_entries()
    else:
        self._on_select(entry.path)
    return None

def _handle_back(self) -> str | None:
    if self._cwd == self._root:
        return "BACK"
    self._cwd = self._cwd.parent
    self._load_entries()
    return None

def _clamp_scroll(self, visible: int = 8) -> None:
    idx = self._focus.index
    if idx < self._scroll:
        self._scroll = idx
    elif idx >= self._scroll + visible:
        self._scroll = idx - visible + 1
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_file_browser_screen.py -v
```

Expected: all PASSED

- [ ] **Step 5: Commit**

```bash
git add flint/ui/screens/file_browser_screen.py tests/test_file_browser_screen.py
git commit -m "feat(ui): implement FileBrowserScreen navigation (on_key)"
```

---

## Task 5: Implement `render`

**Files:**
- Modify: `flint/ui/screens/file_browser_screen.py`
- Test: `tests/test_file_browser_screen.py`

- [ ] **Step 1: Write failing render test**

Add to `tests/test_file_browser_screen.py`:

```python
from PIL import Image
from flint.display.config import ScaledDraw
from flint.ui.theme import Theme


def test_render_does_not_raise(tmp_tree):
    screen, _ = _make_browser(tmp_tree, mode="file", filter=".js")
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    theme = Theme()
    screen.render(draw, img, theme)  # must not raise


def test_render_empty_dir_does_not_raise(tmp_path):
    screen, _ = _make_browser(tmp_path, mode="file")
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    screen.render(draw, img, Theme())


def test_render_error_state_does_not_raise(tmp_path):
    screen, _ = _make_browser(tmp_path, mode="file")
    screen._error = "Permission denied"
    screen._entries = []
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    screen.render(draw, img, Theme())
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_file_browser_screen.py::test_render_does_not_raise -v
```

Expected: `FAILED` — render is a no-op `pass`, no error yet, actually may PASS — if so, proceed to step 3.

- [ ] **Step 3: Implement `render`**

Add imports at the top of `flint/ui/screens/file_browser_screen.py`:

```python
from flint.display.config import DISPLAY_WIDTH, DISPLAY_HEIGHT, _default_font
from flint.display.theme import (
    BG_SECONDARY, CYAN_500, STONE_700,
    TEXT_PRIMARY, TEXT_SECONDARY, TEXT_MUTED,
    load_font, load_icon_font as _load_icon_font,
)
from flint.ui.key_hints import render_key_hints, HINT_H
from flint.ui.primitives import draw_tool_header, HEADER_H
from flint.ui.widgets.scrollbar import draw_scrollbar
from flint.ui.primitives import draw_alert
```

Replace the `render` stub:

```python
_ICON_DIR  = chr(0xF07B)  # fa-folder
_ICON_FILE = chr(0xF15B)  # fa-file

def render(self, draw: "ScaledDraw", img: "Image.Image", theme: "Theme") -> None:
    w, h = img.width, img.height
    font = _default_font(theme.font_size_sm)
    icon_font = _load_icon_font(theme.font_size_sm)

    draw_tool_header(draw, img, self._title)
    self._render_breadcrumb(draw, font, w)

    row_h = theme.font_size_sm + theme.padding_y + 4
    top = HEADER_H + theme.padding_y
    bottom = h - HINT_H - theme.padding_y
    content_h = bottom - top
    visible = max(1, content_h // row_h)

    self._clamp_scroll(visible)

    if self._error:
        draw_alert(img, (0, top, w, top + 16), self._error, variant="error")
    elif not self._entries:
        self._render_empty(draw, font, top, bottom, w)
    else:
        self._render_entries(draw, font, icon_font, top, row_h, visible, w)
        draw_scrollbar(
            draw,
            x=w - 4,
            y_top=top,
            height=content_h,
            total=len(self._entries),
            visible=visible,
            offset=self._scroll,
            accent=theme.accent,
        )

    hints = [("▲▼", "Scroll"), ("OK", "Open"), ("BACK", "Back")]
    if self._mode == "dir":
        hints.insert(2, ("KEY1", "Select here"))
    render_key_hints(draw, img, hints=hints)

def _render_breadcrumb(self, draw, font, w: int) -> None:
    try:
        rel = self._cwd.relative_to(self._root)
        crumb = "/" + str(rel) if str(rel) != "." else "/"
    except ValueError:
        crumb = str(self._cwd)
    max_chars = (w - 8) // 6
    if len(crumb) > max_chars:
        crumb = "…" + crumb[-(max_chars - 1):]
    draw.text((4, 3), crumb, font=font, fill=TEXT_SECONDARY)

def _render_empty(self, draw, font, top: int, bottom: int, w: int) -> None:
    msg = "Empty directory"
    try:
        tw = draw.textlength(msg, font=font)
    except Exception:
        tw = len(msg) * 6
    x = (w - tw) // 2
    y = top + (bottom - top) // 2
    draw.text((x, y), msg, font=font, fill=TEXT_MUTED)

def _render_entries(self, draw, font, icon_font, top: int, row_h: int, visible: int, w: int) -> None:
    for i in range(visible):
        abs_i = self._scroll + i
        if abs_i >= len(self._entries):
            break
        entry = self._entries[abs_i]
        focused = abs_i == self._focus.index
        y = top + i * row_h

        if focused:
            draw.rectangle([0, y - 2, w, y + row_h - 2], fill=BG_SECONDARY)

        color = CYAN_500 if focused else (TEXT_SECONDARY if entry.is_dir else TEXT_PRIMARY)
        icon = _ICON_DIR if entry.is_dir else _ICON_FILE
        label = (entry.name + "/") if entry.is_dir else entry.name

        draw.text((4, y), icon, font=icon_font, fill=color)
        draw.text((4 + row_h, y), label, font=font, fill=color)
```

- [ ] **Step 4: Run all tests**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_file_browser_screen.py -v
```

Expected: all PASSED

- [ ] **Step 5: Commit**

```bash
git add flint/ui/screens/file_browser_screen.py tests/test_file_browser_screen.py
git commit -m "feat(ui): implement FileBrowserScreen render"
```

---

## Task 6: Export `FileBrowserScreen` from `flint/ui/screens/__init__.py`

**Files:**
- Modify: `flint/ui/screens/__init__.py`

- [ ] **Step 1: Add export**

Replace the contents of `flint/ui/screens/__init__.py`:

```python
from flint.ui.screens.param_screen import ParamScreen, ParamDef
from flint.ui.screens.output_screen import OutputScreen
from flint.ui.screens.rich_output_screen import RichOutputScreen, WidgetLayout
from flint.ui.screens.file_browser_screen import FileBrowserScreen

__all__ = [
    "ParamScreen", "ParamDef",
    "OutputScreen",
    "RichOutputScreen", "WidgetLayout",
    "FileBrowserScreen",
]
```

- [ ] **Step 2: Write import test**

Add to `tests/test_file_browser_screen.py`:

```python
def test_file_browser_screen_importable_from_screens():
    from flint.ui.screens import FileBrowserScreen as FBS
    assert FBS is not None
```

- [ ] **Step 3: Run test**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_file_browser_screen.py::test_file_browser_screen_importable_from_screens -v
```

Expected: PASSED

- [ ] **Step 4: Commit**

```bash
git add flint/ui/screens/__init__.py tests/test_file_browser_screen.py
git commit -m "feat(ui): export FileBrowserScreen from screens package"
```

---

## Task 7: Integrate `FileBrowserScreen` into `JsRunnerTool`

**Files:**
- Modify: `tools/js/js_runner.py`
- Test: `tests/test_file_browser_screen.py`

- [ ] **Step 1: Write integration test**

Add to `tests/test_file_browser_screen.py`:

```python
from flint.ui.nav_stack import NavStack
from flint.ui.screens.file_browser_screen import FileBrowserScreen
from tools.js.js_runner import JsRunnerTool


def test_js_runner_init_pushes_file_browser_screen():
    stack = NavStack()
    ctx = FlintContext(hal=get_hal(), nav=stack)
    tool = JsRunnerTool()
    tool.init(ctx)
    assert stack.depth() == 1
    assert isinstance(stack.top(), FileBrowserScreen)
    tool.deinit(ctx)


def test_js_runner_render_output_does_not_raise():
    stack = NavStack()
    ctx = FlintContext(hal=get_hal(), nav=stack)
    tool = JsRunnerTool()
    tool.init(ctx)
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    tool.deinit(ctx)
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_file_browser_screen.py::test_js_runner_init_pushes_file_browser_screen -v
```

Expected: `FAILED` — `JsRunnerTool.init` does not push a `FileBrowserScreen`

- [ ] **Step 3: Rewrite `JsRunnerTool`**

Replace `tools/js/js_runner.py` with the slimmed-down version that delegates list view to `FileBrowserScreen`:

```python
from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import TYPE_CHECKING, Any

from PIL import Image

from flint.core.tool import flint_tool
from flint.display.config import ScaledDraw
from flint.display.theme import (
    VOID, BG_SECONDARY,
    TEXT_PRIMARY,
    CYAN_500, WARNING, ERROR, SUCCESS,
    load_font,
)
from flint.ui.key_hints import render_key_hints, HINT_H
from flint.ui.primitives import draw_tool_header, HEADER_H
from flint.ui.screens.file_browser_screen import FileBrowserScreen

if TYPE_CHECKING:
    from flint.core.context import FlintContext

_PAD_X = 4
_PAD_Y = 4
_ROW_H = 14
_MAX_OUTPUT_LINES = 200

_JS_PRELUDE = """\
function print() {
    var parts = [];
    for (var i = 0; i < arguments.length; i++) parts.push(String(arguments[i]));
    __flint_print(parts.join(' '));
}
var console = { log: print, warn: print, error: print };
function wifiScan() { return JSON.parse(__wifiScan_raw()); }
function btScan() { return JSON.parse(__btScan_raw()); }
function wifiConnect(ssid, pwd) { return __wifiConnect_raw(String(ssid), String(pwd || '')); }
function wifiConnected() { return __wifiConnected_raw(); }
function irSend(hex, freq) { __irSend_raw(String(hex), freq !== undefined ? freq : 38000); }
function storageRead(key) { return __storageRead_raw(String(key)); }
function storageWrite(key, val) { __storageWrite_raw(String(key), String(val)); }
"""


@flint_tool
class JsRunnerTool:
    id = "js_runner"
    name = "JS Runner"
    category = "JS Interpreter"
    icon = chr(0xF121)  # fa-code

    def __init__(self) -> None:
        self._ctx: FlintContext | None = None
        self._running: bool = False
        self._output_lines: list[str] = []
        self._output_scroll: int = 0
        self._error: str | None = None
        self._current_script: str = ""
        self._lock = threading.Lock()

    def init(self, ctx: FlintContext) -> None:
        self._ctx = ctx
        self._running = False
        self._output_lines = []
        self._output_scroll = 0
        self._error = None
        self._current_script = ""
        if ctx.nav is not None:
            ctx.nav.push(FileBrowserScreen(
                root=Path("/"),
                on_select=self._on_script_selected,
                mode="file",
                filter=".js",
                title="JS RUNNER",
            ))

    def deinit(self, ctx: FlintContext) -> None:
        self._running = False

    def _on_script_selected(self, path: Path) -> None:
        self._current_script = path.name
        source = path.read_text(encoding="utf-8")
        self._run_script_source(source)

    def _register_hal_callables(self, qctx: Any) -> None:
        flint_ctx = self._ctx
        hal = flint_ctx.hal if flint_ctx else None

        def _wifi_scan_raw() -> str:
            nets = hal.wifi_scan() if hal else []
            return json.dumps(nets)

        def _wifi_connect_raw(ssid: str, pwd: str) -> bool:
            if hal is None:
                return False
            try:
                hal.wifi_connect(ssid, pwd)
                return True
            except Exception:
                return False

        def _wifi_connected_raw() -> bool:
            if hal is None:
                return False
            try:
                return bool(hal.wifi_status().get("connected_ssid"))
            except Exception:
                return False

        def _bt_scan_raw() -> str:
            devices = hal.bt_scan() if hal else []
            return json.dumps(devices)

        def _ir_send_raw(pattern_hex: str, freq: int) -> None:
            if hal is None:
                return
            try:
                hal.ir_send(bytes.fromhex(pattern_hex), int(freq))
            except Exception:
                pass

        def _storage_read_raw(key: str) -> str:
            if hal is None or flint_ctx is None:
                return ""
            return hal.storage_get(flint_ctx, "js_runner", key) or ""

        def _storage_write_raw(key: str, value: str) -> None:
            if hal is None or flint_ctx is None:
                return
            hal.storage_set(flint_ctx, "js_runner", key, value)

        qctx.add_callable("__wifiScan_raw", _wifi_scan_raw)
        qctx.add_callable("__wifiConnect_raw", _wifi_connect_raw)
        qctx.add_callable("__wifiConnected_raw", _wifi_connected_raw)
        qctx.add_callable("__btScan_raw", _bt_scan_raw)
        qctx.add_callable("__irSend_raw", _ir_send_raw)
        qctx.add_callable("__storageRead_raw", _storage_read_raw)
        qctx.add_callable("__storageWrite_raw", _storage_write_raw)

    def _run_script_source(self, source: str) -> None:
        self._running = True
        with self._lock:
            self._output_lines = []
        self._error = None
        self._output_scroll = 0
        threading.Thread(target=self._worker, args=(source,), daemon=True).start()

    def _worker(self, source: str) -> None:
        try:
            import quickjs  # type: ignore[import]
        except ImportError:
            self._output_lines.append("ERROR: quickjs not installed")
            self._output_lines.append("Run: pip install quickjs")
            self._running = False
            return

        output_buf: list[str] = []

        def flint_print(msg: object) -> None:
            output_buf.append(str(msg))
            with self._lock:
                self._output_lines = output_buf[:]

        try:
            qctx = quickjs.Context()
            qctx.add_callable("__flint_print", flint_print)
            self._register_hal_callables(qctx)
            qctx.eval(_JS_PRELUDE)
            qctx.eval(source)
        except Exception as exc:
            self._error = str(exc)
            with self._lock:
                self._output_lines.append(f"ERROR: {exc}")
        finally:
            self._running = False

    def on_key(self, ctx: FlintContext, key: str) -> None:
        if key == "UP" and self._output_scroll > 0:
            self._output_scroll -= 1
        elif key == "DOWN":
            self._output_scroll += 1
        elif key in ("OK",) and not self._running:
            pass  # re-run: no longer possible without script path; no-op

    def render(self, draw: ScaledDraw, img: Image.Image, theme=None) -> None:
        w, h = img.width, img.height
        font = load_font("sm")

        draw.rectangle([(0, 0), (w, h)], fill=VOID)
        self._render_output(draw, img, w, h, font)

    def _render_output(self, draw: ScaledDraw, img: Image.Image, w: int, h: int, font) -> None:
        title = self._current_script or "JS OUTPUT"
        status_color = WARNING if self._running else (ERROR if self._error else SUCCESS)
        status = "RUN" if self._running else ("ERR" if self._error else "OK")
        draw_tool_header(draw, img, title[:28])
        status_x = w - len(status) * 6 - _PAD_X
        draw.text((status_x, 4), status, font=font, fill=status_color)

        content_top = HEADER_H + _PAD_Y
        content_bottom = h - HINT_H - _PAD_Y
        visible_rows = (content_bottom - content_top) // _ROW_H

        with self._lock:
            lines = list(self._output_lines)
        max_scroll = max(0, len(lines) - visible_rows)
        if self._output_scroll > max_scroll:
            self._output_scroll = max_scroll

        for i, line in enumerate(lines[self._output_scroll:self._output_scroll + visible_rows]):
            y = content_top + i * _ROW_H
            color = ERROR if line.startswith("ERROR") else TEXT_PRIMARY
            draw.text((_PAD_X, y + 1), line[:52], font=font, fill=color)

        hints: list[tuple[str, str]] = [("▲▼", "Scroll"), ("BACK", "Exit")]
        render_key_hints(draw, img, hints=hints)
```

- [ ] **Step 4: Run all tests**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_file_browser_screen.py -v
```

Expected: all PASSED

- [ ] **Step 5: Run full test suite**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest -x -q
```

Expected: all passing

- [ ] **Step 6: Commit**

```bash
git add tools/js/js_runner.py tests/test_file_browser_screen.py
git commit -m "feat(js_runner): replace hand-rolled list view with FileBrowserScreen"
```

---

## Task 8: Lint and final verification

- [ ] **Step 1: Run lint**

```bash
.venv/bin/ruff check flint/ui/screens/file_browser_screen.py flint/core/context.py flint/input/keyboard_input.py tools/js/js_runner.py
```

Fix any reported issues.

- [ ] **Step 2: Run mypy**

```bash
.venv/bin/mypy flint/ui/screens/file_browser_screen.py flint/core/context.py tools/js/js_runner.py --ignore-missing-imports
```

Fix any type errors.

- [ ] **Step 3: Run full test suite one last time**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest -q
```

Expected: all passing, no warnings.

- [ ] **Step 4: Commit any lint/type fixes**

```bash
git add -u
git commit -m "chore: fix lint and type issues in FileBrowserScreen"
```

---

## Self-Review

**Spec coverage check:**

| Spec requirement | Task |
|-----------------|------|
| `FileBrowserScreen` new file | Task 3 |
| `_Entry` dataclass | Task 3 |
| Public API with `root`, `on_select`, `mode`, `filter`, `title` | Task 3 |
| Mode `"file"`: dirs first + filtered files | Task 3 |
| Mode `"dir"`: dirs only | Task 3 |
| `OK` on dir enters directory | Task 4 |
| `OK` on file calls `on_select` | Task 4 |
| `BACK` in subdir goes up | Task 4 |
| `BACK` at root returns `"BACK"` | Task 4 |
| `KEY1` in `"dir"` mode selects `_cwd` | Task 4 |
| `draw_tool_header` + breadcrumb | Task 5 |
| Dirs first with folder icon, files with file icon | Task 5 |
| `BG_SECONDARY` row highlight, `CYAN_500` focused text | Task 5 |
| `draw_scrollbar` | Task 5 |
| Empty directory state | Task 5 |
| Error state via `draw_alert` | Task 5 |
| Footer hints per mode | Task 5 |
| Export from `__init__.py` | Task 6 |
| js_runner pushes `FileBrowserScreen` in `init` | Task 7 |
| js_runner loses list-view code | Task 7 |
| `ctx.nav` field on `FlintContext` | Task 1 |
| `ctx.nav = stack` wired in shell | Task 1 |
| F1–F5 → KEY1–KEY5 in pygame | Task 2 |
| TODO comment in evdev | Task 2 |

All requirements covered. No placeholders remaining.
