# F1 Help System Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Reserve F1 universally for contextual help across all tools — every tool opens a scrollable InfoPanel overlay on F1, with help content defined via `help_text` (string) or `help_painter` (rich callback).

**Architecture:** `ToolScreen` intercepts F1 before it reaches any tool; it builds an `InfoPanel` from the tool's `help_text` or `help_painter`. `InfoPanel` gains UP/DOWN scroll support. The `FlintTool` protocol gains two optional attributes. All tools define `help_text`. Tools with KEY1=redundant-alias remove that alias; KEY1 is effectively freed for non-redundant uses only.

**Tech Stack:** Python, Pillow (PIL), pixie widget layer, pytest.

---

## File Map

| File | Action | Responsibility |
|------|--------|---------------|
| `pixie/widgets/info_panel.py` | Modify | Add scroll offset, UP/DOWN handling, ▲▼ indicators |
| `pixie/keys.py` | Modify | Add `F1 = "KEY1"` alias so `"F1"` is a valid key name |
| `flint/core/tool.py` | Modify | Add `help_text` and `help_painter` to `FlintTool` protocol |
| `flint/ui/tool_screen.py` | Modify | Intercept F1, open `InfoPanel`, route UP/DOWN/BACK to panel |
| `tools/system/home.py` | Modify | Migrate TAB→help to F1, move painter to `help_painter` |
| `tools/lora/lora_radio.py` | Modify | Remove redundant KEY1 alias; add `help_text` |
| `tools/nfc/nfc_scan.py` | Modify | Remove redundant KEY1 alias; add `help_text` |
| `tools/ble/findmy_beacon.py` | Modify | Remove redundant KEY1 alias; add `help_text` |
| `tools/ir/tvbgone.py` | Modify | Remove redundant KEY1 alias; add `help_text` |
| `tools/rf/rf_scan.py` | Modify | Remove redundant KEY1 alias; add `help_text` |
| `tools/net/anomaly_detector.py` | Modify | Remove redundant KEY1 alias; add `help_text` |
| `tools/net/cctv_scanner.py` | Modify | Remove redundant KEY1 alias; add `help_text` |
| `tools/rf/nrf24_mousejack.py` | Modify | Remove redundant KEY1 alias; add `help_text` |
| All other tools under `tools/` | Modify | Add `help_text` only |
| `tests/test_info_panel.py` | Modify | Add scroll tests |
| `tests/test_tool_screen_f1_help.py` | Create | F1 interception and routing tests |
| `adr/architecture/0012-action-key-priority-order.md` | Modify | Update F1 row to "Help (reserved)" |
| `adr/architecture/0014-f1-help-standard.md` | Create | New ADR documenting the full contract |
| `tools/CLAUDE.md` | Modify | Add mandatory help_text section |
| `docs/tool-development.md` | Modify | Add step for writing help_text |

---

## Task 1: Add F1 alias to pixie/keys.py

**Files:**
- Modify: `pixie/keys.py`

The key name for the first function key needs to be `"F1"` in `ToolScreen` interception. Currently `KEY1 = "KEY1"`. We add `F1 = "KEY1"` so both names resolve to the same string — tools that still use KEY1 for non-redundant actions keep working; ToolScreen checks for `"KEY1"` (same value).

- [ ] **Step 1: Read the file**

Read `pixie/keys.py` to confirm current contents (already seen: `KEY1 = "KEY1"`).

- [ ] **Step 2: Add F1 alias**

Edit `pixie/keys.py`, add after the KEY1 line:

```python
F1 = "KEY1"   # alias — ToolScreen reserves this for help
```

- [ ] **Step 3: Run lint**

```bash
make lint
```
Expected: no errors.

- [ ] **Step 4: Commit**

```bash
git add pixie/keys.py
git commit -m "feat(keys): add F1 alias for KEY1 — reserved for help"
```

---

## Task 2: Add scroll support to InfoPanel

**Files:**
- Modify: `pixie/widgets/info_panel.py`
- Modify: `tests/test_info_panel.py`

`InfoPanel` needs to scroll content that is taller than its body rect. The painter signature is extended to return the total content height (`int | None`). If `None`, no scroll (backwards-compatible). Scroll state is `_scroll_offset: int`.

- [ ] **Step 1: Write failing tests**

Append to `tests/test_info_panel.py`:

```python
def test_scroll_offset_starts_at_zero():
    p = _panel()
    assert p._scroll_offset == 0


def test_down_increments_offset_when_content_overflows():
    draw, img = _make()
    # painter reports content_height = 200, rect height ≈ 114
    def tall_painter(d, i, rect):
        return 200
    p = InfoPanel(title="T", painter=tall_painter)
    p.render(draw, img)   # sets _content_height
    p.on_key("DOWN")
    assert p._scroll_offset > 0


def test_up_does_not_go_below_zero():
    draw, img = _make()
    def tall_painter(d, i, rect):
        return 200
    p = InfoPanel(title="T", painter=tall_painter)
    p.render(draw, img)
    p.on_key("UP")
    assert p._scroll_offset == 0


def test_scroll_clamped_to_content():
    draw, img = _make()
    def tall_painter(d, i, rect):
        return 200
    p = InfoPanel(title="T", painter=tall_painter)
    p.render(draw, img)
    for _ in range(50):
        p.on_key("DOWN")
    # offset must not exceed content_height - rect_height
    rect_h = img.height - 28 * 2 - 22 - 4  # approx body rect height
    assert p._scroll_offset <= 200 - rect_h


def test_noop_painter_returns_none_no_scroll():
    draw, img = _make()
    p = _panel()  # uses _noop_painter which returns None
    p.render(draw, img)
    p.on_key("DOWN")
    assert p._scroll_offset == 0


def test_render_with_scroll_does_not_crash():
    draw, img = _make()
    def tall_painter(d, i, rect):
        return 200
    p = InfoPanel(title="T", painter=tall_painter)
    p.render(draw, img)
    p.on_key("DOWN")
    p.render(draw, img)  # second render at offset > 0
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_info_panel.py -v -k "scroll"
```
Expected: FAIL (AttributeError: `_scroll_offset` not found or similar).

- [ ] **Step 3: Implement scroll in InfoPanel**

`MockRenderTarget.to_image()` does not exist in this codebase. Use the rect-shift approach: pass the painter a body rect shifted upward by `_scroll_offset`, so painter draws higher; the surrounding panel rectangle clips content naturally above the visible area.

Replace `pixie/widgets/info_panel.py` entirely:

```python
from __future__ import annotations

from typing import Callable, TYPE_CHECKING

from pixie.font import load_font
from pixie.tokens import BG_ELEVATED, STONE_600, VOID, TEXT_SIZE, CYAN_500

if TYPE_CHECKING:
    from PIL import Image
    from pixie.render_target import RenderTarget
    from pixie.theme_provider import ThemeProvider

Rect = tuple[int, int, int, int]
# Painter returns total content height (int) to enable scroll, or None for no scroll.
Painter = Callable[["RenderTarget", "Image.Image", Rect], "int | None"]

_LINE_STEP = TEXT_SIZE["sm"] + 2


class InfoPanel:
    """Generic content overlay closed by BACK. Body drawn by a painter callback.

    If the painter returns an int, it is treated as the total content height in
    pixels and UP/DOWN scroll the body. Painters returning None disable scroll.
    Scroll is implemented by shifting the body rect upward; content above the
    visible area is naturally clipped by the panel border drawn on top.
    """

    def __init__(self, title: str, painter: Painter) -> None:
        self._title = title
        self._painter = painter
        self._active = True
        self._scroll_offset: int = 0
        self._content_height: int | None = None
        self._body_rect: Rect | None = None

    @property
    def active(self) -> bool:
        return self._active

    def on_key(self, key: str) -> bool:
        if key == "BACK":
            self._active = False
            return True
        if key in ("DOWN", "UP") and self._content_height is not None and self._body_rect is not None:
            rect_h = self._body_rect[3] - self._body_rect[1]
            max_offset = max(0, self._content_height - rect_h)
            if key == "DOWN":
                self._scroll_offset = min(self._scroll_offset + _LINE_STEP, max_offset)
            else:
                self._scroll_offset = max(self._scroll_offset - _LINE_STEP, 0)
        return True  # always consume

    def render(
        self,
        draw: "RenderTarget",
        img: "Image.Image",
        theme: "ThemeProvider | None" = None,
    ) -> None:
        w, h = img.width, img.height
        pad_x, pad_y = 20, 28
        x0, y0 = pad_x, pad_y
        x1, y1 = w - pad_x, h - pad_y

        accent = theme.accent if theme else CYAN_500

        draw.rectangle([0, 0, w, h], fill=VOID)
        draw.rectangle([x0, y0, x1, y1], fill=BG_ELEVATED)
        draw.rectangle([x0, y0, x1, y1], outline=STONE_600, width=1)

        font_sm = load_font(TEXT_SIZE["sm"])
        draw.text((x0 + 8, y0 + 5), self._title, fill=accent, font=font_sm)
        draw.line([(x0, y0 + 18), (x1, y0 + 18)], fill=STONE_600, width=1)

        body_rect: Rect = (x0 + 4, y0 + 22, x1 - 4, y1 - 4)
        self._body_rect = body_rect

        # Shift the rect upward by scroll_offset so the painter draws starting
        # at the right logical position; content above y0+22 is drawn but then
        # covered when we redraw the panel border.
        scrolled_rect: Rect = (
            body_rect[0],
            body_rect[1] - self._scroll_offset,
            body_rect[2],
            body_rect[3] - self._scroll_offset + (self._content_height or 0),
        )
        content_h = self._painter(draw, img, scrolled_rect)
        if isinstance(content_h, int):
            self._content_height = content_h

        # Redraw border to clip overflowed content at the top
        draw.rectangle([x0, y0, x1, y0 + 22], fill=BG_ELEVATED)
        draw.rectangle([x0, y0, x1, y1], outline=STONE_600, width=1)
        draw.text((x0 + 8, y0 + 5), self._title, fill=accent, font=font_sm)
        draw.line([(x0, y0 + 18), (x1, y0 + 18)], fill=STONE_600, width=1)

        # Scroll indicators
        if self._content_height is not None:
            rect_h = body_rect[3] - body_rect[1]
            if self._scroll_offset > 0:
                draw.text((x1 - 10, y0 + 20), "▲", fill=accent, font=font_sm)
            if self._scroll_offset < self._content_height - rect_h:
                draw.text((x1 - 10, y1 - 12), "▼", fill=accent, font=font_sm)
```

- [ ] **Step 4: Run scroll tests**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_info_panel.py -v
```
Expected: all pass.

- [ ] **Step 5: Run full test suite**

```bash
make test
```
Expected: all pass.

- [ ] **Step 6: Commit**

```bash
git add pixie/widgets/info_panel.py tests/test_info_panel.py
git commit -m "feat(info-panel): add UP/DOWN scroll support with ▲▼ indicators"
```

---

## Task 3: Add help_text and help_painter to FlintTool protocol

**Files:**
- Modify: `flint/core/tool.py`

- [ ] **Step 1: Write failing test**

Create `tests/test_tool_help_protocol.py`:

```python
from flint.core.tool import FlintTool
from unittest.mock import MagicMock


def test_tool_without_help_text_passes_protocol():
    tool = MagicMock(spec=["id", "name", "category", "icon", "init", "deinit", "render", "on_key"])
    tool.id = "t"
    tool.name = "T"
    tool.category = "C"
    tool.icon = None
    assert isinstance(tool, FlintTool)


def test_help_text_attribute_accessible():
    tool = MagicMock()
    tool.help_text = "# My Tool\nDoes stuff."
    assert tool.help_text.startswith("#")


def test_help_painter_attribute_accessible():
    tool = MagicMock()
    def painter(draw, img, rect): return None
    tool.help_painter = painter
    assert callable(tool.help_painter)
```

- [ ] **Step 2: Run test to verify baseline**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_tool_help_protocol.py -v
```
Expected: all pass (MagicMock already has the attrs — this confirms the protocol doesn't break existing tools).

- [ ] **Step 3: Add attributes to FlintTool protocol**

Edit `flint/core/tool.py`. Add after `icon: str | None`:

```python
    help_text: str | None
    help_painter: "Painter | None"
```

And add the import at the top (in `TYPE_CHECKING` block):

```python
if TYPE_CHECKING:
    from flint.core.context import FlintContext
    from flint.display.config import ScaledDraw
    from flint.ui.theme import Theme
    from pixie.widgets.info_panel import Painter
```

**Important:** `help_text` and `help_painter` must be added as Protocol attributes but tools that don't define them won't fail `isinstance(tool, FlintTool)` because Python's `runtime_checkable` Protocol only checks methods and non-callable attributes defined in the class body. Since these are optional (not checked at runtime), tools without them still satisfy the protocol.

To make them truly optional without breaking the protocol check, declare them with `ClassVar` or use `getattr` in `ToolScreen` (which we already planned to do). No change to the protocol runtime check is needed — just add them as documented attributes.

- [ ] **Step 4: Run lint and tests**

```bash
make lint && make test
```
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add flint/core/tool.py tests/test_tool_help_protocol.py
git commit -m "feat(tool): add optional help_text and help_painter to FlintTool protocol"
```

---

## Task 4: Intercept F1 in ToolScreen

**Files:**
- Modify: `flint/ui/tool_screen.py`
- Create: `tests/test_tool_screen_f1_help.py`

`ToolScreen` already wraps every tool. We add: (a) a `_help_panel` field, (b) F1 interception in `on_key`, (c) routing UP/DOWN/BACK to the panel when active, (d) a `_make_text_painter` method that renders `help_text` as scrollable text.

The text painter format:
- Lines starting with `#` (stripped) → rendered in `accent` color, bold font
- All other lines → rendered in `muted` color, regular font
- Returns total content height

- [ ] **Step 1: Write failing tests**

Create `tests/test_tool_screen_f1_help.py`:

```python
from __future__ import annotations

import os
os.environ["FLINT_MOCK_HAL"] = "1"

from unittest.mock import MagicMock
from PIL import Image
from flint.display.config import ScaledDraw
from flint.ui.tool_screen import ToolScreen
from flint.ui.theme import Theme
from flint.core.context import FlintContext
from flint.hal.factory import get_hal


def _ctx():
    return FlintContext(hal=get_hal())


def _tool(name="MyTool", tool_id="my_tool", help_text=None, help_painter=None):
    t = MagicMock()
    t.id = tool_id
    t.name = name
    t.help_text = help_text
    t.help_painter = help_painter
    return t


def _img():
    img = Image.new("RGB", (320, 170))
    return img, ScaledDraw(img)


# --- F1 is consumed and never reaches the tool ---

def test_f1_not_forwarded_to_tool():
    tool = _tool(help_text="# MyTool\nDoes stuff.")
    screen = ToolScreen(tool, _ctx())
    screen.on_key("F1")
    # on_key of the tool must NOT have been called with "F1" / "KEY1"
    for call in tool.on_key.call_args_list:
        assert call.args[1] not in ("F1", "KEY1"), "F1 must not reach tool"


def test_f1_opens_help_panel_when_help_text_present():
    tool = _tool(help_text="# MyTool\nDoes stuff.")
    screen = ToolScreen(tool, _ctx())
    screen.on_key("F1")
    assert screen._help_panel is not None
    assert screen._help_panel.active


def test_f1_opens_help_panel_when_help_painter_present():
    def painter(draw, img, rect): return None
    tool = _tool(help_painter=painter)
    screen = ToolScreen(tool, _ctx())
    screen.on_key("F1")
    assert screen._help_panel is not None


def test_f1_silent_when_no_help():
    tool = _tool()
    tool.help_text = None
    tool.help_painter = None
    screen = ToolScreen(tool, _ctx())
    screen.on_key("F1")  # must not raise
    assert screen._help_panel is None


# --- Keys routed to panel when active ---

def test_back_routed_to_panel_when_active():
    tool = _tool(help_text="# T\nBody.")
    screen = ToolScreen(tool, _ctx())
    screen.on_key("F1")
    assert screen._help_panel.active
    screen.on_key("BACK")
    assert not screen._help_panel.active


def test_back_not_forwarded_to_tool_when_panel_active():
    tool = _tool(help_text="# T\nBody.")
    screen = ToolScreen(tool, _ctx())
    screen.on_key("F1")
    tool.on_key.reset_mock()
    screen.on_key("BACK")
    tool.on_key.assert_not_called()


def test_ok_forwarded_to_tool_when_panel_inactive():
    tool = _tool(help_text="# T\nBody.")
    tool.on_key.return_value = None
    screen = ToolScreen(tool, _ctx())
    # panel not open
    screen.on_key("OK")
    tool.on_key.assert_called_once()


# --- help_painter takes precedence over help_text ---

def test_help_painter_used_when_both_present():
    painter_calls = []
    def painter(draw, img, rect):
        painter_calls.append(True)
        return None

    tool = _tool(help_text="# Fallback", help_painter=painter)
    screen = ToolScreen(tool, _ctx())
    screen.on_key("F1")
    img, draw = _img()
    screen.render(draw, img, Theme())
    assert len(painter_calls) > 0


# --- Render with open panel does not crash ---

def test_render_with_open_panel_does_not_crash():
    tool = _tool(help_text="# MyTool\nLine 1.\nLine 2.\n# Controls\nOK Start\nBACK Exit")
    screen = ToolScreen(tool, _ctx())
    screen.on_key("F1")
    img, draw = _img()
    screen.render(draw, img, Theme())  # must not raise
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_tool_screen_f1_help.py -v
```
Expected: FAIL (no `_help_panel` attribute on `ToolScreen`).

- [ ] **Step 3: Implement F1 interception in ToolScreen**

Edit `flint/ui/tool_screen.py`. Full updated file:

```python
from __future__ import annotations

import logging
import textwrap
from typing import Any, TYPE_CHECKING

from pixie.tokens import BG_PRIMARY, ERROR, TEXT_SECONDARY, TEXT_MUTED, TEXT_SIZE, CYAN_500, STONE_400
from pixie.font import load_font
from pixie.widgets.info_panel import InfoPanel, Rect

if TYPE_CHECKING:
    from PIL import Image
    from pixie.render_target import RenderTarget
    from flint.core.context import FlintContext
    from flint.core.tool import FlintTool
    from flint.ui.theme import Theme

_log = logging.getLogger(__name__)

_F1 = "KEY1"   # same string as pixie.keys.KEY1 / F1


def _render_error(
    draw: "RenderTarget",
    img: "Image.Image",
    tool_name: str,
    exc: Exception,
) -> None:
    w, h = img.size
    draw.rectangle([(0, 0), (w, h)], fill=BG_PRIMARY)
    font_lg = load_font(TEXT_SIZE["lg"])
    font_sm = load_font(TEXT_SIZE["sm"])
    draw.text((w // 2, h // 2 - 20), "! Tool Error", fill=ERROR, font=font_lg, anchor="mm")
    draw.text((w // 2, h // 2), tool_name, fill=TEXT_SECONDARY, font=font_sm, anchor="mm")
    msg = str(exc)[:48]
    draw.text((w // 2, h // 2 + 16), msg, fill=TEXT_MUTED, font=font_sm, anchor="mm")


def _make_text_painter(text: str) -> "Any":
    """Return an InfoPanel painter that renders help_text with heading support."""
    lines = text.splitlines()
    line_h = TEXT_SIZE["sm"] + 3

    def painter(draw: "RenderTarget", img: "Image.Image", rect: Rect) -> int:
        font_sm = load_font(TEXT_SIZE["sm"])
        x0, y0, x1, _ = rect
        max_w = x1 - x0
        y = y0
        for raw in lines:
            if raw.startswith("#"):
                heading = raw.lstrip("#").strip()
                draw.text((x0, y), heading, fill=CYAN_500, font=font_sm)
                y += line_h
            else:
                wrapped = textwrap.wrap(raw, width=max(1, max_w // (TEXT_SIZE["sm"] - 2))) if raw.strip() else [""]
                for wline in wrapped:
                    draw.text((x0, y), wline, fill=STONE_400, font=font_sm)
                    y += line_h
        return y - y0  # total content height

    return painter


class ToolScreen:
    def __init__(self, tool: "FlintTool", ctx: "FlintContext") -> None:
        self._tool = tool
        self._ctx = ctx
        self._error: Exception | None = None
        self._help_panel: InfoPanel | None = None
        ctx.tool_id = tool.id
        try:
            tool.init(ctx)
        except Exception as exc:
            _log.exception("tool %s init raised", tool.id)
            self._error = exc

    @property
    def module_name(self) -> str:
        return self._tool.name

    def render(self, draw: Any, img: "Image.Image", theme: Any = None) -> None:
        if self._error is not None:
            _render_error(draw, img, self._tool.name, self._error)
            return
        try:
            self._tool.render(draw, img, theme)
        except Exception as exc:
            _log.exception("tool %s render raised", self._tool.id)
            self._error = exc
            _render_error(draw, img, self._tool.name, exc)
            return

        if self._help_panel and self._help_panel.active:
            self._help_panel.render(draw, img, theme)

    def is_text_editing(self) -> bool:
        fn = getattr(self._tool, "is_text_editing", None)
        if callable(fn):
            return bool(fn(self._ctx))
        return False

    def on_key(self, key: str) -> str | None:
        # Route all keys to the help panel while it is active
        if self._help_panel and self._help_panel.active:
            self._help_panel.on_key(key)
            return None

        # F1 / KEY1 is universally reserved for help
        if key == _F1:
            painter = getattr(self._tool, "help_painter", None)
            text = getattr(self._tool, "help_text", None)
            if painter or text:
                self._help_panel = InfoPanel(
                    title=self._tool.name.upper(),
                    painter=painter if painter else _make_text_painter(text or ""),
                )
            return None  # consume F1 always

        on_key = getattr(self._tool, "on_key", None)
        if callable(on_key):
            try:
                return on_key(self._ctx, key)
            except Exception:
                _log.exception("tool %s on_key raised", self._tool.id)
                return "BACK"
        return None

    def destroy(self) -> None:
        self._tool.deinit(self._ctx)
        self._ctx.tool_id = ""
```

- [ ] **Step 4: Run new tests**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_tool_screen_f1_help.py -v
```
Expected: all pass.

- [ ] **Step 5: Run full test suite**

```bash
make test
```
Expected: all pass. (Existing `test_tool_screen_fault_isolation.py` must still pass.)

- [ ] **Step 6: Commit**

```bash
git add flint/ui/tool_screen.py tests/test_tool_screen_f1_help.py
git commit -m "feat(tool-screen): intercept F1 for universal help panel"
```

---

## Task 5: Migrate home.py — TAB→help to F1, add help_painter

**Files:**
- Modify: `tools/system/home.py`

The home tool currently opens help on TAB via inline code in `on_key`. We move the painter to `help_painter` and remove the TAB block. We also update the key hint.

- [ ] **Step 1: Read the relevant sections of home.py**

Read `tools/system/home.py` focusing on:
- The `if key == "TAB":` block in `on_key`
- The `_paint_help` method
- The `render_key_hints` call with `("TAB", "Help")`

- [ ] **Step 2: Remove TAB help block from on_key**

Find and remove this block in `on_key`:

```python
        if key == "TAB":
            self._help_panel = InfoPanel(
                title="D-PAD SHORTCUTS",
                painter=lambda c, img, rect: self._paint_help(c, img, rect, self._ctx, self._theme_cache),
            )
            return None
```

Also remove the `self._help_panel` render calls in `render()` — they move to `ToolScreen` now. Remove any `InfoPanel` import if it becomes unused.

- [ ] **Step 3: Add help_painter property**

Add to the `HomeTool` class (after `icon`):

```python
    @property
    def help_painter(self):
        return lambda draw, img, rect: self._paint_help(draw, img, rect, self._ctx, self._theme_cache)
```

- [ ] **Step 4: Update key hint**

Find the `render_key_hints` call and change `("TAB", "Help")` to `("F1", "Help")`.

- [ ] **Step 5: Run home tests**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_home_tool.py -v
```
Expected: all pass.

- [ ] **Step 6: Run full test suite**

```bash
make test
```
Expected: all pass.

- [ ] **Step 7: Commit**

```bash
git add tools/system/home.py
git commit -m "feat(home): migrate help from TAB to F1 via help_painter"
```

---

## Task 6: Remove redundant KEY1 aliases and add help_text (8 tools)

**Files:**
- Modify: `tools/lora/lora_radio.py`
- Modify: `tools/nfc/nfc_scan.py`
- Modify: `tools/ble/findmy_beacon.py`
- Modify: `tools/ir/tvbgone.py`
- Modify: `tools/rf/rf_scan.py`
- Modify: `tools/net/anomaly_detector.py`
- Modify: `tools/net/cctv_scanner.py`
- Modify: `tools/rf/nrf24_mousejack.py`

For each tool: (a) remove `KEY1` from the key condition where it is redundant with TAB or OK, (b) remove `KEY1` import if no longer used, (c) add `help_text` class attribute, (d) update key hints to add `("F1", "Help")`.

Do one tool at a time; run its test after each change.

### 6a: lora_radio.py

`if key in (KEY1, "TAB") and not self._receiving:` → `if key == "TAB" and not self._receiving:`

`help_text`:
```python
    help_text = """\
# LoRa Radio
Point-to-point LoRa transceiver using the SX1262 module.

# Controls
OK      Transmit a test packet
TAB     Start receiving
BACK    Exit
"""
```

Run: `FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_lora_radio.py -v`

### 6b: nfc_scan.py

`if key in ("OK", KEY1, "TAB") and self._state != _SCANNING:` → `if key in ("OK", "TAB") and self._state != _SCANNING:`

`help_text`:
```python
    help_text = """\
# NFC Scan
Reads NFC tags (ISO 14443-A/B, FeliCa, MIFARE).

# Controls
OK / TAB   Start scan
BACK       Exit
"""
```

Run: `FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_nfc_scan_tool.py -v`

### 6c: findmy_beacon.py

`if key in ("OK", "TAB", KEY1):` → `if key in ("OK", "TAB"):`

`help_text`:
```python
    help_text = """\
# FindMy Beacon
Broadcasts an Apple FindMy advertisement packet to appear as a lost device.

# Controls
OK / TAB   Toggle beacon on / off
BACK       Exit
"""
```

Run: `FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_findmy_beacon.py -v`

### 6d: tvbgone.py

All occurrences of `key in ("OK", KEY1, "TAB")` → `key in ("OK", "TAB")`

`help_text`:
```python
    help_text = """\
# TV-B-Gone
Sends IR power-off codes for hundreds of TV models.

# Controls
OK / TAB   Start / stop blasting codes
BACK       Exit
"""
```

Run: `FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_tvbgone.py -v`

### 6e: rf_scan.py

`if key in (KEY1, "TAB") and not self._scanning:` → `if key == "TAB" and not self._scanning:`

`help_text`:
```python
    help_text = """\
# RF Scan
Scans the 433/315 MHz bands for RF signals using the CC1101 module.

# Controls
TAB     Start / re-scan
BACK    Exit
"""
```

Run: `FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_rf_scan.py -v`

### 6f: anomaly_detector.py

`elif key in (KEY1, "TAB") and self._monitoring and not self._training:` → `elif key == "TAB" and self._monitoring and not self._training:`

`help_text`:
```python
    help_text = """\
# Anomaly Detector
Monitors Wi-Fi traffic and flags deviations from a learned baseline.

# Controls
OK      Start / stop monitoring
TAB     Start training on current traffic
F2      Clear baseline
◄ ►     Switch channel view
BACK    Exit
"""
```

Run: `FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_anomaly_detector.py -v`

### 6g: cctv_scanner.py

`elif key in (KEY1, "TAB"):` → `elif key == "TAB":`

`help_text`:
```python
    help_text = """\
# CCTV Scanner
Discovers IP cameras on the local network and attempts default credentials.

# Controls
OK      Scan / select
TAB     Switch mode
▲▼      Navigate results
BACK    Exit
"""
```

Run: `FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_cctv_scanner.py -v`

### 6h: nrf24_mousejack.py

`elif key in ("TAB", KEY1):` → `elif key == "TAB":`

`help_text`:
```python
    help_text = """\
# MouseJack
Exploits the MouseJack vulnerability in wireless mice (nRF24L01+).

# Controls
▲▼      Select target device
OK      Inject keystrokes
TAB     Re-scan for devices
BACK    Exit
"""
```

Run: `FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_nrf24_mousejack.py -v`

- [ ] **After all 8 tools: Run full suite**

```bash
make test
```
Expected: all pass.

- [ ] **Commit all 8 tools**

```bash
git add tools/lora/lora_radio.py tools/nfc/nfc_scan.py tools/ble/findmy_beacon.py \
        tools/ir/tvbgone.py tools/rf/rf_scan.py tools/net/anomaly_detector.py \
        tools/net/cctv_scanner.py tools/rf/nrf24_mousejack.py
git commit -m "feat(tools): remove redundant KEY1 aliases and add help_text (8 tools)"
```

---

## Task 7: Add help_text to all remaining tools

**Files:** All `.py` tool files under `tools/` that don't yet have `help_text`.

Find them:
```bash
grep -rL "help_text" tools/ --include="*.py" | grep -v __pycache__ | grep -v scripts | grep -v __init__
```

For each tool, add a `help_text` class attribute immediately after `icon`. Minimum format:

```python
    help_text = """\
# <Tool Name>
<One-line description.>

# Controls
<KEY>    <Action>
...
BACK     Exit
"""
```

Use the existing key hints in the tool's `render()` as source of truth for the Controls section.

Tools to cover (verify this list by running the grep above after Task 6):

- `tools/ble/ble_spam.py`
- `tools/companion/codegotchi.py`
- `tools/dummy/dummy.py`
- `tools/games/pong.py`
- `tools/games/tetris.py`
- `tools/gps/gps_info.py`
- `tools/ir/` — any remaining IR tools
- `tools/js/js_runner.py`
- `tools/lora/lora_settings.py`
- `tools/net/` — remaining net tools (beacon_monitor, dns_spoof, evil_portal, evil_twin, karma, mac_tracker, msfvenom, mtr, nmap, packet_monitor, ping, probe_scan, sigmon, station_scan, wpa_crack, wps_attack, etc.)
- `tools/system/about.py`, `tools/system/file_manager.py`, `tools/system/settings.py`, `tools/system/sysmon.py`, `tools/system/web_server_tool.py`
- `tools/wifi/` — all wifi tools

- [ ] **Step 1: Find all tools without help_text**

```bash
grep -rL "help_text" tools/ --include="*.py" | grep -v __pycache__ | grep -v scripts | grep -v __init__
```

- [ ] **Step 2: Add help_text to each tool**

For each file listed, read the tool's `render()` to find existing key hints, then write `help_text` matching them.

- [ ] **Step 3: Run full test suite**

```bash
make test
```
Expected: all pass.

- [ ] **Step 4: Commit**

```bash
git add tools/
git commit -m "feat(tools): add help_text to all remaining tools"
```

---

## Task 8: Update ADR-0012 and create ADR-0014

**Files:**
- Modify: `adr/architecture/0012-action-key-priority-order.md`
- Create: `adr/architecture/0014-f1-help-standard.md`

- [ ] **Step 1: Update ADR-0012**

Read `adr/architecture/0012-action-key-priority-order.md`. Find the F1/KEY1 row in the priority table. Change it from "Additional action" (or similar) to:

```
| 4 | `F1` / `KEY1` | **Help (reserved)** — opens `InfoPanel` via `ToolScreen`; tools must not use F1 for any other purpose |
```

- [ ] **Step 2: Create ADR-0014**

Use `adr-writer` skill or create manually at `adr/architecture/0014-f1-help-standard.md`:

```markdown
# ADR-0014: F1 as Universal Help Key — help_text / help_painter Contract

**Status:** Accepted  
**Date:** 2026-06-22

## Context

Tools in flint had no standard way to expose contextual help. The home screen had
a one-off InfoPanel on TAB. There was no convention for other tools.

## Decision

F1 (`KEY1`) is universally reserved for help across all tools. No tool may use F1
for any other purpose.

`ToolScreen` intercepts F1 before forwarding keys to the tool. If the tool exposes
`help_text` (str) or `help_painter` (Painter callback), `ToolScreen` opens an
`InfoPanel` overlay. If neither is present, F1 is silently consumed.

### Tool contract additions

```python
help_text: str | None      # plain text; lines starting with # are headings
help_painter: Painter | None  # rich override; takes precedence over help_text
```

Both are optional. Existing tools without either attribute continue to work.

### help_text format

```
# Tool Name
One-line description.

# Controls
OK      Primary action
TAB     Secondary action
BACK    Exit
```

### InfoPanel scroll

`InfoPanel` supports UP/DOWN scroll when the painter returns the total content
height as an `int`. `ToolScreen`'s built-in text painter always returns height,
enabling automatic scroll for `help_text` content.

## Consequences

- All tools must define `help_text` (enforced at PR review; future CI gate TBD).
- KEY1 aliases that were redundant with TAB/OK are removed from 8 tools.
- ADR-0012 updated: F1 priority 4 = Help (reserved).
- `InfoPanel` painter signature extended: returns `int | None` (backwards-compatible).
```

- [ ] **Step 3: Commit**

```bash
git add adr/architecture/0012-action-key-priority-order.md adr/architecture/0014-f1-help-standard.md
git commit -m "docs(adr): update ADR-0012 and add ADR-0014 for F1 help standard"
```

---

## Task 9: Update tools/CLAUDE.md and docs/tool-development.md

**Files:**
- Modify: `tools/CLAUDE.md`
- Modify: `docs/tool-development.md`

- [ ] **Step 1: Add help section to tools/CLAUDE.md**

After the "Key assignment order (ADR-0012)" section, add:

```markdown
## Help text (mandatory)

Every tool must define `help_text` as a class attribute. Minimum content:

```python
help_text = """\
# Tool Name
One-line description of what the tool does.

# Controls
OK      Primary action
TAB     Secondary action (if any)
BACK    Exit
"""
```

- Lines starting with `#` are rendered as headings (accent color).
- All other lines are body text (muted color).
- Scroll is automatic if the content is taller than the panel.
- F1 is **reserved for help**. Never use F1 / KEY1 for any other action.
- For rich help (custom layout), define `help_painter` instead of or alongside `help_text`.
```

- [ ] **Step 2: Add step to docs/tool-development.md**

Find the numbered step list for adding a new tool. Insert a new step (after defining key bindings, before testing) titled "Write help_text" with the same format example.

- [ ] **Step 3: Commit**

```bash
git add tools/CLAUDE.md docs/tool-development.md
git commit -m "docs(tools): document mandatory help_text and F1 help convention"
```

---

## Task 10: Update skills (ui-implementation and tool-logic-review)

**Files:**
- Modify: `~/.claude/skills/ui-implementation/` (or wherever the skill lives — find with `find ~/.claude -name "*.md" | xargs grep -l "ui-implementation" 2>/dev/null | head -3`)
- Modify: `~/.claude/skills/tool-logic-review/`

- [ ] **Step 1: Locate the skill files**

```bash
find ~/.claude/plugins -name "SKILL.md" | xargs grep -l "ui-implementation\|tool-logic-review" 2>/dev/null
```

- [ ] **Step 2: Update ui-implementation skill**

Find the checklist for implementing a new tool screen. Add a check item:

```
- [ ] Tool defines `help_text` (or `help_painter` for rich content); F1 is not used for any other action
```

- [ ] **Step 3: Update tool-logic-review skill**

Find the section that lists what to check. Add:

```
- Does the tool define `help_text`? If not, flag it.
- Does the tool use F1 / KEY1 for anything other than help? If so, flag it — F1 is reserved (ADR-0014).
```

- [ ] **Step 4: Commit**

```bash
git add ~/.claude/plugins  # only if skills are tracked
# or: these files may not be in the repo — skip git add if they live outside the repo
git commit -m "docs(skills): add F1/help_text checks to ui-implementation and tool-logic-review" || echo "skills outside repo — no commit needed"
```

---

## Task 11: Final verification

- [ ] **Step 1: Run full test suite**

```bash
make test
```
Expected: all pass.

- [ ] **Step 2: Run lint**

```bash
make lint
```
Expected: no errors.

- [ ] **Step 3: Verify no tool still uses KEY1 redundantly**

```bash
grep -rn "KEY1\|\"KEY1\"\|'KEY1'" tools/ --include="*.py" | grep -v __pycache__ | grep -v "help_text\|help_painter\|# "
```

Review output: any remaining KEY1 references should be non-redundant uses (e.g. `codegotchi` uses KEY1 alongside OK for the same action — that is a legitimate non-redundant use, not a TAB alias).

- [ ] **Step 4: Verify all tools have help_text**

```bash
grep -rL "help_text" tools/ --include="*.py" | grep -v __pycache__ | grep -v scripts | grep -v __init__
```
Expected: empty output (all tools covered).

- [ ] **Step 5: Final commit if any loose changes remain**

```bash
git status
# commit any uncommitted changes
```
