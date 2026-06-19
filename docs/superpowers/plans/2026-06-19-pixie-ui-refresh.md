# Pixie UI Refresh (ADR-0010) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Extend the pixie UI kit with the full visual identity and interaction capabilities described in ADR-0010: three-slot font system with bold, enriched status bar, header breadcrumb + status annotation, rich list row model, two-column detail screen, range slider + async loading form rows, live header status text, virtual keyboard screen, modal with sprite, input-agnostic soft-key bar, and extended device capabilities — all without breaking any existing screen or widget.

**Architecture:** All changes live in `pixie/` (the standalone kit) and are wired into `flint/ui/` via thin re-exports and adapter updates. No tool code changes are required. Each subsystem is independent: later tasks depend only on font.py (Task 1) and soft_keys.py (Task 8), which must be completed first.

**Tech Stack:** Python 3.11+, Pillow (PIL), pytest. No new dependencies.

---

## Dependency order

```
Task 1 (font.py)  ──► all others read load_bold_font / load_display_font
Task 8 (SoftKeyBar) ──► Task 5 (DetailScreen), Task 7 (VirtualKeyboard), Task 9 (migrated screens)
Tasks 2–6, Task 10 are independent of each other once Task 1 is done.
```

Recommended execution order: 1 → 8 → 2 → 3 → 4 → 5 → 6 → 7 → 9 → 10

---

## File map

| File | Action | Purpose |
|------|--------|---------|
| `pixie/font.py` | Modify | Add `_display_ttf_path`, `_bold_ttf_path`, `load_display_font()`, `load_bold_font()` |
| `pixie/capabilities.py` | Modify | Add `has_dpad`, `soft_key_count` to `Capabilities` protocol and `MockCapabilities` |
| `pixie/theme_provider.py` | Modify | Add `value_max_w: int` to `ThemeProvider` and `MockThemeProvider` |
| `pixie/status_bar.py` | Modify | Add `connectivity`, `battery_style` parameters |
| `pixie/primitives.py` | Modify | Add `breadcrumb`, `status_text` params to `draw_tool_header` |
| `pixie/soft_keys.py` | Create | `SoftKey` dataclass + `SoftKeyBar` widget |
| `pixie/screens/list_menu_screen.py` | Modify | Replace `ListMenuItem` with `ListItem`; bold-selection; icon/value/section rendering |
| `pixie/screens/detail_screen.py` | Create | `DetailField` + `DetailScreen` two-column layout |
| `pixie/screens/form_screen_base.py` | Modify | Add `type="range"`, `step`, `loading` to `FormRow`; render slider; wire `SoftKeyBar` |
| `pixie/screens/virtual_keyboard_screen.py` | Create | D-pad-navigable on-screen keyboard |
| `pixie/widgets/modal.py` | Modify | Add `sprite: Image \| None` parameter |
| `flint/hal/capabilities.py` | Modify | Add `has_dpad`, `soft_key_count` to `DeviceCapabilities` |
| `flint/ui/screens/__init__.py` | Modify | Re-export `DetailScreen`, `VirtualKeyboardScreen` |
| `flint/ui/soft_keys.py` | Create | Re-export `SoftKey`, `SoftKeyBar` from pixie |
| `tests/pixie/test_font.py` | Create | Tests for three-slot font system |
| `tests/pixie/test_soft_keys.py` | Create | Tests for `SoftKeyBar` navigation and rendering |
| `tests/test_list_menu_screen.py` | Modify | Tests for `ListItem` rich model |
| `tests/test_form_screen_base.py` | Modify | Tests for `range` row type and `loading` flag |
| `tests/test_detail_screen.py` | Create | Tests for `DetailScreen` |
| `tests/test_virtual_keyboard_screen.py` | Create | Tests for `VirtualKeyboardScreen` |
| `tests/test_status_bar.py` | Create | Tests for enriched status bar |
| `tests/test_primitives.py` | Create | Tests for `draw_tool_header` new params |

---

## Task 1: Three-slot font system

**Files:**
- Modify: `pixie/font.py`
- Create: `tests/pixie/test_font.py`

- [ ] **Step 1: Write failing tests**

```python
# tests/pixie/test_font.py
from pixie import font as pixie_font


def setup_function():
    pixie_font.configure()  # reset to defaults


def test_load_font_falls_back_to_default_without_config():
    f = pixie_font.load_font(10)
    assert f is not None


def test_load_bold_font_falls_back_to_load_font_without_config():
    """With no bold TTF configured, load_bold_font must return a valid font (fallback to regular)."""
    f = pixie_font.load_bold_font(10)
    assert f is not None


def test_load_display_font_falls_back_to_load_font_without_config():
    """With no display TTF configured, load_display_font must return a valid font (fallback to regular)."""
    f = pixie_font.load_display_font(10)
    assert f is not None


def test_configure_accepts_display_and_bold_ttf(tmp_path):
    """configure() must accept display_ttf and bold_ttf kwargs without raising."""
    # Pass non-existent paths; load_display_font must fall back gracefully.
    pixie_font.configure(display_ttf="/nonexistent.ttf", bold_ttf="/nonexistent_bold.ttf")
    f = pixie_font.load_display_font(10)
    assert f is not None
    f2 = pixie_font.load_bold_font(10)
    assert f2 is not None


def test_configure_with_none_resets_to_fallback():
    pixie_font.configure(ttf=None, display_ttf=None, bold_ttf=None, icon_ttf=None)
    assert pixie_font.load_font(10) is not None
    assert pixie_font.load_bold_font(10) is not None
    assert pixie_font.load_display_font(10) is not None
```

- [ ] **Step 2: Run to confirm failure**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/pixie/test_font.py -v
```
Expected: `AttributeError: module 'pixie.font' has no attribute 'load_bold_font'`

- [ ] **Step 3: Implement the three-slot font system**

Replace the contents of `pixie/font.py` with:

```python
"""Configurable font loader for pixie.

Call ``configure()`` once at startup to point pixie at TTF files on disk.
Three font roles are supported:
- regular (body/menu): ``load_font()``
- bold (selected items, section labels): ``load_bold_font()``
- display (headers, large titles): ``load_display_font()``

If a role is unconfigured, its load function falls back to the next role
down: display → bold → regular → PIL built-in.
"""
from __future__ import annotations

from PIL import ImageFont

_ttf_path: str | None = None
_icon_ttf_path: str | None = None
_bold_ttf_path: str | None = None
_display_ttf_path: str | None = None


def configure(
    ttf: str | None = None,
    icon_ttf: str | None = None,
    bold_ttf: str | None = None,
    display_ttf: str | None = None,
) -> None:
    """Set TTF paths for all font roles. Pass None to reset a role to fallback."""
    global _ttf_path, _icon_ttf_path, _bold_ttf_path, _display_ttf_path
    _ttf_path = ttf
    _icon_ttf_path = icon_ttf
    _bold_ttf_path = bold_ttf
    _display_ttf_path = display_ttf


def load_font(size: int) -> ImageFont.ImageFont | ImageFont.FreeTypeFont:
    """Return the regular body font at *size* pixels. Never raises."""
    if _ttf_path:
        try:
            return ImageFont.truetype(_ttf_path, size)
        except Exception:
            pass
    return ImageFont.load_default()


def load_bold_font(size: int) -> ImageFont.ImageFont | ImageFont.FreeTypeFont:
    """Return the bold font at *size* pixels, falling back to regular."""
    if _bold_ttf_path:
        try:
            return ImageFont.truetype(_bold_ttf_path, size)
        except Exception:
            pass
    return load_font(size)


def load_display_font(size: int) -> ImageFont.ImageFont | ImageFont.FreeTypeFont:
    """Return the display/header font at *size* pixels, falling back to bold then regular."""
    if _display_ttf_path:
        try:
            return ImageFont.truetype(_display_ttf_path, size)
        except Exception:
            pass
    return load_bold_font(size)


def load_icon_font(size: int) -> ImageFont.ImageFont | ImageFont.FreeTypeFont:
    """Return the icon font at *size* pixels, falling back to regular."""
    if _icon_ttf_path:
        try:
            return ImageFont.truetype(_icon_ttf_path, size)
        except Exception:
            pass
    return load_font(size)
```

- [ ] **Step 4: Run tests to confirm pass**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/pixie/test_font.py -v
```
Expected: 5 tests pass.

- [ ] **Step 5: Confirm no existing tests broken**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/ -x -q 2>&1 | tail -5
```
Expected: same pass count as before this task.

- [ ] **Step 6: Commit**

```bash
git add pixie/font.py tests/pixie/test_font.py
git commit -m "feat(pixie): add bold and display font slots to font loader"
```

---

## Task 2: Enriched status bar

**Files:**
- Modify: `pixie/status_bar.py`
- Create: `tests/test_status_bar.py`

- [ ] **Step 1: Write failing tests**

```python
# tests/test_status_bar.py
import os
os.environ["FLINT_MOCK_HAL"] = "1"

from PIL import Image
from pixie.render_target import MockRenderTarget
from pixie.status_bar import StatusBar
from pixie.theme_provider import MockThemeProvider


def _render(**kwargs):
    img = Image.new("RGB", (320, 170))
    draw = MockRenderTarget(320, 170)
    bar = StatusBar()
    theme = MockThemeProvider()
    bar.render(
        draw, img, theme,
        time_str="13:37",
        battery=69,
        module_name="TEST",
        **kwargs,
    )


def test_render_without_new_params_does_not_raise():
    _render()


def test_render_with_connectivity_glyphs_does_not_raise():
    _render(connectivity=["", ""])  # FA wifi + 5G-style glyphs


def test_render_with_battery_style_icon_does_not_raise():
    _render(battery_style="icon")


def test_render_with_battery_style_text_does_not_raise():
    _render(battery_style="text")


def test_render_with_none_battery_and_connectivity_does_not_raise():
    _render(battery=None, connectivity=[""])
```

- [ ] **Step 2: Run to confirm failure**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_status_bar.py -v
```
Expected: `TypeError: render() got an unexpected keyword argument 'connectivity'`

- [ ] **Step 3: Implement enriched status bar**

Replace `pixie/status_bar.py` with:

```python
from __future__ import annotations
from typing import TYPE_CHECKING, Literal

from pixie.font import load_font, load_icon_font
from pixie.tokens import STONE_700, SUCCESS

if TYPE_CHECKING:
    from PIL import Image
    from pixie.render_target import RenderTarget
    from pixie.theme_provider import ThemeProvider

# Font Awesome battery glyphs (fa-solid-900.ttf)
_FA_BATTERY = ["", "", "", "", ""]  # 0%→100%


class StatusBar:
    def render(
        self,
        draw: "RenderTarget",
        img: "Image.Image",
        theme: "ThemeProvider",
        *,
        time_str: str,
        battery: int | None,
        module_name: str,
        status_icons: list[str] | None = None,
        connectivity: list[str] | None = None,
        battery_style: Literal["text", "icon"] = "text",
    ) -> None:
        w = img.width
        draw.rectangle(
            [0, 0, w, theme.status_bar_h],
            fill=theme.status_bg,
        )
        draw.line(
            [0, theme.status_bar_h, w, theme.status_bar_h],
            fill=STONE_700,
            width=1,
        )

        font = load_font(theme.font_size_sm)
        icon_font = load_icon_font(theme.font_size_sm)

        draw.text(
            (theme.padding_x, theme.padding_y),
            module_name.upper(),
            fill=theme.fg,
            font=font,
        )

        # Build right-side parts from right to left
        right_x = w - theme.padding_x

        # Time
        time_w = int(draw.textlength(time_str, font=font))
        right_x -= time_w
        draw.text((right_x, theme.padding_y), time_str, fill=theme.muted, font=font)
        right_x -= theme.padding_x

        # Battery
        if battery is not None:
            if battery_style == "icon":
                idx = min(4, battery * 5 // 100)
                glyph = _FA_BATTERY[idx]
                glyph_w = int(draw.textlength(glyph, font=icon_font))
                right_x -= glyph_w
                draw.text((right_x, theme.padding_y), glyph, fill=theme.fg, font=icon_font)
                right_x -= 2
                pct = f"{battery}%"
                pct_w = int(draw.textlength(pct, font=font))
                right_x -= pct_w
                draw.text((right_x, theme.padding_y), pct, fill=theme.muted, font=font)
            else:
                pct = f"{battery}%"
                pct_w = int(draw.textlength(pct, font=font))
                right_x -= pct_w
                draw.text((right_x, theme.padding_y), pct, fill=theme.muted, font=font)
            right_x -= theme.padding_x

        # Connectivity glyphs (rendered right-to-left before battery)
        if connectivity:
            for glyph in reversed(connectivity):
                glyph_w = int(draw.textlength(glyph, font=icon_font))
                right_x -= glyph_w
                draw.text((right_x, theme.padding_y), glyph, fill=SUCCESS, font=icon_font)
                right_x -= 2

        # Legacy status_icons (FA glyphs from runtime services)
        if status_icons:
            for glyph in reversed(status_icons):
                glyph_w = int(draw.textlength(glyph, font=icon_font))
                right_x -= glyph_w
                draw.text((right_x, theme.padding_y), glyph, fill=SUCCESS, font=icon_font)
                right_x -= 2
```

- [ ] **Step 4: Run tests**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_status_bar.py -v
```
Expected: 5 tests pass.

- [ ] **Step 5: Run full suite**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/ -x -q 2>&1 | tail -5
```

- [ ] **Step 6: Commit**

```bash
git add pixie/status_bar.py tests/test_status_bar.py
git commit -m "feat(pixie): add connectivity glyphs and battery icon to status bar"
```

---

## Task 3: Header breadcrumb and live status annotation

**Files:**
- Modify: `pixie/primitives.py` — `draw_tool_header`
- Modify: `pixie/nav_stack.py` — add `breadcrumb()` method
- Create: `tests/test_primitives.py`

- [ ] **Step 1: Write failing tests**

```python
# tests/test_primitives.py
import os
os.environ["FLINT_MOCK_HAL"] = "1"

from PIL import Image
from pixie.render_target import MockRenderTarget
from pixie.primitives import draw_tool_header, HEADER_H
from pixie.nav_stack import NavStack


def _draw_and_img():
    img = Image.new("RGB", (320, 170))
    draw = MockRenderTarget(320, 170)
    return draw, img


def test_draw_tool_header_no_new_params():
    draw, img = _draw_and_img()
    h = draw_tool_header(draw, img, "PING")
    assert h == HEADER_H


def test_draw_tool_header_with_breadcrumb():
    draw, img = _draw_and_img()
    h = draw_tool_header(draw, img, "PING", breadcrumb=["Network", "Ping"])
    assert h == HEADER_H


def test_draw_tool_header_with_status_text():
    draw, img = _draw_and_img()
    h = draw_tool_header(draw, img, "NMAP", status_text="4 hosts up")
    assert h == HEADER_H


def test_draw_tool_header_with_breadcrumb_and_status_text():
    draw, img = _draw_and_img()
    h = draw_tool_header(draw, img, "WIFI", breadcrumb=["Network", "Wi-Fi"], status_text="Scanning")
    assert h == HEADER_H


def test_nav_stack_breadcrumb_empty():
    stack = NavStack()
    assert stack.breadcrumb() == []


def test_nav_stack_breadcrumb_uses_module_name():
    class FakeScreen:
        module_name = "Network"
        def render(self, *a): pass
        def on_key(self, k): pass

    class FakeScreen2:
        module_name = "Wi-Fi"
        def render(self, *a): pass
        def on_key(self, k): pass

    stack = NavStack()
    stack.push(FakeScreen())
    stack.push(FakeScreen2())
    assert stack.breadcrumb() == ["Network", "Wi-Fi"]
```

- [ ] **Step 2: Run to confirm failure**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_primitives.py -v
```
Expected: failures on `breadcrumb` kwarg and `NavStack.breadcrumb`.

- [ ] **Step 3: Update `draw_tool_header` in `pixie/primitives.py`**

Find the existing `draw_tool_header` function and replace it with:

```python
def draw_tool_header(
    draw: Any,
    img: "Image.Image",
    title: str,
    *,
    title_color: tuple[int, int, int] = TEXT_PRIMARY,
    bg_color: tuple[int, int, int] = BG_SECONDARY,
    sep_color: tuple[int, int, int] = STONE_700,
    breadcrumb: list[str] | None = None,
    status_text: str | None = None,
) -> int:
    """Draw header strip + title/breadcrumb + optional status annotation.

    Returns HEADER_H.
    """
    from pixie.font import load_display_font
    w = img.width
    draw.rectangle([(0, 0), (w, HEADER_H)], fill=bg_color)

    if breadcrumb:
        crumb_font = load_display_font(TEXT_SIZE["xs"])
        trail = " > ".join(breadcrumb)
        draw.text((4, 3), trail, font=crumb_font, fill=title_color)
    else:
        draw.text((4, 3), title, font=_load_font_fn(TEXT_SIZE["sm"]), fill=title_color)

    if status_text:
        ann_font = _load_font_fn(TEXT_SIZE["xs"])
        try:
            aw = int(draw.textlength(status_text, font=ann_font))
        except Exception:
            aw = len(status_text) * 5
        draw.text((w - aw - 4, 3), status_text, font=ann_font, fill=TEXT_ACCENT)

    draw.line([(0, HEADER_H), (w, HEADER_H)], fill=sep_color, width=1)
    return HEADER_H
```

Also add `TEXT_ACCENT` to the imports at the top of `draw_tool_header`'s import block if not already present (it is already imported in `primitives.py` via tokens).

- [ ] **Step 4: Add `breadcrumb()` to `pixie/nav_stack.py`**

Add this method to the `NavStack` class after `depth()`:

```python
def breadcrumb(self) -> list[str]:
    """Return module_name of each screen in stack order (bottom to top)."""
    return [
        s.module_name
        for s in self._stack
        if hasattr(s, "module_name") and s.module_name
    ]
```

- [ ] **Step 5: Run tests**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_primitives.py -v
```
Expected: 7 tests pass.

- [ ] **Step 6: Run full suite**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/ -x -q 2>&1 | tail -5
```

- [ ] **Step 7: Commit**

```bash
git add pixie/primitives.py pixie/nav_stack.py tests/test_primitives.py
git commit -m "feat(pixie): add breadcrumb and status_text to draw_tool_header; NavStack.breadcrumb()"
```

---

## Task 4: Extended device capabilities

**Files:**
- Modify: `pixie/capabilities.py`
- Modify: `pixie/theme_provider.py` — add `value_max_w`
- Modify: `flint/hal/capabilities.py`

- [ ] **Step 1: Write failing tests**

```python
# tests/pixie/test_capabilities.py  (add to existing file)
# Append these test functions to tests/pixie/test_capabilities.py:

def test_mock_capabilities_has_dpad_default_false():
    from pixie.capabilities import MockCapabilities
    caps = MockCapabilities()
    assert caps.has_dpad is False


def test_mock_capabilities_has_soft_key_count_default_four():
    from pixie.capabilities import MockCapabilities
    caps = MockCapabilities()
    assert caps.soft_key_count == 4


def test_mock_capabilities_dpad_true():
    from pixie.capabilities import MockCapabilities
    caps = MockCapabilities(has_dpad=True, soft_key_count=0)
    assert caps.has_dpad is True
    assert caps.soft_key_count == 0
```

- [ ] **Step 2: Run to confirm failure**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/pixie/test_capabilities.py -v
```
Expected: `AttributeError: 'MockCapabilities' object has no attribute 'has_dpad'`

- [ ] **Step 3: Update `pixie/capabilities.py`**

```python
from __future__ import annotations
from typing import Protocol, runtime_checkable


@runtime_checkable
class Capabilities(Protocol):
    @property
    def has_keyboard(self) -> bool: ...
    @property
    def display_width(self) -> int: ...
    @property
    def display_height(self) -> int: ...
    @property
    def has_dpad(self) -> bool: ...
    @property
    def soft_key_count(self) -> int: ...


class MockCapabilities:
    def __init__(
        self,
        has_keyboard: bool = True,
        display_width: int = 320,
        display_height: int = 170,
        has_dpad: bool = False,
        soft_key_count: int = 4,
    ) -> None:
        self._has_keyboard = has_keyboard
        self._display_width = display_width
        self._display_height = display_height
        self._has_dpad = has_dpad
        self._soft_key_count = soft_key_count

    @property
    def has_keyboard(self) -> bool:
        return self._has_keyboard

    @property
    def display_width(self) -> int:
        return self._display_width

    @property
    def display_height(self) -> int:
        return self._display_height

    @property
    def has_dpad(self) -> bool:
        return self._has_dpad

    @property
    def soft_key_count(self) -> int:
        return self._soft_key_count
```

- [ ] **Step 4: Update `flint/hal/capabilities.py`**

```python
from __future__ import annotations
from dataclasses import dataclass


@dataclass(frozen=True)
class DeviceCapabilities:
    """Static description of what the current device can do."""
    has_keyboard: bool
    display_width: int
    display_height: int
    has_dpad: bool = False
    soft_key_count: int = 4
```

- [ ] **Step 5: Add `value_max_w` to `pixie/theme_provider.py`**

In `ThemeProvider` protocol add:
```python
    @property
    def value_max_w(self) -> int: ...
```

In `MockThemeProvider` add:
```python
    value_max_w: int = 80
```

- [ ] **Step 6: Run tests**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/pixie/test_capabilities.py tests/test_capabilities.py -v
```
Expected: all pass.

- [ ] **Step 7: Run full suite**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/ -x -q 2>&1 | tail -5
```

- [ ] **Step 8: Commit**

```bash
git add pixie/capabilities.py pixie/theme_provider.py flint/hal/capabilities.py
git commit -m "feat(pixie/hal): add has_dpad, soft_key_count to Capabilities; value_max_w to ThemeProvider"
```

---

## Task 5: Rich list row model

**Files:**
- Modify: `pixie/screens/list_menu_screen.py` — replace `ListMenuItem` with `ListItem`
- Modify: `tests/test_list_menu_screen.py` — extend with rich-model tests

- [ ] **Step 1: Write failing tests** (append to `tests/test_list_menu_screen.py`)

```python
# Append to tests/test_list_menu_screen.py

from pixie.screens.list_menu_screen import ListItem


def _make_rich_screen(items):
    selected = []
    screen = ListMenuScreen(items=items, on_select=lambda i: selected.append(i), module_name="Test")
    return screen, selected


def test_listitem_section_rows_are_skipped_by_down():
    items = [
        ListItem(label="Group A", is_section=True),
        ListItem(label="Item 1"),
        ListItem(label="Item 2"),
    ]
    screen, _ = _make_rich_screen(items)
    # index starts at 0 (section). DOWN must skip to index 1.
    assert screen._index == 1  # sections are skipped on init


def test_listitem_section_skipped_upward():
    items = [
        ListItem(label="Item 1"),
        ListItem(label="Group B", is_section=True),
        ListItem(label="Item 2"),
    ]
    screen, _ = _make_rich_screen(items)
    screen.on_key("DOWN")
    screen.on_key("DOWN")  # should land on Item 2 (index 2), skipping index 1
    assert screen._index == 2


def test_listitem_with_icon_and_value_renders_without_crash():
    from PIL import Image
    from flint.display.config import ScaledDraw, DISPLAY_WIDTH, DISPLAY_HEIGHT
    from flint.ui.theme import Theme
    items = [
        ListItem(label="Desktop", icon="", value="Ports: 4 open", value_color=(0, 255, 157)),
        ListItem(label="Camera", icon="", value="Ports: 0 open"),
    ]
    screen, _ = _make_rich_screen(items)
    img = Image.new("RGB", (DISPLAY_WIDTH, DISPLAY_HEIGHT))
    draw = ScaledDraw(img)
    screen.render(draw, img, Theme())


def test_listitem_back_compat_with_listmenuitem():
    """ListMenuItem must still be importable for backward compatibility."""
    from pixie.screens.list_menu_screen import ListMenuItem
    item = ListMenuItem(label="Old item")
    assert item.label == "Old item"


def test_listitem_value_color_none_uses_theme_muted():
    items = [ListItem(label="Item", value="42", value_color=None)]
    screen, _ = _make_rich_screen(items)
    # Just checking the model; rendering tested separately
    assert items[0].value_color is None
```

- [ ] **Step 2: Run to confirm failures**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_list_menu_screen.py -v -k "listitem"
```
Expected: ImportError or AttributeError on `ListItem`.

- [ ] **Step 3: Implement `ListItem` in `pixie/screens/list_menu_screen.py`**

Replace the existing `ListMenuItem` dataclass and update `ListMenuScreen` as follows. Keep `ListMenuItem` as an alias for backward compatibility.

```python
from __future__ import annotations
from dataclasses import dataclass
from typing import Callable, TYPE_CHECKING, Any

from pixie.focus import FocusRing
from pixie.font import load_font, load_icon_font, load_bold_font
from pixie.key_hints import render_key_hints, HINT_H
from pixie.tokens import STONE_700
from pixie.widgets.scrollbar import draw_scrollbar

if TYPE_CHECKING:
    from PIL import Image
    from pixie.render_target import RenderTarget

_EXIT_ICON = chr(0xF011)  # fa-power-off


@dataclass
class ListItem:
    label: str
    icon: str | None = None
    value: str | None = None
    value_color: tuple | None = None
    is_section: bool = False
    bold: bool = False


# Backward-compatible alias
ListMenuItem = ListItem


class ListMenuScreen:
    def __init__(
        self,
        items: list[ListItem],
        on_select: Callable[[int], None],
        module_name: str = "",
        show_exit: bool = False,
    ) -> None:
        self._on_select = on_select
        self._module_name = module_name
        self._show_exit = show_exit
        self._exit_index: int | None = None

        if show_exit:
            self._items = list(items) + [ListItem(label="Exit", icon=_EXIT_ICON)]
            self._exit_index = len(self._items) - 1
        else:
            self._items = list(items)

        first_selectable = self._first_selectable(0)
        self._focus = FocusRing(max(1, len(self._items)))
        if first_selectable > 0:
            for _ in range(first_selectable):
                self._focus.move_next()
        self._scroll_offset = 0

    def _first_selectable(self, from_idx: int) -> int:
        for i in range(from_idx, len(self._items)):
            if not self._items[i].is_section:
                return i
        return from_idx

    def _prev_selectable(self, from_idx: int) -> int:
        for i in range(from_idx - 1, -1, -1):
            if not self._items[i].is_section:
                return i
        return from_idx

    @property
    def module_name(self) -> str:
        return self._module_name

    @property
    def _index(self) -> int:
        return self._focus.index

    def on_key(self, key: str) -> str | None:
        if not self._items:
            return None
        if key == "DOWN":
            next_idx = self._first_selectable(self._focus.index + 1)
            if next_idx > self._focus.index:
                # advance focus ring to next_idx
                steps = next_idx - self._focus.index
                for _ in range(steps):
                    self._focus.move_next()
            else:
                # wrap — find first selectable from top
                wrapped = self._first_selectable(0)
                diff = (len(self._items) - self._focus.index) + wrapped
                for _ in range(diff):
                    self._focus.move_next()
            self._follow_selection()
        elif key == "UP":
            prev_idx = self._prev_selectable(self._focus.index)
            if prev_idx < self._focus.index:
                steps = self._focus.index - prev_idx
                for _ in range(steps):
                    self._focus.move_prev()
            else:
                # wrap to last selectable
                last = self._prev_selectable(len(self._items))
                diff = (self._focus.index) + (len(self._items) - last)
                for _ in range(diff):
                    self._focus.move_prev()
            self._follow_selection()
        elif key in ("OK", "ENTER"):
            if self._exit_index is not None and self._focus.index == self._exit_index:
                return "QUIT"
            self._on_select(self._focus.index)
        elif key == "BACK":
            return "BACK"
        elif key == "LONG_BACK":
            return "QUIT"
        return None

    def _follow_selection(self, visible: int = 8) -> None:
        idx = self._focus.index
        if idx < self._scroll_offset:
            self._scroll_offset = idx
        elif idx >= self._scroll_offset + visible:
            self._scroll_offset = idx - visible + 1

    def _has_icons(self) -> bool:
        return any(item.icon is not None for item in self._items)

    def render(self, draw: "RenderTarget", img: "Image.Image", theme: Any) -> None:
        w, h = img.width, img.height
        row_h = theme.font_size_sm + theme.padding_y + 4
        top = theme.status_bar_h + theme.padding_y
        bottom = h - HINT_H - theme.padding_y
        content_h = bottom - top
        visible = max(1, content_h // row_h)

        self._follow_selection(visible)

        font_reg = load_font(theme.font_size_sm)
        font_bold = load_bold_font(theme.font_size_sm)
        icon_font = load_icon_font(theme.font_size_sm)
        has_icons = self._has_icons()
        icon_col_w = theme.font_size_sm + 4 if has_icons else 0

        y = top
        for rel_i in range(visible):
            abs_i = self._scroll_offset + rel_i
            if abs_i >= len(self._items):
                break
            item = self._items[abs_i]
            selected = (abs_i == self._focus.index) and not item.is_section

            if selected:
                draw.rectangle([0, y - 2, w, y + theme.font_size_sm + 2], fill=STONE_700)

            x = theme.padding_x

            if has_icons:
                if item.icon:
                    draw.text(
                        (x, y),
                        item.icon,
                        fill=theme.accent if selected else theme.muted,
                        font=icon_font,
                    )
                x += icon_col_w

            label_font = font_bold if (selected or item.bold or item.is_section) else font_reg
            label_color = theme.muted if item.is_section else (theme.fg if selected else theme.muted)
            draw.text((x, y), item.label.upper(), fill=label_color, font=label_font)

            if item.value is not None:
                val_font = font_bold if selected else font_reg
                val_color = item.value_color if item.value_color is not None else (
                    theme.fg if selected else theme.muted
                )
                # Truncate value to value_max_w if theme provides it
                max_w = getattr(theme, "value_max_w", 80)
                val_text = item.value
                try:
                    if draw.textlength(val_text, font=val_font) > max_w:
                        while val_text and draw.textlength(val_text + "…", font=val_font) > max_w:
                            val_text = val_text[:-1]
                        val_text += "…"
                    val_w = int(draw.textlength(val_text, font=val_font))
                except Exception:
                    val_w = len(val_text) * 6
                draw.text((w - val_w - theme.padding_x - 4, y), val_text, fill=val_color, font=val_font)

            y += row_h

        draw_scrollbar(
            draw,
            x=w - 4,
            y_top=top,
            height=content_h,
            total=len(self._items),
            visible=visible,
            offset=self._scroll_offset,
            accent=theme.accent,
        )

        hints = [("▲▼", "Scroll"), ("OK", "Open")]
        if self._show_exit:
            hints.append(("BACK 1s", "Exit app"))
        else:
            hints.append(("BACK", "Back"))
        render_key_hints(draw, img, hints=hints)
```

- [ ] **Step 4: Run tests**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_list_menu_screen.py -v
```
Expected: all pass.

- [ ] **Step 5: Run full suite**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/ -x -q 2>&1 | tail -5
```

- [ ] **Step 6: Commit**

```bash
git add pixie/screens/list_menu_screen.py tests/test_list_menu_screen.py
git commit -m "feat(pixie): rich ListItem model with icon, value, value_color, section rows, bold-selection"
```

---

## Task 6: Range slider and async loading in FormScreenBase

**Files:**
- Modify: `pixie/screens/form_screen_base.py` — add `type="range"`, `step`, `loading` to `FormRow`
- Modify: `tests/test_form_screen_base.py` — extend with range/loading tests

- [ ] **Step 1: Write failing tests** (append to `tests/test_form_screen_base.py`)

```python
# Append to tests/test_form_screen_base.py

def test_range_row_renders_without_crash():
    from PIL import Image
    from flint.display.config import ScaledDraw, DISPLAY_WIDTH, DISPLAY_HEIGHT
    from flint.ui.theme import Theme
    rows = [FormRow(key="vol", label="Volume", type="range", default=50, min=0, max=100)]
    screen = FormScreenBase("Audio", rows)
    img = Image.new("RGB", (DISPLAY_WIDTH, DISPLAY_HEIGHT))
    draw = ScaledDraw(img)
    screen.render(draw, img, Theme())


def test_range_row_right_increments_by_step():
    rows = [FormRow(key="vol", label="Volume", type="range", default=50, min=0, max=100, step=5)]
    screen = FormScreenBase("Audio", rows)
    screen.on_key("RIGHT")
    assert screen.values["vol"] == 55


def test_range_row_left_decrements_by_step():
    rows = [FormRow(key="vol", label="Volume", type="range", default=50, min=0, max=100, step=5)]
    screen = FormScreenBase("Audio", rows)
    screen.on_key("LEFT")
    assert screen.values["vol"] == 45


def test_range_row_clamps_at_max():
    rows = [FormRow(key="vol", label="Volume", type="range", default=100, min=0, max=100)]
    screen = FormScreenBase("Audio", rows)
    screen.on_key("RIGHT")
    assert screen.values["vol"] == 100


def test_range_row_clamps_at_min():
    rows = [FormRow(key="vol", label="Volume", type="range", default=0, min=0, max=100)]
    screen = FormScreenBase("Audio", rows)
    screen.on_key("LEFT")
    assert screen.values["vol"] == 0


def test_loading_row_left_right_has_no_effect():
    rows = [FormRow(key="station", label="Station", type="string", default="", loading=True)]
    screen = FormScreenBase("Radio", rows)
    screen.on_key("RIGHT")
    assert screen.values["station"] == ""


def test_loading_row_renders_without_crash():
    from PIL import Image
    from flint.display.config import ScaledDraw, DISPLAY_WIDTH, DISPLAY_HEIGHT
    from flint.ui.theme import Theme
    rows = [FormRow(key="station", label="Station", type="string", default="", loading=True)]
    screen = FormScreenBase("Radio", rows)
    img = Image.new("RGB", (DISPLAY_WIDTH, DISPLAY_HEIGHT))
    draw = ScaledDraw(img)
    screen.render(draw, img, Theme())
```

- [ ] **Step 2: Run to confirm failures**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_form_screen_base.py -v -k "range or loading"
```
Expected: `TypeError` on unknown `FormRow` fields `step` and `loading`.

- [ ] **Step 3: Update `FormRow` dataclass in `pixie/screens/form_screen_base.py`**

Add `step` and `loading` fields to the existing `FormRow` dataclass:

```python
@dataclass
class FormRow:
    key: str
    label: str
    type: str  # "string" | "int" | "bool" | "enum" | "iface" | "readonly" | "range"
    default: Any
    required: bool = False
    min: int | None = None
    max: int | None = None
    step: int = 1
    choices: list[str] = field(default_factory=list)
    description: str = ""
    flags: list[str] = field(default_factory=list)
    loading: bool = False
```

- [ ] **Step 4: Handle `loading` in `on_key`**

In `FormScreenBase.on_key`, inside the `row = self._rows[self._index]` branch, add at the start:

```python
        if row.loading:
            return None
```

- [ ] **Step 5: Handle `range` and `loading` rendering in `FormScreenBase.render`**

In the render loop, after the existing `val_display` computation, replace it with:

```python
            if row.loading:
                val_display = "Updating..."
                val_color = t.muted
                draw.text((vx, y + 1), val_display, fill=val_color, font=font_sm)
            elif row.type == "range":
                # Draw filled bar
                bar_x0 = label_x + label_w
                bar_x1 = value_right - 28  # leave room for pct label
                bar_w = bar_x1 - bar_x0
                rmin = row.min if row.min is not None else 0
                rmax = row.max if row.max is not None else 100
                ratio = (self._values.get(row.key, rmin) - rmin) / max(1, rmax - rmin)
                filled_w = int(bar_w * ratio)
                bar_color = t.accent if selected else STONE_700
                draw.rectangle([bar_x0, y + 2, bar_x1, y + _ROW_H - 4], fill=None, outline=bar_color, width=1)
                if filled_w > 0:
                    draw.rectangle([bar_x0 + 1, y + 3, bar_x0 + filled_w, y + _ROW_H - 5], fill=bar_color)
                pct = f"{int(self._values.get(row.key, rmin))}%"
                draw.text((bar_x1 + 2, y + 1), pct, fill=val_color, font=font_sm)
            else:
                draw.text((vx, y + 1), val_display, fill=val_color, font=font_sm)
```

- [ ] **Step 6: Handle `range` in `on_key`**

In the `key in ("LEFT", "RIGHT")` branch, add `elif row.type == "range":`:

```python
            elif row.type == "range":
                step = row.step if row.step > 0 else 1
                v = int(self._values[row.key]) + (step if key == "RIGHT" else -step)
                if row.min is not None:
                    v = max(row.min, v)
                if row.max is not None:
                    v = min(row.max, v)
                self._values[row.key] = v
```

- [ ] **Step 7: Run tests**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_form_screen_base.py -v
```
Expected: all pass.

- [ ] **Step 8: Run full suite**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/ -x -q 2>&1 | tail -5
```

- [ ] **Step 9: Commit**

```bash
git add pixie/screens/form_screen_base.py tests/test_form_screen_base.py
git commit -m "feat(pixie): add range slider row type and async loading state to FormScreenBase"
```

---

## Task 7: Modal with sprite

**Files:**
- Modify: `pixie/widgets/modal.py`
- Modify: `tests/test_widgets.py` — append modal sprite test

- [ ] **Step 1: Write failing test** (append to `tests/test_widgets.py`)

```python
# Append to tests/test_widgets.py

def test_modal_with_sprite_does_not_crash():
    import os
    os.environ["FLINT_MOCK_HAL"] = "1"
    from PIL import Image
    from pixie.render_target import MockRenderTarget
    from pixie.widgets.modal import Modal

    sprite = Image.new("RGB", (40, 40), color=(255, 165, 0))
    modal = Modal(
        title="Advice",
        message="Use TCP Connect\nfor service info.",
        sprite=sprite,
    )
    img = Image.new("RGB", (320, 170))
    draw = MockRenderTarget(320, 170)
    modal.render(draw, img)


def test_modal_without_sprite_unchanged():
    import os
    os.environ["FLINT_MOCK_HAL"] = "1"
    from PIL import Image
    from pixie.render_target import MockRenderTarget
    from pixie.widgets.modal import Modal

    modal = Modal(title="Confirm", message="Are you sure?")
    img = Image.new("RGB", (320, 170))
    draw = MockRenderTarget(320, 170)
    modal.render(draw, img)
```

- [ ] **Step 2: Run to confirm failure**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_widgets.py -v -k "sprite"
```
Expected: `TypeError: Modal.__init__() got an unexpected keyword argument 'sprite'`

- [ ] **Step 3: Update `pixie/widgets/modal.py`**

Add `sprite` parameter to `__init__` and update `render`:

```python
from __future__ import annotations
from typing import Callable, TYPE_CHECKING

from pixie.font import load_font
from pixie.tokens import BG_ELEVATED, STONE_600, TEXT_INVERSE, VOID, TEXT_SIZE, CYAN_500, TEXT_MUTED

if TYPE_CHECKING:
    from PIL import Image
    from pixie.render_target import RenderTarget
    from pixie.theme_provider import ThemeProvider


class Modal:
    """Confirmation overlay drawn on top of the current screen."""

    def __init__(
        self,
        title: str,
        message: str,
        confirm: str = "YES",
        cancel: str = "NO",
        on_result: Callable[[bool], None] = lambda _: None,
        sprite: "Image.Image | None" = None,
    ) -> None:
        self._title = title
        self._message = message
        self._confirm = confirm
        self._cancel = cancel
        self._on_result = on_result
        self._sprite = sprite
        self._focus = 0
        self._active = True

    @property
    def active(self) -> bool:
        return self._active

    def on_key(self, key: str) -> None:
        if key in ("LEFT", "RIGHT"):
            self._focus = 1 - self._focus
        elif key == "OK":
            self._active = False
            self._on_result(self._focus == 0)
        elif key == "BACK":
            self._active = False
            self._on_result(False)

    def render(
        self,
        draw: "RenderTarget",
        img: "Image.Image",
        theme: "ThemeProvider | None" = None,
    ) -> None:
        from PIL import Image as PILImage
        w, h = img.width, img.height
        pad_x, pad_y = 24, 40
        box_x0, box_y0 = pad_x, pad_y
        box_x1, box_y1 = w - pad_x, h - pad_y

        draw.rectangle([0, 0, w, h], fill=VOID)
        draw.rectangle([box_x0, box_y0, box_x1, box_y1], fill=BG_ELEVATED)
        draw.rectangle([box_x0, box_y0, box_x1, box_y1], outline=STONE_600, width=1)

        font_sm = load_font(TEXT_SIZE["sm"])
        font_xs = load_font(TEXT_SIZE["xs"])
        accent = theme.accent if theme else CYAN_500
        muted  = theme.muted  if theme else TEXT_MUTED

        draw.text((box_x0 + 8, box_y0 + 6), self._title, fill=accent, font=font_sm)
        draw.line([(box_x0, box_y0 + 18), (box_x1, box_y0 + 18)], fill=STONE_600, width=1)

        content_x0 = box_x0
        msg_y = box_y0 + 22

        if self._sprite is not None:
            # Left half: sprite; right half: text
            box_w = box_x1 - box_x0
            sprite_area_w = box_w // 2 - 4
            sprite_area_h = box_y1 - msg_y - 24
            scaled = self._sprite.resize(
                (sprite_area_w, sprite_area_h),
                resample=PILImage.NEAREST,
            )
            img.paste(scaled, (box_x0 + 4, msg_y))
            content_x0 = box_x0 + sprite_area_w + 8

        for line in self._message.split("\n"):
            draw.text((content_x0 + 8, msg_y), line, fill=TEXT_INVERSE, font=font_xs)
            msg_y += 12

        btn_y = box_y1 - 20
        mid_x = (box_x0 + box_x1) // 2

        confirm_fill = accent if self._focus == 0 else None
        confirm_text = TEXT_INVERSE if self._focus == 0 else muted
        cancel_fill  = accent if self._focus == 1 else None
        cancel_text  = TEXT_INVERSE if self._focus == 1 else muted

        draw.rectangle([box_x0 + 8, btn_y, mid_x - 4, btn_y + 14], fill=confirm_fill, outline=accent, width=1)
        draw.text((box_x0 + 14, btn_y + 2), self._confirm, fill=confirm_text, font=font_xs)
        draw.rectangle([mid_x + 4, btn_y, box_x1 - 8, btn_y + 14], fill=cancel_fill, outline=muted, width=1)
        draw.text((mid_x + 10, btn_y + 2), self._cancel, fill=cancel_text, font=font_xs)
```

- [ ] **Step 4: Run tests**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_widgets.py -v -k "modal or sprite"
```
Expected: pass.

- [ ] **Step 5: Run full suite**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/ -x -q 2>&1 | tail -5
```

- [ ] **Step 6: Commit**

```bash
git add pixie/widgets/modal.py tests/test_widgets.py
git commit -m "feat(pixie): add optional sprite image to Modal overlay"
```

---

## Task 8: SoftKeyBar — input-agnostic footer actions

**Files:**
- Create: `pixie/soft_keys.py`
- Create: `tests/pixie/test_soft_keys.py`
- Create: `flint/ui/soft_keys.py` (re-export)

- [ ] **Step 1: Write failing tests**

```python
# tests/pixie/test_soft_keys.py
import os
os.environ["FLINT_MOCK_HAL"] = "1"

from pixie.soft_keys import SoftKey, SoftKeyBar


def _bar(*labels_actions):
    keys = [SoftKey(label=l, action=a) for l, a in labels_actions]
    return SoftKeyBar(keys)


def test_initial_focus_is_zero():
    bar = _bar(("Close", "BACK"), ("Start", "RUN"))
    assert bar.focused_index == 0


def test_right_moves_focus():
    bar = _bar(("Close", "BACK"), ("Start", "RUN"))
    bar.on_key("RIGHT")
    assert bar.focused_index == 1


def test_right_wraps():
    bar = _bar(("Close", "BACK"), ("Start", "RUN"))
    bar.on_key("RIGHT")
    bar.on_key("RIGHT")
    assert bar.focused_index == 0


def test_left_wraps():
    bar = _bar(("Close", "BACK"), ("Start", "RUN"))
    bar.on_key("LEFT")
    assert bar.focused_index == 1


def test_ok_returns_action():
    bar = _bar(("Close", "BACK"), ("Start", "RUN"))
    bar.on_key("RIGHT")
    result = bar.on_key("OK")
    assert result == "RUN"


def test_ok_on_first_returns_first_action():
    bar = _bar(("Close", "BACK"), ("Start", "RUN"))
    result = bar.on_key("OK")
    assert result == "BACK"


def test_disabled_key_skipped():
    bar = SoftKeyBar([
        SoftKey(label="Skip", action="SKIP", enabled=False),
        SoftKey(label="Start", action="RUN"),
    ])
    # Focus starts at 0 (disabled). on_key RIGHT should land at 1.
    bar.on_key("RIGHT")
    assert bar.focused_index == 1


def test_key1_activates_first_slot_on_cardputer():
    bar = _bar(("Close", "BACK"), ("Start", "RUN"), ("Help", "HELP"))
    result = bar.on_key("KEY1")
    assert result == "BACK"


def test_key2_activates_second_slot():
    bar = _bar(("Close", "BACK"), ("Start", "RUN"), ("Help", "HELP"))
    result = bar.on_key("KEY2")
    assert result == "RUN"


def test_render_does_not_crash():
    from PIL import Image
    from pixie.render_target import MockRenderTarget
    from pixie.theme_provider import MockThemeProvider
    from pixie.capabilities import MockCapabilities
    bar = _bar(("Close", "BACK"), ("Start", "RUN"))
    img = Image.new("RGB", (320, 170))
    draw = MockRenderTarget(320, 170)
    bar.render(draw, img, MockThemeProvider(), caps=MockCapabilities())


def test_render_dpad_mode_does_not_crash():
    from PIL import Image
    from pixie.render_target import MockRenderTarget
    from pixie.theme_provider import MockThemeProvider
    from pixie.capabilities import MockCapabilities
    bar = _bar(("Close", "BACK"), ("Adjust", "ADJUST"), ("Start", "RUN"))
    img = Image.new("RGB", (320, 170))
    draw = MockRenderTarget(320, 170)
    bar.render(draw, img, MockThemeProvider(), caps=MockCapabilities(has_dpad=True, soft_key_count=0))
```

- [ ] **Step 2: Run to confirm failure**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/pixie/test_soft_keys.py -v
```
Expected: `ModuleNotFoundError: No module named 'pixie.soft_keys'`

- [ ] **Step 3: Create `pixie/soft_keys.py`**

```python
"""Input-agnostic soft-key footer bar.

SoftKeyBar replaces key_hints.py for new screens.  It renders differently
depending on device capabilities:
- Cardputer (soft_key_count > 0): each slot shows its label; KEY1–KEY4 activate
- Flipper One (has_dpad=True, soft_key_count=0): focused slot has a filled
  border; LEFT/RIGHT navigate slots, OK activates.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from pixie.font import load_font
from pixie.tokens import STONE_700, TEXT_SIZE

if TYPE_CHECKING:
    from PIL import Image
    from pixie.render_target import RenderTarget
    from pixie.theme_provider import ThemeProvider
    from pixie.capabilities import Capabilities

_BAR_H = 14
BAR_H = _BAR_H


@dataclass
class SoftKey:
    label: str
    action: str
    enabled: bool = True


class SoftKeyBar:
    def __init__(self, keys: list[SoftKey]) -> None:
        self._keys = keys[:4]  # max 4 slots
        # Start focus on first enabled key
        self._focus = self._first_enabled(0)

    def _first_enabled(self, from_idx: int) -> int:
        for i in range(from_idx, len(self._keys)):
            if self._keys[i].enabled:
                return i
        return from_idx

    def _prev_enabled(self, from_idx: int) -> int:
        for i in range(from_idx - 1, -1, -1):
            if self._keys[i].enabled:
                return i
        # wrap
        for i in range(len(self._keys) - 1, from_idx, -1):
            if self._keys[i].enabled:
                return i
        return from_idx

    def _next_enabled(self, from_idx: int) -> int:
        for i in range(from_idx + 1, len(self._keys)):
            if self._keys[i].enabled:
                return i
        # wrap
        for i in range(0, from_idx):
            if self._keys[i].enabled:
                return i
        return from_idx

    @property
    def focused_index(self) -> int:
        return self._focus

    def on_key(self, key: str) -> str | None:
        if key == "RIGHT":
            self._focus = self._next_enabled(self._focus)
            return None
        if key == "LEFT":
            self._focus = self._prev_enabled(self._focus)
            return None
        if key == "OK":
            k = self._keys[self._focus]
            if k.enabled:
                return k.action
            return None
        # Cardputer function keys KEY1–KEY4 map directly to slots
        for i, kname in enumerate(("KEY1", "KEY2", "KEY3", "KEY4")):
            if key == kname and i < len(self._keys) and self._keys[i].enabled:
                return self._keys[i].action
        return None

    def render(
        self,
        draw: "RenderTarget",
        img: "Image.Image",
        theme: "ThemeProvider",
        caps: "Capabilities | None" = None,
    ) -> None:
        w, h = img.width, img.height
        y0 = h - _BAR_H

        draw.line([(0, y0), (w, y0)], fill=STONE_700, width=1)

        if not self._keys:
            return

        font = load_font(TEXT_SIZE["xs"])
        n = len(self._keys)
        slot_w = w // n

        has_dpad = caps.has_dpad if caps else False

        for i, key in enumerate(self._keys):
            x0 = i * slot_w
            x1 = x0 + slot_w - 1
            focused = (i == self._focus)
            enabled = key.enabled

            label_color = theme.fg if (focused and enabled) else (
                theme.muted if enabled else STONE_700
            )

            if focused and has_dpad:
                # D-pad mode: filled background on focused slot
                draw.rectangle([x0, y0 + 1, x1, h - 1], fill=STONE_700)

            # Border on all slots (tab style)
            draw.rectangle([x0, y0 + 1, x1, h - 1], fill=None, outline=STONE_700, width=1)
            if focused:
                draw.rectangle([x0, y0 + 1, x1, h - 1], fill=None, outline=theme.accent, width=1)

            # Center label
            try:
                lw = int(draw.textlength(key.label, font=font))
            except Exception:
                lw = len(key.label) * 5
            lx = x0 + (slot_w - lw) // 2
            draw.text((lx, y0 + 2), key.label, fill=label_color, font=font)
```

- [ ] **Step 4: Create `flint/ui/soft_keys.py`**

```python
from pixie.soft_keys import SoftKey, SoftKeyBar, BAR_H

__all__ = ["SoftKey", "SoftKeyBar", "BAR_H"]
```

- [ ] **Step 5: Run tests**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/pixie/test_soft_keys.py -v
```
Expected: all pass.

- [ ] **Step 6: Run full suite**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/ -x -q 2>&1 | tail -5
```

- [ ] **Step 7: Commit**

```bash
git add pixie/soft_keys.py flint/ui/soft_keys.py tests/pixie/test_soft_keys.py
git commit -m "feat(pixie): add SoftKeyBar — input-agnostic footer action widget"
```

---

## Task 9: DetailScreen — two-column key-value view

**Files:**
- Create: `pixie/screens/detail_screen.py`
- Create: `tests/test_detail_screen.py`
- Modify: `flint/ui/screens/__init__.py` — add re-export

Depends on: Task 8 (SoftKeyBar)

- [ ] **Step 1: Write failing tests**

```python
# tests/test_detail_screen.py
import os
os.environ["FLINT_MOCK_HAL"] = "1"

from pixie.screens.detail_screen import DetailField, DetailScreen


def _screen(fields=None):
    if fields is None:
        fields = [
            DetailField(label="IPv4", value="192.168.0.1"),
            DetailField(label="OS", value="Linux"),
            DetailField(label="MAC", value="aa:bb:cc:dd:ee:ff"),
            DetailField(label="Vendor", value="Intel"),
        ]
    return DetailScreen(title="HOST INFO", fields=fields)


def test_back_returns_back():
    screen = _screen()
    assert screen.on_key("BACK") == "BACK"


def test_custom_soft_key_action():
    from pixie.soft_keys import SoftKey
    screen = DetailScreen(
        title="HOST",
        fields=[DetailField(label="IP", value="10.0.0.1")],
        soft_keys=[SoftKey(label="Close", action="BACK"), SoftKey(label="Scan", action="SCAN")],
    )
    screen.on_key("RIGHT")  # move focus to Scan
    result = screen.on_key("OK")
    assert result == "SCAN"


def test_render_does_not_crash():
    from PIL import Image
    from flint.display.config import ScaledDraw, DISPLAY_WIDTH, DISPLAY_HEIGHT
    from flint.ui.theme import Theme
    screen = _screen()
    img = Image.new("RGB", (DISPLAY_WIDTH, DISPLAY_HEIGHT))
    draw = ScaledDraw(img)
    screen.render(draw, img, Theme())


def test_render_with_color_override_does_not_crash():
    from PIL import Image
    from flint.display.config import ScaledDraw, DISPLAY_WIDTH, DISPLAY_HEIGHT
    from flint.ui.theme import Theme
    fields = [DetailField(label="Status", value="Open", color=(0, 255, 157))]
    screen = DetailScreen(title="PORT", fields=fields)
    img = Image.new("RGB", (DISPLAY_WIDTH, DISPLAY_HEIGHT))
    draw = ScaledDraw(img)
    screen.render(draw, img, Theme())


def test_module_name_matches_title():
    screen = _screen()
    assert screen.module_name == "HOST INFO"


def test_detail_screen_importable_from_flint_ui():
    from flint.ui.screens import DetailScreen as DS
    assert DS is not None
```

- [ ] **Step 2: Run to confirm failure**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_detail_screen.py -v
```
Expected: `ModuleNotFoundError: No module named 'pixie.screens.detail_screen'`

- [ ] **Step 3: Create `pixie/screens/detail_screen.py`**

```python
"""Two-column key-value detail screen."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, TYPE_CHECKING

from pixie.font import load_font
from pixie.primitives import draw_tool_header, HEADER_H
from pixie.soft_keys import SoftKey, SoftKeyBar, BAR_H
from pixie.tokens import TEXT_SIZE

if TYPE_CHECKING:
    from PIL import Image
    from pixie.render_target import RenderTarget

_ROW_H = 14
_PAD_X = 6
_PAD_Y = 4


@dataclass
class DetailField:
    label: str
    value: str
    color: tuple | None = None


class DetailScreen:
    def __init__(
        self,
        title: str,
        fields: list[DetailField],
        breadcrumb: list[str] | None = None,
        soft_keys: list[SoftKey] | None = None,
    ) -> None:
        self._title = title
        self._fields = fields
        self._breadcrumb = breadcrumb
        self._soft_key_bar = SoftKeyBar(
            soft_keys if soft_keys is not None else [SoftKey(label="Close", action="BACK")]
        )

    @property
    def module_name(self) -> str:
        return self._title

    def on_key(self, key: str) -> str | None:
        if key == "BACK":
            return "BACK"
        result = self._soft_key_bar.on_key(key)
        if result == "BACK":
            return "BACK"
        return result

    def render(self, draw: "RenderTarget", img: "Image.Image", theme: Any = None) -> None:
        from pixie.theme_provider import MockThemeProvider
        t = theme if theme is not None else MockThemeProvider()
        w, h = img.width, img.height

        draw.rectangle([(0, 0), (w, h)], fill=t.bg)
        draw_tool_header(draw, img, self._title, breadcrumb=self._breadcrumb,
                         title_color=t.fg, bg_color=t.status_bg)

        font_lbl = load_font(t.font_size_xs)
        font_val = load_font(t.font_size_sm)

        content_top = HEADER_H + _PAD_Y
        content_h = h - content_top - BAR_H - _PAD_Y

        # Split fields into two columns
        total = len(self._fields)
        half = (total + 1) // 2
        col_w = (w - _PAD_X * 2) // 2

        for col in range(2):
            x_base = _PAD_X + col * col_w
            for row_i in range(half):
                field_i = col * half + row_i
                if field_i >= total:
                    break
                field = self._fields[field_i]
                y = content_top + row_i * _ROW_H
                if y + _ROW_H > h - BAR_H:
                    break
                draw.text((x_base, y), field.label.upper(), fill=t.muted, font=font_lbl)
                val_color = field.color if field.color is not None else t.fg
                draw.text((x_base, y + 5), field.value, fill=val_color, font=font_val)

        self._soft_key_bar.render(draw, img, t)
```

- [ ] **Step 4: Update `flint/ui/screens/__init__.py`**

Add `DetailScreen` and `DetailField` to the re-exports:

```python
from pixie.screens.param_screen import ParamScreen, ParamDef
from pixie.screens.output_screen import OutputScreen
from pixie.screens.rich_output_screen import RichOutputScreen, WidgetLayout
from pixie.screens.file_browser_screen import FileBrowserScreen
from pixie.screens.warning_screen import WarningScreen
from pixie.screens.detail_screen import DetailScreen, DetailField

__all__ = [
    "ParamScreen", "ParamDef",
    "OutputScreen",
    "RichOutputScreen", "WidgetLayout",
    "FileBrowserScreen",
    "WarningScreen",
    "DetailScreen", "DetailField",
]
```

- [ ] **Step 5: Run tests**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_detail_screen.py -v
```
Expected: all pass.

- [ ] **Step 6: Run full suite**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/ -x -q 2>&1 | tail -5
```

- [ ] **Step 7: Commit**

```bash
git add pixie/screens/detail_screen.py flint/ui/screens/__init__.py tests/test_detail_screen.py
git commit -m "feat(pixie): add DetailScreen two-column key-value layout"
```

---

## Task 10: VirtualKeyboardScreen

**Files:**
- Create: `pixie/screens/virtual_keyboard_screen.py`
- Create: `tests/test_virtual_keyboard_screen.py`
- Modify: `flint/ui/screens/__init__.py` — add re-export

Depends on: Task 8 (SoftKeyBar)

- [ ] **Step 1: Write failing tests**

```python
# tests/test_virtual_keyboard_screen.py
import os
os.environ["FLINT_MOCK_HAL"] = "1"

from pixie.screens.virtual_keyboard_screen import VirtualKeyboardScreen


def _kb(initial=""):
    results = []
    screen = VirtualKeyboardScreen(initial=initial, title="Input", on_done=results.append)
    return screen, results


def test_initial_value():
    screen, _ = _kb("hello")
    assert screen.current_value == "hello"


def test_ok_on_done_key_calls_callback():
    screen, results = _kb("hi")
    # Navigate to Done button area
    result = screen.on_key("DONE")
    assert results == ["hi"]


def test_back_cancels_without_callback():
    screen, results = _kb("hi")
    r = screen.on_key("BACK")
    assert r == "BACK"
    assert results == []


def test_navigate_right_moves_col():
    screen, _ = _kb()
    col_before = screen.focused_col
    screen.on_key("RIGHT")
    assert screen.focused_col != col_before or screen.focused_col == len(screen.current_row) - 1


def test_navigate_down_moves_row():
    screen, _ = _kb()
    row_before = screen.focused_row
    screen.on_key("DOWN")
    assert screen.focused_row > row_before or screen.focused_row == len(screen._layers[screen._layer]) - 1


def test_ok_inserts_focused_character():
    screen, _ = _kb()
    # Move to 'a' (first char in first row of lowercase layer after space)
    # Default layout: row 0 = "qwertyuiop", row 1 = "asdfghjkl", etc.
    # focused_col=0, focused_row=0 → 'q'
    screen.on_key("OK")
    assert screen.current_value == "q"


def test_backspace_removes_last_char():
    screen, _ = _kb("ab")
    screen.on_key("BACKSPACE")
    assert screen.current_value == "a"


def test_shift_toggles_layer():
    screen, _ = _kb()
    layer_before = screen._layer
    screen.on_key("SHIFT")
    assert screen._layer != layer_before


def test_render_does_not_crash():
    from PIL import Image
    from flint.display.config import ScaledDraw, DISPLAY_WIDTH, DISPLAY_HEIGHT
    from flint.ui.theme import Theme
    screen, _ = _kb("test")
    img = Image.new("RGB", (DISPLAY_WIDTH, DISPLAY_HEIGHT))
    draw = ScaledDraw(img)
    screen.render(draw, img, Theme())


def test_importable_from_flint_ui():
    from flint.ui.screens import VirtualKeyboardScreen as VKS
    assert VKS is not None
```

- [ ] **Step 2: Run to confirm failure**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_virtual_keyboard_screen.py -v
```
Expected: `ModuleNotFoundError: No module named 'pixie.screens.virtual_keyboard_screen'`

- [ ] **Step 3: Create `pixie/screens/virtual_keyboard_screen.py`**

```python
"""D-pad-navigable on-screen keyboard screen.

Three layers: lowercase (0), uppercase (1), numbers+symbols (2).
Physical keyboard characters are also accepted when present (Cardputer).
"""
from __future__ import annotations

from typing import Callable, Any, TYPE_CHECKING

from pixie.font import load_font, load_bold_font
from pixie.primitives import HEADER_H, draw_tool_header
from pixie.soft_keys import SoftKey, SoftKeyBar, BAR_H
from pixie.tokens import STONE_700, TEXT_SIZE

if TYPE_CHECKING:
    from PIL import Image
    from pixie.render_target import RenderTarget

_LAYERS: list[list[str]] = [
    # Layer 0: lowercase
    ["q", "w", "e", "r", "t", "y", "u", "i", "o", "p"],
    ["a", "s", "d", "f", "g", "h", "j", "k", "l"],
    ["z", "x", "c", "v", "b", "n", "m", ".", ",", "-"],
    ["SHIFT", "123", " ", "BACKSPACE"],
]
_LAYERS_UPPER: list[list[str]] = [
    ["Q", "W", "E", "R", "T", "Y", "U", "I", "O", "P"],
    ["A", "S", "D", "F", "G", "H", "J", "K", "L"],
    ["Z", "X", "C", "V", "B", "N", "M", ".", ",", "-"],
    ["shift", "123", " ", "BACKSPACE"],
]
_LAYERS_NUMS: list[list[str]] = [
    ["1", "2", "3", "4", "5", "6", "7", "8", "9", "0"],
    ["!", "@", "#", "$", "%", "^", "&", "*", "(", ")"],
    ["-", "_", "=", "+", "[", "]", "{", "}", ";", ":"],
    ["abc", "ABC", " ", "BACKSPACE"],
]

_ALL_LAYERS = [_LAYERS, _LAYERS_UPPER, _LAYERS_NUMS]
_KEY_H = 12
_KEY_PAD = 2
_TEXT_TOP = 22


class VirtualKeyboardScreen:
    def __init__(
        self,
        initial: str = "",
        title: str = "",
        on_done: Callable[[str], None] = lambda v: None,
    ) -> None:
        self._value = list(initial)
        self._title = title
        self._on_done = on_done
        self._layer = 0  # 0=lower, 1=upper, 2=nums
        self._row = 0
        self._col = 0
        self._soft_bar = SoftKeyBar([
            SoftKey(label="Cancel", action="BACK"),
            SoftKey(label="Done", action="DONE"),
        ])

    @property
    def module_name(self) -> str:
        return self._title or "KEYBOARD"

    @property
    def current_value(self) -> str:
        return "".join(self._value)

    @property
    def focused_row(self) -> int:
        return self._row

    @property
    def focused_col(self) -> int:
        return self._col

    @property
    def current_row(self) -> list[str]:
        return _ALL_LAYERS[self._layer][self._row]

    def _clamp_col(self) -> None:
        row = self.current_row
        if self._col >= len(row):
            self._col = len(row) - 1

    def on_key(self, key: str) -> str | None:
        layer = _ALL_LAYERS[self._layer]
        rows = layer

        if key == "DONE":
            self._on_done(self.current_value)
            return "BACK"

        if key == "BACK":
            return "BACK"

        if key == "BACKSPACE":
            if self._value:
                self._value.pop()
            return None

        if key == "UP":
            self._row = max(0, self._row - 1)
            self._clamp_col()
            return None

        if key == "DOWN":
            self._row = min(len(rows) - 1, self._row + 1)
            self._clamp_col()
            return None

        if key == "LEFT":
            self._col = max(0, self._col - 1)
            return None

        if key == "RIGHT":
            row = self.current_row
            self._col = min(len(row) - 1, self._col + 1)
            return None

        if key == "SHIFT":
            self._layer = 1 if self._layer != 1 else 0
            return None

        # Soft bar handles OK / KEY1 / KEY2
        result = self._soft_bar.on_key(key)
        if result is not None:
            if result == "BACK":
                return "BACK"
            if result == "DONE":
                self._on_done(self.current_value)
                return "BACK"
            return result

        if key == "OK":
            ch = self.current_row[self._col]
            if ch == "BACKSPACE":
                if self._value:
                    self._value.pop()
            elif ch in ("SHIFT", "shift"):
                self._layer = 1 if self._layer != 1 else 0
            elif ch in ("123",):
                self._layer = 2
            elif ch in ("abc",):
                self._layer = 0
            elif ch in ("ABC",):
                self._layer = 1
            else:
                self._value.append(ch)
                if self._layer == 1:  # auto-revert to lower after one uppercase letter
                    self._layer = 0
            return None

        # Physical key input (Cardputer)
        if len(key) == 1 and key.isprintable():
            self._value.append(key)
            return None

        return None

    def render(self, draw: "RenderTarget", img: "Image.Image", theme: Any = None) -> None:
        from pixie.theme_provider import MockThemeProvider
        t = theme if theme is not None else MockThemeProvider()
        w, h = img.width, img.height

        draw.rectangle([(0, 0), (w, h)], fill=t.bg)
        draw_tool_header(draw, img, self._title or "KEYBOARD", title_color=t.fg, bg_color=t.status_bg)

        # Text field strip
        field_y = HEADER_H + 2
        field_h = 14
        draw.rectangle([4, field_y, w - 4, field_y + field_h], fill=None, outline=t.accent, width=1)
        display_val = "".join(self._value) + "_"
        font_sm = load_font(t.font_size_sm)
        draw.text((6, field_y + 2), display_val, fill=t.fg, font=font_sm)

        # Keyboard grid
        layer = _ALL_LAYERS[self._layer]
        kb_top = field_y + field_h + _KEY_PAD + 2
        font_key = load_font(t.font_size_xs)
        font_key_sel = load_bold_font(t.font_size_xs)

        for ri, row in enumerate(layer):
            n_keys = len(row)
            key_w = max(10, (w - _KEY_PAD * 2) // max(10, n_keys) - _KEY_PAD)
            row_w = n_keys * (key_w + _KEY_PAD)
            x_start = (w - row_w) // 2
            y = kb_top + ri * (_KEY_H + _KEY_PAD)

            if y + _KEY_H > h - BAR_H - 2:
                break

            for ci, ch in enumerate(row):
                x0 = x_start + ci * (key_w + _KEY_PAD)
                x1 = x0 + key_w
                selected = (ri == self._row and ci == self._col)
                outline = t.accent if selected else STONE_700
                fill = STONE_700 if selected else None
                draw.rectangle([x0, y, x1, y + _KEY_H], fill=fill, outline=outline, width=1)
                label = ch if len(ch) <= 3 else ch[:3]
                kfont = font_key_sel if selected else font_key
                try:
                    lw = int(draw.textlength(label, font=kfont))
                except Exception:
                    lw = len(label) * 5
                lx = x0 + (key_w - lw) // 2
                draw.text((lx, y + 2), label, fill=t.fg if selected else t.muted, font=kfont)

        self._soft_bar.render(draw, img, t)
```

- [ ] **Step 4: Add re-export to `flint/ui/screens/__init__.py`**

```python
from pixie.screens.param_screen import ParamScreen, ParamDef
from pixie.screens.output_screen import OutputScreen
from pixie.screens.rich_output_screen import RichOutputScreen, WidgetLayout
from pixie.screens.file_browser_screen import FileBrowserScreen
from pixie.screens.warning_screen import WarningScreen
from pixie.screens.detail_screen import DetailScreen, DetailField
from pixie.screens.virtual_keyboard_screen import VirtualKeyboardScreen

__all__ = [
    "ParamScreen", "ParamDef",
    "OutputScreen",
    "RichOutputScreen", "WidgetLayout",
    "FileBrowserScreen",
    "WarningScreen",
    "DetailScreen", "DetailField",
    "VirtualKeyboardScreen",
]
```

- [ ] **Step 5: Run tests**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_virtual_keyboard_screen.py -v
```
Expected: all pass.

- [ ] **Step 6: Run full suite**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/ -x -q 2>&1 | tail -5
```

- [ ] **Step 7: Commit**

```bash
git add pixie/screens/virtual_keyboard_screen.py flint/ui/screens/__init__.py tests/test_virtual_keyboard_screen.py
git commit -m "feat(pixie): add VirtualKeyboardScreen for D-pad text entry"
```

---

## Final: Lint and integration check

- [ ] **Run lint**

```bash
make lint
```
Expected: no ruff or mypy errors. Fix any type annotation issues (primarily `tuple` without subscript — use `tuple[int, int, int]` in type hints if mypy complains).

- [ ] **Run full test suite one last time**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/ -q 2>&1 | tail -10
```
Expected: green.

- [ ] **Final commit if any lint fixes were needed**

```bash
git add -p  # stage only lint fixes
git commit -m "chore(pixie): fix type annotations after UI refresh"
```

---

## Self-review checklist

**Spec coverage:**
- [x] §1 Three-slot font (regular/bold/display) → Task 1
- [x] §2 Status bar connectivity + battery icon → Task 2
- [x] §3 Header breadcrumb + status_text → Task 3
- [x] §4 Rich ListItem (icon, value, value_color, section, bold-selection) → Task 5
- [x] §5 DetailScreen two-column → Task 9
- [x] §6 FormRow range + loading → Task 6
- [x] §7 Header status_text annotation → Task 3
- [x] §8 VirtualKeyboardScreen → Task 10
- [x] §9 Modal with sprite → Task 7
- [x] §10 SoftKeyBar → Task 8
- [x] §11 DeviceCapabilities has_dpad + soft_key_count → Task 4

**Font assets not included in this plan:** Born2bSportyV2.ttf, haxrcorp4089.ttf, and bold variant must be added separately to `flint/assets/fonts/` after license verification. The font loader is ready to use them via `configure()`.

**Backward compatibility:** ListMenuItem alias preserved. key_hints.py kept. FormRow gains new optional fields with defaults. All existing callers unaffected.
