# UI Refactor — Single-Focus Firmware Interface Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the two-level list menu with a horizontal carousel navigation system backed by a generic screen stack, fixed layout regions, and an injectable theme.

**Architecture:** A new `flint/ui/` package holds all UI primitives (`Theme`, `Screen` protocol, `NavStack`, `StatusBar`, `AppShell`, `CarouselScreen`, `ToolScreen`). `flint/shell/shell.py` becomes a thin wrapper that mounts `AppShell` and builds the home carousel. `flint/shell/menu.py` and `flint/shell/tool_screen.py` are deleted. No tool, HAL, input, web, or main code changes.

**Tech Stack:** Python 3.13, PIL/Pillow (ImageDraw, ImageFont, Image), pytest, existing `ScaledDraw` wrapper, existing `FlintContext` / `Registry` / `FlintTool` contracts.

---

## File map

| Action | Path | Responsibility |
|--------|------|---------------|
| Create | `flint/ui/__init__.py` | package marker |
| Create | `flint/ui/theme.py` | `Theme` dataclass |
| Create | `flint/ui/screen.py` | `Screen` Protocol |
| Create | `flint/ui/nav_stack.py` | `NavStack` |
| Create | `flint/ui/status_bar.py` | `StatusBar` |
| Create | `flint/ui/carousel.py` | `CarouselItem` + `CarouselScreen` |
| Create | `flint/ui/tool_screen.py` | `ToolScreen` |
| Create | `flint/ui/app_shell.py` | `AppShell` |
| Modify | `flint/shell/shell.py` | thin wrapper over `AppShell` |
| Delete | `flint/shell/menu.py` | replaced by `CarouselScreen` |
| Delete | `flint/shell/tool_screen.py` | replaced by `flint/ui/tool_screen.py` |
| Create | `tests/test_theme.py` | theme tests |
| Create | `tests/test_nav_stack.py` | nav stack tests |
| Create | `tests/test_carousel.py` | carousel tests |
| Create | `tests/test_app_shell.py` | app shell tests |
| Modify | `tests/test_shell.py` | update for new Shell API |

---

## Task 1: Theme dataclass

**Files:**
- Create: `flint/ui/__init__.py`
- Create: `flint/ui/theme.py`
- Create: `tests/test_theme.py`

- [ ] **Step 1: Write the failing test**

```python
# tests/test_theme.py
from flint.ui.theme import Theme

def test_default_theme_has_expected_fields():
    t = Theme()
    assert t.bg == (0, 0, 0)
    assert t.fg == (220, 220, 220)
    assert t.accent == (255, 255, 100)
    assert t.muted == (120, 120, 120)
    assert t.status_bg == (20, 20, 20)
    assert t.font_size_sm == 10
    assert t.font_size_md == 12
    assert t.font_size_lg == 16
    assert t.status_bar_h == 14
    assert t.module_label_h == 18
    assert t.padding_x == 8
    assert t.padding_y == 4
    assert t.carousel_arrow_w == 12

def test_theme_can_be_overridden():
    t = Theme(bg=(10, 10, 10), font_size_md=14)
    assert t.bg == (10, 10, 10)
    assert t.font_size_md == 14
    assert t.fg == (220, 220, 220)  # unchanged

def test_theme_from_dict():
    d = {"bg": (5, 5, 5), "accent": (0, 255, 0)}
    t = Theme(**d)
    assert t.bg == (5, 5, 5)
    assert t.accent == (0, 255, 0)
    assert t.fg == (220, 220, 220)  # unchanged default
```

- [ ] **Step 2: Run test to verify it fails**

```bash
cd /home/marivaldo/git/flint-py && source .venv/bin/activate && pytest tests/test_theme.py -v
```

Expected: `ModuleNotFoundError: No module named 'flint.ui'`

- [ ] **Step 3: Create the package and Theme**

```python
# flint/ui/__init__.py
# (empty)
```

```python
# flint/ui/theme.py
from dataclasses import dataclass


@dataclass
class Theme:
    # Colors
    bg: tuple[int, int, int]         = (0, 0, 0)
    fg: tuple[int, int, int]         = (220, 220, 220)
    accent: tuple[int, int, int]     = (255, 255, 100)
    muted: tuple[int, int, int]      = (120, 120, 120)
    status_bg: tuple[int, int, int]  = (20, 20, 20)

    # Typography (px sizes for PIL ImageFont)
    font_size_sm: int = 10
    font_size_md: int = 12
    font_size_lg: int = 16

    # Spacing
    status_bar_h: int     = 14
    module_label_h: int   = 18
    padding_x: int        = 8
    padding_y: int        = 4
    carousel_arrow_w: int = 12
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
pytest tests/test_theme.py -v
```

Expected: 3 tests PASS.

- [ ] **Step 5: Commit**

```bash
git add flint/ui/__init__.py flint/ui/theme.py tests/test_theme.py
git commit -m "feat(ui): add Theme dataclass"
```

---

## Task 2: Screen protocol

**Files:**
- Create: `flint/ui/screen.py`

- [ ] **Step 1: Write the failing test**

```python
# tests/test_theme.py — append to existing file
from flint.ui.screen import Screen
from flint.ui.theme import Theme
from PIL import Image
from flint.display.config import ScaledDraw

def test_screen_protocol_is_satisfied_by_compatible_class():
    class MyScreen:
        module_name = "test"
        def render(self, draw, img, theme): pass
        def on_key(self, key): pass

    assert isinstance(MyScreen(), Screen)

def test_screen_protocol_not_satisfied_without_module_name():
    class Bad:
        def render(self, draw, img, theme): pass
        def on_key(self, key): pass

    assert not isinstance(Bad(), Screen)
```

- [ ] **Step 2: Run test to verify it fails**

```bash
pytest tests/test_theme.py::test_screen_protocol_is_satisfied_by_compatible_class -v
```

Expected: `ImportError` — `flint.ui.screen` does not exist yet.

- [ ] **Step 3: Create Screen protocol**

```python
# flint/ui/screen.py
from __future__ import annotations
from typing import TYPE_CHECKING, Protocol, runtime_checkable

if TYPE_CHECKING:
    from PIL import Image
    from flint.display.config import ScaledDraw
    from flint.ui.theme import Theme


@runtime_checkable
class Screen(Protocol):
    module_name: str

    def render(self, draw: "ScaledDraw", img: "Image.Image", theme: "Theme") -> None: ...
    def on_key(self, key: str) -> None: ...
```

- [ ] **Step 4: Run tests**

```bash
pytest tests/test_theme.py -v
```

Expected: all 5 tests PASS.

- [ ] **Step 5: Commit**

```bash
git add flint/ui/screen.py tests/test_theme.py
git commit -m "feat(ui): add Screen protocol"
```

---

## Task 3: NavStack

**Files:**
- Create: `flint/ui/nav_stack.py`
- Create: `tests/test_nav_stack.py`

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_nav_stack.py
import os
os.environ["FLINT_MOCK_HAL"] = "1"

import pytest
from flint.ui.nav_stack import NavStack


class FakeScreen:
    def __init__(self, name="fake"):
        self.module_name = name
    def render(self, draw, img, theme): pass
    def on_key(self, key): pass


def test_empty_stack_top_is_none():
    s = NavStack()
    assert s.top() is None

def test_empty_stack_depth_is_zero():
    s = NavStack()
    assert s.depth() == 0

def test_push_increases_depth():
    s = NavStack()
    s.push(FakeScreen())
    assert s.depth() == 1

def test_top_returns_last_pushed():
    s = NavStack()
    a = FakeScreen("a")
    b = FakeScreen("b")
    s.push(a)
    s.push(b)
    assert s.top() is b

def test_pop_returns_top_and_decreases_depth():
    s = NavStack()
    a = FakeScreen("a")
    b = FakeScreen("b")
    s.push(a)
    s.push(b)
    result = s.pop()
    assert result is b
    assert s.depth() == 1
    assert s.top() is a

def test_pop_on_empty_returns_none():
    s = NavStack()
    assert s.pop() is None

def test_pop_single_item_leaves_empty():
    s = NavStack()
    s.push(FakeScreen())
    s.pop()
    assert s.depth() == 0
    assert s.top() is None
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
pytest tests/test_nav_stack.py -v
```

Expected: `ModuleNotFoundError: No module named 'flint.ui.nav_stack'`

- [ ] **Step 3: Implement NavStack**

```python
# flint/ui/nav_stack.py
from __future__ import annotations
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from flint.ui.screen import Screen


class NavStack:
    def __init__(self) -> None:
        self._stack: list["Screen"] = []

    def push(self, screen: "Screen") -> None:
        self._stack.append(screen)

    def pop(self) -> "Screen | None":
        if not self._stack:
            return None
        return self._stack.pop()

    def top(self) -> "Screen | None":
        if not self._stack:
            return None
        return self._stack[-1]

    def depth(self) -> int:
        return len(self._stack)
```

- [ ] **Step 4: Run tests**

```bash
pytest tests/test_nav_stack.py -v
```

Expected: 7 tests PASS.

- [ ] **Step 5: Commit**

```bash
git add flint/ui/nav_stack.py tests/test_nav_stack.py
git commit -m "feat(ui): add NavStack"
```

---

## Task 4: CarouselScreen

**Files:**
- Create: `flint/ui/carousel.py`
- Create: `tests/test_carousel.py`

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_carousel.py
import os
os.environ["FLINT_MOCK_HAL"] = "1"

import pytest
from unittest.mock import MagicMock
from PIL import Image
from flint.display.config import ScaledDraw
from flint.ui.carousel import CarouselItem, CarouselScreen
from flint.ui.theme import Theme


def make_items(n=3):
    return [CarouselItem(label=f"Item{i}", icon=None) for i in range(n)]


def test_initial_index_is_zero():
    c = CarouselScreen(items=make_items(), on_select=lambda i: None, module_name="Test")
    assert c._index == 0

def test_right_advances_index():
    c = CarouselScreen(items=make_items(3), on_select=lambda i: None, module_name="Test")
    c.on_key("RIGHT")
    assert c._index == 1

def test_left_wraps_from_zero_to_last():
    c = CarouselScreen(items=make_items(3), on_select=lambda i: None, module_name="Test")
    c.on_key("LEFT")
    assert c._index == 2  # wraps circular

def test_right_wraps_from_last_to_zero():
    c = CarouselScreen(items=make_items(3), on_select=lambda i: None, module_name="Test")
    c.on_key("RIGHT")
    c.on_key("RIGHT")
    c.on_key("RIGHT")  # was at 2, wraps to 0
    assert c._index == 0

def test_ok_calls_on_select_with_index():
    selected = []
    c = CarouselScreen(items=make_items(3), on_select=lambda i: selected.append(i), module_name="Test")
    c.on_key("RIGHT")  # index = 1
    c.on_key("OK")
    assert selected == [1]

def test_module_name_property():
    c = CarouselScreen(items=make_items(), on_select=lambda i: None, module_name="WiFi")
    assert c.module_name == "WiFi"

def test_render_returns_without_error():
    c = CarouselScreen(items=make_items(3), on_select=lambda i: None, module_name="Test")
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    theme = Theme()
    c.render(draw, img, theme)  # must not raise

def test_render_with_icon():
    items = [CarouselItem(label="WiFi", icon="📶")]
    c = CarouselScreen(items=items, on_select=lambda i: None, module_name="WiFi")
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    c.render(draw, img, Theme())  # must not raise

def test_carousel_item_defaults():
    item = CarouselItem(label="Test")
    assert item.icon is None
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
pytest tests/test_carousel.py -v
```

Expected: `ModuleNotFoundError: No module named 'flint.ui.carousel'`

- [ ] **Step 3: Implement CarouselScreen**

```python
# flint/ui/carousel.py
from __future__ import annotations
from dataclasses import dataclass
from typing import Callable, TYPE_CHECKING

from flint.display.config import DISPLAY_WIDTH, DISPLAY_HEIGHT, ScaledDraw, _default_font

if TYPE_CHECKING:
    from PIL import Image
    from flint.ui.theme import Theme


@dataclass
class CarouselItem:
    label: str
    icon: str | None = None


class CarouselScreen:
    def __init__(
        self,
        items: list[CarouselItem],
        on_select: Callable[[int], None],
        module_name: str = "",
        show_dots: bool = True,
    ) -> None:
        self._items = items
        self._on_select = on_select
        self._module_name = module_name
        self._show_dots = show_dots
        self._index = 0

    @property
    def module_name(self) -> str:
        return self._module_name

    def on_key(self, key: str) -> None:
        if not self._items:
            return
        n = len(self._items)
        if key == "RIGHT":
            self._index = (self._index + 1) % n
        elif key == "LEFT":
            self._index = (self._index - 1) % n
        elif key in ("OK", "ENTER"):
            self._on_select(self._index)

    def render(self, draw: ScaledDraw, img: "Image.Image", theme: "Theme") -> None:
        from flint.display.config import _default_font

        if not self._items:
            return

        item = self._items[self._index]

        # Layout bounds for main area (status bar and module label handled by AppShell)
        top = theme.status_bar_h
        bottom = DISPLAY_HEIGHT - theme.module_label_h
        area_h = bottom - top
        cx = DISPLAY_WIDTH // 2

        # Arrows — always visible, full height of main area
        arrow_y = top + area_h // 2
        draw.text(
            (theme.padding_x, arrow_y),
            "<",
            fill=theme.fg,
            font=_default_font(theme.font_size_lg),
        )
        draw.text(
            (DISPLAY_WIDTH - theme.carousel_arrow_w - theme.padding_x, arrow_y),
            ">",
            fill=theme.fg,
            font=_default_font(theme.font_size_lg),
        )

        font_icon = _default_font(theme.font_size_lg)
        font_label = _default_font(theme.font_size_md)

        if item.icon:
            # Icon + label stacked, centered in main area
            icon_y = top + area_h // 2 - theme.font_size_lg
            label_y = icon_y + theme.font_size_lg + theme.padding_y

            icon_w = draw._draw.textlength(item.icon, font=font_icon)
            label_w = draw._draw.textlength(item.label, font=font_label)

            draw.text(
                (cx - icon_w // 2, icon_y),
                item.icon,
                fill=theme.accent,
                font=font_icon,
            )
            draw.text(
                (cx - label_w // 2, label_y),
                item.label,
                fill=theme.fg,
                font=font_label,
            )
        else:
            # Label only, vertically centered
            label_w = draw._draw.textlength(item.label, font=font_label)
            label_y = top + area_h // 2 - theme.font_size_md // 2
            draw.text(
                (cx - label_w // 2, label_y),
                item.label,
                fill=theme.fg,
                font=font_label,
            )

        # Position dots
        if self._show_dots and len(self._items) > 1:
            dot_y = bottom - theme.padding_y - theme.font_size_sm
            dot_spacing = 10
            total_w = len(self._items) * dot_spacing
            dot_x_start = cx - total_w // 2
            for i in range(len(self._items)):
                dot = "●" if i == self._index else "○"
                draw.text(
                    (dot_x_start + i * dot_spacing, dot_y),
                    dot,
                    fill=theme.accent if i == self._index else theme.muted,
                    font=_default_font(theme.font_size_sm),
                )
```

- [ ] **Step 4: Run tests**

```bash
pytest tests/test_carousel.py -v
```

Expected: 9 tests PASS.

- [ ] **Step 5: Commit**

```bash
git add flint/ui/carousel.py tests/test_carousel.py
git commit -m "feat(ui): add CarouselItem and CarouselScreen"
```

---

## Task 5: StatusBar

**Files:**
- Create: `flint/ui/status_bar.py`

No dedicated test file — StatusBar rendering is covered by `test_app_shell.py` (Task 7). Here we verify it renders without error via a smoke test added to `test_theme.py`.

- [ ] **Step 1: Add smoke test to existing file**

```python
# Append to tests/test_theme.py
import os
os.environ.setdefault("FLINT_MOCK_HAL", "1")

from PIL import Image
from flint.display.config import ScaledDraw
from flint.ui.status_bar import StatusBar
from flint.ui.theme import Theme

def test_status_bar_renders_without_error():
    bar = StatusBar()
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    theme = Theme()
    bar.render(draw, img, theme, time_str="12:00", battery=None, module_name="Home")
    # no assertion on pixels — just must not raise

def test_status_bar_renders_with_battery():
    bar = StatusBar()
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    theme = Theme()
    bar.render(draw, img, theme, time_str="23:59", battery=75, module_name="WiFi")
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
pytest tests/test_theme.py::test_status_bar_renders_without_error -v
```

Expected: `ImportError` — `flint.ui.status_bar` does not exist.

- [ ] **Step 3: Implement StatusBar**

```python
# flint/ui/status_bar.py
from __future__ import annotations
from typing import TYPE_CHECKING

from flint.display.config import DISPLAY_WIDTH, ScaledDraw, _default_font

if TYPE_CHECKING:
    from PIL import Image
    from flint.ui.theme import Theme


class StatusBar:
    def render(
        self,
        draw: ScaledDraw,
        img: "Image.Image",
        theme: "Theme",
        *,
        time_str: str,
        battery: int | None,
        module_name: str,
    ) -> None:
        # Background
        draw.rectangle(
            [0, 0, DISPLAY_WIDTH, theme.status_bar_h],
            fill=theme.status_bg,
        )

        font = _default_font(theme.font_size_sm)

        # Module name — left aligned
        draw.text(
            (theme.padding_x, theme.padding_y),
            module_name,
            fill=theme.fg,
            font=font,
        )

        # Right side: battery (if present) then time
        right_parts = []
        if battery is not None:
            right_parts.append(f"{battery}%")
        right_parts.append(time_str)
        right_text = "  ".join(right_parts)

        right_w = draw._draw.textlength(right_text, font=font)
        draw.text(
            (DISPLAY_WIDTH - right_w - theme.padding_x, theme.padding_y),
            right_text,
            fill=theme.muted,
            font=font,
        )
```

- [ ] **Step 4: Run tests**

```bash
pytest tests/test_theme.py -v
```

Expected: all tests PASS (including 2 new StatusBar smoke tests).

- [ ] **Step 5: Commit**

```bash
git add flint/ui/status_bar.py tests/test_theme.py
git commit -m "feat(ui): add StatusBar"
```

---

## Task 6: ToolScreen (migrated)

**Files:**
- Create: `flint/ui/tool_screen.py`

- [ ] **Step 1: Write the failing test**

```python
# Append to tests/test_nav_stack.py
import os
os.environ.setdefault("FLINT_MOCK_HAL", "1")

from unittest.mock import MagicMock
from PIL import Image
from flint.display.config import ScaledDraw
from flint.ui.tool_screen import ToolScreen
from flint.ui.theme import Theme
from flint.core.context import FlintContext
from flint.hal.factory import get_hal


def _make_tool(name="DummyTool"):
    tool = MagicMock()
    tool.id = "dummy"
    tool.name = name
    return tool


def test_tool_screen_module_name():
    tool = _make_tool("WiFi Scan")
    ctx = FlintContext(hal=get_hal())
    ts = ToolScreen(tool, ctx)
    assert ts.module_name == "WiFi Scan"


def test_tool_screen_render_calls_tool_render():
    tool = _make_tool()
    ctx = FlintContext(hal=get_hal())
    ts = ToolScreen(tool, ctx)
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    ts.render(draw, img, Theme())
    tool.render.assert_called_once_with(draw, img)


def test_tool_screen_on_key_delegates():
    tool = _make_tool()
    ctx = FlintContext(hal=get_hal())
    ts = ToolScreen(tool, ctx)
    ts.on_key("UP")
    tool.on_key.assert_called_once_with(ctx, "UP")


def test_tool_screen_destroy_calls_deinit():
    tool = _make_tool()
    ctx = FlintContext(hal=get_hal())
    ts = ToolScreen(tool, ctx)
    ts.destroy()
    tool.deinit.assert_called_once_with(ctx)
    assert ctx.tool_id == ""
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
pytest tests/test_nav_stack.py::test_tool_screen_module_name -v
```

Expected: `ImportError` — `flint.ui.tool_screen` does not exist.

- [ ] **Step 3: Implement ToolScreen**

```python
# flint/ui/tool_screen.py
from __future__ import annotations
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from PIL import Image
    from flint.display.config import ScaledDraw
    from flint.core.context import FlintContext
    from flint.core.tool import FlintTool
    from flint.ui.theme import Theme


class ToolScreen:
    def __init__(self, tool: "FlintTool", ctx: "FlintContext") -> None:
        self._tool = tool
        self._ctx = ctx
        ctx.tool_id = tool.id
        tool.init(ctx)

    @property
    def module_name(self) -> str:
        return self._tool.name

    def render(self, draw: "ScaledDraw", img: "Image.Image", theme: "Theme") -> None:
        self._tool.render(draw, img)

    def on_key(self, key: str) -> None:
        on_key = getattr(self._tool, "on_key", None)
        if callable(on_key):
            on_key(self._ctx, key)

    def destroy(self) -> None:
        self._tool.deinit(self._ctx)
        self._ctx.tool_id = ""
```

- [ ] **Step 4: Run tests**

```bash
pytest tests/test_nav_stack.py -v
```

Expected: all tests PASS (including 4 new ToolScreen tests).

- [ ] **Step 5: Commit**

```bash
git add flint/ui/tool_screen.py tests/test_nav_stack.py
git commit -m "feat(ui): add ToolScreen"
```

---

## Task 7: AppShell

**Files:**
- Create: `flint/ui/app_shell.py`
- Create: `tests/test_app_shell.py`

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_app_shell.py
import os
os.environ["FLINT_MOCK_HAL"] = "1"

import pytest
from PIL import Image
from flint.core.context import FlintContext
from flint.hal.factory import get_hal
from flint.ui.app_shell import AppShell
from flint.ui.nav_stack import NavStack
from flint.ui.theme import Theme


class FakeScreen:
    def __init__(self, name="fake"):
        self.module_name = name
        self.keys_received = []
        self.destroyed = False

    def render(self, draw, img, theme):
        pass

    def on_key(self, key):
        self.keys_received.append(key)

    def destroy(self):
        self.destroyed = True


@pytest.fixture
def ctx():
    return FlintContext(hal=get_hal())


@pytest.fixture
def theme():
    return Theme()


def test_render_returns_320x170_image(ctx, theme):
    stack = NavStack()
    stack.push(FakeScreen())
    shell = AppShell(stack, theme, ctx)
    img = shell.render()
    assert isinstance(img, Image.Image)
    assert img.size == (320, 170)


def test_back_at_depth_1_does_not_pop(ctx, theme):
    stack = NavStack()
    screen = FakeScreen()
    stack.push(screen)
    shell = AppShell(stack, theme, ctx)
    shell.on_key("BACK")
    assert stack.depth() == 1


def test_back_at_depth_2_pops(ctx, theme):
    stack = NavStack()
    stack.push(FakeScreen("home"))
    top = FakeScreen("second")
    stack.push(top)
    shell = AppShell(stack, theme, ctx)
    shell.on_key("BACK")
    assert stack.depth() == 1
    assert stack.top().module_name == "home"


def test_back_calls_destroy_if_available(ctx, theme):
    stack = NavStack()
    stack.push(FakeScreen("home"))
    top = FakeScreen("second")
    stack.push(top)
    shell = AppShell(stack, theme, ctx)
    shell.on_key("BACK")
    assert top.destroyed is True


def test_non_back_key_forwarded_to_top(ctx, theme):
    stack = NavStack()
    screen = FakeScreen()
    stack.push(screen)
    shell = AppShell(stack, theme, ctx)
    shell.on_key("UP")
    assert "UP" in screen.keys_received


def test_render_empty_stack_does_not_raise(ctx, theme):
    stack = NavStack()
    shell = AppShell(stack, theme, ctx)
    img = shell.render()
    assert isinstance(img, Image.Image)
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
pytest tests/test_app_shell.py -v
```

Expected: `ModuleNotFoundError: No module named 'flint.ui.app_shell'`

- [ ] **Step 3: Implement AppShell**

```python
# flint/ui/app_shell.py
from __future__ import annotations
from datetime import datetime
from typing import TYPE_CHECKING

from PIL import Image

from flint.display.config import DISPLAY_WIDTH, DISPLAY_HEIGHT, ScaledDraw, _default_font
from flint.ui.status_bar import StatusBar

if TYPE_CHECKING:
    from flint.core.context import FlintContext
    from flint.ui.nav_stack import NavStack
    from flint.ui.theme import Theme


class AppShell:
    def __init__(self, stack: "NavStack", theme: "Theme", ctx: "FlintContext") -> None:
        self._stack = stack
        self._theme = theme
        self._ctx = ctx
        self._status_bar = StatusBar()

    def on_key(self, key: str) -> None:
        if key == "BACK" and self._stack.depth() > 1:
            screen = self._stack.pop()
            if hasattr(screen, "destroy"):
                screen.destroy()
        elif self._stack.top():
            self._stack.top().on_key(key)

    def render(self) -> Image.Image:
        theme = self._theme
        img = Image.new("RGB", (DISPLAY_WIDTH, DISPLAY_HEIGHT))
        draw = ScaledDraw(img)

        # 1. Background
        draw.rectangle([0, 0, DISPLAY_WIDTH, DISPLAY_HEIGHT], fill=theme.bg)

        # 2. Active screen renders into full image (it respects layout bounds internally)
        screen = self._stack.top()
        if screen:
            screen.render(draw, img, theme)

        # 3. Status bar — rendered last so nothing overdaws it
        module_name = screen.module_name if screen else ""
        time_str = datetime.now().strftime("%H:%M")
        battery: int | None = None
        hal_battery = getattr(self._ctx.hal, "battery_level", None)
        if callable(hal_battery):
            try:
                battery = hal_battery()
            except Exception:
                battery = None

        self._status_bar.render(
            draw, img, theme,
            time_str=time_str,
            battery=battery,
            module_name=module_name,
        )

        # 4. Module label at bottom
        self._render_module_label(draw, theme, module_name)

        return img

    def _render_module_label(self, draw: ScaledDraw, theme: "Theme", module_name: str) -> None:
        font = _default_font(theme.font_size_sm)
        y = DISPLAY_HEIGHT - theme.module_label_h + theme.padding_y
        label_w = draw._draw.textlength(module_name, font=font)
        x = (DISPLAY_WIDTH - label_w) // 2
        draw.text((x, y), module_name, fill=theme.muted, font=font)
```

- [ ] **Step 4: Run tests**

```bash
pytest tests/test_app_shell.py -v
```

Expected: 6 tests PASS.

- [ ] **Step 5: Commit**

```bash
git add flint/ui/app_shell.py tests/test_app_shell.py
git commit -m "feat(ui): add AppShell"
```

---

## Task 8: Refactor Shell — thin wrapper

**Files:**
- Modify: `flint/shell/shell.py`
- Modify: `tests/test_shell.py`

- [ ] **Step 1: Update test_shell.py**

Replace the entire contents of `tests/test_shell.py` with:

```python
# tests/test_shell.py
import os
os.environ["FLINT_MOCK_HAL"] = "1"

import pytest
from PIL import Image
from flint.core.context import FlintContext
from flint.hal.factory import get_hal
from flint.core.registry import Registry
from flint.shell.shell import Shell


@pytest.fixture
def ctx():
    return FlintContext(hal=get_hal(), tool_id="")


@pytest.fixture
def registry():
    reg = Registry()
    reg.discover("tools")
    return reg


@pytest.fixture
def shell(ctx, registry):
    return Shell(ctx, registry)


def test_render_returns_320x170_image(shell):
    img = shell.render()
    assert isinstance(img, Image.Image)
    assert img.size == (320, 170)


def test_on_key_does_not_raise(shell):
    for key in ("RIGHT", "LEFT", "OK", "BACK", "UP", "DOWN"):
        shell.on_key(key)  # must not raise


def test_exit_sets_running_false(shell):
    assert shell._running is True
    shell.exit()
    assert shell._running is False


def test_navigate_into_category_and_back(shell):
    # Navigate right to cycle categories, then OK to enter, then BACK to return
    shell.on_key("RIGHT")
    shell.on_key("OK")   # enters category carousel
    shell.on_key("BACK") # pops back to home
    img = shell.render()
    assert img.size == (320, 170)


def test_navigate_into_tool_and_back(shell):
    shell.on_key("OK")   # enter first category
    shell.on_key("OK")   # open first tool
    shell.on_key("BACK") # back to category
    shell.on_key("BACK") # back to home
    img = shell.render()
    assert img.size == (320, 170)
```

- [ ] **Step 2: Run updated tests against old Shell — they should fail**

```bash
pytest tests/test_shell.py -v
```

Expected: some tests FAIL (old Shell API is incompatible with new tests — e.g., `ShellState` import missing, `select_tool` not tested).

- [ ] **Step 3: Rewrite Shell as thin wrapper**

```python
# flint/shell/shell.py
from __future__ import annotations
from typing import TYPE_CHECKING

from flint.ui.app_shell import AppShell
from flint.ui.carousel import CarouselItem, CarouselScreen
from flint.ui.nav_stack import NavStack
from flint.ui.theme import Theme
from flint.ui.tool_screen import ToolScreen

if TYPE_CHECKING:
    from flint.core.context import FlintContext
    from flint.core.registry import Registry
    from PIL import Image


def _build_home_carousel(
    registry: "Registry",
    stack: NavStack,
    ctx: "FlintContext",
) -> CarouselScreen:
    categories = registry.categories()

    def open_category(cat_index: int) -> None:
        cat = categories[cat_index]
        tools = [t for t in registry.all() if t.category == cat]

        def open_tool(tool_index: int) -> None:
            tool = tools[tool_index]
            stack.push(ToolScreen(tool, ctx))

        items = [CarouselItem(label=t.name, icon=getattr(t, "icon", None)) for t in tools]
        stack.push(CarouselScreen(items=items, on_select=open_tool, module_name=cat))

    items = [CarouselItem(label=cat, icon=None) for cat in categories]
    return CarouselScreen(items=items, on_select=open_category, module_name="Home")


class Shell:
    def __init__(
        self,
        ctx: "FlintContext",
        registry: "Registry",
        theme: Theme | None = None,
    ) -> None:
        theme = theme or Theme()
        stack = NavStack()
        stack.push(_build_home_carousel(registry, stack, ctx))
        self._app_shell = AppShell(stack, theme, ctx)
        self._running = True

    def on_key(self, key: str) -> None:
        self._app_shell.on_key(key)

    def render(self) -> "Image.Image":
        return self._app_shell.render()

    def exit(self) -> None:
        self._running = False
```

- [ ] **Step 4: Run all tests**

```bash
pytest tests/test_shell.py tests/test_app_shell.py tests/test_carousel.py tests/test_nav_stack.py tests/test_theme.py -v
```

Expected: all tests PASS.

- [ ] **Step 5: Commit**

```bash
git add flint/shell/shell.py tests/test_shell.py
git commit -m "refactor(shell): replace Shell with thin AppShell wrapper"
```

---

## Task 9: Delete obsolete files

**Files:**
- Delete: `flint/shell/menu.py`
- Delete: `flint/shell/tool_screen.py`

- [ ] **Step 1: Verify nothing imports them**

```bash
grep -r "from flint.shell.menu" /home/marivaldo/git/flint-py --include="*.py" | grep -v ".venv"
grep -r "from flint.shell.tool_screen" /home/marivaldo/git/flint-py --include="*.py" | grep -v ".venv"
```

Expected: no output (no remaining imports).

- [ ] **Step 2: Delete the files**

```bash
rm /home/marivaldo/git/flint-py/flint/shell/menu.py
rm /home/marivaldo/git/flint-py/flint/shell/tool_screen.py
```

- [ ] **Step 3: Run full test suite**

```bash
pytest --tb=short -q
```

Expected: all tests PASS, no import errors.

- [ ] **Step 4: Commit**

```bash
git add -u
git commit -m "chore(shell): remove obsolete menu.py and tool_screen.py"
```

---

## Task 10: Full integration smoke — run emulator

**Files:** none (verification only)

- [ ] **Step 1: Run linter**

```bash
cd /home/marivaldo/git/flint-py && source .venv/bin/activate && make lint
```

Expected: no errors from ruff or mypy on `flint/ui/` or `flint/shell/shell.py`.

- [ ] **Step 2: Run full test suite**

```bash
make test
```

Expected: all tests PASS.

- [ ] **Step 3: Run emulator**

```bash
make run
```

Expected: pygame window opens showing the carousel with categories. LEFT/RIGHT cycles categories. OK enters category. OK on a tool launches the tool. BACK returns. Ctrl+C exits cleanly.

- [ ] **Step 4: Final commit if any lint fixes were needed**

```bash
git add -p
git commit -m "fix(ui): address lint warnings"
```

---

## Self-review notes

- All spec sections covered: Theme ✓, Screen protocol ✓, NavStack ✓, StatusBar ✓, CarouselScreen (icon+label, circular nav, dots) ✓, ToolScreen ✓, AppShell (regions, BACK handling, destroy) ✓, Shell wrapper ✓, navigation flow ✓, tests ✓.
- `destroy()` on BACK is implemented in AppShell Task 7 and tested in `test_back_calls_destroy_if_available`.
- Type consistency: `module_name` is a `str` property in both `CarouselScreen` and `ToolScreen`, and read as `screen.module_name` in `AppShell._render_module_label` and `StatusBar`. Consistent throughout.
- `_default_font` is imported from `flint.display.config` — already public there.
- `draw._draw.textlength` accesses the underlying PIL `ImageDraw` via the existing `__getattr__` passthrough on `ScaledDraw`.
